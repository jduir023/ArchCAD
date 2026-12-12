"""Session teardown: join the dxbc-compile worker and exit before
Qt/RHI static destructors can AV the process (0xC0000005, no Python
frame) after a green pytest run. Do not shiboken6.delete dialogs here.
"""
from __future__ import annotations

import atexit
import os
import tempfile

# pytest-qt / Qt binding pin. Offscreen unless a caller already set a platform.
os.environ.setdefault('QT_API', 'pyside6')
os.environ.setdefault('PYTEST_QT_API', 'pyside6')
# Always offscreen for the suite: a QT_QPA_PLATFORM left over in the shell (windows, a GUI-driver run)
# would make every MainWindow a real native window and create GL / D3D contexts on the GPU, which is
# where the Windows pytest crashed (BUG-6f760a3-4).  DENNCAD_PYTEST_REAL_GUI=1 opts out on purpose.
if os.environ.get('DENNCAD_PYTEST_REAL_GUI', '').strip() != '1':
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
else:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

# QSettings -> INI under the redirected APPDATA, never HKCU (test-only).
from tests._iso_settings import install as _iso_settings_install  # noqa: E402
_iso_settings_install()

import qt_compat  # noqa: F401  PySide6 shims; load before any item code

# Isolate Qt caches before any test can construct QApplication. Quick 3D
# writes qsbc to CacheLocation under LOCALAPPDATA regardless of the
# DENNCAD_SHADER_CACHE_DIR / QT_* variables alone.
if not os.environ.get('DENNCAD_SHADER_CACHE_DIR', '').strip():
    os.environ['DENNCAD_SHADER_CACHE_DIR'] = tempfile.mkdtemp(
        prefix='denncad-pytest-isol-')
try:
    import d3d_shader_cache as _dsc
    _dsc.isolate_qt_caches()
except Exception:
    pass


def _stop_dxbc_worker():
    try:
        import d3d_shader_cache as dsc
        dsc.stop_background_compile(join=True, timeout=3.0)
    except Exception:
        pass


atexit.register(_stop_dxbc_worker)

# CQ int6: per-test top-level widget reaper for every test dir (root test_*.py, tests/, cp_ps6_checks/).
from tests.conftest import _cq_reap_top_levels  # noqa: E402,F401




def _log_pyqt6_modules():
    """If PS6_CHECK_PYQT is set, report leftover PyQt6 modules (QB port check)."""
    if not os.environ.get('PS6_CHECK_PYQT', '').strip():
        return
    import sys
    mods = sorted(m for m in sys.modules if m == 'PyQt6' or m.startswith('PyQt6.'))
    line = 'PYQT6_IN_MODULES: ' + (','.join(mods) if mods else 'NONE')
    print(line, flush=True)
    dest = os.environ.get('PS6_CHECK_PYQT_LOG', '').strip()
    if dest:
        try:
            with open(dest, 'w', encoding='utf-8', newline='\n') as fh:
                fh.write(line + '\n')
        except Exception:
            pass

def pytest_sessionfinish(session, exitstatus):
    _stop_dxbc_worker()
    try:
        tr = session.config.pluginmanager.get_plugin('terminalreporter')
        if tr is not None:
            passed = len(tr.stats.get('passed', []))
            failed = len(tr.stats.get('failed', []))
            print('===== %s passed, %s failed, exitstatus %s =====' % (
                passed, failed, int(exitstatus or 0)), flush=True)
    except Exception:
        pass
    _log_pyqt6_modules()
    _hard_exit(int(exitstatus or 0))


def _hard_exit(code):
    """Leave without DLL_PROCESS_DETACH. os._exit still runs ExitProcess,
    whose Qt / RHI / driver static destructors were the access violation
    printed after a green session."""
    import sys
    for s in (sys.stdout, sys.stderr):
        try:
            s.flush()
        except Exception:
            pass
    if os.name == 'nt':
        try:
            import ctypes
            k = ctypes.windll.kernel32
            k.GetCurrentProcess.restype = ctypes.c_void_p
            k.TerminateProcess.argtypes = (ctypes.c_void_p, ctypes.c_uint)
            k.TerminateProcess(k.GetCurrentProcess(), ctypes.c_uint(code & 0xFFFFFFFF))
        except Exception:
            pass
    os._exit(code)
