"""Hillside split-level walk 2026-12-16 (Wren, Room tool only, on d9e74b1): 5 bugs + 6 wants."""
import json

import pytest
from PySide6.QtCore import QPointF, QPoint, Qt, QEvent
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import viewer3d as v3


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv('DENNCAD_DEFAULTS', str(tmp_path / 'defaults.json'))
    import canvas
    monkeypatch.setattr(canvas, 'remember_file_dir', lambda p: None)   # HKCU last_file_dir untouched
    for n in ('information', 'warning', 'critical'):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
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


def _mouse(cv, typ, pos, button, buttons):
    p = QPointF(pos)
    g = QPointF(cv.viewport().mapToGlobal(QPoint(int(p.x()), int(p.y()))))
    return QMouseEvent(typ, p, g, button, buttons, Qt.KeyboardModifier.NoModifier)


def _click(cv, scene_pt):
    L, NB = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    vp = cv.mapFromScene(scene_pt)
    cv.mousePressEvent(_mouse(cv, QEvent.Type.MouseButtonPress, vp, L, L))
    cv.mouseReleaseEvent(_mouse(cv, QEvent.Type.MouseButtonRelease, vp, L, NB))
    app().processEvents()


def _room(label, x, y, w, h, **kw):
    d = {'type': 'room', 'label': label, 'x': x, 'y': y, 'w': w, 'h': h}
    d.update(kw)
    return d


def _hillside():
    """Wren's hillside plan: 1st floor + tall garage, basement rooms under the house,
    upper rooms over the garage typed at Floor 10 (inches), a rear deck."""
    return [
        _room('Garage', -384, -156, 288, 288, height_in=120.0),
        _room('Mudroom', -96, -156, 96, 120),
        _room('Foyer', -96, 36, 96, 96),
        _room('Kitchen', 0, -156, 192, 168),
        _room('Dining', 192, -156, 168, 168),
        _room('Living', 0, 12, 360, 168),
        _room('Rec Room', 0, 12, 216, 168, _story=0),
        _room('Guest Bed', 216, 12, 144, 168, _story=0),
        _room('Full Bath', 0, -156, 96, 96, _story=0),
        _room('Mech', 96, -156, 96, 96, _story=0),
        _room('', -384, -156, 168, 168, _story=2, elev_in=10.0),
        _room('', -216, -156, 120, 96, _story=2, elev_in=10.0),
    ]


def _walls(faces):
    return [f for f in faces if f.get('m') == 'wall_ext' and f.get('v')]


def _add_room(win, x, y, w, h, story=1, label=''):
    from items import RoomItem
    r = RoomItem(w, h)
    r.setPos(x, y)
    r.story = story
    r.label = label
    win._canvas.scene().addItem(r)
    app().processEvents()
    return r


# ── Bug 1: Window / Door tools on Room-tool walls + right-click Add window / door ──

def test_bug1_window_tool_places_on_a_room_edge(win):
    from canvas import TOOL_WINDOW
    from items import WindowItem
    cv = win._canvas
    _add_room(win, 0, 0, 240, 192, label='Living')
    cv.set_tool(TOOL_WINDOW)
    _click(cv, QPointF(120, 6))                  # 6 in inside the top edge
    wins = [i for i in cv.scene().items() if isinstance(i, WindowItem)]
    assert len(wins) == 1, 'the Window tool lands on the Room-tool edge'
    w = wins[0]
    assert abs(w.pos().y()) < 0.5 and w.opacity() == 1.0
    assert cv._undo_stack.count() >= 1
    # far from any edge still adds nothing
    _click(cv, QPointF(120, 96))
    assert len([i for i in cv.scene().items() if isinstance(i, WindowItem)]) == 1


