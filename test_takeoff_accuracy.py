# -*- coding: utf-8 -*-
"""
DennCad FAIL 6 — material takeoff within 10% of an independent hand count.

Scenario: Wren's 2026-11-27 click-through house (wren-test-house-20261127.acad):
28x40 first floor, four 2nd-floor rooms (510 sf, _story 2), attached 24x24
garage, 15x10 front porch, 11x16 rear deck, 10 doors, 9 windows, 1 bath,
House — Two Story, poured concrete wall foundation, 6/12 hip, 24" overhang.

Hand baseline (Wren, RESULTS-denncad-full-clickthrough-20261127-wren.md §3):
conditioned 1,630 sf; LVP 90 boxes; drywall ceiling 56 sheets; 3 ton HVAC;
1 toilet flange; 10 doors; 9 windows; subfloor 56 sheets (1st+2nd);
foundation 184 lf (house+garage outline); 82 shingle bundles;
vinyl siding 27-30 squares (complete envelope).
Added from Wren's int-r1 walk: roof trusses ~34 (Main 28' span x 40' = 21,
Garage 24' x 24' = 13); concrete footing + walls ~25.0 cy on 184 lf;
sill anchor bolts 38 (R403.1.6 strict, per plate, on 184 lf).
B3 (GC-A20, 2024 IRC R403.1.6): bolts per sill PIECE (<= 16 ft pieces, 2 end
bolts each, equal pieces): runs 40+28+40+4+24+24+24 -> 9+6+9+2+6+6+6 = 44.
Added from Wren's int-r2 walk (round 3): wall sheathing ~89 sheets and wall
insulation ~2,100 sf, from the walls of the rooms (exterior outline plus the
house-to-garage wall, times 8 ft per story), not from the few drawn walls.

Run:  python test_takeoff_accuracy.py      (or: python -m pytest test_takeoff_accuracy.py)
"""
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from estimator import EstimatorSettings, MaterialEstimator  # noqa: E402

