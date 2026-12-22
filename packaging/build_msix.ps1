#Requires -Version 5.1
<#
  Build the Microsoft Store package dist\DennCad_1.0.3.0_x64.msix.
  Identity values come from the reserved Partner Center app. This script does not upload.
  The package is signed with a local cert whose subject is the Store publisher CN.
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$IdentityName = "DennCad.DennCad"
$PublisherCn = "CN=56E3B42C-B638-4261-A45A-D2C0E6B7DB89"
$PublisherDisplay = "Denntech"
$WriteUpload = $false
$DisplayName = "DennCad"
$Version = "1.0.3.0"
$ExpectedFamily = "DennCad.DennCad_gsvdas386rmaj"

$Pack = $PSScriptRoot
$Root = Split-Path -Parent $Pack
$Stage = Join-Path $Pack "stage"
$Cache = Join-Path $Pack "cache"
$Layout = Join-Path $Pack "msix-layout"
$Dist = Join-Path $Root "dist"
$SdkRoot = Join-Path $Cache "sdk-tools"
$DevPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $DevPython)) {
    $DevPython = "C:\Users\Jduir\AppData\Local\Python\pythoncore-3.14-64\python.exe"
}

# Packaged-runtime check: the DennGL renderer and every runtime module must import
# from the packaged embeddable Python, otherwise the app silently falls back to Quick 3D.
$VerifyPy = @'
import importlib, os, pkgutil, sys
root = sys.argv[1]
sys.path.insert(0, root)
os.chdir(root)
import numpy, shiboken6, PySide6
import moderngl, glcontext
import winrt.windows.services.store
print("python", sys.version.split()[0])
print("numpy", numpy.__version__, "PySide6", PySide6.__version__)
print("moderngl", moderngl.__version__, "glcontext", getattr(glcontext, "__version__", "n/a"))
import gpu, denngl_scene, viewer3d_denngl, pbr_materials, render_api
import denngl_passes
names = sorted(m.name for m in pkgutil.walk_packages(denngl_passes.__path__, "denngl_passes."))
for n in names:
    importlib.import_module(n)
print("denngl_passes modules imported:", len(names))
import fixtures_catalog
for n in fixtures_catalog._DATA_MODULES:
    importlib.import_module(n)
print("catalog data modules imported:", len(fixtures_catalog._DATA_MODULES))
import app_defaults, settings_dialog, fixture3d, viewer3d, viewer3d_quick, viewer3d_gl, estimator, mainwindow, store_license
import roof_sections, edit3d, drawing_library, code_checks_irc, quick_frame, scene3d
ok, why = gpu.moderngl_available()
print("gpu.moderngl_available:", ok, why)
if not ok:
    sys.exit("DennGL runtime missing: " + str(why))
pref = mainwindow.MainWindow._3d_renderer_pref(mainwindow.MainWindow.__new__(mainwindow.MainWindow))
print("default 3D renderer preference:", pref)
if pref != "denngl":
    sys.exit("default renderer is %r, expected denngl" % pref)
for rel in (("assets", "assets"), ("denngl_passes", "denngl_passes"), ("shaders", "shaders")):
    if os.path.isdir(os.path.join(root, *rel)):
        sys.exit("nested duplicate folder: " + "/".join(rel))
print("packaged runtime verify ok")
'@

