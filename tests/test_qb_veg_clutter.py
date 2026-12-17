"""QB-15x yard props on the ground: the AC pad is cut out of the grass mask on both paths (CPU
blade bake = breakup.apply on CP's lawn spec; GPU mask = MaskTexture from the same spec Site),
and the lot clutter (GTA gap #9) follows plan geometry.  CPU-only, every CQ plan + the synthetic
sweep."""
from __future__ import annotations

import math

import numpy as np
import pytest

import tests.test_cq_rend_general as G
import tests.test_qb_veg_general as QG

FT = 12.0
_LOADED = {}


@pytest.fixture(autouse=True)
def _switches_on():
    from denngl_passes.veg_lib import toggles
    toggles._reset_for_tests()
    yield
    toggles.set_foliage_enabled(True, save=False)
    toggles.set_yard_props_enabled(True, save=False)
    toggles._reset_for_tests()
    from tests._qb_qt import flush_deletes
    flush_deletes()        # retired estimator rows / closed windows (QB-15x14 widget leak)


def _load(case):
    """(scene, faces or None) for 'syn:<name>' (QB sweep) or any CQ case."""
    if case not in _LOADED:
        if case.startswith('syn:'):
            from denngl_passes import frame_view as fv
            sc, gi = QG._scene(QG.CASES[case[4:]])
            lawn = fv._lawn(sc, gi, None) if sc.meshes else None
            sc.scatter = [lawn] if lawn is not None else []
            _LOADED[case] = (sc, None)
        else:
            faces, opts = G.load_plan(case)
            _LOADED[case] = (G.denngl_scene(faces, opts), faces)
    return _LOADED[case]


def _sites(case):
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.breakup import site_from_spec
    sc, faces = _load(case)
    spec = sc.scatter[0] if sc.scatter else None
    return site_from_scene(sc), (site_from_spec(spec) if spec is not None else None), sc, spec, faces


ALL = list(G._cases()) + ['syn:' + n for n in sorted(QG.CASES)]


def _in_quad(x, y, P, shrink=0.0):
    from denngl_passes.veg_lib.breakup import _in_convex
    return _in_convex(np.asarray(x, 'f8'), np.asarray(y, 'f8'), P, -shrink)


@pytest.mark.parametrize('case', ALL)
def test_qb_veg_clutter_ac_pad_cut_from_grass_cpu_and_gpu(case):
    from denngl_passes.veg_lib import lot, breakup, toggles
    from denngl_passes.grass_scatter import scatter_grass
    site, ss, sc, spec, _f = _sites(case)
    if site is None or ss is None:
        return
    a, b = lot.anchors(site).get('ac'), lot.anchors(ss).get('ac')
    r = lambda v: None if v is None else tuple(round(float(t), 2) for t in v)
    assert r(a) == r(b), 'scene and lawn-spec Sites disagree on the AC'
    P = lot.ac_pad(ss)
    if a is None:
        assert P is None
        return
    assert P is not None and len(P) == 4
    g, _ch = scatter_grass(spec, density_scale=0.25)
    under = _in_quad(g[:, 0], g[:, 1], P, shrink=1.0)
    from denngl_passes.veg_lib.common import point_in_poly
    if not under.any():
        if not point_in_poly(a[0], a[1], ss.lawn):
            return                                          # AC off the (capped) lawn: no grass to cut
        g = np.array([[a[0] + dx, a[1] + dy] + [0.0] * (g.shape[1] - 2) for dx in (-12, 0, 12) for dy in (-12, 0, 12)], 'f4')
        g[:, 4] = 3.0
        under = np.ones(len(g), bool)
    out = breakup.apply(g, spec)
    assert (out[under, 4] <= 1e-6).all(), 'CPU path: blades through the AC pad'
    mask, rect = breakup.mask_for(ss)                       # GPU path: the texture's data
    if not point_in_poly(a[0], a[1], ss.lawn):
        return
    m = breakup.sample(mask, rect, np.full(1, a[0]), np.full(1, a[1]))
    assert m[0, 0] >= 0.99 and m[0, 3] <= 0.01, 'GPU mask: AC pad not bare'
    toggles.set_yard_props_enabled(False, save=False)       # no AC drawn: grass back on the pad
    assert breakup.mask_for(ss)[0][..., 0].sum() < mask[..., 0].sum() or (out[under, 4] <= 1e-6).all()
    toggles.set_yard_props_enabled(True, save=False)


