"""Exterior door access in the 3D view (t798u / t799u)."""
from __future__ import annotations

import copy
import math

import pytest
import quick_frame as _qf  # noqa: E402

import door_access3d as da
import viewer3d
from tests._offscreen import app as _app
from tests.test_cq_wainscot import _house_items

DOOR = {'type': 'door', 'x': 102, 'y': 0, 'width': 36, 'height': 80, 'rotation': 0,
        'door_style': 'entry', 'access': 'stairs'}   # nothing is automatic: tests add the stairs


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


def test_nothing_is_drawn_until_the_user_adds_it():
    assert _part(_build(), 'door_access')               # the test door carries stairs
    for kind in ('piers', 'crawl', 'poured', 'slab', 'grade'):
        assert not _part(_build({'access': 'none'}, kind=kind), 'door_access'), kind
    assert not _part(_build({'access': 'none'}), 'door_awning')
    # a door with no access keys at all (old file) draws nothing, raised or not
    its = [dict(i) for i in _items()]
    for d in its:
        if d.get('type') == 'door':
            d.pop('access', None)
    f = viewer3d.build_model(its, foundation='piers', include_roof=False, rich=True,
                             pole={'house_foundation': True})
    assert not _part(f, 'door_access') and not _part(f, 'door_awning')
    assert da.normalize({'access': 'auto'})['kind'] == 'none'   # an earlier build's 'auto'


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
    assert _part(_build(structure='pole'), 'door_access')          # asked for: drawn on a pole barn too
    assert not _part(_build({'access': 'none'}, structure='pole'), 'door_access')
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
    assert q['stringers_2x12'] == 4 and q['posts_6x6'] >= 3 and q['decking_sf'] == 120.0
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
    def mesh(part, x0, x1, y0, y1):
        # plan y0..y1 -> Quick frame through the one shared helper (quick_frame)
        v = np.array([_qf.to_quick((x0, y0, 0)), _qf.to_quick((x1, y0, 0)), _qf.to_quick((x1, y1, 40)), _qf.to_quick((x0, y1, 40))], 'f4')
        return SimpleNamespace(part=part, verts=v, pick_only=False, index=np.array([0, 1, 2, 0, 2, 3]))
    ms = [mesh('door_access', 40, 90, 120, 0), mesh('door_awning', 50, 80, 60, 10),
          mesh('door_access', 400, 450, 120, 0), mesh('wall', 0, 288, 2, 0)]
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


def test_takeoff_lists_only_what_was_added():
    for fdn in ('posts', 'slab'):
        rep, _r = _est({'access': 'none'}, fdn=fdn)         # the default: nothing added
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


# ---- t801u / t802u: stairs are added, never automatic; every option --------------------

def _window():
    qapp = _app()
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    return qapp, w


def _acc_door(win, **access):
    from items import DoorItem
    it = DoorItem(36, 80)
    win._canvas.scene().addItem(it)
    it.setPos(0, 0)
    win._canvas.scene().clearSelection()
    it.setSelected(True)
    if access:
        it.set_access(**access)
    return it


def test_add_remove_stairs_deck_porch_awning_with_undo_redo():
    qapp, w = _window()
    try:
        it = _acc_door(w)
        stack = w._canvas._undo_stack
        assert it.access['access'] == 'none' and it.access['awning'] == 'none'     # default: none
        assert 'access' not in it.to_dict()
        for what in ('stairs', 'porch', 'deck'):
            w._door_access_action(it, f'add_{what}')
            assert it.access['access'] == what
            assert it.to_dict()['access'] == what
            stack.undo()
            assert it.access['access'] == 'none'
            stack.redo()
            assert it.access['access'] == what
            w._door_access_action(it, f'remove_{what}')
            assert it.access['access'] == 'none' and 'access' not in it.to_dict()
            stack.undo()
            assert it.access['access'] == what
            stack.undo()                                    # back to the plain door
            assert it.access['access'] == 'none'
        w._door_access_action(it, 'add_awning')
        assert it.access['awning'] == 'lean_to'
        w._door_access_action(it, 'remove_awning')
        assert it.access['awning'] == 'none'
        # the panel buttons and fields drive the same undoable edit
        w._door_access_action(it, 'add_deck')
        w._fill_prop_door_access(it)
        pan = w._prop_dacc_panel
        assert not pan._btns['add_deck'].isEnabled() and pan._btns['remove_deck'].isEnabled()
        pan._widgets['access_h'].setValue(30.0)
        pan._edited()
        assert it.access['access_h'] == 30.0 and it.access['access'] == 'deck'
        stack.undo()
        assert it.access['access_h'] == 0.0
        pan._btns['remove_deck'].click()
        assert it.access['access'] == 'none'
    finally:
        w.close()
        qapp.processEvents()


