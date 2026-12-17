"""Tudor GUI walk 2026-12-17 (Wren, on 63e7e7f): carry-over B5 (loft tuck) and 7 new bugs,
plus the cross-gable gap.

Headless (offscreen) through the real window / widget / 3D build paths.
"""
import json
import math
import uuid

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt, QEvent
from PySide6.QtGui import QWheelEvent, QMouseEvent
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import viewer3d as v3

PLAN_HEADER = {'version': 3, 'scale_ratio': 48.0, 'paper_w': 8.5, 'paper_h': 11.0,
               'layers': [{'name': 'Layer 0', 'visible': True, 'locked': False}]}

# Wren's Tudor scratch plan (tudor-scratch.acad): a 28 x 24 house with its own 12/12 Roof
# pitch, a 12 x 22 garage at 1/12, a 20 x 8 rear patio, a blank-named 20 x 12 Story-2 room
# over the middle, a 7 x 7 closet whose Floor was left at 8 ft, a side entry on the left
# wall, a rear door to the patio, the garage-to-house door and a front picture window.
TUDOR = [
    {'type': 'room', 'x': -252.0, 'y': -120.0, 'w': 336.0, 'h': 288.0, 'label': '',
     'roof_pitch': 12},
    {'type': 'room', 'x': 84.0, 'y': -96.0, 'w': 144.0, 'h': 264.0, 'label': 'Garage',
     'roof_pitch': 1, 'kind': 'Garage', 'height_in': 120.0},
    {'type': 'room', 'x': -252.0, 'y': -216.0, 'w': 240.0, 'h': 96.0, 'label': '',
     'kind': 'Patio'},
    {'type': 'room', 'x': -204.0, 'y': -48.0, 'w': 240.0, 'h': 144.0, 'label': '',
     '_story': 2, 'elev_in': 96.0},
    {'type': 'room', 'x': 0.0, 'y': 84.0, 'w': 84.0, 'h': 84.0, 'label': '', 'elev_in': 96.0},
    {'type': 'door', 'x': -252.0, 'y': 124.0, 'width': 32.0, 'height': 80.0,
     'rotation': -90.0, 'door_style': 'entry'},
    {'type': 'door', 'x': -148.0, 'y': -120.0, 'width': 32.0, 'height': 80.0,
     'rotation': 0.0, 'door_style': 'entry'},
    {'type': 'door', 'x': 84.0, 'y': -20.0, 'width': 32.0, 'height': 80.0,
     'rotation': -90.0, 'door_style': 'entry'},
    {'type': 'door', 'x': 0.0, 'y': 148.0, 'width': 32.0, 'height': 80.0, 'rotation': -90.0},
    {'type': 'window', 'x1': -126.0, 'y1': 168.0, 'x2': -162.0, 'y2': 168.0, 'height': 36.0,
     'win_type': 'picture'},
]
EST = {'building_type': 'building', 'ceiling_ht_ft': 8.0, 'ceiling_ht': 8}
HOUSE = (-252.0, -120.0, 84.0, 168.0)

# A true two-story (Colonial) under a steep room pitch: the 2nd floor covers the 1st.
COLONIAL = [
    {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 360.0, 'h': 288.0, 'label': 'Living',
     'roof_pitch': 12},
    {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 360.0, 'h': 288.0, 'label': 'Bedrooms',
     '_story': 2},
    {'type': 'door', 'x': 160.0, 'y': 288.0, 'width': 36.0, 'height': 80.0, 'rotation': 0.0,
     'door_style': 'entry'},
]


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


def _open(win, tmp_path, items, est=None, name='tudor.acad', extra_est=None):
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


def _type(box, text):
    box.setText(text)
    box.editingFinished.emit()
    app().processEvents()


def _main_planes(faces):
    return v3._attic_planes(faces, HOUSE, 0.0)


def _pokes(faces, rect=(-250.0, -118.0, 80.0, 166.0)):
    """Non-roof vertices over the house that stand above the main roof's surface."""
    planes = _main_planes(faces)
    out = []
    for f in faces:
        if f.get('m') in v3._ATTIC_NOCLIP or not f.get('v'):
            continue
        for p in f['v']:
            if rect[0] <= p[0] <= rect[2] and rect[1] <= p[1] <= rect[3]:
                zr = min(oz - (nx * (p[0] - ox) + ny * (p[1] - oy)) / nz
                         for ox, oy, oz, nx, ny, nz in planes)
                if p[2] > zr + 0.5:
                    out.append((f['m'], f.get('lift'), p))
                    break
    return out