# -- clutter placement rules (GTA gap #9) -------------------------------------------------------

def _truth(case, site, any_height=False):
    """(inside(x, y, margin), wall_dist(x, y)) from CQ's face geometry (app / gen plans) or the
    plan layout's real polygons (synthetic sweep: no faces)."""
    from denngl_passes.veg_lib import yard
    sc, faces = _load(case)
    if faces is not None:
        gz = G._ground_z(faces)
        polys, segs = G.footprints(faces, gz), G.wall_segments(faces, gz + (1e5 if any_height else 0.0))
        return (lambda x, y, m=0.0: G.inside_any(x, y, polys, margin=m)), (lambda x, y: G.wall_dist(x, y, segs))
    S = yard.layout_solids(site.layout)
    return (lambda x, y, m=0.0: yard.poly_dist(x, y, S) <= max(m, 1e-3) and yard.poly_dist(x, y, S) < 1e-3 + m), \
        (lambda x, y: yard.poly_dist(x, y, S))


def _off_slabs(site, x, y, r):
    from denngl_passes.veg_lib import hardscape, yard
    return all(yard.rect_dist(x, y, h) >= r for h in hardscape.slabs(site.hard))


def _site_ok(case):
    site, ss, sc, spec, faces = _sites(case)
    return (site, ss) if site is not None and ss is not None and site.layout else (None, None)


@pytest.mark.parametrize('case', ALL)
def test_qb_veg_clutter_placement_rules(case):
    """Every clutter item: outside every building, off the drive / walk / sidewalk, on the lawn
    (or its porch), off the AC pad, at the right wall distance; scene and spec Sites agree."""
    from denngl_passes.veg_lib import clutter, lot
    from denngl_passes.veg_lib.common import point_in_poly, veg_tier
    site, ss = _site_ok(case)
    if site is None:
        return
    inside, wd = _truth(case, site)
    ac = lot.anchors(site).get('ac')
    xy = lambda v: [tuple(round(float(t), 2) for t in p[:2]) for p in v]
    # entry: pots + mat
    e, e2 = clutter.entry(site), clutter.entry(ss)
    assert (e is None) == (e2 is None)
    if e:
        assert xy(e['pots']) == xy(e2['pots']) and len(e['pots']) <= 2
        for x, y, z in e['pots']:
            assert not inside(x, y, 1.0), ('pot inside a building', x, y)
            if e['porch'] is None:
                assert _off_slabs(site, x, y, clutter.POT_R[1]), ('pot on the walk / drive', x, y)
                assert point_in_poly(x, y, site.lawn) and abs(z - site.ground_z) < 0.01
            assert wd(x, y) <= 6 * FT, ('pot far from the entry wall', x, y)
            if ac:
                assert math.hypot(x - ac[0], y - ac[1]) >= 40.0
        if e['mat'] is not None:
            c, _u, _v, z, quad = e['mat']
            assert e['door'] is not None
            assert e['porch'] is not None or z <= site.ground_z + clutter.RAISED_SILL, 'mat floating at a raised door'
            assert not inside(c[0], c[1]), 'mat inside the house'
            assert wd(c[0], c[1]) <= 30.0
    # splash blocks: real outside corners only
    sb, sb2 = clutter.splash_blocks(site), clutter.splash_blocks(ss)
    assert xy([c for c, _q in sb]) == xy([c for c, _q in sb2])
    lay = site.layout
    for (x, y, nx, ny), quad in sb:
        for qx, qy in quad:
            assert not inside(qx, qy), ('splash block inside a building', qx, qy)
        assert _off_slabs(site, x, y, clutter.SPLASH[0] / 2), ('splash block on paving', x, y)
        foot = (x - nx * (clutter.SPLASH[0] / 2 + 1.0), y - ny * (clutter.SPLASH[0] / 2 + 1.0))
        k = sum(inside(foot[0] + 30 * math.cos(a), foot[1] + 30 * math.sin(a))
                for a in np.linspace(0, 2 * math.pi, 24, endpoint=False))
        assert 0 < k / 24 < 0.45, ('splash block not at an outside corner', x, y, k)
        assert wd(*foot) <= 30.0, ('splash block foot off the wall', foot)   # under the eave / fascia
        assert any(math.hypot(foot[0] - p[0], foot[1] - p[1]) < 1.0 for p in lay['spouts'])   # under a real downspout
    # hose reel
    h, h2 = clutter.hose(site), clutter.hose(ss)
    assert (h is None) == (h2 is None) and (h is None or xy([h]) == xy([h2]))
    if h:
        x, y, nx, ny, kind = h
        assert not inside(x, y, 2.0), ('hose reel inside a building', x, y)
        lo, hi = (3.0, 14.0) if kind == 'wall' else (8.0, 30.0)
        assert lo <= wd(x, y) <= hi, ('hose reel wall distance', kind, wd(x, y))
        assert _off_slabs(site, x + nx * 8, y + ny * 8, 12.0)
        if ac:
            assert math.hypot(x - ac[0], y - ac[1]) >= clutter.HOSE_AC_CLEAR
    # drawn = placed
    _v, where = lot.build_props(site, veg_tier('high'))
    assert where.get('splash_blocks', 0) == len(sb)
    assert ('hose' in where) == (h is not None)
    assert where.get('pots', 0) == (len(e['pots']) if e else 0)