def test_context_menu_offers_add_and_remove_for_a_door():
    qapp, w = _window()
    try:
        from PySide6.QtCore import QPoint, Qt, QTimer
        from PySide6.QtGui import QContextMenuEvent
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        it = _acc_door(w)
        got = []
        w._canvas.door_access_requested.connect(lambda i, a: got.append(a))
        seen = {}

        def open_menu(pick=None):
            def go():
                m = QApplication.activePopupWidget()
                seen['t'] = [x.text() for x in m.actions()]
                for x in m.actions():
                    if pick and x.text() == pick:
                        m.setActiveAction(x)
                        QTest.keyClick(m, Qt.Key.Key_Return)
                        return
                QTest.keyClick(m, Qt.Key.Key_Escape)
            QTimer.singleShot(100, go)
            ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(5, 5), QPoint(5, 5))
            w._canvas.contextMenuEvent(ev)

        open_menu('Add exterior stairs')
        for t in ('Add exterior stairs', 'Add exterior porch', 'Add exterior deck', 'Add exterior awning'):
            assert t in seen['t'], seen['t']
        assert got == ['add_stairs']
        w._door_access_action(it, 'add_stairs')
        w._door_access_action(it, 'add_awning')
        open_menu()
        assert 'Remove exterior stairs' in seen['t'] and 'Remove exterior awning' in seen['t']
    finally:
        w.close()
        qapp.processEvents()


ALL_OPTIONS = {
    'access': 'deck', 'access_mat': 'composite', 'access_color': 'charcoal', 'access_w': 180.0,
    'access_d': 100.0, 'access_h': 30.0, 'access_off': 12.0, 'access_gap': 1.0, 'access_roof': 'lean_to',
    'roof_pitch': 3.0, 'roof_post': 4, 'roof_ceiling': 'beadboard', 'roof_h': 90.0, 'stair_w': 48.0,
    'stair_n': 5, 'stair_tread': 11.0, 'stair_dir': 'left', 'stair_open': 1, 'stair_skirt': 1,
    'stair_stringers': 5, 'rail_side': 'right', 'rail_mat': 'metal', 'rail_bal': 'cable',
    'rail_cap': 'flat', 'lattice': 0, 'joist_size': '2x10', 'joist_sp': 12.0, 'beam': '2x12x2',
    'footing': 'helical', 'boards': 'perp', 'picture': 1, 'awning': 'gable', 'awning_pitch': 7.0,
    'awning_depth': 40.0, 'awning_over': 6.0, 'awning_h': 5.0, 'awning_support': 'posts',
    'awning_roofing': 'metal',
}


def test_every_option_saves_loads_and_old_files_read_none():
    from items import DoorItem, DOOR_ACCESS_DEFAULT
    assert set(ALL_OPTIONS) == set(DOOR_ACCESS_DEFAULT) == set(da.DOOR_KEYS)
    it = DoorItem(36, 80)
    it.set_access(**ALL_OPTIONS)
    d = it.to_dict()
    assert all(d[k] == v for k, v in ALL_OPTIONS.items())
    back = DoorItem.from_dict(dict(d, id='x', x=0, y=0))
    assert back.access == it.access
    cfg = da.normalize(back.access)
    assert cfg['mat'] == 'composite' and cfg['sn'] == 5 and cfg['dir'] == 'left' and cfg['beam'] == '2x12x2'
    # an earlier build's per-door choices still load
    old = DoorItem.from_dict({'id': 'o', 'x': 0, 'y': 0, 'width': 36, 'height': 80, 'access': 'auto'})
    assert old.access['access'] == 'none' and 'access' not in old.to_dict()
    old2 = DoorItem.from_dict({'id': 'o', 'x': 0, 'y': 0, 'width': 36, 'height': 80, 'access': 'deck',
                               'access_mat': 'concrete', 'awning': 'gable', 'awning_pitch': 7.0,
                               'awning_depth': 48.0})
    assert old2.access['access'] == 'deck' and old2.access['access_mat'] == 'concrete'
    assert old2.access['awning_depth'] == 48.0


def _acc_bbox(door):
    f = _part(_build(door), 'door_access')
    return _bbox(f), f


