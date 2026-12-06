"""pytest coverage for DennCad cp-r8 (CQ/Wren int-r7 walk).

1. roof uplift outside Table R802.11 is an ERROR (see test_code_checks_irc.py)
2. span tables keyed by ky['lumber_species'] (R507.6, R502.3.1(2), R802.4.1(1))
3. index-labelled rows do not depend on scene order
4. porch guard height follows the foundation setting (live vs headless)

Run from the repo root:  python -m pytest tests/test_cp_r8.py -q
"""
from __future__ import annotations

import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import code_checks_irc as irc
import code_tables as ct
from code_tables import KY_DEFAULTS
from estimator import CodeChecker, EstimatorSettings


def _ftin(text):
    """'9-11' -> 9 ft 11 in as exact feet (9.9166...)."""
    ft, inch = text.split('-')
    return int(ft) + int(inch) / 12.0


def _ky(**kw):
    ky = KY_DEFAULTS.copy()
    ky.update(kw)
    return ky


def _run(items, ky=None, **kw):
    return CodeChecker().run(items, EstimatorSettings(**kw), ky if ky is not None else _ky())


def _rows(report, prefix):
    return [i for i in report.issues if i.element.startswith(prefix)]


def _jf(span_ft, size, spacing=16, x=0, y=0, bay_ft=20):
    return {'type': 'joist_fill', 'id': f'j{x}{y}', 'x': x, 'y': y,
            'w': round(span_ft * 12, 3), 'h': bay_ft * 12, 'spacing': spacing,
            'joist_size': size, 'direction': 'h'}


# ── item 2: Table R507.6 (2021), 40 psf live load, No. 2 ─────────────────────

R507_6 = {   # (12, 16, 24 in. o.c.) in ft-in; Southern pine and DF-L/HF/SPF rows
    'SP': {'2x6': ('9-11', '9-0', '7-7'), '2x8': ('13-1', '11-10', '9-8'),
           '2x10': ('16-2', '14-0', '11-5'), '2x12': ('18-0', '16-6', '13-6')},
    'DF-L': {'2x6': ('9-6', '8-4', '6-10'), '2x8': ('12-6', '11-1', '9-1'),
             '2x10': ('15-8', '13-7', '11-1'), '2x12': ('18-0', '15-9', '12-10')},
}
R507_6['HF'] = R507_6['SPF'] = R507_6['DF-L']


@pytest.mark.parametrize('species', ['SP', 'DF-L', 'HF', 'SPF'])
def test_deck_joist_tables_match_r507_6(species):
    tab = ct.DECK_JOIST_SPANS_BY_SPECIES[species]
    for size, cols in R507_6[species].items():
        for spacing, text in zip((12, 16, 24), cols):
            v = tab[size][spacing]
            assert v <= _ftin(text) + 1e-9, (species, size, spacing)      # never above the table
            assert _ftin(text) - v < 0.0100001, (species, size, spacing)  # rounded down 0.01 ft


def test_cq_note_15_9_is_only_the_2x12_at_16_cell():
    tab = ct.DECK_JOIST_SPANS_BY_SPECIES['DF-L']
    assert tab['2x12'][16] == 15.75                       # 15 ft 9 in
    assert tab['2x6'][16] == 8.33 and tab['2x8'][16] == 11.08 and tab['2x10'][16] == 13.58
    # Southern pine is longer or equal in every cell
    for size in tab:
        for sp in tab[size]:
            assert ct.DECK_JOIST_SPANS_BY_SPECIES['SP'][size][sp] >= tab[size][sp]


@pytest.mark.parametrize('species,ok', [('SP', True), ('DF-L', False), ('HF', False),
                                        ('SPF', False)])
def test_deck_joist_check_follows_species(species, ok):
    # 2x10 @ 16 in. o.c., 14 ft span: SP allows 14-0, DF-L/HF/SPF only 13-7.
    items = [_jf(14.0, '2x10')]
    rep = _run(items, ky=_ky(lumber_species=species), building_type='deck',
               joist_size='2x10')
    row = _rows(rep, 'Joist Fill')[0]
    assert (row.severity == 'OK') is ok, row
    assert 'R507.6' in row.check
    assert row.required == ('2x10' if ok else '2x12')
    assert {'SP': 'Southern pine', 'DF-L': 'Douglas fir-larch', 'HF': 'Hem-fir',
            'SPF': 'Spruce-pine-fir'}[species] in row.check


