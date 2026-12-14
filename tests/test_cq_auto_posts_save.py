"""Auto-fill Posts settings (spacing, post size, skip existing) are saved with the drawing and
come back when it is opened (Wren pass 2 obs)."""
import json

import pytest
from PySide6.QtWidgets import QDialog, QDoubleSpinBox, QComboBox, QCheckBox, QMessageBox

from tests._offscreen import app


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv('DENNCAD_DEFAULTS', str(tmp_path / 'defaults.json'))
    for n in ('information', 'warning', 'critical'):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    from mainwindow import MainWindow
    w = MainWindow()
    w.resize(1600, 900)
    w.show()
    qapp.processEvents()
    yield w
    w._canvas._undo_stack.setClean()
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _drive(monkeypatch, sx=None, sy=None, size_label=None, skip=None):
    seen = {}

    def fake_exec(self):
        boxes = self.findChildren(QDoubleSpinBox)
        # order: X, Y, width, depth, spacing across, spacing down
        seen['defaults'] = (boxes[4].value(), boxes[5].value(),
                            self.findChildren(QComboBox)[0].currentText(),
                            self.findChildren(QCheckBox)[0].isChecked())
        if sx is not None:
            boxes[4].setValue(sx)
        if sy is not None:
            boxes[5].setValue(sy)
        if size_label is not None:
            cb = self.findChildren(QComboBox)[0]
            cb.setCurrentIndex(cb.findText(size_label))
        if skip is not None:
            self.findChildren(QCheckBox)[0].setChecked(skip)
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog, 'exec', fake_exec)
    return seen


def test_auto_fill_posts_settings_save_with_the_drawing(win, monkeypatch, tmp_path):
    seen = _drive(monkeypatch, sx=10.0, sy=6.0, size_label='6x6', skip=False)
    win._act_auto_posts()
    assert seen['defaults'][:2] == (8.0, 8.0)
    ap = win._canvas._auto_posts
    assert ap == {'spacing_x_ft': 10.0, 'spacing_y_ft': 6.0, 'post_size_in': 5.5,
                  'skip_existing': False}
    assert win._canvas.project_dict()['auto_posts'] == ap
    # save, reset, reopen: the settings come back and the dialog starts from them
    path = str(tmp_path / 'posts.acad')
    win._canvas.project_path = path
    assert win._canvas.save_project()
    assert json.load(open(path, encoding='utf-8'))['auto_posts'] == ap
    win._canvas.new_project()
    assert win._canvas._auto_posts is None
    assert win._canvas.open_project(path)
    assert win._canvas._auto_posts == ap
    seen = _drive(monkeypatch)
    win._act_auto_posts()
    assert seen['defaults'] == (10.0, 6.0, '6x6', False)


def test_a_drawing_with_no_saved_settings_keeps_the_old_defaults(win, monkeypatch, tmp_path):
    assert 'auto_posts' not in win._canvas.project_dict()
    seen = _drive(monkeypatch)
    win._act_auto_posts()
    assert seen['defaults'] == (8.0, 8.0, '4x4', True)


def test_bad_saved_settings_are_ignored():
    from canvas import _auto_posts_clean
    assert _auto_posts_clean(None) is None
    assert _auto_posts_clean({'spacing_x_ft': 'x', 'post_size_in': 99}) is None
    assert _auto_posts_clean({'spacing_x_ft': 5, 'skip_existing': 'no'}) == {'spacing_x_ft': 5.0}
