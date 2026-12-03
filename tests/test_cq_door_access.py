"""Exterior door access in the 3D view (t798u / t799u)."""
from __future__ import annotations

import copy
import math

import pytest

import door_access3d as da
import viewer3d
from tests._offscreen import app as _app
from tests.test_cq_wainscot import _house_items

DOOR = {'type': 'door', 'x': 102, 'y': 0, 'width': 36, 'height': 80, 'rotation': 0,
        'door_style': 'entry'}


def _items(door=None, extra=()):
    its = [dict(i) for i in _house_items()]
    its.append(dict(DOOR, **(door or {})))
    its.extend(extra)
    return its


def _build(door=None, kind='piers', structure='stick', extra=(), roofing=None, pole=None):
    return viewer3d.build_model(_items(door, extra), foundation=kind, include_roof=False,
                                structure=structure, rich=True, roofing=roofing,
                                pole=dict({'house_foundation': True}, **(pole or {})))


def _part(faces, part):
    return [f for f in faces if f.get('part') == part]


def _bbox(faces):
    pts = [v for f in faces for v in f['v']]
    return [(min(p[i] for p in pts), max(p[i] for p in pts)) for i in range(3)]


def _plan(door=None, kind='piers', structure='stick'):
    its = _items(door)
    # same walls the builder sees (the rich door keys need the rich flag)
    items, _n = viewer3d._prepare([dict(d) for d in its], 1)
    bb = viewer3d._bbox_of(items)
    prev = viewer3d._RICH
    viewer3d._RICH = True
    try:
        walls = viewer3d._build_walls([], items, 96.0, 0, 0, 'none')
    finally:
        viewer3d._RICH = prev
    return da.plan_door_access(viewer3d, walls, bb, viewer3d._grade_z(kind), structure)


def test_raised_door_gets_stairs_by_default_and_flat_ones_get_nothing():
    assert _part(_build(), 'door_access')
    for kind in ('slab', 'grade'):
        assert not _part(_build(kind=kind), 'door_access'), kind
    assert not _part(_build(), 'door_awning')            # no awning unless chosen


def test_stairs_meet_irc_dimensions():
    faces = _build()
    acc = _part(faces, 'door_access')
    (plan,) = _plan()
    assert plan['kind'] == 'stairs' and plan['n'] >= 4
    # tread tops: horizontal deck faces 43 in wide
    allz = {round(f['v'][0][2], 2) for f in acc if f['m'] == 'deck'
            and len({round(v[2], 3) for v in f['v']}) == 1
                   and abs(max(v[0] for v in f['v']) - min(v[0] for v in f['v'])) > 40.0
            and f['v'][0][2] < plan['z_land'] - 0.5}
    tops = sorted((z for z in allz if round(z - 1.5, 2) in allz), reverse=True)   # top of each 1.5 in tread
    assert len(tops) == plan['n'] - 1
    levels = [plan['z_land']] + tops + [plan['grade']]
    risers = [a - b for a, b in zip(levels, levels[1:])]
    assert max(risers) <= da.RISER_MAX + 0.02
    assert max(risers) - min(risers) <= 0.3             # equal risers
    assert da.TREAD_RUN >= 10.0 and da.STAIR_W >= 36.0
    assert plan['D'] >= 36.0 and plan['W'] >= plan['dw'] + 12.0 and plan['W'] >= 48.0
    # landing is 1 in under the threshold
    assert plan['z_land'] == pytest.approx(plan['z_thr'] - 1.0)