WREN_HOUSE = [
    {'type': 'room', 'x': -180.0, 'y': -144.0, 'w': 336.0, 'h': 480.0, 'label': 'Main'},
    {'type': 'room', 'x': 156.0, 'y': -144.0, 'w': 288.0, 'h': 288.0, 'label': 'Garage'},
    {'type': 'room', 'x': -168.0, 'y': -264.0, 'w': 180.0, 'h': 120.0, 'label': 'Front Porch'},
    {'type': 'room', 'x': -168.0, 'y': 336.0, 'w': 132.0, 'h': 192.0, 'label': 'Rear Deck'},
    {'type': 'room', 'x': -168.0, 'y': 144.0, 'w': 156.0, 'h': 192.0, 'label': 'Bedroom 1', '_story': 2, 'elev_in': 96.0},
    {'type': 'room', 'x': 0.0, 'y': 192.0, 'w': 132.0, 'h': 144.0, 'label': 'Bedroom 3', '_story': 2, 'elev_in': 96.0},
    {'type': 'room', 'x': 24.0, 'y': -132.0, 'w': 132.0, 'h': 132.0, 'label': 'Bedroom 2', '_story': 2, 'elev_in': 96.0},
    {'type': 'room', 'x': -168.0, 'y': 60.0, 'w': 84.0, 'h': 84.0, 'label': 'Bath', '_story': 2, 'elev_in': 96.0},
    {'type': 'roof', 'x': -168.0, 'y': -132.0, 'w': 324.0, 'h': 456.0, 'label': '', 'pitch': 6},
    {'type': 'roof', 'x': 168.0, 'y': -132.0, 'w': 264.0, 'h': 276.0, 'label': '', 'pitch': 6},
    {'type': 'wall', 'x1': 12.0, 'y1': -132.0, 'x2': 12.0, 'y2': 192.0, 'wall_type': 'interior'},
    {'type': 'wall', 'x1': -168.0, 'y1': 48.0, 'x2': 156.0, 'y2': 48.0, 'wall_type': 'interior'},
    {'type': 'wall', 'x1': 108.0, 'y1': 60.0, 'x2': 108.0, 'y2': 144.0, 'wall_type': 'interior'},
    {'type': 'wall', 'x1': 24.0, 'y1': 144.0, 'x2': 132.0, 'y2': 144.0, 'wall_type': 'interior'},
    {'type': 'wall', 'x1': -168.0, 'y1': 240.0, 'x2': -132.0, 'y2': 240.0, 'wall_type': 'structural'},
    {'type': 'wall', 'x1': 156.0, 'y1': 192.0, 'x2': 156.0, 'y2': 264.0, 'wall_type': 'structural'},
    {'type': 'wall', 'x1': 240.0, 'y1': -144.0, 'x2': 336.0, 'y2': -144.0, 'wall_type': 'structural', '_story': 2, 'elev_in': 96.0},
    {'type': 'wall', 'x1': 336.0, 'y1': -144.0, 'x2': 432.0, 'y2': -144.0, 'wall_type': 'structural', '_story': 2, 'elev_in': 96.0},
    {'type': 'door', 'x': -120.0, 'y': -144.0, 'width': 36.0, 'height': 80.0, 'rotation': 0.0},
    {'type': 'door', 'x': -57.0, 'y': 48.0, 'width': 42.0, 'height': 80.0, 'rotation': 0.0},
    {'type': 'door', 'x': 12.0, 'y': 60.0, 'width': 72.0, 'height': 80.0, 'rotation': 90.0},
    {'type': 'door', 'x': 48.0, 'y': -144.0, 'width': 72.0, 'height': 80.0, 'rotation': 0.0},
    {'type': 'door', 'x': 84.0, 'y': 48.0, 'width': 72.0, 'height': 80.0, 'rotation': 0.0},
    {'type': 'door', 'x': 264.0, 'y': -144.0, 'width': 72.0, 'height': 80.0, 'rotation': 0.0},
    {'type': 'window', 'x1': -168.0, 'y1': 240.0, 'x2': -132.0, 'y2': 240.0, 'height': 36.0},
    {'type': 'window', 'x1': -96.0, 'y1': -144.0, 'x2': -48.0, 'y2': -144.0, 'height': 36.0},
    {'type': 'window', 'x1': 96.0, 'y1': -144.0, 'x2': 168.0, 'y2': -144.0, 'height': 36.0},
    {'type': 'window', 'x1': -180.0, 'y1': 96.0, 'x2': -108.0, 'y2': 96.0, 'height': 36.0},
    {'type': 'window', 'x1': 156.0, 'y1': 96.0, 'x2': 228.0, 'y2': 96.0, 'height': 36.0},
    {'type': 'window', 'x1': 360.0, 'y1': 144.0, 'x2': 432.0, 'y2': 144.0, 'height': 36.0},
    {'type': 'post', 'x': -168.0, 'y': 336.0, 'size': 3.5},
    {'type': 'post', 'x': -24.0, 'y': 336.0, 'size': 3.5},
    {'type': 'post', 'x': -168.0, 'y': 528.0, 'size': 3.5},
    {'type': 'post', 'x': -24.0, 'y': 528.0, 'size': 3.5},
    {'type': 'joist_fill', 'x': -168.0, 'y': 360.0, 'w': 120.0, 'h': 144.0, 'spacing': 16.0, 'direction': 'h', 'label': '', 'blocking_rows': 0, 'beam_size': ''},
    {'type': 'wall', 'x1': -180.0, 'y1': -252.0, 'x2': -180.0, 'y2': -192.0, 'wall_type': 'structural', '_story': 2, 'elev_in': 96.0},
    {'type': 'wall', 'x1': 444.0, 'y1': -96.0, 'x2': 444.0, 'y2': -24.0, 'wall_type': 'structural', '_story': 2, 'elev_in': 96.0},
    {'type': 'door', 'x': 60.0, 'y': 336.0, 'width': 72.0, 'height': 80.0, 'rotation': 0.0},
    {'type': 'wall', 'x1': -180.0, 'y1': -252.0, 'x2': -180.0, 'y2': -204.0, 'wall_type': 'exterior_6', '_story': 2, 'elev_in': 96.0},
    {'type': 'wall', 'x1': 444.0, 'y1': -96.0, 'x2': 444.0, 'y2': -24.0, 'wall_type': 'exterior_8', '_story': 2, 'elev_in': 96.0},
    {'type': 'door', 'x': 72.0, 'y': 336.0, 'width': 24.0, 'height': 80.0, 'rotation': 0.0},
    {'type': 'door', 'x': 120.0, 'y': 336.0, 'width': 30.0, 'height': 80.0, 'rotation': 0.0},
    {'type': 'door', 'x': 96.0, 'y': 192.0, 'width': 32.0, 'height': 80.0, 'rotation': 0.0},
    {'type': 'window', 'x1': 240.0, 'y1': 144.0, 'x2': 264.0, 'y2': 144.0, 'height': 36.0},
    {'type': 'window', 'x1': 384.0, 'y1': 144.0, 'x2': 414.0, 'y2': 144.0, 'height': 36.0},
    {'type': 'window', 'x1': 156.0, 'y1': 204.0, 'x2': 156.0, 'y2': 264.0, 'height': 36.0},
    {'type': 'fixture', 'fixture_type': 'p_wc_elong', 'x': -276.0, 'y': -216.0, 'w': 18.0, 'h': 30.0},
    {'type': 'fixture', 'fixture_type': 'toilet', 'x': -360.0, 'y': 504.0, 'w': 18.0, 'h': 30.0},
]