# ── bug 1 (B5 carry-over): an upper room under the 12/12 gable is tucked, not a box ──

@pytest.mark.parametrize('rich', [False, True])
def test_b1_upper_room_tucked_under_steep_room_pitch(win, tmp_path, rich):
    _open(win, tmp_path, TUDOR)
    faces, *_ = win._build_3d_faces('gable', rich=rich)
    roofs = [f for f in faces if f['m'] == 'roof']
    # no roof of its own over the Story-2 room (it had a 4/12 lid at 186-216 in)
    assert not [f for f in roofs if f.get('pitch') not in (1.0, 12.0)]
    assert max(p[2] for f in roofs for p in f['v']) <= 240.5        # the 12/12 ridge
    planes = _main_planes(faces)
    assert len(planes) == 2
    assert not _pokes(faces)                                      # no box, lid or block
    # the room is still there: its floor deck, knee walls and a flat ceiling under the ridge
    up = [f for f in faces if f.get('lift') == 2 and f['m'] in ('wall_ext', 'wall_int')
          and all(-210 <= p[0] <= 42 and -54 <= p[1] <= 102 for p in f['v'])]
    assert up and max(p[2] for f in up for p in f['v']) > 150.0
    ceil = [f for f in faces if f['m'] == 'ceiling' and f.get('lift') == 2]
    assert ceil and all(-14.0 <= p[1] <= 62.0 for p in ceil[0]['v'])
    assert any(f.get('attic_cut') for f in faces)


def test_b1_closet_left_at_floor_8ft_is_no_chimney(win, tmp_path):
    _open(win, tmp_path, TUDOR)
    faces, *_ = win._build_3d_faces('gable', rich=False)
    closet = [f for f in faces if f.get('v') and f['m'] in ('wall_int', 'wall_ext', 'ceiling')
              and all(-3 <= p[0] <= 87 and 81 <= p[1] <= 171 for p in f['v'])
              and min(p[2] for p in f['v']) >= 95.5]
    for f in closet:
        for p in f['v']:
            assert p[2] <= 96.0 + (168.0 - p[1]) + 0.5        # under the front slope


def test_b1_mark_attic_rooms_rules():
    wall_h = 96.0
    items, _ = v3._prepare([dict(d) for d in TUDOR], 2)
    v3._upper_floor_elevations(items, wall_h)
    got = v3._mark_attic_rooms(items, 'gable', 4, wall_h)
    labels = sorted((d['x'], d['y']) for d in got)
    assert labels == [(-204.0, -48.0), (0.0, 84.0)]
    # a low roof (the same plan at the building's 4/12, no room pitch) keeps the box
    low = [dict(d) for d in TUDOR]
    low[0].pop('roof_pitch')
    items, _ = v3._prepare(low, 2)
    v3._upper_floor_elevations(items, wall_h)
    assert v3._mark_attic_rooms(items, 'gable', 4, wall_h) == []
    # an upper room with its own Roof pitch keeps its own roof
    own = [dict(d) for d in TUDOR]
    own[3]['roof_pitch'] = 6
    items, _ = v3._prepare(own, 2)
    v3._upper_floor_elevations(items, wall_h)
    assert all(d['x'] != -204.0 for d in v3._mark_attic_rooms(items, 'gable', 4, wall_h))
    # a Loft under the steep room pitch is an open loft (deck and rail), not an attic room
    loft = [dict(d) for d in TUDOR]
    loft[3]['label'] = 'Loft'
    items, _ = v3._prepare(loft, 2)
    v3._upper_floor_elevations(items, wall_h)
    v3._mark_attic_rooms(items, 'gable', 4, wall_h)
    lo = next(d for d in items if d.get('type') == 'room' and d.get('label') == 'Loft')
    assert lo.get('_loft') and not lo.get('_attic')


def test_b1_true_two_story_keeps_its_second_floor(win, tmp_path):
    _open(win, tmp_path, COLONIAL, name='colonial.acad')
    faces, stories, *_ = win._build_3d_faces('gable', rich=False)
    assert stories == 2
    assert not any(f.get('attic_cut') for f in faces)
    up = [f for f in faces if f.get('lift') == 2 and f['m'] == 'wall_ext']
    assert up and max(p[2] for f in up for p in f['v']) >= 191.0     # full 8 ft 2nd floor
    roofs = [f for f in faces if f['m'] == 'roof']
    assert min(p[2] for f in roofs for p in f['v']) >= 170.0         # roof on top of it


# ── bug 2: Refresh 3D / F3 clear the "3D is out of date" banner ──

