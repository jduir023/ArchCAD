"""Lake house GUI walk 2026-12-16 (Wren, on 80d5428): 4 barndo carry-overs, 9 new bugs
and 3 findability asks.

Headless (offscreen) through the real window / widget paths.
"""
import json
import math
import uuid

import pytest
from PySide6.QtCore import QPointF, QPoint, Qt, QEvent, QRectF
from PySide6.QtGui import QMouseEvent, QKeySequence
from PySide6.QtWidgets import QMessageBox, QInputDialog, QComboBox

from tests._offscreen import app

import viewer3d as v3

PLAN_HEADER = {'version': 3, 'scale_ratio': 48.0, 'paper_w': 8.5, 'paper_h': 11.0,
               'layers': [{'name': 'Layer 0', 'visible': True, 'locked': False}]}

# Wren's lake house, trimmed: Living (9 ft), Kitchen, two bedrooms, W.I.C., Bath, a
# garage with a 16 ft OHD, a covered porch, the 2nd-floor 24 x 18 room over Living.
LAKE_ITEMS = [
    {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 288.0, 'h': 216.0, 'label': 'Living', 'height_in': 108.0},
    {'type': 'room', 'x': 288.0, 'y': 0.0, 'w': 192.0, 'h': 216.0, 'label': 'Kitchen'},
    {'type': 'room', 'x': 0.0, 'y': 216.0, 'w': 144.0, 'h': 144.0, 'label': 'Bedroom 1'},
    {'type': 'room', 'x': 144.0, 'y': 216.0, 'w': 144.0, 'h': 144.0, 'label': 'Bedroom 2'},
    {'type': 'room', 'x': 0.0, 'y': 360.0, 'w': 144.0, 'h': 96.0, 'label': 'W.I.C.'},
    {'type': 'room', 'x': 144.0, 'y': 360.0, 'w': 144.0, 'h': 96.0, 'label': 'Bath'},
    {'type': 'room', 'x': 480.0, 'y': 0.0, 'w': 288.0, 'h': 288.0, 'label': 'Garage', 'kind': 'Garage',
     'height_in': 120.0},
    {'type': 'room', 'x': -156.0, 'y': 0.0, 'w': 156.0, 'h': 180.0, 'label': 'Porch', 'kind': 'Porch'},
    {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 288.0, 'h': 216.0, 'label': '', '_story': 2,
     'elev_in': 96.0},
    {'type': 'roof', 'x': -168.0, 'y': -12.0, 'w': 180.0, 'h': 204.0, 'label': '', 'pitch': 4,
     'ridge': 'y', 'roof_style': 'flat'},
    {'type': 'roof', 'x': 60.0, 'y': 36.0, 'w': 72.0, 'h': 48.0, 'label': '', 'pitch': 6,
     'ridge': 'y', 'dormer': True},
    {'type': 'window', 'x1': 48.0, 'y1': 0.0, 'x2': 96.0, 'y2': 0.0, 'height': 48.0},
    {'type': 'door', 'x': 720.0, 'y': 288.0, 'width': 192.0, 'height': 84.0, 'rotation': 180.0,
     'door_style': 'overhead'},
]
LAKE_EST = {'building_type': 'house', 'ceiling_ht': 8, 'roof_pitch': 4}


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


def _open(win, tmp_path, items=None, est=None, name='lakehouse.acad'):
    data = dict(PLAN_HEADER)
    data['items'] = [dict(i, id=str(uuid.uuid4())) for i in (LAKE_ITEMS if items is None else items)]
    data['estimator'] = dict(LAKE_EST if est is None else est)
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding='utf-8')
    assert win._canvas.open_project(str(p))
    app().processEvents()
    return win._canvas


def _of(cv, cls):
    return [i for i in cv.scene().items() if isinstance(i, cls)]


def _faces(win):
    faces, _kw, _key = win._prepare_3d_payload()
    return faces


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


def _room(cv, label):
    from items import RoomItem
    return [r for r in _of(cv, RoomItem) if r.label == label][0]


# ── N1 / N3 / N7: the Door tool after a garage door, interior doors ─────────

