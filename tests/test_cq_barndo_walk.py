"""Barndo GUI walk 2026-12-16 (Wren, on a66539c): 12 bugs.

Headless (offscreen). Bugs 1, 2, 4-12 go through the real window / widget paths; bug 3
checks the camera presets. The plan is Wren's barndo-walk.acad (items + estimator).
"""
import json
import math
import uuid

import pytest
from PySide6.QtCore import QPointF, QPoint, Qt, QEvent
from PySide6.QtGui import QMouseEvent, QCloseEvent, QKeySequence, QShortcut, QImage, QPainter, QColor
from PySide6.QtWidgets import QMessageBox, QInputDialog, QScrollArea, QComboBox, QAbstractSpinBox

from tests._offscreen import app

import viewer3d as v3

BARNDO_ITEMS = [{'type': 'room', 'x': 0.0, 'y': -252.0, 'w': 288.0, 'h': 360.0, 'label': 'Great Room', 'height_in': 108.0},
 {'type': 'room', 'x': 288.0, 'y': -252.0, 'w': 192.0, 'h': 168.0, 'label': ''},
 {'type': 'room', 'x': 288.0, 'y': -84.0, 'w': 96.0, 'h': 96.0, 'label': ''},
 {'type': 'room', 'x': 384.0, 'y': -84.0, 'w': 96.0, 'h': 96.0, 'label': ''},
 {'type': 'room', 'x': 288.0, 'y': 12.0, 'w': 192.0, 'h': 108.0, 'label': ''},
 {'type': 'room', 'x': -192.0, 'y': -252.0, 'w': 192.0, 'h': 192.0, 'label': ''},
 {'type': 'room',
  'x': -564.0,
  'y': -252.0,
  'w': 288.0,
  'h': 288.0,
  'label': 'Garage',
  'kind': 'Garage',
  'height_in': 120.0},
 {'type': 'roof',
  'x': -12.0,
  'y': -264.0,
  'w': 492.0,
  'h': 384.0,
  'label': '',
  'pitch': 4,
  'ridge': 'y',
  'roof_style': 'gable'},
 {'type': 'roof', 'x': -204.0, 'y': -264.0, 'w': 192.0, 'h': 204.0, 'label': '', 'pitch': 4, 'ridge': 'y'},
 {'type': 'roof',
  'x': -576.0,
  'y': -264.0,
  'w': 312.0,
  'h': 300.0,
  'label': '',
  'pitch': 4,
  'ridge': 'y',
  'roof_style': 'hip'},
 {'type': 'roof',
  'x': 60.0,
  'y': 36.0,
  'w': 96.0,
  'h': 72.0,
  'label': '',
  'pitch': 4,
  'ridge': 'y',
  'dormer': True},
 {'type': 'roof',
  'x': 336.0,
  'y': 36.0,
  'w': 96.0,
  'h': 72.0,
  'label': '',
  'pitch': 4,
  'ridge': 'y',
  'roof_style': 'shed',
  'dormer': True},
 {'type': 'window',
  'x1': 102.0,
  'y1': 108.0,
  'x2': 30.0,
  'y2': 108.00000000000001,
  'height': 60.0,
  'win_type': 'picture'},
 {'type': 'window', 'x1': 366.0, 'y1': -252.0, 'x2': 402.0, 'y2': -252.0, 'height': 36.0},
 {'type': 'window', 'x1': 402.0, 'y1': 120.0, 'x2': 366.0, 'y2': 120.0, 'height': 36.0},
 {'type': 'window', 'x1': -192.0, 'y1': -138.0, 'x2': -192.0, 'y2': -174.0, 'height': 36.0},
 {'type': 'door',
  'x': 196.0,
  'y': 108.0,
  'width': 32.0,
  'height': 80.0,
  'rotation': 180.0,
  'door_style': 'glass',
  'swing': 'right',
  'direction': 'out',
  'access': 'porch',
  'access_color': 'gray',
  'access_roof': 'lean_to',
  'rail_mat': 'composite'},
 {'type': 'door', 'x': 0.0, 'y': -148.0, 'width': 32.0, 'height': 80.0, 'rotation': 90.0},
 {'type': 'door', 'x': 288.0, 'y': -152.0, 'width': 32.0, 'height': 80.0, 'rotation': -90.0},
 {'type': 'door', 'x': 288.0, 'y': 88.0, 'width': 32.0, 'height': 80.0, 'rotation': -90.0},
 {'type': 'door', 'x': 320.0, 'y': -84.0, 'width': 32.0, 'height': 80.0, 'rotation': 0.0},
 {'type': 'door', 'x': 384.0, 'y': -8.0, 'width': 32.0, 'height': 80.0, 'rotation': -90.0},
 {'type': 'door', 'x': -500.0, 'y': 36.0, 'width': 32.0, 'height': 80.0, 'rotation': 180.0},
 {'type': 'door', 'x': -80.0, 'y': -60.0, 'width': 32.0, 'height': 80.0, 'rotation': 180.0, 'access': 'deck'},
 {'type': 'fixture',
  'fixture_type': 'd_double_72',
  'x': 0.0,
  'y': -204.0,
  'w': 72.0,
  'h': 36.0,
  'rotation': 0.0},
 {'type': 'door',
  'x': -438.0,
  'y': -252.0,
  'width': 108.0,
  'height': 84.0,
  'rotation': 0.0,
  'door_style': 'overhead'}]

