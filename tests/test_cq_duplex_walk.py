"""Duplex U-plan GUI walk 2026-12-17 (Wren, on a1f41c9): the 3D View list had no Right
and did not follow right-click > Elevation; the street dressing (mailbox, sidewalk) sat in
the Rear elevation of a south-entry U-plan; the over-wide door message quoted the 20 ft
cap on a 22 ft wing wall; Shed / Flat / Gambrel / Mansard roofed the open courtyard and
left the ridged front bays bare; a 3D roof pick went back to the plan's style on F3 /
Refresh 3D; Foliage off left the trees on screen; a minimized 3D window stayed minimized.

Headless (offscreen) through the real window / widget / 3D build paths.
"""
import copy
import json
import math
import uuid

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QMenu

from tests._offscreen import app

import viewer3d as v3

PLAN_HEADER = {'version': 3, 'scale_ratio': 48.0, 'paper_w': 8.5, 'paper_h': 11.0,
               'layers': [{'name': 'Layer 0', 'visible': True, 'locked': False}]}

# Wren's duplex-u: two rear units (20 x 12) across the back, two 12 x 22 front units
# (wings) round a 16 x 22 courtyard Patio, a 5 x 4 bay off each wing's front with
# Ridge north-south, a rear deck with wood rails, the two entries on the wings' south
# edges (beside the bays), a glass slider from each wing into the courtyard.
DUPLEX = [
    {'type': 'room', 'x': -240.0, 'y': -216.0, 'w': 240.0, 'h': 144.0, 'label': 'Unit C'},
    {'type': 'room', 'x': 0.0, 'y': -216.0, 'w': 240.0, 'h': 144.0, 'label': 'Unit D'},
    {'type': 'room', 'x': -240.0, 'y': -72.0, 'w': 144.0, 'h': 264.0, 'label': 'Unit A'},
    {'type': 'room', 'x': 96.0, 'y': -72.0, 'w': 144.0, 'h': 264.0, 'label': 'Unit B'},
    {'type': 'room', 'x': -96.0, 'y': -72.0, 'w': 192.0, 'h': 264.0, 'label': '', 'kind': 'Patio'},
    {'type': 'room', 'x': -198.0, 'y': 192.0, 'w': 60.0, 'h': 48.0, 'label': '', 'ridge_dir': 'y'},
    {'type': 'room', 'x': 138.0, 'y': 192.0, 'w': 60.0, 'h': 48.0, 'label': '', 'ridge_dir': 'y'},
    {'type': 'room', 'x': -144.0, 'y': -312.0, 'w': 288.0, 'h': 96.0, 'label': '', 'kind': 'Deck',
     'deck_height_in': 30.0, 'rail_material': 'wood', 'stairs_to_grade': 'none'},
    {'type': 'door', 'x': -100.0, 'y': 192.0, 'width': 36.0, 'height': 80.0, 'rotation': 180.0,
     'door_style': 'entry'},
    {'type': 'door', 'x': 136.0, 'y': 192.0, 'width': 36.0, 'height': 80.0, 'rotation': 180.0,
     'door_style': 'entry'},
    {'type': 'door', 'x': 96.0, 'y': 40.0, 'width': 72.0, 'height': 80.0, 'rotation': -90.0,
     'door_style': 'glass', 'door_type': 'slider'},
    {'type': 'door', 'x': -96.0, 'y': 112.0, 'width': 72.0, 'height': 80.0, 'rotation': 90.0,
     'door_style': 'glass', 'door_type': 'slider'},
    {'type': 'window', 'x1': -200.0, 'y1': -216.0, 'x2': -164.0, 'y2': -216.0, 'height': 36.0},
    {'type': 'window', 'x1': 164.0, 'y1': -216.0, 'x2': 200.0, 'y2': -216.0, 'height': 36.0},
    {'type': 'window', 'x1': -240.0, 'y1': 90.0, 'x2': -240.0, 'y2': 54.0, 'height': 36.0},
    {'type': 'window', 'x1': 240.0, 'y1': 54.0, 'x2': 240.0, 'y2': 90.0, 'height': 36.0},
    {'type': 'window', 'x1': -186.0, 'y1': 240.0, 'x2': -150.0, 'y2': 240.0, 'height': 36.0},
    {'type': 'window', 'x1': 150.0, 'y1': 240.0, 'x2': 186.0, 'y2': 240.0, 'height': 36.0},
]
# a side door on Unit A's 22 ft west wall (collinear with Unit C's west wall)
SIDE_DOOR = {'type': 'door', 'x': -240.0, 'y': 20.0, 'width': 36.0, 'height': 80.0,
             'rotation': 90.0, 'door_style': 'entry'}