def test_bug1_door_tool_places_on_a_room_edge_and_3d_cuts_it(win):
    from canvas import TOOL_DOOR
    from items import DoorItem
    cv = win._canvas
    _add_room(win, 0, 0, 240, 192, label='Foyer')
    cv.set_tool(TOOL_DOOR)
    _click(cv, QPointF(4, 96))                   # near the left edge
    doors = [i for i in cv.scene().items() if isinstance(i, DoorItem)]
    assert len(doors) == 1
    assert abs(doors[0].pos().x()) < 0.5
    dicts = win._scene_dicts_for_3d()
    faces = v3.build_model(dicts, include_roof=False)
    assert any(f.get('m') == 'door' for f in faces)


def test_bug1_hidden_or_faded_rooms_do_not_take_openings(win):
    cv = win._canvas
    base = _add_room(win, 0, 0, 240, 192, story=0)
    win._set_work_floor(1)
    app().processEvents()
    assert getattr(base, '_plan_ghost', False)
    assert cv._nearest_room_edge_hit(QPointF(120, 4)) is None


def test_bug1_right_click_add_window_and_door_on_room_edge(win, monkeypatch):
    import mainwindow
    from PySide6.QtWidgets import QMenu
    from items import WindowItem, DoorItem
    cv = win._canvas
    _add_room(win, 0, 0, 240, 192, label='Living')
    got = {}

    class _Menu(QMenu):
        def exec(self, *a, **k):
            got['acts'] = {x.text().replace('&', ''): x for x in self.actions()}
            return None
    monkeypatch.setattr(mainwindow, 'QMenu', _Menu)
    win._show_canvas_context_menu(cv.mapFromScene(QPointF(240, 100)))
    assert 'Add window here' in got['acts'] and 'Add door here' in got['acts']
    got['acts']['Add window here'].trigger()
    got['acts']['Add door here'].trigger()
    assert len([i for i in cv.scene().items() if isinstance(i, WindowItem)]) == 1
    assert len([i for i in cv.scene().items() if isinstance(i, DoorItem)]) == 1
    cv._undo_stack.undo()
    assert len([i for i in cv.scene().items() if isinstance(i, DoorItem)]) == 0
    # the middle of a room has no edge to land on
    got.clear()
    win._show_canvas_context_menu(cv.mapFromScene(QPointF(120, 96)))
    assert 'Add window here' not in got['acts']


# ── Bug 2: 3D renders basement, 1st and upper levels at their elevations ──

def test_bug2_upper_floor_typed_low_stands_on_the_room_below():
    faces = v3.build_model(_hillside(), include_roof=True, foundation='basement', stories=2)
    ws = _walls(faces)
    assert max(max(p[2] for p in f['v']) for f in ws) >= 120 + 96 - 1   # over the 10 ft garage
    roofs = [f for f in faces if f.get('m') == 'roof']
    assert max(max(p[2] for p in f['v']) for f in roofs) > 216
    items = [dict(d) for d in _hillside()]
    v3._upper_floor_elevations(items, 96.0)
    ups = [d for d in items if d.get('_story') == 2]
    assert all(abs(d['elev_in'] - 120.0) < 0.5 for d in ups[:1])
    assert all(d['elev_in'] >= 96.0 for d in ups)


def test_bug2_upper_floor_with_a_real_elevation_is_kept():
    items = [_room('Garage', 0, 0, 240, 240, height_in=120.0),
             _room('Bonus', 0, 0, 240, 240, _story=2, elev_in=132.0)]
    v3._upper_floor_elevations(items, 96.0)
    assert items[1]['elev_in'] == 132.0


def test_bug2_walkout_lot_exposes_the_basement():
    faces = v3.build_model(_hillside(), include_roof=False, foundation='basement', stories=2)
    ground = [f for f in faces if f.get('m') == 'ground']
    terrain = [f for f in ground if f.get('terrain')]
    assert terrain, 'a walkout berm is built when basement rooms are drawn'
    plane = [f for f in ground if not f.get('terrain')]
    lo = min(min(p[2] for p in f['v']) for f in plane)
    assert lo <= -96.0, 'the open yard is at the walkout grade, under the basement floor'
    wo = v3.walkout_plan(_hillside(), 'auto', 'basement', 96.0)
    assert wo['side'] == 'rear' and wo['bb'] == (0, -156, 360, 180)
    hb = (-384, -156, 360, 180)
    # behind the basement (walkout side) the grade is low; in front of it, normal grade
    assert v3.walkout_terrain_z(wo, hb, 180, 181) <= -96.0
    assert v3.walkout_terrain_z(wo, hb, 180, -200) >= wo['z_hi'] - 0.5
    # the garage (no basement under it) keeps the normal grade all round
    assert v3.walkout_terrain_z(wo, hb, -300, 140) >= wo['z_hi'] - 0.5