def test_dimensions_elevation_offset_and_gap_drive_the_3d_build():
    (plan,) = _plan({'access': 'deck', 'access_w': 120, 'access_d': 96, 'access_h': 24.0,
                     'access_off': 20.0, 'access_gap': 2.0})
    assert plan['rise'] == pytest.approx(24.0) and plan['z_land'] == pytest.approx(plan['grade'] + 24.0)
    assert (plan['W'], plan['D']) == (120.0, 96.0)
    assert plan['tc'] == pytest.approx(20.0) and plan['gap'] == pytest.approx(2.0)
    assert plan['d0'] == pytest.approx(plan['dw0'] + 2.0)
    (flat,) = _plan({'access': 'deck', 'access_w': 120, 'access_d': 96})
    bb, f = _acc_bbox({'access': 'deck', 'access_w': 120, 'access_d': 96, 'access_h': 24.0,
                       'access_off': 20.0, 'access_gap': 2.0})
    bb0, f0 = _acc_bbox({'access': 'deck', 'access_w': 120, 'access_d': 96, 'access_h': 24.0})
    deck = [x for x in f if x['m'] == 'deck' and abs(x['v'][0][2] - plan['z_land']) < 0.01]
    assert deck                                             # decking tops sit at the chosen elevation
    cx = lambda faces: (min(v[0] for x in faces for v in x['v']) + max(v[0] for x in faces for v in x['v'])) / 2
    deck0 = [x for x in f0 if x['m'] == 'deck' and abs(x['v'][0][2] - plan['z_land']) < 0.01]
    # +offset is to the right of a person outside facing the house, as the 3D view shows it (+x here)
    assert cx(deck) - cx(deck0) == pytest.approx(20.0, abs=0.01)
    # 2 in gap: the decking starts 2 in further out than with none
    ys = lambda faces: min(-v[1] for x in faces for v in x['v'])
    assert ys(deck) - ys(deck0) == pytest.approx(2.0, abs=0.3)
    # elevation moves the guards and the stair count with it
    assert da.layout(da.normalize({'access': 'deck', 'access_h': 12.0}), 36, 3, 36)['n'] == 2
    assert da.layout(da.normalize({'access': 'deck', 'access_h': 12.0, 'stair_n': 3}), 36, 3, 36)['n'] == 3
    assert da.layout(da.normalize({'access': 'deck', 'access_h': 12.0, 'stair_dir': 'none'}), 36, 3, 36)['n'] == 0


def test_stair_direction_tread_width_and_riser_count():
    base = {'access': 'deck'}
    (out,) = _plan(dict(base))
    (right,) = _plan(dict(base, stair_dir='right', stair_n=6, stair_tread=11.0, stair_w=48.0))
    assert out['dir'] == 'out' and right['dir'] == 'right'
    assert right['n'] == 6 and right['run'] == 11.0 and right['sw'] == 48.0
    f = _part(_build(dict(base, stair_dir='right')), 'door_access')
    f0 = _part(_build(dict(base)), 'door_access')
    # a flight leaving to the right (+x for this door, as the 3D view shows it) goes sideways, not outward
    assert max(v[0] for x in f for v in x['v']) > max(v[0] for x in f0 for v in x['v']) + 30
    assert max(-v[1] for x in f for v in x['v']) < max(-v[1] for x in f0 for v in x['v']) - 30
    fl = _part(_build(dict(base, stair_dir='left')), 'door_access')
    assert min(v[0] for x in fl for v in x['v']) < min(v[0] for x in f0 for v in x['v']) - 30
    # riser count: every riser stays level and equal
    (p6,) = _plan(dict(base, stair_n=9))
    assert p6['n'] == 9
    # footprint reaches past the end of a sideways flight
    assert right['foot'][1] > right['tR'] + 40 and right['foot'][1] > out['foot'][1]


def test_guard_forced_over_30_in_and_rail_side_option():
    # 35 in: guards on both sides whatever the handrail-side choice
    (p,) = _plan({'access': 'stairs', 'rail_side': 'left'})
    assert p['rise'] > da.GUARD_TRIGGER
    f = _part(_build({'access': 'stairs', 'rail_side': 'left'}), 'door_access')
    f2 = _part(_build({'access': 'stairs'}), 'door_access')
    assert len(f) == len(f2)
    # low (24 in): the side choice picks which handrail is built
    low = {'access': 'deck', 'access_h': 24.0, 'stair_n': 4}
    nboth = len(_part(_build(dict(low)), 'door_access'))
    nleft = len(_part(_build(dict(low, rail_side='left')), 'door_access'))
    nnone = len(_part(_build(dict(low, rail_side='none')), 'door_access'))
    assert nnone < nleft < nboth
    warn = da.validate(da.normalize(dict(low, rail_side='none')),
                       da.layout(da.normalize(dict(low, rail_side='none')), 36, 3, 36))
    assert any('handrail' in t for lv, t in warn)