def test_deck_joist_15_9_boundary_for_2x12():
    items = [_jf(15.75, '2x12')]
    ok = _run(items, ky=_ky(lumber_species='DF-L'), building_type='deck')
    assert _rows(ok, 'Joist Fill')[0].severity == 'OK'
    items = [_jf(15.8, '2x12')]
    bad = _run(items, ky=_ky(lumber_species='DF-L'), building_type='deck')
    assert _rows(bad, 'Joist Fill')[0].severity == 'ERROR'
    sp = _run(items, ky=_ky(lumber_species='SP'), building_type='deck')
    assert _rows(sp, 'Joist Fill')[0].severity == 'OK'


def test_missing_or_unknown_species_is_the_most_conservative():
    items = [_jf(14.0, '2x10')]
    ky = _ky()
    assert 'lumber_species' not in ky
    rep = _run(items, ky=ky, building_type='deck')
    row = _rows(rep, 'Joist Fill')[0]
    assert row.severity == 'ERROR'
    assert 'most conservative' in row.check and 'lumber species not set' in row.check
    for bad in ('', None, 'redwood'):
        rep = _run(items, ky=_ky(lumber_species=bad), building_type='deck')
        row = _rows(rep, 'Joist Fill')[0]
        assert row.severity == 'ERROR' and 'most conservative' in row.check
    rep = _run(items, ky=_ky(lumber_species='redwood'), building_type='deck')
    assert 'not recognised' in _rows(rep, 'Joist Fill')[0].check


def test_species_aliases():
    assert ct.normalize_species('sp') == 'SP'
    assert ct.normalize_species('Hem-fir') == 'HF'
    assert ct.normalize_species('spf') == 'SPF'
    assert ct.normalize_species('Douglas fir-larch') == 'DF-L'
    assert ct.normalize_species('df_l') == 'DF-L'
    assert ct.normalize_species('') is None and ct.normalize_species(None) is None


def test_takeoff_default_tables_are_unchanged():
    # The takeoff sizes from these; they stay the pre-r8 values.
    assert ct.DECK_JOIST_SPANS['2x10'] == {12: 16.2, 16: 14.0, 24: 11.4}
    assert ct.min_deck_joist(13.05, 12) == '2x8'              # legacy 13.1
    assert ct.min_deck_joist(13.09, 12, 'SP') == '2x10'       # exact 13-1 is 13.08
    assert ct.FLOOR_JOIST_SPANS['2x6'][12] == 11.4
    assert ct.min_floor_joist(11.0, 12) == '2x6'              # legacy default


# ── floor joists, Table R502.3.1(2) No. 2, 10 psf dead load ──────────────────

R502_3_1_2 = {   # (12, 16, 19.2, 24) per size, ft-in
    'DF-L': {'2x6': ('10-9', '9-9', '9-2', '8-3'), '2x8': ('14-2', '12-9', '11-8', '10-5'),
             '2x10': ('18-0', '15-7', '14-3', '12-9'), '2x12': ('20-11', '18-1', '16-6', '14-9')},
    'HF': {'2x6': ('10-0', '9-1', '8-7', '7-11'), '2x8': ('13-2', '12-0', '11-3', '10-2'),
           '2x10': ('16-10', '15-2', '13-10', '12-5'), '2x12': ('20-4', '17-7', '16-1', '14-4')},
    'SP': {'2x6': ('10-3', '9-4', '8-6', '7-7'), '2x8': ('13-6', '11-10', '10-10', '9-8'),
           '2x10': ('16-2', '14-0', '12-10', '11-5'), '2x12': ('19-1', '16-6', '15-1', '13-6')},
    'SPF': {'2x6': ('10-3', '9-4', '8-9', '8-1'), '2x8': ('13-6', '12-3', '11-6', '10-3'),
            '2x10': ('17-3', '15-5', '14-1', '12-7'), '2x12': ('20-7', '17-10', '16-3', '14-7')},
}


