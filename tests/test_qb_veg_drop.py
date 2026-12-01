"""QB-15x17 service drop: the wire runs from the pole to a weatherhead on the roof
edge of the wall facing the pole, then a riser down that wall to the meter.  It
never crosses a building footprint or wall volume.  Driven by plan geometry, so
it works on any structure (two-story, L, flat / low roofs, pole barns).

The constructed-Site cases are CPU-only and need no Qt.  The gencheck-plan sweep
uses tests.test_cq_rend_general.load_plan (same plans qb_gencheck runs)."""
from __future__ import annotations

import math

import numpy as np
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
    # if the plan has a gable, we attached on a non-gable eave side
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

