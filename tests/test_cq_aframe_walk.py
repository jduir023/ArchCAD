"""A-frame GUI walk 2026-12-17 (Wren, on 3d2ff9a): carry-over B9 and 8 new bugs.

Headless (offscreen) through the real window / widget / 3D build paths.
"""
import json
import math
import uuid

import pytest
from PySide6.QtCore import QPointF, Qt, QEvent
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import viewer3d as v3

PLAN_HEADER = {'version': 3, 'scale_ratio': 48.0, 'paper_w': 8.5, 'paper_h': 11.0,
               'layers': [{'name': 'Layer 0', 'visible': True, 'locked': False}]}

# Wren's A-frame: a 24 x 32 great room under a 12/12 roof, a 24 x 12 loft over the back,
# the entry on the front gable end, two front windows.
AFRAME = [
    {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 288.0, 'h': 384.0, 'label': 'Great room'},
    {'type': 'room', 'x': 0.0, 'y': 240.0, 'w': 288.0, 'h': 144.0, 'label': 'Loft', '_story': 2},
    {'type': 'door', 'x': 126.0, 'y': 0.0, 'width': 36.0, 'height': 80.0, 'rotation': 0.0,
     'door_style': 'entry'},
    {'type': 'window', 'x1': 40.0, 'y1': 0.0, 'x2': 76.0, 'y2': 0.0, 'height': 48.0},
]
AF_EST = {'building_type': 'house', 'ceiling_ht': 8, 'roof_pitch': 12}

# A ranch with a 2-car garage at 1/12 beside it, the OHD on the front, the entry on the side.
SIDE = [
    {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 360.0, 'h': 288.0, 'label': 'Living'},
    {'type': 'room', 'x': 360.0, 'y': 0.0, 'w': 240.0, 'h': 264.0, 'label': 'Garage',
     'kind': 'Garage', 'roof_pitch': 1.0},
    {'type': 'door', 'x': 400.0, 'y': 0.0, 'width': 192.0, 'height': 84.0, 'rotation': 0.0,
     'door_style': 'overhead'},
    {'type': 'door', 'x': 0.0, 'y': 120.0, 'width': 36.0, 'height': 80.0, 'rotation': 90.0,
     'door_style': 'entry'},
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


def _open(win, tmp_path, items, est=None, name='aframe.acad', extra_est=None):
    data = dict(PLAN_HEADER)
    data['items'] = [dict(i, id=str(uuid.uuid4())) for i in items]
    data['estimator'] = dict(est or EST, **(extra_est or {}))
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding='utf-8')
    assert win._canvas.open_project(str(p))
    app().processEvents()
    return win._canvas


def _of(cv, cls):
    return [i for i in cv.scene().items() if isinstance(i, cls)]


def _door_at(cv, x, y):
    from items import DoorItem
    return min(_of(cv, DoorItem), key=lambda d: math.hypot(d.pos().x() - x, d.pos().y() - y))


def _select(win, item):
    sc = win._canvas.scene()
    sc.clearSelection()
    item.setSelected(True)
    app().processEvents()
    win._on_selection_changed(sc.selectedItems())


def _type_angle(win, value):
    box = win._prop_rotation
    box.setValue(float(value))
    box.editingFinished.emit()
    app().processEvents()


def _key(widget, key, text='', mods=Qt.KeyboardModifier.NoModifier):
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, mods, text))
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyRelease, key, mods, text))
    app().processEvents()


# ── bug 1: one Enter on Angle asks to Detach once ──

def test_b1_one_enter_one_detach_prompt(win, tmp_path, monkeypatch):
    cv = _open(win, tmp_path, SIDE)
    d = _door_at(cv, 0.0, 120.0)
    rot0 = d.rotation()
    asked = []

    def _no(*a, **k):
        asked.append(a[2] if len(a) > 2 else '')
        # the question takes the focus: the Angle box fires editingFinished again
        win._prop_rotation.editingFinished.emit()
        return QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, 'question', staticmethod(_no))
    _select(win, d)
    _type_angle(win, 45.0)
    assert len(asked) == 1 and 'Detach' in asked[0]
    assert abs(d.rotation() - rot0) < 1e-6
    assert abs(win._prop_rotation.value() - rot0) < 0.05
    # a later focus-out (the field shows the real angle again) asks nothing
    win._prop_rotation.editingFinished.emit()
    app().processEvents()
    assert len(asked) == 1
    # the next typed angle asks again (the guard is not stuck)
    _type_angle(win, 30.0)
    assert len(asked) == 2