EST = {'building_type': 'building', 'ceiling_ht_ft': 8.0, 'ceiling_ht': 8,
       'siding_pick': 'vinyl', 'rafter_overhang_ft': 1.0,
       'stick_roof_style': 'gable', 'roof_framing': 'truss'}
COURT = (-96.0, -72.0, 96.0, 192.0)
BAYS = [(-198.0, 192.0, -138.0, 240.0), (138.0, 192.0, 198.0, 240.0)]
WINGS = [(-240.0, -72.0, -96.0, 192.0), (96.0, -72.0, 240.0, 192.0),
         (-240.0, -216.0, 240.0, -72.0)]
SHAPES = ('shed', 'flat', 'gambrel', 'mansard')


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


@pytest.fixture
def foliage_on():
    from denngl_passes.veg_lib import toggles
    toggles._reset_for_tests()
    toggles.set_foliage_enabled(True, save=False)
    yield toggles
    toggles.set_foliage_enabled(True, save=False)
    toggles._reset_for_tests()


def _open(win, tmp_path, items=DUPLEX, est=None, name='duplex.acad'):
    data = dict(PLAN_HEADER)
    data['items'] = [dict(i, id=str(uuid.uuid4())) for i in items]
    data['estimator'] = dict(est or EST)
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding='utf-8')
    assert win._canvas.open_project(str(p))
    app().processEvents()
    return win._canvas


def _show3d(win):
    win._act_show_3d()
    app().processEvents()
    return win._viewer3d_dialog


def _pip(x, y, poly):
    ins = False
    for i in range(len(poly)):
        x1, y1 = poly[i][0], poly[i][1]
        x2, y2 = poly[(i + 1) % len(poly)][0], poly[(i + 1) % len(poly)][1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-9) + x1:
            ins = not ins
    return ins


def _cover(faces, r, n=6, mat='roof'):
    """Share of a grid of points in plan rect r with a roof face over them."""
    roofs = [f['v'] for f in faces if f.get('m') == mat]
    hit = 0
    for i in range(n):
        for j in range(n):
            x = r[0] + (r[2] - r[0]) * (i + 0.5) / n
            y = r[1] + (r[3] - r[1]) * (j + 0.5) / n
            hit += any(_pip(x, y, p) for p in roofs)
    return hit / float(n * n)


# ── bug 1: Right in the View list; right-click > Elevation moves the View list ──

def test_b1_view_list_has_right_in_order():
    assert list(v3.CAMERA_VIEWS) == ['Corner', 'Front', 'Left', 'Right', 'Rear', 'Aerial', 'Top']
    la, le = v3.CAMERA_VIEWS['Left']
    ra, re_ = v3.CAMERA_VIEWS['Right']
    assert ra == pytest.approx(-la) and re_ == pytest.approx(le)


def test_b1_dialog_view_list_shows_right(win, tmp_path):
    _open(win, tmp_path)
    dlg = _show3d(win)
    names = [dlg._camview.itemText(i) for i in range(dlg._camview.count())]
    assert names == ['Corner', 'Front', 'Left', 'Right', 'Rear', 'Aerial', 'Top']
    view = dlg._view
    dlg._camview.setCurrentText('Right')
    app().processEvents()
    az_r = view._cam['az']
    view.set_elevation('Right elevation')
    # the Right preset looks from the same side as the Right elevation sheet
    assert math.cos(az_r - view._cam['az']) > 0.99
    dlg._camview.setCurrentText('Left')
    app().processEvents()
    assert math.cos(view._cam['az'] - az_r) < -0.99           # opposite side


