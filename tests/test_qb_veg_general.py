"""QB-15u generality sweep (qb-rend-veg): yard, veg, props, drive / walk and accents must
work on any structure the owner draws, from the plan geometry alone.  Synthetic plans over
footprint shapes (rect, L, U, angled, curved), several buildings, slab- or deck-only, two
storeys, no roof, an empty plan, and very large / tiny plans.  Every case runs the whole QB
CPU path (CP's lawn spec -> scene and spec Sites -> placement, props, decals, mask, blade
breakup) and must not crash, hang, or put anything inside a building."""
from __future__ import annotations

import math
import time
from types import SimpleNamespace as NS

import numpy as np
import quick_frame as _qf  # noqa: E402
import pytest


@pytest.fixture(autouse=True)
def _qb_flush_deletes():
    yield
    from tests._qb_qt import flush_deletes
    flush_deletes()        # retired estimator rows (QB-15x14 widget leak)


FT = 12.0
GZ, FZ = -36.0, 0.0


def _mesh(part, material, x0, y0, x1, y1, z0, z1, uid=-1):
    return NS(part=part, material=material, pick_only=False, uid=uid,
              bmin=_qf.to_quick((min(x0, x1), min(y0, y1), z0)), bmax=_qf.to_quick((max(x0, x1), max(y0, y1), z1)))


def _walls(poly, uid0, z0=FZ, h=96.0, t=3.0):
    """One wall item per polygon edge (scene3d gives each its plan AABB, so angled and
    curved edges come out as fat boxes - the case the yard code must survive)."""
    out = []
    n = len(poly)
    for i in range(n):
        (ax, ay), (bx, by) = poly[i], poly[(i + 1) % n]
        for mat in ('siding:lap4:#ece8de', 'drywall:#dcd6c8'):
            out.append(_mesh('wall', mat, min(ax, bx) - t, min(ay, by) - t, max(ax, bx) + t, max(ay, by) + t,
                             z0, z0 + h, uid0 + i))
    return out


def _floor(x0, y0, x1, y1, z=FZ):
    """Plain floor slab mesh (no tile quads: plan_layout falls back to its rect)."""
    return _mesh('floor', 'floorwood:#a0784a', x0, y0, x1, y1, z - 1.0, z)


def _base(poly, roof=True):
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    m = [_mesh('foundation', 'concrete:#7a756e', min(xs) - 4, min(ys) - 4, max(xs) + 4, max(ys) + 4, GZ, FZ)]
    if roof:
        m.append(_mesh('roof', 'shingle:#333', min(xs) - 18, min(ys) - 18, max(xs) + 18, max(ys) + 18, FZ + 96, FZ + 160))
    return m


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _rot(poly, deg, c=(0.0, 0.0)):
    a = math.radians(deg)
    return [(c[0] + (x - c[0]) * math.cos(a) - (y - c[1]) * math.sin(a),
             c[1] + (x - c[0]) * math.sin(a) + (y - c[1]) * math.cos(a)) for x, y in poly]


def _house(poly, uid0=1, roof=True, stories=1, drive=None):
    m = _base(poly, roof) + _walls(poly, uid0)
    for k in range(1, stories):
        m += _walls(poly, uid0 + 100 * k, z0=FZ + 96.0 * k + 12.0)
    if drive:
        m.append(_mesh('drive', 'concrete:#9a9a9a', *drive, GZ, GZ + 4))
    return m