def test_b1_yes_detaches_once(win, tmp_path, monkeypatch):
    cv = _open(win, tmp_path, SIDE)
    d = _door_at(cv, 0.0, 120.0)
    asked = []

    def _yes(*a, **k):
        asked.append(1)
        win._prop_rotation.editingFinished.emit()
        return QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, 'question', staticmethod(_yes))
    _select(win, d)
    n0 = cv._undo_stack.count()
    _type_angle(win, 45.0)
    assert asked == [1]
    assert abs(d.rotation() - 45.0) < 1e-6
    assert cv._undo_stack.count() == n0 + 1               # one undo step


# ── B11 recheck: Ctrl+Z after typing the Angle one key at a time ──

def test_b11_angle_typed_one_key_at_a_time_then_ctrl_z(win, tmp_path):
    cv = _open(win, tmp_path, SIDE)
    d = _door_at(cv, 0.0, 120.0)
    rot0 = d.rotation()
    _select(win, d)
    le = win._prop_rotation.lineEdit()
    le.setFocus()
    le.selectAll()
    flip = rot0 - 180.0 if rot0 > 0 else rot0 + 180.0
    for ch in str(int(flip)):
        key = Qt.Key.Key_Minus if ch == '-' else getattr(Qt.Key, 'Key_' + ch)
        _key(le, key, ch)
    _key(le, Qt.Key.Key_Return)
    assert abs(((d.rotation() - rot0) % 360.0) - 180.0) < 1e-6   # a half turn in place
    mods = Qt.KeyboardModifier.ControlModifier
    from PySide6.QtWidgets import QApplication
    ov = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_Z, mods, 'z')
    QApplication.sendEvent(le, ov)
    assert ov.isAccepted()
    _key(le, Qt.Key.Key_Z, 'z', mods)
    assert abs(d.rotation() - rot0) < 1e-6                         # plan undo, one step


# ── bug 2: a new door on an outside wall (side, rear, front) is an exterior door ──

@pytest.mark.parametrize('at', [(0.0, 60.0), (180.0, 288.0), (60.0, 0.0), (600.0, 150.0)])
def test_b2_new_door_on_an_outside_wall_is_solid_exterior(win, tmp_path, at):
    cv = _open(win, tmp_path, SIDE[:3])
    cv._door_style = 'interior'
    cv._door_style_user = False
    d = cv.add_opening_at(QPointF(*at), 'door')
    assert d is not None
    assert d.on_exterior_wall() and not d.on_interior_partition()
    assert d.door_style == 'entry'


def test_b2_interior_and_garage_doors_keep_their_rules(win, tmp_path):
    items = SIDE[:3] + [{'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 180.0, 'h': 288.0,
                         'label': 'Bedroom'}]
    items[0] = dict(items[0], x=180.0, w=180.0)
    cv = _open(win, tmp_path, items)
    cv._door_style = 'interior'
    cv._door_style_user = False
    inner = cv.add_opening_at(QPointF(180.0, 150.0), 'door')       # Bedroom | Living
    assert inner is not None and inner.door_style == 'interior'
    g = cv.add_opening_at(QPointF(360.0, 150.0), 'door')           # Living | Garage
    assert g is not None and g.garage_to_house() and g.door_style == 'entry'
    cv._door_style_user = True                                    # picked Interior in the tool
    kept = cv.add_opening_at(QPointF(0.0, 200.0), 'door')
    assert kept is not None and kept.door_style == 'interior'


def test_b2_saved_drawings_open_unchanged(win, tmp_path):
    # a door already saved on an outside wall keeps its saved style (old files stay as
    # drawn); only a door placed from now on gets the exterior default
    items = [dict(SIDE[0]), dict(SIDE[3], door_style='interior')]
    cv = _open(win, tmp_path, items)
    d = _door_at(cv, 0.0, 120.0)
    assert d.door_style == 'interior' and d.on_exterior_wall()


# ── bug 3: a per-room low pitch (garage at 1/12) is a membrane roof ──

def test_b3_wing_roof_keeps_the_rooms_pitch():
    pcs = v3._wing_roof_pieces([dict(d) for d in SIDE], 96.0, 6, 16.0)
    assert pcs and len(pcs) == 2
    by = {round(p['x']): p['pitch'] for p in pcs}
    assert by[0] == 6.0 and by[360] == 1.0
    eight = [dict(d) for d in SIDE]
    eight[1]['roof_pitch'] = 8.0
    assert {round(p['x']): p['pitch'] for p in v3._wing_roof_pieces(eight, 96.0, 6, 16.0)}[360] == 8.0


