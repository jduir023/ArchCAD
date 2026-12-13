"""QB-15x17 service drop: the wire runs from the pole to a weatherhead on the roof
edge of the wall facing the pole, then a riser down that wall to the meter.  It
never crosses a building footprint or wall volume.  Driven by plan geometry, so
it works on any structure (two-story, L, flat / low roofs, pole barns).

The constructed-Site cases are CPU-only and need no Qt.  The gencheck-plan sweep
uses tests.test_cq_rend_general.load_plan (same plans qb_gencheck runs)."""
from __future__ import annotations

import math

import numpy as np
import quick_frame as _qf  # noqa: E402
import pytest

from denngl_passes.veg_lib.common import FT, Site, Wall, veg_tier
from denngl_passes.veg_lib import lot


def _box(w_ft, d_ft, eave=108.0, front=(0.0, -1.0), seed=1, z0=0.0, extra=()):
    """Axis-aligned house with a lawn big enough for the street pole."""
    w, d = w_ft * FT, d_ft * FT
    walls = [
        Wall((0, 0), (w, 0), (0.0, -1.0), z0, eave),
        Wall((0, d), (w, d), (0.0, 1.0), z0, eave),
        Wall((0, 0), (0, d), (-1.0, 0.0), z0, eave),
        Wall((w, 0), (w, d), (1.0, 0.0), z0, eave),
    ]
    walls = list(walls) + list(extra)
    house = (0.0, 0.0, w, d)
    m = 55 * FT
    lawn = [(-m, -m), (w + m, -m), (w + m, d + m), (-m, d + m)]
    poly = ((0.0, 0.0), (w, 0.0), (w, d), (0.0, d))
    return Site(ground_z=0.0, center=(w / 2, d / 2), house=house, house_rects=[house],
                house_top=eave, walls=walls, lawn=lawn, front=tuple(front), seed=seed,
                solids=[poly])


def _lshape(eave=108.0):
    """44x20 bar + 22x18 stem (same plan as gen:lshape), front -y."""
    # rooms: (0,0)-(44,20) living, (0,20)-(22,38) bed.  Front along y=0.
    walls = [
        Wall((0, 0), (44 * FT, 0), (0.0, -1.0), 0.0, eave),
        Wall((44 * FT, 0), (44 * FT, 20 * FT), (1.0, 0.0), 0.0, eave),
        Wall((22 * FT, 20 * FT), (44 * FT, 20 * FT), (0.0, 1.0), 0.0, eave),
        Wall((22 * FT, 20 * FT), (22 * FT, 38 * FT), (1.0, 0.0), 0.0, eave),
        Wall((0, 38 * FT), (22 * FT, 38 * FT), (0.0, 1.0), 0.0, eave),
        Wall((0, 0), (0, 38 * FT), (-1.0, 0.0), 0.0, eave),
    ]
    r1, r2 = (0.0, 0.0, 44 * FT, 20 * FT), (0.0, 20 * FT, 22 * FT, 38 * FT)
    m = 55 * FT
    lawn = [(-m, -m), (44 * FT + m, -m), (44 * FT + m, 38 * FT + m), (-m, 38 * FT + m)]
    solids = [((0, 0), (44 * FT, 0), (44 * FT, 20 * FT), (22 * FT, 20 * FT),
               (22 * FT, 38 * FT), (0, 38 * FT))]
    return Site(ground_z=0.0, center=(22 * FT, 19 * FT), house=(0, 0, 44 * FT, 38 * FT),
                house_rects=[r1, r2], house_top=eave, walls=walls, lawn=lawn,
                front=(0.0, -1.0), seed=3, solids=solids)


def test_qb_drop_box_goes_to_the_wall_facing_the_pole():
    site = _box(40, 28)
    d = lot.service_drop(site)
    assert d is not None
    pole = np.array(d['pole'])
    fx, fy, nx, ny = d['face']
    # the chosen face points at the pole
    assert (pole[0] - fx) * nx + (pole[1] - fy) * ny > 0
    # attachment is just outside that wall (roof edge), not across the house
    att = d['attach']
    assert np.dot((att[0] - fx, att[1] - fy), (nx, ny)) > 0
    assert not lot.drop_hits_building(site, d)
    # meter on the same wall, about 5.5 ft up
    assert abs(d['meter'][2] - (site.ground_z + lot.METER_H)) < 1e-6
    assert abs((d['meter'][0] - fx) * nx + (d['meter'][1] - fy) * ny) < 12.0