function Test-PackagedRuntime([string]$AppDir, [string]$PythonExe) {
    Write-Step "Verify packaged runtime (DennGL + runtime modules) in $AppDir"
    $verifyFile = Join-Path $Cache "_verify_runtime.py"
    [System.IO.File]::WriteAllText($verifyFile, $VerifyPy, (New-Object System.Text.UTF8Encoding $false))
    $saved = @{}
    foreach ($k in @("QT_QPA_PLATFORM", "DENNCAD_SETTINGS_INI", "DENNCAD_SHADER_CACHE_DIR", "DENNCAD_RENDERER", "PYTHONDONTWRITEBYTECODE")) {
        $saved[$k] = [Environment]::GetEnvironmentVariable($k, "Process")
    }
    try {
        # Not 'offscreen': viewer3d_denngl.denngl_available() reports DennGL unavailable on the offscreen platform.
        $env:QT_QPA_PLATFORM = "windows"
        $env:DENNCAD_SETTINGS_INI = Join-Path $Cache "_verify_settings.ini"
        $env:DENNCAD_SHADER_CACHE_DIR = Join-Path $Cache "_verify_shader_cache"
        $env:PYTHONDONTWRITEBYTECODE = "1"
        Remove-Item Env:DENNCAD_RENDERER -ErrorAction SilentlyContinue
        & $PythonExe $verifyFile $AppDir
        if ($LASTEXITCODE -ne 0) { throw "packaged runtime verification failed in $AppDir (exit $LASTEXITCODE)" }
    } finally {
        foreach ($k in $saved.Keys) {
            if ($null -eq $saved[$k]) { Remove-Item ("Env:" + $k) -ErrorAction SilentlyContinue } else { Set-Item ("Env:" + $k) $saved[$k] }
        }
        Remove-Item -LiteralPath $verifyFile -Force -ErrorAction SilentlyContinue
    }
}

function Write-Step([string]$msg) { Write-Host "`n=== $msg ===" -ForegroundColor Cyan }

if (-not (Test-Path (Join-Path $Stage "python\python.exe"))) {
    throw "stage python is missing. Build the MSI stage once before the MSIX."
}

Write-Step "Check package family name"
$familyPy = @"
import hashlib
name = "$IdentityName"
publisher = "$PublisherCn"
chars = "0123456789abcdefghjkmnpqrstvwxyz"
digest = hashlib.sha256(publisher.encode("utf-16le")).digest()[:8]
acc = 0
bits = 0
out = []
for b in digest:
    acc = (acc << 8) | b
    bits += 8
    while bits >= 5:
        bits -= 5
        out.append(chars[(acc >> bits) & 31])
        acc &= (1 << bits) - 1
if bits:
    out.append(chars[(acc << (5 - bits)) & 31])
print(name + "_" + "".join(out))
"@
$familyFile = Join-Path $Cache "_family_name.py"
[System.IO.File]::WriteAllText($familyFile, $familyPy, (New-Object System.Text.UTF8Encoding $false))
$computed = & $DevPython $familyFile
Remove-Item -LiteralPath $familyFile -Force -ErrorAction SilentlyContinue
Write-Host "computed $computed"
Write-Host "expected $ExpectedFamily"
if ($computed.Trim() -ne $ExpectedFamily) {
    Write-Host "WARNING: computed family name does not match the reserved name. Manifest identity is still the reserved CN."
}

Write-Step "Layout from stage"
if (Test-Path $Layout) { Remove-Item -Recurse -Force $Layout }
New-Item -ItemType Directory -Force -Path $Layout | Out-Null
& robocopy $Stage $Layout /E /NFL /NDL /NJH /NJS /nc /ns /np /XD __pycache__ /XF *.pyc
if ($LASTEXITCODE -ge 8) { throw "robocopy failed: $LASTEXITCODE" }
Get-ChildItem $Layout -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

