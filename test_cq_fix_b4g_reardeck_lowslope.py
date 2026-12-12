# -*- coding: utf-8 -*-
"""B4g (owner 7:10 PM CT, Dec 6, 2026): typed Rear Deck on walls-only files
(kyles) and the low-slope roof warnings (2024 IRC R905.2.2 / R905.1.1 /
R905.10.2). Plans are generated; kyles / kyle2 checks skip when the sample
file is not here."""
import json
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest

import irc2024_tables as IT
import viewer3d
from estimator import CodeChecker, MaterialEstimator
import test_takeoff_accuracy as T
import test_cq_fix_b4f_all_drawings as G

HERE = os.path.dirname(os.path.abspath(__file__))
KYLES = os.path.join(HERE, 'kyles monstrosity.acad')
KYLE2 = os.path.join(HERE, 'kyle2.acad')
STICK_B = G.STICK_B


def _items(path):
    with open(path, encoding='utf-8') as f:
        return [dict(i) for i in json.load(f)['items']]


def _sec(label, w, l):
    return {'label': label, 'width_ft': w, 'length_ft': l}


def _run(items, sections, **kw):
    s = T._settings(sections, **kw)
    return MaterialEstimator().run([dict(i) for i in items], s), s


def _warn(label):
    return MaterialEstimator.TYPED_SECTION_NO_ROOM.format(name=label)


def _walls_only(w_ft=40, d_ft=28):
    return G.box_walls(0.0, 0.0, w_ft * 12.0, d_ft * 12.0)


def _deck_lines(rep):
    return [l for l in rep.lines if l.category == 'Deck']


def _build3d(items, s):
    viewer3d.build_model([dict(i) for i in items], est_settings=s,
                         floor_system=s.floor_system,
                         roof_framing=s.roof_framing, include_roof=True,
                         foundation='footer_block')
    return viewer3d.last_framing_counts()


# ---- 1. typed sections on a walls-only file -------------------------------
def test_warning_text_is_the_plain_sentence():
    assert _warn('Rear Deck') == (
        'Rear Deck typed in Sections is not drawn as a room - not counted')


def test_typed_rear_deck_counts_on_a_walls_only_file():
    secs = [_sec('Rear Deck', 12.0, 12.0)]
    rep, _s = _run(_walls_only(), secs, **STICK_B)
    deck = _deck_lines(rep)
    assert deck, 'Rear Deck dropped on a walls-only file'
    area = [l for l in deck if l.description == 'Rear Deck: Total deck area']
    assert len(area) == 1 and round(area[0].qty) == 144
    assert _warn('Rear Deck') not in rep.warnings


def test_default_main_on_walls_only_file_warns_never_silent():
    # the default Main 20x30 has no room to attach to a wall box
    rep, _s = _run(_walls_only(), [_sec('Main', 20.0, 30.0)], **STICK_B)
    assert _warn('Main') in rep.warnings
    assert sum('typed in Sections is not drawn' in w for w in rep.warnings) == 1


@pytest.mark.parametrize('w_ft, d_ft', [(40.0, 28.0), (28.0, 40.0), (40.1, 27.9)])
def test_main_sized_to_the_wall_box_does_not_warn(w_ft, d_ft):
    # the wall box IS the house: a typed Main of that size is not a room left out
    rep, _s = _run(_walls_only(40, 28), [_sec('Main', w_ft, d_ft)], **STICK_B)
    assert not any('typed in Sections' in w for w in rep.warnings)


def test_typed_rooms_that_are_not_placed_still_warn_plainly():
    secs = [_sec('Main', 40.0, 28.0), _sec('Bedroom 1', 13.0, 16.0),
            _sec('Bath', 7.0, 7.0), _sec('Garage', 24.0, 24.0)]
    rep, _s = _run(_walls_only(40, 28), secs, **STICK_B)
    got = sorted(w for w in rep.warnings if 'typed in Sections' in w)
    assert got == sorted(_warn(n) for n in ('Bedroom 1', 'Bath', 'Garage')), got


def test_deck_wider_than_the_wall_box_warns_and_is_not_counted():
    rep, _s = _run(_walls_only(20, 20), [_sec('Rear Deck', 30.0, 10.0)], **STICK_B)
    assert _warn('Rear Deck') in rep.warnings
    assert not _deck_lines(rep)


