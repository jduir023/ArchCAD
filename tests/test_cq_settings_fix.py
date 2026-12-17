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
    # Colonial walk carry-over 1: an odd angle on a hosted opening asks to Detach (No keeps it).
    monkeypatch.setattr(QMessageBox, 'question',
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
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
    assert win._prop_rotation.isEnabled()              # N5: takes input; only 180 flips it on the wall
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


# -- S2 / S3 / S4 --------------------------------------------------------------------------------

def _wall(win, **kw):
    from items import WallItem
    w = WallItem(0, 0, 240, 0, 'exterior_6')
    for k, v in kw.items():
        setattr(w, k, v)
    win._canvas.scene().addItem(w)
    _select(win, w)
    return w


@pytest.mark.parametrize('txt', ['-5', '99999'])
def test_wall_height_refuses_bad_values_and_shows_the_stored_one(win, txt):
    w = _wall(win, height_in=108.0)
    shown = win._prop_elev_h.text()
    _type(win, win._prop_elev_h, txt)
    assert w.height_in == 108.0
    assert win._prop_elev_h.text() == shown          # back to the stored value, not -5 / 99999
    assert win._status.currentMessage()


def test_wall_height_zero_and_blank_mean_auto_and_show_it(win):
    w = _wall(win, height_in=108.0)
    for txt in ('0', ''):
        w.height_in = 108.0
        _select(win, w)
        _type(win, win._prop_elev_h, txt)
        assert w.height_in is None
        assert win._prop_elev_h.value() == 0.0


def test_wall_height_accepts_a_normal_edit_and_the_limit(win):
    w = _wall(win, height_in=108.0)
    _type(win, win._prop_elev_h, "10'")
    assert abs(w.height_in - 120.0) < 1e-6
    _type(win, win._prop_elev_h, "30'")
    assert abs(w.height_in - 360.0) < 1e-6
    _type(win, win._prop_elev_h, "31'")
    assert abs(w.height_in - 360.0) < 1e-6


def _roof(win, **kw):
    from items import RoofItem
    r = RoofItem(240, 120, 6)
    for k, v in kw.items():
        setattr(r, k, v)
    win._canvas.scene().addItem(r)
    _select(win, r)
    return r


@pytest.mark.parametrize('field', ['_prop_elev_h', '_prop_overhang', '_prop_ridge_at'])
@pytest.mark.parametrize('txt', ['-5', '99999'])
def test_roof_fields_refuse_bad_values_and_show_the_stored_one(win, field, txt):
    r = _roof(win, peak_in=96.0, overhang_in=12.0, ridge_at=0.25)
    before = (r.peak_in, r.overhang_in, r.ridge_at)
    box = getattr(win, field)
    shown = box.text()
    _type(win, box, txt)
    assert (r.peak_in, r.overhang_in, r.ridge_at) == before
    assert box.text() == shown


def test_ridge_at_is_never_stored_as_a_huge_fraction(win):
    r = _roof(win)
    _type(win, win._prop_ridge_at, '99999')
    assert r.ridge_at is None or r.ridge_at <= 2.0
    _type(win, win._prop_ridge_at, "20'")           # 240 in from the front eave on a 240 in span
    assert r.ridge_at is not None and 0.0 < r.ridge_at <= 2.0


def test_wall_length_has_a_limit(win):
    w = _wall(win)
    _type(win, win._prop_line_length, '99999')
    assert abs(w.line().length() - 240.0) < 1e-6
    assert win._prop_line_length.text() == "20'"
    _type(win, win._prop_line_length, "30'")
    assert abs(w.line().length() - 360.0) < 1e-6


# -- S5 ------------------------------------------------------------------------------------------

def test_deck_height_zero_is_explained(win):
    from items import RoomItem
    r = RoomItem.from_dict({'type': 'room', 'id': 'd', 'x': 0, 'y': 240, 'w': 192, 'h': 144,
                            'label': '', 'kind': 'Deck', 'deck_height_in': 40})
    win._canvas.scene().addItem(r)
    _select(win, r)
    win._status.clearMessage()
    win._prop_deck_height.setText('0')
    win._prop_commit_deck_height()
    assert r.deck_height_in == 0.0
    assert 'at grade' in win._status.currentMessage()
    win._status.clearMessage()
    win._prop_deck_height.setText("4'")
    win._prop_commit_deck_height()
    assert abs(r.deck_height_in - 48.0) < 0.01
    assert 'at grade' not in win._status.currentMessage()


# -- O1 ------------------------------------------------------------------------------------------

def test_3d_dims_panel_on_a_rooms_only_drawing_shows_the_real_size(win):
    import edit3d
    from items import RoomItem
    r = RoomItem.from_dict({'type': 'room', 'id': 'h', 'x': 0, 'y': 0, 'w': 360, 'h': 240,
                            'label': 'Living'})
    win._canvas.scene().addItem(r)
    L, W, H = edit3d.structure_dims_ft(win)
    assert abs(L - 30.0) < 1e-6 and abs(W - 20.0) < 1e-6 and H > 2.0