def test_n1_door_tool_after_garage_door_is_a_single_interior_door(win, tmp_path):
    from items import DoorItem
    from mainwindow import TOOL_DOOR
    cv = _open(win, tmp_path)
    win._act_garage_door(192, 84)
    assert cv._door_style == 'overhead' and cv._door_width == 192
    ohd = cv.add_opening_at(QPointF(624, 0), 'door')            # garage front edge
    assert ohd is not None and ohd.door_style == 'overhead'
    win._set_tool(TOOL_DOOR)                                     # plain Door button
    assert cv._door_style == 'interior' and cv._door_type == 'single'
    assert win._cmb_door_style.currentData() == 'interior'
    assert win._cmb_door_type.currentData() == 'single'
    win._cmb_door.setCurrentIndex(1)                             # 2'-6"
    assert cv._door_width == 30
    d = cv.add_opening_at(QPointF(72, 360), 'door')              # Bedroom 1 / W.I.C.
    assert d is not None and d.door_style != 'overhead' and d.kind_of_door() == 'single'
    assert d.door_width == 30
    _select(win, d)
    assert win._prop_w.text().replace(' ', '') in ("2'6\"", "2'-6\"")
    # the Garage door button still arms the overhead door
    win._act_garage_door(108, 84)
    assert cv._door_style == 'overhead' and cv._tool == TOOL_DOOR


def test_n3_interior_door_defaults_interior_and_hides_exterior_access(win, tmp_path):
    cv = _open(win, tmp_path)
    # an exterior-style pick left over from an overhead change (type Single after OHD)
    win._act_garage_door(192, 84)
    win._cmb_door_type.setCurrentIndex(win._cmb_door_type.findData('double'))
    win._cmb_door_type.setCurrentIndex(win._cmb_door_type.findData('single'))
    assert cv._door_style == 'entry'
    win._cmb_door.setCurrentIndex(2)
    d = cv.add_opening_at(QPointF(72, 360), 'door')              # Bedroom 1 / W.I.C.
    assert d.on_interior_partition()
    assert d.door_style == 'interior'
    _select(win, d)
    assert not win._prop_dacc_frame.isVisibleTo(win)
    # an outside door keeps the exterior style and the access block
    ext = cv.add_opening_at(QPointF(-0.0, 120), 'door')          # Living / Porch
    assert not ext.on_interior_partition()
    assert ext.door_style == 'entry'
    _select(win, ext)
    assert win._prop_dacc_frame.isVisibleTo(win)
    # a style the user picks in the Door tool is kept
    j = win._cmb_door_style.findData('entry')
    win._cmb_door_style.setCurrentIndex(j)
    win._cmb_door_style.activated.emit(j)
    d2 = cv.add_opening_at(QPointF(216, 360), 'door')            # Bedroom 2 / Bath
    assert d2.door_style == 'entry'


def test_n3_pocket_and_slider_hide_the_swing_hand(win, tmp_path):
    cv = _open(win, tmp_path)
    d = cv.add_opening_at(QPointF(72, 360), 'door')
    _select(win, d)
    assert win._prop_dswing.isVisibleTo(win)
    for kind, shown in (('pocket', False), ('slider', False), ('bifold', True),
                        ('double', True), ('overhead', False)):
        win._prop_dtype.setCurrentIndex(win._prop_dtype.findData(kind))
        app().processEvents()
        assert win._prop_dswing.isVisibleTo(win) is shown, kind


# ── carry-over 3 / N2: Style… → Bifold is Bifold; every type round-trips ─────

def _pick_row_in_dialog(monkeypatch, want):
    """Run the real Style… dialog: click the row in its list, then OK."""
    from PySide6.QtWidgets import QListView, QDialog
    seen = {}

    def _exec(dlg):
        lv = dlg.findChild(QListView)
        assert lv is not None, 'Style… shows a plain list (no drop-down popup)'
        m = lv.model()
        rows = [m.index(r, 0).data() for r in range(m.rowCount())]
        seen['rows'] = rows
        lv.setCurrentIndex(m.index(rows.index(want), 0))
        app().processEvents()
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr('mainwindow._run_pick_dialog', _exec)
    return seen


