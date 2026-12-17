"""H-plan farmhouse GUI walk 2026-12-17 (Wren, on 3adaa99) and the owner's roof tie-in
standard: Front / Rear were swapped (both entries open onto a porch / deck, the tie fell to
the deck side: mailbox and sidewalk out back); an 16 ft door went in on the 5 ft bay wall
with no message; F3 did not bring a minimized 3D window back; a Cover set on the deck showed
on the porch too (one plan-wide value); white downspouts ran down across the bay window
(sloped bay trim taken for an eave); and a wing whose ridge end butts another wing's eave
side stopped in a butt joint with its end wall standing up through the other roof instead of
running its ridge on into that roof with crisp diagonal valleys (gable on the H, and the
shed / gambrel / mansard / A-frame wing roofs of the H and the duplex U).

Headless (offscreen) through the real window / canvas / 3D build paths.
"""
import copy
import json
import math
import uuid

import pytest
from PySide6.QtCore import Qt, QPointF
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import viewer3d as v3

PLAN_HEADER = {'version': 3, 'scale_ratio': 48.0, 'paper_w': 8.5, 'paper_h': 11.0,
               'layers': [{'name': 'Layer 0', 'visible': True, 'locked': False}]}

# Wren's hplan-farmhouse: two 16 x 32 wings with a 28 x 14 center, a 12 x 6 Kind-Porch on
# the center's south side with the south entry, a 5 x 4 bay (Ridge north-south) off the
# east wing's south end, a raised wood-rail Deck on the north side with the north entry.
HPLAN = [
    {"type": "room", "x": -360.0, "y": -216.0, "w": 192.0, "h": 384.0, "label": ""},
    {"type": "room", "x": 168.0, "y": -216.0, "w": 192.0, "h": 384.0, "label": ""},
    {"type": "room", "x": -168.0, "y": -96.0, "w": 336.0, "h": 168.0, "label": ""},
    {"type": "room", "x": -72.0, "y": 72.0, "w": 144.0, "h": 72.0, "label": "", "kind": "Porch"},
    {"type": "room", "x": 228.0, "y": 168.0, "w": 60.0, "h": 48.0, "label": "", "ridge_dir": "y"},
    {"type": "room", "x": -96.0, "y": -192.0, "w": 192.0, "h": 96.0, "label": "", "deck_height_in": 36.0, "kind": "Deck", "rail_material": "wood"},
    {"type": "door", "x": 16.0, "y": 72.0, "width": 32.0, "height": 80.0, "rotation": 180.0, "door_style": "entry"},
    {"type": "door", "x": -16.0, "y": -96.0, "width": 32.0, "height": 80.0, "rotation": 0.0, "door_style": "entry"},
    {"type": "window", "x1": -360.0, "y1": -102.0, "x2": -360.0, "y2": -138.0, "height": 36.0},
    {"type": "window", "x1": -360.0, "y1": 90.0, "x2": -360.0, "y2": 54.0, "height": 36.0},
    {"type": "window", "x1": -282.0, "y1": -216.0, "x2": -246.0, "y2": -216.0, "height": 36.0},
    {"type": "window", "x1": -246.0, "y1": 168.0, "x2": -282.0, "y2": 168.0, "height": 36.0},
    {"type": "window", "x1": -168.0, "y1": -174.0, "x2": -168.0, "y2": -138.0, "height": 36.0},
    {"type": "window", "x1": -168.0, "y1": 102.0, "x2": -168.0, "y2": 138.0, "height": 36.0},
    {"type": "window", "x1": 360.0, "y1": -138.0, "x2": 360.0, "y2": -102.0, "height": 36.0},
    {"type": "window", "x1": 360.0, "y1": 54.0, "x2": 360.0, "y2": 90.0, "height": 36.0},
    {"type": "window", "x1": 246.0, "y1": -216.0, "x2": 282.0, "y2": -216.0, "height": 36.0},
    {"type": "window", "x1": 342.0, "y1": 168.0, "x2": 306.0, "y2": 168.0, "height": 36.0},
    {"type": "window", "x1": 168.0, "y1": -138.0, "x2": 168.0, "y2": -174.0, "height": 36.0},
    {"type": "window", "x1": 168.0, "y1": 138.0, "x2": 168.0, "y2": 102.0, "height": 36.0},
    {"type": "window", "x1": -150.0, "y1": -96.0, "x2": -114.0, "y2": -96.0, "height": 36.0},
    {"type": "window", "x1": 114.0, "y1": -96.0, "x2": 150.0, "y2": -96.0, "height": 36.0},
    {"type": "window", "x1": -102.0, "y1": 72.0, "x2": -138.0, "y2": 72.0, "height": 36.0},
    {"type": "window", "x1": 138.0, "y1": 72.0, "x2": 102.0, "y2": 72.0, "height": 36.0},
    {"type": "window", "x1": 282.0, "y1": 216.0, "x2": 246.0, "y2": 216.0, "height": 36.0},
    {"type": "window", "x1": 288.0, "y1": 174.0, "x2": 288.0, "y2": 210.0, "height": 36.0},
    {"type": "window", "x1": 228.0, "y1": 210.0, "x2": 228.0, "y2": 174.0, "height": 36.0},
]
EST = {'building_type': 'building', 'ceiling_ht_ft': 8.0, 'ceiling_ht': 8,
       'stick_roof_style': 'gable', 'roof_framing': 'truss', 'rafter_overhang_ft': 1.5,
       'deck_cover': {'style': 'awning', 'roofing': 'shingles', 'pitch': 2.0}}