$appFiles = @(
    "main.py", "qt_compat.py", "mainwindow.py", "canvas.py", "items.py", "rulers.py",
    "fixture_panel.py", "estimator.py", "code_tables.py", "irc2024_tables.py", "takeoff_rules.py", "floorplan.py", "drawing_library.py",
    "fixtures.py", "fixtures_catalog.py", "fixtures_render.py", "fixture3d.py",
    "viewer3d.py", "viewer3d_gl.py", "auto_draw.py",
    "viewer3d_quick.py", "edit3d.py", "resize_handles.py", "roof_sections.py", "quick_frame.py", "viewer3d_quick.qml", "viewer3d_units.py", "d3d_shader_cache.py", "q3dshadercache.qsbc", "denncad-dxbc.bin", "qtpipelinecache-d3d11.bin", "qtpipelinecache-vulkan.bin",
    "catalog_data_kitchen.py", "catalog_data_plumbing.py", "catalog_data_electrical.py",
    "catalog_data_hvac.py", "catalog_data_furniture.py", "catalog_data_openings.py",
    "catalog_data_structural.py", "catalog_data_site.py", "catalog_data_misc.py",
    "catalog_data_layouts.py",
    "app_defaults.py", "settings_dialog.py", "store_license.py",
    "door_styles.py", "wall_finish.py", "metal_palette.py",
    "wall_hosting.py", "room_detect.py", "code_checks_irc.py", "roof_hardware_data.py", "viewer3d_roof_hw.py", "scene3d.py", "render_api.py", "gpu.py", "denngl_scene.py", "viewer3d_denngl.py", "pbr_materials.py",
    "deck_cover.py", "door_access3d.py", "door_access_panel.py", "door_access_takeoff.py", "wainscot_catalog.py",
    "project_io.py", "project_settings.py", "crash_log.py",
    "DennCad-Manual.pdf", "privacy.html", "icon.ico", "logo.png"
)
foreach ($name in $appFiles) {
    $src = Join-Path $Root $name
    if (-not (Test-Path $src)) { throw "missing app file: $src" }
    Copy-Item $src (Join-Path $Layout $name) -Force
}
$sampleDir = Join-Path $Layout "samples"
New-Item -ItemType Directory -Force -Path $sampleDir | Out-Null
foreach ($name in @("garage.acad", "deck.acad", "house.acad")) {
    Copy-Item (Join-Path $Root "samples\$name") (Join-Path $sampleDir $name) -Force
}
foreach ($dir in @("assets", "denngl_passes", "shaders")) {
    $src = Join-Path $Root $dir
    if (Test-Path $src) {
        # Remove the old copy first: Copy-Item of a folder onto an existing folder
        # nests it (assets\assets, shaders\shaders, denngl_passes\denngl_passes).
        $dst = Join-Path $Layout $dir
        if (Test-Path -LiteralPath $dst) { Remove-Item -LiteralPath $dst -Recurse -Force }
        Copy-Item $src $dst -Recurse -Force
        Get-ChildItem -LiteralPath $dst -Recurse -Directory -Filter "__pycache__" -Force |
            Sort-Object { $_.FullName.Length } -Descending |
            ForEach-Object { if (Test-Path -LiteralPath $_.FullName) { Remove-Item -LiteralPath $_.FullName -Recurse -Force } }
    }
}
# dev-only files inside the copied trees: not shipped (QB asset baker, run by hand)
$devOnlyFiles = @("denngl_passes\veg_lib\bake.py")
foreach ($rel in $devOnlyFiles) {
    $p = Join-Path $Layout $rel
    if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force }
}

$pth = Get-Content (Join-Path $Layout "python\python314._pth")
if ($pth -notcontains "..") { throw "python314._pth is missing .." }

Write-Step "Drop tests and pip"
$site = Join-Path $Layout "python\Lib\site-packages"
$testDirs = @(Get-ChildItem $site -Recurse -Directory -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -eq "tests" } |
    Sort-Object { $_.FullName.Length } -Descending)
foreach ($dir in $testDirs) {
    if (Test-Path -LiteralPath $dir.FullName) {
        Remove-Item -LiteralPath $dir.FullName -Recurse -Force
    }
}
foreach ($dir in @("pip")) {
    $path = Join-Path $site $dir
    if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
}
Get-ChildItem $site -Directory -Filter "pip-*.dist-info" -ErrorAction SilentlyContinue |
    ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force }
$scripts = Join-Path $Layout "python\Scripts"
Get-ChildItem $scripts -File -Filter "pip*" -ErrorAction SilentlyContinue |
    ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force }