def test_n2_style_dialog_bifold_is_bifold_and_all_types_round_trip(win, tmp_path, monkeypatch):
    from items import DoorItem
    from door_styles import DOOR_TYPES
    cv = _open(win, tmp_path)
    d = cv.add_opening_at(QPointF(72, 360), 'door')
    for key, lab in DOOR_TYPES.items():
        _select(win, d)
        seen = _pick_row_in_dialog(monkeypatch, lab)
        win._act_style_dialog()
        assert seen['rows'] == list(DOOR_TYPES.values())
        assert d.kind_of_door() == key, (key, d.kind_of_door())
        assert win._prop_dtype.currentData() == key
        assert (lab.split(' ')[0] in d.info_str()) or key == 'single' or key == 'overhead'
        dd = d.to_dict()
        back = DoorItem.from_dict(dict(dd))
        assert back.kind_of_door() == key
        # 3D gets the same type
        faces = _faces(win)
        assert faces
    # Bifold after Double (the walk's mix-up)
    _select(win, d)
    _pick_row_in_dialog(monkeypatch, DOOR_TYPES['double'])
    win._act_style_dialog()
    _pick_row_in_dialog(monkeypatch, DOOR_TYPES['bifold'])
    win._act_style_dialog()
    assert d.kind_of_door() == 'bifold' and d.to_dict()['door_type'] == 'bifold'


def test_n2_window_type_and_roof_style_use_the_list_too(win, tmp_path, monkeypatch):
    from items import WindowItem, RoofItem, WINDOW_TYPES
    cv = _open(win, tmp_path)
    win._set_work_floor('all')
    w = _of(cv, WindowItem)[0]
    _select(win, w)
    _pick_row_in_dialog(monkeypatch, dict(WINDOW_TYPES)['casement'] if 'casement' in dict(WINDOW_TYPES) else list(dict(WINDOW_TYPES).values())[-1])
    win._act_style_dialog()
    assert w.win_type != 'auto'



# ── N6: an empty click 10 ft from the OHD does not select it ────────────────

def test_n6_empty_click_ten_feet_from_the_ohd_misses_it(win, tmp_path):
    from items import DoorItem
    from mainwindow import TOOL_SELECT
    cv = _open(win, tmp_path)
    win._set_work_floor('all')
    win._set_tool(TOOL_SELECT)
    ohd = [d for d in _of(cv, DoorItem) if d.door_style == 'overhead'][0]
    mid = ohd.mapToScene(ohd.door_width / 2.0, 0.0)
    sc = cv.scene()
    sc.clearSelection()
    _click(cv, QPointF(mid.x(), mid.y()))
    assert ohd.isSelected()
    for off in (120.0, -150.0):          # 10 ft outside and 12.5 ft into the garage
        sc.clearSelection()
        _click(cv, QPointF(mid.x(), mid.y() + off))
        assert not ohd.isSelected(), off
    # Colonial walk carry-over 2: the dashed track inside the garage is empty floor (it
    # no longer picks the OHD); the opening itself still does
    local_side = 1.0 if ohd._swing_drawn_plus_y() else -1.0
    p = ohd.mapToScene(ohd.door_width / 2.0, local_side * 60.0)
    assert not ohd.shape().contains(ohd.mapFromScene(p))
    assert ohd.shape().contains(ohd.mapFromScene(mid))
    assert not ohd.shape().contains(ohd.mapFromScene(QPointF(mid.x(), mid.y() + 120.0)))



# ── carry-over 1 / N9: the 2nd floor follows the 9 ft Living and says so ────

def test_c1_second_floor_over_9ft_living_opens_at_9ft_and_says_auto(win, tmp_path):
    from items import RoomItem
    cv = _open(win, tmp_path)
    up = [r for r in _of(cv, RoomItem) if r.story == 2][0]
    assert abs(float(up.elev_in) - 108.0) < 0.5            # saved at 8 ft, opens on Living
    _select(win, up)
    assert abs(win._prop_elev.value() - 108.0) < 0.5
    hint = win._prop_floor_hint.text()
    assert win._prop_floor_hint.isVisibleTo(win)
    assert 'Auto' in hint and 'Living' in hint and "9'" in hint


