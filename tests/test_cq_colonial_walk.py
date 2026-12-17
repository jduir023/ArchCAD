"""Colonial GUI walk 2026-12-16/17 (Wren, on 0d57fb8): 2 Lake house carry-overs and
11 new bugs.

Headless (offscreen) through the real window / widget paths.
"""
import json
import math
import uuid

import pytest
from PySide6.QtCore import QPointF, QPoint, Qt, QEvent
from PySide6.QtGui import QMouseEvent, QKeyEvent, QKeySequence
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import viewer3d as v3

PLAN_HEADER = {'version': 3, 'scale_ratio': 48.0, 'paper_w': 8.5, 'paper_h': 11.0,
               'layers': [{'name': 'Layer 0', 'visible': True, 'locked': False}]}

# Wren's Colonial (colonial-scratch.acad): Living 11x22 (9 ft walls), Hall 8x22, Dining
# 11x22, a 2-car Garage 20x22, a rear Patio, the 2nd floor over Living, an OHD, the
# garage-to-house door, a bifold, a pocket door, the front door, the patio door, a window.
COLONIAL = [
    {'type': 'room', 'x': -228.0, 'y': -180.0, 'w': 132.0, 'h': 264.0, 'label': 'Living',
     'height_in': 108.0},
    {'type': 'room', 'x': -96.0, 'y': -180.0, 'w': 96.0, 'h': 264.0, 'label': 'Hall'},
    {'type': 'room', 'x': 0.0, 'y': -180.0, 'w': 132.0, 'h': 264.0, 'label': 'Dining'},
    {'type': 'room', 'x': 132.0, 'y': -180.0, 'w': 240.0, 'h': 264.0, 'label': 'Garage',
     'kind': 'Garage', 'height_in': 120.0},
    {'type': 'room', 'x': -168.0, 'y': 84.0, 'w': 240.0, 'h': 96.0, 'label': '', 'kind': 'Patio'},
    {'type': 'room', 'x': -228.0, 'y': -180.0, 'w': 132.0, 'h': 264.0, 'label': 'Bedroom',
     '_story': 2, 'elev_in': 108.0},
    {'type': 'door', 'x': 156.0, 'y': -180.0, 'width': 192.0, 'height': 84.0, 'rotation': 0.0,
     'door_style': 'overhead'},
    {'type': 'door', 'x': 132.0, 'y': 16.0, 'width': 32.0, 'height': 80.0, 'rotation': -90.0},
    {'type': 'door', 'x': -96.0, 'y': -80.0, 'width': 32.0, 'height': 80.0, 'rotation': -90.0,
     'door_type': 'bifold'},
    {'type': 'door', 'x': 0.0, 'y': -81.0, 'width': 30.0, 'height': 80.0, 'rotation': 90.0,
     'door_type': 'pocket'},
    {'type': 'door', 'x': -63.0, 'y': -180.0, 'width': 30.0, 'height': 80.0, 'rotation': 0.0},
    {'type': 'door', 'x': 51.0, 'y': 84.0, 'width': 30.0, 'height': 80.0, 'rotation': 180.0},
    {'type': 'window', 'x1': -186.0, 'y1': -180.0, 'x2': -150.0, 'y2': -180.0, 'height': 36.0},
]
EST = {'building_type': 'house', 'ceiling_ht': 8, 'roof_pitch': 6}


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv('DENNCAD_DEFAULTS', str(tmp_path / 'defaults.json'))
    import canvas
    monkeypatch.setattr(canvas, 'remember_file_dir', lambda p: None)   # HKCU last_file_dir untouched
    for n in ('information', 'warning', 'critical'):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, 'question',
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    from mainwindow import MainWindow
    w = MainWindow()
    w.resize(1600, 900)
    w.show()
    qapp.processEvents()
    yield w
    w._canvas._undo_stack.setClean()
    w._est_settings_dirty = False
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _open(win, tmp_path, items=None, est=None, name='colonial.acad'):
    data = dict(PLAN_HEADER)
    data['items'] = [dict(i, id=str(uuid.uuid4())) for i in (COLONIAL if items is None else items)]
    data['estimator'] = dict(EST if est is None else est)
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding='utf-8')
    assert win._canvas.open_project(str(p))
    app().processEvents()
    return win._canvas


