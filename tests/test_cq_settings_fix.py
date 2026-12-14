"""Wren settings sweep (7b358c2): S1 rotation keeps an opening hosted, S2/S3 bad or huge
Properties values are refused and the stored value comes back, S4 ridge limit, S5 deck
height 0 is explained, O1 the 3D dimensions panel on a rooms-only drawing."""
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QMessageBox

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


def _select(win, item):
    win._canvas.scene().clearSelection()
    item.setSelected(True)
    app().processEvents()


def _type(win, box, text, commit=None):
    box.setText(text)
    box.editingFinished.emit()
    app().processEvents()
    app().processEvents()


def _hosted(win, cls, width, x=100, wall_kw=None):
    from items import WallItem
    w = WallItem(0, 0, 240, 0, 'exterior_6')
    win._canvas.scene().addItem(w)
    it = cls(width)
    win._canvas.scene().addItem(it)
    hit = win._canvas._nearest_wall_hit(QPointF(x, 2))
    assert hit is not None
    win._canvas._place_opening_on_wall(it, hit, width)
    assert it.wall_id == w.item_id
    return w, it


# -- S1 ------------------------------------------------------------------------------------------

@pytest.mark.parametrize('kind', ['door', 'window'])
def test_rotation_field_keeps_a_hosted_opening_on_its_wall(win, kind):
    from items import DoorItem, WindowItem
    w, it = _hosted(win, DoorItem if kind == 'door' else WindowItem, 36)
    off = it.offset_in
    _select(win, it)
    assert not win._prop_rotation.isEnabled()          # follows the wall
    win._prop_rotation.setValue(0.0)
    win._prop_commit_rotation()                         # even a typed 0
    win._prop_rotation.setValue(45.0)
    win._prop_commit_rotation()
    assert it.wall_id == w.item_id
    assert it.offset_in == off
    assert it.to_dict().get('wall_id') == w.item_id


def test_rotation_field_still_rotates_a_free_door(win):
    from items import DoorItem
    d = DoorItem(36)
    win._canvas.scene().addItem(d)
    _select(win, d)
    assert win._prop_rotation.isEnabled()
    win._prop_rotation.setValue(90.0)
    win._prop_commit_rotation()
    assert abs(d.rotation() - 90.0) < 1e-6