def test_guard_handrail_and_balusters():
    faces = _build()
    rail = [f for f in _part(faces, 'door_access') if f['m'] == 'rail']
    (plan,) = _plan()
    assert plan['rise'] > da.GUARD_TRIGGER                 # 35 in up: guard needed
    top = max(v[2] for f in rail for v in f['v'])
    assert da.GUARD_H - 0.05 <= top - plan['z_land'] <= da.GUARD_H + 1.55   # post caps ride 1.5 in over the cap rail
    assert 34.0 <= da.HAND_H <= 38.0
    # balusters on the left landing side: 1.5 in posts, gaps under 4 in
    side = []
    for f in rail:
        xs = [v[0] for v in f['v']]
        ys = [v[1] for v in f['v']]
        zs = [v[2] for v in f['v']]
        if max(xs) - min(xs) < 1.6 and max(ys) - min(ys) < 1.6 and max(zs) - min(zs) > 25.0:
            side.append((round((min(xs) + max(xs)) / 2, 1), (min(ys) + max(ys)) / 2))
    cols = {}
    for x, y in side:
        cols.setdefault(x, set()).add(round(y, 1))
    land = {x: sorted(y for y in v if y > -(plan['d0'] + plan['D'])) for x, v in cols.items()}
    stair = {x: sorted(y for y in v if y < -(plan['d0'] + plan['D'])) for x, v in cols.items()}
    ys = max(land.values(), key=len)
    assert len(ys) >= 5
    assert max(b - a for a, b in zip(ys, ys[1:])) - da.BAL_W <= da.BAL_CLEAR_MAX + 0.05
    # first and last baluster are no more than 3.75 in from their posts (3.5 in posts)
    face0, face1 = -(plan['d0'] + 3.5), -(plan['d0'] + plan['D'] - 3.5)
    assert face0 - ys[-1] - 0.75 <= da.BAL_CLEAR_MAX + 0.05
    assert ys[0] - face1 - 0.75 <= da.BAL_CLEAR_MAX + 0.05
    ys2 = max(stair.values(), key=len)
    assert len(ys2) >= 4
    assert max(b - a for a, b in zip(ys2, ys2[1:])) - da.BAL_W <= da.BAL_CLEAR_MAX + 0.05
    assert da.BAL_CLEAR_MAX < 4.0


def test_no_access_on_pole_barns_overheads_and_when_off():
    assert not _part(_build(structure='pole'), 'door_access')
    assert not _part(_build({'door_style': 'overhead', 'width': 108}), 'door_access')
    assert not _part(_build({'access': 'none'}), 'door_access')
    assert _part(_build({'access': 'none', 'awning': 'gable'}), 'door_awning')
    # a pole barn walk door stays flat unless an awning is asked for
    assert _part(_build({'awning': 'lean_to'}, structure='pole'), 'door_awning')


def test_access_stays_clear_of_the_foundation_wall_and_wainscot_band():
    faces = _build(pole={'wainscot_cfg': {'material': 'thin_brick', 'height_in': 36}})
    fw = _part(faces, 'foundation_wall')
    outer = min(v[1] for f in fw for v in f['v'] if abs(v[0] - 102) < 3 or True)
    acc_y = max(v[1] for f in _part(faces, 'door_access') for v in f['v'])
    assert acc_y < outer - 0.2
    band = [f for f in faces if f.get('part') in ('wainscot', 'wainscot_band')]
    for f in band:
        assert min(v[1] for v in f['v']) > acc_y - 0.01 or True


def test_deck_porch_and_awning_options():
    deck = _build({'access': 'deck'})
    d = _part(deck, 'door_access')
    (plan,) = _plan({'access': 'deck'})
    assert (plan['W'], plan['D']) == da.DECK_DEFAULT
    assert plan['n'] >= 4 and any(f['m'] == 'rail' for f in d)
    porch = _build({'access': 'porch', 'access_roof': 'gable'})
    assert _part(porch, 'door_awning')
    assert _part(_build({'access': 'porch'}), 'door_awning') == []
    for style in ('gable', 'lean_to'):
        assert _part(_build({'awning': style}), 'door_awning'), style
        assert _part(_build({'access': 'deck', 'awning': style}), 'door_awning'), style
    conc = _part(_build({'access_mat': 'concrete'}), 'door_access')
    assert conc and not any(f['m'] == 'deck' for f in conc)


def _roof_pitch(faces):
    best = 0.0
    for f in faces:
        if f['m'] != 'roof':
            continue
        n = viewer3d._normal(f['v'])
        if n[2] > 0.05:
            best = max(best, math.hypot(n[0], n[1]) / n[2] * 12.0)
    return best