def test_b3_low_pitch_garage_is_membrane_in_denngl_and_quick(win, tmp_path):
    import scene3d
    _open(win, tmp_path, SIDE)
    res = scene3d.MaterialResolver({})
    faces, *_ = win._build_3d_faces('gable', rich=True)
    garage = [f for f in faces if f['m'] in ('roof', 'ridge') and min(p[0] for p in f['v']) > 340.0]
    house = [f for f in faces if f['m'] in ('roof', 'ridge') and min(p[0] for p in f['v']) < 0.0]
    gk = {res.key_for(f) for f in garage}
    hk = {res.key_for(f) for f in house}
    assert gk and all(k.startswith('membrane:') for k in gk), gk       # roof and cap
    assert hk and all(k.startswith('shingle:') for k in hk), hk        # main roof stays shingles
    assert any(f['m'] == 'ridge' for f in garage)
    # Quick: no shingle courses, membrane colour, cap too
    for f in garage:
        rec = {'verts': f['v'], 'detail': f.get('detail'), 'pitch': f.get('pitch')}
        if f['m'] == 'roof':
            assert v3.low_slope_membrane(rec['verts'], rec['detail'])
        else:
            assert v3.low_slope_cap(rec, rec['detail'])
    for f in house:
        if f['m'] == 'ridge':
            assert not v3.low_slope_cap(f, f.get('detail'))
    # metal stays metal
    assert not v3.low_slope_cap({'pitch': 1.0}, 'metal')


# ── bug 4 + bug 7: F3 resets the camera; Refresh 3D keeps the 3D window in front ──

def test_b4_f3_on_a_kept_3d_window_resets_the_camera(win, tmp_path):
    _open(win, tmp_path, AFRAME, AF_EST)
    win._act_show_3d()
    app().processEvents()
    dlg = win._viewer3d_dialog
    assert dlg is not None
    view = dlg._view
    win._act_show_3d()
    app().processEvents()
    home = dict(view._cam)
    view._cam.update({'az': home['az'] + 1.7, 'el': 0.05, 'panx': 120.0, 'scale': home['scale'] * 3})
    dlg._interior.setChecked(True)
    assert view._mode == 'interior'
    win._act_show_3d()                                  # F3 with the 3D window open
    app().processEvents()
    assert win._viewer3d_dialog is dlg and dlg._view is view
    assert view._mode == 'exterior' and not dlg._interior.isChecked()
    for k in ('az', 'el', 'panx', 'pany'):
        assert abs(float(view._cam[k]) - float(home[k])) < 1e-6, k
    assert abs(float(view._cam['scale']) - float(home['scale'])) < 1e-6
    assert dlg._upper.isChecked()


def test_b7_refresh_3d_raises_the_3d_window_but_save_does_not(win, tmp_path, monkeypatch):
    _open(win, tmp_path, SIDE)
    win._act_show_3d()
    app().processEvents()
    dlg = win._viewer3d_dialog
    calls = []
    monkeypatch.setattr(dlg, 'raise_', lambda: calls.append('raise'))
    monkeypatch.setattr(dlg, 'activateWindow', lambda: calls.append('activate'))
    win._mark_3d_stale()
    win._refresh_3d_now()
    assert calls == ['raise', 'activate']
    calls.clear()
    win._refresh_3d_now()                               # up to date: still brought to front
    assert calls == ['raise', 'activate']
    calls.clear()
    win._mark_3d_stale()
    win._refresh_3d_after_save()                        # Save rebuilds but leaves the plan in front
    assert calls == [] and not win._3d_is_stale()
    dlg._denncad_prewarm = True                         # tucked (closed): left alone
    win._raise_3d_window(dlg)
    assert calls == []
    dlg._denncad_prewarm = False


# ── bug 5: a true A-frame; a loft tucked inside a steep roof ──

def _walls_over(faces, z):
    return [f for f in faces if f['m'] in ('wall_ext', 'wall_int') and min(p[2] for p in f['v']) >= z]