def _of(cv, cls):
    return [i for i in cv.scene().items() if isinstance(i, cls)]


def _mouse(cv, typ, pos, button, buttons, mods=Qt.KeyboardModifier.NoModifier):
    p = QPointF(pos)
    g = QPointF(cv.viewport().mapToGlobal(QPoint(int(p.x()), int(p.y()))))
    return QMouseEvent(typ, p, g, button, buttons, mods)


def _click(cv, scene_pt, mods=Qt.KeyboardModifier.NoModifier):
    L, NB = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    vp = cv.mapFromScene(scene_pt)
    cv.mousePressEvent(_mouse(cv, QEvent.Type.MouseButtonPress, vp, L, L, mods))
    cv.mouseReleaseEvent(_mouse(cv, QEvent.Type.MouseButtonRelease, vp, L, NB, mods))
    app().processEvents()


def _select(win, item):
    sc = win._canvas.scene()
    sc.clearSelection()
    item.setSelected(True)
    app().processEvents()
    win._on_selection_changed(sc.selectedItems())


def _room(cv, label, story=None):
    from items import RoomItem, parse_story
    return [r for r in _of(cv, RoomItem) if r.label == label
            and (story is None or parse_story(getattr(r, 'story', 1), 1) == story)][0]


def _door_at(cv, x, y):
    from items import DoorItem
    return min(_of(cv, DoorItem), key=lambda d: math.hypot(d.pos().x() - x, d.pos().y() - y))


def _type_angle(win, value):
    box = win._prop_rotation
    box.setValue(float(value))
    box.editingFinished.emit()
    app().processEvents()


def _span(item):
    """Scene end points of a door's opening (hinge .. latch), sorted."""
    w = float(item.door_width)
    a, b = item.mapToScene(0.0, 0.0), item.mapToScene(w, 0.0)
    return sorted([(round(a.x(), 2), round(a.y(), 2)), (round(b.x(), 2), round(b.y(), 2))])


# ── carry-over 1 / bug 4: Angle on a door or window that sits on a wall or room edge ──

@pytest.mark.parametrize('xy', [(-63.0, -180.0), (132.0, 16.0)])      # horizontal, vertical edge
def test_c1_half_turn_flips_a_room_edge_door_in_place(win, tmp_path, xy):
    cv = _open(win, tmp_path)
    d = _door_at(cv, *xy)
    assert win._opening_host_angle(d) is not None and not d.wall_id
    span0, rot0 = _span(d), d.rotation()
    side0 = d.mapToScene(d.door_width / 2.0, 20.0)
    _select(win, d)
    assert win._prop_rotation.singleStep() == 180.0
    _type_angle(win, rot0 + 180.0 if rot0 <= 0 else rot0 - 180.0)
    assert _span(d) == span0                                    # same stretch of wall, no slide
    assert abs(((d.rotation() - rot0) % 360.0) - 180.0) < 1e-6  # faces the other way
    side1 = d.mapToScene(d.door_width / 2.0, 20.0)
    assert math.hypot(side1.x() - side0.x(), side1.y() - side0.y()) > 30.0   # swing side flipped
    assert win._opening_host_angle(d) is not None                # still on the room edge
    cv._undo_stack.undo()
    assert _span(d) == span0 and abs(d.rotation() - rot0) < 1e-6


@pytest.mark.parametrize('xy', [(-63.0, -180.0), (132.0, 16.0)])
def test_c1_bug4_other_angles_ask_to_detach_and_never_move_the_door(win, tmp_path, monkeypatch, xy):
    cv = _open(win, tmp_path)
    d = _door_at(cv, *xy)
    span0, rot0, pos0 = _span(d), d.rotation(), QPointF(d.pos())
    asked = []

    def _no(*a, **k):
        asked.append(a[2] if len(a) > 2 else '')
        return QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, 'question', staticmethod(_no))
    _select(win, d)
    for typed in (90.0, 180.0, -90.0, 45.0):
        if min((typed - rot0) % 360.0, (rot0 - typed) % 360.0) < 1.0:
            continue
        if abs(((typed - rot0) % 360.0) - 180.0) < 1.0:
            continue
        n = len(asked)
        _type_angle(win, typed)
        assert len(asked) == n + 1 and 'Detach' in asked[-1]    # a prompt, never silent
        assert _span(d) == span0 and abs(d.rotation() - rot0) < 1e-6
        assert d.pos() == pos0
        assert abs(win._prop_rotation.value() - rot0) < 0.05      # the field shows the real angle
        assert 'Kept on its wall' in win._status.currentMessage()


