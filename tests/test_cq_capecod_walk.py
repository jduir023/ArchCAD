"""Cape Cod GUI walk 2026-12-16 (Wren, on 165ca40): 17 bugs + 5 findability asks."""
import json
import uuid

import pytest
from PySide6.QtCore import QPointF, QPoint, Qt, QEvent
from PySide6.QtGui import QMouseEvent, QKeyEvent, QImage, QPainter
from PySide6.QtWidgets import QMessageBox, QInputDialog

from tests._offscreen import app

import viewer3d as v3

PLAN_HEADER = {'version': 3, 'schema': 'denncad-v3-hosted-openings', 'scale_ratio': 48.0, 'paper_w': 8.5, 'paper_h': 11.0, 'layers': [{'name': 'Layer 0', 'visible': True, 'locked': False}]}

PLAN_ITEMS = [
    {'type': 'room', 'x': -240.0, 'y': -216.0, 'w': 240.0, 'h': 216.0, 'label': 'Living Room', 'height_in': 108.0},
    {'type': 'room', 'x': 0.0, 'y': -216.0, 'w': 144.0, 'h': 216.0, 'label': ''},
    {'type': 'room', 'x': -240.0, 'y': 0.0, 'w': 144.0, 'h': 144.0, 'label': ''},
    {'type': 'room', 'x': -96.0, 'y': 0.0, 'w': 96.0, 'h': 144.0, 'label': ''},
    {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 144.0, 'h': 144.0, 'label': ''},
    {'type': 'room', 'x': 192.0, 'y': -216.0, 'w': 168.0, 'h': 264.0, 'label': 'Garage', 'height_in': 120.0},
    {'type': 'room', 'x': 144.0, 'y': -156.0, 'w': 48.0, 'h': 72.0, 'label': ''},
    {'type': 'room', 'x': -192.0, 'y': 144.0, 'w': 192.0, 'h': 120.0, 'label': '', 'deck_height_in': 36.0, 'kind': 'Deck', 'rail_material': 'composite', 'stairs_to_grade': 'none'},
    {'type': 'room', 'x': -240.0, 'y': -216.0, 'w': 240.0, 'h': 360.0, 'label': 'Rec Room', '_story': 0},
    {'type': 'room', 'x': 0.0, 'y': -216.0, 'w': 144.0, 'h': 144.0, 'label': 'Basement Bath', '_story': 0},
    {'type': 'room', 'x': 0.0, 'y': -72.0, 'w': 144.0, 'h': 216.0, 'label': '', '_story': 0},
    {'type': 'room', 'x': -240.0, 'y': -216.0, 'w': 240.0, 'h': 360.0, 'label': '', '_story': 2, 'elev_in': 96.0, 'height_in': 84.0},
    {'type': 'room', 'x': 0.0, 'y': -216.0, 'w': 144.0, 'h': 360.0, 'label': '', '_story': 2, 'elev_in': 96.0},
    {'type': 'roof', 'x': -180.0, 'y': -216.0, 'w': 84.0, 'h': 72.0, 'label': '', 'pitch': 12, '_story': 2, 'ridge': 'x'},
    {'type': 'roof', 'x': -240.0, 'y': -216.0, 'w': 384.0, 'h': 360.0, 'label': '', 'pitch': 12, '_story': 2, 'ridge': 'y'},
    {'type': 'window', 'x1': -186.0, 'y1': -216.0, 'x2': -150.0, 'y2': -216.0, 'height': 36.0},
    {'type': 'window', 'x1': -240.0, 'y1': -66.0, 'x2': -240.0, 'y2': -126.0, 'height': 36.0},
    {'type': 'window', 'x1': -30.0, 'y1': 144.0, 'x2': -66.0, 'y2': 144.0, 'height': 36.0},
    {'type': 'door', 'x': -76.0, 'y': -216.0, 'width': 32.0, 'height': 80.0, 'rotation': 180.0, 'door_style': 'entry', 'swing': 'right', 'access': 'porch'},
    {'type': 'door', 'x': 222.0, 'y': -216.0, 'width': 108.0, 'height': 84.0, 'rotation': 0.0, 'door_style': 'overhead'},
]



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