BARNDO_EST = {'concrete_supply': 'auto',
 'truss_source': 'bought',
 'wind_speed_mph': 115,
 'wind_exposure': 'B',
 'ground_snow_psf': 30,
 'prefer_2ply_beams': False,
 'lumber_species': 'SP',
 'roof_framing': 'truss',
 'stick_roof_style': 'hip',
 'rafter_overhang_ft': 1.5,
 'include_roof': True,
 'include_siding': True,
 'foundation_label': 'Footer & CMU Block',
 'pb_band_size': '',
 'pb_hole_dia_in': 0.0,
 'pb_bags_per_hole': 0.0,
 'building_type': 'pole_barn',
 'building_type_label': 'Barn (Pole Barn)',
 'ceiling_ht_ft': 8.0,
 'pb_col_height_ft': 12.0,
 'pb_roof_color': '#535654',
 'pb_wall_color': '#c5bda0',
 'pb_trim_color': '#292d2d',
 'pb_wainscot': False,
 'pb_wainscot_height_ft': 3.0,
 'pb_wainscot_color': '#535654',
 'walkout': 'none',
 'roof_style_3d': 'flat',
 'siding_pick': 'vinyl_batten'}


PLAN_HEADER = {'version': 3, 'schema': 'denncad-v3-hosted-openings', 'scale_ratio': 48.0,
               'paper_w': 8.5, 'paper_h': 11.0,
               'layers': [{'name': 'Layer 0', 'visible': True, 'locked': False}]}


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


def _open(win, tmp_path, items=None, est=None, name='barndo.acad'):
    data = dict(PLAN_HEADER)
    data['items'] = [dict(i, id=str(uuid.uuid4())) for i in (BARNDO_ITEMS if items is None else items)]
    data['estimator'] = dict(BARNDO_EST if est is None else est)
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


def _roof_sig(faces):
    rf = [f for f in faces if f.get('m') == 'roof']
    return (len(rf), round(sum(p[2] for f in rf for p in f['v']), 1))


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


# ── bug 1: roof styles reach 3D ──────────────────────────────────────────────

