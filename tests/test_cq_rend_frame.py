"""CQ rend-frame (owner t745u, 2026-11-30): any structure drawn opens in 3D, and rough
framing covers every roof the app builds.

1. A plan with any buildable geometry (deck joists, porch / slab rooms, posts, shapes, stair
   fixtures, walls, roofs) opens the 3D view; only a plan with nothing buildable keeps the
   'Draw a room, a wall, or a roof first' message (mainwindow._prepare_3d_payload). A lone
   deck builds faces, Classic draws it, and DennGL's yard rules (R0-R6) hold on it.
2. Rafters for hip (commons, hips, jacks, ridge board), shed, flat, gambrel, mansard and
   drawn roofs, L outlines with valleys (viewer3d._build_plane_frame): same 2x6 at 24 in
   o.c. as the gable frame, never poking through the roof plane, the gable frame unchanged.
"""
from __future__ import annotations

import math

import pytest

from tests._offscreen import app as _app

MAIN = {'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 240, 'label': 'Main'}
WING = {'type': 'room', 'x': 0, 'y': 240, 'w': 192, 'h': 240, 'label': 'Wing'}
STYLES = ('hip', 'shed', 'flat', 'gambrel', 'mansard')


def _stair_type():
    import viewer3d as v3
    for ftype, spec in v3._specs().items():
        if v3._fixture_kind(ftype, spec[0], spec[1]) == 'stair':
            return ftype
    return 'stairs'


# ── 1. deck-only and other non-room plans open in 3D ─────────────────────────────

def test_cq_frame_buildable_types():
    from viewer3d import has_buildable_3d
    assert not has_buildable_3d([])
    assert not has_buildable_3d([{'type': 'door', 'x': 0, 'y': 0}, {'type': 'text'},
                                 {'type': 'dimension'}, {'type': 'window'}])
    assert not has_buildable_3d([{'type': 'fixture', 'fixture_type': 'sofa'}])
    for t in ('room', 'wall', 'post', 'roof', 'joist_fill', 'shape'):
        assert has_buildable_3d([{'type': t}]), t
    assert has_buildable_3d([{'type': 'fixture', 'fixture_type': _stair_type()}])


def _window():
    from tests.test_cq_rend_general import window
    return window()


def _gen(name):
    from tests._general_plans import plan_items
    w = _window()
    w._canvas.new_project()
    items = plan_items(name)
    if items:
        w._canvas.paste_items(items, 0.0, 0.0)
    _app().processEvents()
    return w


def test_cq_frame_deck_only_plan_builds_3d_payload():
    w = _gen('deck')
    payload = w._prepare_3d_payload()
    assert payload is not None, 'a lone deck must open the 3D view'
    faces = payload[0]
    mats = {f['m'] for f in faces}
    assert faces and ({'joist', 'deck', 'deck_frame', 'floor'} & mats), sorted(mats)
    assert _gen('empty')._prepare_3d_payload() is None      # truly empty keeps the message


def test_cq_frame_deck_only_draws_in_classic(tmp_path):
    from viewer3d import Viewer3DWidget
    w = _gen('deck')
    faces = w._build_3d_faces('gable', rich=False)[0]
    view = Viewer3DWidget()
    try:
        view.resize(640, 400)
        view.set_model(faces)
        p = tmp_path / 'deck.png'
        assert view.save_png(str(p), supersample=1)
        from PySide6.QtGui import QImage
        img = QImage(str(p))
        cols = {img.pixel(x, y) for x in range(0, img.width(), 8) for y in range(0, img.height(), 8)}
        assert len(cols) > 20, len(cols)
    finally:
        view.close()


def test_cq_frame_deck_only_denngl_scene_and_yard_rules():
    from tests.test_cq_rend_general import load_plan, check, denngl_scene
    faces, opts = load_plan('gen:deck')
    sc = denngl_scene(faces, opts)
    assert sc.meshes, 'DennGL scene for a lone deck has no meshes'
    fails, info = check(faces, opts)
    assert not fails, fails


# ── 2. rafters for every roof ────────────────────────────────────────────────────

def _model(items, style, pitch=6, eave=12):
    from viewer3d import build_model
    return build_model(items, wall_height_in=96, roof_pitch=pitch, roof_style=style,
                       eave_in=eave, include_roof=True)


def _plane(f):
    from viewer3d import _plane_of
    return _plane_of([tuple(map(float, v)) for v in f['v']])


def _inside(x, y, poly):
    c = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def _roof_z(roofs, x, y):
    best = None
    for o, n, poly in roofs:
        if n[2] < 0.2 or not _inside(x, y, poly):
            continue
        z = o[2] - (n[0] * (x - o[0]) + n[1] * (y - o[1])) / n[2]
        best = z if best is None else max(best, z)
    return best


def _roofs(faces):
    out = []
    for f in faces:
        if f['m'] == 'roof':
            pl = _plane(f)
            if pl is not None:
                out.append((pl[0], pl[1], [(float(v[0]), float(v[1])) for v in f['v']]))
    return out


@pytest.mark.parametrize('style', STYLES)
@pytest.mark.parametrize('shape', ('rect', 'L'))
def test_cq_frame_rafters_under_every_roof(style, shape):
    items = [MAIN] if shape == 'rect' else [MAIN, WING]
    faces = _model(items, style)
    frame = [f for f in faces if f['m'] == 'roof_frame']
    assert len(frame) >= 60, (style, shape, len(frame))
    roofs = _roofs(faces)
    worst = 0.0
    for f in frame:
        for x, y, z in f['v']:
            rz = _roof_z(roofs, x, y)
            if rz is not None:
                worst = max(worst, z - rz)
    # top edge rides 3.5 in over the sheathing plane, as the gable frame draws it (a 1.5 in
    # board's corner on a steep mansard hip sits up to ~1.1 in higher)
    assert worst <= 3.5 + 1.25, (style, shape, worst)


def _tops(faces):
    """Top quads of the 2x boards: (p0, p1) along each board's length."""
    out = []
    for f in faces:
        if f['m'] != 'roof_frame' or len(f['v']) != 4:
            continue
        a, b, c, d = [tuple(map(float, v)) for v in f['v']]
        out.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2,
                    (c[0] + d[0]) / 2, (c[1] + d[1]) / 2, (c[2] + d[2]) / 2))
    return out