def _plan_file(tmp_path, items=None, name='capecod.acad'):
    data = dict(PLAN_HEADER)
    data['items'] = [dict(i, id=str(uuid.uuid4())) for i in (items or PLAN_ITEMS)]
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding='utf-8')
    return str(p)


def _open(win, tmp_path, items=None):
    assert win._canvas.open_project(_plan_file(tmp_path, items))
    app().processEvents()
    return win._canvas


def _of(cv, cls):
    return [i for i in cv.scene().items() if isinstance(i, cls)]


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


def _drag(cv, a, b):
    L, NB = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    va, vb = cv.mapFromScene(a), cv.mapFromScene(b)
    cv.mousePressEvent(_mouse(cv, QEvent.Type.MouseButtonPress, va, L, L))
    cv.mouseMoveEvent(_mouse(cv, QEvent.Type.MouseMove, vb, NB, L))
    cv.mouseReleaseEvent(_mouse(cv, QEvent.Type.MouseButtonRelease, vb, L, NB))
    app().processEvents()


def _select(win, item):
    sc = win._canvas.scene()
    sc.clearSelection()
    item.setSelected(True)
    app().processEvents()
    win._on_selection_changed(sc.selectedItems())


def _dicts():
    return [dict(i, id=str(uuid.uuid4())) for i in PLAN_ITEMS]


def _roof_faces(faces, part=None):
    return [f for f in faces if f.get('m') == 'roof' and (part is None or f.get('part') == part)]


# ── Bug 1: a 9 ft room is not a "Garage 9 ft" ──

def test_bug1_nine_foot_room_stays_custom(win, tmp_path):
    from items import RoomItem
    cv = _open(win, tmp_path)
    living = [r for r in _of(cv, RoomItem) if r.label == 'Living Room'][0]
    _select(win, living)
    assert living.height_in == 108.0
    assert 'Garage' not in win._prop_room_preset.currentText()
    garage = [r for r in _of(cv, RoomItem) if r.label == 'Garage'][0]
    _select(win, garage)
    assert win._prop_room_preset.currentText().startswith('Garage 10 ft')


# ── Bug 2: right-click on an upper-floor room gives the room menu ──

def test_bug2_upper_floor_right_click_picks_the_room(win, tmp_path):
    from items import RoomItem
    cv = _open(win, tmp_path)
    win._set_work_floor(2)
    app().processEvents()
    hit = win._context_pick(QPointF(-120, -60))
    assert isinstance(hit, RoomItem) and hit.story == 2, hit


# ── Bug 3: Style... on windows and roofs ──

def test_bug3_style_dialog_window_type_and_roof_style(win, tmp_path, monkeypatch):
    from items import WindowItem, RoofItem
    cv = _open(win, tmp_path)
    win._set_work_floor('all')
    w = _of(cv, WindowItem)[0]
    _select(win, w)
    monkeypatch.setattr(QInputDialog, 'getItem', staticmethod(lambda *a, **k: ('Slider', True)))
    win._act_style_dialog()
    assert w.win_type == 'slider' and w.to_dict()['win_type'] == 'slider'
    assert WindowItem.from_dict(dict(w.to_dict())).win_type == 'slider'
    cv._undo_stack.undo()
    assert w.win_type == 'auto' and 'win_type' not in w.to_dict()
    roof = max(_of(cv, RoofItem), key=lambda r: r.rect().width())
    _select(win, roof)
    monkeypatch.setattr(QInputDialog, 'getItem', staticmethod(lambda *a, **k: ('Hip', True)))
    win._act_style_dialog()
    assert roof.roof_style == 'hip' and roof.to_dict()['roof_style'] == 'hip'


def test_bug3_window_type_changes_the_3d_sash():
    def sash(wt):
        its = [{'type': 'room', 'id': 'r', 'x': 0, 'y': 0, 'w': 240, 'h': 144, 'label': 'A'},
               {'type': 'window', 'id': 'n', 'x1': 60, 'y1': 0, 'x2': 120, 'y2': 0, 'height': 48}]
        if wt:
            its[1]['win_type'] = wt
        faces = v3.build_model(its, rich=True, include_roof=False)
        fs = [f for f in faces if f.get('detail') == 'win_sash']
        return len(fs), {tuple(round(c, 1) for c in p) for f in fs for p in f['v']}
    (na, va), (npic, _), (ns, vs), (nd, vd) = (sash(None), sash('picture'), sash('slider'),
                                               sash('double_hung'))
    assert npic < na and ns > npic and nd > npic
    assert vs != vd                         # a centre stile, not a meeting rail
    assert va == vd                         # auto on a 60 x 48 window stays double hung


