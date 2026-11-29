"""Session teardown: join the dxbc-compile worker before the interpreter
exits, so pytest does not die with 0xC0000005. Dialogs are closed by
tests and MainWindow.closeEvent; do not sip.delete them from here.
"""
from __future__ import annotations

import atexit


def _stop_dxbc_worker():
    try:
        import d3d_shader_cache as dsc
        dsc.stop_background_compile(join=True, timeout=3.0)
    except Exception:
        pass


atexit.register(_stop_dxbc_worker)


def pytest_sessionfinish(session, exitstatus):
    _stop_dxbc_worker()