def test_bug2_walkout_none_and_other_sides():
    assert v3.walkout_plan(_hillside(), 'none', 'basement', 96.0) is None
    assert v3.walkout_plan([_room('A', 0, 0, 100, 100)], 'auto', 'basement', 96.0) is None
    for side in ('front', 'left', 'right'):
        wo = v3.walkout_plan(_hillside(), side, 'basement', 96.0)
        assert wo['side'] == side
    faces = v3.build_model(_hillside(), include_roof=False, foundation='basement', walkout='none')
    assert not [f for f in faces if f.get('terrain')]


def test_bug2_terrain_faces_draw_as_meshes_not_the_ground_plane():
    import scene3d
    faces = v3.build_model(_hillside(), include_roof=False, foundation='basement', stories=2, rich=True)
    sc = scene3d.build_scene(faces, mode='exterior')
    assert sc.ground is not None and sc.ground['z'] <= -96.0
    assert any(getattr(m, 'bmax', (0, 0, 0))[2] > -10 for m in sc.meshes)


# ── Bug 4: basement labels do not ghost onto other floors ──

def test_bug4_faded_rooms_draw_no_labels(win, monkeypatch):
    import items
    from PySide6.QtGui import QImage, QPainter
    base = _add_room(win, 0, 0, 240, 192, story=0, label='Rec Room')
    calls = []

    class _P(QPainter):
        def drawText(self, *a):
            calls.append(a)
            return super().drawText(*a)
    monkeypatch.setattr(items, '_lbl', lambda *a, **k: calls.append(('size',)))

    def paint():
        img = QImage(300, 300, QImage.Format.Format_ARGB32)
        p = _P(img)
        base.paint(p, None)
        p.end()
    win._set_work_floor(1)
    app().processEvents()
    assert base._plan_ghost and base.isVisible()
    paint()
    assert calls == [], 'a faded basement room shows no Story Basement / name / size text'
    win._set_work_floor('all')
    app().processEvents()
    assert not base._plan_ghost
    paint()
    assert len(calls) >= 3, 'on its own floor the stamp, name and size draw again'


# ── Bug 3 + want 3: siding / stone saved with the plan, in building Properties ──

def _save_and_reopen(win, tmp_path, name='h.acad'):
    path = str(tmp_path / name)
    win._canvas.project_path = path
    assert win._canvas.save_project()
    win._est_settings_dirty = False
    with open(path, encoding='utf-8') as fh:
        est = json.load(fh).get('estimator') or {}
    from mainwindow import MainWindow
    w2 = MainWindow()
    assert w2._canvas.open_project(path)
    app().processEvents()
    return est, w2


def _close(w2):
    w2._canvas._undo_stack.setClean()
    w2._est_settings_dirty = False
    w2.close()
    w2.deleteLater()


def test_bug3_3d_siding_pick_is_saved_and_reopens(win, tmp_path):
    _add_room(win, 0, 0, 240, 192, label='Living')
    assert win._est_viewer_siding() == 'lap4'
    win._siding_from_3d('stucco')                  # an estimator siding has this look
    assert win._est_siding_type.currentData() == 'stucco'
    assert win._est_viewer_siding() == 'stucco' and win._document_is_dirty()
    est, w2 = _save_and_reopen(win, tmp_path)
    try:
        assert est.get('siding_pick') == 'stucco'
        assert w2._est_viewer_siding() == 'stucco'
        kw = w2._prepare_3d_payload()[1]
        assert kw['siding'] == 'stucco', 'the next 3D open shows the saved siding'
    finally:
        _close(w2)