def test_c1_detach_turns_about_the_centre(win, tmp_path, monkeypatch):
    cv = _open(win, tmp_path)
    d = _door_at(cv, -63.0, -180.0)
    c0 = d.mapToScene(d.door_width / 2.0, 0.0)
    monkeypatch.setattr(QMessageBox, 'question',
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    _select(win, d)
    _type_angle(win, 90.0)
    assert abs(d.rotation() - 90.0) < 1e-6
    c1 = d.mapToScene(d.door_width / 2.0, 0.0)
    assert math.hypot(c1.x() - c0.x(), c1.y() - c0.y()) < 0.5   # no 2.5 ft slide along the wall
    cv._undo_stack.undo()
    assert abs(d.rotation()) < 1e-6 and _span(d)[0] == (-63.0, -180.0)


def test_c1_wall_hosted_door_and_window_on_vertical_and_horizontal_walls(win, tmp_path):
    from items import WallItem
    from mainwindow import WALL_TYPES
    cv = _open(win, tmp_path, items=[])
    walls = (((0, 0, 240, 0), QPointF(60, 0), QPointF(180, 0)),
             ((400, 0, 400, 240), QPointF(400, 60), QPointF(400, 180)))
    for (x1, y1, x2, y2), at_door, at_win in walls:
        wall = WallItem(x1, y1, x2, y2, list(WALL_TYPES)[0])
        cv.scene().addItem(wall)
        for what, at in (('door', at_door), ('window', at_win)):
            it = cv.add_opening_at(at, what)
            assert it is not None and it.wall_id == wall.item_id

            def mid(o=it, kind=what):
                return (o.mapToScene(o.door_width / 2.0, 0) if kind == 'door'
                        else o.mapToScene(o.dx / 2.0, o.dy / 2.0))
            a0, m0 = win._opening_angle(it), mid()
            _select(win, it)
            _type_angle(win, a0 + 90.0)                          # asks (No): stays put
            assert it.wall_id == wall.item_id and abs(win._opening_angle(it) - a0) < 1e-6
            _type_angle(win, a0 + 180.0 if a0 < 0 else a0 - 180.0)   # half turn: flips in place
            assert it.wall_id == wall.item_id
            assert abs(((win._opening_angle(it) - a0) % 360.0) - 180.0) < 1.0
            m1 = mid()
            assert math.hypot(m1.x() - m0.x(), m1.y() - m0.y()) < 1.0


# ── bugs 1-2: an upper floor at Auto follows the room below; 0 / Auto goes back to Auto ──

def _type_feet(box, text):
    box.setText(text)
    box.setModified(True)
    box.editingFinished.emit()
    app().processEvents()
    app().processEvents()


def test_b1_resizing_an_auto_second_floor_room_keeps_it_on_the_room_below(win, tmp_path):
    cv = _open(win, tmp_path)
    up = _room(cv, 'Bedroom', 2)
    assert abs(up.elev_in - 108.0) < 0.5                  # stands on the 9 ft Living
    _select(win, up)
    assert win._prop_floor_hint.text().startswith('Auto')
    # widen it over Living + Hall + Dining: the largest room under it is now Dining (8 ft)
    win._prop_w.setValue(360.0)
    win._prop_commit_wh()
    app().processEvents()
    assert abs(up.rect().width() - 360.0) < 0.5
    assert abs(up.elev_in - 96.0) < 0.5
    # back to 11 ft over Living (Wren's resize): 9 ft again, still Auto, never a typed 8 ft
    win._prop_w.setValue(132.0)
    win._prop_commit_wh()
    app().processEvents()
    assert abs(up.elev_in - 108.0) < 0.5
    _select(win, up)
    assert win._prop_floor_hint.text().startswith('Auto')
    assert abs(win._prop_elev.value() - 108.0) < 0.5
    # undo walks it back with the size
    cv._undo_stack.undo()
    assert abs(up.rect().width() - 360.0) < 0.5 and abs(up.elev_in - 96.0) < 0.5


def test_b1_moving_an_auto_room_follows_the_room_below(win, tmp_path):
    cv = _open(win, tmp_path)
    up = _room(cv, 'Bedroom', 2)
    up.setPos(up.pos() + QPointF(228.0, 0.0))             # over Hall + Dining (8 ft)
    cv._undo_stack.push(__import__('mainwindow')._PropCmd('Move', lambda: None, lambda: None))
    assert abs(up.elev_in - 96.0) < 0.5
    up.setPos(up.pos() - QPointF(228.0, 0.0))
    cv._undo_stack.push(__import__('mainwindow')._PropCmd('Move', lambda: None, lambda: None))
    assert abs(up.elev_in - 108.0) < 0.5


def test_b2_zero_or_auto_in_floor_goes_back_to_auto(win, tmp_path):
    cv = _open(win, tmp_path)
    up = _room(cv, 'Bedroom', 2)
    _select(win, up)
    _type_feet(win._prop_elev, "10'")                     # typed: fixed at 10 ft
    assert abs(up.elev_in - 120.0) < 0.5 and up._elev_auto is False
    _select(win, up)
    assert win._prop_floor_hint.text().startswith('Typed')
    # a typed floor stays put when the room is resized
    win._prop_w.setValue(130.0)
    win._prop_commit_wh()
    assert abs(up.elev_in - 120.0) < 0.5
    for back in ('0', 'Auto', ''):
        _select(win, up)
        _type_feet(win._prop_elev, "10'")
        assert abs(up.elev_in - 120.0) < 0.5
        _select(win, up)
        _type_feet(win._prop_elev, back)
        assert up._elev_auto is True, back
        assert abs(up.elev_in - 108.0) < 0.5, back        # never a typed 0 in
        _select(win, up)
        assert win._prop_floor_hint.text().startswith('Auto'), back
    cv._undo_stack.undo()                                 # undo the Auto: typed 10 ft again
    assert abs(up.elev_in - 120.0) < 0.5 and up._elev_auto is False
    # Auto is saved as the height it stands at and opens as Auto again
    cv._undo_stack.redo()
    d = up.to_dict()
    assert abs(float(d['elev_in']) - 108.0) < 0.5


# ── bug 3: a bare number in Sill is inches, and the head has to fit under the wall ──

def test_b3_sill_bare_number_is_inches_and_too_high_is_refused(win, tmp_path):
    from items import WindowItem
    cv = _open(win, tmp_path)
    w = _of(cv, WindowItem)[0]
    _select(win, w)
    _type_feet(win._prop_wsill, '30')
    assert abs(w.sill_in - 30.0) < 1e-6                   # 30 in, not 30 ft (360 in)
    _select(win, w)
    assert '2' in win._prop_wsill.text() and '6' in win._prop_wsill.text()
    _type_feet(win._prop_wsill, "3' 0\"")                  # feet still work with a foot mark
    assert abs(w.sill_in - 36.0) < 1e-6
    _select(win, w)
    _type_feet(win._prop_wsill, '80')                     # 80 + 36 in window > 9 ft Living wall
    assert abs(w.sill_in - 36.0) < 1e-6                   # refused, old value kept
    msg = win._status.currentMessage()
    assert 'Sill height' in msg and 'old value was kept' in msg
    _select(win, w)
    _type_feet(win._prop_wsill, '72')                     # head exactly at the 9 ft plate: fits
    assert abs(w.sill_in - 72.0) < 1e-6
    _select(win, w)
    _type_feet(win._prop_wsill, '30')
    win._sync_open_3d(reset=False)
    z0, z1 = v3.window_z_range(w.to_dict(), 96.0)
    assert (z0, z1) == (30.0, 66.0)                        # 3D opening and glass use it


# ── bug 8: the garage-to-house door is a solid (fire-rated grade) door, no Exterior access ──

def test_b8_garage_to_house_door_opens_as_solid_and_hides_exterior_access(win, tmp_path):
    cv = _open(win, tmp_path)
    gh = _door_at(cv, 132.0, 16.0)
    assert gh.garage_to_house()
    assert gh.door_style == 'entry'                      # was saved as a plain interior door
    _select(win, gh)
    assert win._prop_dstyle.currentData() == 'entry'
    assert not win._prop_dacc_frame.isVisible()           # opens into the garage: no stoop
    assert 'R302.5.1' in win._prop_host_info.text()
    # interior room-to-room doors and the front door are unchanged
    assert not _door_at(cv, 0.0, -81.0).garage_to_house()
    front = _door_at(cv, -63.0, -180.0)
    assert not front.garage_to_house() and front.door_style == 'interior'
    _select(win, front)
    assert win._prop_dacc_frame.isVisible()               # an outside door keeps access
    # 3D: no front walk is laid out from it
    dicts = win._scene_dicts_for_3d()
    assert sum(1 for d in dicts if d.get('_garage_house')) == 1


def test_b8_door_tool_on_the_garage_wall_places_a_solid_door(win, tmp_path):
    from mainwindow import TOOL_DOOR
    items = [i for i in COLONIAL if not (i['type'] == 'door' and i.get('x') == 132.0)]
    cv = _open(win, tmp_path, items=items)
    win._set_tool(TOOL_DOOR)
    assert cv._door_style == 'interior'
    notes = []
    cv.status_notice.connect(notes.append)
    d = cv.add_opening_at(QPointF(132.0, -60.0), 'door')   # Dining / Garage edge
    assert d is not None and d.garage_to_house()
    assert d.door_style == 'entry'
    assert any('R302.5.1' in n for n in notes)
    # a plain interior door between two rooms stays interior
    d2 = cv.add_opening_at(QPointF(0.0, 40.0), 'door')     # Hall / Dining
    assert d2 is not None and d2.door_style == 'interior' and not d2.garage_to_house()


# ── bug 11: Ctrl+Z with the Angle box focused undoes the plan ──

def _ctrl_z(widget, key=Qt.Key.Key_Z):
    from PySide6.QtWidgets import QApplication
    mods = Qt.KeyboardModifier.ControlModifier
    ov = QKeyEvent(QEvent.Type.ShortcutOverride, key, mods, 'z')
    QApplication.sendEvent(widget, ov)
    assert ov.isAccepted()                                # the box does not eat it as text undo
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, mods, 'z'))
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyRelease, key, mods, 'z'))
    app().processEvents()