@pytest.mark.parametrize('name,want', [('Right elevation', 'Right'), ('Left elevation', 'Left'),
                                       ('Rear elevation', 'Rear'), ('Front elevation', 'Front'),
                                       ('Plan', 'Top')])
def test_b1_right_click_elevation_updates_view_list(win, tmp_path, name, want):
    _open(win, tmp_path)
    dlg = _show3d(win)
    dlg._camview.setCurrentText('Aerial' if want != 'Aerial' else 'Corner')
    app().processEvents()
    menu = QMenu()
    sub = dlg._menu_elevation(menu)
    act = next(a for a in sub.actions() if a.text() == name)
    act.trigger()
    app().processEvents()
    assert dlg._camview.currentText() == want
    assert dlg._view._cam.get('proj') == 'ortho'               # still the elevation sheet
    assert dlg._matching_elevation() == name
    menu.deleteLater()


# ── bug 2: street dressing on the entry (south) side, never in the Rear elevation ──

def _site(win, tmp_path, items=DUPLEX):
    import scene3d
    from denngl_passes.veg_lib.common import site_from_scene
    _open(win, tmp_path, items)
    faces, *_ = win._build_3d_faces('gable', rich=True)
    sc = scene3d.build_scene(faces, mode='exterior',
                             colors=dict(v3.COLOR_PRESETS[v3.DEFAULT_PRESET]),
                             filters={'style': 'shaded'}, plants=True)
    return site_from_scene(sc), sc


def test_b2_street_side_is_the_entry_side(win, tmp_path, foliage_on):
    site, _sc = _site(win, tmp_path)
    assert v3.front_azimuth(win._scene_dicts_for_3d()) == pytest.approx(math.pi)
    assert tuple(site.hard['front']) == pytest.approx((0.0, 1.0))      # plan +y = south
    assert tuple(site.front) == pytest.approx((0.0, 1.0))


def test_b2_mailbox_and_sidewalk_in_front_not_behind(win, tmp_path, foliage_on):
    from denngl_passes.veg_lib.common import veg_tier
    from denngl_passes.veg_lib.lot import build_props
    site, _sc = _site(win, tmp_path)
    _verts, where = build_props(site, veg_tier('high'))
    house_s, house_n = site.house[3], site.house[1]
    assert 'mailbox' in where and where['mailbox'][1] > house_s + 120.0
    sw = site.hard.get('sidewalk')
    assert sw and min(sw[1], sw[3]) > house_s
    for walk in site.hard.get('walks') or ():
        assert min(walk[1], walk[3]) >= house_s - 60.0                 # no walk off the back
    assert where['mailbox'][1] > house_n                               # (and not north)


def test_b2_courtyard_u_is_not_one_solid_box(win, tmp_path, foliage_on):
    from denngl_passes.veg_lib import yard
    _site_, sc = _site(win, tmp_path)
    lay = yard.plan_layout(sc, 0.0)
    rooms = [tuple(r) for r in lay['rooms']]
    # the merged Room-tool wall mesh's box (it covered the courtyard) is not a room
    assert not any(r[0] < -200 and r[2] > 200 and r[1] < -200 and r[3] > 200 for r in rooms)
    cx, cy = 0.0, 60.0
    assert not any(r[0] < cx < r[2] and r[1] < cy < r[3] for r in rooms)


def test_b2_raised_deck_is_not_a_drive():
    from denngl_passes.veg_lib import hardscape as H
    rects = [(0.0, 0.0, 480.0, 360.0)]
    deck = (96.0, -96.0, 384.0, 0.0)                 # north (plan -y), no door onto it
    entry = (200.0, 358.0, 236.0, 360.0)             # south face
    assert H._front((0.0, 0.0, 480.0, 360.0), [deck], rects, [entry], paved=[]) == (0.0, 1.0)
    # a paved drive still sets the street side
    assert H._front((0.0, 0.0, 480.0, 360.0), [deck], rects, [entry], paved=[deck]) == (0.0, -1.0)
    # older callers (no paved list) are unchanged
    assert H._front((0.0, 0.0, 480.0, 360.0), [deck], rects, [entry]) == (0.0, -1.0)