HAND = {
    'conditioned_sf': 1630,
    'lvp_boxes': 90,
    'drywall_ceiling_sheets': 56,
    'hvac_tons': 3,
    'toilet_flanges': 1,
    'doors': 10,
    'windows': 9,
    'subfloor_sheets': 56,
    'foundation_lf': 184,
    'shingle_bundles': 82,
    'siding_squares': (27, 30),
    'roof_trusses': 34,
    'concrete_cy': 25.0,
    'anchor_bolts': 44,          # B3 GC-A20 per sill piece (was 38 per plate)
    'wall_sheathing_sheets': 100,   # OWNER7 (GC re-check): OSB 100 is right (hand was 89, missed the siding band)
    'wall_insulation_sf': 2100,
}

ACAD = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    'test_data', 'wren-test-house-20261127.acad')


def _settings(sections, **kw):
    base = dict(
        building_sections=sections, foundation_type='concrete_wall',
        post_size='4x4', crawl_space_ht_in=30.0, post_spacing_x_ft=8.0,
        post_spacing_y_ft=8.0, post_height_ft=3.0, joist_size='2x10',
        floor_system='2x10', decking_type='plywood', deck_board_width=5.5,
        waste_pct=10.0, surface_mode='walls', stud_spacing=16, stud_size='2x4',
        plate_count=2, ceiling_ht_ft=8.0, roof_pitch=6, rafter_spacing=16,
        rafter_overhang_ft=2.0, roof_framing='truss', truss_type='hip',
        truss_spacing_in=24.0, footing_dia_in=12, footing_depth_in=42,
        flooring_type='lvp', siding_type='vinyl', siding_profile='vinyl_lap4',
        roofing_type='shingles', ceiling_insul_r=30, wall_insul='R-13',
        attic_insul='batt', building_type='building', num_stories=2,
        stock_lengths_ft=[8, 10, 12, 14, 16])  # B3 GC 11:32: app default (14 ft is stock)
    for name in EstimatorSettings.__dataclass_fields__:
        if name.startswith('include_'):
            base[name] = True
    base.update(kw)
    return EstimatorSettings(**base)


def _sections(with_story):
    out = []
    for it in WREN_HOUSE:
        if it['type'] != 'room':
            continue
        sec = {'label': it['label'], 'width_ft': it['w'] / 12.0,
               'length_ft': it['h'] / 12.0}
        if with_story and it.get('_story') is not None:
            sec['story'] = it['_story']
        out.append(sec)
    return out


def _opening_w(w):
    if w.get('width'):
        return float(w['width'])
    return math.hypot(w['x2'] - w['x1'], w['y2'] - w['y1'])


def drawing_report():
    return MaterialEstimator().run([dict(i) for i in WREN_HOUSE],
                                   _settings(_sections(False)))