# ── Bug 4: Opens in / out follows the room ──

def test_bug4_doors_open_into_their_rooms(win, tmp_path):
    from items import DoorItem
    import door_styles
    cv = _open(win, tmp_path)
    doors = {d.door_style: d for d in _of(cv, DoorItem)}
    assert doors['overhead']._room_out_sign() == -1        # garage on the door's +y side
    assert doors['entry']._room_out_sign() == 1
    rooms = [(0, 0, 120, 120)]
    assert door_styles.door_outside_sign(30, 0, 0, 36, rooms) == -1
    assert door_styles.door_outside_sign(30, 120, 0, 36, rooms) == 1


# ── Bug 5: a door on a room edge is on a wall ──

def test_bug5_opening_on_a_room_edge_says_which_wall(win, tmp_path):
    from items import DoorItem
    cv = _open(win, tmp_path)
    entry = [d for d in _of(cv, DoorItem) if d.door_style == 'entry'][0]
    _select(win, entry)
    txt = win._prop_host_info.text()
    assert 'Not on a wall' not in txt and txt.startswith('On the Living Room wall'), txt


# ── Bug 6: 9' OHD is an overhead door 7 ft tall ──

def test_bug6_ohd_width_makes_an_overhead_door(win):
    i = [k for k in range(win._cmb_door.count()) if win._cmb_door.itemText(k).startswith("9'-0")][0]
    assert 'OHD' in win._cmb_door.itemText(i)
    assert i >= 0
    win._cmb_door.setCurrentIndex(i)
    app().processEvents()
    cv = win._canvas
    assert cv._door_width == 108 and cv._door_style == 'overhead' and cv._door_height == 84
    assert win._cmb_door_style.currentData() == 'overhead'


# ── Bug 7: composite railing is not wood-toned ──

def test_bug7_composite_rail_is_grey():
    looks = dict((k, v) for k, v in v3.DECK_RAIL_LOOKS.items()) if isinstance(v3.DECK_RAIL_LOOKS, dict) \
        else {k: v for k, *v in v3.DECK_RAIL_LOOKS}
    col = looks['composite'][1] if isinstance(looks['composite'], tuple) else looks['composite']
    r, g, b = (int(col[i:i + 2], 16) for i in (1, 3, 5))
    assert max(r, g, b) - min(r, g, b) < 16 and min(r, g, b) > 120, col


# ── Bug 8: Cedar shake saves as wood shake ──

def test_bug8_cedar_shake_is_wood(win, tmp_path):
    from estimator import SIDING_BY_ID
    _open(win, tmp_path)
    assert win._siding_from_3d('shake')
    assert win._est_siding_type.currentData() == 'wood_shake'
    assert SIDING_BY_ID['wood_shake']['family'] == 'wood'
    out = tmp_path / 'saved.acad'
    win._canvas.project_path = str(out)
    assert win._canvas.save_project()
    est = json.loads(out.read_text(encoding='utf-8'))['estimator']
    assert 'vinyl_shake' not in json.dumps(est) and 'wood_shake' in json.dumps(est)


# ── Bug 9: siding and stone changes mark the plan dirty ──

def test_bug9_siding_and_stone_mark_dirty(win, tmp_path):
    _open(win, tmp_path)
    win._canvas._undo_stack.setClean()
    win._est_settings_dirty = False
    win._sync_title()
    assert not win.windowTitle().rstrip().endswith('*')
    win._siding_from_3d('brick')
    assert win._est_settings_dirty and win.windowTitle().rstrip().endswith('*')
    win._est_settings_dirty = False
    win._sync_title()
    j = win._prop_bldg_stone.findData('wainscot')
    win._prop_bldg_stone.setCurrentIndex(j)
    win._prop_bldg_stone.activated.emit(j)
    app().processEvents()
    assert win._est_settings_dirty and win.windowTitle().rstrip().endswith('*')