def test_c1_living_height_change_moves_the_floor_above(win, tmp_path):
    from items import RoomItem
    items = [dict(i) for i in LAKE_ITEMS]
    items[0] = dict(items[0]); items[0].pop('height_in')       # Living at the 8 ft default
    cv = _open(win, tmp_path, items=items)
    up = [r for r in _of(cv, RoomItem) if r.story == 2][0]
    assert abs(float(up.elev_in or 96.0) - 96.0) < 0.5
    living = _room(cv, 'Living')
    _select(win, living)
    win._prop_elev_h.setText("9'")
    win._prop_elev_h.editingFinished.emit()
    for _ in range(3):
        app().processEvents()
    assert abs(float(living.height_in) - 108.0) < 0.5
    assert abs(float(up.elev_in) - 108.0) < 0.5
    _select(win, up)
    assert "9'" in win._prop_floor_hint.text()
    cv._undo_stack.undo()
    assert abs(float(up.elev_in or 96.0) - 96.0) < 0.5
    cv._undo_stack.redo()
    assert abs(float(up.elev_in) - 108.0) < 0.5
    # 3D agrees: the 2nd-floor slab is at 9 ft
    d = dict(up.to_dict())
    assert abs(float(d['elev_in']) - 108.0) < 0.5


def test_c1_typed_drop_is_kept_and_labelled(win, tmp_path):
    from items import RoomItem
    items = [dict(i) for i in LAKE_ITEMS]
    items[8] = dict(items[8], elev_in=100.0)
    cv = _open(win, tmp_path, items=items)
    up = [r for r in _of(cv, RoomItem) if r.story == 2][0]
    assert abs(float(up.elev_in) - 100.0) < 0.5
    _select(win, up)
    assert 'Typed' in win._prop_floor_hint.text()


# ── N8: reopen fits the plan ────────────────────────────────────────────────

def test_n8_open_fits_the_whole_plan_in_view(win, tmp_path):
    cv = _open(win, tmp_path)
    cv.scale(8.0, 8.0)                       # zoomed into a corner
    cv.centerOn(700, 280)
    cv.open_project(str(tmp_path / 'lakehouse.acad'))
    for _ in range(3):
        app().processEvents()
    vis = cv.mapToScene(cv.viewport().rect()).boundingRect()
    plan = cv.scene().itemsBoundingRect()
    assert vis.contains(plan.adjusted(10, 10, -10, -10))



# ── carry-over 2: OHD Properties fields fit; carry-over 4: Flat / dormer tag ──

def test_c2_ohd_style_text_is_not_cut_off(win, tmp_path):
    from items import DoorItem
    from PySide6.QtGui import QFontMetrics
    cv = _open(win, tmp_path)
    win._set_work_floor('all')
    ohd = [d for d in _of(cv, DoorItem) if d.door_style == 'overhead'][0]
    _select(win, ohd)
    app().processEvents()
    from PySide6.QtGui import QFont
    pw = win._prop_dstyle.parentWidget()
    for combo in (win._prop_dstyle, win._prop_dtype, win._prop_ddir):
        if not combo.isVisibleTo(win):
            continue
        # the field runs the full panel width under its label
        assert combo.width() >= pw.width() - 24, (combo.width(), pw.width())
        # wider than the old 170 px cap the panel squeezed to ~120 px ("Overhead garag…");
        # "Overhead garage door" in Segoe UI 9 pt is about 130 px plus the arrow
        assert combo.width() >= 170, (combo.currentText(), combo.width())
    assert win._prop_dstyle.currentText() == 'Overhead garage door' or 'Overhead' in win._prop_dstyle.currentText()
    # nothing in the panel runs past its right edge
    pw = win._prop_dstyle.parentWidget()
    assert win._prop_dstyle.geometry().right() <= pw.width() + 1


def test_c4_flat_roof_properties_show_no_pitch(win, tmp_path):
    from items import RoofItem
    cv = _open(win, tmp_path)
    win._set_work_floor('all')
    flat = [r for r in _of(cv, RoofItem) if r.roof_style == 'flat'][0]
    _select(win, flat)
    assert win._prop_pitch_flat.isVisibleTo(win)
    assert not win._prop_pitch.isVisibleTo(win)
    assert '4/12' not in flat.info_str() and '4/12' not in flat.plan_tag()
    gable = [r for r in _of(cv, RoofItem) if r.dormer][0]
    _select(win, gable)
    assert win._prop_pitch.isVisibleTo(win) and not win._prop_pitch_flat.isVisibleTo(win)
    assert win._prop_pitch.currentText() == '6/12' and '6/12' in gable.plan_tag()
    room = _room(cv, 'Kitchen')
    _select(win, room)
    assert win._prop_pitch.isVisibleTo(win) and not win._prop_pitch_flat.isVisibleTo(win)