@pytest.mark.parametrize('species', ['SP', 'DF-L', 'HF', 'SPF'])
def test_floor_joist_tables_match_r502_3_1_2(species):
    tab = ct.FLOOR_JOIST_SPANS_BY_SPECIES[species]
    for size, cols in R502_3_1_2[species].items():
        for spacing, text in zip((12, 16, 19, 24), cols):
            v = tab[size][spacing]
            assert v <= _ftin(text) + 1e-9 and _ftin(text) - v < 0.0100001, (species, size, spacing)


def test_floor_joist_check_uses_the_no2_table_by_species():
    # 2x6 @ 12 in., 11 ft: the old floor table (11.4) passed it; every No. 2
    # column of R502.3.1(2) is 10-9 or less.
    items = [_jf(11.0, '2x6', spacing=12)]
    for sp in ('SP', 'DF-L', 'HF', 'SPF', None):
        ky = _ky(lumber_species=sp) if sp else _ky()
        rep = _run(items, ky=ky, building_type='building', joist_size='2x6')
        row = _rows(rep, 'Joist Fill')[0]
        assert row.severity == 'ERROR' and row.required == '2x8', (sp, row)
        assert 'R502.3.1(2)' in row.check
    # 10 ft 3 in is exactly Southern pine / SPF No. 2 2x6 @ 12.
    items = [_jf(10.25, '2x6', spacing=12)]
    rep = _run(items, ky=_ky(lumber_species='SP'), building_type='building', joist_size='2x6')
    assert _rows(rep, 'Joist Fill')[0].severity == 'OK'
    rep = _run(items, ky=_ky(lumber_species='HF'), building_type='building', joist_size='2x6')
    assert _rows(rep, 'Joist Fill')[0].severity == 'ERROR'      # Hem-fir 10-0


# ── rafters, Table R802.4.1(1) No. 2, 10 psf dead load ───────────────────────

R802_4_1_1 = {   # spacing -> {species: (2x4, 2x6, 2x8, 2x10, 2x12)} ; Note b stored as 26-0
    12: {'DF-L': ('10-10', '16-10', '21-4', '26-0', '26-0'), 'HF': ('10-1', '15-11', '20-8', '25-3', '26-0'),
         'SP': ('10-4', '15-7', '19-8', '23-5', '26-0'), 'SPF': ('10-4', '16-3', '21-0', '25-8', '26-0')},
    16: {'DF-L': ('9-10', '14-7', '18-5', '22-6', '26-0'), 'HF': ('9-2', '14-2', '17-11', '21-11', '25-5'),
         'SP': ('9-0', '13-6', '17-1', '20-3', '23-10'), 'SPF': ('9-5', '14-4', '18-2', '22-3', '25-9')},
    19: {'DF-L': ('9-1', '13-3', '16-10', '20-7', '23-10'), 'HF': ('8-8', '12-11', '16-4', '20-0', '23-2'),
         'SP': ('8-2', '12-3', '15-7', '18-6', '21-9'), 'SPF': ('8-10', '13-1', '16-7', '20-3', '23-6')},
    24: {'DF-L': ('8-2', '11-11', '15-1', '18-5', '21-4'), 'HF': ('7-11', '11-7', '14-8', '17-10', '20-9'),
         'SP': ('7-4', '11-0', '13-11', '16-6', '19-6'), 'SPF': ('8-0', '11-9', '14-10', '18-2', '21-0')},
}


def test_rafter_tables_match_r802_4_1_1_by_species():
    sizes = ('2x4', '2x6', '2x8', '2x10', '2x12')
    for spacing, by_sp in R802_4_1_1.items():
        for sp, vals in by_sp.items():
            for size, text in zip(sizes, vals):
                v = ct.RAFTER_SPANS_BY_SPECIES[sp][size][spacing]
                assert v <= _ftin(text) + 1e-9 and _ftin(text) - v < 0.0100001, (sp, size, spacing)
    assert ct.RAFTER_SPANS is ct.RAFTER_SPANS_BY_SPECIES['SP']
    assert ct.RAFTER_SPANS['2x6'] == {12: 15.58, 16: 13.5, 19: 12.25, 24: 11.0}


