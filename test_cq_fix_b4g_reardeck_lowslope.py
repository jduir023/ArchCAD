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
        'Rear Deck typed in Sections but no room to attach it - not counted')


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
    assert sum('typed in Sections but no room' in w for w in rep.warnings) == 1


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
    d3 = _build3d(items, s)
    assert d3.get('deck_joist') == 10 and d3.get('deck_ledger') == 1
    assert _warn('Main') in rep.warnings and _warn('Garage') in rep.warnings
    assert _warn('Rear Deck') not in rep.warnings


@pytest.mark.skipif(not os.path.exists(KYLES), reason='kyles not here')
def test_kyles_warning_counts_are_exact():
    items = _items(KYLES)
    got = {p: len(G.run(items, **G.PRESETS[p])[0].warnings) for p in 'ABC'}
    # 9ccf620: 14 / 25 / 13; plus Main, Garage, Bedroom 1-3, Bath = +6 each
    assert got == {'A': 20, 'B': 31, 'C': 19}, got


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


def test_off_center_ridge_warns_on_the_far_face_only():
    # 6:12 on the low side with the ridge at 0.3 -> far face 6*0.3/0.7 = 2.57:12
    rep, _s = G.run(_house(6, ridge_at=0.3), **STICK_B)
    w = _slope_warns(rep)
    assert len(w) == 1 and 'Main, far face' in w[0] and '2.57:12' in w[0], w
    # and both faces warn when the drawn pitch is low as well
    rep, _s = G.run(_house(3, ridge_at=0.3), **STICK_B)
    w = _slope_warns(rep)
    assert len(w) == 2
    assert any('low-edge face' in x and '3:12' in x for x in w)
    assert any('far face' in x and '1.29:12' in x and 'not allowed' in x for x in w)


def test_ridge_pitch_rule_is_unchanged():
    from roof_hardware_data import gable_roof_geometry
    g = gable_roof_geometry(28.0, 0.3, 6.0)
    assert g['pitch1'] == pytest.approx(6.0) and g['pitch2'] == pytest.approx(18 / 7)


def test_no_roofing_trade_means_no_low_slope_warning():
    rep, _s = G.run(_house(3), **dict(STICK_B, include_roofing=False))
    assert not _slope_warns(rep)


def test_code_check_has_the_same_planes_and_text():
    items = _house(3, ridge_at=0.3)
    s = T._settings(T._sections(False), **STICK_B)
    rep = MaterialEstimator().run([dict(i) for i in items], s)
    rows = [i for i in CodeChecker().run([dict(i) for i in items], s).issues
            if i.element.startswith('Roof slope')]
    assert len(rows) == 2 and all(r.severity == 'WARN' for r in rows)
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
    assert got == {'A': 10, 'B': 30, 'C': 8}, got
    rep, _s = G.run(items, **STICK_B)
    w = _slope_warns(rep)
    assert any('Upper roof, far face' in x and '2.56:12' in x for x in w)
    assert any('unlabelled 56x9 ft roof piece' in x and '3:12' in x for x in w)
    repc, _s = G.run(items, **G.PRESETS['C'])
    wc = _slope_warns(repc)
    assert len(wc) == 1 and 'Upper roof, far face' in wc[0] and 'R905.10.2' in wc[0]