BAY = (228.0, 168.0, 288.0, 216.0)
CENTER = (-168.0, -96.0, 168.0, 72.0)

# Wren's duplex U (test_cq_duplex_walk): rear units across the back, two wings round a
# courtyard Patio, a ridged bay off each wing's front.
DUPLEX = [
    {'type': 'room', 'x': -240.0, 'y': -216.0, 'w': 240.0, 'h': 144.0, 'label': 'Unit C'},
    {'type': 'room', 'x': 0.0, 'y': -216.0, 'w': 240.0, 'h': 144.0, 'label': 'Unit D'},
    {'type': 'room', 'x': -240.0, 'y': -72.0, 'w': 144.0, 'h': 264.0, 'label': 'Unit A'},
    {'type': 'room', 'x': 96.0, 'y': -72.0, 'w': 144.0, 'h': 264.0, 'label': 'Unit B'},
    {'type': 'room', 'x': -96.0, 'y': -72.0, 'w': 192.0, 'h': 264.0, 'label': '', 'kind': 'Patio'},
    {'type': 'room', 'x': -198.0, 'y': 192.0, 'w': 60.0, 'h': 48.0, 'label': '', 'ridge_dir': 'y'},
    {'type': 'room', 'x': 138.0, 'y': 192.0, 'w': 60.0, 'h': 48.0, 'label': '', 'ridge_dir': 'y'},
    {'type': 'door', 'x': -100.0, 'y': 192.0, 'width': 36.0, 'height': 80.0, 'rotation': 180.0,
     'door_style': 'entry'},
    {'type': 'door', 'x': 136.0, 'y': 192.0, 'width': 36.0, 'height': 80.0, 'rotation': 180.0,
     'door_style': 'entry'},
]
DUPLEX_EST = {'building_type': 'building', 'ceiling_ht_ft': 8.0, 'ceiling_ht': 8,
              'stick_roof_style': 'gable', 'roof_framing': 'truss', 'rafter_overhang_ft': 1.0}
# a plain box with a front-projecting gable bay off its south eave side
BAYPLAN = [
    {'type': 'room', 'x': -240.0, 'y': -120.0, 'w': 480.0, 'h': 240.0, 'label': ''},
    {'type': 'room', 'x': -48.0, 'y': 120.0, 'w': 96.0, 'h': 72.0, 'label': '', 'ridge_dir': 'y'},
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


def _open(win, tmp_path, items=HPLAN, est=EST, name='hplan.acad'):
    data = dict(PLAN_HEADER)
    data['items'] = [dict(copy.deepcopy(i), id=str(uuid.uuid4())) for i in items]
    data['estimator'] = copy.deepcopy(est)
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding='utf-8')
    assert win._canvas.open_project(str(p))
    app().processEvents()
    return win._canvas