def test_min_rafter_by_species_and_conservative_default():
    # 13.7 ft run @ 16 in.: SP 2x6 = 13-6 (short), SPF 14-4, DF-L 14-7, HF 14-2.
    assert ct.min_rafter(13.7, 16, 'SP') == '2x8'
    for sp in ('DF-L', 'HF', 'SPF'):
        assert ct.min_rafter(13.7, 16, sp) == '2x6'
    assert ct.min_rafter(13.7, 16) == '2x8'                 # default is the takeoff's SP
    assert ct.min_rafter(13.7, 16, None) == '2x8'           # None: smallest cell wins (SP)
    # 2x4 @ 12 in.: most conservative cell is Hem-fir 10-1
    cons = ct.conservative_span_table(ct.RAFTER_SPANS_BY_SPECIES)
    assert cons['2x4'][12] == 10.08 and cons['2x12'][16] == 23.83


def _roof_scene(span_ft):
    return [{'type': 'roof', 'id': 'rf', 'x': 0, 'y': 0, 'w': span_ft * 24, 'h': 360,
             'label': 'Main roof', 'ridge': 'y', 'pitch': 6},
            {'type': 'room', 'id': 'rm', 'x': 0, 'y': 0, 'w': span_ft * 24, 'h': 360,
             'label': 'Main'}]


def test_rafter_check_follows_species():
    items = _roof_scene(13.7)       # 13.7 ft run each side of the ridge
    req = {}
    for sp in ('SP', 'DF-L', 'HF', 'SPF'):
        rep = _run(items, ky=_ky(lumber_species=sp), include_roof=True,
                   roof_framing='stick', rafter_spacing=16)
        row = _rows(rep, 'Rafter')[0]
        req[sp] = row.required
        assert '2024 IRC R802.4' in row.check
    assert req == {'SP': '2x8', 'DF-L': '2x6', 'HF': '2x6', 'SPF': '2x6'}
    rep = _run(items, include_roof=True, roof_framing='stick', rafter_spacing=16)
    row = _rows(rep, 'Rafter')[0]
    assert row.required == '2x8' and 'most conservative' in row.check


# ── item 3: row names do not depend on scene order ───────────────────────────

def _house_scene():
    items = [
        {'type': 'room', 'id': 'a', 'x': 0, 'y': 0, 'w': 336, 'h': 480, 'label': 'Main'},
        {'type': 'room', 'id': 'b', 'x': 336, 'y': 0, 'w': 288, 'h': 288, 'label': 'Garage'},
        {'type': 'room', 'id': 'c', 'x': 0, 'y': -120, 'w': 180, 'h': 120, 'label': 'Front Porch'},
        {'type': 'room', 'id': 'd', 'x': 0, 'y': 480, 'w': 132, 'h': 192, 'label': 'Rear Deck'},
        {'type': 'room', 'id': 'e', 'x': 24, 'y': 24, 'w': 132, 'h': 132, 'label': 'Bedroom 2', '_story': 2},
        {'type': 'room', 'id': 'f', 'x': 160, 'y': 24, 'w': 156, 'h': 192, 'label': 'Bedroom 1', '_story': 2},
        {'type': 'room', 'id': 'g', 'x': 24, 'y': 200, 'w': 84, 'h': 84, 'label': 'Bath', '_story': 2},
        {'type': 'roof', 'id': 'r1', 'x': 0, 'y': 0, 'w': 336, 'h': 480, 'label': '', 'pitch': 6},
        {'type': 'roof', 'id': 'r2', 'x': 336, 'y': 0, 'w': 288, 'h': 288, 'label': '', 'pitch': 4},
        {'type': 'joist_fill', 'id': 'j1', 'x': 0, 'y': 480, 'w': 120, 'h': 144, 'spacing': 16,
         'joist_size': '2x10'},
        {'type': 'joist_fill', 'id': 'j2', 'x': 200, 'y': 480, 'w': 96, 'h': 240, 'spacing': 16,
         'joist_size': '2x8'},
        {'type': 'joist_fill', 'id': 'j3', 'x': 400, 'y': 480, 'w': 180, 'h': 144, 'spacing': 24,
         'joist_size': '2x10'},
        {'type': 'post', 'id': 'p1', 'x': 0, 'y': 672, 'size': 3.5},
        {'type': 'post', 'id': 'p2', 'x': 120, 'y': 672, 'size': 3.5},
        {'type': 'post', 'id': 'p3', 'x': 0, 'y': 540, 'size': 3.5},
        {'type': 'door', 'id': 'd1', 'x': 100, 'y': 0, 'width': 36, 'height': 80},
        {'type': 'door', 'id': 'd2', 'x': 336, 'y': 100, 'width': 108, 'height': 84},
        {'type': 'door', 'id': 'd3', 'x': 0, 'y': 240, 'width': 32, 'height': 80},
        {'type': 'window', 'id': 'w1', 'x1': 40, 'y1': 480, 'x2': 76, 'y2': 480, 'height': 36},
        {'type': 'window', 'id': 'w2', 'x1': 200, 'y1': 480, 'x2': 296, 'y2': 480, 'height': 48},
        {'type': 'window', 'id': 'w3', 'x1': 0, 'y1': 300, 'x2': 0, 'y2': 340, 'height': 24},
    ]
    for i, (ft, w, h) in enumerate((('st_straight', 36, 132), ('st_straight', 30, 140),
                                    ('st_l_shaped', 40, 120))):
        items.append({'type': 'fixture', 'id': f's{i}', 'fixture_type': ft, 'x': 20 + 60 * i,
                      'y': 20, 'w': w, 'h': h, 'rotation': 0})
    return items