def entered_report(with_story=True):
    s = _settings(_sections(with_story))
    doors = [i for i in WREN_HOUSE if i['type'] == 'door']
    wins = [i for i in WREN_HOUSE if i['type'] == 'window']
    s.door_specs = [{'width_in': float(d['width']), 'height_in': float(d['height']),
                     'qty': 1} for d in doors]
    s.window_specs = [{'width_in': _opening_w(w), 'height_in': float(w['height']),
                       'qty': 1} for w in wins]
    s.door_count, s.window_count = len(doors), len(wins)
    return MaterialEstimator().run([], s)


def _q(rep, *subs):
    return sum(float(ln.qty) for ln in rep.lines
               if all(x in ln.description.lower() for x in subs))


def _q8(rep, *subs):
    """Sheets as 4x8 equivalents: a '(4x10 sheet)' line counts 10/8 each."""
    tot = 0.0
    for ln in rep.lines:
        if all(x in ln.description.lower() for x in subs):
            m = re.search(r'\(4x(\d+) sheet\)', ln.description)
            tot += float(ln.qty) * (int(m.group(1)) / 8.0 if m else 1.0)
    return tot


def _first(rep, *subs):
    for ln in rep.lines:
        if all(x in ln.description.lower() for x in subs):
            return ln
    return None


def key_lines(rep):
    lvp = _first(rep, 'lvp flooring')
    hvac = _first(rep, 'ton heat pump')
    sill = _first(rep, 'mudsill')
    ins = _first(rep, 'batt insulation', 'r-13')
    return {
        'conditioned_sf': float(re.match(r'(\d+)', lvp.notes).group(1)),
        'lvp_boxes': _q(rep, 'lvp flooring'),
        # port1f: counted in 4x8 equivalents (the sheets may be 4x10 or 4x12).
        'drywall_ceiling_sheets': _q8(rep, 'drywall ceiling'),
        'hvac_tons': float(re.search(r'\((\d+) ton', hvac.description).group(1)),
        # Allowance 'Toilet flange' plus a drawn toilet's '3" PVC closet flange'.
        'toilet_flanges': _q(rep, 'flange'),
        'doors': _q(rep, 'pre-hung door unit'),
        'windows': _q(rep, 'window unit'),
        'subfloor_sheets': _q(rep, 'subfloor sheet'),
        'foundation_lf': float(re.match(r'(\d+) lf', sill.notes).group(1)),
        'shingle_bundles': _q(rep, 'architectural shingles'),
        'siding_squares': _q(rep, 'vinyl siding'),
        'roof_trusses': (sum(float(ln.qty) for ln in rep.lines
                             if ln.unit == 'each' and ('roof truss' in ln.description.lower()
                                                       or 'gable-end truss' in ln.description.lower()))),
        'concrete_cy': _q(rep, 'footing + walls'),
        'anchor_bolts': sum(float(ln.qty) for ln in rep.lines
                            if 'anchor' in ln.description.lower()
                            and '1/2"' in ln.description
                            and 'post base' not in ln.description.lower()
                            and 'wet concrete' not in ln.description.lower()),
        'wall_sheathing_sheets': _q(rep, 'osb wall sheathing'),
        'wall_insulation_sf': float(re.match(r'(\d+) sqft', ins.notes).group(1)),
    }


def off_pct(app, hand):
    if isinstance(hand, tuple):
        lo, hi = hand
        if lo <= app <= hi:
            return 0.0
        ref = lo if app < lo else hi
        return (app - ref) / ref * 100.0
    return (app - hand) / hand * 100.0


# qb-r13: unframed openings still list their unit, hardware and casing;
# only the framing is skipped. Drawing-path unit counts match HAND.
HAND_DRAWN = dict(HAND)


def _assert_within_10(rep, path, hand=HAND):
    bad = []
    for key, app in key_lines(rep).items():
        pct = off_pct(app, hand[key])
        if abs(pct) > 10.0:
            bad.append(f'{key}: app {app:g} vs hand {hand[key]} ({pct:+.1f}%)')
    assert not bad, f'{path} path over 10%: ' + '; '.join(bad)


# ── The bar: both paths, every hand-count line ───────────────────────────────

def test_drawing_path_within_10pct_of_hand():
    _assert_within_10(drawing_report(), 'drawing', HAND_DRAWN)