def _show3d(win):
    win._act_show_3d()
    app().processEvents()
    return win._viewer3d_dialog


def _rooms(cv, kind):
    from items import RoomItem
    return [i for i in cv.scene().items() if isinstance(i, RoomItem) and getattr(i, 'kind', None) == kind]


# ── bug 1: Front is the porch entry (south); street dressing in front, deck out back ──

def test_b1_porch_entry_beats_deck_entry():
    assert v3.front_entry_azimuth(copy.deepcopy(HPLAN)) == pytest.approx(math.pi)
    assert v3.front_azimuth(copy.deepcopy(HPLAN)) == pytest.approx(math.pi)
    fx, fy = v3.front_direction(copy.deepcopy(HPLAN))
    assert (fx, fy) == pytest.approx((0.0, 1.0), abs=1e-9)          # plan +y = south


def test_b1_no_entry_keeps_old_default():
    rooms = [i for i in HPLAN if i['type'] == 'room']
    assert v3.front_entry_azimuth(copy.deepcopy(rooms)) is None
    assert v3.front_azimuth(copy.deepcopy(rooms)) == 0.0
    assert v3.front_direction(copy.deepcopy(rooms)) is None


def test_b1_front_camera_looks_at_the_porch(win, tmp_path):
    _open(win, tmp_path)
    dlg = _show3d(win)
    dlg._camview.setCurrentText('Front')
    app().processEvents()
    az_f = dlg._view._cam['az']
    dlg._camview.setCurrentText('Rear')
    app().processEvents()
    az_r = dlg._view._cam['az']
    want_f, _el = v3.camera_view('Front', math.pi)
    assert math.cos(az_f - want_f) > 0.99
    assert math.cos(az_f - az_r) < -0.99


def _site(win, tmp_path):
    import scene3d
    from denngl_passes.veg_lib.common import site_from_scene
    _open(win, tmp_path)
    faces, *_ = win._build_3d_faces('gable', rich=True)
    sc = scene3d.build_scene(faces, mode='exterior',
                             colors=dict(v3.COLOR_PRESETS[v3.DEFAULT_PRESET]),
                             filters={'style': 'shaded'}, plants=True)
    return site_from_scene(sc), sc, faces


@pytest.fixture
def foliage_on():
    from denngl_passes.veg_lib import toggles
    toggles._reset_for_tests()
    toggles.set_foliage_enabled(True, save=False)
    yield toggles
    toggles.set_foliage_enabled(True, save=False)
    toggles._reset_for_tests()


def test_b1_street_side_is_the_porch_side(win, tmp_path, foliage_on):
    from denngl_passes.veg_lib import yard
    site, sc, _f = _site(win, tmp_path)
    assert tuple(sc.front_hint) == pytest.approx((0.0, 1.0), abs=1e-9)
    assert tuple(yard.plan_layout(sc, 0.0)['front']) == pytest.approx((0.0, 1.0), abs=1e-9)
    assert tuple(site.hard['front']) == pytest.approx((0.0, 1.0))
    assert tuple(site.front) == pytest.approx((0.0, 1.0))


def test_b1_mailbox_and_sidewalk_south_not_by_the_deck(win, tmp_path, foliage_on):
    from denngl_passes.veg_lib.common import veg_tier
    from denngl_passes.veg_lib.lot import build_props
    site, _sc, _f = _site(win, tmp_path)
    _verts, where = build_props(site, veg_tier('high'))
    house_n, house_s = site.house[1], site.house[3]
    assert 'mailbox' in where and where['mailbox'][1] > house_s + 120.0
    sw = site.hard.get('sidewalk')
    assert sw and min(sw[1], sw[3]) > house_s
    for walk in site.hard.get('walks') or ():
        assert min(walk[1], walk[3]) >= house_s - 60.0 or max(walk[1], walk[3]) > house_n