def test_porch_attaches_to_the_front_and_deck_to_the_rear():
    walls = _walls_only()
    secs = [_sec('Front Porch', 10.0, 6.0), _sec('Rear Deck', 12.0, 10.0)]
    rooms = MaterialEstimator()._rooms_from_walls_and_sections(
        walls, secs, True, 1, [])
    by = {r['label']: r for r in rooms}
    assert by['building']['y'] == 0.0 and by['building']['h'] == 336.0
    assert by['Front Porch']['y'] + by['Front Porch']['h'] == pytest.approx(0.0)
    assert by['Rear Deck']['y'] == pytest.approx(336.0)
    assert by['Rear Deck']['x'] == by['building']['x']


def test_two_typed_decks_stack_and_none_is_lost():
    walls = _walls_only()
    secs = [_sec('Rear Deck', 12.0, 8.0), _sec('Rear Deck 2', 12.0, 6.0)]
    warns = []
    rooms = MaterialEstimator()._rooms_from_walls_and_sections(
        walls, secs, True, 1, warns)
    ys = sorted(r['y'] for r in rooms if 'Deck' in r['label'])
    assert ys == [336.0, 336.0 + 96.0] and not warns


def test_files_with_drawn_rooms_are_unchanged_by_the_helper():
    items = G.plan_gable_house()
    rep, _s = G.run(items, **STICK_B)
    assert not any('typed in Sections' in w for w in rep.warnings)


def test_3d_deck_matches_the_takeoff_on_walls_only_file():
    secs = [_sec('Rear Deck', 11.0, 16.0)]
    items = _walls_only()
    rep, s = _run(items, secs, **STICK_B)
    n = int([l for l in rep.lines if l.description.startswith('Rear Deck: Simpson LUS')
             ][0].qty)                        # one hanger per joist
    d3 = _build3d(items, s)
    assert d3.get('deck_joist') == n, (d3, n)
    assert d3.get('deck_ledger') == 1


@pytest.mark.skipif(not os.path.exists(KYLES), reason='kyles not here')
@pytest.mark.parametrize('preset', ['A', 'B'])
def test_kyles_rear_deck_is_back_in_takeoff_and_3d(preset):
    items = _items(KYLES)
    rep, s = G.run(items, **G.PRESETS[preset])
    deck = {l.description: l.qty for l in _deck_lines(rep)}
    assert deck['Rear Deck: Total deck area'] == pytest.approx(176.0)
    assert deck["Rear Deck: PT 2x12 deck joist × 16'"] == 11
    assert deck["Rear Deck: PT 2x12 rim joist × 12'"] == 1
    assert deck['Rear Deck: Simpson LUS210 joist hanger (ZMAX/HDG)'] == 10
    # the typed Front Porch (15x10) is counted like a ledgered deck (13 joists)
    assert deck['Front Porch: Simpson LUS28 joist hanger (ZMAX/HDG)'] == 13
    assert deck['Front Porch: Total deck area'] == pytest.approx(150.0)
    d3 = _build3d(items, s)
    assert d3.get('deck_joist') == 10 and d3.get('deck_ledger') == 1
    assert d3.get('deck_beam') == 1 and d3.get('deck_post') == 3
    assert _warn('Front Porch') not in rep.warnings
    assert _warn('Main') in rep.warnings and _warn('Garage') in rep.warnings
    assert _warn('Rear Deck') not in rep.warnings


@pytest.mark.skipif(not os.path.exists(KYLES), reason='kyles not here')
def test_kyles_warning_counts_are_exact():
    items = _items(KYLES)
    got = {p: len(G.run(items, **G.PRESETS[p])[0].warnings) for p in 'ABC'}
    # 9ccf620: 14 / 25 / 13; plus Main, Garage, Bedroom 1-3, Bath = +6 each
    assert got == {'A': 18, 'B': 29, 'C': 18}, got      # UX2-4a: no past-table girder warnings