def test_bug3_3d_only_siding_look_is_kept_over_the_estimator_siding(win, tmp_path, monkeypatch):
    import mainwindow
    _add_room(win, 0, 0, 240, 192, label='Living')
    # a look with no estimator siding (every shipped look has one today) rides on top
    monkeypatch.setattr(mainwindow, 'SIDING_CHOICES',
                        [c for c in mainwindow.SIDING_CHOICES if c.get('viewer') != 'scallop'])
    win._siding_from_3d('scallop')
    assert win._est_viewer_siding() == 'scallop'
    assert win._est_siding_type.currentData() == 'vinyl_lap4'
    est, w2 = _save_and_reopen(win, tmp_path)
    try:
        assert est['siding_3d'] == {'viewer': 'scallop', 'over': 'vinyl_lap4'}
        assert w2._est_viewer_siding() == 'scallop'
        # changing the estimator siding itself drops the 3D-only look
        w2._est_pick_data(w2._est_siding_type, 'brick')
        assert w2._est_viewer_siding() == 'brick'
    finally:
        _close(w2)


def test_bug3_3d_dialog_siding_combo_calls_back():
    import viewer3d
    from viewer3d import Viewer3DDialog
    faces = v3.build_model([_room('A', 0, 0, 240, 192)])
    dlg = Viewer3DDialog(faces, None, siding='lap4', renderer='classic')
    got = []
    dlg.on_siding_changed = got.append
    dlg._siding.setCurrentIndex(dlg._siding.findData('stucco'))
    assert got == ['stucco']
    dlg.close(); dlg.deleteLater()


def test_want3_building_properties_siding_stone_walkout(win, tmp_path):
    _add_room(win, 0, 0, 240, 192, label='Living')
    win._canvas.scene().clearSelection()
    win._on_selection_changed([])
    bf = win._prop_bldg_frame
    assert bf.isVisibleTo(win)
    cmb = win._prop_bldg_siding
    i = cmb.findData('stucco'); cmb.setCurrentIndex(i); cmb.activated.emit(i)
    assert win._est_viewer_siding() == 'stucco'
    st = win._prop_bldg_stone
    i = st.findData('both'); st.setCurrentIndex(i); st.activated.emit(i)
    wst = win._est_wain_state()
    assert wst['on'] and wst['material'] == 'stone_veneer'
    assert win._plan_stone_accent() == 'both'
    wo = win._prop_bldg_walkout
    i = wo.findData('front'); wo.setCurrentIndex(i); wo.activated.emit(i)
    est, w2 = _save_and_reopen(win, tmp_path)
    try:
        assert est.get('stone_accent') == 'lower' and est.get('walkout') == 'front'
        assert est.get('wainscot_on') and est.get('wainscot_material') == 'stone_veneer'
        assert w2._plan_stone_accent() == 'both'
        assert w2._plan_bldg_get('walkout') == 'front'
        w2._on_selection_changed([])
        assert w2._prop_bldg_stone.currentData() == 'both'
        assert w2._prop_bldg_siding.currentData() == 'stucco'
    finally:
        _close(w2)
    # selecting an item hides the Building section
    r = _add_room(win, 300, 0, 96, 96)
    r.setSelected(True); app().processEvents()
    assert not bf.isVisibleTo(win)


def test_want3_lower_level_stone_dresses_exposed_basement_walls():
    faces = v3.build_model(_hillside(), include_roof=False, foundation='basement',
                           stories=2, pole={'house_foundation': True, 'lower_stone': True})
    low = [f for f in _walls(faces) if max(p[2] for p in f['v']) <= 1.0]
    assert low and all((f.get('finish') or {}).get('cladding') == 'stone' for f in low)
    up = [f for f in _walls(faces) if min(p[2] for p in f['v']) >= 0.0]
    assert up and not any((f.get('finish') or {}).get('cladding') == 'stone' for f in up)


