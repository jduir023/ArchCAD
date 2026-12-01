"""QB-15s (qb-rend-veg): the live harness must not stall on a modal Save/Discard/Cancel box (picks High
hung on polebarn once: _start_pole() prompted while the drawing was dirty)."""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

import modal_guard  # noqa: E402
import pytest  # noqa: E402


@pytest.fixture
def qapp():
    """Local stand-in for pytest-qt's qapp (not installed in .venv-rend): the one QApplication."""
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _prompt():
    # same call shape as MainWindow._confirm_save_discard_cancel
    return QMessageBox.question(
        None, 'Unsaved Changes', 'You have unsaved changes. Save before starting a pole barn plan?',
        QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
        | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)


def _failsafe(app, seconds=5.0):
    """If the guard regresses, close the box with Cancel so the test fails instead of hanging."""
    t = QTimer()
    t.setSingleShot(True)

    def kill():
        for w in app.topLevelWidgets():
            if isinstance(w, QMessageBox) and w.isVisible():
                w.button(QMessageBox.StandardButton.Cancel).click()
    t.timeout.connect(kill)
    t.start(int(seconds * 1000))
    return t


def test_qb_modal_guard_answers_save_discard_cancel_prompt(qapp):
    app = qapp
    # CQ int4: in the full reverse-order suite ~12,500 top-level widgets from earlier tests are
    # alive and the first QMessageBox takes ~6 s to show (diag: first guard tick at 6.1 s).
    # Pay that once, untimed, so the 3 s bound measures the guard, not the first box.
    ws = _failsafe(app)
    modal_guard.call_dismissing(_prompt, app=app)
    ws.stop()
    fs = _failsafe(app)
    t0 = time.perf_counter()
    r = modal_guard.call_dismissing(_prompt, app=app)
    fs.stop()
    assert r == QMessageBox.StandardButton.Discard
    assert time.perf_counter() - t0 < 3.0


def test_qb_modal_guard_passthrough_without_box(qapp):
    app = qapp
    assert modal_guard.call_dismissing(lambda a, b=0: a + b, 2, b=3, app=app) == 5
    assert modal_guard.dismiss_boxes(app) == 0


def test_qb_live_harness_open_scene_uses_guard():
    src = (Path(__file__).resolve().parent / 'live_ps6.py').read_text(encoding='utf-8')
    body = src.split('def open_scene(', 1)[1].split('\ndef ', 1)[0]
    assert 'call_dismissing(WIN._start_pole' in body
    assert 'call_dismissing(WIN._canvas.open_project' in body
    assert "dirty=" in src.split('def run_picks(', 1)[1].split('\ndef ', 1)[0]