def test_b2_two_entries_beat_one_side_door():
    from denngl_passes.veg_lib import hardscape as H
    rects = [(0.0, 0.0, 480.0, 360.0)]
    south = [(60.0, 358.0, 96.0, 360.0), (380.0, 358.0, 416.0, 360.0)]
    west = [(0.0, 100.0, 2.0, 136.0)]
    assert H._front((0.0, 0.0, 480.0, 360.0), [], rects, west + south, paved=[]) == (0.0, 1.0)


# ── bug 3: the over-wide message names the 22 ft wing wall ──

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


def _side_door(cv):
    from items import DoorItem
    return min([i for i in cv.scene().items() if isinstance(i, DoorItem)],
               key=lambda d: math.hypot(d.pos().x() + 240.0, d.pos().y() - 20.0))


def test_b3_run_is_the_wing_wall_not_the_joined_line(win, tmp_path):
    cv = _open(win, tmp_path, DUPLEX + [SIDE_DOOR])
    d = _side_door(cv)
    assert win._opening_run_in(d) == pytest.approx(264.0)     # 22 ft, not 34 ft with Unit C


@pytest.mark.parametrize('text', ['300', "25'"])
def test_b3_300_on_22ft_wall_quotes_the_wall(win, tmp_path, text):
    cv = _open(win, tmp_path, DUPLEX + [SIDE_DOOR])
    d = _side_door(cv)
    _select(win, d)
    pos0 = (d.pos().x(), d.pos().y())
    _type(win._prop_w, text)
    assert abs(d.door_width - 36.0) < 1e-6                    # refused, old size kept
    assert (d.pos().x(), d.pos().y()) == pos0
    msg = win._status.currentMessage()
    assert 'does not fit' in msg and "22'" in msg, msg
    assert "20'" not in msg, msg


def test_b3_cap_message_when_it_fits_the_wall(win, tmp_path):
    cv = _open(win, tmp_path, DUPLEX + [SIDE_DOOR])
    d = _side_door(cv)
    _select(win, d)
    _type(win._prop_w, '252')                                 # 21 ft: fits 22 ft, over the cap
    assert abs(d.door_width - 36.0) < 1e-6
    msg = win._status.currentMessage()
    assert "more than 20'" in msg and 'does not fit' not in msg, msg


def test_b3_courtyard_slider_wall_is_22ft(win, tmp_path):
    from items import DoorItem
    cv = _open(win, tmp_path)
    d = min([i for i in cv.scene().items() if isinstance(i, DoorItem)],
            key=lambda d: math.hypot(d.pos().x() + 96.0, d.pos().y() - 112.0))
    assert win._opening_run_in(d) == pytest.approx(264.0)
    _select(win, d)
    _type(win._prop_w, '300')
    msg = win._status.currentMessage()
    assert "does not fit its 22' wall" in msg, msg


# ── bug 4: Shed / Flat / Gambrel / Mansard follow the U and roof the bays ──

def test_b4_wings_leave_open_box():
    pcs = v3._wing_roof_pieces(copy.deepcopy(DUPLEX), 96.0, 6.0, 12.0) or []
    assert len(pcs) == 5 and sum(1 for p in pcs if p.get('_bay')) == 2
    assert v3._wings_leave_open_box(pcs)
    rect = [{'type': 'roof', 'x': 0, 'y': 0, 'w': 240, 'h': 144},
            {'type': 'roof', 'x': 240, 'y': 0, 'w': 120, 'h': 144}]
    assert not v3._wings_leave_open_box(rect)                  # side by side = one box
    assert not v3._wings_leave_open_box(rect[:1])