def _digest(report):
    return [(i.element, i.location, i.check, i.required, i.provided, i.severity)
            for i in report.issues]


def _scene_run(items):
    return _run(items, building_type='building', num_stories=2, include_roof=True,
                roof_framing='stick', joist_size='2x10', foundation_type='posts')


def test_row_names_do_not_depend_on_scene_order():
    base = _house_scene()
    want = _digest(_scene_run(base))
    prefixes = ('stair ', 'bay ', 'post ', 'door ', 'window ', 'roof ')
    assert any(r[1].startswith(p) for r in want for p in prefixes)
    for seed in range(8):
        items = list(base)
        random.Random(seed).shuffle(items)
        assert items != base or seed > 0
        assert _digest(_scene_run(items)) == want, seed
    assert _digest(_scene_run(list(reversed(base)))) == want


def test_index_labels_follow_the_canonical_order():
    stairs = [{'type': 'fixture', 'id': 'small', 'fixture_type': 'st_straight',
               'x': 0, 'y': 0, 'w': 36, 'h': 100, 'rotation': 0},
              {'type': 'fixture', 'id': 'big', 'fixture_type': 'st_straight',
               'x': 200, 'y': 0, 'w': 36, 'h': 140, 'rotation': 0}]
    for order in (stairs, stairs[::-1]):
        rep = _run(list(order), floor_system='2x10', ceiling_ht_ft=8.0)
        by_loc = {r.location: r for r in _rows(rep, 'Stair riser/tread R311.7.5')}
        # larger first: stair 1 is the 140" run (long enough), stair 2 the 100" one
        assert by_loc['stair 1'].severity == 'OK' and by_loc['stair 2'].severity == 'ERROR'


def test_canonical_order_sorts_like_the_room_sort():
    rooms = [{'type': 'room', 'x': 0, 'y': 0, 'w': 100, 'h': 100, 'label': 'Rear Deck'},
             {'type': 'room', 'x': 0, 'y': 0, 'w': 100, 'h': 100, 'label': 'Front Porch'},
             {'type': 'room', 'x': 0, 'y': 0, 'w': 80, 'h': 80, 'label': 'Bedroom'},
             {'type': 'room', 'x': 0, 'y': 0, 'w': 200, 'h': 200, 'label': 'Garage'},
             {'type': 'room', 'x': 0, 'y': 0, 'w': 120, 'h': 120, 'label': 'Kitchen'}]
    got = [r['label'] for r in irc.canonical_order(rooms)]
    # enclosed heated (larger first), garage, then open: porch before deck
    assert got == ['Kitchen', 'Bedroom', 'Garage', 'Front Porch', 'Rear Deck']
    assert [r['label'] for r in irc.canonical_order(rooms[::-1])] == got


