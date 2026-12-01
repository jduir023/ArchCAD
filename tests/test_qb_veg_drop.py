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
    assert d['attach'][2] >= 240.0 + lot.MAST_ABOVE - 1e-3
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
    assert d['attach'][2] >= d['eave_z'] - 1e-3
    # build_props agrees and stays deterministic
    v, where = lot.build_props(site, veg_tier('high'))
    assert where.get('service_drop')
    assert not lot.drop_hits_building(site, where['drop'])
