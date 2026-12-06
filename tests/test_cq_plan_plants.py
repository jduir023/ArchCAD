"""Plan-drawn trees and shrubs use real veg assets in DennGL (t803u: no stacked-octagon 'lego' shrubs)."""
from __future__ import annotations

import numpy as np
import pytest

import viewer3d
import scene3d
from tests.test_cq_wainscot import _house_items
from denngl_passes.veg_lib import scatter as sc, meshes as vm
from denngl_passes.veg_lib.common import Site

SHR = {'type': 'fixture', 'fixture_type': 'si_shrub_m', 'x': 300, 'y': -80, 'w': 60, 'h': 60, 'rotation': 0}
HEDGE = {'type': 'fixture', 'fixture_type': 'si_hedge', 'x': 300, 'y': 300, 'w': 240, 'h': 36, 'rotation': 0}
TREE = {'type': 'fixture', 'fixture_type': 'si_tree_dec_m', 'x': 500, 'y': 100, 'w': 240, 'h': 240, 'rotation': 0}


def _faces(extra):
    its = [dict(i) for i in _house_items()] + [dict(e) for e in extra]
    return viewer3d.build_model(its, foundation='piers', include_roof=False, rich=True)


def _tri(sceneobj, mat=None):
    return [m for m in sceneobj.meshes if (mat is None or m.material.startswith(mat))]


def test_fallback_shrub_is_not_a_prism_stack():
    faces = [f for f in _faces([SHR]) if f.get('plant')]
    shr = [f for f in faces if f['m'] == 'shrub']
    assert len(shr) > 120                          # lumpy rounded mass, not 3 stacked octagons
    zs = sorted({round(v[2], 1) for f in shr for v in f['v']})
    assert len(zs) > 12                            # many distinct heights (organic dome)


def test_denngl_scene_hides_proxy_and_records_plants():
    faces = _faces([SHR, HEDGE, TREE])
    s_q = scene3d.build_scene(faces)
    s_d = scene3d.build_scene(faces, plants=True)
    assert s_q.plants == []
    assert {p['kind'] for p in s_d.plants} == {'shrub', 'tree'}
    assert len(s_d.plants) == 3
    prox = [m for m in s_d.meshes if m.part == 'plant_proxy']
    assert prox and all(m.pick_only for m in prox)       # picks still hit the plant
    assert not [m for m in s_q.meshes if m.part == 'plant_proxy']
    # drawn meshes exclude every foliage / trunk face of the plan plants
    from denngl_scene import group_meshes
    assert not any(k.startswith(('foliage', 'bark')) for k in group_meshes(s_d))


def test_plan_plant_rows_use_veg_species_on_the_ground():
    faces = _faces([SHR, HEDGE, TREE])
    s = scene3d.build_scene(faces, plants=True)
    site = Site(ground_z=-36.0, center=(0, 0), house=(0, 0, 100, 100), seed=7, plants=s.plants)
    rows = sc.plan_plant_rows(site, {'veg_plants': True})
    assert len(rows) >= 1 + 5 + 1                      # shrub + hedge run + tree
    assert np.allclose(rows[:, 2], -36.0)              # rooted on the real ground, not floating at the sill
    sp = rows[:, sc.SPECIES_COL].astype(int)
    assert set(sp) <= {vm.SHRUB, vm.HAWTHORN, vm.FIREBUSH, vm.TREE, vm.LIVE_OAK}
    # canopy stays inside the fixture footprint (the 36 in door clearance was measured on it)
    sh = rows[(sp == vm.SHRUB) | (sp == vm.HAWTHORN) | (sp == vm.FIREBUSH)]
    assert np.all(sh[:, 4] * vm.NOMINAL[vm.SHRUB][0] <= 60 * 0.92 + 1e-3)
    assert len({tuple(np.round(r[5:8], 3)) for r in sh}) > 1     # tint variation
    assert len(sc.plan_plant_rows(site, {'veg_plants': False})) == 0   # foliage off -> none
    assert len(sc.plan_plant_rows(Site(ground_z=0, center=(0, 0), house=(0, 0, 1, 1)), {})) == 0


def test_rows_are_deterministic():
    faces = _faces([SHR, HEDGE, TREE])
    s = scene3d.build_scene(faces, plants=True)
    site = Site(ground_z=-6.0, center=(0, 0), house=(0, 0, 100, 100), seed=7, plants=s.plants)
    a = sc.plan_plant_rows(site, {'veg_plants': True})
    b = sc.plan_plant_rows(site, {'veg_plants': True})
    assert np.array_equal(a, b)


def test_door_access_slide_still_keeps_plants_off_the_steps():
    from tests.test_cq_door_access import _items
    its = _items(extra=[dict(SHR, x=100, y=-40, w=36, h=36)])
    faces = viewer3d.build_model(its, foundation='piers', include_roof=False, rich=True, structure='stick',
                                 pole={'house_foundation': True})
    recs = {id(f['plant']): f['plant'] for f in faces if f.get('plant')}
    assert len(recs) == 1
    r = next(iter(recs.values()))
    cx = sum(p[0] for p in r['pts']) / 4
    assert abs(cx - 118.0) > 20.0              # the record carries the moved (cleared) position


def _zmin(faces, fid_pred):
    zs = [v[2] for f in faces if fid_pred(f) for v in f['v']]
    return min(zs) if zs else None


def test_yard_fixtures_sit_on_the_ground_not_the_floor():
    shed = {'type': 'fixture', 'fixture_type': 'si_shed', 'x': 300, 'y': 100, 'w': 120, 'h': 144, 'rotation': 0}
    from code_checks_irc import first_floor_above_grade_in
    from estimator import EstimatorSettings as _ES
    _cz = -first_floor_above_grade_in(_ES(foundation_type='footer_block'))
    for kind, gz in (('crawl', _cz), ('slab', -6.15), ('piers', -36.0)):
        its = [dict(i) for i in _house_items()] + [dict(shed)]
        faces = viewer3d.build_model(its, foundation=kind, include_roof=False, rich=True)
        furn = [f for f in faces if f['m'] == 'furniture']
        assert furn and min(v[2] for f in furn for v in f['v']) == pytest.approx(gz, abs=0.01), kind
    # a fixture inside the building keeps the floor-level base
    inside = {'type': 'fixture', 'fixture_type': 'si_shed', 'x': 60, 'y': 120, 'w': 60, 'h': 60, 'rotation': 0}
    its = [dict(i) for i in _house_items()] + [inside]
    faces = viewer3d.build_model(its, foundation='crawl', include_roof=False, rich=True)
    furn = [f for f in faces if f['m'] == 'furniture']
    assert min(v[2] for f in furn for v in f['v']) == pytest.approx(0.0, abs=0.01)


def test_shed_has_a_pitched_roof_and_boulder_is_not_a_puck():
    import fixture3d as F
    faces = []
    F.build_placed(faces, 'si_shed', 'Shed', 'Site & Landscape', 120, 144, 0, 0, 0, 1, 96.0)
    top = max(v[2] for f in faces for v in f['v'])
    assert top > 78 + 20                                     # ridge well above the eave: gabled
    faces = []
    F.build_placed(faces, 'si_boulder', 'Boulder', 'Site & Landscape', 36, 30, 0, 0, 0, 1, 96.0)
    assert len(faces) > 100 and len({round(v[2], 1) for f in faces for v in f['v']}) > 10