# ── item 4: porch guard height follows the foundation setting ───────────────

def _porch_scene():
    return [{'type': 'room', 'id': 'm', 'x': 0, 'y': 0, 'w': 336, 'h': 480, 'label': 'Main'},
            {'type': 'room', 'id': 'p', 'x': 0, 'y': -120, 'w': 180, 'h': 120,
             'label': 'Front Porch'}]


@pytest.mark.parametrize('foundation,sev', [('posts', 'WARN'), ('footer_block', 'WARN'),
                                            ('slab', 'OK'), ('concrete_wall', 'OK')])
def test_porch_guard_depends_on_the_foundation_setting(foundation, sev):
    # Height is assumed (no posts drawn, not a deck project). Over 30" is a
    # WARN asking for the porch height; 30" or under stays OK (not required).
    rep = _run(_porch_scene(), building_type='building', foundation_type=foundation)
    row = _rows(rep, 'Guard R312.1.1')[0]
    assert row.location == 'Front Porch' and row.severity == sev
    assert 'assumed at the first-floor level' in row.check
    if sev == 'WARN':
        assert row.required.startswith('height assumed ') and row.required.endswith(
            ' - set Deck height in the room properties')
        assert 'none drawn' in row.provided
    else:
        assert row.provided == 'not required'


def test_assumed_porch_height_uses_the_actual_value_in_the_text():
    # Posts foundation, default post/beam/joist: 54.5" assumed first-floor level.
    row = _rows(_run(_porch_scene(), foundation_type='posts'), 'Guard R312.1.1')[0]
    assert row.severity == 'WARN'
    assert row.required == 'height assumed 54.5" - set Deck height in the room properties'
    # Footer and block: crawl 30" + 2x10 floor (9.25 + 0.75) = 40".
    row = _rows(_run(_porch_scene(), foundation_type='footer_block',
                     joist_size='2x10'), 'Guard R312.1.1')[0]
    assert row.severity == 'WARN'
    assert row.required == 'height assumed 40" - set Deck height in the room properties'


def test_known_deck_height_without_a_guard_stays_error():
    # Posts drawn: height is known (post + beam + joist + board = 55.5").
    items = _porch_scene() + [{'type': 'post', 'id': 'p1', 'x': 0, 'y': -120, 'size': 3.5}]
    row = _rows(_run(items, post_height_ft=3.0), 'Guard R312.1.1')[0]
    assert row.location == 'Front Porch' and row.severity == 'ERROR'
    assert row.provided == 'none drawn'
    assert '55.5' in row.required and '36' in row.required
    assert 'height assumed' not in row.required


# ── item (b): Table R507.6 maximum cantilever by species ─────────────────────

# 40 psf live load row, back spans 4, 6, 8, 10, 12, 14, 16, 18 ft, in ft-in.
# None is NP. Source: 2021 IRC Table R507.6 (UpCodes, VA IRC 2021 ch. 5).
R507_6_CANT = {
    'SP': {
        '2x6':  ('1-0', '1-6', '1-5', None, None, None, None, None),
        '2x8':  ('1-0', '1-6', '2-0', '2-6', '2-3', None, None, None),
        '2x10': ('1-0', '1-6', '2-0', '2-6', '3-0', '3-4', '3-4', None),
        '2x12': ('1-0', '1-6', '2-0', '2-6', '3-0', '3-6', '4-0', '4-1'),
    },
    'DF-L': {
        '2x6':  ('1-0', '1-6', '1-4', None, None, None, None, None),
        '2x8':  ('1-0', '1-6', '2-0', '2-3', '2-0', None, None, None),
        '2x10': ('1-0', '1-6', '2-0', '2-6', '3-0', '3-3', None, None),
        '2x12': ('1-0', '1-6', '2-0', '2-6', '3-0', '3-6', '3-11', '3-11'),
    },
}
R507_6_CANT['HF'] = R507_6_CANT['SPF'] = R507_6_CANT['DF-L']
_CANT_KEYS = (4, 6, 8, 10, 12, 14, 16, 18)