# ── Bug 10 / want 1: Hip on drawn roofs, 2D hip lines, roof style outside 3D ──

def test_bug10_hip_on_drawn_roof_pieces_builds_a_hip(win, tmp_path):
    main = lambda fs: [f for f in _roof_faces(fs) if f.get('part') != 'dormer']
    gable = v3.build_model(_dicts(), include_roof=True, roof_style='gable', rich=True)
    assert len(main(gable)) == 2
    # a building Hip pick reaches the drawn (ridge-saved) pieces through mainwindow
    _open(win, tmp_path)
    win._act_roof_style_pick('hip')
    assert win._plan_bldg_get('roof_style_3d') == 'hip'
    hip = win._build_3d_faces('hip', rich=True)[0]
    assert len(main(hip)) >= 4 and any(len(f['v']) == 3 for f in main(hip))
    # without a pick, roof_style='hip' alone keeps the takeoff's framing of drawn pieces
    win._act_roof_style_pick('gable')
    assert win._plan_bldg_get('roof_style_3d') is None


def test_bug10_piece_style_wins_over_the_building_and_upper_pieces_hip():
    its = [{'type': 'room', 'id': 'a', 'x': 0, 'y': 0, 'w': 240, 'h': 192, 'label': 'A'},
           {'type': 'room', 'id': 'b', 'x': 0, 'y': 0, 'w': 240, 'h': 192, 'label': 'B', '_story': 2},
           {'type': 'roof', 'id': 'r', 'x': 0, 'y': 0, 'w': 240, 'h': 192, 'pitch': 8, 'ridge': 'y',
            '_story': 2, 'roof_style': 'hip'}]
    faces = v3.build_model(its, include_roof=True, roof_style='gable', rich=True)
    roofs = _roof_faces(faces)
    assert len(roofs) == 4
    assert min(min(p[2] for p in f['v']) for f in roofs) > 96 * 2 - 24     # at the upper plate


def test_want1_roof_style_on_toolbar_menu_and_properties(win, tmp_path):
    from items import RoofItem
    from PySide6.QtWidgets import QMenu
    cv = _open(win, tmp_path)
    win._set_work_floor('all')
    assert win._tb_btn_roof_style.menu() is not None
    m = QMenu()
    win._fill_roof_style_menu(m)
    labels = [a.text() for a in m.actions()]
    assert 'Hip' in labels and any('Dormer' in t for t in labels)
    cv.scene().clearSelection()
    win._act_roof_style_pick('hip')
    assert win._plan_roof_style() == 'hip'
    roof = max(_of(cv, RoofItem), key=lambda r: r.rect().width())
    assert roof.effective_style() == 'hip'
    _select(win, roof)
    assert win._prop_roof_style.isVisibleTo(win)
    j = win._prop_roof_style.findData('shed')
    win._prop_roof_style.setCurrentIndex(j)
    win._prop_roof_style.activated.emit(j)
    assert roof.roof_style == 'shed' and roof.effective_style() == 'shed'
    menu = QMenu()
    win._add_house_tools_menu(menu)
    assert any(a.text() == 'Roof style' for a in menu.actions())


def test_bug10_plan_draws_hip_lines():
    from items import RoofItem
    from PySide6.QtWidgets import QGraphicsScene
    app()
    sc = QGraphicsScene()
    r = RoofItem(240, 120, 6)
    sc.addItem(r)

    def img():
        im = QImage(260, 140, QImage.Format.Format_ARGB32)
        im.fill(0)
        p = QPainter(im)
        p.translate(10, 10)
        r._paint_roof_lines(p, r.rect())
        p.end()
        return im
    a = img()
    sc._denncad_roof_style = 'hip'
    b = img()
    # the corner-to-ridge hip line crosses (40, 30) on a hip, not on a gable
    assert (b.pixel(10 + 30, 10 + 30) >> 24) != 0
    assert (a.pixel(10 + 30, 10 + 30) >> 24) == 0


# ── Bug 11 / want 5: a real dormer on any host ──