def test_b2_stale_banner_clears_on_refresh_and_f3(win, tmp_path):
    _open(win, tmp_path, TUDOR)
    win._act_show_3d()
    app().processEvents()
    dlg = win._viewer3d_dialog
    lab = dlg._denncad_stale_label
    for redo in (win._tb_refresh_3d, win._act_show_3d, win._refresh_3d_now):
        win._mark_3d_stale()
        app().processEvents()
        assert win._3d_is_stale() and lab.isVisible()
        redo()
        app().processEvents()
        assert not win._3d_is_stale(), redo.__name__
        assert not lab.isVisible(), redo.__name__


def test_b2_rebuild_signals_do_not_mark_stale(win, tmp_path):
    _open(win, tmp_path, TUDOR)
    win._act_show_3d()
    app().processEvents()
    dlg = win._viewer3d_dialog
    orig = dlg._refresh

    def noisy():
        win._mark_3d_stale()            # a combo / undo signal fired by the rebuild itself
        orig()
    dlg._refresh = noisy
    win._mark_3d_stale()
    win._sync_open_3d(reset=False, force=True)
    app().processEvents()
    assert not win._3d_is_stale() and not dlg._denncad_stale_label.isVisible()


# ── bug 3: Front gable glass on a house whose front is a long eave wall ──

def test_b3_front_gable_glass_on_eave_front_house(win, tmp_path):
    _open(win, tmp_path, TUDOR)
    win._set_plan_glass_gable('front')
    faces, *_ = win._build_3d_faces('gable', rich=True)
    gl = [f for f in faces if f.get('glass_gable')]
    assert len(gl) == 1
    xs = {round(p[0]) for p in gl[0]['v']}
    assert len(xs) == 1 and xs.pop() < -250            # the left end, by the side entry
    assert max(p[2] for p in gl[0]['v']) > 230.0       # the 12/12 main gable, not the garage's
    win._set_plan_glass_gable('both')
    faces, *_ = win._build_3d_faces('gable', rich=True)
    gl = [f for f in faces if f.get('glass_gable')]
    assert len(gl) == 2 and all(max(p[2] for p in f['v']) > 230.0 for f in gl)


def test_b3_low_slope_gable_is_never_a_window_wall():
    tri = {'m': 'gable', 'v': [(0.0, 0.0, 120.0), (0.0, 72.0, 126.0), (0.0, 144.0, 120.0)]}
    out = v3._glass_gable_ends([dict(tri)], [], 'both', (0.0, 0.0, 144.0, 144.0))
    assert not [f for f in out if f.get('glass_gable')]


# ── bug 4: door / window sizes read bare numbers as inches and must fit the wall ──

def test_b4_bare_36_door_width_is_inches(win, tmp_path):
    cv = _open(win, tmp_path, TUDOR)
    d = _door_at(cv, -148, -120)
    _select(win, d)
    assert win._prop_w._bare_inches and win._prop_h._bare_inches
    _type(win._prop_w, '36')
    assert abs(d.door_width - 36.0) < 1e-6
    _type(win._prop_h, '84')
    assert abs(d.door_height - 84.0) < 1e-6
    _type(win._prop_w, "3' 6\"")                       # feet still work with a mark
    assert abs(d.door_width - 42.0) < 1e-6


def test_b4_door_wider_than_its_wall_is_refused(win, tmp_path):
    cv = _open(win, tmp_path, TUDOR)
    d = _door_at(cv, -148, -120)
    _select(win, d)
    x0, y0 = d.pos().x(), d.pos().y()
    _type(win._prop_w, "36'")                          # 432 in: wider than the 28 ft wall
    assert abs(d.door_width - 32.0) < 1e-6
    assert (d.pos().x(), d.pos().y()) == (x0, y0)
    assert 'width' in win._status.currentMessage().lower()
    _type(win._prop_w, "27'")                          # under 20 ft cap? no: refused too
    assert abs(d.door_width - 32.0) < 1e-6
    assert win._opening_run_in(d) == pytest.approx(336.0)
    assert not win._canvas._undo_stack.canUndo() or win._canvas._undo_stack.undoText() != 'Resize door'


def test_b4_window_width_inches_and_room_size_feet(win, tmp_path):
    from items import WindowItem, RoomItem
    cv = _open(win, tmp_path, TUDOR)
    wi = _of(cv, WindowItem)[0]
    _select(win, wi)
    _type(win._prop_w, '48')
    assert abs(math.hypot(wi.dx, wi.dy) - 48.0) < 1e-6
    closet = min(_of(cv, RoomItem), key=lambda r: r.rect().width())
    _select(win, closet)
    assert not win._prop_w._bare_inches
    _type(win._prop_w, '8')                            # rooms keep the feet default
    assert abs(closet.rect().width() - 96.0) < 1e-6