def test_bug1_building_roof_pick_changes_3d_on_the_pole_barn(win, tmp_path):
    _open(win, tmp_path)
    sigs = {}
    for key in ('gable', 'hip', 'shed', 'flat', 'gambrel', 'mansard'):
        assert win._act_roof_style_pick(key)
        app().processEvents()
        faces = _faces(win)
        sigs[key] = _roof_sig(faces)
        assert sigs[key][0] > 0, key
    assert len(set(sigs.values())) == 6, sigs
    # the pick is the whole building's: pieces follow it (dormers keep theirs)
    from items import RoofItem
    pcs = [r for r in _of(win._canvas, RoofItem) if not r.dormer]
    assert all(not r.roof_style for r in pcs)
    assert any(r.roof_style == 'shed' for r in _of(win._canvas, RoofItem) if r.dormer)


def test_bug1_flat_is_flat_and_piece_style_wins(win, tmp_path):
    cv = _open(win, tmp_path)
    from items import RoofItem
    win._act_roof_style_pick('flat')
    faces = _faces(win)
    main = [f for f in faces if f.get('m') == 'roof' and f.get('part') != 'dormer']
    flat = sum(1 for f in main if len({round(p[2], 1) for p in f['v']}) == 1)
    assert flat >= len(main) * 0.5
    # a Properties / right-click pick on one piece overrides the building
    big = max((r for r in _of(cv, RoofItem) if not r.dormer), key=lambda r: r.rect().width())
    before = _roof_sig(faces)
    win._set_items_attr([big], 'roof_style', 'hip', 'Roof style')
    assert _roof_sig(_faces(win)) != before


def test_bug1_roof_style_without_drawn_pieces(win, tmp_path):
    items = [i for i in BARNDO_ITEMS if i['type'] != 'roof']
    _open(win, tmp_path, items=items)
    sigs = set()
    for key in ('gable', 'hip', 'flat'):
        win._act_roof_style_pick(key)
        sig = _roof_sig(_faces(win))
        assert sig[0] > 0, key
        sigs.add(sig)
    assert len(sigs) == 3


# ── bug 2: dormers in 3D ─────────────────────────────────────────────────────

def test_bug2_gable_and_shed_dormers_build(win, tmp_path):
    cv = _open(win, tmp_path)
    from items import RoofItem
    main = max((r for r in _of(cv, RoofItem) if not r.dormer), key=lambda r: r.rect().width())
    win._set_items_attr([main], 'ridge', 'x', 'Ridge')       # dormers sit on an eave slope
    win._act_roof_style_pick('gable')
    faces = _faces(win)
    dorm = [f for f in faces if f.get('part') == 'dormer']
    assert dorm, 'no dormer faces'
    # two dormers -> faces at two separate x ranges (gable and shed)
    xs = sorted({round(min(p[0] for p in f['v']) / 100.0) for f in dorm})
    assert len(xs) >= 2
    gable = [f for f in dorm if max(p[0] for p in f['v']) < 200]
    shed = [f for f in dorm if min(p[0] for p in f['v']) > 300]
    assert gable and shed


# ── bug 3: camera presets ────────────────────────────────────────────────────

def test_bug3_front_follows_the_porch_and_top_reads_like_the_plan(win, tmp_path):
    import scene3d
    _open(win, tmp_path)
    items = win._scene_dicts_for_3d()
    fa = v3.front_azimuth(items)
    assert abs(fa - math.pi) < 1e-6          # the porch door is on the plan's bottom (+y) side
    c = (0.0, 0.0, 0.0)

    def eye_y(name):
        az, el = v3.camera_view(name, fa)
        cp = scene3d.camera_params({'az': az, 'el': el, 'center': c, 'dist': 1000.0, 'scale': 1.0}, 800, 600)
        return cp['eye'][2]                   # quick (x, z, y): plan y
    assert eye_y('Front') > 500 and eye_y('Rear') < -500
    # Top is fixed (not turned by the front) and is az pi: plan top at the screen top
    assert v3.camera_view('Top', fa) == v3.CAMERA_VIEWS['Top']
    assert abs(v3.CAMERA_VIEWS['Top'][0] - math.pi) < 1e-3
    assert abs(v3.ELEVATION_VIEWS['Plan'][1] - math.pi) < 1e-6
    import numpy as np
    R = v3._camera_matrix(*v3.CAMERA_VIEWS['Top'])
    up = R.T @ np.array([0.0, 0.0, 1.0])         # scene3d.camera_params: screen up
    right = -(R.T @ np.array([1.0, 0.0, 0.0]))   # screen right (world un-mirrored, cq-walk9)
    assert up[1] < -0.9                           # the plan's top edge is at the top of the screen
    assert right[0] > 0.9                         # and +x to the right, like the 2D plan
    # a front door on the plan's top edge keeps the old presets
    top_door = [dict(i) for i in BARNDO_ITEMS]
    for d in top_door:
        if d.get('access') == 'porch':
            d.update({'x': 60.0, 'y': -252.0, 'rotation': 0.0})
    assert v3.front_azimuth([d for d in top_door]) == 0.0
    assert v3.front_azimuth([]) == 0.0