@pytest.mark.parametrize('style', ['gable', 'hip', 'shed', 'mansard'])
def test_bug11_dormer_is_seated_on_every_host_style(style):
    faces = v3.build_model(_dicts(), include_roof=True, roof_style=style, rich=True)
    dm = [f for f in faces if f.get('part') == 'dormer']
    mats = {f['m'] for f in dm}
    assert {'wall_ext', 'gable', 'roof', 'glass'} <= mats, mats
    host = v3._RoofSurface([f for f in faces if f.get('m') == 'roof' and f.get('part') != 'dormer'])
    top = host.top
    assert max(p[2] for f in dm for p in f['v']) < top
    # the front wall stands on the host roof
    front = [f for f in dm if f['m'] == 'wall_ext']
    v = min((p for f in front for p in f['v']), key=lambda p: p[2])
    zlow = v[2]
    cx, cy = -138.0, -180.0                     # the dormer piece's centre
    k = 2.0 / max(1e-6, ((cx - v[0]) ** 2 + (cy - v[1]) ** 2) ** 0.5)
    hz = host.z(v[0] + (cx - v[0]) * k, v[1] + (cy - v[1]) * k)
    assert hz is not None and abs(zlow - hz) < 8.0, (zlow, hz)
    # not a flat patch: the dormer roof rises
    rz = [p[2] for f in dm if f['m'] == 'roof' for p in f['v']]
    assert max(rz) - min(rz) > 12


def test_want5_dormer_tool_draws_dormer_pieces(win, tmp_path):
    from items import RoofItem
    from canvas import TOOL_ROOF
    cv = _open(win, tmp_path)
    assert win._tb_btn_dormer is not None
    win._act_dormer_tool()
    assert cv._tool == TOOL_ROOF and cv._roof_dormer
    before = set(_of(cv, RoofItem))
    _drag(cv, QPointF(24, -216), QPointF(96, -144))
    new = [r for r in _of(cv, RoofItem) if r not in before]
    assert len(new) == 1 and new[0].dormer and new[0].to_dict()['dormer'] is True
    d = new[0].to_dict()
    assert RoofItem.from_dict(dict(d)).dormer
    win._set_tool(TOOL_ROOF)
    assert not cv._roof_dormer


# ── Bug 12: front porch with a basement ──

def test_bug12_porch_builds_on_a_house_with_a_basement():
    faces = v3.build_model(_dicts(), include_roof=True, rich=True)
    assert any(f.get('m') == 'porch' for f in faces)


# ── Bug 13: Basement shows the 1st floor faded; reopen on All floors, banded ──

def test_bug13_basement_ghosts_the_first_floor_and_reopen_defaults(win, tmp_path):
    from items import RoomItem, DoorItem
    cv = _open(win, tmp_path)
    # reopen comes up on All floors (not the floor left from the last file) ...
    assert win._cmb_plan_floor.currentIndex() == 0 and cv._plan_floor is None
    # ... with every floor of the file in the switcher, and each floor's room tags in
    # their own band so stacked names do not overprint
    floors = {win._cmb_plan_floor.itemData(i) for i in range(win._cmb_plan_floor.count())}
    assert {0, 1, 2} <= floors
    bands = {r.story: r._all_floors_band() for r in _of(cv, RoomItem)}
    assert bands.get(1) == 0 and bands.get(0, 12.0) > 0 and bands.get(2, -12.0) < 0
    assert len(set(bands.values())) == len(bands)
    win._set_work_floor(1)
    assert all(r._all_floors_band() == 0 for r in _of(cv, RoomItem))
    win._set_work_floor(0)
    app().processEvents()
    first = [r for r in _of(cv, RoomItem) if r.story == 1]
    assert first and all(r.isVisible() and getattr(r, '_plan_ghost', False) for r in first)
    assert not any(d.isVisible() for d in _of(cv, DoorItem))
    one_floor = [i for i in PLAN_ITEMS if i.get('_story', 1) == 1]
    _open(win, tmp_path, one_floor)
    assert win._cmb_plan_floor.currentIndex() == 0


# ── Bug 14: empty-canvas click shows Building properties ──

