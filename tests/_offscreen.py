"""Shared offscreen setup for CQ FAIL tests."""
import os
import sys
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.argv = ['archcad']

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import qt_compat  # noqa: F401  PySide6 shims; load before any item code
from PySide6.QtWidgets import QApplication
import store_license

store_license.force(False)
store_license.suppress_prompt(True)

_app = None


def app():
    global _app
    inst = QApplication.instance()
    if inst is None:
        inst = QApplication(sys.argv)
    _app = inst
    return inst


def dispose_window(w):
    """Tear a MainWindow / dialog made by a test down in the order Qt expects (Windows access violation
    fix, BUG-6f760a3-4): hide it first (closeEvent then never prompts), stop the dxbc compile worker,
    close it, deleteLater, and let the event loop run the deferred delete and any posted events before
    the next test constructs another window.  Safe to call twice and on an already-deleted widget."""
    from PySide6.QtCore import QCoreApplication, QEvent
    try:
        import d3d_shader_cache as dsc
        dsc.stop_background_compile(join=True, timeout=3.0)
    except Exception:
        pass
    try:
        if hasattr(w, 'hide'):
            w.hide()
        w.close()
        w.deleteLater()
    except RuntimeError:                      # the C++ object is already gone
        return
    finally:
        inst = QApplication.instance()
        if inst is not None:
            inst.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            inst.processEvents()
        # Finalise the dropped wrappers here, at a known point, not inside the next MainWindow()
        # constructor where a cyclic collection would otherwise run their C++ teardown.
        import gc
        gc.collect()
        if inst is not None:
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