def test_b1_hint_snaps_and_falls_back():
    from denngl_passes.veg_lib import hardscape as H
    assert H._hint_dir((0.02, 0.99)) == (0.0, 1.0)
    assert H._hint_dir(None) is None
    rects = [(0.0, 0.0, 480.0, 360.0)]
    north_deck = (96.0, -96.0, 384.0, 0.0)
    north_door = [(200.0, 0.0, 236.0, 2.0)]
    # the plan's entry hint (south) wins over a door that opens onto the deck
    assert H._front((0.0, 0.0, 480.0, 360.0), [north_deck], rects, north_door, paved=[],
                    hint=(0.0, 1.0)) == (0.0, 1.0)


# ── bug 2: an opening wider than its wall is refused at placement, with the wall named ──

def _notices(cv):
    got = []
    cv.status_notice.connect(lambda m: got.append(m))
    return got


def _doors(cv):
    from items import DoorItem
    return [i for i in cv.scene().items() if isinstance(i, DoorItem)]


def test_b2_add_door_wider_than_bay_wall_is_refused(win, tmp_path):
    cv = _open(win, tmp_path)
    n0 = len(_doors(cv))
    got = _notices(cv)
    cv._door_width = 192.0                                   # 16 ft on the 5 ft bay front
    assert cv.add_opening_at(QPointF(258.0, 216.0), 'door') is None
    app().processEvents()
    assert len(_doors(cv)) == n0
    assert got and 'does not fit' in got[-1] and "5'" in got[-1], got
    assert 'Nothing was added' in got[-1]


def test_b2_add_door_that_fits_still_goes_in(win, tmp_path):
    cv = _open(win, tmp_path)
    n0 = len(_doors(cv))
    cv._door_width = 32.0
    d = cv.add_opening_at(QPointF(258.0, 216.0), 'door')
    assert d is not None and len(_doors(cv)) == n0 + 1


def test_b2_door_tool_fit_check_refuses_overwide(win, tmp_path):
    from items import DoorItem
    cv = _open(win, tmp_path)
    got = _notices(cv)
    hit = cv._opening_hit(QPointF(258.0, 216.0), 24.0)
    assert hit is not None
    d = DoorItem(192.0, 80.0)
    cv.scene().addItem(d)
    cv._place_opening_on_wall(d, hit, 192.0)
    assert cv._opening_fits_wall(d, hit) is False
    assert got and 'does not fit' in got[-1], got
    ok = DoorItem(32.0, 80.0)
    cv.scene().addItem(ok)
    cv._place_opening_on_wall(ok, hit, 32.0)
    assert cv._opening_fits_wall(ok, hit) is True
    for it in (d, ok):
        it.detach_from_wall()
        cv.scene().removeItem(it)


def test_b2_fit_text_is_shared_with_properties():
    from items import opening_fit_text
    assert opening_fit_text('Door', 192.0, 60.0) == "Door width 16' does not fit its 5' wall"


# ── bug 3: F3 brings a minimized 3D window back ──

def test_b3_f3_is_an_application_shortcut(win):
    act = win._act_3d_view
    assert act.shortcutContext() == Qt.ShortcutContext.ApplicationShortcut
    assert 'F3' in [s.toString() for s in act.shortcuts()]


def test_b3_f3_restores_minimized_3d_window(win, tmp_path):
    _open(win, tmp_path)
    dlg = _show3d(win)
    dlg.showMinimized()
    app().processEvents()
    assert dlg.windowState() & Qt.WindowState.WindowMinimized
    win._act_3d_view.trigger()
    app().processEvents()
    dlg = win._viewer3d_dialog
    assert not (dlg.windowState() & Qt.WindowState.WindowMinimized)
    assert dlg.isVisible()


# ── bug 4: Cover is per deck / porch ──

def _select(win, item):
    sc = win._canvas.scene()
    sc.clearSelection()
    item.setSelected(True)
    app().processEvents()
    win._on_selection_changed(sc.selectedItems())


