"""Home-part fixtures drawn far from the house still build in 3D (t806u); house gable ends are not pole-barn trim."""
from __future__ import annotations

import viewer3d
from tests.test_cq_wainscot import _house_items


def _fx(t, x, y, w=96, h=36):
    return {'type': 'fixture', 'fixture_type': t, 'x': x, 'y': y, 'w': w, 'h': h, 'rotation': 0}


def _build(extra):
    its = [dict(i) for i in _house_items()] + [dict(e) for e in extra]
    return viewer3d.build_model(its, foundation='piers', include_roof=False, rich=True)


def _count(faces, uid_key):
    return sum(1 for f in faces if f.get('m') in uid_key)


def test_far_home_parts_are_built():
    base = len(_build([]))
    for t in ('si_hedge', 'si_shrub_m', 'si_fence', 'si_deck_site'):
        near = len(_build([_fx(t, 100, 300)]))
        far = len(_build([_fx(t, 100, 1200)]))
        assert near > base, t
        assert far > base, t


def test_far_extras_still_need_a_building_nearby():
    base = len(_build([]))
    assert len(_build([_fx('si_shed', 100, 1200, 96, 96)])) == base
    assert len(_build([_fx('si_dumpster', 100, 1200, 96, 96)])) == base


def _gable_faces(faces):
    return [f for f in faces if f['m'] == 'gable']


def test_house_gable_is_flush_with_wall_and_has_frieze():
    faces = viewer3d.build_model([dict(i) for i in _house_items()], foundation='piers',
                                 include_roof=True, rich=True)
    walls = [f for f in faces if f['m'] == 'wall_ext']
    gab = _gable_faces(faces)
    assert gab
    ys = lambda f: {round(v[1], 1) for v in f['v']}
    xs = lambda f: {round(v[0], 1) for v in f['v']}
    wall_planes = {round(v[1], 1) for f in walls for v in f['v']} | {round(v[0], 1) for f in walls for v in f['v']}
    for g in gab:
        plane = (ys(g) | xs(g)) & wall_planes
        assert plane, 'gable triangle sits on an exterior wall face, not the centerline'
    frieze = [f for f in faces if f['m'] == 'fascia' and 2.0 <= max(v[2] for v in f['v']) - min(v[2] for v in f['v']) <= 12.0]
    assert frieze


def test_pole_barn_gable_unchanged():
    items = [dict(i) for i in _house_items()]
    a = viewer3d.build_model(items, foundation='piers', include_roof=True, rich=True, structure='pole')
    g = [f for f in a if f['m'] == 'gable']
    assert g
    # no house frieze strips (3.5 in tall, 0.3 proud) on a pole barn
    assert not [f for f in a if f['m'] == 'fascia'
                and abs((max(v[2] for v in f['v']) - min(v[2] for v in f['v'])) - 3.5) < 1e-6]