def test_b11_ctrl_z_in_the_angle_box_undoes_the_plan(win, tmp_path):
    cv = _open(win, tmp_path)
    d = _door_at(cv, -63.0, -180.0)
    span0 = _span(d)
    _select(win, d)
    _type_angle(win, 180.0)                               # half turn on its room edge
    assert abs(d.rotation() - 180.0) < 1e-6
    le = win._prop_rotation.lineEdit()
    le.setFocus()
    _ctrl_z(le)
    assert abs(d.rotation()) < 1e-6 and _span(d) == span0   # plan undo, from the box
    assert abs(win._prop_rotation.value()) < 0.05            # the box shows it again
    _ctrl_z(le, Qt.Key.Key_Y)                             # Ctrl+Y redoes
    assert abs(d.rotation() - 180.0) < 1e-6


def test_b11_ctrl_z_after_typing_commits_then_takes_it_back(win, tmp_path):
    cv = _open(win, tmp_path)
    up = _room(cv, 'Bedroom', 2)
    _select(win, up)
    box = win._prop_elev
    box.setFocus()
    box.setText("10'")
    box.setModified(True)
    _ctrl_z(box)
    assert abs(up.elev_in - 108.0) < 0.5                  # typed 10 ft committed, then undone
    assert up._elev_auto is True