def test_want3_old_files_stay_free_of_new_keys(win, tmp_path):
    _add_room(win, 0, 0, 240, 192, label='Living')
    path = str(tmp_path / 'old.acad')
    win._canvas.project_path = path
    assert win._canvas.save_project()
    est = json.load(open(path, encoding='utf-8')).get('estimator') or {}
    for k in ('siding_pick', 'siding_3d', 'stone_accent', 'walkout', 'roof_style_3d'):
        assert k not in est


# ── Bug 5: roof style picker (Gable / Hip / Shed / Flat / Gambrel / Mansard) ──

def test_bug5_roof_style_picker_saved_and_drives_3d(win, tmp_path):
    for d in _hillside()[:6]:
        _add_room(win, d['x'], d['y'], d['w'], d['h'], label=d['label'])
    win._on_selection_changed([])
    cmb = win._prop_bldg_roof
    keys = [cmb.itemData(i) for i in range(cmb.count())]
    assert keys == ['gable', 'hip', 'shed', 'flat', 'gambrel', 'mansard', 'aframe']   # A-frame walk bug 5
    i = cmb.findData('flat'); cmb.setCurrentIndex(i); cmb.activated.emit(i)
    assert win._plan_roof_style() == 'flat'
    kw = win._prepare_3d_payload()[1]
    assert kw['roof_style'] == 'flat'
    est, w2 = _save_and_reopen(win, tmp_path)
    try:
        assert est.get('roof_style_3d') == 'flat'
        assert w2._prepare_3d_payload()[1]['roof_style'] == 'flat'
        w2._on_selection_changed([])
        assert w2._prop_bldg_roof.currentData() == 'flat'
    finally:
        _close(w2)


def test_bug5_hip_sets_the_takeoff_roof_style_and_3d(win):
    _add_room(win, 0, 0, 360, 240, label='House')
    win._set_plan_roof_style('hip')
    assert win._est_stick_style.currentText().startswith('Hip')
    # Cape Cod walk bug 10: a building Hip pick is stored as roof_style_3d 'hip' so drawn roof pieces hip.
    assert win._plan_bldg_get('roof_style_3d') == 'hip'
    assert win._prepare_3d_payload()[1]['roof_style'] == 'hip'
    win._set_plan_roof_style('gable')
    assert win._plan_bldg_get('roof_style_3d') is None
    assert win._prepare_3d_payload()[1]['roof_style'] == 'gable'


def test_bug5_3d_roof_pick_saves_back_to_the_plan(win):
    _add_room(win, 0, 0, 360, 240, label='House')
    kw = win._prepare_3d_payload()[1]
    faces = kw['rebuild']('mansard')
    assert faces and win._plan_roof_style() == 'mansard'
    faces = kw['rebuild']('hip')
    # Cape Cod walk bug 10: the 3D Hip pick is saved as the building's Hip pick.
    assert win._plan_roof_style() == 'hip' and win._plan_bldg_get('roof_style_3d') == 'hip'


@pytest.mark.parametrize('style', ['gable', 'hip', 'shed', 'flat', 'gambrel', 'mansard'])
def test_bug5_every_style_builds_a_roof_over_the_hillside(style):
    faces = v3.build_model(_hillside()[:6], include_roof=True, roof_style=style)
    roofs = [f for f in faces if f.get('m') == 'roof']
    assert roofs, style
    top = max(max(p[2] for p in f['v']) for f in roofs)
    assert top > 96, style


# ── Want 1: railing material + stairs to grade (stair side rule unchanged) ──

def _deck_plan(**kw):
    deck = _room('Deck', 0, 240, 168, 120, kind='Deck', deck_height_in=60.0, **kw)
    return [_room('House', 0, 0, 360, 240), deck]


def test_want1_deck_room_saves_rail_material_and_stairs():
    from items import RoomItem
    r = RoomItem(168, 120)
    r.kind = 'Deck'
    r.rail_material = 'wood'
    r.stairs_to_grade = 'none'
    d = r.to_dict()
    assert d['rail_material'] == 'wood' and d['stairs_to_grade'] == 'none'
    r2 = RoomItem.from_dict(d)
    assert r2.rail_material == 'wood' and r2.stairs_to_grade == 'none'
    assert 'rail_material' not in RoomItem(10, 10).to_dict()   # unset stays out of old files


