#Requires -Version 5.1
param([switch]$SkipStage)
<#
  Build dist\denncad-setup.msi
  Embeddable CPython 3.14.4 + PySide6 + numpy + winrt + moderngl/glcontext (DennGL) + Launch.vbs. Not a frozen .exe.
  The MSI is unsigned. Sign it with packaging\sign_msi.ps1 when the token is unlocked.
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$AppName = "DennCad"
$AppSlug = "denncad"
$AppVersion = "1.0.2"
$Publisher = "DennTech"
$PyVersion = "3.14.4"
$PyEmbedUrl = "https://www.python.org/ftp/python/3.14.4/python-3.14.4-embed-amd64.zip"
$GetPipUrl = "https://bootstrap.pypa.io/get-pip.py"
$WixUrl = "https://github.com/wixtoolset/wix3/releases/download/wix3141rtm/wix314-binaries.zip"

$Root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $Root "main.py"))) {
    throw "This script must live under the DennCad tree (main.py missing): $Root"
}

$Pack = $PSScriptRoot
$Cache = Join-Path $Pack "cache"
$Stage = Join-Path $Pack "stage"
$WixDir = Join-Path $Cache "wix314"
$Dist = Join-Path $Root "dist"
$MsiOut = Join-Path $Dist "$AppSlug-setup.msi"

$AppFiles = @(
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
    "DennCad-Manual.pdf", "privacy.html",
    "icon.ico", "logo.png"
)