# ── bug 5: the rear patio door steps down to the patio slab ──

@pytest.mark.parametrize('fdn', ['crawl', 'piers'])
def test_b5_patio_door_gets_landing_and_steps(win, tmp_path, monkeypatch, fdn):
    import door_access3d as da
    plans = []
    real = da.plan_door_access

    def spy(*a, **k):
        out = real(*a, **k)
        plans.extend(out)
        return out
    monkeypatch.setattr(da, 'plan_door_access', spy)
    _open(win, tmp_path, TUDOR)
    faces, *_ = win._build_3d_faces('gable', foundation=fdn, rich=True)
    steps = [p for p in plans if p.get('patio_steps')]
    assert len(steps) == 1                             # the rear door only (side entry: none)
    p = steps[0]
    assert p['kind'] == 'stairs' and p['cfg']['mat'] == 'concrete'
    assert p['grade'] == pytest.approx(v3._grade_z(fdn) + da.PATIO_SLAB)
    assert p['n'] >= 3 and p['h'] / p['n'] <= da.RISER_MAX + 1e-6
    assert p['z_thr'] - p['z_land'] <= 1.5             # landing just under the threshold
    acc = [f for f in faces if f.get('part') == 'door_access']
    assert acc
    xs = [q[0] for f in acc for q in f['v']]
    ys = [q[1] for f in acc for q in f['v']]
    assert -200 < min(xs) and max(xs) < -60 and max(ys) <= -118.0   # at the rear door, on the patio


def test_b5_no_steps_on_a_slab_house(win, tmp_path, monkeypatch):
    import door_access3d as da
    plans = []
    real = da.plan_door_access
    monkeypatch.setattr(da, 'plan_door_access',
                        lambda *a, **k: plans.extend(real(*a, **k)) or plans)
    _open(win, tmp_path, TUDOR)
    win._build_3d_faces('gable', foundation='slab', rich=True)
    assert not [p for p in plans if p.get('patio_steps')]   # the slab is about at the floor


# ── bug 6: the door Offset box slides the door along its room wall ──

def test_b6_offset_moves_door_on_room_edge_with_undo(win, tmp_path):
    cv = _open(win, tmp_path, TUDOR)
    d = _door_at(cv, -148, -120)
    _select(win, d)
    box = win._prop_host_offset
    assert box.isEnabled()
    assert box.value() == pytest.approx(104.0)        # 8'-8" from the room's corner
    _type(box, "10'")
    assert d.pos().x() == pytest.approx(-132.0) and d.pos().y() == pytest.approx(-120.0)
    _type(box, "40'")                                  # clamped to the 28 ft wall
    assert d.pos().x() == pytest.approx(84.0 - 32.0)
    cv._undo_stack.undo()
    app().processEvents()
    assert d.pos().x() == pytest.approx(-132.0)
    cv._undo_stack.undo()
    app().processEvents()
    assert d.pos().x() == pytest.approx(-148.0)


def test_b6_offset_off_a_wall_is_grayed(win, tmp_path):
    from items import DoorItem
    cv = _open(win, tmp_path, TUDOR)
    d = DoorItem(32, 80)
    d.setPos(600, 600)
    cv.scene().addItem(d)
    _select(win, d)
    assert not win._prop_host_offset.isEnabled()
    assert 'disabled' in win._prop_host_offset.styleSheet()


# ── bug 7: wheel zoom reads every wheel delta ──

def _wheel(w, ang=QPoint(0, 0), pix=QPoint(0, 0), mods=Qt.KeyboardModifier.NoModifier):
    pos = QPointF(w.width() / 2.0, w.height() / 2.0)
    return QWheelEvent(pos, pos, pix, ang, Qt.MouseButton.NoButton, mods,
                       Qt.ScrollPhase.NoScrollPhase, False)