def test_want1_wood_railing_in_3d_and_takeoff():
    import takeoff_rules as tr
    faces = v3.build_model(_deck_plan(rail_material='wood'), include_roof=False, rich=True)
    rails = [f for f in faces if f.get('m') == 'rail']
    assert rails and all(f.get('detail') == 'wood' for f in rails)
    import scene3d
    res = scene3d.build_scene(faces, mode='exterior')
    assert any(str(getattr(m, 'material', '')).startswith('lumber:') and getattr(m, 'part', '') == 'rail'
               for m in res.meshes) or any(k.startswith('lumber:8d6239') for k in res.materials)
    lay = tr.design_deck(_deck_plan(rail_material='wood')[1])
    assert lay['rail_material'] == 'wood'
    plain = v3.build_model(_deck_plan(), include_roof=False, rich=True)
    assert not any(f.get('detail') == 'wood' for f in plain if f.get('m') == 'rail')


def test_want1_stairs_to_grade_off_drops_the_flight():
    import takeoff_rules as tr
    on = tr.design_deck(_deck_plan()[1])
    off = tr.design_deck(_deck_plan(stairs_to_grade='none')[1])
    assert on['stairs']['risers'] > 0 and off['stairs']['risers'] == 0 and off['stairs_off']
    f_on = v3.build_model(_deck_plan(), include_roof=False)
    f_off = v3.build_model(_deck_plan(stairs_to_grade='none'), include_roof=False)
    assert len(f_off) < len(f_on)


def test_want1_stair_side_rule_unchanged():
    import takeoff_rules as tr
    lay = tr.design_deck(_deck_plan(rail_material='cable')[1])
    plain = tr.design_deck(_deck_plan()[1])
    assert v3._deck_stair_side(lay) == v3._deck_stair_side(plain)


def test_want1_properties_rows(win):
    r = _add_room(win, 0, 0, 168, 120, label='Deck')
    r.kind = 'Deck'
    r.setSelected(True)
    app().processEvents()
    lbl, c = win._prop_deck_opts['rail_material']
    assert c.isVisibleTo(win)
    c.setCurrentText('wood'); c.activated.emit(c.currentIndex())
    assert r.rail_material == 'wood'
    lbl, c = win._prop_deck_opts['stairs_to_grade']
    c.setCurrentText('none'); c.activated.emit(c.currentIndex())
    assert r.stairs_to_grade == 'none'


# ── Want 2: Garage overhead door item (16x7 / 9x7), no double door with the auto one ──

def test_want2_garage_door_tool_places_16x7_on_the_garage_edge(win):
    from canvas import TOOL_DOOR
    from items import DoorItem
    cv = win._canvas
    _add_room(win, 0, 0, 288, 288, label='Garage')
    sub = __import__('PySide6.QtWidgets', fromlist=['QMenu']).QMenu()
    win._fill_garage_door_menu(sub)
    labels = [a.text() for a in sub.actions()]
    assert any('16' in t and '7' in t for t in labels) and any(t.startswith("9'") for t in labels)
    sub.actions()[0].trigger()
    assert cv._tool == TOOL_DOOR and cv._door_style == 'overhead'
    assert cv._door_width == 192 and cv._door_height == 84
    _click(cv, QPointF(144, 4))
    doors = [i for i in cv.scene().items() if isinstance(i, DoorItem)]
    assert len(doors) == 1
    d = doors[0].to_dict()
    assert d.get('door_style') == 'overhead'
    assert abs(float(d.get('width_in', d.get('width', 0))) - 192) < 0.5
    # 3D: the drawn door, and no second automatic door over it
    dicts = win._scene_dicts_for_3d()
    assert v3._auto_garage_doors(dicts) == []
    faces = v3.build_model(dicts, include_roof=False, rich=True)
    assert any(f.get('m') == 'door' and (f.get('detail') or '').startswith('garage') for f in faces)


