"""Modal-safe calls for the live harnesses (live_ps6.py; same pattern for CQ's live_dgl.py).

Why: open_scene() used to call discard_boxes() only *after* WIN._start_pole() returned.
_start_pole() asks Save/Discard/Cancel through the static QMessageBox.question() when the
drawing is dirty, and that call runs its own nested event loop, so it never returned and the
cleanup after it never ran.  picks High stalled that way once on 9461ec0 (finishes 40/61, then
polebarn until the watchdog's rc 9).  The rerun had a clean drawing, so no box and a pass.

call_dismissing() runs fn with a short repeating QTimer that answers any visible QMessageBox
(Discard, else Cancel).  Timers on the GUI thread also fire inside the box's nested loop,
so the call returns and the harness moves on.
"""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox


def dismiss_boxes(app=None):
    """Click Discard (else Cancel) on every visible QMessageBox; returns how many were answered."""
    app = app or QApplication.instance()
    n = 0
    for box in list(app.topLevelWidgets()) if app is not None else ():
        if isinstance(box, QMessageBox) and box.isVisible():
            btn = box.button(QMessageBox.StandardButton.Discard) or box.button(
                QMessageBox.StandardButton.Cancel)
            if btn is not None:
                btn.click()
                n += 1
    return n


def call_dismissing(fn, *args, app=None, interval_ms=50, **kw):
    """fn(*args, **kw) with modal message boxes answered while it runs (and once after)."""
    app = app or QApplication.instance()
    timer = QTimer()
    timer.setInterval(int(interval_ms))
    timer.timeout.connect(lambda: dismiss_boxes(app))
    timer.start()
    try:
        return fn(*args, **kw)
    finally:
        timer.stop()
        dismiss_boxes(app)