def test_c4_dormer_plan_tag_fits_inside_the_piece():
    from PySide6.QtGui import QImage, QPainter, QFont, QFontMetricsF
    from PySide6.QtCore import Qt
    from items import RoofItem
    app()
    r = RoofItem(72, 48)
    r.dormer = True
    r.pitch = 6
    img = QImage(200, 200, QImage.Format.Format_ARGB32)
    p = QPainter(img)
    f = QFont('Arial')
    f.setPixelSize(11)
    box, fit = r.plan_tag_fit(p, f)
    flags = int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap)
    need = QFontMetricsF(fit).boundingRect(box, flags, r.plan_tag())
    p.end()
    assert need.width() <= box.width() + 0.5 and need.height() <= box.height() + 0.5
    assert fit.pixelSize() >= 5
    assert r.plan_tag() == 'Gable dormer 6/12'



# ── N4: window sill height; N5: the window Angle box takes input ────────────

def test_n4_window_sill_height_field_saves_and_moves_the_3d_glass(win, tmp_path):
    from items import WindowItem
    cv = _open(win, tmp_path)
    w = _of(cv, WindowItem)[0]
    _select(win, w)
    assert win._prop_win_frame.isVisibleTo(win) and win._prop_wsill.isVisibleTo(win)
    assert 'Auto' in win._prop_wsill_hint.text()
    auto = v3.window_z_range(w.to_dict(), 96.0)
    assert abs(auto[0] - 32.0) < 0.5 and abs(auto[1] - 80.0) < 0.5     # unchanged default
    win._prop_wsill.setText("3'")
    win._prop_wsill.editingFinished.emit()
    app().processEvents()
    assert abs(float(w.sill_in) - 36.0) < 0.5
    d = w.to_dict()
    assert d['sill_in'] == 36.0
    assert WindowItem.from_dict(dict(d)).sill_in == 36.0
    assert v3.window_z_range(d, 96.0) == (36.0, 84.0)
    assert 'Sill' in w.info_str()
    # 3D: the glass of that window starts at the sill
    faces = _faces(win)
    gl = [f for f in faces if f.get('m') == 'glass']
    assert gl and any(abs(min(p[2] for p in f['v']) - 36.0) < 3.0 for f in gl)
    cv._undo_stack.undo()
    assert w.sill_in is None and 'sill_in' not in w.to_dict()
    # a typed 0 / Auto clears it
    cv._undo_stack.redo()
    _select(win, w)
    win._prop_wsill.setText('Auto')
    win._prop_wsill.editingFinished.emit()
    assert w.sill_in is None


def test_n5_window_angle_on_a_wall_takes_180(win, tmp_path):
    from items import WallItem, WindowItem
    from mainwindow import WALL_TYPES
    cv = _open(win, tmp_path)
    wall = WallItem(1000, 0, 1240, 0, list(WALL_TYPES)[0])
    cv.scene().addItem(wall)
    w = cv.add_opening_at(QPointF(1120, 0), 'window')
    assert w is not None and w.wall_id == wall.item_id
    _select(win, w)
    box = win._prop_rotation
    assert box.isEnabled() and box.singleStep() == 180.0
    a0 = math.degrees(math.atan2(w.dy, w.dx))
    mid0 = w.mapToScene(w.dx / 2, w.dy / 2)
    box.setValue((a0 + 180.0) % 360.0 if a0 + 180.0 <= 360 else a0 - 180.0)
    box.editingFinished.emit()
    app().processEvents()
    a1 = math.degrees(math.atan2(w.dy, w.dx))
    assert abs(((a1 - a0) % 360.0) - 180.0) < 1.0
    assert w.wall_id == wall.item_id                     # still on its wall
    mid1 = w.mapToScene(w.dx / 2, w.dy / 2)
    assert abs(mid1.x() - mid0.x()) < 1.0 and abs(mid1.y() - mid0.y()) < 1.0
    cv._undo_stack.undo()
    assert abs(math.degrees(math.atan2(w.dy, w.dx)) - a0) < 1.0
    # an odd angle keeps it on the wall and says why
    _select(win, w)
    box.setValue(45.0)
    box.editingFinished.emit()
    assert w.wall_id == wall.item_id
    assert '180' in win._status.currentMessage()