# ---- 2. low-slope tables ---------------------------------------------------
@pytest.mark.parametrize('mat, pitch, want', [
    ('shingles', 1.99, 'shingle_not_allowed'),
    ('shingles', 0.0, 'shingle_not_allowed'),
    ('shingles', 2.0, 'shingle_double_underlay'),
    ('shingles', 3.99, 'shingle_double_underlay'),
    ('shingles', 4.0, None), ('shingles', 12.0, None),
    ('metal', 0.5, 'metal_lapped_no_sealant'),
    ('metal', 2.99, 'metal_lapped_no_sealant'),
    ('metal', 3.0, None), ('metal', 6.0, None),
])
def test_low_slope_table_boundaries(mat, pitch, want):
    assert IT.low_slope_finding(mat, pitch) == want


def test_low_slope_constants_and_cites_are_baked_in():
    assert IT.SHINGLE_MIN_PITCH == 2.0
    assert IT.SHINGLE_DOUBLE_UNDERLAY_BELOW_PITCH == 4.0
    assert IT.METAL_LAPPED_NO_SEALANT_MIN_PITCH == 3.0
    assert (IT.SHINGLE_SLOPE_SECTION, IT.UNDERLAYMENT_SECTION,
            IT.METAL_SLOPE_SECTION) == ('R905.2.2', 'R905.1.1', 'R905.10.2')
    m = IT.low_slope_message('Main', 'shingles', 3.0)
    assert '2024 IRC R905.2.2 / R905.1.1' in m and 'double underlayment' in m
    assert 'not allowed below 2:12' in IT.low_slope_message('Main', 'shingles', 1.0)
    assert '2024 IRC R905.10.2' in IT.low_slope_message('Main', 'metal', 2.0)


# ---- 3. low-slope warnings in the takeoff and Code Check -------------------
def _house(pitch, ridge_at=None):
    W, D = 480.0, 336.0
    items = [G.room(0, 0, W, D, 'House')] + G.box_walls(0, 0, W, D)
    items.append(G.roof(0, 0, W, D, pitch=pitch, ridge='x', ridge_at=ridge_at,
                        plate=108.0, label='Main'))
    return items


def _slope_warns(rep):
    return [w for w in rep.warnings if w.startswith('Roof plane')]


@pytest.mark.parametrize('pitch, needle', [
    (3, 'need double underlayment (2024 IRC R905.2.2 / R905.1.1)'),
    (1.5, 'not allowed below 2:12 (2024 IRC R905.2.2)'),
])
def test_takeoff_warns_on_low_slope_shingles(pitch, needle):
    rep, _s = G.run(_house(pitch), **STICK_B)
    w = _slope_warns(rep)
    assert len(w) == 1 and needle in w[0], w


def test_no_warning_at_four_twelve_shingles_and_three_twelve_metal():
    rep, _s = G.run(_house(4), **STICK_B)
    assert not _slope_warns(rep)
    rep, _s = G.run(_house(3), **dict(STICK_B, roofing_type='metal'))
    assert not _slope_warns(rep)


def test_takeoff_warns_on_lapped_metal_below_three_twelve():
    rep, _s = G.run(_house(2), **dict(STICK_B, roofing_type='metal'))
    w = _slope_warns(rep)
    assert len(w) == 1 and '2024 IRC R905.10.2' in w[0] and 'lap sealant' in w[0]


def test_off_center_ridge_keeps_the_drawn_pitch_on_both_faces():
    # Owner ruling Dec 6 2026, 9:17 PM CT: both faces hold the drawn pitch
    # (the short side's eave sits higher), so no far-face 2.57:12 any more.
    rep, _s = G.run(_house(6, ridge_at=0.3), **STICK_B)
    assert not _slope_warns(rep)
    # a low drawn pitch warns once, for the one plane, at the drawn pitch
    rep, _s = G.run(_house(3, ridge_at=0.3), **STICK_B)
    w = _slope_warns(rep)
    assert len(w) == 1 and 'Main' in w[0] and '3:12' in w[0], w
    assert 'face' not in w[0]
    rep, _s = G.run(_house(1.5, ridge_at=0.3), **STICK_B)
    w = _slope_warns(rep)
    assert len(w) == 1 and '1.5:12' in w[0] and 'not allowed' in w[0], w