def _cases():
    L = [(0, 0), (480, 0), (480, 240), (240, 240), (240, 480), (0, 480)]
    U = [(0, 0), (600, 0), (600, 480), (420, 480), (420, 180), (180, 180), (180, 480), (0, 480)]
    circle = [(240 + 200 * math.cos(2 * math.pi * k / 24), 240 + 200 * math.sin(2 * math.pi * k / 24)) for k in range(24)]
    return {
        'rect': _house(_rect(0, 0, 360, 480), drive=(60, -300, 300, -4)) + [_floor(0, 0, 360, 480)],
        'L': _house(L) + [_floor(0, 0, 480, 240), _floor(0, 240, 240, 480)],
        'U': _house(U),
        'angled': _house(_rot(_rect(0, 0, 360, 480), 30, (180, 240))),
        'curved': _house(circle),
        'two_buildings': _house(_rect(0, 0, 360, 480)) + _house(_rect(720, 120, 1080, 480), uid0=50),
        'slab_only': [_mesh('slab', 'concrete:#9a9a9a', 0, 0, 480, 360, GZ, GZ + 4)],
        'deck_only': [_mesh('deck', 'deckwood:#c4a06a', 0, 0, 240, 192, GZ + 20, GZ + 30)],
        'two_story': _house(_rect(0, 0, 360, 480), stories=2),
        'no_roof': _house(_rect(0, 0, 360, 480), roof=False),
        'rooms_only': _base(_rect(0, 0, 360, 480)) + [_floor(0, 0, 360, 480)],
        'empty': [],
        'huge': _house(_rect(0, 0, 400 * FT, 300 * FT)) + [_floor(0, 0, 400 * FT, 300 * FT)],
        'tiny': _house(_rect(0, 0, 48, 72), roof=False),
        'garage_door': _house(_rect(0, 0, 360, 480)) + [
            _mesh('opening', 'doorpaint:#efece4', 40, -2.5, 148, -1.0, 0.6, 84.0, 90),
            _mesh('opening', 'doorpaint:#efece4', 220, -2.5, 256, -1.0, 0.6, 80.0, 91)],
    }


CASES = _cases()


def _scene(meshes):
    if meshes:
        lo = np.min([m.bmin for m in meshes], 0)
        hi = np.max([m.bmax for m in meshes], 0)
        c = (lo + hi) / 2
        r = float(np.linalg.norm(hi - lo) / 2)
    else:
        c, r = np.zeros(3), 300.0
    sc = NS(meshes=list(meshes), scatter=[], ground={'z': GZ}, radius=max(r, 120.0), materials={},
            center=(float(c[0]), GZ, float(c[2])))
    return sc, {'cx': float(c[0]), 'y': GZ, 'cz': float(c[2]), 'size': 8000.0}


def _inside_any(x, y, rects, pad=0.0):
    return any(r[0] - pad < x < r[2] + pad and r[1] - pad < y < r[3] + pad for r in rects)