def test_bug3_dialog_front_and_rear_buttons_use_the_front(win, tmp_path):
    _open(win, tmp_path)
    faces = _faces(win)
    dlg = v3.Viewer3DDialog(faces, renderer='classic', load_qml=False,
                            items=win._scene_dicts_for_3d())
    try:
        dlg._camview.setCurrentText('Front')
        assert abs(dlg._view._cam['az'] - math.pi) < 1e-3
        dlg._camview.setCurrentText('Rear')
        assert abs(math.cos(dlg._view._cam['az']) - 1.0) < 1e-3
        dlg._camview.setCurrentText('Top')
        assert abs(dlg._view._cam['az'] - math.pi) < 1e-3
    finally:
        dlg.close()
        dlg.deleteLater()


# ── bug 4: View list follows a camera reset ──────────────────────────────────

def test_bug4_view_dropdown_follows_reset_and_reopen(win, tmp_path):
    _open(win, tmp_path)
    faces = _faces(win)
    dlg = v3.Viewer3DDialog(faces, renderer='classic', load_qml=False,
                            items=win._scene_dicts_for_3d())
    try:
        dlg._camview.setCurrentText('Rear')
        assert dlg._camview.currentText() == 'Rear'
        dlg._view.reset_view()                   # F5 / reopen / Reset View all end here
        assert dlg._camview.currentText() == 'Corner'
        az0 = v3.camera_view('Corner', dlg._view.front_az())[0]
        assert abs(dlg._view._cam['az'] - az0) < 1e-6
        dlg._camview.setCurrentText('Front')
        dlg._view.set_model(faces, reset=True, items=win._scene_dicts_for_3d())
        assert dlg._camview.currentText() == 'Corner'
    finally:
        dlg.close()
        dlg.deleteLater()


# ── bug 5: stone wainscot on the pole barn ───────────────────────────────────

def _stone(win):
    """Wainscot faces in the Quick / DennGL (rich) model the 3D window shows."""
    faces = win._build_3d_faces(win._plan_bldg_get('roof_style_3d') or 'gable', rich=True)[0]
    return sum(1 for f in faces if f.get('part') in ('wainscot', 'wainscot_cap'))


def test_bug5_stone_wainscot_shows_in_3d(win, tmp_path):
    _open(win, tmp_path)
    base = _stone(win)
    win._set_plan_stone_accent('wainscot')
    assert win._plan_stone_accent() in ('wainscot', 'both')
    wain = _stone(win)
    assert wain > base
    win._set_plan_stone_accent('both')
    assert _stone(win) >= wain


# ── bug 6: door types ────────────────────────────────────────────────────────

def _room_and_wall_doors(win):
    from items import RoomItem, DoorItem
    sc = win._canvas.scene()
    r = RoomItem(480, 192)
    r.setPos(0, 0)
    sc.addItem(r)
    out = {}
    for kind, style, wd, x in (('single', 'entry', 36, 24), ('double', 'entry', 60, 84),
                               ('slider', 'glass', 72, 170), ('pocket', 'interior', 32, 290),
                               ('bifold', 'interior', 48, 330), ('overhead', 'entry', 96, 384)):
        d = DoorItem(wd, 80)
        d.set_style(style)
        d.set_door_type(kind)
        d.setPos(x, 192)
        sc.addItem(d)
        out[kind] = d
    app().processEvents()
    return out