def test_b5_loft_under_a_steep_gable_is_tucked_in_the_roof(win, tmp_path):
    _open(win, tmp_path, AFRAME, AF_EST)
    faces, stories, *_ = win._build_3d_faces('gable')
    roofs = [f for f in faces if f['m'] == 'roof']
    assert len(roofs) == 2                               # one roof, no loft roof of its own
    assert not _walls_over(faces, 90.0)                  # no loft box walls
    top = max(p[2] for f in roofs for p in f['v'])
    assert abs(top - (96.0 + 144.0 * 12.0 / 12.0)) < 1.0   # ridge over the first-floor plate
    floors = [f for f in faces if f['m'] == 'floor' and all(abs(p[2] - 96.0) < 0.5 for p in f['v'])]
    assert floors                                        # the loft deck at 8 ft
    assert not [f for f in faces if f['m'] == 'ceiling' and min(p[2] for p in f['v']) > 150.0]
    rails = [f for f in faces if f.get('part') == 'loft_rail']
    assert rails and all(240.0 - 4.0 <= p[1] <= 240.0 + 4.0 for f in rails for p in f['v'])
    assert all(96.0 <= p[2] <= 96.0 + v3.LOFT_RAIL_H + 0.5 for f in rails for p in f['v'])
    assert stories == 2                                  # Upper floor box still turns it off


def test_b5_loft_under_a_low_roof_keeps_its_walls(win, tmp_path):
    _open(win, tmp_path, AFRAME, dict(AF_EST, roof_pitch=6))
    faces, *_ = win._build_3d_faces('gable')
    assert _walls_over(faces, 90.0)                      # old behaviour: a box with walls
    assert not [f for f in faces if f.get('part') == 'loft_rail']


def test_b5_aframe_roof_style(win, tmp_path):
    from mainwindow import ROOF_STYLE_CHOICES
    assert 'aframe' in dict(ROOF_STYLE_CHOICES) and 'aframe' in v3.ROOF_STYLES
    _open(win, tmp_path, AFRAME, AF_EST)
    assert win._set_plan_roof_style('aframe')
    assert win._plan_roof_style() == 'aframe'
    faces, *_ = win._build_3d_faces('aframe')
    roofs = [f for f in faces if f['m'] == 'roof']
    assert len(roofs) == 2
    low = min(p[2] for f in roofs for p in f['v'])
    assert low <= v3.AFRAME_EAVE_Z + 0.5                 # the slopes come down to the floor
    top = max(p[2] for f in roofs for p in f['v'])
    assert abs(top - 240.0) < 1.0
    for f in roofs:                                       # 12 in 12 (45 degrees)
        assert abs(float(f['pitch']) - 12.0) < 1e-6
    ends = [f for f in faces if f['m'] == 'gable' and all(abs(p[1]) < 0.5 for p in f['v'])]
    assert len(ends) >= 3                                 # gable + two wings, down to the floor
    assert min(p[2] for f in ends for p in f['v']) <= 0.5
    assert not _walls_over(faces, 90.0)
    assert [f for f in faces if f.get('part') == 'loft_rail']
    # a shallow pitch is raised to 12 in 12; the plain roof builder agrees
    raw = v3._roof_faces((0, 0, 288, 384), 96.0, 4.0, 'aframe', 12, 1)
    assert raw and all(abs(f['pitch'] - v3.AFRAME_MIN_PITCH) < 1e-6 for f in raw if f['m'] == 'roof')


def test_b5_aframe_pick_round_trips(win, tmp_path):
    import mainwindow
    _open(win, tmp_path, AFRAME, AF_EST, extra_est={'roof_style_3d': 'aframe', 'glass_gable': 'front'})
    assert win._plan_bldg_get('roof_style_3d') == 'aframe'
    assert win._plan_bldg_get('glass_gable') == 'front'
    est = {}
    for k in mainwindow._PLAN_BLDG_DEFAULT:
        v = win._plan_bldg_get(k)
        if v and k != 'siding_pick':
            est[k] = v
    assert est.get('roof_style_3d') == 'aframe' and est.get('glass_gable') == 'front'


# ── bug 6 (carry-over B9): the walk goes to the side entry, never a blank front wall ──

def _hard(win):
    import scene3d
    from denngl_passes.veg_lib import yard, hardscape
    faces, *_ = win._build_3d_faces('gable', rich=True)
    sc = scene3d.build_scene(faces, {'az': 0.6, 'el': 0.6}, 'exterior',
                             {'stage': 'furnished', 'style': 'shaded', 'fixtures': True})
    gz = float((getattr(sc, 'ground', None) or {}).get('z', 0.0))
    lay = yard.plan_layout(sc, gz)
    return lay, hardscape.plan(lay, None)