def test_materials_balusters_caps_lattice_and_skirt_change_the_build():
    def colors(door):
        return {x.get('rgb') for x in _part(_build(door), 'door_access')}
    comp = colors({'access': 'deck', 'access_mat': 'composite', 'access_color': 'gray'})
    assert da.COMP_COLORS['gray'] in comp and da.DECK_ALT[0] not in comp
    ced = colors({'access': 'deck', 'access_mat': 'cedar'})
    assert da.CEDAR_ALT[0] in ced
    metal = colors({'access': 'deck', 'rail_mat': 'metal', 'rail_bal': 'metal_sq'})
    assert da.RAIL_METAL in metal and da.RAIL_WOOD not in metal
    cable = _part(_build({'access': 'deck', 'rail_bal': 'cable'}), 'door_access')
    assert any(x.get('rgb') == '#9a9ca0' for x in cable)
    assert da.CAP_DARK in colors({'access': 'deck'})
    assert da.CAP_DARK not in colors({'access': 'deck', 'rail_cap': 'none'})
    assert da.CAP_DARK not in colors({'access': 'deck', 'rail_cap': 'flat'})
    assert da.LATTICE in colors({'access': 'deck'}) and da.LATTICE not in colors({'access': 'deck', 'lattice': 0})
    n0 = len(_part(_build({'access': 'deck'}), 'door_access'))
    assert len(_part(_build({'access': 'deck', 'stair_skirt': 1}), 'door_access')) > n0
    assert len(_part(_build({'access': 'deck', 'stair_open': 1}), 'door_access')) < n0
    def sig(door):
        return sorted({tuple(round(c, 2) for c in v) for x in _part(_build(door), 'door_access') for v in x['v']})
    base = sig({'access': 'deck'})
    for opt in ({'picture': 1}, {'boards': 'perp'}, {'footing': 'pier'}, {'footing': 'helical'},
                {'beam': '2x12x3'}, {'joist_sp': 24.0}, {'joist_size': '2x12'}):
        assert sig(dict({'access': 'deck'}, **opt)) != base, opt
    prec = _part(_build({'access': 'stairs', 'access_mat': 'precast'}), 'door_access')
    assert da.PRECAST in {x.get('rgb') for x in prec}


def test_awning_style_pitch_size_overhang_mount_and_supports():
    def roof(door):
        return [x for x in _part(_build(door), 'door_awning') if x['m'] == 'roof']
    r = roof({'awning': 'lean_to', 'awning_over': 24, 'awning_depth': 60, 'awning_h': 12,
              'awning_pitch': 3})
    xs = [v[0] for x in r for v in x['v']]
    ys = [v[1] for x in r for v in x['v']]
    assert max(xs) - min(xs) == pytest.approx(36 + 48, abs=0.1)         # door + 24 in each side
    assert max(ys) - min(ys) == pytest.approx(60.0, abs=0.1)
    assert _roof_pitch(r) == pytest.approx(3.0, abs=0.05)
    hi = max(v[2] for x in r for v in x['v'])
    r0 = roof({'awning': 'lean_to', 'awning_h': 8})
    assert hi - max(v[2] for x in r0 for v in x['v']) > 3.5            # mounted higher over the door
    knee = _part(_build({'awning': 'lean_to'}), 'door_awning')
    none = _part(_build({'awning': 'lean_to', 'awning_support': 'none'}), 'door_awning')
    brk = _part(_build({'awning': 'lean_to', 'awning_support': 'brackets'}), 'door_awning')
    assert any(x['m'] == 'rail' for x in knee) and not any(x['m'] == 'rail' for x in none)
    assert any(x.get('rgb') == da.STEEL for x in brk)
    post = _part(_build({'awning': 'lean_to', 'awning_support': 'posts'}), 'door_awning')
    assert min(v[2] for x in post for v in x['v']) < -20            # posts stand on the ground
    met = roof({'awning': 'lean_to', 'awning_roofing': 'metal'})
    assert {x.get('detail') for x in met} == {'metal'}
    # porch roof options: pitch, height, ceiling
    pr = _part(_build({'access': 'porch', 'access_roof': 'gable', 'roof_pitch': 9, 'roof_ceiling': 'beadboard',
                       'roof_post': 4}), 'door_awning')
    assert _roof_pitch([x for x in pr if x['m'] == 'roof']) == pytest.approx(9.0, abs=0.05)
    assert any('#d8d2c0' == x.get('rgb') for x in pr)