def test_ridge_geometry_holds_the_drawn_pitch_on_both_faces():
    from roof_hardware_data import gable_roof_geometry
    g = gable_roof_geometry(28.0, 0.3, 6.0)
    assert g['pitch1'] == pytest.approx(6.0) and g['pitch2'] == pytest.approx(6.0)
    # peak = long run (19.6 ft) x 6/12; the short side's eave is raised by
    # (19.6 - 8.4) x 6/12 = 5.6 ft
    assert g['rise'] == pytest.approx(9.8)
    assert g['eave_rise1'] == pytest.approx(5.6) and g['eave_rise2'] == pytest.approx(0.0)


def test_no_roofing_trade_means_no_low_slope_warning():
    rep, _s = G.run(_house(3), **dict(STICK_B, include_roofing=False))
    assert not _slope_warns(rep)


def test_code_check_has_the_same_planes_and_text():
    items = _house(3, ridge_at=0.3)
    s = T._settings(T._sections(False), **STICK_B)
    rep = MaterialEstimator().run([dict(i) for i in items], s)
    rows = [i for i in CodeChecker().run([dict(i) for i in items], s).issues
            if i.element.startswith('Roof slope')]
    assert len(rows) == 1 and all(r.severity == 'WARN' for r in rows)
    assert sorted(r.provided for r in rows) == sorted(_slope_warns(rep))
    assert all('R905.2.2' in r.element for r in rows)


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2 not here')
def test_kyle2_low_slope_planes_and_exact_warning_counts():
    items = _items(KYLE2)
    got = {}
    for p, kw in G.PRESETS.items():
        rep, _s = G.run(items, **kw)
        got[p] = len(rep.warnings)
    # 9ccf620: 10 / 29 / 7. B4g: +1 / +2 / +1
    # OWNER6: whole-house girder lines drop 2 per-wing crawl table warnings on A and B (see b4c).
    # OWNER7: + the upper-posts-off-the-crawl-posts PE warning on the two-story presets.
    # 5963e29: preset A (hip trusses) now also frames the 12 ft raised-eave wall,
    # so it gains the R602.3(5) warning (set from the run below).
    assert got == {'A': 9, 'B': 28, 'C': 7}, got        # UX2-4a: no past-table girder warnings
    rep, _s = G.run(items, **STICK_B)
    w = _slope_warns(rep)
    assert not any('2.56' in x or 'far face' in x for x in w)
    assert any('unlabelled 56x9 ft roof piece' in x and '3:12' in x for x in w)
    repc, _s = G.run(items, **G.PRESETS['C'])
    wc = _slope_warns(repc)
    assert not any('2.56' in x or 'far face' in x for x in wc)


# ---- 4. B4g follow-up: slab deck, 3D deck height / depth / beam / posts ----
SLAB_C = dict(foundation_type='slab', roof_framing='truss', truss_type='gable',
              roofing_type='metal')


def _by_desc(rep, cat='Deck'):
    return {l.description: l.qty for l in rep.lines if l.category == cat}


def test_typed_deck_counts_on_a_slab_free_standing():
    secs = [_sec('Rear Deck', 12.0, 16.0)]
    rep, _s = _run(_walls_only(), secs, **SLAB_C)
    d = _by_desc(rep)
    assert d['Rear Deck: Total deck area'] == pytest.approx(192.0)
    # a slab has no floor band: no ledger, two beams, a rim on each end
    assert not any('ledger' in k for k in d)
    assert any(k.startswith('Rear Deck: PT 2-ply') and 'beam' in k for k in d)
    rims = [(k, v) for k, v in d.items() if 'rim joist' in k]
    assert rims and sum(v for _k, v in rims) == 2
    assert _warn('Rear Deck') not in rep.warnings


def test_slab_deck_that_cannot_be_placed_warns():
    rep, _s = _run(_walls_only(20, 20), [_sec('Rear Deck', 30.0, 10.0)], **SLAB_C)
    assert _warn('Rear Deck') in rep.warnings and not _deck_lines(rep)


def test_floor_band_decks_keep_the_ledger_a_and_b():
    secs = [_sec('Rear Deck', 12.0, 16.0)]
    for kw in (STICK_B, {}):
        rep, _s = _run(_walls_only(), secs, **kw)
        d = _by_desc(rep)
        assert any('ledger ×' in k for k in d)
        assert sum(v for k, v in d.items() if 'rim joist' in k) == 1


def _faces_z(faces, mat):
    zs = [v[2] for f in faces if f['m'] == mat for v in f['v']]
    return (min(zs), max(zs)) if zs else (None, None)