@pytest.mark.parametrize('name', sorted(CASES))
def test_qb_veg_general_any_structure(name):
    from denngl_passes import frame_view as fv
    from denngl_passes.veg_lib import breakup, hardscape, lot, yard
    from denngl_passes.veg_lib.common import site_from_scene, veg_tier
    from denngl_passes.veg_lib.scatter import place
    t0 = time.perf_counter()
    sc, gi = _scene(CASES[name])
    spec = fv._lawn(sc, gi, None)
    assert spec is not None
    sc.scatter = [spec]
    lay = spec.params.get(yard.PLAN_KEY)
    a = site_from_scene(sc)
    b = breakup.site_from_spec(spec)
    if name in ('empty',):
        assert a is None and lay is None
    rects = [tuple(r) for r in (lay or {}).get('walls', []) + (lay or {}).get('rooms', [])]
    blockers = [tuple(r) for r in (lay or {}).get('blockers', [])]
    if a is not None:
        assert a.hard == (b.hard if b is not None else None) or lay is None
        h = a.hard
        if h:
            for r in hardscape.slabs(h):
                assert r[2] > r[0] and r[3] > r[1]
                assert not hardscape._hit(r, rects, -0.5), (name, 'slab in a building', r)
                others = [o for o in blockers if h.get('drawn') is None
                          or lot._overlap_area(o, tuple(v - 2.0 if i < 2 else v + 2.0 for i, v in enumerate(h['drawn']))) <= 0]
                assert not hardscape._hit(r, others, -2.5), (name, 'slab on a blocker', r)
            for x, y, _k in h['accents']:
                assert not _inside_any(x, y, rects, 24.0), (name, 'accent in a building')
            for x, y, r, _k in h['patches']:
                assert not _inside_any(x, y, rects), (name, 'patch in a building')
            assert all(not hardscape._hit(bd.rect, hardscape.slabs(h)) for bd in a.fbeds)
        for tier in ('low', 'high', 'ultra'):
            vt = veg_tier(tier)
            inst = place(a, vt)
            assert np.all(np.isfinite(inst))
            for row in inst:
                if row[8] < 2.0:                          # trees and palms (not shrubs, treeline flag < 8)
                    assert not _inside_any(row[0], row[1], rects or a.house_rects, 12.0), (name, tier, 'tree in a building')
            if h:
                sl = hardscape.slabs(h)
                for row in inst:
                    if int(row[8]) == 2:
                        assert not _inside_any(row[0], row[1], sl), (name, tier, 'shrub on concrete')
            v, where = lot.build_props(a, vt)
            assert np.all(np.isfinite(v))
            for k in ('mailbox', 'pole', 'ac'):
                if k in where:
                    assert not _inside_any(*where[k][:2], rects or a.house_rects, 6.0), (name, tier, k, 'in a building')
            d = lot.place_decals(a, vt)
            assert np.all(np.isfinite(d))
    if b is not None:
        mask, rect = breakup.build_mask(b)
        assert mask.shape == (breakup.RES, breakup.RES, 4) and rect[2] > rect[0]
        rng = np.random.default_rng(3)
        P = np.asarray(spec.ground_poly)
        inst = np.zeros((500, 11), 'f4')
        inst[:, 0] = rng.uniform(P[:, 0].min(), P[:, 0].max(), 500)
        inst[:, 1] = rng.uniform(P[:, 1].min(), P[:, 1].max(), 500)
        inst[:, 4], inst[:, 7:10] = 3.0, 1.0
        out = breakup.apply(inst, spec)
        assert out.shape == inst.shape and np.all(np.isfinite(out))
    assert time.perf_counter() - t0 < 20.0, (name, 'too slow')


def test_qb_veg_general_cases_cover_the_rule():
    """The sweep keeps the shapes CQ's rule names (any footprint, several buildings, slab- /
    deck-only, two storeys, no roof, empty, huge, tiny)."""
    need = {'L', 'U', 'angled', 'curved', 'two_buildings', 'slab_only', 'deck_only', 'two_story',
            'no_roof', 'empty', 'huge', 'tiny'}
    assert need <= set(CASES)


# -- QB-15v: CQ's placement rules (tests/test_cq_rend_general.check) pinned past the defaults --

def _cq_fails(case, tier, lawn_half_ft=None, monkeypatch=None):
    import tests.test_cq_rend_general as G
    if lawn_half_ft is not None:
        from denngl_passes import frame_view as fv
        orig = fv._lawn
        monkeypatch.setattr(fv, '_lawn', lambda sc, gi, spec, half_ft=(35.0, lawn_half_ft), card_ft=160.0:
                            orig(sc, gi, spec, half_ft, card_ft))
    faces, opts = G.load_plan(case)
    fails, _info = G.check(faces, opts, tier=tier)
    return fails


@pytest.mark.parametrize('tier', ['low', 'medium', 'high', 'ultra'])
def test_qb_veg_general_twostory_tree_clear_every_tier(tier):
    """CQ 9:21 PM: on gen twostory at Ultra a tree stood 14.2 ft from a wall (the old clearance
    measured to the foundation rect, which the walls overhang).  Trees / palms now measure to
    the real wall polygons at every tier."""
    assert [f for f in _cq_fails('gen:twostory', tier) if f[0] == 'R1'] == []


def _gen_names():
    from tests._general_plans import PLANS
    return sorted(PLANS)