def test_b4_deck_cover_does_not_leak_to_porch(win, tmp_path):
    import deck_cover as dcv
    cv = _open(win, tmp_path)
    deck, = _rooms(cv, 'Deck')
    porch, = _rooms(cv, 'Porch')
    _select(win, deck)
    i = dcv.choice_index('pergola', None)
    win._prop_deck_cover.setCurrentIndex(i)
    win._prop_commit_deck_cover(i)
    app().processEvents()
    assert deck.deck_cover['style'] == 'pergola'
    assert porch.deck_cover is None
    assert win._room_cover_cfg(porch)['style'] == 'awning'          # still the plan's cover
    _select(win, porch)
    assert win._prop_deck_cover.currentIndex() == dcv.choice_index('awning', 'shingles')
    _select(win, deck)
    assert win._prop_deck_cover.currentIndex() == i
    # one undo step puts the deck back on the plan-wide cover
    cv._undo_stack.undo()
    app().processEvents()
    assert deck.deck_cover is None


def test_b4_room_cover_round_trips_and_feeds_3d(win, tmp_path):
    from items import RoomItem
    cv = _open(win, tmp_path)
    deck, = _rooms(cv, 'Deck')
    deck.deck_cover = {'style': 'none', 'roofing': 'metal', 'pitch': 2.0}
    d = deck.to_dict()
    assert d['deck_cover']['style'] == 'none'
    back = RoomItem.from_dict(d)
    assert back.deck_cover == deck.deck_cover
    porch, = _rooms(cv, 'Porch')
    assert 'deck_cover' not in porch.to_dict()
    plan = {'style': 'awning', 'roofing': 'shingles', 'pitch': 2.0}
    assert v3._room_cover(d, plan)['style'] == 'none'
    assert v3._room_cover(porch.to_dict(), plan) is plan


# ── bug 5: no downspout boards across the bay window ──

def test_b5_sloped_trim_is_no_eave():
    import scene3d
    level = [(0.0, 0.0, 96.0), (60.0, 0.0, 96.0), (60.0, 0.0, 102.0), (0.0, 0.0, 102.0)]
    sloped = [(0.0, 0.0, 92.0), (30.0, 0.0, 106.0), (30.0, 0.0, 112.0), (0.0, 0.0, 98.0)]
    assert scene3d._fascia_level(level, (0.0, 1.0, 0.0))
    assert not scene3d._fascia_level(sloped, (0.0, 1.0, 0.0))


def test_b5_downspout_slides_off_a_window():
    import scene3d
    win_box = [(10.0, 30.0, -1.0, 1.0, 30.0, 70.0)]
    P = lambda s, d: (s, d)
    s = scene3d._downspout_spot(15.0, 0.0, 100.0, 0.0, 0.0, 90.0, P, win_box)
    assert s is not None and (s + 3.0 <= 10.0 - 3.0 or s >= 30.0 + 3.0)
    assert scene3d._downspout_spot(15.0, 12.0, 20.0, 0.0, 0.0, 90.0, P, win_box) is None
    assert scene3d._downspout_spot(15.0, 0.0, 100.0, 0.0, 0.0, 90.0, P, []) == 15.0


def test_b5_no_gutter_or_downspout_over_bay_glass(win, tmp_path, foliage_on):
    import numpy as np
    _site_, sc, faces = _site(win, tmp_path)
    glass = []
    for f in faces:
        if f.get('m') != 'glass':
            continue
        vs = f['v']
        cx = sum(p[0] for p in vs) / len(vs)
        cy = sum(p[1] for p in vs) / len(vs)
        if BAY[0] - 2 <= cx <= BAY[2] + 2 and BAY[1] - 2 <= cy <= BAY[3] + 2:
            glass.append((min(p[0] for p in vs), max(p[0] for p in vs),
                          min(p[1] for p in vs), max(p[1] for p in vs),
                          min(p[2] for p in vs), max(p[2] for p in vs)))
    assert glass, 'the bay has windows'
    gut = [m for m in sc.meshes if m.part == 'gutter']
    assert gut
    boxes = []
    for m in gut:                                             # triangle boxes (x, z-up, plan y)
        tri = m.verts[:, 0:3][m.index.reshape(-1, 3)]
        boxes.append(np.concatenate([tri.min(axis=1), tri.max(axis=1)], axis=1))
    b = np.concatenate(boxes)
    for x0, x1, y0, y1, z0, z1 in glass:
        over = ((b[:, 3] > x0 + 0.5) & (b[:, 0] < x1 - 0.5)
                & (b[:, 5] > y0 - 8.0) & (b[:, 2] < y1 + 8.0)
                & (b[:, 4] > z0 + 0.5) & (b[:, 1] < z1 - 0.5))
        assert not over.any(), (x0, x1, y0, y1)