# ── carry-over 2 and bug 10: the OHD's dashed track; Opens row on pocket / slider ──

def test_c2_dashed_ohd_track_is_not_clickable(win, tmp_path):
    from items import DoorItem
    from mainwindow import TOOL_SELECT
    cv = _open(win, tmp_path)
    win._set_tool(TOOL_SELECT)
    ohd = [d for d in _of(cv, DoorItem) if d.door_style == 'overhead'][0]
    mid = ohd.mapToScene(ohd.door_width / 2.0, 0.0)
    side = 1.0 if ohd._swing_drawn_plus_y() else -1.0
    for depth in (36.0, 60.0, 120.0):                  # on the dashed track in the garage
        p = ohd.mapToScene(ohd.door_width / 2.0, side * depth)
        assert not ohd.shape().contains(ohd.mapFromScene(p)), depth
        cv.scene().clearSelection()
        _click(cv, p)
        assert not ohd.isSelected(), depth
    cv.scene().clearSelection()
    _click(cv, mid)                                    # the opening itself still picks it
    assert ohd.isSelected()


@pytest.mark.parametrize('kind,shown', [('pocket', False), ('slider', False), ('single', True)])
def test_b10_opens_row_hidden_for_pocket_and_slider(win, tmp_path, kind, shown):
    cv = _open(win, tmp_path)
    d = _door_at(cv, 0.0, -81.0)
    if kind != 'pocket':
        d.set_kind(kind) if hasattr(d, 'set_kind') else setattr(d, 'door_type', kind)
    _select(win, d)
    assert d.kind_of_door() == kind
    assert win._prop_ddir.isVisible() is shown
    assert win._prop_ddir_lbl.isVisible() is shown