@pytest.mark.parametrize('name', _gen_names())
def test_qb_veg_general_rules_hold_without_the_lawn_cap(name, monkeypatch):
    """A bigger lawn (CP's 70 ft cap lifted, f48d75f upstream) moves every tree and bed: the
    placement rules R0-R5 must still hold at Ultra (R6 is the cap itself)."""
    fails = [f for f in _cq_fails('gen:' + name, 'ultra', 200.0, monkeypatch) if f[0] != 'R6']
    assert fails == []


def test_qb_veg_general_raised_floor_cuts_the_lawn():
    """A floor more than 30 in above grade (house on piers, roof off) still cuts the lawn:
    frame_view._lawn keeps floors up to 60 in above the ground in exclude_rects."""
    from denngl_passes import frame_view as fv
    gz = -48.0
    sc, _gi = _scene([_mesh('floor', 'floorwood:#a0784a', 0, 0, 360, 288, gz + 40.0, gz + 41.0)]
                + _walls(_rect(0, 0, 360, 288), 1, z0=gz + 41.0))
    spec = fv._lawn(sc, {'cx': 180.0, 'y': gz, 'cz': _qf.world_z(144.0), 'size': 8000.0}, None)
    ex = np.asarray(spec.params['exclude_rects']).reshape(-1, 4)
    assert any(r[0] <= 2 and r[1] <= 2 and r[2] >= 358 and r[3] >= 286 for r in ex)


def test_qb_veg_general_pier_deck_and_bare_slab_get_no_beds():
    """A floor on piers or a bare slab has no wall to plant against: no foundation beds, and
    so no foundation shrubs (a bed needs a wall item or a stem wall behind it)."""
    from denngl_passes.veg_lib import yard
    lay = {'walls': [], 'rooms': [[0.0, 0.0, 288.0, 288.0]], 'blockers': [], 'paved': [], 'doors': [],
           'solids': [], 'wall_polys': [], 'stems': [[-4.0, -4.0, 4.0, -4.0], [284.0, -4.0, 292.0, -4.0]]}
    assert yard.layout_beds(lay) == []
    # the same floor over a stem wall all round: beds on every open side
    lay['stems'] = [[0.0, 0.0, 288.0, 0.0], [288.0, 0.0, 288.0, 288.0], [0.0, 288.0, 288.0, 288.0], [0.0, 0.0, 0.0, 288.0]]
    assert len(yard.layout_beds(lay)) == 4


def test_qb_veg_general_angled_wall_is_not_a_room():
    """An angled wall item (its verts fill little of its plan AABB) is kept as a polygon for
    clearances, never as a solid room with beds round its bounding box."""
    from denngl_passes.veg_lib import yard
    P = [(0.0, 0.0), (6.0, -4.0), (406.0, 236.0), (400.0, 240.0)]       # a 30 deg wall, 6 in thick
    assert yard._area(P) < yard.ANGLED_FILL * 406.0 * 240.0
    assert yard.poly_dist(200.0, 120.0, [P]) == 0.0
    assert abs(yard.poly_dist(200.0, 300.0, [P]) - yard.poly_dist(200.0, 300.0, [yard._hull(P)])) < 1e-6
    assert yard.poly_dist(-180.0, 0.0, [P]) == pytest.approx(180.0, abs=0.5)


# -- QB-15w2: oriented foundation beds along angled walls ---------------------------------

def _vwall(a, b, uid, z0=FZ, h=96.0, t=6.0, mat='siding:lap4:#ece8de'):
    """A wall item mesh with real verts (Quick frame via quick_frame.to_quick, 14 floats): a thin
    prism from plan a to b, like scene3d's, so plan_layout sees its true polygon."""
    ax, ay = a
    bx, by = b
    L = math.hypot(bx - ax, by - ay)
    vx, vy = -(by - ay) / L * t / 2, (bx - ax) / L * t / 2
    P = [(ax - vx, ay - vy), (bx - vx, by - vy), (bx + vx, by + vy), (ax + vx, ay + vy)]
    verts = []
    for z in (z0, z0 + h):
        for x, y in P:
            verts.append(list(_qf.to_quick((x, y, z))) + [0.0] * 11)
    idx = [0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 1, 2, 6, 1, 6, 5, 2, 3, 7, 2, 7, 6, 3, 0, 4, 3, 4, 7]
    idx = [k for i in range(0, len(idx), 3) for k in _qf.tri_order(*idx[i:i + 3])]
    xs, ys = [p[0] for p in P], [p[1] for p in P]
    m = _mesh('wall', mat, min(xs), min(ys), max(xs), max(ys), z0, z0 + h, uid)
    m.verts = np.asarray(verts, 'f4').reshape(-1)
    m.index = np.asarray(idx, 'i4')
    return m


