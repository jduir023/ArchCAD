# -*- coding: utf-8 -*-
"""
DennCad round 7 (CQ, Nov 28 2026 1:54 AM) on top of int-r7 b824acd, from
GC's estimator audit of int-r6 (FIX-LIST-for-CodeQueen-2026-11-28).

1) Corner bead per outside drywall corner, not per wall.
2) Siding corner posts on the building's corners (every floor), plus an
   inside corner post at a re-entrant corner.
3) A wall drawn twice is one wall, with a warning.
4) Crossing (+) walls are two wall-Ts.
5) Corner 3 studs, free end 1, a wall-T keeps the layout stud.
6) Snap at half the wall thickness + 1"; near misses and overruns warn.
7) Openings in a non-bearing partition get non-bearing framing.
8) Pole barn: posts round up, girts by the real bay, bands both faces,
   gable cut sheets + 4 extra (r8: full-length gable sheets + 2 spares),
   post holes, knee braces.
9) 10% waste where it was missing, except metal roof sheets.
Held (switch only, behaviour unchanged): pole barn header girts under
6 ft, sills per window, metal roof sheet waste.

Run:  python test_r7_cq_items.py   (or: python -m pytest test_r7_cq_items.py)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import estimator as E  # noqa: E402
from estimator import MaterialEstimator, EstimatorSettings  # noqa: E402
import test_material_list_format as F  # noqa: E402
import test_takeoff_accuracy as T  # noqa: E402

M = MaterialEstimator()


def W(x1, y1, x2, y2, **k):
    return dict(type='wall', x1=x1, y1=y1, x2=x2, y2=y2, **k)


RECT = [W(0, 0, 384, 0), W(384, 0, 384, 288), W(384, 288, 0, 288), W(0, 288, 0, 0)]


def _j(walls, **kw):
    return M._wall_junctions(walls, 16, **kw)


def _cuts(rep, *subs):
    """Per-opening header/sill cuts (port1g): the board lines are nested
    job-wide, the per-opening size, plies and note are in report.cut_lines."""
    return [ln for ln in rep.cut_lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _q(rep, *subs):
    return sum(float(ln.qty) for ln in _lines(rep, *subs))


_WREN = None


def wren():
    global _WREN
    if _WREN is None:
        _WREN = F.wren_report()
    return _WREN


# ── 1) corner bead ───────────────────────────────────────────────────────────

def test_corner_bead_counts_outside_drywall_corners():
    bead = _lines(wren(), 'corner bead')
    # 8 free partition ends x 2 + 5 interior corners = 21, + 10% → 24.
    assert len(bead) == 1 and int(bead[0].qty) == 24, bead
    assert '21 outside drywall corners' in bead[0].notes
    # A plain 4-wall box has only inside corners: no bead.
    box = MaterialEstimator().run([dict(w) for w in RECT], EstimatorSettings(
        include_drywall=True, ceiling_ht_ft=8))
    assert not _lines(box, 'corner bead')
    # One free-standing partition end: 2 bead corners.
    part = MaterialEstimator().run([dict(w) for w in RECT] + [W(192, 0, 192, 144)],
                                   EstimatorSettings(include_drywall=True,
                                                     ceiling_ht_ft=8, waste_pct=0))
    assert int(_q(part, 'corner bead')) == 2


# ── 2) siding corner posts ───────────────────────────────────────────────────

def test_siding_corner_posts_are_building_corners_only():
    out = _lines(wren(), 'outside corner post')
    inn = _lines(wren(), 'inside corner post')
    # 1st floor L (house + garage) 5 outside + 2nd floor box 4 = 9, + 10%.
    assert len(out) == 1 and int(out[0].qty) == 10, out
    assert '9 outside building corners' in out[0].notes
    # The re-entrant house/garage corner: 1 inside post, + 10% rounds up.
    assert len(inn) == 1 and int(inn[0].qty) == 2 and '1 inside corner' in inn[0].notes
    # Partitions do not add corner posts.
    s = dict(include_siding=True, ceiling_ht_ft=8, waste_pct=0)
    a = MaterialEstimator().run([dict(w) for w in RECT], EstimatorSettings(**s))
    b = MaterialEstimator().run([dict(w) for w in RECT] + [W(192, 0, 192, 288)],
                                EstimatorSettings(**s))
    assert int(_q(a, 'outside corner post')) == 4 == int(_q(b, 'outside corner post'))


def test_union_corners_of_an_l():
    rooms = [{'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 480},
             {'type': 'room', 'x': 240, 'y': 0, 'w': 240, 'h': 240}]
    assert M._union_corners(rooms) == (5, 1)
    assert M._union_corners(rooms[:1]) == (4, 0)


# ── 3) duplicate walls ───────────────────────────────────────────────────────

def test_a_wall_drawn_twice_is_one_wall_and_warns():
    one, two = _j(RECT), _j(RECT + [W(0, 0, 384, 0)])
    for k in ('field', 'ext_corners', 'tees', 'ends', 'copies'):
        assert one[k] == two[k], k
    assert any('drawn 2 times' in m for m in two['warnings'])
    s = dict(include_walls=True, waste_pct=0)
    rep = MaterialEstimator().run([dict(w) for w in RECT + [W(0, 0, 384, 0)]],
                                  EstimatorSettings(**s))
    plain = MaterialEstimator().run([dict(w) for w in RECT], EstimatorSettings(**s))
    assert _q(rep, 'stud ×') == _q(plain, 'stud ×')
    assert any('drawn 2 times' in m for m in rep.warnings)
    # The same wall listed again for an undrawn upper floor is a copy of
    # the plan (counted twice), not a duplicate.
    j = _j(RECT * 2)
    assert j['copies'] == 2 and not j['warnings']


# ── 4) crossings ─────────────────────────────────────────────────────────────

def test_crossing_walls_are_two_tees():
    plus = _j(RECT + [W(192, 0, 192, 288), W(0, 144, 384, 144)])
    assert plus['crossings'] == 1 and plus['tees'] == 4 + 2
    free = _j(RECT + [W(192, 48, 192, 240), W(48, 144, 336, 144)])
    assert free['crossings'] == 1 and free['tees'] == 2 and free['ends'] == 4
    # Two partitions meeting one through wall from both sides: 2 Ts there.
    both = _j(RECT + [W(192, 0, 192, 288), W(0, 144, 192, 144), W(192, 144, 384, 144)])
    assert both['tees'] == 2 + 2 + 2
    # Wren's 1st floor partitions cross at (12, 48).
    stud = _lines(wren(), 'stud ×')[0]
    assert '42 at wall-T (3 studs each)' in stud.notes, stud.notes


# ── 5) corner 3, end 1, T keeps the layout stud ──────────────────────────────

def test_stud_packages():
    a = _j(RECT)
    assert (a['field'], a['ext_corners']) == (80, 4)
    assert M._STUDS_CORNER == 3 and M._STUDS_END == 1 and M._STUDS_TEE == 3
    # A T at mid-wall keeps the layout: the field is every wall's own field.
    t = _j(RECT + [W(192, 0, 192, 288)])
    assert t['field'] == 80 + 17 and t['tees'] == 2
    # A straight splice keeps its layout stud: same studs as one wall.
    split = _j([W(0, 0, 192, 0), W(192, 0, 384, 0)] + RECT[1:])
    tot = lambda j: (j['field'] + 3 * (j['ext_corners'] + j['int_corners'] + j['tees'])  # noqa: E731
                     + j['ends'] + j['splices'])
    assert split['splices'] == 1 and tot(split) == tot(a) == 92
    stud = _lines(wren(), 'stud ×')[0]
    # qb-r10 item 11: 346 field + 27 corners + 15 interior corners + 42 T +
    # 8 ends + 36 king + 34 jack = 508, + 10% → 559 (was 334 field, 60 king,
    # 56 jack = 542 → 597 before the 8 bad openings went unframed).
    # qb-r10 item 13 (rows by RO): the 42" door (43" RO > 3'-6") gets 2 more
    # kings and the 60" window (61" RO > 5 ft) 2 more jacks: 38 + 36 → 512,
    # + 10% → 564.
    # qb-r12: 10 more jacks from max(NJ, r10): 38 + 46 → 522, + 10% → 575.
    # port1h: the 46 jacks are cut to length, on the cripple and jack lines;
    # the stud line keeps the rest: 575 - ceil(46 x 1.1) = 524.
    import math
    jacks = sum(int(c.qty) for c in wren().cut_lines if 'jack stud' in c.description)
    # OWNER6 (GC-OWNER4 P0-H3): jacks are full studs in the stud line again and
    # cripples come from the field count (the field is not reduced at openings,
    # 346 -> 369): no cut-jack lines.
    # OWNER7 (GC re-check): 1 king a side at the 48 in. window (36 kings): 598.
    assert jacks == 0 and int(stud.qty) == 598, stud
    assert stud.notes.startswith('369 field + 27 at exterior corners (3 studs each) + '
                                 '15 at interior corners (3 studs each)'), stud.notes
    assert '8 at ends (1 stud each)' in stud.notes


# ── 6) snap tolerance ────────────────────────────────────────────────────────

def test_snap_is_half_the_wall_plus_an_inch_and_near_misses_warn():
    thick = [dict(w, wall_type='exterior_8') for w in RECT]
    j = _j(thick + [W(192, 3.6, 192, 288)])       # to the face of a 2x8 wall
    assert j['tees'] == 2 and j['ends'] == 0 and not j['warnings']
    gap = _j(RECT + [W(192, 4, 192, 288)])         # 4" short of a 2x4 wall
    assert gap['ends'] == 1 and any('stops 4" short' in m for m in gap['warnings'])
    over = _j([W(-6, 0, 390, 0), W(384, -6, 384, 294), W(390, 288, -6, 288),
               W(0, 294, 0, -6)])
    assert over['ext_corners'] == 4 and over['ends'] == 0
    assert any('runs 6" past' in m for m in over['warnings'])
    warns = [m for m in wren().warnings if 'short of the next wall' in m]
    assert len(warns) == 5 and all('12" short' in m for m in warns), warns


# ── 7) non-bearing partitions ────────────────────────────────────────────────

TWO = [{'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 240, 'label': 'Living'},
       {'type': 'room', 'x': 240, 'y': 0, 'w': 240, 'h': 240, 'label': 'Bedroom'},
       # qb-r10 item 11: rotated 90 so it runs along the x=240 partition
       # (unrotated it ran across it and is now warned, not framed).
       {'type': 'door', 'x': 240, 'y': 120, 'width': 32, 'height': 80, 'rotation': 90}]


def _one_story(**kw):
    return T._settings([], num_stories=1, **kw)


def test_door_in_a_top_floor_partition_under_trusses_is_non_bearing():
    rep = MaterialEstimator().run([dict(i) for i in TWO], _one_story())
    flat = _cuts(rep, 'flat header', 'non-bearing')
    assert len(flat) == 1 and int(flat[0].qty) == 1, flat
    assert not _cuts(rep, 'header', '(door)', '2x6')
    stick = MaterialEstimator().run([dict(i) for i in TWO], _one_story(roof_framing='stick'))
    assert not _cuts(stick, 'flat header') and _cuts(stick, '2x6 header', '(door)')
    marked = [dict(i) for i in TWO] + [W(240, 0, 240, 240, bearing=True)]
    w = M._opening_host(TWO[2], marked[-1:])
    assert M._wall_is_bearing(w, 1, _one_story())
    # Wren: the interior doors are under the 2nd floor: left bearing.
    assert not _cuts(wren(), 'flat header')


# ── 8) pole barn ─────────────────────────────────────────────────────────────

def _barn(**kw):
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'},
             {'type': 'door', 'x': 60, 'y': 0, 'width': 36, 'height': 80},
             {'type': 'door', 'x': 180, 'y': 0, 'width': 144, 'height': 120},
             {'type': 'window', 'x1': 0, 'y1': 120, 'x2': 0, 'y2': 156, 'height': 36}]
    s = dict(building_type='pole_barn', pb_col_height_ft=16, pb_col_spacing_ft=8,
             pb_truss_spacing_ft=8, include_roofing=True,
             building_sections=[{'label': 'Barn', 'width_ft': 30, 'length_ft': 40}])
    s.update(kw)
    return MaterialEstimator().run(items, EstimatorSettings(**s))


def test_pole_barn_posts_round_up_and_girts_follow_the_bay():
    rep = _barn()
    # 2x6 + 2x5 - 4 = 18 grid posts, less the one at 270" inside the 144"
    # overhead door (180" to 324"): qb-gc3 fix 3.
    # OWNER7 (GC re-check): the 8 ft grid (2 x 6 + 2 x 5 - 4 = 18) loses the two
    # posts inside the 144 in. overhead door: 16 columns.
    assert int(_q(rep, 'column ×')) == 16
    girts = _lines(rep, '2x4 ×', 'lumber')
    assert [ln.description for ln in girts] == ["2x4 × 8' lumber"]
    assert 'one per bay' in girts[0].notes


def test_pole_barn_bands_both_faces():
    rep = _barn()
    bands = _lines(rep, 'band (truss carrier)')
    assert bands and all('size per supplier/pe' in ln.notes.lower() for ln in bands)
    assert all(ln.section == 'Bands' for ln in bands)
    # 4 runs of 40 ft (2 eave walls x 2 faces), splices on the 8 ft posts.
    got = {ln.description: int(ln.qty) for ln in bands}
    assert got == {"Band (truss carrier) × 8'": 5, "Band (truss carrier) × 16'": 9}, got
    assert '160 lf' in bands[0].notes
    sized = _barn(pb_band_size='2x12')
    assert "\n9-2x12x16\n" in sized.render_list()


def test_pole_barn_wall_metal_gables_and_extra_sheets():
    rep = _barn()
    # r8 (owner's pick 11/28 3:32 AM CT): eave walls 2 x ceil(40 / 3) = 28
    # full-height, gable-end sheets full length (192" + rise), 2 spares.
    # qb-gc3 owner default D: the sheet is the 16 ft wall height, 192".
    full = _lines(rep, 'metal wall panel (3')
    assert int(full[0].qty) == 28 and '28 full-height sheets' in full[0].notes
    ends = {ln.description: int(ln.qty) for ln in _lines(rep, 'gable end')}
    # OWNER7 (GC re-check): the sheet deducts the overhead door: 3 each at
    # 252/240/228/216, 4 at 204, plus 4 over-door sheets (121/109/97/85).
    want = {f'Metal wall panel, gable end × {192 + n}"': 3 for n in (60, 48, 36, 24)}
    want['Metal wall panel, gable end × 204"'] = 4
    want.update({f'Metal wall panel, gable end × {n}" (over the overhead door)': 1
                 for n in (121, 109, 97, 85)})
    assert ends == want, ends
    assert not _lines(rep, 'gable cut')
    spare = _lines(rep, 'wall panel, spare')
    assert int(spare[0].qty) == 2 and 'spares' in spare[0].notes.lower()
    text = rep.render_list()
    # the 2 spares ride at the longest gable sheet (252"): 3 + 2 = 5 (owner ruling
    # via GC, Dec 6 2026 10:42 PM CT)
    assert '\n28@192"\n5@252"\n3@240"\n3@228"\n3@216"\n4@204"\n1@121"\n1@109"\n1@97"\n1@85"\n' in text


def test_pole_barn_post_holes_and_knee_braces():
    rep = _barn()
    holes = _lines(rep, 'post hole concrete')
    # OWNER7 (GC re-check): 16 wall posts + 2 overhead door jamb posts.
    assert int(holes[0].qty) == 18 and 'supplier/PE' in holes[0].notes
    knee = _lines(rep, 'knee brace')
    assert int(knee[0].qty) == 12 and knee[0].section == 'Bracing'
    bags = _barn(pb_hole_dia_in=24, pb_bags_per_hole=6)
    text = bags.render_list()
    assert '6-80lb bags per 24" hole x18' in text and '108-80lb bags total' in text
    low = _barn(pb_col_height_ft=10)
    assert not _lines(low, 'knee brace')


def test_pole_barn_header_switch_is_off():
    assert M._PB_GIRT_HEADERS is False
    rep = _barn()
    # qb-gc3 fix 8: door and window 2x headers nest into one line per stock.
    assert _lines(rep, '2x6 header', '(door & window)')
    assert _lines(rep, '2x12 header', 'sandwich')
    E.MaterialEstimator._PB_GIRT_HEADERS = True
    try:
        on = _barn()
    finally:
        E.MaterialEstimator._PB_GIRT_HEADERS = False
    assert _lines(on, 'header girt', '(door)') and _lines(on, 'header girt', '(window)')
    assert not _lines(on, '2x6 header') and _lines(on, '2x12 header', 'sandwich')


# ── 9) waste ─────────────────────────────────────────────────────────────────

def test_waste_on_trim_trades():
    rep = wren()
    # qb-r13: unframed openings still get J-channel. qb-port1d: the 4 ft
    # story-2 stub off the rooms adds 4 lf (J-channel, starter) and 32 sqft.
    for subs, net in ((('j-channel',), 586 / 12), (('vinyl starter',), 320 / 12),
                      (('drip edge',), 192 / 10), (('housewrap / tyvek',), 2560 / 900)):
        ln = _lines(rep, *subs)[0]
        assert int(ln.qty) == M._waste_pcs(net, 10), (subs, ln.qty)
        assert '10% waste' in ln.notes
    assert '10% waste' in _lines(rep, 'ridge cap shingles')[0].notes
    assert '10% waste' in _lines(rep, 'starter strip shingle')[0].notes


def test_metal_roof_sheets_get_10_pct_waste_rounded_up():
    # Owner, Nov 28 2026 2:41 AM CT: 10% waste on metal roof sheets.
    import math
    assert M._METAL_ROOF_SHEET_WASTE_PCT == 10
    ln = _lines(_barn(), 'metal roofing (')[0]
    # 43 ft eave (40 + 2 x 1.5 ft rake overhang, GC item 25): 15 per slope.
    assert '(15-sheets @ 211")' in ln.description
    assert int(ln.qty) == math.ceil(30 * 1.10) == 33
    assert '43 ft eave' in ln.notes
    assert '10% waste' in ln.notes
    # Rounded up to whole sheets: 2 slopes x 10 = 20 -> 22; 1 slope x 7 -> 8.
    for eave, slopes, want in ((30, 2, 22), (20, 1, 8), (3, 1, 2)):
        rep = E.MaterialReport()
        M._add_metal_roof(rep, 'Roofing', eave, 120.0, slopes)
        assert rep.lines[0].qty == want, (eave, slopes, rep.lines[0].qty)
    E.MaterialEstimator._METAL_ROOF_SHEET_WASTE_PCT = 0.0
    try:
        assert int(_q(_barn(), 'metal roofing (')) == 30
    finally:
        E.MaterialEstimator._METAL_ROOF_SHEET_WASTE_PCT = 10.0


def test_one_rough_sill_per_window_unchanged():
    assert M._SILLS_PER_WINDOW == 1
    # qb-r10 item 11: 4 framed windows (5 of 9 off a wall or overlapping).
    assert sum(int(ln.qty) for ln in _cuts(wren(), 'rough sill')) == 4


# ── Wren's add-ons via CQ (2:11 AM): a) hyphens, b) symbol order, c) deck boards

_DASH = ('\u2013', '\u2014')


def _outputs(rep):
    return {'list': rep.render_list(), 'csv': rep.to_csv(), 'text': rep.to_plain_text()}


def test_a_no_en_or_em_dash_in_any_estimator_output():
    reps = list(F._scenarios()) + [('barn_sample', _barn())]
    bad = []
    for name, rep in reps:
        for kind, text in _outputs(rep).items():
            for ch in _DASH:
                if ch in text:
                    bad.append((name, kind, hex(ord(ch)), text.count(ch)))
    assert not bad, bad
    # Only the output is cleaned: the report lines keep their names, so the
    # category keys and the 'Allowance ' lines other code matches still work.
    ent = T.entered_report(False)
    assert any(ln.description.startswith('Allowance \u2014 ') for ln in ent.lines)
    assert 'Allowance - ' in ent.to_plain_text()
    assert _barn().to_plain_text().startswith('DennCad - Material Estimate\n')


def test_a_owner_list_style_kept():
    text = wren().render_list()
    assert 'Anchor bolts\n' in text and '1/2"x10"' in text
    for line in text.splitlines():
        assert not line.startswith(('\u2013', '\u2014'))


def _wren_items():
    import json
    with open(T.ACAD, encoding='utf-8') as fh:
        return json.load(fh)['items']


def test_b_drawn_symbol_block_in_a_fixed_order_reversed_scene():
    import random
    items = _wren_items()
    run = lambda its: MaterialEstimator().run([dict(i) for i in its],
                                              T._settings(T._sections(False)))
    a = run(items)
    b = run(list(reversed(items)))
    sh = list(items)
    random.Random(7).shuffle(sh)
    c = run(sh)
    for kind in ('list', 'csv', 'text'):
        assert _outputs(a)[kind] == _outputs(b)[kind] == _outputs(c)[kind], kind
    ffe = [ln.description for ln in a.lines if ln.category.startswith('Furnishings')]
    assert ffe and ffe == [ln.description for ln in b.lines
                           if ln.category.startswith('Furnishings')]


def test_c_deck_boards_same_stock_on_both_paths():
    def boards(rep):
        return [(ln.description, ln.qty) for ln in rep.lines if 'Deck board' in ln.description]
    drawn, entered = boards(T.drawing_report()), boards(T.entered_report(False))
    assert drawn == entered == [('Rear Deck: Deck board (5.5" wide) \u00d7 12\'', 36)], (drawn, entered)
    assert boards(T.entered_report(True)) == drawn
    # The entered deck sits on the back of the house, on a ledger, as drawn.
    led = [ln.description for ln in T.entered_report(False).lines if 'ledger \u00d7' in ln.description]
    assert led == ["Rear Deck: PT 2x12 ledger \u00d7 12'"], led


def test_c_one_board_length_picker():
    sched = E.LumberSchedule([8, 10, 12, 14, 16])
    pick = MaterialEstimator._deck_board_stock
    assert (pick(sched, 11), pick(sched, 16), pick(sched, 27)) == (12, 16, 16)


# ── CQ 2:20 AM: no deck board longer than the longest stock length ──────────

_BOARD = __import__('re').compile(r"Deck board \(.*\) \u00d7 (\d+)'")


def _board_lens(rep):
    return [int(m.group(1)) for ln in rep.lines
            for m in [_BOARD.search(ln.description)] if m]


def test_no_deck_board_longer_than_20_ft_in_any_scenario():
    top = max(E.EstimatorSettings().stock_lengths_ft)
    bad = []
    for name, rep in list(F._scenarios()) + [('barn_sample', _barn())]:
        for n in _board_lens(rep):
            if n > 20 or n > top:
                bad.append((name, n))
    assert not bad, bad


def test_long_deck_runs_break_over_joists_and_stagger():
    for stocks in ([8, 10, 12, 16], [8, 10, 12, 16, 20]):
        sched = E.LumberSchedule(stocks)
        a = MaterialEstimator._deck_board_row(sched._stock, 504, 16)
        ja = [sum(c for _s, c in a[:i + 1]) for i in range(len(a) - 1)]
        b = MaterialEstimator._deck_board_row(sched._stock, 504, 16, frozenset(ja))
        jb = [sum(c for _s, c in b[:i + 1]) for i in range(len(b) - 1)]
        for row, joints in ((a, ja), (b, jb)):
            assert all(S <= max(stocks) and c <= S * 12 for S, c in row)
            assert abs(sum(c for _s, c in row) - 504) < 0.1      # covers the run
            assert all(j % 16 == 0 for j in joints)              # joints on joists
            assert sum(S * 12 for S, _c in row) - 504 < 48       # under 4 ft off-cut a row
        assert ja and jb and not set(ja) & set(jb)               # staggered
    assert 20 in [S for S, _c in a]


def test_kyle2_deck_boards_split_with_butt_joint_joists():
    import json
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kyle2.acad'),
              encoding='utf-8') as fh:
        k = json.load(fh)['items']
    rep = MaterialEstimator().run([dict(i) for i in k],
                                  EstimatorSettings(foundation_type='concrete_wall'))
    boards = [(n, ln.qty) for ln in rep.lines
              for n in _board_lens(type('R', (), {'lines': [ln]})())]
    assert boards and max(n for n, _q in boards) <= 16, boards
    need = 12710
    have = sum(n * q for n, q in boards)
    assert need <= have <= need * 1.05, have
    assert _lines(rep, 'butt-joint joist')


# ── CQ 2:26 AM: takeoff floor joists by lumber species (cp-r8 tables) ───────

def test_takeoff_lumber_species_default_is_sp():
    assert EstimatorSettings().lumber_species == 'SP'
    assert M._lumber_species(EstimatorSettings()) == 'SP'
    assert M._lumber_species(EstimatorSettings(lumber_species='')) == 'SP'
    assert M._lumber_species(EstimatorSettings(lumber_species='spruce-pine-fir')) == 'SPF'


def test_takeoff_floor_joist_by_species_same_span():
    import inspect
    from code_tables import min_floor_joist
    # The takeoff reads cp-r8's R502.3.1(2) No. 2 tables, not the legacy one.
    assert 'FLOOR_JOIST_SPANS' not in inspect.getsource(E.MaterialEstimator)
    sp = M._takeoff_floor_joist(15.0, 16, EstimatorSettings())
    spf = M._takeoff_floor_joist(15.0, 16, EstimatorSettings(lumber_species='SPF'))
    assert (sp, spf) == (min_floor_joist(15.0, 16, 'SP'), min_floor_joist(15.0, 16, 'SPF'))
    # 2021 IRC R502.3.1(2) No. 2 at 16 in.: 2x10 SP 14-0, SPF 15-5. On the
    # same 15 ft span the species changes the joist, and SP is the deeper one:
    # in these tables SPF is never deeper than SP at any span or spacing.
    assert (sp, spf) == ('2x12', '2x10')
    D = {'2x6': 1, '2x8': 2, '2x10': 3, '2x12': 4, '2x12+': 5}
    for spacing in (12, 16, 19.2, 24):
        for tenth in range(40, 260):
            a = M._takeoff_floor_joist(tenth / 10, spacing, EstimatorSettings(lumber_species='SPF'))
            b = M._takeoff_floor_joist(tenth / 10, spacing, EstimatorSettings())
            assert D[a] <= D[b], (tenth / 10, spacing, a, b)


def test_takeoff_girder_lines_follow_species():
    # Kyle2's 30 ft crawl-space span with 2x10 @ 16": SP (14-0) needs two
    # girder lines, SPF (15-5) one, as the legacy table gave.
    s_sp = EstimatorSettings(foundation_type='concrete_wall')
    s_spf = EstimatorSettings(foundation_type='concrete_wall', lumber_species='SPF')
    # qb-gc3 owner default B: one center beam up to 40 ft either species;
    # SP warns that the 15 ft bay is past the 2x10 table (see the takeoff).
    assert M._floor_beam_lines(360, '2x10', 16, s_sp) == 1
    assert M._floor_beam_lines(360, '2x10', 16, s_spf) == 1
    # Past 40 ft the joist table count stands.
    assert M._floor_beam_lines(492, '2x10', 16, s_sp) == 2
    # Wren's 28 ft: 14 ft bays fit SP 2x10, one girder either way.
    assert M._floor_beam_lines(336, '2x10', 16, s_sp) == 1


# ── CQ 2:29 AM: deck cantilever from Table R507.6 by species and back span ──

def test_deck_cantilever_short_back_span_allows_less():
    import inspect
    from code_tables import max_deck_cantilever_in
    assert 'DECK_JOIST_CANTILEVER' not in inspect.getsource(E.MaterialEstimator)
    s = EstimatorSettings()
    short = M._deck_cantilever(120, 1, '2x12', s)   # 10 ft joist, one beam
    long_ = M._deck_cantilever(240, 1, '2x12', s)   # 20 ft joist, one beam
    assert short == (24.0, 24.0, 8.0)                # 2-0 at an 8 ft back span
    assert long_ == (48.0, 48.0, 16.0)               # 4-0 at a 16 ft back span
    assert short[1] < long_[1] < 48.0 + 1e-9         # the old flat cap was 48" for both
    assert short[1] == max_deck_cantilever_in('2x12', 8.0, 'SP')
    # 2x10 on two beams (8 ft bay behind the tail): 24", not the old flat 40".
    assert M._deck_cantilever(240, 2, '2x10', s)[0] == 24.0


def test_deck_cantilever_2x12_is_4_ft_1_in():
    from code_tables import max_deck_cantilever_in
    assert max_deck_cantilever_in('2x12', 18.0, 'SP') == 49.0
    cant, allowed, back = M._deck_cantilever(265, 1, '2x12', EstimatorSettings())
    assert (cant, allowed, back) == (49.0, 49.0, 18.0)
    # DF-L / HF / SPF share 3-11 at 18 ft: a 22 ft joist gets no legal tail.
    assert M._deck_cantilever(265, 1, '2x12', EstimatorSettings(lumber_species='SPF'))[0] == 0.0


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
            print(f'  FAIL  {name}\n        {exc!r}')
    print(f'\n  {len(tests) - failed}/{len(tests)} passed')
    sys.exit(1 if failed else 0)