def test_entered_path_with_story_rows_within_10pct_of_hand():
    _assert_within_10(entered_report(with_story=True), 'entered')


def test_entered_path_untagged_rows_within_10pct_of_hand():
    # Today's size rows carry no story: Bedroom/Bath rows that fit on Main
    # are read as the upper floor of a two-story house.
    _assert_within_10(entered_report(with_story=False), 'entered (untagged)')


# ── Root causes, pinned one by one ───────────────────────────────────────────

def test_rooms_times_stories_no_longer_double_counts():
    k = key_lines(drawing_report())
    assert k['conditioned_sf'] == 1630, k['conditioned_sf']
    assert k['doors'] == 10 and k['windows'] == 9, (k['doors'], k['windows'])


def test_garage_porch_deck_are_not_conditioned_area():
    rooms = [r for r in WREN_HOUSE if r['type'] == 'room' and not r.get('_story')]
    rep = MaterialEstimator().run(rooms, _settings([], num_stories=1))
    k = key_lines(rep)
    assert k['conditioned_sf'] == 1120, k['conditioned_sf']    # Main only
    assert k['hvac_tons'] == 2
    assert k['foundation_lf'] == 184                           # house + garage
    assert k['subfloor_sheets'] == math.ceil(1120 * 1.1 / 32)  # not garage/deck


def test_entered_garage_row_adds_no_lvp_but_an_addition_does():
    def lvp(rows):
        rep = MaterialEstimator().run([], _settings(rows, num_stories=1))
        return _q(rep, 'lvp flooring')
    main = {'label': 'Main', 'width_ft': 24.0, 'length_ft': 32.0}
    garage = {'label': 'Garage', 'width_ft': 20.0, 'length_ft': 22.0}
    addition = {'label': 'Addition', 'width_ft': 20.0, 'length_ft': 22.0}
    alone = lvp([main])
    assert lvp([main, garage]) == alone, (lvp([main, garage]), alone)
    assert lvp([main, addition]) > alone, (lvp([main, addition]), alone)


def test_foundation_and_roof_follow_the_outline_not_the_box():
    est = MaterialEstimator()
    main = {'x': 0, 'y': 0, 'w': 336, 'h': 480}
    garage = {'x': 336, 'y': 0, 'w': 288, 'h': 288}
    area, perim, edges = est._rect_union([main, garage])
    assert round(area) == 1696 and round(perim) == 184 and len(edges) == 6
    # A court fully enclosed by rooms is filled, not counted as more wall.
    ring = [{'x': 0, 'y': 0, 'w': 360, 'h': 120}, {'x': 0, 'y': 240, 'w': 360, 'h': 120},
            {'x': 0, 'y': 120, 'w': 120, 'h': 120}, {'x': 240, 'y': 120, 'w': 120, 'h': 120}]
    area, perim, _e = est._rect_union(ring)
    assert round(area) == 900 and round(perim) == 120


def test_entered_rows_make_one_footprint_not_stacked_boxes():
    k = key_lines(entered_report(with_story=True))
    assert k['foundation_lf'] == 184, k['foundation_lf']
    assert k['subfloor_sheets'] <= 60, k['subfloor_sheets']


def test_basement_story_zero_is_kept_and_not_an_above_grade_floor():
    est = MaterialEstimator()
    assert est._story_of({'_story': 0}) == 0
    assert est._story_of({'story': 0}) == 0
    assert est._story_of({}) == 1
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 288, 'h': 384, 'label': 'Main'},
             {'type': 'room', 'x': 0, 'y': 0, 'w': 288, 'h': 384, 'label': 'Basement',
              '_story': 0}]
    rep = est.run(items, _settings([], num_stories=1))
    k = key_lines(rep)
    assert k['conditioned_sf'] == 768 * 2, k['conditioned_sf']   # main + basement once
    assert k['foundation_lf'] == 112                            # basement adds no outline
    # Two stories with an undrawn upper floor: main repeats, the basement does not.
    rep2 = est.run([dict(i) for i in items], _settings([], num_stories=2))
    assert key_lines(rep2)['conditioned_sf'] == 768 * 3