def test_cq_frame_hip_has_commons_hips_jacks_and_a_ridge():
    faces = _model([MAIN], 'hip')
    diag, ridge, commons_y = 0, 0, []
    for x0, y0, z0, x1, y1, z1 in _tops(faces):
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        L = math.hypot(dx, dy)
        if L < 6:
            continue
        if abs(abs(dx) - abs(dy)) < 0.1 * L and abs(dz) > 6:
            diag += 1                                   # hip rafters (45 deg in plan)
        elif abs(dz) < 0.2 and L > 200 and min(z0, z1) > 140:
            ridge += 1                                  # ridge board up high
        elif abs(dx) < 0.5 and abs(dz) > 6:
            commons_y.append(round(x0, 1))              # commons / jacks across the front
    assert diag >= 4 * 2, diag                          # 4 hips (top + bottom quads)
    assert ridge >= 1, ridge
    xs = sorted(set(commons_y))
    gaps = [b - a for a, b in zip(xs, xs[1:]) if b - a > 1.0]
    assert gaps and max(gaps) <= 24.0 + 0.5 and min(gaps) >= 24.0 - 0.5, gaps[:8]


def test_cq_frame_L_hip_gets_a_valley():
    plain = _model([MAIN], 'hip')
    ell = _model([MAIN, WING], 'hip')
    n0 = sum(1 for t in _tops(plain) if abs(abs(t[3] - t[0]) - abs(t[4] - t[1])) < 2 and abs(t[5] - t[2]) > 6)
    n1 = sum(1 for t in _tops(ell) if abs(abs(t[3] - t[0]) - abs(t[4] - t[1])) < 2 and abs(t[5] - t[2]) > 6)
    assert n1 > n0, (n0, n1)                            # the wing adds hips and a valley