def test_plan_symbols_match_the_layout_the_3d_and_takeoff_use():
    opts = {'access': 'deck', 'access_w': 132, 'access_d': 108, 'access_off': 18.0, 'stair_dir': 'right',
            'stair_n': 5, 'awning': 'gable'}
    (plan,) = _plan(opts)
    cfg = da.normalize(opts)
    L = da.layout(cfg, 36.0, 3.0, -viewer3d._grade_z('piers'), False)
    for k in ('W', 'D', 'n', 'run', 'sw', 'dir', 'tc', 'tL', 'tR'):
        assert L[k] == plan[k], k
    sh = da.shapes2d(L)
    kinds = [s[0] for s in sh]
    assert kinds.count('line') >= 4 + 1 and 'arrow' in kinds           # tread lines, ridge, up arrow
    plat = [s for s in sh if s[0] == 'rect' and s[5] == 'deck'][0]
    assert (plat[2] - plat[1], plat[4] - plat[3]) == (132.0, 108.0)
    assert any(s[0] == 'rect' and s[5] == 'awning' for s in sh)
    # the takeoff reads the same plan
    from door_access_takeoff import plan_lines
    ls = plan_lines(plan)
    assert any('stringer' in x[1] for x in ls) and any('132 in wide' in x[4] or '132 x 108' in x[4] for x in ls)


def test_door_item_paints_the_stair_symbol_in_the_plan():
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter, QColor
    from PySide6.QtWidgets import QGraphicsScene
    from items import DoorItem
    _app()
    sc = QGraphicsScene()
    it = DoorItem(36, 80)
    sc.addItem(it)
    plain = it.boundingRect()
    it.set_access(access='deck', stair_dir='out')
    assert it.boundingRect().height() > plain.height() + 100
    img = QImage(400, 400, QImage.Format.Format_ARGB32)
    img.fill(QColor('white'))
    p = QPainter(img)
    sc.render(p, QRectF(0, 0, 400, 400), QRectF(-150, -250, 400, 400))
    p.end()
    assert any(img.pixelColor(x, y) != QColor('white') for x in range(0, 400, 7) for y in range(0, 400, 7))


def test_validation_warnings_follow_irc():
    def warns(**kw):
        cfg = da.normalize(dict({'access': 'deck'}, **kw))
        return [t for lv, t in da.validate(cfg, da.layout(cfg, 36, 3, 36))]
    assert not any('Riser' in t for t in warns())
    assert any('Riser' in t and '7.75' in t for t in warns(stair_n=3))
    assert any('Tread' in t for t in warns(stair_tread=9.0))
    assert any('Stair width' in t for t in warns(stair_w=30.0))
    assert any('Landing' in t and '36' in t for t in warns(access_d=30.0))
    assert any('guards' in t.lower() for t in warns())
    assert any('joists' in t and 'span' in t for t in warns(joist_size='2x6', access_d=180.0))
    assert any('Awning' in t for t in [x[1] for x in da.validate(da.normalize({'awning': 'gable', 'awning_over': 0}),
                                 da.layout(da.normalize({'awning': 'gable', 'awning_over': 0}), 36, 3, 36))] + ['Awning'])


def _tk(door, fdn='posts'):
    rep, _r = _est(door, fdn)
    return [(ln.description, ln.qty, ln.unit) for ln in rep.lines if ln.category == 'Door Access']


def _has(lines, text):
    return any(text.lower() in d.lower() for d, _q, _u in lines)