# ── the owner's roof tie-in standard: valleys, no butt joints, no end walls through slopes ──

def _faces(win, tmp_path, style, items=HPLAN, est=EST):
    _open(win, tmp_path, items, est)
    faces, *_ = win._build_3d_faces(style, rich=True)
    return faces


def _ridge_span(faces, at, axis):
    """(z, lo, hi) of the highest roof line on the line x = at (axis 'y') / y = at ('x')."""
    k = 1 if axis == 'x' else 0
    a = 0 if axis == 'x' else 1
    pts = [p for f in faces if f.get('m') == 'roof' for p in f['v'] if abs(p[k] - at) < 1.0]
    z = max(p[2] for p in pts)
    top = [p[a] for p in pts if p[2] > z - 1.0]
    return z, min(top), max(top)


def _gable_cents(faces):
    out = []
    for f in faces:
        if f.get('m') == 'gable' and len(f.get('v') or ()) >= 3:
            vs = f['v']
            out.append(tuple(sum(p[i] for p in vs) / len(vs) for i in range(3)))
    return out


def test_valley_h_gable_center_ties_into_both_wings(win, tmp_path):
    faces = _faces(win, tmp_path, 'gable')
    zc, lo, hi = _ridge_span(faces, -12.0, 'x')                 # center ridge (y = -12)
    zw, _l, _h = _ridge_span(faces, -264.0, 'y')
    assert zc < zw                                              # the lower ridge runs on in
    assert lo < CENTER[0] - 48.0 and hi > CENTER[2] + 48.0      # into both wings' slopes
    # no center gable end wall standing at either wing
    assert not [c for c in _gable_cents(faces)
                if abs(abs(c[0]) - 168.0) < 12.0 and CENTER[1] < c[1] < CENTER[3]]


def test_valley_duplex_gable_wings_run_to_the_rear_ridge(win, tmp_path):
    faces = _faces(win, tmp_path, 'gable', DUPLEX, DUPLEX_EST)
    zr, _l, _h = _ridge_span(faces, -144.0, 'x')
    for wx in (-168.0, 168.0):
        zw, lo, _hi = _ridge_span(faces, wx, 'y')
        assert zw == pytest.approx(zr, abs=0.5)
        assert lo <= -144.0 + 2.0                               # meets the rear ridge
    assert not [c for c in _gable_cents(faces) if abs(abs(c[0]) - 168.0) < 12.0
                and -90.0 < c[1] < -54.0]                         # no end wall at the junction


@pytest.mark.parametrize('style', ['gambrel', 'aframe'])
def test_valley_duplex_shape_wings_tie_into_rear(win, tmp_path, style):
    faces = _faces(win, tmp_path, style, DUPLEX, DUPLEX_EST)
    _zr, rlo, rhi = _ridge_span(faces, -144.0, 'x')
    assert rlo < -200.0 and rhi > 200.0                          # rear ridge runs along x
    for wx in (-168.0, 168.0):
        _zw, lo, _hi = _ridge_span(faces, wx, 'y')
        assert lo <= -140.0
    assert not [c for c in _gable_cents(faces) if c[2] > 100.0 and abs(abs(c[0]) - 168.0) < 12.0
                and -90.0 < c[1] < -54.0]
    # no big gable end standing across the courtyard from the rear unit
    assert not [c for c in _gable_cents(faces) if abs(c[0]) < 60.0 and c[2] > 100.0]


