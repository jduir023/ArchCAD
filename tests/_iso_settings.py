"""Test-harness QSettings isolation (never used by the real app).

On Windows QSettings("DennTech", "DennCad") and the default QSettings() are
the registry (HKCU\\Software\\DennTech\\DennCad), which no USERPROFILE /
APPDATA redirect reaches. Test runs bumped the owner's review_launches and
last_file_dir. install() points every QSettings at an INI under the
(redirected) APPDATA instead:

- QSettings.setDefaultFormat(IniFormat) + setPath(IniFormat, User/System).
- PySide6.QtCore.QSettings is swapped for a subclass that maps the
  org/app form and NativeFormat to IniFormat (org/app is always native).

Call it before any DennCad module does ``from PySide6.QtCore import
QSettings``. If APPDATA still points at the owner's real profile, a fresh
temp dir is used, so a test run can never fall back to the registry.
"""
from __future__ import annotations

import os
import tempfile

_DIR = None


def _settings_dir() -> str:
    appdata = os.environ.get('APPDATA', '')
    owner = os.path.normcase(os.path.expanduser('~'))
    real = os.path.normcase(os.path.join(os.environ.get('SystemDrive', 'C:') + os.sep,
                                         'Users', os.environ.get('USERNAME', ''), 'AppData'))
    if not appdata or os.path.normcase(appdata).startswith(real):
        return tempfile.mkdtemp(prefix='denncad-test-settings-')
    d = os.path.join(appdata, 'DennCad-test-settings')
    os.makedirs(d, exist_ok=True)
    return d


def install() -> str:
    """Redirect QSettings to INI files. Idempotent; returns the INI root."""
    global _DIR
    import PySide6.QtCore as QtCore
    base = QtCore.QSettings
    if getattr(base, '_denncad_iso', False):
        return _DIR
    _DIR = _settings_dir()
    F, S = base.Format, base.Scope
    base.setDefaultFormat(F.IniFormat)
    base.setPath(F.IniFormat, S.UserScope, _DIR)
    base.setPath(F.IniFormat, S.SystemScope, os.path.join(_DIR, 'system'))

    class QSettings(base):
        _denncad_iso = True

        def __init__(self, *a, **k):
            if (a and isinstance(a[0], str) and not k and len(a) <= 2
                    and all(isinstance(x, str) for x in a)):
                if len(a) == 1 and a[0].lower().endswith('.ini'):
                    super().__init__(a[0], F.IniFormat)
                    return
                super().__init__(F.IniFormat, S.UserScope, *a)
                return
            if len(a) >= 2 and isinstance(a[0], S):
                super().__init__(F.IniFormat, *a, **k)
                return
            if a and a[0] == F.NativeFormat:
                a = (F.IniFormat,) + tuple(a[1:])
            super().__init__(*a, **k)

    QSettings._denncad_iso_dir = _DIR
    QtCore.QSettings = QSettings
    return _DIR