def _angled_house(deg=30.0):
    poly = _rot(_rect(0, 0, 360, 480), deg, (180, 240))
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    m = [_mesh('foundation', 'concrete:#7a756e', min(xs), min(ys), max(xs), max(ys), GZ, FZ)]
    for i in range(4):
        m.append(_vwall(poly[i], poly[(i + 1) % 4], 1 + i))
    return m, poly


@pytest.mark.parametrize('deg', [20.0, 30.0, 45.0, 60.0])
def test_qb_veg_general_angled_walls_get_oriented_beds(deg):
    """A house with no square wall: every exterior face gets an oriented bed whose wall edge lies
    on the face, beds never overlap or face inward, scene and spec Sites agree, and the grass mask
    is mulch inside each quad (the same Site feeds the GPU mask texture and the CPU blades)."""
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib import breakup, yard
    meshes, poly = _angled_house(deg)
    sc, gi = _scene(meshes)
    from denngl_passes import frame_view as fv
    spec = fv._lawn(sc, gi, None)
    sc.scatter = [spec]
    a, b = site_from_scene(sc), breakup.site_from_spec(spec)
    assert [(bd.rect, bd.poly) for bd in a.fbeds] == [(bd.rect, bd.poly) for bd in b.fbeds]
    ob = [bd for bd in a.fbeds if bd.poly]
    assert len(ob) >= 4 and len(ob) == len(a.fbeds)
    cx, cy = sum(p[0] for p in poly) / 4, sum(p[1] for p in poly) / 4
    for i, bd in enumerate(ob):
        m = ((bd.a[0] + bd.b[0]) / 2, (bd.a[1] + bd.b[1]) / 2)
        segs = [(poly[k], poly[(k + 1) % 4]) for k in range(4)]
        assert min(yard._seg_pt_dist(m[0], m[1], p, q) for p, q in segs) <= 8.0
        assert (m[0] - cx) * bd.n[0] + (m[1] - cy) * bd.n[1] > 0          # faces outward
        for other in ob[i + 1:]:
            assert not yard._sat_overlap(bd.poly, other.poly)
    mask, rect = breakup.mask_for(b)
    for bd in ob:
        P = np.asarray(bd.poly)
        inner = P.mean(0) + (P - P.mean(0)) * 0.8
        assert np.all(breakup.sample(mask, rect, inner[:, 0], inner[:, 1])[:, 0] > 0.9)


def test_qb_veg_general_angled_bed_cut_by_drive():
    """A drive crossing an oriented bed cuts it along the wall (both pieces keep the wall edge)."""
    from denngl_passes.veg_lib import yard, hardscape
    a, b, n = (0.0, 0.0), (300.0, 173.2), (0.5, -0.866)
    q = (a, b, (b[0] + n[0] * 42, b[1] + n[1] * 42), (a[0] + n[0] * 42, a[1] + n[1] * 42))
    xs, ys = [p[0] for p in q], [p[1] for p in q]
    bd = yard.Bed((min(xs), min(ys), max(xs), max(ys)), a, b, n, q)
    hard = {'drive': (120.0, -60.0, 180.0, 90.0), 'walks': [], 'sidewalk': None}
    out = hardscape.split_beds([bd], hard)
    assert len(out) == 2 and all(p.poly for p in out)
    for p in out:
        assert not yard._sat_overlap(p.poly, yard._rect_poly(hard['drive']))