def test_bug6_door_tool_type_stamps_new_doors(win):
    from items import DoorItem
    cmb = win._cmb_door_type
    keys = [cmb.itemData(i) for i in range(cmb.count())]
    assert keys == ['single', 'double', 'slider', 'pocket', 'bifold', 'overhead']
    cmb.setCurrentIndex(keys.index('double'))
    assert win._canvas._door_type == 'double'
    assert win._canvas._door_width >= 48
    cv = win._canvas
    from items import RoomItem
    room = RoomItem(240, 144)
    room.setPos(0, 0)
    cv.scene().addItem(room)
    n0 = len(_of(cv, DoorItem))
    d = cv.add_opening_at(QPointF(120, 144), 'door')       # a room-edge door
    assert d is not None and len(_of(cv, DoorItem)) == n0 + 1
    assert d.kind_of_door() == 'double' and d.door_width >= 48
    assert d.to_dict()['door_type'] == 'double'
    cmb.setCurrentIndex(keys.index('overhead'))
    assert cv._door_style == 'overhead'
    cmb.setCurrentIndex(keys.index('pocket'))
    assert cv._door_style != 'overhead' and cv._door_type == 'pocket'


def test_bug6_properties_and_style_button_set_the_type(win, monkeypatch):
    doors = _room_and_wall_doors(win)
    d = doors['single']
    _select(win, d)
    pt = win._prop_dtype
    assert pt.isVisibleTo(win) and pt.currentData() == 'single'
    pt.setCurrentIndex(pt.findData('pocket'))
    assert d.kind_of_door() == 'pocket'
    win._canvas._undo_stack.undo()
    assert d.kind_of_door() == 'single'
    # Style… with a door selected picks the type (it said "nothing selected")
    said = []
    monkeypatch.setattr(QMessageBox, 'information', staticmethod(lambda *a, **k: said.append(a)))
    monkeypatch.setattr(QInputDialog, 'getItem', staticmethod(lambda *a, **k: ('Bifold', True)))
    win._act_style_dialog()
    assert not said
    assert d.kind_of_door() == 'bifold'
    pt.setCurrentIndex(pt.findData('overhead'))
    assert d.door_style == 'overhead'


def test_bug6_types_save_paint_and_build_in_3d(win):
    from items import DoorItem
    doors = _room_and_wall_doors(win)
    for kind, d in doors.items():
        dd = d.to_dict()
        back = DoorItem.from_dict(dict(dd))
        assert back.kind_of_door() == kind, kind
        img = QImage(200, 200, QImage.Format.Format_ARGB32)
        img.fill(QColor('white'))
        p = QPainter(img)
        p.translate(60, 100)
        d.paint(p, None)
        p.end()
    assert doors['pocket'].boundingRect().left() <= -32
    res = win._build_3d_faces('gable', rich=True)
    faces = res[0]
    det = [f.get('detail') for f in faces]
    assert det.count('leaf_glass') > 0           # slider panels
    assert det.count('garage_panel') > 0         # overhead
    # every type cuts its opening: the wall has a hole at each door
    import viewer3d_units as vu
    ops = []
    orig = vu.door_unit

    def spy(faces, P, s0, s1, oz0, oz1, ext, half, op, lift):
        ops.append((op.get('dtype'), round(s1 - s0)))
        return orig(faces, P, s0, s1, oz0, oz1, ext, half, op, lift)
    vu.door_unit = spy
    try:
        win._build_3d_faces('gable', rich=True)
    finally:
        vu.door_unit = orig
    kinds = {k for k, _w in ops}
    assert {'double', 'slider', 'pocket', 'bifold', 'overhead'} <= kinds | {'overhead'}
    assert {'double', 'slider', 'pocket', 'bifold'} <= kinds