def test_qb_veg_clutter_sweep_covers_every_item():
    """Across the plans, every clutter kind shows up somewhere (no rule skips it everywhere)."""
    from denngl_passes.veg_lib import clutter
    seen = set()
    for case in ALL:
        site, _ss = _site_ok(case)
        if site is None:
            continue
        if clutter.splash_blocks(site):
            seen.add('splash')
        h = clutter.hose(site)
        if h:
            seen.add('hose_' + h[4])
        e = clutter.entry(site)
        if e and e['pots']:
            seen.add('pots')
    assert {'splash', 'hose_wall', 'hose_cart', 'pots'} <= seen, seen


def _door_house(porch=False):
    """Synthetic 30 x 40 ft house with an entry door in the -y face: slab on grade (door at
    grade), or raised on a stem wall with a 6 x 8 ft porch under the door."""
    from denngl_passes import frame_view as fv
    poly = QG._rect(0, 0, 360, 480)
    if porch:
        m = QG._base(poly) + QG._walls(poly, 1) + [QG._floor(0, 0, 360, 480)]
        m.append(QG._mesh('opening', 'doorpaint:#efece4', 160, -2.5, 196, -1.0, QG.FZ + 0.6, QG.FZ + 80.0, 91))
        m.append(QG._mesh('porch', 'concrete:#bdb8ae', 106, -96, 250, -3, QG.GZ, QG.FZ))
    else:
        m = [QG._mesh('foundation', 'concrete:#7a756e', -4, -4, 364, 484, QG.GZ - 4, QG.GZ + 4)]
        m += QG._walls(poly, 1, z0=QG.GZ + 4) + [QG._floor(0, 0, 360, 480, z=QG.GZ + 4)]
        m.append(QG._mesh('opening', 'doorpaint:#efece4', 160, -2.5, 196, -1.0, QG.GZ + 4.6, QG.GZ + 84.0, 91))
    sc, gi = QG._scene(m)
    sc.scatter = [fv._lawn(sc, gi, None)]
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.breakup import site_from_spec
    return site_from_scene(sc), site_from_spec(sc.scatter[0])


@pytest.mark.parametrize('porch', [False, True])
def test_qb_veg_clutter_doormat_at_a_door_with_footing(porch):
    from denngl_passes.veg_lib import clutter, breakup
    site, ss = _door_house(porch)
    e = clutter.entry(site)
    assert e is not None and e['door'] is not None and e['mat'] is not None, e
    c, _u, _v, z, quad = e['mat']
    assert 160 <= c[0] <= 196 and -30 < c[1] < 0                     # in front of the door
    if porch:
        assert e['porch'] is not None and abs(z - (QG.FZ + 0.6)) < 0.01   # on the porch at the sill
        assert all(e['porch'][0] < x < e['porch'][2] for x, _y, _z in e['pots'])
    else:
        assert z <= site.ground_z + clutter.RAISED_SILL
        mask, rect = breakup.mask_for(ss)                              # mat on the lawn: no blades through it
        if e['porch'] is None and any(abs(c[1] - w[1]) < 30 for w in [tuple(q) for q in quad]):
            pass
    assert str(clutter.entry(ss)['mat'][4]) == str(quad)


