# DennCad Windows MSI

64-bit per-machine WiX installer. It ships official CPython 3.14.4 embeddable, PySide6 6.11.0, and numpy 2.4.4. Launch.vbs starts `python\pythonw.exe main.py` and sets `PYTHONDONTWRITEBYTECODE` so a standard user does not need to write cache files under Program Files. It is not a frozen executable.

Product version is `1.0.0` in `Product.wxs` and `build_msi.ps1`. The UpgradeCode stays `A4C8E1B7-2D65-4F90-8C31-6B9E0A4D17F2`. A same-version MSI does not replace an installed copy. Bump both version strings together.

## Build

```
powershell -NoProfile -ExecutionPolicy Bypass -File .\packaging\build_msi.ps1
```

Output: `dist\denncad-setup.msi`.

The stage is an allow-list of the app modules plus `icon.ico` and `logo.png`. It leaves out `_vps_merge`, smoke tests, backups, audits, logs, and `.acad` drawings.

`-SkipStage` re-links an existing `packaging\stage` without downloading Python again.

## Sign

The build is unsigned. Plug in the SafeNet token, unlock it, then:

```
powershell -NoProfile -ExecutionPolicy Bypass -File .\packaging\sign_msi.ps1
```

That uses the Joey D Dennison Sectigo certificate already used for the other DennTech MSIs. The script does not contain the PIN. Do not export a PFX.

## Install

Default folder: `%ProgramFiles%\DennCad\`. Start Menu and Desktop shortcuts open Launch.vbs. A `.acad` file opens in DennCad. Uninstall from Settings, Apps.