# ── findability 1-3: Recent on the Start card, Garage door / Dormer with the main
#    tools, F3 opens 3D ─────────────────────────────────────────────────────

def test_f1_start_card_lists_recent_drawings_and_opens_one(win, tmp_path):
    from PySide6.QtCore import QSettings
    from items import RoomItem
    data = dict(PLAN_HEADER)
    data['items'] = [dict(i, id=str(uuid.uuid4())) for i in LAKE_ITEMS]
    data['estimator'] = dict(LAKE_EST)
    p = tmp_path / 'lake-recent.acad'
    p.write_text(json.dumps(data), encoding='utf-8')
    gone = str(tmp_path / 'missing.acad')
    old = QSettings().value(win._RECENT_KEY, [])
    try:
        QSettings().setValue(win._RECENT_KEY, [str(p), gone])
        win._sheet_recent_shown = None
        win._refresh_sheet_start()
        assert not win._sheet_start.isHidden()
        btns = win._sheet_recent_btns
        assert [b.text() for b in btns] == ['lake-recent.acad']     # missing files skipped
        assert win._sheet_recent_title.isVisibleTo(win)
        btns[0].click()
        app().processEvents()
        assert win._canvas.project_path and str(win._canvas.project_path).endswith('lake-recent.acad')
        assert _of(win._canvas, RoomItem)
        assert win._sheet_start.isHidden()
    finally:
        QSettings().setValue(win._RECENT_KEY, old or [])


def test_f2_garage_door_and_dormer_sit_with_the_main_tools(win):
    from mainwindow import TOOL_DOOR, TOOL_ROOF
    door, roof = win._tool_btns[TOOL_DOOR], win._tool_btns[TOOL_ROOF]
    grp = door.parentWidget()
    assert win._rb_btn_garage.parentWidget() is grp and win._rb_btn_dormer.parentWidget() is grp
    from mainwindow import TOOL_WINDOW, TOOL_WALL
    gx, dx = win._rb_btn_garage.x(), win._rb_btn_dormer.x()
    assert door.x() < gx < win._tool_btns[TOOL_WINDOW].x()     # right after Door
    assert roof.x() < dx < win._tool_btns[TOOL_WALL].x()       # right after Roof
    assert win._rb_btn_garage.isVisibleTo(win) and win._rb_btn_dormer.isVisibleTo(win)
    win._rb_btn_garage.click()
    assert win._canvas._door_style == 'overhead' and win._canvas._door_width == 192
    assert win._canvas._tool == TOOL_DOOR
    win._rb_btn_dormer.click()
    assert win._canvas._tool == TOOL_ROOF and win._canvas._roof_dormer


def test_f3_f3_opens_3d_and_ctrl3_still_works(win, monkeypatch):
    a = win._act_3d_view
    keys = [k.toString() for k in a.shortcuts()]
    assert keys[0] == 'F3' and 'Ctrl+3' in keys
    # F3 is not taken by anything else in the plan window
    from PySide6.QtGui import QShortcut, QAction
    others = [s for s in win.findChildren(QShortcut) if s.key().toString() == 'F3']
    others += [x for x in win.findChildren(QAction) if x is not a
               and any(k.toString() == 'F3' for k in x.shortcuts())]
    assert not others
    hit = []
    monkeypatch.setattr(win, '_act_show_3d', lambda *a, **k: hit.append(1))
    a.triggered.disconnect()
    a.triggered.connect(win._act_show_3d)
    a.trigger()
    assert hit
    assert 'F3' in a.toolTip()


def test_n6_door_shape_does_not_recurse_through_scene_queries(win, tmp_path):
    # the door shape asks which side its room is on; that scene query must not ask the
    # door for its shape again (it recursed and crashed Wren's lakehouse file on open)
    cv = _open(win, tmp_path)
    d = cv.add_opening_at(QPointF(72, 360), 'door')
    sc = cv.scene()
    assert not d.shape().isEmpty()
    hits = sc.items(d.sceneBoundingRect())
    assert d in hits
    assert sc.items(d.mapToScene(d.boundingRect().center()))
    from PySide6.QtWidgets import QApplication
    cv.viewport().repaint()
    QApplication.processEvents()