def test_qb_drop_two_story_uses_the_upper_eave():
    # first-floor band at 108, second-story eave at 240 (20 ft)
    extra = [
        Wall((0, 0), (28 * FT, 0), (0.0, -1.0), 108.0, 240.0),
        Wall((0, 36 * FT), (28 * FT, 36 * FT), (0.0, 1.0), 108.0, 240.0),
        Wall((0, 0), (0, 36 * FT), (-1.0, 0.0), 108.0, 240.0),
        Wall((28 * FT, 0), (28 * FT, 36 * FT), (1.0, 0.0), 108.0, 240.0),
    ]
    # house_top is the MEDIAN (the old bug): 108, but the drop must use 240
    site = _box(28, 36, eave=108.0, extra=extra)
    d = lot.service_drop(site)
    assert d is not None
    assert d['eave_z'] == pytest.approx(240.0, abs=0.5)
    # weatherhead 1-2 ft below that eave (not mid-wall at the floor band, not above it)
    assert 240.0 - 24.0 - 0.5 <= d['attach'][2] <= 240.0 - 12.0 + 0.5
    assert not lot.drop_hits_building(site, d)
    # the wire stays above mid-wall: it must not cut across the second story
    for p in d['pts'][:-1]:
        if lot._in_house(site, float(p[0]), float(p[1]), 2.0):
            pytest.fail('drop entered the footprint at %s' % (p,))


def test_qb_drop_low_and_flat_roofs_raise_a_mast():
    for eave in (8 * FT, 10 * FT, 96.0):
        site = _box(30, 40, eave=eave)          # pole-barn-ish / low
        d = lot.service_drop(site)
        assert d is not None
        assert d['attach'][2] >= site.ground_z + lot.MIN_DROP_H - 1e-6
        assert not lot.drop_hits_building(site, d)


def test_qb_drop_lshape_does_not_cut_the_inside_corner():
    site = _lshape()
    d = lot.service_drop(site)
    assert d is not None
    assert not lot.drop_hits_building(site, d)
    # stays off every footprint rect
    att = d['attach']
    assert not lot._in_house(site, float(att[0]), float(att[1]), -2.0)


def test_qb_drop_deterministic_and_drawn():
    site = _box(40, 28, seed=11)
    a, b = lot.service_drop(site), lot.service_drop(site)
    assert a is not None and np.allclose(a['pts'], b['pts'])
    vt = veg_tier('high')
    v, where = lot.build_props(site, vt)
    assert where.get('service_drop') and 'pole' in where
    assert np.allclose(where['drop']['pts'], a['pts'])
    v2, w2 = lot.build_props(site, vt)
    assert np.array_equal(v, v2) and len(v) % 3 == 0
    # Low tier still has no power lines
    vl, wl = lot.build_props(site, veg_tier('low'))
    assert 'pole' not in wl and 'service_drop' not in wl


# plans qb_gencheck covers (tests._general_plans.PLANS) plus the pole-barn preset
GENCHECK = ['gen:' + n for n in
            ('shed', 'lshape', 'ushape', 'twostory', 'oddangle', 'slab', 'house_garage',
             'large', 'huge', 'noroof')]
GENCHECK += ['preset:30x40x12 + Shop/Office']


@pytest.mark.parametrize('case', GENCHECK)
def test_qb_drop_never_crosses_a_building_on_gencheck_plans(case):
    import tests.test_cq_rend_general as G
    from denngl_passes.veg_lib.common import site_from_scene
    try:
        faces, opts = G.load_plan(case)
    except AssertionError:
        pytest.skip(case + ' not available')
    site = site_from_scene(G.denngl_scene(faces, opts))
    if site is None or not site.walls:
        return
    d = lot.service_drop(site)
    if d is None:
        return
    assert not lot.drop_hits_building(site, d), (case, d['pole'], d['attach'], d['eave_z'])
    # attachment is on the outward side of a real wall, at or above that eave
    fx, fy, nx, ny = d['face']
    pole = np.array(d['pole'])
    assert (pole[0] - fx) * nx + (pole[1] - fy) * ny > 0
    # weatherhead 1-2 ft below the eave, or a 12 ft mast on a low / flat roof
    eave, gz, wh = d['eave_z'], site.ground_z, d['attach'][2]
    if eave - lot.EAVE_BELOW[1] >= gz + lot.MIN_DROP_H - 0.5:
        assert eave - lot.EAVE_BELOW[1] - 0.5 <= wh <= eave - lot.EAVE_BELOW[0] + 0.5, (
            case, 'weatherhead not 1-2 ft below eave', eave, wh)
    else:
        assert wh >= gz + lot.MIN_DROP_H - 0.5
    assert not lot.drop_crosses_gable(site, d), (case, 'drop runs in front of a gable')
    # build_props agrees and stays deterministic
    v, where = lot.build_props(site, veg_tier('high'))
    assert where.get('service_drop')
    assert not lot.drop_hits_building(site, where['drop'])