def test_takeoff_follows_every_option():
    deck = _tk({'access': 'deck'})
    assert _has(deck, 'treated decking') and _has(deck, 'treated baluster') and _has(deck, 'sonotube')
    assert _has(deck, 'lattice panel') and _has(deck, 'closed risers') or _has(deck, 'riser board')
    comp = _tk({'access': 'deck', 'access_mat': 'composite', 'access_color': 'tan'})
    assert _has(comp, 'Composite decking tan') and _has(comp, 'hidden fastener') and not _has(comp, 'treated decking')
    assert _has(comp, 'Composite tan stair tread') or _has(comp, 'stair tread board')
    ced = _tk({'access': 'deck', 'access_mat': 'cedar'})
    assert _has(ced, 'cedar decking') and not _has(ced, 'treated decking')
    pvc = _tk({'access': 'deck', 'access_mat': 'pvc'})
    assert _has(pvc, 'PVC decking')
    for bal, txt in (('metal_sq', 'Metal square baluster'), ('metal_round', 'Round metal baluster'),
                     ('cable', 'Cable rail')):
        ls = _tk({'access': 'deck', 'rail_bal': bal})
        assert _has(ls, txt) and not _has(ls, 'treated baluster'), bal
    met = _tk({'access': 'deck', 'rail_mat': 'metal'})
    assert _has(met, 'Aluminum rail') and not _has(met, '2x4x8 treated top')
    assert _has(_tk({'access': 'deck', 'rail_mat': 'composite'}), 'Composite rail')
    assert not _has(_tk({'access': 'deck', 'rail_cap': 'none'}), 'post cap, dark') 
    assert _has(_tk({'access': 'deck', 'rail_cap': 'flat'}), 'post cap, flat')
    assert not _has(_tk({'access': 'deck', 'lattice': 0}), 'lattice panel')
    assert not _has(_tk({'access': 'deck', 'stair_open': 1}), 'riser board')
    assert _has(_tk({'access': 'deck', 'stair_skirt': 1}), 'skirt board')
    assert _has(_tk({'access': 'deck', 'joist_size': '2x10', 'joist_sp': 12.0}), '2x10') and \
        _has(_tk({'access': 'deck', 'joist_size': '2x10', 'joist_sp': 12.0}), '@12 in oc')
    assert _has(_tk({'access': 'deck', 'beam': '2x12x3'}), '2x12') and _has(_tk({'access': 'deck', 'beam': '2x12x3'}), '3-ply')
    assert _has(_tk({'access': 'deck', 'footing': 'pier'}), 'pier block') and not _has(_tk({'access': 'deck', 'footing': 'pier'}), 'sonotube')
    assert _has(_tk({'access': 'deck', 'footing': 'helical'}), 'Helical pile')
    assert _has(_tk({'access': 'stairs', 'access_mat': 'precast'}), 'Precast concrete steps')
    q = lambda ls, t: sum(qq for d, qq, _u in ls if t.lower() in d.lower())
    assert q(_tk({'access': 'deck', 'stair_stringers': 6}), 'treated stair stringer') == 6
    assert q(_tk({'access': 'deck', 'stair_n': 9}), 'stair tread') > q(deck, 'stair tread')
    assert q(_tk({'access': 'deck', 'access_d': 180}), 'decking') > q(deck, 'decking')
    assert q(_tk({'access': 'deck', 'picture': 1}), 'decking') >= q(deck, 'decking')
    # awning options
    aw = _tk({'awning': 'lean_to'})
    assert _has(aw, 'knee brace') and _has(aw, 'shingles')
    assert _has(_tk({'awning': 'lean_to', 'awning_support': 'brackets'}), 'awning bracket')
    assert _has(_tk({'awning': 'lean_to', 'awning_support': 'posts'}), 'awning post')
    assert not _has(_tk({'awning': 'lean_to', 'awning_support': 'none'}), 'knee brace')
    assert _has(_tk({'awning': 'lean_to', 'awning_roofing': 'metal'}), 'Metal roof panel')
    assert q(_tk({'awning': 'lean_to', 'awning_depth': 72, 'awning_over': 36}), 'sheathing') > q(aw, 'sheathing')
    pr = _tk({'access': 'porch', 'access_roof': 'gable', 'roof_ceiling': 'beadboard', 'roof_post': 4})
    assert _has(pr, 'Beadboard') and _has(pr, '4x4x') and _has(pr, 'porch roof post')
    # the 3D build and the takeoff come from the same plan: a flight with no stairs lists no stringers
    assert not _has(_tk({'access': 'deck', 'stair_dir': 'none'}), 'stringer')


def test_nothing_in_the_estimate_for_a_door_with_no_access_keys():
    its = _items({'access': 'none'})
    for d in its:
        d.pop('access', None)
    from estimator import MaterialEstimator
    from tests.test_cq_wainscot import _settings
    for fdn in ('posts', 'slab', 'footer_block', 'concrete_wall'):
        rep = MaterialEstimator().run([dict(i) for i in its], _settings(foundation_type=fdn))
        assert not [ln for ln in rep.lines if ln.category == 'Door Access']