def test_undrawn_upper_floor_still_repeats_the_first():
    one = MaterialEstimator().run([], _settings(
        [{'label': 'Main', 'width_ft': 24, 'length_ft': 32}], num_stories=1))
    two = MaterialEstimator().run([], _settings(
        [{'label': 'Main', 'width_ft': 24, 'length_ft': 32}], num_stories=2))
    assert key_lines(two)['conditioned_sf'] == 2 * key_lines(one)['conditioned_sf']
    # The entered door/window rows are the whole-house schedule, not per floor.
    assert key_lines(two)['doors'] == key_lines(one)['doors']


def test_room_drawn_inside_main_on_same_floor_is_not_added():
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 288, 'h': 384, 'label': 'Main'},
             {'type': 'room', 'x': 0, 'y': 0, 'w': 144, 'h': 144, 'label': 'Kitchen'}]
    rep = MaterialEstimator().run(items, _settings([], num_stories=1))
    assert key_lines(rep)['conditioned_sf'] == 768


def test_named_bath_sets_the_plumbing_count():
    k = key_lines(drawing_report())
    assert k['toilet_flanges'] == 1


def test_deck_joist_fill_is_deck_framing_not_house_subfloor():
    rep = drawing_report()
    assert _first(rep, 'rear deck', 'deck board') is not None
    assert _q(rep, 'subfloor sheet') == math.ceil(1120 * 1.1 / 32) + math.ceil(510 * 1.1 / 32)


def test_wren_acad_file_drawing_path_within_10pct_of_hand():
    # The saved click-through drawing itself, every item and all 49 fixtures.
    import json
    with open(ACAD, encoding='utf-8') as fh:
        items = json.load(fh)['items']
    rep = MaterialEstimator().run(items, _settings(_sections(False)))
    _assert_within_10(rep, 'wren .acad drawing', HAND_DRAWN)


def test_trusses_span_the_house_and_the_garage_not_the_box():
    rep = drawing_report()
    spans = {ln.description.split("'")[0] for ln in rep.lines
             if ln.unit == 'each' and 'truss' in ln.description.lower()
             and ("roof truss" in ln.description.lower()
                  or 'gable-end truss' in ln.description.lower())}
    assert spans == {'28', '24'}, spans
    assert key_lines(rep)['roof_trusses'] == 34


def test_drawn_toilet_flange_replaces_the_allowance_flange():
    rep = drawing_report()
    assert _first(rep, 'closet flange') is not None
    assert _first(rep, 'allowance', 'toilet flange') is None
    assert key_lines(rep)['toilet_flanges'] == 1


def test_anchor_bolts_for_plate_matches_prince_formula():
    # max(2, ceil((L - 2) / 6) + 1): ends 12 in in, 6 ft o.c. max.
    from estimator import anchor_bolts_for_plate
    want = {0: 0, 1: 2, 3: 2, 8: 2, 8.5: 3, 9: 3, 14: 3, 20: 4, 24: 5,
            28: 6, 30: 6, 50: 9, 56: 10, 116: 20}
    got = {k: anchor_bolts_for_plate(k) for k in want}
    assert got == want, got


def test_kyle2_anchor_bolts_are_prince_strict_66():
    import json
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kyle2.acad')
    if not os.path.exists(path):
        return
    with open(path, encoding='utf-8') as fh:
        items = json.load(fh)['items']
    for fd in ('concrete_wall', 'footer_block', 'slab'):
        rep = MaterialEstimator().run([dict(i) for i in items],
                                      EstimatorSettings(foundation_type=fd))
        # B3 GC-A20: per sill piece (<= 16 ft), was 66 per wall plate.
        assert key_lines_bolts(rep) == 92, (fd, key_lines_bolts(rep))  # OWNER6: anchors per 16 ft stock piece (GC home J-bolts 49)


def key_lines_bolts(rep):
    return sum(float(ln.qty) for ln in rep.lines
               if 'anchor' in ln.description.lower() and '1/2"' in ln.description
               and 'post base' not in ln.description.lower()
               and 'wet concrete' not in ln.description.lower())


if __name__ == '__main__':
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith('test_') and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f'  PASS  {name}')
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f'  FAIL  {name}\n        {exc}')
    print(f'\n  {len(tests) - failed}/{len(tests)} passed')
    sys.exit(1 if failed else 0)