def test_qb_drop_skips_the_gable_face_and_sits_below_the_eave():
    """Front wall is a gable; the drop must attach on an eave-side wall, 1-2 ft
    below that eave, and the span must not run in front of the gable."""
    from denngl_passes.veg_lib.common import Eave
    site = _box(28, 36, eave=192.0)
    w, d = 28 * FT, 36 * FT
    site.eaves = [
        Eave((0, 0), (w, 0), (0.0, -1.0), 192.0, True, 0.0, 192.0),
        Eave((0, d), (w, d), (0.0, 1.0), 192.0, True, 0.0, 192.0),
        Eave((0, 0), (0, d), (-1.0, 0.0), 192.0, False, 0.0, 192.0),
        Eave((w, 0), (w, d), (1.0, 0.0), 192.0, False, 0.0, 192.0),
    ]
    drop = lot.service_drop(site)
    assert drop is not None
    fx, fy, nx, ny = drop['face']
    assert abs(ny) < 0.3, 'attached on the gable (front/back) instead of an eave side'
    assert 192.0 - 24.0 - 0.5 <= drop['attach'][2] <= 192.0 - 12.0 + 0.5
    assert not lot.drop_crosses_gable(site, drop)
    assert not lot.drop_hits_building(site, drop)


def _plan_site(case):
    import tests.test_cq_rend_general as G
    from denngl_passes.veg_lib.common import site_from_scene
    try:
        faces, opts = G.load_plan(case)
    except AssertionError:
        pytest.skip(case + ' not available')
    site = site_from_scene(G.denngl_scene(faces, opts))
    if site is None:
        pytest.skip('no site')
    return site


@pytest.mark.parametrize('case', ['gen:twostory', 'preset:30x40x12 + Shop/Office',
                                 'gen:house_garage', 'gen:shed'])
def test_qb_drop_weatherhead_on_twostory_pole_and_single_story(case):
    site = _plan_site(case)
    d = lot.service_drop(site)
    assert d is not None
    eave, gz, wh = d['eave_z'], site.ground_z, d['attach'][2]
    if case == 'gen:twostory':
        # real second-story eave is well above the floor band (~96) and the 12 ft mast floor
        assert eave >= site.ground_z + 14 * FT
        assert eave - 24.0 - 0.5 <= wh <= eave - 12.0 + 0.5
        assert wh > site.ground_z + 12 * FT + 12.0   # not parked at the mid-wall band
    elif eave - lot.EAVE_BELOW[1] >= gz + lot.MIN_DROP_H - 0.5:
        assert eave - 24.0 - 0.5 <= wh <= eave - 12.0 + 0.5
    else:
        assert wh >= gz + lot.MIN_DROP_H - 0.5
    assert not lot.drop_crosses_gable(site, d)
    assert not lot.drop_hits_building(site, d)
    fx, fy, nx, ny = d['face']
    if any(getattr(e, 'eave_spans', None) for e in (site.eaves or ())):
        # QB-5b: the weatherhead sits under a real roof eave of its wall and off every gable
        # triangle, read from the roof meshes, whichever way the ridge runs (b4b turns the
        # house_garage ridge to the long side; the front wall then carries the house eave AND
        # the garage gable on one line).
        assert lot.drop_on_eave(site, d), (case, d['face'], [(e.n, e.eave_spans, e.gable_spans)
                                                            for e in site.eaves])
    else:
        # no roof triangles: the whole-face gable flag decides
        gables = [e for e in (site.eaves or ()) if e.gable]
        if gables:
            assert not any(abs(e.n[0] * nx + e.n[1] * ny) > 0.85 and e.gable for e in site.eaves)


def test_qb_meter_wall_extras_are_on_the_meter_wall_and_deterministic():
    """Hose bib, dryer vent and AC lineset sit on the meter wall, runtime-only."""
    site = _box(40, 28, seed=11)
    vt = veg_tier('high')
    v, where = lot.build_props(site, vt)
    assert where.get('service_drop')
    assert where.get('hose_bib') and where.get('dryer_vent') and where.get('lineset')
    assert where.get('lineset_to_ac') or where.get('lineset_stub')
    fx, fy, nx, ny = where['drop']['face']
    for key in ('hose_bib', 'dryer_vent', 'lineset'):
        x, y = where[key][0], where[key][1]
        # within a couple of feet of the wall face, on the outward side
        out = (x - fx) * nx + (y - fy) * ny
        assert -6.0 <= out <= 24.0, (key, out)
        along = abs((x - fx) * (-ny) + (y - fy) * nx)
        assert along < 40 * FT, (key, along)
    v2, w2 = lot.build_props(site, vt)
    assert np.array_equal(v, v2)
    assert w2['hose_bib'] == where['hose_bib']
    # low tier still has none of this
    _, wl = lot.build_props(site, veg_tier('low'))
    assert 'hose_bib' not in wl and 'dryer_vent' not in wl