@pytest.mark.parametrize('case', ['gen:oddangle', 'fixture:test_data/wren-test-house-20261127.acad',
                                  'fixture:test_data/finishes-3d.acad'])
def test_qb_veg_general_angled_beds_app_plans(case):
    """App-built plans: CQ's rules hold at every tier with the oriented beds; oddangle gets a
    bed along its angled walls (was 1 axis bed before QB-15w2)."""
    import tests.test_cq_rend_general as G
    from denngl_passes.veg_lib.common import site_from_scene
    faces, opts = G.load_plan(case)
    for tier in ('medium', 'high', 'ultra'):
        assert G.check(faces, opts, tier=tier)[0] == []
    if case == 'gen:oddangle':
        site = site_from_scene(G.denngl_scene(faces, opts))
        assert sum(1 for bd in site.fbeds if bd.poly) >= 4


# -- QB-15w3: AC fallback beside a slab / pad edge ------------------------------------------

def _ac_case(case):
    import tests.test_cq_rend_general as G
    from denngl_passes.veg_lib.common import site_from_scene, veg_tier
    from denngl_passes.veg_lib import lot
    faces, opts = G.load_plan(case)
    sc = G.denngl_scene(faces, opts)
    site = site_from_scene(sc)
    _v, where = lot.build_props(site, veg_tier('high'))
    return G, faces, site, lot.anchors(site), where


@pytest.mark.parametrize('case', ['fixture:test_data/wren-test-house-20261127.acad',
                                  'fixture:test_data/finishes-3d.acad'])
def test_qb_veg_general_ac_fallback_no_ground_floor_exterior_wall(case):
    """Plans whose ground floor has no exterior wall (wren, finishes: storey-2 walls only) keep
    their AC: beside a slab / foundation edge, outside every footprint, 8-60 in from a real face,
    clear of the drive and walks, and the shrub keep-out uses the same spot."""
    from denngl_passes.veg_lib import yard, hardscape, lot
    G, faces, site, anc, where = _ac_case(case)
    assert 'ac' in where and anc.get('ac') and tuple(where['ac']) == tuple(anc['ac'][:2])
    x, y = where['ac']
    gz = G._ground_z(faces)
    assert not G.inside_any(x, y, G.footprints(faces, gz))
    assert 8.0 <= G.wall_dist(x, y, G.wall_segments(faces, gz)) <= 60.0
    for h in hardscape.slabs(site.hard):
        assert yard.rect_dist(x, y, h) >= lot.AC_PAD_HALF + lot.AC_SLAB_CLEAR


def test_qb_veg_general_ac_fallback_synthetic_interior_wall_only():
    """Synthetic: a floor on a foundation block whose only ground-floor wall is interior gets an
    AC beside the foundation edge (no exterior wall to hang it on), not inside the house."""
    from denngl_passes.veg_lib.common import site_from_scene, veg_tier
    from denngl_passes.veg_lib import lot, yard
    from denngl_passes import frame_view as fv
    meshes = (_base(_rect(0, 0, 360, 480)) + [_floor(0, 0, 360, 480)]
              + [_mesh('wall', 'drywall:#dcd6c8', 177, 60, 183, 420, FZ, FZ + 96, 7)])
    sc, gi = _scene(meshes)
    sc.scatter = [fv._lawn(sc, gi, None)]
    site = site_from_scene(sc)
    _v, where = lot.build_props(site, veg_tier('high'))
    assert 'ac' in where
    x, y = where['ac']
    assert not (-4 <= x <= 364 and -4 <= y <= 484)                  # outside the foundation
    assert yard.wall_dist(x, y, [(-4.0, -4.0, 364.0, 484.0)]) <= 60.0


@pytest.mark.parametrize('case', ['gen:deck', 'gen:empty'])
def test_qb_veg_general_ac_skipped_without_slab_or_wall(case):
    """No slab, pad or real face to sit beside (a joist deck, an empty plan): no AC."""
    G, faces, site, anc, where = _ac_case(case)
    assert 'ac' not in (where or {}) and not (anc or {}).get('ac')