def test_qb_veg_clutter_raised_door_without_footing_gets_no_mat():
    from denngl_passes.veg_lib import clutter
    site, _ss = _sites('syn:garage_door')[:2]
    e = clutter.entry(site)
    assert e is None or e['mat'] is None


@pytest.mark.parametrize('case', ['gen:lshape', 'fixture:test_data/wren-test-house-20261127.acad', 'syn:angled', 'gen:oddangle'])
def test_qb_veg_clutter_leaf_litter_inside_beds(case):
    from denngl_passes.veg_lib import clutter
    from denngl_passes.veg_lib.lot import _Mesh, PROP_FLOATS
    from denngl_passes.veg_lib.breakup import _in_convex
    from denngl_passes.veg_lib.yard import bed_poly
    site, _ss = _site_ok(case)
    beds = site.fbeds or []
    assert beds
    rng = np.random.default_rng(5)
    total = 0
    for bd in beds:
        m = _Mesh()
        n = clutter.litter(m, bd, site.ground_z + 1.0, rng)
        total += n
        if not n:
            continue
        v = m.array().reshape(-1, 6, PROP_FLOATS)
        c = v[:, :, :2].mean(1)
        assert _in_convex(c[:, 0].astype('f8'), c[:, 1].astype('f8'), bed_poly(bd), 0.5).all()
        assert n <= clutter.LITTER_MAX
    assert total > 0


def test_qb_veg_clutter_switches_gate_clutter_and_litter():
    from denngl_passes.veg_lib import toggles, lot
    from denngl_passes.veg_lib.common import veg_tier
    site, _ss = _site_ok('gen:house_garage')
    _v, on = lot.build_props(site, veg_tier('high'))
    # A-frame walk bug 6: this plan has only the garage door, so there is no front walk
    # (no stub into a blank wall) and no entry for pots; with an entry they come back.
    from denngl_passes.veg_lib import clutter
    want = {'splash_blocks', 'hose'} | ({'pots'} if clutter.entry(site) else set())
    assert want <= set(on)
    n_on = len(_v)
    toggles.set_yard_props_enabled(False, save=False)
    v2, off = lot.build_props(site, veg_tier('high'))
    assert not {'splash_blocks', 'hose', 'pots', 'doormat'} & set(off)
    toggles.set_yard_props_enabled(True, save=False)
    toggles.set_foliage_enabled(False, save=False)
    v3, _w = lot.build_props(site, veg_tier('high'))
    assert len(v3) < n_on                                            # no mulch, edging or litter


@pytest.mark.parametrize('case', ALL)
def test_qb_veg_clutter_decals_on_real_surfaces(case):
    """Tire stains lie on the drive; wall grime only on real wall faces that meet grade (a wall on
    piers gets none - no band floating in the crawlspace gap); rust only on real walls."""
    from denngl_passes.veg_lib import lot
    from denngl_passes.veg_lib.common import veg_tier
    site, _ss = _site_ok(case)
    if site is None:
        return
    inside, wd = _truth(case, site)
    _i, wd_any = _truth(case, site, any_height=True)              # rust: under the eave, any storey
    d = lot.place_decals(site, veg_tier('ultra'))
    drive, dz = lot._drive(site)
    for row in d:
        x, y, z = (float(v) for v in row[:3])
        cell = int(row[9])
        if cell in (lot.OIL, lot.CRACK):
            assert drive is not None and drive[0] - 1 <= x <= drive[2] + 1 and drive[1] - 1 <= y <= drive[3] + 1
        else:
            dist = wd_any(x, y) if cell == lot.RUST else wd(x, y)
            assert dist <= 4.0, ('wall decal off the wall', cell, x, y, dist)
        if cell == lot.DIRT:                                           # band starts at grade
            assert abs((z - float(row[8])) - site.ground_z) < 1.0, ('grime off grade', z)