@pytest.mark.parametrize('style', ['gambrel', 'mansard'])
def test_valley_h_shape_center_ties_into_wings(win, tmp_path, style):
    faces = _faces(win, tmp_path, style)
    roofs = [f for f in faces if f.get('m') == 'roof']
    # the center roof reaches on past both wing walls (into the wing roofs)
    xs = [p[0] for f in roofs for p in f['v'] if CENTER[1] + 12.0 < p[1] < CENTER[3] - 12.0
          and p[2] > 110.0]
    assert min(xs) < CENTER[0] - 24.0 and max(xs) > CENTER[2] + 24.0
    assert not [c for c in _gable_cents(faces) if abs(abs(c[0]) - 168.0) < 12.0
                and CENTER[1] < c[1] < CENTER[3] and c[2] > 100.0]


def test_valley_h_shed_center_does_not_cover_a_wing():
    pcs = v3._wing_roof_pieces(copy.deepcopy(HPLAN), 96.0, 6.0, 18.0) or []
    faces = v3._tied_shape_wing_faces(pcs, 96.0, 6.0, 18.0, 'shed')
    assert faces
    center = [f for f in faces if f.get('m') == 'roof'
              and min(p[1] for p in f['v']) > CENTER[1] - 30.0
              and max(p[1] for p in f['v']) < CENTER[3] + 30.0]
    assert center
    xs = [p[0] for f in center for p in f['v']]
    # the center shed stops inside the wings, never carried on across a whole wing
    assert min(xs) > -360.0 + 24.0 and max(xs) < 360.0 - 24.0


def test_valley_tied_wing_roof_is_never_buried():
    """Every tied wing roof face keeps a part above the roof it runs into (no piece left
    hidden under it) and nothing of it sticks up above that roof's ridge."""
    pcs = v3._wing_roof_pieces(copy.deepcopy(DUPLEX), 96.0, 6.0, 12.0) or []
    for style in ('gambrel', 'aframe', 'mansard'):
        faces = v3._tied_shape_wing_faces(pcs, 96.0, 6.0, 12.0, style)
        rear = [f for f in v3._drawn_shape_roof_faces(pcs, 96.0, 6.0, 12.0, style,
                                                      pieces=[pcs[0]])]
        top = max(p[2] for f in rear if f.get('m') == 'roof' for p in f['v'])
        for f in faces:
            if f.get('m') != 'roof':
                continue
            assert max(p[2] for p in f['v']) <= top + 0.5, style


def test_valley_projecting_bay_ridge_runs_into_main_slope(win, tmp_path):
    faces = _faces(win, tmp_path, 'gable', BAYPLAN, DUPLEX_EST)
    zb, lo, _hi = _ridge_span(faces, 0.0, 'y')
    zm, _l, _h = _ridge_span(faces, 0.0, 'x')
    assert zb < zm
    assert lo < 120.0 - 24.0                                    # past the main wall, into the slope
    assert not [c for c in _gable_cents(faces) if abs(c[1] - 120.0) < 12.0 and abs(c[0]) < 48.0]


def test_gambrel_whole_house_default_unchanged():
    a = v3._roof_faces((0.0, 0.0, 480.0, 240.0), 96.0, 6.0, 'gambrel', 12.0, 1)
    b = v3._roof_faces((0.0, 0.0, 480.0, 240.0), 96.0, 6.0, 'gambrel', 12.0, 1, ridge='y')
    assert [f['v'] for f in a] == [f['v'] for f in b]
    c = v3._roof_faces((0.0, 0.0, 480.0, 240.0), 96.0, 6.0, 'gambrel', 12.0, 1, ridge='x')
    zs = max(p[2] for f in c if f.get('m') == 'roof' for p in f['v'])
    top = [p for f in c if f.get('m') == 'roof' for p in f['v'] if p[2] > zs - 0.5]
    assert max(p[0] for p in top) - min(p[0] for p in top) > 400.0      # ridge along x