@pytest.mark.parametrize('case', ['gen:twostory', 'preset:30x40x12 + Shop/Office',
                                 'gen:house_garage', 'gen:shed'])
def test_qb_meter_wall_extras_on_twostory_pole_and_single_story(case):
    site = _plan_site(case)
    v, where = lot.build_props(site, veg_tier('high'))
    assert where.get('service_drop')
    assert where.get('hose_bib') and where.get('dryer_vent') and where.get('lineset')
    fx, fy, nx, ny = where['drop']['face']
    for key in ('hose_bib', 'dryer_vent', 'lineset'):
        x, y = where[key][0], where[key][1]
        out = (x - fx) * nx + (y - fy) * ny
        assert -6.0 <= out <= 24.0, (case, key, out)



# -- QB-5b: the drop follows the ROOF, not wall length or fixture constants -------------------
from types import SimpleNamespace  # noqa: E402

from denngl_passes.veg_lib.common import collect_eaves  # noqa: E402


def _roof_mesh(polys):
    """A MeshSpec-shaped roof from plan polygons [(x, y, z), ...] (Quick frame via quick_frame.to_quick)."""
    V, I = [], []
    for poly in polys:
        base = len(V)
        for x, y, z in poly:
            V.append(_qf.to_quick((x, y, z)))
        for k in range(1, len(poly) - 1):
            I.extend(_qf.tri_order(base, base + k, base + k + 1))
    V = np.asarray(V, 'f4')
    return SimpleNamespace(part='roof', material='shingles', verts=V, index=np.asarray(I, 'u4'),
                           bmin=tuple(V.min(0)), bmax=tuple(V.max(0)), pick_only=False)


def _gable_mesh(p, q, z0, z1):
    """A vertical gable triangle on plan segment p-q (bounds only matter)."""
    V = np.asarray((_qf.to_quick((p[0], p[1], z0)), _qf.to_quick((q[0], q[1], z0)),
                    _qf.to_quick((0.5 * (p[0] + q[0]), 0.5 * (p[1] + q[1]), z1))), 'f4')
    return SimpleNamespace(part='gable', material='siding', verts=V, index=np.asarray((0, 1, 2), 'u4'),
                           bmin=tuple(V.min(0)), bmax=tuple(V.max(0)), pick_only=False)


def _gable_roof(x0, y0, x1, y1, eave, peak, ridge='x', oh=12.0):
    """Two roof planes + two gable triangles for a rect, ridge along x or y."""
    if ridge == 'x':
        ym = 0.5 * (y0 + y1)
        roofs = [[(x0 - oh, y0 - oh, eave), (x1 + oh, y0 - oh, eave), (x1 + oh, ym, peak), (x0 - oh, ym, peak)],
                 [(x0 - oh, ym, peak), (x1 + oh, ym, peak), (x1 + oh, y1 + oh, eave), (x0 - oh, y1 + oh, eave)]]
        gables = [_gable_mesh((x0, y0), (x0, y1), eave, peak), _gable_mesh((x1, y0), (x1, y1), eave, peak)]
    else:
        xm = 0.5 * (x0 + x1)
        roofs = [[(x0 - oh, y0 - oh, eave), (xm, y0 - oh, peak), (xm, y1 + oh, peak), (x0 - oh, y1 + oh, eave)],
                 [(xm, y0 - oh, peak), (x1 + oh, y0 - oh, eave), (x1 + oh, y1 + oh, eave), (xm, y1 + oh, peak)]]
        gables = [_gable_mesh((x0, y0), (x1, y0), eave, peak), _gable_mesh((x0, y1), (x1, y1), eave, peak)]
    return [_roof_mesh(roofs)] + gables


FRONTS = [(0.0, -1.0), (0.0, 1.0), (-1.0, 0.0), (1.0, 0.0)]