def _build_faces(items, s, kind):
    faces = viewer3d.build_model(
        [dict(i) for i in items], est_settings=s, floor_system=s.floor_system,
        roof_framing=s.roof_framing, include_roof=True, foundation=kind)
    return faces, viewer3d.last_framing_counts()


@pytest.mark.parametrize('kind, kw', [('crawl', STICK_B), ('slab', SLAB_C)])
def test_3d_deck_height_depth_beam_and_posts_match_the_takeoff(kind, kw):
    secs = [_sec('Rear Deck', 12.0, 16.0)]
    items = _walls_only()
    rep, s = _run(items, secs, **kw)
    faces, d3 = _build_faces(items, s, kind)
    d = _by_desc(rep)
    fl = viewer3d.framing_layout
    grade = fl.grade_z(kind, s)
    top = grade + s.post_height_ft * 12.0           # the deck settings, 3 ft
    lo, hi = _faces_z(faces, 'deck')
    assert hi == pytest.approx(top) and lo == pytest.approx(top - 1.0)
    # frame as deep as the listed joist (2x12 / 2x8), then the listed beam
    joist = [k for k in d if 'deck joist' in k][0]
    size = joist.split('PT ')[1].split(' ')[0]
    depth = fl.joist_depth_in(size)
    beam = [k for k in d if k.startswith('Rear Deck: PT 2-ply')][0]
    bsize = beam.split('2-ply ')[1].split(' ')[0]
    flo, fhi = _faces_z(faces, 'deck_frame')
    assert fhi == pytest.approx(top - 1.05)
    assert flo == pytest.approx(top - 1.05 - depth - fl.joist_depth_in(bsize, 9.25))
    # counts: joists, beams (2 plies of one beam line each), posts
    assert d3['deck_joist'] == int(
        [l for l in rep.lines if l.description == 'Rear Deck: H2.5A joist-to-beam tie'
         ][0].qty) // (2 if kind == 'slab' else 1)
    beams = 2 if kind == 'slab' else 1
    assert d3['deck_beam'] == beams
    posts = int([v for k, v in d.items() if k.startswith('Rear Deck: PT 4x4 post')][0])
    assert d3['deck_post'] == posts == 3 * beams
    # nothing below grade: posts and footing stubs of the deck (south of the
    # 28 ft wall box) start at grade
    zs = [v[2] for f in faces if f['m'] in ('porch', 'foundation')
          and all(x[1] > 340.0 for x in f['v']) for v in f['v']]
    assert zs and min(zs) >= grade - 1e-6, (min(zs) if zs else None, grade)


# ---- 5. B4h: footings per post, typed porch, Code Check rows ---------------
def _footing_lines(rep):
    return {l.description: l for l in _deck_lines(rep) if 'footing tube form' in l.description}


def test_footings_sized_per_post_tributary_area():
    # 11 ft ledger x 16 ft joist span, 3 posts a beam. A beam carries HALF the
    # joist span (Table R507.3.1 note e; GC 10:40 PM CT): the inner post
    # carries 8 ft x 5.5 ft = 44 sq ft (16.6 in, the 18 in form); the end posts
    # carry 22 sq ft (12.4 in, the 14 in form).
    tribs = MaterialEstimator.deck_post_tribs(16.0, 11.0, 3, 1)
    assert [round(t) for t in tribs] == [22, 44, 22]   # half the 16 ft joist span (R507.3.1 note e)
    from code_tables import deck_footing_dia_in
    assert deck_footing_dia_in(44.0) == pytest.approx(16.6, abs=0.05)
    assert deck_footing_dia_in(22.0) == pytest.approx(12.4, abs=0.05)
    rep, _s = _run(_walls_only(), [_sec('Rear Deck', 11.0, 16.0)], **STICK_B)
    f = _footing_lines(rep)
    assert set(f) == {'Rear Deck: 14" dia. footing tube form (4 ft)',
                      'Rear Deck: 18" dia. footing tube form (4 ft)'}, set(f)
    assert f['Rear Deck: 14" dia. footing tube form (4 ft)'].qty == 2
    assert f['Rear Deck: 18" dia. footing tube form (4 ft)'].qty == 1


