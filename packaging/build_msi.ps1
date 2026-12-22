#Requires -Version 5.1
param([switch]$SkipStage)
<#
  Build dist\denncad-setup.msi
  Embeddable CPython 3.14.4 + PySide6 + numpy + Launch.vbs. Not a frozen .exe.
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
            Copy-Item $src (Join-Path $StageDir $dir) -Recurse -Force
        }
    }
    # dev-only files inside the copied trees: not shipped (QB asset baker, run by hand)
    $devOnlyFiles = @("denngl_passes\veg_lib\bake.py")
    foreach ($rel in $devOnlyFiles) {
        $p = Join-Path $StageDir $rel
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force }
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
        "winrt-Windows.Services.Store==3.2.1" "winrt-Windows.Foundation==3.2.1"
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
  python\          Official CPython $PyVersion embeddable runtime, PySide6, and numpy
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

    Write-Step "Smoke import with staged runtime"
    $env:QT_QPA_PLATFORM = "offscreen"
    $env:PYTHONPATH = $Stage
    & $python -c "import sys; sys.path.insert(0, r'$Stage'); import numpy, PySide6; from PySide6.QtWidgets import QApplication; import app_defaults, settings_dialog, fixture3d, viewer3d, estimator, mainwindow, store_license; app = QApplication([]); faces = []; fixture3d.build_placed(faces, 'fridge_std', 'Fridge', 'Kitchen Appliances', 36, 30, 0, 0, 0, 1, 96, None); print('ok', numpy.__version__, len(faces), 'guides' in app_defaults.DISCLAIMER.lower(), '$29' in store_license.PROMPT)"
    if ($LASTEXITCODE -ne 0) { throw "staged import smoke failed" }
    Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
    Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
}

Write-Step "Refresh application files in stage"
if (-not (Test-Path (Join-Path $Stage "python\python.exe"))) {
    throw "stage python is missing. Run without -SkipStage once."
}
Copy-AppPayload $Stage
@"
DennCad $AppVersion
Publisher: $Publisher

What was installed
------------------
This folder is the Windows app:
  python\          Official CPython $PyVersion embeddable runtime, PySide6, and numpy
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