function Copy-AppPayload([string]$StageDir) {
    foreach ($name in $AppFiles) {
        $src = Join-Path $Root $name
        if (-not (Test-Path $src)) { throw "missing app file: $src" }
        Copy-Item $src (Join-Path $StageDir $name) -Force
    }
    $sampleStage = Join-Path $StageDir "samples"
    New-Item -ItemType Directory -Force -Path $sampleStage | Out-Null
    foreach ($name in @("garage.acad", "deck.acad", "house.acad")) {
        $src = Join-Path $Root (Join-Path "samples" $name)
        if (-not (Test-Path $src)) { throw "missing sample: $src" }
        Copy-Item $src (Join-Path $sampleStage $name) -Force
    }
    Copy-Item (Join-Path $Pack "Launch.vbs") (Join-Path $StageDir "Launch.vbs") -Force
    Copy-Item (Join-Path $Pack "Launch.cmd") (Join-Path $StageDir "Launch.cmd") -Force
    foreach ($dir in @("assets", "denngl_passes", "shaders")) {
        $src = Join-Path $Root $dir
        if (Test-Path $src) {
            # Remove the old copy first: Copy-Item of a folder onto an existing folder
            # nests it (assets\assets, shaders\shaders, denngl_passes\denngl_passes).
            $dst = Join-Path $StageDir $dir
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
        $p = Join-Path $StageDir $rel
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force }
    }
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

function Download-File([string]$Url, [string]$Dest) {
    if (Test-Path $Dest) {
        Write-Host "cached $Dest"
        return
    }
    New-Item -ItemType Directory -Force -Path (Split-Path $Dest) | Out-Null
    Write-Host "GET $Url"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $Url -OutFile $Dest -UseBasicParsing
}

New-Item -ItemType Directory -Force -Path $Cache, $Dist, $WixDir | Out-Null
$pyHome = Join-Path $Stage "python"
$python = Join-Path $pyHome "python.exe"

if ($SkipStage -and (Test-Path $python)) {
    Write-Step "Skip stage (using existing $Stage)"
} else {
    Write-Step "Clean stage"
    if (Test-Path $Stage) { Remove-Item -Recurse -Force $Stage }
    New-Item -ItemType Directory -Force -Path $Stage | Out-Null

    Write-Step "Download Python $PyVersion embeddable (amd64)"
    $pyZip = Join-Path $Cache "python-$PyVersion-embed-amd64.zip"
    Download-File $PyEmbedUrl $pyZip
    Expand-Archive -Path $pyZip -DestinationPath $pyHome -Force

    $pth = Get-ChildItem $pyHome -Filter "python*._pth" | Select-Object -First 1
    if (-not $pth) { throw "python._pth missing in embed zip" }
    # python._pth ignores PYTHONPATH. ".." is the app folder beside python\.
    @"
$($pth.BaseName).zip
.
..
Lib\site-packages
import site
"@ | Set-Content -Path $pth.FullName -Encoding ASCII

    Write-Step "Bootstrap pip into embeddable Python"
    $getPip = Join-Path $Cache "get-pip.py"
    Download-File $GetPipUrl $getPip
    & $python $getPip --no-warn-script-location
    if ($LASTEXITCODE -ne 0) { throw "get-pip failed" }

    Write-Step "Install pinned dependencies"
    & $python -m pip install --no-warn-script-location --disable-pip-version-check `
        "PySide6==6.11.0" "numpy==2.4.4" `
        "winrt-Windows.Services.Store==3.2.1" "winrt-Windows.Foundation==3.2.1" `
        "moderngl==5.13.0" "glcontext==3.2.0"
    if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

    Write-Step "Copy application files"
    Copy-AppPayload $Stage

    @"
Python $PyVersion (official Windows embeddable amd64)
https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-embed-amd64.zip

GUI launch: python\pythonw.exe main.py  (Launch.vbs)
Console launch: python\python.exe main.py  (Launch.cmd)
"@ | Set-Content -Path (Join-Path $Stage "PYTHON_VERSION.txt") -Encoding UTF8

    @"
DennCad $AppVersion
Publisher: $Publisher

What was installed
------------------
This folder is the Windows app:
  python\          Official CPython $PyVersion embeddable runtime, PySide6, numpy, and moderngl/glcontext (DennGL)
  *.py             DennCad source
  Launch.vbs       Start the app (pythonw.exe, no console)
  Launch.cmd       Start with a console (for errors)
                   Both set PYTHONDONTWRITEBYTECODE so Program Files stays read-only
  icon.ico
  DennCad-Manual.pdf   Help, DennCad Manual
  privacy.html         Help, Privacy. The program collects no data.
  samples\             Garage, deck, and a small house. No client names.
  PYTHON_VERSION.txt

How to launch
-------------
Start Menu or Desktop: DennCad
or double-click Launch.vbs in:
  %ProgramFiles%\DennCad\

Drawings
--------
Projects save as .acad from File, Save. A double-clicked .acad opens in DennCad.
Nothing in this folder is a secret. Plans stay where you save them.

How to uninstall
----------------
Windows Settings, Apps, Installed apps, DennCad, Uninstall.

DennCad builds a drawing and a material list. Check both before you order or build.
"@ | Set-Content -Path (Join-Path $Stage "README.txt") -Encoding UTF8

    Write-Step "Compile staged sources"
    & $python -m compileall -q $Stage
    if ($LASTEXITCODE -ne 0) { throw "compileall failed" }
    Get-ChildItem $Stage -Recurse -Directory -Filter "__pycache__" |
        Remove-Item -Recurse -Force

    Test-PackagedRuntime $Stage $python
}

Write-Step "Refresh application files in stage"
if (-not (Test-Path (Join-Path $Stage "python\python.exe"))) {
    throw "stage python is missing. Run without -SkipStage once."
}
Copy-AppPayload $Stage
Test-PackagedRuntime $Stage $python
@"
DennCad $AppVersion
Publisher: $Publisher

What was installed
------------------
This folder is the Windows app:
  python\          Official CPython $PyVersion embeddable runtime, PySide6, numpy, and moderngl/glcontext (DennGL)
  *.py             DennCad source
  Launch.vbs       Start the app (pythonw.exe, no console)
  Launch.cmd       Start with a console (for errors)
                   Both set PYTHONDONTWRITEBYTECODE so Program Files stays read-only
  icon.ico
  DennCad-Manual.pdf   Help, DennCad Manual
  privacy.html         Help, Privacy. The program collects no data.
  samples\             Garage, deck, and a small house. No client names.
  PYTHON_VERSION.txt

How to launch
-------------
Start Menu or Desktop: DennCad
or double-click Launch.vbs in:
  %ProgramFiles%\DennCad\

Drawings
--------
Projects save as .acad from File, Save. A double-clicked .acad opens in DennCad.
Nothing in this folder is a secret. Plans stay where you save them.

How to uninstall
----------------
Windows Settings, Apps, Installed apps, DennCad, Uninstall.

DennCad builds a drawing and a material list. Check both before you order or build.
These estimates and code tables are guides only. Check them against the local building code before you order or build.
"@ | Set-Content -Path (Join-Path $Stage "README.txt") -Encoding UTF8

Write-Step "Download WiX 3.14 binaries"
$wixZip = Join-Path $Cache "wix314-binaries.zip"
Download-File $WixUrl $wixZip
if (-not (Test-Path (Join-Path $WixDir "candle.exe"))) {
    Expand-Archive -Path $wixZip -DestinationPath $WixDir -Force
}

$heat = Join-Path $WixDir "heat.exe"
$candle = Join-Path $WixDir "candle.exe"
$light = Join-Path $WixDir "light.exe"
if (-not (Test-Path $heat)) { throw "WiX heat.exe missing" }

Write-Step "Drop app __pycache__ so heat does not ship it"
Get-ChildItem $Stage -Recurse -Directory -Filter "__pycache__" |
    Where-Object { $_.FullName -notmatch '\\python\\' } |
    Remove-Item -Recurse -Force

Write-Step "Harvest staged files (WiX heat)"
$filesWxs = Join-Path $Pack "AppFiles.wxs"
& $heat dir $Stage -nologo -cg AppFiles -gg -g1 -sfrag -srd -sreg -scom `
    -dr INSTALLFOLDER -arch x64 -var var.StageDir -out $filesWxs
if ($LASTEXITCODE -ne 0) { throw "heat failed" }

$wxsText = Get-Content $filesWxs -Raw
if ($wxsText -notmatch 'Win64="yes"') {
    $wxsText = $wxsText -replace '<Component ', '<Component Win64="yes" '
    Set-Content -Path $filesWxs -Value $wxsText -Encoding UTF8
}

Write-Step "Compile and link MSI"
$icon = Join-Path $Root "icon.ico"
$license = Join-Path $Pack "License.rtf"
$objDir = Join-Path $Pack "obj"
if (Test-Path $objDir) { Remove-Item -Recurse -Force $objDir }
New-Item -ItemType Directory -Force -Path $objDir | Out-Null

& $candle -nologo -arch x64 `
    "-dStageDir=$Stage" `
    "-dIconFile=$icon" `
    "-dLicenseFile=$license" `
    -ext WixUIExtension `
    -out "$objDir\\" `
    (Join-Path $Pack "Product.wxs") `
    $filesWxs
if ($LASTEXITCODE -ne 0) { throw "candle failed" }

$wixobj = @(Get-ChildItem $objDir -Filter *.wixobj | ForEach-Object { $_.FullName })
if (Test-Path $MsiOut) { Remove-Item $MsiOut -Force }

# Per-machine Program Files plus Start Menu and Desktop shortcuts trip ICE38/43/57.
& $light -nologo -spdb `
    -ext WixUIExtension `
    -sice:ICE38 -sice:ICE43 -sice:ICE57 `
    -out $MsiOut `
    $wixobj
if ($LASTEXITCODE -ne 0) { throw "light failed - MSI not produced" }
if (-not (Test-Path $MsiOut)) { throw "MSI missing after light: $MsiOut" }

Write-Step "Done (unsigned until sign_msi.ps1)"
Get-Item $MsiOut | Format-List FullName, Length, LastWriteTime
Write-Host "Python $PyVersion embeddable amd64"
Write-Host "Install folder: %ProgramFiles%\DennCad\"
Write-Host "Launch: Start Menu / Desktop shortcut to Launch.vbs to pythonw.exe main.py"