@pytest.mark.parametrize('ridge', ['x', 'y'])
@pytest.mark.parametrize('front', FRONTS)
def test_qb5b_drop_goes_under_an_eave_whichever_way_the_ridge_runs(ridge, front):
    """Same 40x28 box, ridge turned both ways, pole on every side: the weatherhead is always on
    an eave wall (perpendicular to the ridge), never a gable end, from the roof triangles."""
    site = _box(40, 28, eave=108.0, front=front)
    w, d = 40 * FT, 28 * FT
    meshes = _gable_roof(0.0, 0.0, w, d, 108.0, 180.0, ridge=ridge)
    site.eaves = collect_eaves(meshes, site.walls, 0.0)
    for e in site.eaves:
        along_x = abs(e.n[1]) > 0.5                     # front / back faces
        has_eave = bool(e.eave_spans)
        assert has_eave == (along_x if ridge == 'x' else not along_x), (ridge, e.n, e.eave_spans)
        assert bool(e.gable_spans) == (not has_eave)
    drop = lot.service_drop(site)
    assert drop is not None
    assert lot.drop_on_eave(site, drop), (ridge, front, drop['face'])
    nx, ny = drop['face'][2], drop['face'][3]
    if ridge == 'x':
        assert abs(ny) > 0.9, 'attached on a gable end'
    else:
        assert abs(nx) > 0.9, 'attached on a gable end'
    assert not lot.drop_hits_building(site, drop)


@pytest.mark.parametrize('front', FRONTS)
def test_qb5b_drop_mixed_face_house_eave_and_garage_gable_on_one_wall(front):
    """House (ridge along x, eave on the front line) and a garage beside it (ridge along y, gable
    on the SAME front line): the front face is part eave, part gable.  The weatherhead must land
    on the house eave stretch, never under the garage gable (the b4b house_garage case)."""
    hw, gw, gap, d = 40 * FT, 24 * FT, 0.0, 28 * FT
    site = _box((hw + gap + gw) / FT, d / FT, eave=108.0, front=front)
    meshes = (_gable_roof(0.0, 0.0, hw, d, 108.0, 180.0, ridge='x')
              + _gable_roof(hw + gap, 0.0, hw + gap + gw, d, 108.0, 168.0, ridge='y'))
    site.eaves = collect_eaves(meshes, site.walls, 0.0)
    front_face = next(e for e in site.eaves if e.n[1] < -0.5)
    assert front_face.gable                               # the old whole-face flag (what b4b tripped)
    assert front_face.eave_spans and front_face.gable_spans
    ivs = lot.eave_intervals(front_face)
    assert ivs and max(b for a, b in ivs) <= hw + 1.0  # usable stretch is the house, not the garage
    drop = lot.service_drop(site)
    assert drop is not None
    assert lot.drop_on_eave(site, drop), (front, drop['face'])
    assert not lot.drop_hits_building(site, drop)
    fx, fy, nx, ny = drop['face']
    if abs(ny) > 0.9:                                     # front or back line: must be the house part
        assert fx < hw - lot.GABLE_EDGE + 0.5, (front, fx)


def test_qb5b_drop_hip_roof_every_face_is_an_eave():
    site = _box(36, 30, eave=108.0)
    w, d = 36 * FT, 30 * FT
    cx, cy, oh = w / 2, d / 2, 12.0
    roofs = [[(-oh, -oh, 108.0), (w + oh, -oh, 108.0), (cx + 36, cy, 170.0), (cx - 36, cy, 170.0)],
             [(w + oh, -oh, 108.0), (w + oh, d + oh, 108.0), (cx + 36, cy, 170.0)],
             [(w + oh, d + oh, 108.0), (-oh, d + oh, 108.0), (cx - 36, cy, 170.0), (cx + 36, cy, 170.0)],
             [(-oh, d + oh, 108.0), (-oh, -oh, 108.0), (cx - 36, cy, 170.0)]]
    site.eaves = collect_eaves([_roof_mesh(roofs)], site.walls, 0.0)
    assert all(e.eave_spans for e in site.eaves) and not any(e.gable_spans for e in site.eaves)
    drop = lot.service_drop(site)
    assert drop is not None and lot.drop_on_eave(site, drop)


def test_qb5b_flat_roof_has_no_eave_spans_and_still_gets_a_drop():
    site = _box(30, 40, eave=120.0)
    w, d = 30 * FT, 40 * FT
    flat = _roof_mesh([[(0, 0, 122.0), (w, 0, 122.0), (w, d, 122.0), (0, d, 122.0)]])
    site.eaves = collect_eaves([flat], site.walls, 0.0)
    assert all(e.eave_spans == () for e in site.eaves)
    drop = lot.service_drop(site)
    assert drop is not None and drop['attach'][2] >= site.ground_z + lot.MIN_DROP_H - 1e-6
    assert not lot.drop_hits_building(site, drop)