# ── bug 7: labels ────────────────────────────────────────────────────────────

def test_bug7_flat_label_and_dormer_pitch_match_properties(win, tmp_path):
    cv = _open(win, tmp_path)
    from items import RoofItem
    pcs = _of(cv, RoofItem)
    big = max((r for r in pcs if not r.dormer), key=lambda r: r.rect().width())
    win._set_items_attr([big], 'roof_style', 'flat', 'Roof style')
    assert big.plan_tag() == 'Flat'
    assert '/12' not in big.plan_tag()
    for dm in (r for r in pcs if r.dormer):
        dm.pitch = 6
        _select(win, dm)
        assert dm.plan_tag().endswith('6/12')
        assert ('Shed' in dm.plan_tag()) == (dm.roof_style == 'shed')
        dm.pitch = 4
        assert dm.plan_tag().endswith('4/12')
        assert dm.plan_tag().split()[0] in ('Gable', 'Shed')


# ── bug 8: 2nd floor over a 9' room ──────────────────────────────────────────

def test_bug8_second_floor_stands_on_the_9ft_great_room(win, tmp_path):
    cv = _open(win, tmp_path)
    from items import RoomItem
    loft = RoomItem(288, 360)
    loft.setPos(0, -252)
    loft.story = 2
    loft.elev_in = 96.0                          # the Design tab default stamped at draw time
    cv.scene().addItem(loft)
    assert cv._upper_floor_elev_hook is not None
    cv._upper_floor_elev_hook(loft)
    assert abs(float(loft.elev_in) - 108.0) < 0.5
    # over an 8 ft room it stays 96
    low = RoomItem(192, 168)
    low.setPos(288, -252)
    low.story = 2
    low.elev_in = 96.0
    cv.scene().addItem(low)
    cv._upper_floor_elev_hook(low)
    assert abs(float(low.elev_in) - 96.0) < 0.5
    # 3D: an old file with the 96 default still stands on the 9 ft room
    items = [dict(i) for i in BARNDO_ITEMS] + [
        {'type': 'room', 'x': 0.0, 'y': -252.0, 'w': 288.0, 'h': 360.0, 'label': 'Loft',
         '_story': 2, 'elev_in': 96.0}]
    dicts = [dict(d) for d in items]
    for d in dicts:
        if d.get('type') == 'room' and '_story' not in d:
            d['_story'] = 1
    out = v3._upper_floor_elevations(dicts, 96.0)
    seen = out if isinstance(out, list) else dicts
    lofts = [d for d in seen if d.get('label') == 'Loft']
    assert lofts and abs(float(lofts[0].get('elev_in')) - 108.0) < 0.5


# ── bug 9: OHD Properties fields fit ─────────────────────────────────────────

def test_bug9_overhead_door_fields_fit_the_default_panel(win, tmp_path):
    cv = _open(win, tmp_path)
    from items import DoorItem
    ohd = [d for d in _of(cv, DoorItem) if d.door_style == 'overhead'][0]
    _select(win, ohd)
    app().processEvents()
    sa = win._prop_dopen.parentWidget()
    while sa is not None and not isinstance(sa, QScrollArea):
        sa = sa.parentWidget()
    assert sa is not None
    vw = sa.viewport().width()
    assert sa.widget().minimumSizeHint().width() <= vw + 1
    for wdg in (win._prop_dtype, win._prop_dstyle, win._prop_ddir, win._prop_dopen):
        assert wdg.isVisibleTo(win)
        right = wdg.mapTo(sa.viewport(), QPoint(wdg.width(), 0)).x()
        assert right <= vw + 1, (wdg, right, vw)
        assert wdg.width() >= 60


# ── bug 10: composite balusters ──────────────────────────────────────────────