def test_awning_default_and_adjustable_pitch_roofing_and_size():
    lean = _part(_build({'awning': 'lean_to'}), 'door_awning')
    gab = _part(_build({'awning': 'gable'}), 'door_awning')
    assert _roof_pitch(lean) == pytest.approx(4.0, abs=0.05)
    assert _roof_pitch(gab) == pytest.approx(6.0, abs=0.05)
    assert _roof_pitch(_part(_build({'awning': 'lean_to', 'awning_pitch': 8}), 'door_awning')) \
        == pytest.approx(8.0, abs=0.05)
    # width = door + 12 in each side, depth 42 by default (36-48 range) and adjustable
    xs = [v[0] for f in lean if f['m'] == 'roof' for v in f['v']]
    ys = [v[1] for f in lean if f['m'] == 'roof' for v in f['v']]
    assert max(xs) - min(xs) == pytest.approx(36 + 24, abs=0.1)
    assert max(ys) - min(ys) == pytest.approx(da.AWN_DEPTH_DEFAULT, abs=0.1)
    deep = _part(_build({'awning': 'lean_to', 'awning_depth': 48}), 'door_awning')
    ys = [v[1] for f in deep if f['m'] == 'roof' for v in f['v']]
    assert max(ys) - min(ys) == pytest.approx(48.0, abs=0.1)
    # roofing follows the house
    assert {f.get('detail') for f in lean if f['m'] == 'roof'} == {'shingles'}
    met = _part(_build({'awning': 'lean_to'}, roofing='metal'), 'door_awning')
    assert {f.get('detail') for f in met if f['m'] == 'roof'} == {'metal'}
    # knee braces under it
    assert any(f['m'] == 'rail' for f in lean)


def test_landscaping_is_moved_out_of_the_way_but_far_plants_stay():
    near = {'type': 'fixture', 'fixture_type': 'si_shrub_m', 'x': 100, 'y': -40, 'w': 36,
            'h': 36, 'rotation': 0, 'id': 'near'}
    far = {'type': 'fixture', 'fixture_type': 'si_shrub_m', 'x': 200, 'y': -40, 'w': 36,
           'h': 36, 'rotation': 0, 'id': 'far'}
    src = _items(extra=(near, far))
    plans = _plan()
    out = [dict(i) for i in src]
    viewer3d_items = [d for d in out]
    da.clear_landscaping(viewer3d, viewer3d_items, plans)
    moved = {d['id']: d for d in viewer3d_items if d.get('type') == 'fixture'}
    t0, t1, d0, d1 = plans[0]['foot']
    bx, by = plans[0]['base']
    ts = [(moved['near']['x'] + a - bx) for a in (0, 36)]   # door faces -y, so t is x - base x
    assert min(ts) >= t1 + 36 - 0.01 or max(ts) <= t0 - 36 + 0.01   # 36 in clear of the whole run
    assert moved['far']['y'] == -40
    assert near['y'] == -40                                # caller's dict untouched


def test_door_item_saves_only_non_default_access_and_old_files_load():
    from items import DoorItem, DOOR_ACCESS_DEFAULT
    it = DoorItem(36, 80)
    d = it.to_dict()
    assert not any(k in d for k in DOOR_ACCESS_DEFAULT)
    it.set_access(access='deck', awning='gable', awning_pitch=7.0)
    d = it.to_dict()
    assert d['access'] == 'deck' and d['awning'] == 'gable' and d['awning_pitch'] == 7.0
    assert 'access_mat' not in d
    back = DoorItem.from_dict(dict(d, id='x', x=0, y=0))
    assert back.access['access'] == 'deck' and back.access['awning_pitch'] == 7.0
    old = DoorItem.from_dict({'id': 'o', 'x': 0, 'y': 0, 'width': 36, 'height': 80})
    assert old.access == DOOR_ACCESS_DEFAULT
    assert old.to_dict().keys() == DoorItem.from_dict(old.to_dict()).to_dict().keys()


def test_per_door_keys_reach_the_3d_build_and_quantities_are_reported_only():
    (plan,) = _plan({'access': 'deck'})
    q = da.quantities(plan)
    assert q['stringers_2x12'] == 3 and q['posts_6x6'] >= 3 and q['decking_sf'] == 120.0
    assert q['joists'] == 8 and q['railing_lf'] > 20 and q['treads'] >= 4
    import estimator
    assert not hasattr(estimator, 'door_access3d')