$gzLeft = @(Get-ChildItem $site -Recurse -Filter "*.pkl.gz" -ErrorAction SilentlyContinue)
if ($gzLeft.Count -gt 0) { throw "pkl.gz files are still in the layout" }
if (Test-Path (Join-Path $site "pip")) { throw "pip is still in the layout" }

Write-Step "Logos"
$assets = Join-Path $Layout "Assets"
New-Item -ItemType Directory -Force -Path $assets | Out-Null
$logoPy = @"
import sys
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtCore import Qt
src = QImage(r'$($Root.Replace('\','\\'))\logo.png')
if src.isNull():
    sys.exit('logo unreadable')

def square(size, dest):
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(QColor('#102033'))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    side = int(size * 0.82)
    x = (size - side) // 2
    p.drawImage(x, x, src.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    p.end()
    if not img.save(dest):
        sys.exit('save failed ' + dest)

def wide(dest):
    img = QImage(310, 150, QImage.Format.Format_ARGB32)
    img.fill(QColor('#102033'))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawImage(80, 14, src.scaled(122, 122, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    p.end()
    if not img.save(dest):
        sys.exit('save failed ' + dest)

square(50, r'$($assets.Replace('\','\\'))\StoreLogo.png')
square(44, r'$($assets.Replace('\','\\'))\Square44x44Logo.png')
square(150, r'$($assets.Replace('\','\\'))\Square150x150Logo.png')
wide(r'$($assets.Replace('\','\\'))\Wide310x150Logo.png')
print('logos ok')
"@
$logoFile = Join-Path $Cache "_logos.py"
[System.IO.File]::WriteAllText($logoFile, $logoPy, (New-Object System.Text.UTF8Encoding $false))
& $DevPython $logoFile
$logoExit = $LASTEXITCODE
Remove-Item -LiteralPath $logoFile -Force -ErrorAction SilentlyContinue
if ($logoExit -ne 0) { throw "logo render failed" }

Test-PackagedRuntime $Layout (Join-Path $Layout "python\python.exe")

Write-Step "Launcher"
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$launcherExe = Join-Path $Layout "DennCad.exe"
$launcherCs = Join-Path $Pack "DennCadLauncher.cs"
$launcherManifest = Join-Path $Pack "DennCad.exe.manifest"
& $csc /nologo /optimize /target:winexe /platform:x64 "/win32manifest:$launcherManifest" "/out:$launcherExe" $launcherCs
if ($LASTEXITCODE -ne 0) { throw "launcher compile failed" }

Write-Step "Signing certificate"
$cert = Get-ChildItem Cert:\CurrentUser\My | Where-Object { $_.Subject -eq $PublisherCn } | Select-Object -First 1
if (-not $cert) {
    $cert = New-SelfSignedCertificate -Type Custom -Subject $PublisherCn `
        -KeyUsage DigitalSignature -FriendlyName "DennCad MSIX publisher" `
        -CertStoreLocation Cert:\CurrentUser\My `
        -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3") `
        -NotAfter (Get-Date).AddYears(3)
    $cert = Get-ChildItem Cert:\CurrentUser\My | Where-Object { $_.Subject -eq $PublisherCn } | Select-Object -First 1
}
if (-not $cert) { throw "signing cert was not created" }
if ($cert.Subject -ne $PublisherCn) { throw "cert subject is $($cert.Subject)" }

Write-Step "Manifest"
$manifest = @"
<?xml version="1.0" encoding="utf-8"?>
<Package
  xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
  xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
  xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
  IgnorableNamespaces="uap rescap">
  <Identity Name="$IdentityName" Publisher="$PublisherCn" Version="$Version" ProcessorArchitecture="x64" />
  <Properties>
    <DisplayName>$DisplayName</DisplayName>
    <PublisherDisplayName>$PublisherDisplay</PublisherDisplayName>
    <Logo>Assets\StoreLogo.png</Logo>
  </Properties>
  <Resources>
    <Resource Language="en-us" />
  </Resources>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.17763.0" MaxVersionTested="10.0.26100.0" />
  </Dependencies>
  <Capabilities>
    <rescap:Capability Name="runFullTrust" />
  </Capabilities>
  <Applications>
    <Application Id="DennCad" Executable="DennCad.exe" EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements
          DisplayName="$DisplayName"
          Description="Draw a floor plan and turn it into a material list."
          BackgroundColor="#102033"
          Square150x150Logo="Assets\Square150x150Logo.png"
          Square44x44Logo="Assets\Square44x44Logo.png">
        <uap:DefaultTile Wide310x150Logo="Assets\Wide310x150Logo.png" />
      </uap:VisualElements>
      <Extensions>
        <uap:Extension Category="windows.fileTypeAssociation">
          <uap:FileTypeAssociation Name="denncad">
            <uap:DisplayName>DennCad drawing</uap:DisplayName>
            <uap:SupportedFileTypes>
              <uap:FileType>.acad</uap:FileType>
            </uap:SupportedFileTypes>
          </uap:FileTypeAssociation>
        </uap:Extension>
      </Extensions>
    </Application>
  </Applications>
</Package>
"@
[System.IO.File]::WriteAllText((Join-Path $Layout "AppxManifest.xml"), $manifest, (New-Object System.Text.UTF8Encoding $false))

Write-Step "Pack and sign"
$makeappx = Get-ChildItem $SdkRoot -Recurse -Filter makeappx.exe -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -match '\\x64\\' } | Select-Object -First 1
$signtool = Get-ChildItem $SdkRoot -Recurse -Filter signtool.exe -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -match '\\x64\\' } | Select-Object -First 1
if (-not $makeappx) { throw "makeappx.exe missing under $SdkRoot" }
if (-not $signtool) { throw "signtool.exe missing under $SdkRoot" }

New-Item -ItemType Directory -Force -Path $Dist | Out-Null
$msix = Join-Path $Dist "DennCad_${Version}_x64.msix"
if (Test-Path $msix) { Remove-Item $msix -Force }
& $makeappx.FullName pack /d $Layout /p $msix /o /h SHA256
if ($LASTEXITCODE -ne 0) { throw "makeappx failed" }

& $signtool.FullName sign /fd SHA256 /sha1 $cert.Thumbprint /tr http://timestamp.sectigo.com /td SHA256 $msix
if ($LASTEXITCODE -ne 0) {
    Write-Host "timestamp failed, signing without a timestamp"
    & $signtool.FullName sign /fd SHA256 /sha1 $cert.Thumbprint $msix
    if ($LASTEXITCODE -ne 0) { throw "signtool failed" }
}

if (-not $WriteUpload) {
    Write-Host "UPLOAD skipped"
    Write-Host "MSIX $msix"
    Write-Host ("MSIX_BYTES " + (Get-Item $msix).Length)
    return
}

Write-Step "msixupload"
$upload = Join-Path $Dist "DennCad_${Version}_x64.msixupload"
if (Test-Path $upload) { Remove-Item $upload -Force }
$zipDir = Join-Path $Cache "msixupload-root"
if (Test-Path $zipDir) { Remove-Item -Recurse -Force $zipDir }
New-Item -ItemType Directory -Force -Path $zipDir | Out-Null
Copy-Item $msix (Join-Path $zipDir (Split-Path $msix -Leaf))
$typesName = '[Content_Types].xml'
$typesBody = @"
<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="msix" ContentType="application/vnd.ms-appx" />
</Types>
"@
[System.IO.File]::WriteAllText((Join-Path $zipDir $typesName), $typesBody.Trim(), (New-Object System.Text.UTF8Encoding $false))
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($zipDir, $upload)

Write-Host "MSIX $msix"
Write-Host "UPLOAD $upload"
Write-Host ("MSIX_BYTES " + (Get-Item $msix).Length)
Write-Host ("UPLOAD_BYTES " + (Get-Item $upload).Length)