# ── bug 5: 3D Upper floor off, Interior, and F3 ──

def _top_z(faces):
    return max(max(p[2] for p in f['v']) for f in faces if f['m'] in ('wall_ext', 'wall_int'))


def test_b5_hide_upper_drops_the_upper_floor_walls_and_slab(win, tmp_path):
    from items import parse_story
    cv = _open(win, tmp_path)
    full, n_full, *_ = win._build_3d_faces('gable', stories=2, hide_upper=False)
    low, n_low, *_ = win._build_3d_faces('gable', stories=1, hide_upper=True)
    assert n_full == 2 and n_low == 2                  # the count stays (box stays enabled)
    assert _top_z(low) < _top_z(full) - 60.0
    # no stories=1 request from outside the 3D window hides anything (old behaviour)
    same, *_ = win._build_3d_faces('gable', stories=1)
    assert abs(_top_z(same) - _top_z(full)) < 0.5


def test_b5_upper_floor_box_interior_and_f3(win, tmp_path):
    cv = _open(win, tmp_path)
    win._act_show_3d()
    app().processEvents()
    dlg = win._viewer3d_dialog
    assert dlg is not None and dlg._upper.isEnabled() and dlg._upper.isChecked()
    z_full = _top_z(dlg._view._faces)
    dlg._upper.setChecked(False)                       # the owner turns the upper floor off
    app().processEvents()
    z_off = _top_z(dlg._view._faces)
    assert z_off < z_full - 60.0
    win._sync_open_3d(force=True, even_hidden=True)    # Refresh 3D keeps it off
    assert not dlg._upper.isChecked() and _top_z(dlg._view._faces) < z_full - 60.0
    dlg._upper.setChecked(True)
    assert abs(_top_z(dlg._view._faces) - z_full) < 0.5
    dlg._interior.setChecked(True)                     # Interior looks into the first floor
    assert dlg._view._mode == 'interior'
    assert not dlg._upper.isChecked() and _top_z(dlg._view._faces) < z_full - 60.0
    interior_doors = [f for f in dlg._view._faces if f['m'] == 'door']
    assert interior_doors
    dlg._interior.setChecked(False)                    # back outside: the upper floor returns
    assert dlg._upper.isChecked() and abs(_top_z(dlg._view._faces) - z_full) < 0.5
    dlg._interior.setChecked(True)
    win._act_show_3d()                                 # F3 again
    app().processEvents()
    assert win._viewer3d_dialog is dlg
    assert not dlg._interior.isChecked() and dlg._view._mode == 'exterior'
    assert dlg._upper.isChecked() and abs(_top_z(dlg._view._faces) - z_full) < 0.5


# ── bug 6: a flat roof is a membrane, not shingles (DennGL and Quick) ──