def test_cq_frame_gable_frame_unchanged():
    faces = _model([MAIN], 'gable')
    # CQ-21 B4: stick gables follow the takeoff (16 in rafters, 2x6, no truss webs);
    # was 1200 / 2010.
    # B4b: ridge on the long side (Main 40x20: 31 stations, was 16) and the
    # takeoff's lapped ceiling joists (2 per line); was 822 / 1302.
    # OWNER6: lookouts 24 in along each rake (GC P1-S7), +6 boards; was 1368.
    # t934u: gable-end wall studs under the two end rafters (28 studs, +168 faces); was 1404.
    assert sum(1 for f in faces if f['m'] == 'roof_frame') == 1572
    faces = _model([MAIN, WING], 'gable')
    # BL-2: 9faddf4 (owner 5:05 PM, no lap when one stock board fits) draws the Wing's
    # 16 ft ceiling joists as one board per line instead of 2 lapped boards: -16 boards
    # = -96 faces (1500 -> 1404); 5ea07cf lookouts 24 in o.c. added +6 boards = +36
    # faces (1404 -> 1440) and re-pinned only the Main case. Was 1500.
    # t934u: gable-end studs on the open ends (+348 faces); was 1440.
    # Ranch walk 2026-12-16: an L of rooms gets a gable per wing meeting in valleys
    # (framed from its own planes like drawn roofs), not one box gable; was 1788.
    assert sum(1 for f in faces if f['m'] == 'roof_frame') == 870


def test_cq_frame_house_fixture_hip_roof_has_rafters():
    from tests.test_cq_rend_general import load_plan
    w = _window()
    load_plan('fixture:test_data/wren-test-house-20261127.acad')
    payload = w._prepare_3d_payload()
    faces = payload[0]
    assert sum(1 for f in faces if f['m'] == 'roof_frame') > 500


def test_cq_frame_hip_rafters_do_not_move_the_camera_or_size_label():
    # Hip rafters exist only for the framing stage: the fit and size label of every
    # other view must match the model without them (house fixture, live picks 64/64).
    from tests.test_cq_rend_general import load_plan
    from viewer3d import _model_bounds, _bounds_label
    import numpy as np
    w = _window()
    load_plan('fixture:test_data/wren-test-house-20261127.acad')
    faces = w._prepare_3d_payload()[0]
    bare = [f for f in faces if f['m'] != 'roof_frame']
    assert len(bare) < len(faces)
    c1, d1 = _model_bounds(faces)
    c0, d0 = _model_bounds(bare)
    assert np.allclose(c1, c0) and abs(d1 - d0) < 1e-9
    assert _bounds_label(faces) == _bounds_label(bare)


def test_cq_frame_lone_joist_bay_is_a_deck_not_a_phantom_building():
    from viewer3d import build_model
    bay = {'type': 'joist_fill', 'x': 0.0, 'y': 0.0, 'w': 192.0, 'h': 144.0,
           'spacing': 16.0, 'direction': 'h'}
    faces = build_model([bay])
    mats = {f['m'] for f in faces}
    assert {'deck', 'deck_frame'} <= mats
    assert not mats & {'roof', 'ridge', 'plate', 'stud'}
    import numpy as np
    deck = np.array([p for f in faces if f['m'] == 'deck' for p in f['v']])
    assert deck[:, 0].min() <= 1 and deck[:, 0].max() >= 191
    assert deck[:, 1].min() <= 1 and deck[:, 1].max() >= 143


def test_cq_frame_bays_drawn_with_posts_keep_the_building_grouping():
    # int4: QB's clutter / yard rules were tuned on 'james sheindel deck.acad' (bays + posts +
    # door, no walls) grouped as one building; only a sheet of bare bays becomes a lone deck.
    from viewer3d import _plan_groups
    bay = {'type': 'joist_fill', 'x': 0.0, 'y': 0.0, 'w': 192.0, 'h': 144.0,
           'spacing': 16.0, 'direction': 'h'}
    post = {'type': 'post', 'x': 0.0, 'y': 150.0}
    assert [g['kind'] for g in _plan_groups([dict(bay)])] == ['deck']
    assert [g['kind'] for g in _plan_groups([dict(bay), dict(post)])] == ['building']