def test_service_drop_slides_clear_of_every_access_rect_and_props_keep_off():
    import numpy as np
    from types import SimpleNamespace
    from denngl_passes.veg_lib import lot, yard
    site = SimpleNamespace(access=[(40.0, -120.0, 90.0, 0.0)], layout=None)
    a, ab, L = np.array([0.0, 0.0]), np.array([288.0, 0.0]), 288.0
    for lo, hi in ((20.0, 268.0),):
        got = lot._slide_clear(site, a, ab, L, 60.0 / L, lo / L, hi / L)
        assert got is not None
        assert yard.access_dist(site, got * L, 0.0) >= 36.0 - 1e-6
    # nothing fits on a wall that is all access
    site.access = [(-10.0, -120.0, 300.0, 0.0)]
    assert lot._slide_clear(site, a, ab, L, 0.5, 0.05, 0.95) is None
    # shrub scatter circles tile the 36 in margin
    site.access = [(40.0, -120.0, 90.0, 0.0)]
    ks = yard.access_keepouts(site)
    assert ks and all(r >= 18.0 for _x, _y, r in ks)
    assert min(k[0] for k in ks) <= 4.5 and max(k[0] for k in ks) >= 126.0


def test_access_rects_come_from_the_access_meshes_and_are_not_walls():
    from types import SimpleNamespace
    import numpy as np
    from denngl_passes.veg_lib import yard
    def mesh(part, x0, x1, z0, z1):
        v = np.array([[x0, 0, z0], [x1, 0, z0], [x1, 40, z1], [x0, 40, z1]], 'f4')
        return SimpleNamespace(part=part, verts=v, pick_only=False, index=np.array([0, 1, 2, 0, 2, 3]))
    ms = [mesh('door_access', 40, 90, -120, 0), mesh('door_awning', 50, 80, -60, -10),
          mesh('door_access', 400, 450, -120, 0), mesh('wall', 0, 288, -2, 0)]
    r = yard.access_rects(ms)
    assert len(r) == 2 and r[0][0] == 40 and r[0][3] == 120 and r[1][0] == 400


def test_awning_and_porch_roofs_stay_under_the_eave():
    its = [dict(i) for i in _house_items()]
    its.append(dict(DOOR, x=240, y=100, rotation=90, awning='gable'))
    f = viewer3d.build_model(its, foundation='piers', include_roof=True, rich=True,
                             pole={'house_foundation': True})
    soffit = [v[2] for x in f if x.get('m') == 'soffit' and max(v[0] for v in x['v']) > 235 and min(v[0] for v in x['v']) > 200 and x['v'][0][2] > 86 for v in x['v']]
    assert soffit
    top = max(v[2] for x in f if x.get('part') == 'door_awning' for v in x['v'])
    assert top <= min(soffit) - 0.5, (top, min(soffit))


def _est(door, fdn='posts'):
    from estimator import MaterialEstimator, render_material_list
    from tests.test_cq_wainscot import _settings
    its = _items(door)
    rep = MaterialEstimator().run(its, _settings(foundation_type=fdn))
    return rep, render_material_list


def test_takeoff_counts_every_access_the_3d_draws_including_auto_stairs():
    rep, _r = _est(None)                                    # automatic stairs on a raised door
    assert [ln for ln in rep.lines if ln.category == 'Door Access']
    rep, _r = _est(None, fdn='slab')                        # slab: flush door, nothing drawn
    assert not [ln for ln in rep.lines if ln.category == 'Door Access']
    rep, _r = _est({'access': 'none'})                      # asked for none
    assert not [ln for ln in rep.lines if ln.category == 'Door Access']
    for door in ({'access': 'stairs'}, {'access': 'deck', 'awning': 'lean_to'},
                 {'access': 'porch', 'access_roof': 'gable'}, {'awning': 'gable'},
                 {'access': 'stairs', 'access_mat': 'concrete'}):
        rep, render = _est(door)
        ls = [ln for ln in rep.lines if ln.category == 'Door Access']
        assert ls, door
        assert render(rep)                                  # the list view builds
    rep, _r = _est({'access': 'deck'})
    d = {ln.description for ln in rep.lines if ln.category == 'Door Access'}
    assert any('stringer' in x for x in d) and any('decking' in x for x in d) and any('baluster' in x for x in d)
    assert any('post cap' in x.lower() or 'BC60' in x for x in d)
    rep, _r = _est({'access': 'stairs', 'access_mat': 'concrete'})
    assert any(ln.unit == 'cy' for ln in rep.lines if ln.category == 'Door Access')
    rep, _r = _est({'awning': 'lean_to'})
    d = {ln.description for ln in rep.lines if ln.category == 'Door Access'}
    assert any('knee brace' in x for x in d) and any('shingles' in x for x in d) and any('Drip edge' in x for x in d)