@pytest.mark.parametrize('style', SHAPES)
@pytest.mark.parametrize('rich', [True, False])
def test_b4_shape_roofs_follow_the_u(win, tmp_path, style, rich):
    _open(win, tmp_path)
    faces, *_ = win._build_3d_faces(style, rich=rich)
    assert _cover(faces, COURT) == 0.0                         # the courtyard stays open
    for w in WINGS:
        assert _cover(faces, w) == 1.0, (style, w)
    roofs = [f for f in faces if f.get('m') == 'roof']
    for bx0, by0, bx1, by1 in BAYS:
        assert _cover(faces, (bx0, by0, bx1, by1)) == 1.0
        # the bay has a roof of its own (inside the bay plus its eave), not just a
        # wing roof passing over it
        own = [f for f in roofs
               if all(bx0 - 20 <= p[0] <= bx1 + 20 and by0 - 20 <= p[1] <= by1 + 20
                      for p in f['v'])]
        assert own, (style, (bx0, by0))
    # nothing as tall as the old plan-box roof (a 38 ft-wide shed rose 13 ft)
    top = max(p[2] for f in roofs for p in f['v'])
    assert top < 220.0, (style, top)


@pytest.mark.parametrize('style', SHAPES)
def test_b4_plain_box_keeps_one_roof(win, tmp_path, style):
    items = [{'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 360.0, 'h': 288.0, 'label': 'Living'},
             {'type': 'door', 'x': 160.0, 'y': 288.0, 'width': 36.0, 'height': 80.0,
              'rotation': 180.0, 'door_style': 'entry'}]
    _open(win, tmp_path, items, {'building_type': 'building', 'ceiling_ht_ft': 8.0}, 'box.acad')
    faces, *_ = win._build_3d_faces(style, rich=False)
    assert _cover(faces, (0.0, 0.0, 360.0, 288.0)) == 1.0


def test_b4_gable_and_hip_unchanged(win, tmp_path):
    _open(win, tmp_path)
    for style in ('gable', 'hip'):
        faces, *_ = win._build_3d_faces(style, rich=False)
        assert _cover(faces, COURT) == 0.0
        for b in BAYS:
            assert _cover(faces, b) == 1.0


# ── A-frame follow-up: A-frame follows the U like Shed / Flat / Gambrel / Mansard ──

@pytest.mark.parametrize('rich', [True, False])
def test_af_aframe_follows_the_u(win, tmp_path, rich):
    _open(win, tmp_path)
    faces, *_ = win._build_3d_faces('aframe', rich=rich)
    assert _cover(faces, COURT) == 0.0                         # the courtyard stays open
    for w in WINGS:
        assert _cover(faces, w) > 0.9, w
    for b in BAYS:
        # the bay's A-frame ridge runs across it; the ridge cap strip is not a 'roof' face
        assert _cover(faces, b) + _cover(faces, b, mat='ridge') > 0.9, b
        assert _cover(faces, b) > 0.6, b
    # no roof face lies over the middle of the courtyard
    roofs = [f for f in faces if f.get('m') == 'roof']
    assert roofs
    assert not any(_pip(0.0, 60.0, f['v']) for f in roofs)
    # each wing / bay A-frame is its own (not one roof across the plan box)
    assert len(roofs) >= 5 * 2


def test_af_aframe_is_a_split_style():
    assert 'aframe' in v3._OPEN_BOX_WING_STYLES


def test_af_aframe_plain_box_keeps_one_roof(win, tmp_path):
    items = [{'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 360.0, 'h': 288.0, 'label': 'Living'},
             {'type': 'door', 'x': 160.0, 'y': 288.0, 'width': 36.0, 'height': 80.0,
              'rotation': 180.0, 'door_style': 'entry'}]
    _open(win, tmp_path, items, {'building_type': 'building', 'ceiling_ht_ft': 8.0}, 'box.acad')
    faces, *_ = win._build_3d_faces('aframe', rich=False)
    assert _cover(faces, (0.0, 0.0, 360.0, 288.0)) == 1.0


# ── bug 5: a 3D roof pick sticks through F3 and Refresh 3D ──

@pytest.mark.parametrize('style', SHAPES + ('hip', 'aframe'))
def test_b5_toolbar_pick_survives_f3_and_refresh(win, tmp_path, style):
    _open(win, tmp_path)
    dlg = _show3d(win)
    dlg._roof.setCurrentText(style)
    app().processEvents()
    assert win._plan_roof_style() == style
    win._act_show_3d()
    app().processEvents()
    assert win._viewer3d_dialog._roof.currentText() == style
    win._tb_refresh_3d()
    app().processEvents()
    assert win._viewer3d_dialog._roof.currentText() == style
    win._refresh_3d_now()
    app().processEvents()
    assert win._viewer3d_dialog._roof.currentText() == style
    assert win._prop_bldg_roof.currentData() == style          # the 2D Building panel too


def test_b5_right_click_roof_pick_survives_f3(win, tmp_path):
    _open(win, tmp_path)
    dlg = _show3d(win)
    menu = QMenu()
    sub = dlg._menu_choices(menu, 'Roof', list(v3.ROOF_STYLES), dlg._roof.currentText(),
                            lambda name: dlg._roof.setCurrentText(name), title_case=True)
    next(a for a in sub.actions() if a.text() == 'Shed').trigger()
    app().processEvents()
    assert win._plan_bldg_get('roof_style_3d') == 'shed'
    win._act_show_3d()
    app().processEvents()
    assert win._viewer3d_dialog._roof.currentText() == 'shed'
    menu.deleteLater()


def test_b5_pick_is_saved_even_when_the_rebuild_hook_is_stale(win, tmp_path):
    _open(win, tmp_path)
    dlg = _show3d(win)
    dlg._rebuild = lambda style, **k: None          # a kept dialog's out-of-date hook
    dlg._roof.setCurrentText('mansard')
    app().processEvents()
    assert win._plan_bldg_get('roof_style_3d') == 'mansard'
    win._act_show_3d()
    app().processEvents()
    assert win._viewer3d_dialog._roof.currentText() == 'mansard'


def test_b5_gable_after_shed_goes_back_to_gable(win, tmp_path):
    _open(win, tmp_path)
    dlg = _show3d(win)
    dlg._roof.setCurrentText('shed')
    app().processEvents()
    dlg._roof.setCurrentText('gable')
    app().processEvents()
    assert win._plan_bldg_get('roof_style_3d') is None
    win._tb_refresh_3d()
    app().processEvents()
    assert win._viewer3d_dialog._roof.currentText() == 'gable'


# ── bug 6: Foliage off takes the trees away (and back on brings them) ──

def test_b6_filters_carry_the_foliage_switch(win, tmp_path, foliage_on):
    _open(win, tmp_path)
    dlg = _show3d(win)
    assert dlg._view._filters()['foliage'] is True
    foliage_on.set_foliage_enabled(False, save=False)
    assert dlg._view._filters()['foliage'] is False


def test_b6_visible_faces_drop_plan_trees():
    import scene3d
    faces = [{'m': 'tree', 'v': [(0, 0, 0), (10, 0, 0), (10, 0, 10)]},
             {'m': 'trunk', 'v': [(0, 0, 0), (1, 0, 0), (1, 0, 10)]},
             {'m': 'shrub', 'v': [(0, 0, 0), (3, 0, 0), (3, 0, 3)]},
             {'m': 'wall_ext', 'v': [(0, 0, 0), (100, 0, 0), (100, 0, 96)]}]
    cam = {'az': 0.85, 'el': 0.58, 'center': (0, 0, 0)}
    on = scene3d.visible_faces(faces, cam, 'exterior', {'foliage': True})
    off = scene3d.visible_faces(faces, cam, 'exterior', {'foliage': False})
    mats = lambda fs: sorted({(f[0] if isinstance(f, tuple) else f).get('m') for f in fs})
    assert 'tree' in mats(on) and 'shrub' in mats(on)
    assert mats(off) == ['wall_ext']


@pytest.mark.parametrize('kind', ['denngl', 'quick'])
def test_b6_geometry_key_follows_foliage(foliage_on, kind):
    mod = __import__('viewer3d_' + kind)
    cls = mod.DennGLWidget if kind == 'denngl' else mod.QuickViewer3DWidget
    import inspect
    src = inspect.getsource(cls._geometry_key)
    assert "f.get('foliage')" in src


def test_b6_taa_history_resets_on_a_switch(foliage_on):
    from denngl_passes import taa_fxaa
    g0 = taa_fxaa._veg_generation()
    foliage_on.set_foliage_enabled(False, save=False)
    assert taa_fxaa._veg_generation() != g0
    import inspect
    assert '_veg_generation()' in inspect.getsource(taa_fxaa.TAAPass._run)


def _gl_frames(faces, steps, toggles, size=(320, 200)):
    """Render with one DennGL headless renderer; steps = [(foliage_on, frames), ...]; the
    last frame of each step is returned."""
    try:
        import moderngl
        ctx = moderngl.create_standalone_context(require=330)
    except Exception as exc:                                  # no GL on this runner
        pytest.skip(f'no standalone GL: {exc}')
    import scene3d
    from denngl_passes._headless import HeadlessRenderer
    sc = scene3d.build_scene(faces, mode='exterior', colors=dict(v3.COLOR_PRESETS[v3.DEFAULT_PRESET]),
                             filters={'style': 'shaded'}, plants=True)
    pts = np.array([p for f in faces if f.get('m') != 'ground' and not f.get('nofit') for p in f['v']], float)
    lo, hi = pts.min(0), pts.max(0)
    c = (lo + hi) / 2
    rad = float(np.linalg.norm(hi - lo)) / 2
    d = np.array((-0.5, 1.0, 0.5))
    d /= np.linalg.norm(d)
    e = c + d * rad * 2.5
    r = HeadlessRenderer(ctx, size[0], size[1], 'high', style='shaded')
    out = []
    try:
        r.load_scene(sc)
        for on, n in steps:
            toggles.set_foliage_enabled(on, save=False)
            f = None
            for _ in range(n):
                f = r.make_frame(tuple(e), tuple(c), fov=40, hour=15.5, t=0.0)
                r.render(f)
            out.append(np.asarray(r.read_rgb(f)[:, :, :3], np.int32))
    finally:
        r.release()
        ctx.release()
    return out


def test_b6_trees_leave_the_screen_at_once(win, tmp_path, foliage_on):
    _open(win, tmp_path)
    faces, *_ = win._build_3d_faces('gable', rich=True)
    # a still camera: 8 frames with Foliage on, then Foliage off for 2 frames
    on, off_same = _gl_frames(faces, [(True, 8), (False, 2)], foliage_on)
    # reference: a fresh renderer that never drew the trees
    (ref,) = _gl_frames(faces, [(False, 2)], foliage_on)
    changed = (np.abs(on - off_same).sum(2) > 40).mean()
    ghost = (np.abs(off_same - ref).sum(2) > 40).mean()
    assert changed > 0.01                      # the trees were there and went away
    assert ghost < changed * 0.35, (ghost, changed)   # no tree ghosts held by the history
    on_again, = _gl_frames(faces, [(True, 2)], foliage_on)
    assert (np.abs(on_again - ref).sum(2) > 40).mean() > 0.01   # and come back on


# ── bug 7: F3 / Refresh 3D bring a minimized 3D window back ──

@pytest.mark.parametrize('how', ['f3', 'refresh', 'refresh_now'])
def test_b7_minimized_3d_window_is_restored(win, tmp_path, how):
    _open(win, tmp_path)
    dlg = _show3d(win)
    dlg.showMinimized()
    app().processEvents()
    assert dlg.windowState() & Qt.WindowState.WindowMinimized
    {'f3': win._act_show_3d, 'refresh': win._tb_refresh_3d,
     'refresh_now': win._refresh_3d_now}[how]()
    app().processEvents()
    dlg = win._viewer3d_dialog
    assert not (dlg.windowState() & Qt.WindowState.WindowMinimized)
    assert dlg.isVisible()


def test_b7_maximized_comes_back_maximized(win, tmp_path):
    _open(win, tmp_path)
    dlg = _show3d(win)
    dlg.showMaximized()
    app().processEvents()
    dlg.setWindowState(dlg.windowState() | Qt.WindowState.WindowMinimized)
    app().processEvents()
    assert win._unminimize_3d(dlg)
    app().processEvents()
    st = dlg.windowState()
    assert not (st & Qt.WindowState.WindowMinimized)
    assert st & Qt.WindowState.WindowMaximized
    assert not win._unminimize_3d(dlg)                  # nothing to do the second time