def test_bug14_building_properties_after_open_and_empty_click(win, tmp_path):
    cv = _open(win, tmp_path)
    win._set_work_floor('all')
    assert win._prop_bldg_frame.isVisibleTo(win)
    win._prop_bldg_frame.setVisible(False)
    cv.scene().clearSelection()
    _click(cv, QPointF(3000, 3000))
    app().processEvents()
    assert win._prop_bldg_frame.isVisibleTo(win)


# ── Bug 15: labels upright on a door turned 180 ──

def test_bug15_tags_upright_at_180():
    import items
    app()
    seen = []

    class P(QPainter):
        def drawText(self, *a):
            seen.append(self.worldTransform().m11())
            return super().drawText(*a)
    im = QImage(200, 200, QImage.Format.Format_ARGB32)
    p = P(im)
    p.translate(100, 100)
    p.rotate(180)
    items._lbl(p, 'PORCH', 0, 0)
    p.end()
    assert seen and seen[-1] > 0


# ── Bug 16: Esc drops the placement tool ──

def test_bug16_esc_drops_the_window_tool(win):
    from canvas import TOOL_WINDOW, TOOL_SELECT
    win._set_tool(TOOL_WINDOW)
    cv = win._canvas
    cv.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert cv._tool == TOOL_SELECT


# ── Bug 17: Refresh 3D / F5 reopens a closed 3D view ──

def test_bug17_refresh_reopens_a_closed_view(win, monkeypatch):
    from PySide6.QtWidgets import QDialog
    calls = []
    monkeypatch.setattr(win, '_act_show_3d', lambda *a: calls.append('show'))
    monkeypatch.setattr(win, '_refresh_3d_now', lambda *a: calls.append('refresh'))
    dlg = QDialog(win)
    dlg.show()
    dlg._denncad_prewarm = True                 # closed = tucked away, still "visible"
    win._viewer3d_dialog = dlg
    win._tb_refresh_3d()
    assert calls == ['show']
    dlg._denncad_prewarm = False
    win._tb_refresh_3d()
    assert calls == ['show', 'refresh']
    assert win._sc_refresh_3d.key().toString() == 'F5'
    win._viewer3d_dialog = None
    dlg.close()


# ── Want 2: feet by default ──

def test_want2_bare_numbers_are_feet(win, monkeypatch):
    import mainwindow
    from mainwindow import _FeetBox
    box = _FeetBox()
    assert box._parse('22') == 264.0
    assert box._parse('22"') == 22.0
    assert box._parse("10' 6") == 126.0
    assert box._parse('7.5') == 90.0
    monkeypatch.setattr(mainwindow, 'bare_length_unit', lambda: 'in')
    assert box._parse('22') == 22.0
    # the static parser (smoke section 2) keeps bare = inches
    assert mainwindow.MainWindow._parse_length_to_inches('22') == 22.0


# ── Want 3: Garage is a room Kind ──

def test_want3_garage_kind(win):
    from items import RoomItem
    r = RoomItem(240, 264)
    win._canvas.scene().addItem(r)
    _select(win, r)
    assert win._prop_kind.findText('Garage') >= 0
    win._prop_kind.setCurrentText('Garage')
    win._prop_commit_kind()
    assert r.kind == 'Garage' and r.height_in == 120.0 and r.label == 'Garage'
    win._canvas._undo_stack.undo()
    assert r.kind != 'Garage' and not r.label


# ── Want 4: Railing and Stairs fit the default panel width ──

def test_want4_deck_fields_fit_the_panel(win):
    from items import RoomItem
    r = RoomItem(192, 120)
    r.kind = 'Deck'
    win._canvas.scene().addItem(r)
    _select(win, r)
    from PySide6.QtWidgets import QScrollArea
    app().processEvents()
    for key in ('rail_material', 'stairs_to_grade'):
        lbl, cmb = win._prop_deck_opts[key]
        assert cmb.isVisibleTo(win), key
        sa = cmb.parentWidget()
        while sa is not None and not isinstance(sa, QScrollArea):
            sa = sa.parentWidget()
        assert sa is not None
        right = cmb.mapTo(sa.viewport(), QPoint(cmb.width(), 0)).x()
        assert right <= sa.viewport().width() + 1, (key, right, sa.viewport().width())
        assert cmb.width() >= 60, key
    assert win._prop_deck_opts['stairs_to_grade'][0].text() == 'Stairs:'