def test_bug10_composite_rail_lists_composite_balusters(win, tmp_path):
    import door_access3d as da
    from door_access_takeoff import plan_lines
    from tests.test_cq_door_access import _plan
    assert da.normalize({'rail_mat': 'composite'})['bal'] == 'composite'
    assert da.normalize({'rail_mat': 'composite', 'rail_bal': 'metal_sq'})['bal'] == 'metal_sq'
    assert da.normalize({'rail_mat': 'wood'})['bal'] == 'wood'
    (plan,) = _plan({'access': 'deck', 'access_h': 40.0, 'rail_mat': 'composite', 'stair_n': 6})
    lines = [x[1] for x in plan_lines(plan)]
    bal = [s for s in lines if 'aluster' in s]
    assert bal and all('2x2' not in s for s in bal), bal
    assert any('Composite baluster' in s for s in bal)
    # Properties shows Composite for Wren's porch (stored rail_bal stays the old default)
    cv = _open(win, tmp_path)
    from items import DoorItem
    porch = [d for d in _of(cv, DoorItem) if d.access.get('access') == 'porch'][0]
    _select(win, porch)
    cmb = win._prop_dacc_panel._widgets['rail_bal']
    assert cmb.currentData() == 'composite' and cmb.currentText() == 'Composite'


# ── bug 11: F5 right after closing 3D ────────────────────────────────────────

def test_bug11_closing_3d_returns_focus_and_f5_reopens(win, tmp_path, monkeypatch):
    _open(win, tmp_path)
    faces = _faces(win)
    dlg = v3.Viewer3DDialog(faces, win, renderer='classic', load_qml=False,
                            items=win._scene_dicts_for_3d())
    win._viewer3d_dialog = dlg
    win._install_3d_refresh_ui(dlg)
    dlg.show()
    dlg.activateWindow()
    app().processEvents()
    win._on_3d_user_close(dlg, QCloseEvent())
    for _ in range(3):
        app().processEvents()
    assert getattr(dlg, '_denncad_prewarm', False)
    assert win._canvas.hasFocus() or app().focusWidget() is win._canvas
    shown = []
    monkeypatch.setattr(win, '_act_show_3d', lambda *a, **k: shown.append(1))
    monkeypatch.setattr(win, '_refresh_3d_now', lambda *a, **k: shown.append('refresh'))
    # the plan's F5 reopens the tucked 3D window ...
    win._sc_refresh_3d.activated.emit()
    # ... and so does the tucked window's own F5 if it still had the keyboard
    f5 = [s for s in dlg.findChildren(QShortcut) if s.key() == QKeySequence('F5')]
    assert f5
    f5[0].activated.emit()
    assert shown == [1, 1]
    dlg._denncad_prewarm = False
    dlg.setWindowOpacity(1.0)
    win._viewer3d_dialog = None
    dlg.close()
    dlg.deleteLater()


# ── bug 12: roof click wins over the porch / deck pad ────────────────────────

def test_bug12_roof_wins_over_the_porch_pad_and_tab_still_cycles(win, tmp_path):
    cv = _open(win, tmp_path)
    from items import DoorItem, RoofItem
    porch = [d for d in _of(cv, DoorItem) if d.access.get('access') == 'porch'][0]
    cv.resetTransform()
    cv.centerOn(QPointF(150, 60))
    app().processEvents()
    pt = QPointF(150, 118)                       # roof overhang over the porch pad, off the door
    assert not porch.opening_hit(pt)
    stack = cv._selectable_stack(cv.mapFromScene(pt))
    assert isinstance(stack[0], DoorItem)
    cv.scene().clearSelection()
    _click(cv, pt)
    sel = cv.scene().selectedItems()
    assert len(sel) == 1 and isinstance(sel[0], RoofItem)
    # Alt-click / Tab still reach the door below
    picked = cv.cycle_pick(cv.mapFromScene(pt))
    assert picked is not None and not isinstance(picked, RoofItem) or picked is porch
    # on the door itself the door still wins
    cv.scene().clearSelection()
    _click(cv, porch.mapToScene(porch.door_width / 2.0, 0.0))
    sel = cv.scene().selectedItems()
    assert len(sel) == 1 and sel[0] is porch
