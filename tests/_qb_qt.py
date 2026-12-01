"""QB test Qt hygiene (QB-15x14).  pytest never runs a Qt event loop, so deleteLater() alone
never fires: every widget the app retires with setParent(None) + deleteLater() (the estimator's
est_room_row / est_open_row rows on each new/open/preset) and every closed window stays alive as
a hidden top-level for the rest of the session (12.5k after a reverse full run; the first
QMessageBox then took ~6 s).  flush_deletes() runs the pending DeferredDelete events, exactly what
the app's event loop does between events; nothing that was not already scheduled is deleted."""
from __future__ import annotations


def flush_deletes():
    try:
        from PySide6.QtCore import QCoreApplication, QEvent
    except Exception:
        return
    if QCoreApplication.instance() is None:
        return
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def close_and_delete(w):
    """close() + deleteLater() + flush: the window really goes away inside the test."""
    if w is None:
        return
    try:
        w.close()
        w.deleteLater()
    except RuntimeError:          # already deleted on the C++ side
        return
    flush_deletes()


def top_level_count(object_names=None):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        return 0
    tops = app.topLevelWidgets()
    if object_names is None:
        return len(tops)
    return sum(1 for w in tops if w.objectName() in object_names)