def test_b6_flat_roof_is_membrane_in_denngl_and_quick(win, tmp_path):
    import scene3d
    cv = _open(win, tmp_path)
    res = scene3d.MaterialResolver({})
    flat, *_ = win._build_3d_faces('flat', stories=2, hide_upper=False, rich=True)
    keys = {res.key_for(f) for f in flat if f['m'] == 'roof'}
    assert keys and all(k.startswith('membrane:') for k in keys), keys
    assert res.spec(next(iter(keys))).albedo is None    # no shingle texture
    gable, *_ = win._build_3d_faces('gable', stories=2, hide_upper=False, rich=True)
    gk = {res.key_for(f) for f in gable if f['m'] == 'roof'}
    assert gk and all(k.startswith('shingle:') for k in gk), gk
    # Quick paints the same rule
    sq = [(0, 0, 100), (100, 0, 100), (100, 100, 100), (0, 100, 100)]
    assert v3.low_slope_membrane(sq) and v3.low_slope_membrane(sq, 'shingles')
    assert not v3.low_slope_membrane(sq, 'metal')
    six = [(0, 0, 100), (100, 0, 100), (100, 100, 150), (0, 100, 150)]   # 6 in 12
    assert not v3.low_slope_membrane(six)
    one = [(0, 0, 100), (120, 0, 100), (120, 120, 110), (0, 120, 110)]   # 1 in 12
    assert v3.low_slope_membrane(one)


# ── bug 7: a dormer on a flat roof warns (it does not block) ──

DORMER = {'type': 'roof', 'x': 192.0, 'y': -180.0, 'w': 48.0, 'h': 36.0, 'label': '',
          'pitch': 4, 'ridge': 'y', 'dormer': True}


def test_b7_dormer_on_flat_roof_warns_without_blocking(win, tmp_path):
    from items import RoofItem
    cv = _open(win, tmp_path, items=COLONIAL + [DORMER], est=dict(EST, roof_style_3d='flat'))
    dm = [r for r in _of(cv, RoofItem) if r.dormer]
    assert len(dm) == 1                                 # kept (not refused)
    assert 'flat roof' in (getattr(win, '_last_dormer_warning', '') or '')
    assert 'flat roof' in win.statusBar().currentMessage()
    win._last_dormer_warning = ''
    win._plan_bldg_set('roof_style_3d', None)          # back to a gable: no warning
    assert dm[0]._flat_warned is False
    win._plan_bldg_set('roof_style_3d', 'flat')        # flat again: warns again
    assert 'flat roof' in win._last_dormer_warning


def test_b7_dormer_on_a_gable_roof_has_no_warning(win, tmp_path):
    cv = _open(win, tmp_path, items=COLONIAL + [DORMER])
    assert not getattr(win, '_last_dormer_warning', '')


# ── bug 9: the front walk runs to the front door, not the rear patio ──

def _hard(win):
    import scene3d
    from denngl_passes.veg_lib import yard, hardscape
    faces, *_ = win._build_3d_faces('gable', rich=True)
    sc = scene3d.build_scene(faces, {'az': 0.6, 'el': 0.6}, 'exterior',
                             {'stage': 'furnished', 'style': 'shaded', 'fixtures': True})
    gz = float((getattr(sc, 'ground', None) or {}).get('z', 0.0))
    lay = yard.plan_layout(sc, gz)
    return lay, hardscape.plan(lay, None)


def test_b9_walk_goes_to_the_front_entry_not_the_rear_patio(win, tmp_path):
    cv = _open(win, tmp_path)
    lay, hard = _hard(win)
    assert hard['front'] == (0.0, -1.0)                 # the garage-door / front-door side
    patio = lay['paved'][0]
    walks = hard['walks']
    assert walks
    w0 = walks[0]
    assert w0[0] <= -63.0 + 6 and w0[2] >= -33.0 - 6   # centred on the front door (x -63..-33)
    assert w0[3] <= -180.0                              # out the front, not toward the patio
    assert all(w[1] < patio[1] for w in walks)
    d = hard['drive']
    assert d is not None and d[0] < 252.0 < d[2] and d[3] <= -180.0   # in front of the OHD
    # the drawn patio is left where it is (not taken as the drive)
    assert not hard.get('drive_drawn')