def test_b6_walk_routes_to_the_side_entry_door(win, tmp_path):
    from denngl_passes.veg_lib import hardscape
    _open(win, tmp_path, SIDE)
    lay, hard = _hard(win)
    assert hard['front'] == (0.0, -1.0)                  # the garage-door side
    walks = hard['walks']
    assert len(walks) >= 2
    door = hard['walk_door']
    assert door[0] < 3.0 and door[2] > -3.0 and 115.0 < (door[1] + door[3]) / 2 < 160.0
    w0 = walks[0]                                         # out of the side door
    assert w0[2] >= -hardscape.WALK_GAP - 3.0 and w0[2] <= 0.0
    assert w0[1] <= door[1] + 2.0 and w0[3] >= door[3] - 2.0
    d = hard['drive']
    assert d is not None and d[0] < 496.0 < d[2]          # in front of the OHD
    last = walks[-1]
    assert abs(last[2] - d[0]) < 1e-6 or abs(last[0] - d[2]) < 1e-6 or (
        last[0] < d[2] and d[0] < last[2] and last[1] < d[3] and d[1] < last[3])
    house = [(0.0, 0.0, 360.0, 288.0), (360.0, 0.0, 600.0, 264.0)]
    for r in hardscape.slabs(hard):
        assert not hardscape._hit(r, house, -0.5)
    # no stub walk up to the blank front of the Living
    for w in walks:
        assert not (w[3] >= -hardscape.WALK_GAP - 0.5 and w[0] < 340.0 and w[2] > 20.0)


def test_b6_no_entry_door_anywhere_means_no_stub_walk():
    from denngl_passes.veg_lib import hardscape
    lay = {'walls': [], 'rooms': [[0, 0, 360, 288], [360, 0, 600, 264]],
           'blockers': [], 'paved': [],
           'doors': [[399.0, -0.35, 593.0, 1.75]]}        # only the OHD
    h = hardscape.plan(lay, None)
    assert h['drive'] is not None and h['walks'] == []
    # a front entry still gets its walk from the front door
    lay2 = dict(lay, doors=lay['doors'] + [[150.0, -0.35, 186.0, 1.75]])
    h2 = hardscape.plan(lay2, None)
    assert h2['walks'] and abs((h2['walks'][0][0] + h2['walks'][0][2]) / 2 - 168.0) < 1e-6
    # side entry, no drive room: straight on toward the street along the side
    lay3 = {'walls': [], 'rooms': [[0, 0, 360, 288]], 'blockers': [], 'paved': [],
            'doors': [[-0.25, 120.25, 1.5, 155.75]]}
    h3 = hardscape.plan(lay3, None)
    assert h3['front'] == (-1.0, 0.0)                     # the entry face is the front
    assert h3['walks']
    w = h3['walks'][0]
    assert abs((w[1] + w[3]) / 2 - 138.0) < 1e-6          # from the door, not a blank stretch
    d = h3['drive']
    assert d is None or not (d[1] < 155.75 + 6.0 and 120.25 - 6.0 < d[3])   # drive clear of the door


# ── bug 8: a window wall (glass gable end) ──

@pytest.mark.parametrize('style', ['gable', 'aframe'])
def test_b8_glass_gable_front_and_both(win, tmp_path, style):
    _open(win, tmp_path, AFRAME, AF_EST)
    assert win._prop_bldg_glass.findData('front') >= 0
    none, *_ = win._build_3d_faces(style)
    assert not [f for f in none if f.get('glass_gable')]
    win._set_plan_glass_gable('front')
    front, *_ = win._build_3d_faces(style)
    gl = [f for f in front if f.get('glass_gable')]
    assert len(gl) == 1 and gl[0]['m'] == 'glass'
    assert all(p[1] < 1.0 for p in gl[0]['v'])            # the entry (front) end, y = 0
    assert min(p[2] for p in gl[0]['v']) >= 95.0          # over the plate: the wall keeps its door
    mull = [f for f in front if f['m'] == 'trim' and all(-6.0 < p[1] < 0.5 for p in f['v'])
            and min(p[2] for p in f['v']) >= 94.0]
    assert len(mull) >= 3                                 # transom + mullions
    win._set_plan_glass_gable('both')
    both, *_ = win._build_3d_faces(style)
    assert len([f for f in both if f.get('glass_gable')]) == 2
    win._set_plan_glass_gable('none')
    assert win._plan_bldg_get('glass_gable') is None


def test_b8_glass_gable_renders_in_quick(win, tmp_path):
    from viewer3d import Viewer3DWidget
    _open(win, tmp_path, AFRAME, AF_EST)
    win._set_plan_glass_gable('front')
    faces, *_ = win._build_3d_faces('aframe', rich=False)
    view = Viewer3DWidget()
    try:
        view.resize(480, 320)
        view.set_model(faces)
        p = tmp_path / 'af.png'
        assert view.save_png(str(p), supersample=1)
    finally:
        view.close()
