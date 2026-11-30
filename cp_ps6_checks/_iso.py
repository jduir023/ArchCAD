"""Isolation + binding guard for CP's PySide6 3D checks (cp-ps6-3d).

Every check process calls isolate(tag) BEFORE importing Qt or any DennCad
module.  It redirects USERPROFILE, HOME, LOCALAPPDATA, APPDATA, TEMP and TMP
(plus DENNCAD_SHADER_CACHE_DIR) into .cp_scratch/iso/<tag> under this
worktree, points QSettings at an INI file there (on Windows QSettings is the
registry, which no env var redirects), and blocks PyQt6 so the two bindings
can never mix in one process.
After QApplication exists, assert_isolated(app) aborts unless Qt's
CacheLocation is inside the scratch dir and not the owner's
%LOCALAPPDATA%\\DennTech\\DennCad.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

WT = Path(__file__).resolve().parents[1]
SCRATCH = WT / '.cp_scratch'
TESTTREE = SCRATCH / 'testtree'
RESULTS = SCRATCH / 'results'
_ROOT = None


def isolate(tag, fresh=True):
    global _ROOT
    root = SCRATCH / 'iso' / tag
    if fresh and root.exists():
        shutil.rmtree(root, ignore_errors=True)
    local = root / 'AppData' / 'Local'
    roam = root / 'AppData' / 'Roaming'
    tmp = local / 'Temp'
    cache = root / 'shader-cache'
    for d in (local, roam, tmp, cache):
        d.mkdir(parents=True, exist_ok=True)
    # Remember the owner's real folders once, for the leak check only.
    if not os.environ.get('DENNCAD_OWNER_USERPROFILE'):
        os.environ['DENNCAD_OWNER_USERPROFILE'] = os.environ.get('USERPROFILE', '')
        os.environ['DENNCAD_OWNER_LOCALAPPDATA'] = os.environ.get('LOCALAPPDATA', '')
        os.environ['DENNCAD_OWNER_APPDATA'] = os.environ.get('APPDATA', '')
        os.environ['DENNCAD_OWNER_TEMP'] = os.environ.get('TEMP', '')
    os.environ.update({
        'USERPROFILE': str(root), 'HOME': str(root),
        'LOCALAPPDATA': str(local), 'APPDATA': str(roam),
        'TEMP': str(tmp), 'TMP': str(tmp),
        'DENNCAD_SHADER_CACHE_DIR': str(cache),
        'PYTHONDONTWRITEBYTECODE': '1',
    })
    sys.dont_write_bytecode = True
    block_pyqt()
    _ROOT = root
    isolate_settings(root)
    return root


def isolate_settings(root, seed=True):
    """QSettings() -> INI under the scratch dir, never HKCU\\Software\\DennTech."""
    from PySide6.QtCore import QSettings
    ini = root / 'settings'
    ini.mkdir(parents=True, exist_ok=True)
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(ini))
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.SystemScope, str(ini / 'system'))
    _redirect_org_app_settings()
    if seed:
        s = QSettings(str(ini / 'DennTech' / 'DennCad.ini'), QSettings.Format.IniFormat)
        s.setValue('disclaimer_seen', True)
        s.setValue('review_prompt_seen', True)
        s.sync()
    return ini


def _redirect_org_app_settings():
    """QSettings("DennTech", "DennCad") (org/app form) is always NativeFormat,
    i.e. HKCU on Windows, whatever setDefaultFormat says (store_license and
    canvas use that form).  Swap PySide6.QtCore.QSettings for a subclass that
    maps the org/app form to IniFormat, so it lands under setPath() above.
    Must run before app modules do `from PySide6.QtCore import QSettings`."""
    import PySide6.QtCore as QtCore
    base = QtCore.QSettings
    if getattr(base, '_cp_iso', False):
        return

    class IsoSettings(base):
        _cp_iso = True

        def __init__(self, *a, **k):
            if a and isinstance(a[0], str) and not k and (
                    len(a) == 1 or (len(a) == 2 and isinstance(a[1], str))):
                if len(a) == 1 and a[0].lower().endswith('.ini'):
                    super().__init__(*a)
                    return
                super().__init__(base.Format.IniFormat, base.Scope.UserScope, *a)
                return
            if (len(a) >= 2 and isinstance(a[0], base.Scope)):
                super().__init__(base.Format.IniFormat, *a, **k)
                return
            if a and a[0] == base.Format.NativeFormat:
                a = (base.Format.IniFormat,) + tuple(a[1:])
            super().__init__(*a, **k)

    IsoSettings.__name__ = IsoSettings.__qualname__ = 'QSettings'
    QtCore.QSettings = IsoSettings


def owner_registry_snapshot():
    """Read-only dump of HKCU\\Software\\DennTech\\DennCad (all subkeys)."""
    try:
        import winreg
    except ImportError:
        return {}
    out = {}

    def walk(path):
        try:
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ)
        except OSError:
            return
        with k:
            i = 0
            while True:
                try:
                    n, v, t = winreg.EnumValue(k, i)
                except OSError:
                    break
                out[path + '\\' + n] = repr((v, t))
                i += 1
            i = 0
            subs = []
            while True:
                try:
                    subs.append(winreg.EnumKey(k, i))
                except OSError:
                    break
                i += 1
        for sk in subs:
            walk(path + '\\' + sk)
    walk(r'Software\DennTech\DennCad')
    return out


def block_pyqt():
    """Make `import PyQt6` (and PyQt5 / sip) fail in this process."""
    for name in ('PyQt6', 'PyQt5', 'sip'):
        sys.modules[name] = None


def owner_cache_dir():
    owner = os.environ.get('DENNCAD_OWNER_LOCALAPPDATA', '')
    return os.path.join(owner, 'DennTech', 'DennCad') if owner else ''


def assert_isolated(app):
    from PySide6.QtCore import QStandardPaths
    app.setApplicationName('DennCad')
    app.setOrganizationName('DennTech')
    loc = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation) or ''
    n = lambda p: os.path.normcase(os.path.abspath(p))
    owner = owner_cache_dir()
    assert loc, 'no CacheLocation'
    assert owner, 'owner LOCALAPPDATA unknown'
    assert not (n(loc) == n(owner) or n(loc).startswith(n(owner) + os.sep)), loc
    assert _ROOT is not None and n(loc).startswith(n(str(_ROOT)) + os.sep), loc
    import d3d_shader_cache as dsc
    dsc.assert_cache_location_isolated()
    assert 'PyQt6' not in {k for k, v in sys.modules.items() if v is not None}
    return loc


def use_tree(path=None):
    """Import DennCad modules from `path` (default: this worktree itself)."""
    p = str(path or WT)
    sys.path.insert(0, p)
    os.chdir(p)