def test_want2_9x7_preset_and_resize_in_properties(win):
    from items import DoorItem
    cv = win._canvas
    _add_room(win, 0, 0, 288, 288, label='Garage')
    win._act_garage_door(108, 84)
    _click(cv, QPointF(4, 144))
    door = [i for i in cv.scene().items() if isinstance(i, DoorItem)][0]
    assert abs(door.door_width - 108) < 0.5
    cv.scene().clearSelection(); door.setSelected(True); app().processEvents()
    win._prop_w.setValue(120.0)
    win._prop_w.editingFinished.emit()
    assert abs(door.door_width - 120) < 0.5


def test_want2_garage_with_no_door_still_gets_the_auto_door():
    items = [_room('Garage', 0, 0, 288, 288)]
    assert len(v3._auto_garage_doors(items)) == 1


# ── Want 4: Add floor (toolbar, Tools menu, floor menu) ──

def test_want4_add_basement_floor_switches_and_draws_on_it(win, monkeypatch):
    import mainwindow
    from items import RoomItem
    from canvas import TOOL_ROOM
    cv = win._canvas
    tb = win._tb_floor
    assert tb.findData(0) < 0
    assert win._tb_btn_add_floor.text() == 'Add floor'
    monkeypatch.setattr(mainwindow.QInputDialog, 'getItem',
                        staticmethod(lambda *a, **k: (win.ADD_FLOOR_CHOICES[0][0], True)))
    win._act_add_floor_action.trigger()
    assert tb.findData(0) >= 0 and tb.currentData() == 0
    assert cv._plan_floor == 0 and cv._elev_story == 0
    # a room drawn now lands on the basement
    cv.set_tool(TOOL_ROOM)
    L, NB = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    a, b = cv.mapFromScene(QPointF(0, 0)), cv.mapFromScene(QPointF(192, 144))
    cv.mousePressEvent(_mouse(cv, QEvent.Type.MouseButtonPress, a, L, L))
    cv.mouseMoveEvent(_mouse(cv, QEvent.Type.MouseMove, b, NB, L))
    cv.mouseReleaseEvent(_mouse(cv, QEvent.Type.MouseButtonRelease, b, L, NB))
    app().processEvents()
    rooms = [i for i in cv.scene().items() if isinstance(i, RoomItem)]
    assert rooms and all(r.story == 0 for r in rooms)


def test_want4_add_upper_floor_from_the_toolbar_menu(win):
    from PySide6.QtWidgets import QMenu
    m = QMenu()
    win._fill_add_floor_menu(m)
    acts = {a.text(): a for a in m.actions()}
    acts['2nd floor (upper)'].trigger()
    assert win._tb_floor.currentData() == 2 and win._canvas._plan_floor == 2
    m2 = QMenu()
    win._fill_floor_menu(m2)
    assert any(a.menu() is not None and a.text() == 'Add floor' for a in m2.actions())
    assert win._act_add_floor(5) is None            # only Basement / 1st / 2nd exist


# ── Want 5: Tab in Properties commits like Enter ──

def test_want5_tab_commits_the_width_and_moves_focus(win):
    from PySide6.QtTest import QTest
    r = _add_room(win, 0, 0, 120, 96, label='Living')
    win._canvas.scene().clearSelection()
    r.setSelected(True)
    app().processEvents()
    win.activateWindow()
    fld = win._prop_w
    fld.setFocus()
    app().processEvents()
    fld.selectAll()
    QTest.keyClicks(fld, "20'")
    QTest.keyClick(fld, Qt.Key.Key_Tab)
    app().processEvents()
    assert abs(r.rect().width() - 240) < 0.5, r.rect().width()
    # Shift+Tab from H commits too
    fh = win._prop_h
    fh.setFocus(); app().processEvents()
    fh.selectAll()
    QTest.keyClicks(fh, "10'")
    QTest.keyClick(fh, Qt.Key.Key_Backtab)
    app().processEvents()
    assert abs(r.rect().height() - 120) < 0.5, r.rect().height()


