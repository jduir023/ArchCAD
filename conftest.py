"""Session teardown: join the dxbc-compile worker and exit before
Qt/RHI static destructors can AV the process (0xC0000005, no Python
frame) after a green pytest run. Do not sip.delete dialogs here.
"""
from __future__ import annotations

import atexit
import os
import tempfile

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
    os._exit(int(exitstatus or 0))