def test_b7_wheel_zoom_delta_sources():
    app()
    from viewer3d import Viewer3DWidget
    w = Viewer3DWidget()
    w.resize(640, 400)
    try:
        assert v3.wheel_zoom_delta(_wheel(w, ang=QPoint(0, 120))) == 120
        assert v3.wheel_zoom_delta(_wheel(w, ang=QPoint(120, 0))) == 120     # Alt / tilt
        assert v3.wheel_zoom_delta(_wheel(w, pix=QPoint(0, 30))) == 120      # touchpad
        assert v3.wheel_zoom_delta(_wheel(w)) == 0
        s0 = float(w._cam.get('scale', 1.0))
        w.wheelEvent(_wheel(w, ang=QPoint(120, 0), mods=Qt.KeyboardModifier.AltModifier))
        s1 = float(w._cam.get('scale', 1.0))
        assert s1 > s0
        ev = _wheel(w)
        w.wheelEvent(ev)
        assert float(w._cam.get('scale', 1.0)) == s1 and not ev.isAccepted()
    finally:
        w.close()


def test_b7_denngl_and_quick_use_the_shared_delta():
    import inspect
    import viewer3d_denngl
    import viewer3d_quick
    for mod in (viewer3d_denngl, viewer3d_quick):
        src = inspect.getsource(mod)
        assert 'wheel_zoom_delta' in src and 'angleDelta().y())' not in src


# ── bug 8: orbit is calm (about 0.45 deg per pixel) ──

def test_b8_orbit_90px_turns_about_40_degrees():
    app()
    from viewer3d import Viewer3DWidget
    w = Viewer3DWidget()
    w.resize(800, 500)
    try:
        az0 = float(w._cam['az'])

        def ev(t, x, y, btn=Qt.MouseButton.LeftButton):
            return QMouseEvent(t, QPointF(x, y), QPointF(x, y), btn, btn,
                               Qt.KeyboardModifier.NoModifier)
        w.mousePressEvent(ev(QEvent.Type.MouseButtonPress, 100, 200))
        for x in range(105, 195, 5):
            w.mouseMoveEvent(ev(QEvent.Type.MouseMove, x, 200))
        w.mouseMoveEvent(ev(QEvent.Type.MouseMove, 190, 200))
        w.mouseReleaseEvent(ev(QEvent.Type.MouseButtonRelease, 190, 200))
        turned = math.degrees(abs(float(w._cam['az']) - az0))
        assert 35.0 <= turned <= 45.0, turned
        assert w._orbit_rate() == pytest.approx(math.radians(0.45))
    finally:
        w.close()


# ── gap: a cross gable from the Room tool (a room's own ridge direction) ──

def test_gap_cross_gable_from_room_ridge(win, tmp_path):
    from items import RoomItem
    cv = _open(win, tmp_path, TUDOR)
    foyer = RoomItem(144, 120)
    foyer.setPos(-228, 48)
    foyer.label = 'Foyer'
    cv.scene().addItem(foyer)
    app().processEvents()
    before, *_ = win._build_3d_faces('gable', rich=False)
    _select(win, foyer)
    assert not win._prop_room_ridge.isHidden()
    win._prop_room_ridge.setCurrentIndex(win._prop_room_ridge.findData('y'))
    win._prop_room_ridge.activated.emit(win._prop_room_ridge.currentIndex())
    app().processEvents()
    assert foyer.ridge_dir == 'y'
    faces, *_ = win._build_3d_faces('gable', rich=False)
    cross = [f for f in faces if f['m'] == 'roof' and f.get('pitch') == 12.0
             and max(p[1] for p in f['v']) <= 186.5 and min(p[1] for p in f['v']) >= 10.0
             and max(p[0] for p in f['v']) <= -60.0]
    assert len(cross) == 2                                     # two slopes, ridge along y
    assert max(p[2] for f in cross for p in f['v']) < 240.0    # under the main ridge
    assert len([f for f in faces if f['m'] == 'roof']) == len(
        [f for f in before if f['m'] == 'roof']) + 2
    win._set_plan_glass_gable('front')
    ff, *_ = win._build_3d_faces('gable', rich=True)
    assert [f for f in ff if f.get('glass_gable')]
    d = foyer.to_dict()
    assert d['ridge_dir'] == 'y' and RoomItem.from_dict(d).ridge_dir == 'y'
    cv._undo_stack.undo()
    app().processEvents()
    assert foyer.ridge_dir is None
    assert 'ridge_dir' not in foyer.to_dict()


def test_gap_ridge_override_turns_a_whole_wing():
    rect = (0.0, 0.0, 480.0, 288.0)
    rooms = [({'ridge_dir': 'y'}, rect)]
    assert v3._wing_ridge_override(rect, rooms) == 'y'
    assert v3._cross_gable_rects(rect, 'y', rooms, 6.0) == []
    wide = [({'ridge_dir': 'y'}, (0.0, 0.0, 300.0, 100.0))]
    assert v3._cross_gable_rects(rect, 'x', wide, 6.0) == []   # wider than the span