def test_want5_filter_commits_even_without_a_focus_change():
    from PySide6.QtWidgets import QLineEdit
    from PySide6.QtGui import QKeyEvent
    import mainwindow
    app()
    le = QLineEdit()
    got = []
    le.editingFinished.connect(lambda: got.append(le.text()))
    flt = mainwindow._TabCommitFilter()
    le.installEventFilter(flt)
    le.setText('12')
    le.setModified(True)
    flt.eventFilter(le, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier))
    assert got == ['12'] and not le.isModified()
    flt.eventFilter(le, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier))
    assert got == ['12'], 'an unchanged field is not committed again'


# ── Want 6: Rename... on the room right-click ──

def test_want6_room_right_click_rename(win, monkeypatch):
    import mainwindow, canvas
    from PySide6.QtWidgets import QMenu
    cv = win._canvas
    r = _add_room(win, 0, 0, 240, 192, label='Room')
    got = {}

    class _Menu(QMenu):
        def exec(self, *a, **k):
            got['acts'] = {x.text().replace('&', ''): x for x in self.actions()}
            return None
    monkeypatch.setattr(mainwindow, 'QMenu', _Menu)
    monkeypatch.setattr(canvas.QInputDialog, 'getText',
                        staticmethod(lambda *a, **k: ('Great Room', True)))
    win._show_canvas_context_menu(cv.mapFromScene(QPointF(120, 96)))
    assert r.isSelected()
    assert 'Rename\u2026' in got['acts']
    got['acts']['Rename\u2026'].trigger()
    assert r.label == 'Great Room'
    cv._undo_stack.undo()
    assert r.label == 'Room'
    # two rooms selected: no Rename
    r2 = _add_room(win, 300, 0, 96, 96)
    r.setSelected(True); r2.setSelected(True)
    got.clear()
    win._show_canvas_context_menu(cv.mapFromScene(QPointF(120, 96)))
    assert 'Rename\u2026' not in got['acts']


# ── Bug 5 follow-ups: shape roofs on a multi-level plan, a closed shed ──

@pytest.mark.parametrize('style', ['hip', 'shed', 'flat', 'gambrel', 'mansard'])
def test_bug5_shape_roof_sits_on_each_level(style):
    items = [_room('House', -360, 0, 360, 264),
             _room('Garage', 0, 0, 288, 264),
             _room('Bonus', 0, 0, 288, 264, _story=2)]
    faces = v3.build_model(items, roof_style=style, ground=False)
    roof = [f for f in faces if f.get('m') == 'roof' and f.get('v')]
    def cx(f):
        return sum(q[0] for q in f['v']) / len(f['v'])
    over_house = [p[2] for f in roof for p in f['v'] if cx(f) < -60]
    over_garage = [p[2] for f in roof for p in f['v'] if cx(f) > 30]
    # the 1-story house wing's roof starts near its 8 ft plate, the bonus room's at 16 ft
    assert over_house and min(over_house) < 110
    assert over_garage and min(over_garage) > 170


def test_bug5_shed_rises_across_the_short_side_and_is_closed():
    fs = v3._roof_faces((0, 0, 480, 240), 96, 4, 'shed', 12, 2)
    roof = [f for f in fs if f.get('m') == 'roof']
    zs = [p[2] for f in roof for p in f['v']]
    assert max(zs) - min(zs) < 240 * 4 / 12 + 12       # across 20 ft, not 40 ft
    assert sum(1 for f in fs if f.get('m') == 'gable') == 3


def test_want3_stone_cladding_has_baked_maps_in_denngl():
    import pbr_materials
    from scene3d import MaterialSpec
    spec = MaterialSpec('stone:limestone', '#ffffff', albedo='stone:limestone',
                        normal='stone:limestone', tile=(48.0, 48.0))
    m = pbr_materials.resolve(spec)
    assert m['maps'].get('albedo') and m['tint_mode'] == 0   # not a flat white wall