def test_deck_footing_concrete_has_ten_percent_waste():
    import math
    rep, s = _run(_walls_only(), [_sec('Rear Deck', 11.0, 16.0)], **STICK_B)
    depth_ft = MaterialEstimator()._footing_depth_ft(s)
    net = sum(math.pi * (d / 24.0) ** 2 * depth_ft for d in (14, 18, 14))
    line = next(l for l in _deck_lines(rep) if 'footing concrete' in l.description
                or 'footing 80 lb concrete bags' in l.description)
    assert '+10% waste' in line.notes
    if line.unit == 'cu yd':
        assert line.qty == pytest.approx(net * 1.1 / 27.0, abs=0.006)
    else:
        assert line.qty == math.ceil(net * 1.1 / 0.60)


def test_past_the_footing_table_warns():
    # an inner post carrying more than the table's 160 sq ft: engineer, never silent
    rep, _s = _run(_walls_only(60, 60), [_sec('Rear Deck', 60.0, 60.0)], **STICK_B)
    assert any('Table R507.3.1' in w and 'engineer' in w for w in rep.warnings)


def test_typed_front_porch_is_counted_like_a_deck():
    secs = [_sec('Front Porch', 15.0, 10.0)]
    rep, s = _run(_walls_only(), secs, **STICK_B)
    deck = {l.description: l.qty for l in _deck_lines(rep)}
    assert deck['Front Porch: Total deck area'] == pytest.approx(150.0)
    assert any(k.startswith('Front Porch: PT') and 'ledger' in k for k in deck)
    assert not any('Front Porch typed in Sections' in w for w in rep.warnings)
    # 3D keeps drawing the typed porch as its floor and posts (a porch drawn as
    # a deck group moved the yard beds; see the delta doc, open item).


def test_porch_too_wide_for_the_house_still_warns():
    rep, _s = _run(_walls_only(20, 20), [_sec('Front Porch', 40.0, 6.0)], **STICK_B)
    assert _warn('Front Porch') in rep.warnings


def test_a_drawn_porch_room_is_not_taken_off_twice():
    items = G.plan_porch_house()
    rep, _s = G.run(items, **STICK_B)
    assert not [l for l in _deck_lines(rep) if 'orch' in l.description]


def _cc(items, s):
    return CodeChecker().run([dict(i) for i in items], s)


def test_code_check_has_r507_rows_for_a_typed_deck():
    rep, s = _run(_walls_only(), [_sec('Rear Deck', 11.0, 16.0)], **STICK_B)
    cr = _cc(_walls_only(), s)
    rows = [i for i in cr.issues if str(i.location).startswith('Rear Deck')]
    kinds = {i.element for i in rows}
    assert {'Joist Fill', 'Beam', 'Ledger', 'Post', 'Footing'} <= kinds, kinds
    ft = [i for i in rows if i.element == 'Footing' and 'Footing diameter' in i.check]
    assert len(ft) == 3 and sorted(i.provided for i in ft) == ['14"', '14"', '18"']
    mid = [i for i in ft if i.provided == '18"'][0]
    assert '44 sq ft' in mid.check and mid.severity == 'OK'
    assert any('R507.9' in i.check for i in rows if i.element == 'Ledger')
    assert any('R507.6' in i.check for i in rows if i.element == 'Joist Fill')
    assert any('R507.5' in i.check for i in rows if i.element == 'Beam')
    assert any('R507.3' in i.check for i in rows if i.element == 'Footing')


def test_code_check_free_standing_typed_deck_has_no_ledger_row_of_lags():
    rep, s = _run(_walls_only(), [_sec('Rear Deck', 11.0, 16.0)], **SLAB_C)
    cr = _cc(_walls_only(), s)
    led = [i for i in cr.issues if i.element == 'Ledger']
    assert led and all('lag' not in i.check for i in led)


def test_code_check_unchanged_when_nothing_typed_or_rooms_are_drawn():
    items = G.plan_gable_house()
    _rep, s = G.run(items, **STICK_B)
    cr = _cc(items, s)
    assert not [i for i in cr.issues if i.element == 'Ledger']
    s2 = T._settings([_sec('Main', 40.0, 28.0)], **STICK_B)
    cr2 = _cc(_walls_only(), s2)
    assert not [i for i in cr2.issues if i.element in ('Ledger', 'Beam')]