def _ftin_in(text):
    ft, inch = text.split('-')
    return int(ft) * 12 + int(inch)


@pytest.mark.parametrize('species', ['SP', 'DF-L', 'HF', 'SPF'])
def test_deck_cantilever_tables_match_r507_6(species):
    tab = ct.DECK_JOIST_CANTILEVER_BY_SPECIES[species]
    for size, cols in R507_6_CANT[species].items():
        for back, cell in zip(_CANT_KEYS, cols):
            got = tab[size][back]
            if cell is None:
                assert got is None, (species, size, back)
            else:
                assert got == _ftin_in(cell), (species, size, back, got, cell)


def test_takeoff_cantilever_table_is_unchanged():
    assert ct.DECK_JOIST_CANTILEVER == {
        '2x6': 12.0, '2x8': 24.0, '2x10': 40.0, '2x12': 48.0,
    }


def _cant_fill(size, cant_in, backspan_ft, spacing=16, x=0, y=0):
    # Short side is the joist (backspan + cantilever), long side is the bay.
    span_in = backspan_ft * 12.0 + cant_in
    return {'type': 'joist_fill', 'id': f'c{x}{y}', 'x': x, 'y': y,
            'w': span_in, 'h': max(20 * 12, span_in + 12), 'spacing': spacing,
            'joist_size': size, 'direction': 'h', 'cantilever_in': cant_in}


def test_deck_cantilever_check_follows_species():
    # 2x10 at 14 ft backspan: SP allows 3-4 (40"), DF-L/HF/SPF allow 3-3 (39").
    items = [_cant_fill('2x10', 40, 14)]
    sp = _rows(_run(items, ky=_ky(lumber_species='SP'), building_type='deck',
                    joist_size='2x10'), 'Cantilever')[0]
    assert sp.severity == 'OK' and sp.required == '40.00"'
    assert 'R507.6' in sp.check and '14.0 ft backspan' in sp.check
    assert 'Southern pine' in sp.check
    dfl = _rows(_run(items, ky=_ky(lumber_species='DF-L'), building_type='deck',
                     joist_size='2x10'), 'Cantilever')[0]
    assert dfl.severity == 'ERROR' and dfl.required == '39.00"'
    assert 'Douglas fir-larch' in dfl.check


def test_deck_cantilever_missing_species_is_the_most_conservative():
    items = [_cant_fill('2x10', 40, 14)]
    row = _rows(_run(items, ky=_ky(), building_type='deck', joist_size='2x10'),
                'Cantilever')[0]
    assert row.severity == 'ERROR' and row.required == '39.00"'
    assert 'most conservative' in row.check


def test_deck_cantilever_np_is_error():
    # 2x10 DF-L: 16 ft backspan is NP (SP still allows 3-4).
    items = [_cant_fill('2x10', 24, 16)]
    row = _rows(_run(items, ky=_ky(lumber_species='DF-L'), building_type='deck',
                     joist_size='2x10'), 'Cantilever')[0]
    assert row.severity == 'ERROR'
    assert row.required == 'not permitted (Table R507.6)'
    sp = _rows(_run(items, ky=_ky(lumber_species='SP'), building_type='deck',
                    joist_size='2x10'), 'Cantilever')[0]
    assert sp.severity == 'OK' and sp.required == '40.00"'


def test_deck_cantilever_interpolates_and_does_not_extrapolate():
    assert ct.max_deck_cantilever_in('2x12', 17, 'SP') == 48.5   # 4-0 and 4-1
    assert ct.max_deck_cantilever_in('2x6', 3, 'SP') is None
    assert ct.max_deck_cantilever_in('2x12', 19, 'SP') is None
    items = [_cant_fill('2x12', 48.5, 17)]
    row = _rows(_run(items, ky=_ky(lumber_species='SP'), building_type='deck',
                     joist_size='2x12'), 'Cantilever')[0]
    assert row.severity == 'OK' and row.required == '48.50"'
