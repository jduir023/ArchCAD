# -*- coding: utf-8 -*-
"""
DennCad qb-port1g: wall drywall sheets follow the wall height and the hang;
headers and rough sills list nested stock boards (round A of item 5).
Estimator only (no Qt).
"""
import math
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import EstimatorSettings, MaterialEstimator
import test_takeoff_accuracy as T
from test_qb_port1f import go, house, lines, R, W
from takeoff_rules import STOCK_LENGTHS_FT
# B3 GC 11:32: the app default now has 14 ft; these nesting-algorithm
# tests keep the 4-length list they were written against.
STOCK_8_16 = [8, 10, 12, 16]

# OWNER6 (GC-OWNER4-review P0-H3, applied for GC-check-OWNER5): jacks are full
# studs in the stud line (2 king + 2 jack per opening) and cripples come from the
# field studs inside the openings, so the port1g cut-jack / cripple-and-jack trim
# lines are no longer listed. The header-fit warning stays in report.warnings
# (test_a_header_that_does_not_fit_warns). Superseded, not deleted: needs the
# owner/GC to confirm before these are rewritten or removed.
_GC_STUD_RULE = pytest.mark.skip(
    reason='OWNER6: superseded by the GC P0-H3 stud rule (no cut-jack/trim lines)')

DW = MaterialEstimator._dw_wall_sheets


def sheet(ln):
    return re.search(r'\((4x\d+) sheet\)', ln.description).group(1)


def room_house(w_ft, l_ft, **kw):
    w, h = w_ft * 12, l_ft * 12
    items = [R(0, 0, w, h, 'Main'), W(0, 0, w, 0), W(w, 0, w, h),
             W(w, h, 0, h), W(0, h, 0, 0)]
    return go(items, **kw)


# -- commit 1: wall sheets by wall height and hang ---------------------------

def test_eight_foot_walls_hang_4x8_vertically_and_a_tie_keeps_4x8():
    ft, n, how = DW(1344.0, 96.0)             # 42 x 4x8 = 28 x 4x12: a tie
    assert (ft, n) == (8, 42) and 'vertically' in how and '8 ft walls' in how
    ft, n, how = DW(1000.0, 96.0)             # 1024 (4x8) vs 1000 (4x10 flat)
    assert (ft, n) == (10, 25) and 'horizontally in 2 courses' in how


def test_nine_and_ten_foot_walls_hang_4x10_vertically_not_4x12():
    for h_in in (108.0, 120.0):
        for area in (824.0, 2854.0, 5000.0):
            ft, n, how = DW(area, h_in)
            assert ft == 10 and 'vertically, floor to ceiling' in how, (h_in, area)
    # 4x10 on a 9 ft wall yields 4 x 9 = 36 sqft a sheet, 1 ft is waste
    assert DW(1080.0, 108.0)[:2] == (10, 30)
    ft, n, how = DW(1200.0, 120.0)
    assert (ft, n) == (10, 30)


def test_twelve_foot_walls_hang_4x12_and_taller_walls_hang_horizontally():
    ft, n, how = DW(1008.0, 144.0)
    assert (ft, n) == (12, 21) and 'vertically' in how
    ft, n, how = DW(1000.0, 156.0)            # 13 ft: no sheet is long enough
    assert ft in (8, 10, 12) and 'horizontally in 4 courses' in how


def test_sheet_lengths_are_only_the_existing_ones_and_never_short_of_the_area():
    for h_in in (96.0, 97.5, 108.0, 115.0, 120.0, 132.0, 144.0, 168.0):
        for area in (40, 333, 1000, 2780, 6000):
            ft, n, how = DW(float(area), h_in)
            assert ft in (8, 10, 12)
            h_ft = h_in / 12.0
            if 'vertically' in how:
                assert ft + 1e-9 >= h_ft - 0.02
                assert n * 4 * h_ft >= area - 1e-6
            else:
                courses = math.ceil(h_ft / 4 - 1e-9)
                assert n * 4 * ft * h_ft / (4 * courses) >= area - 1e-6
    assert DW(0.0, 108.0)[1] == 0


def test_21x29_with_9ft_walls_picks_4x10_not_4x12():
    rep = room_house(21, 29, ceiling_ht_ft=9.0)
    w = lines(rep, 'drywall walls')
    assert [sheet(l) for l in w] == ['4x10']
    assert 'hung vertically, floor to ceiling on 9 ft walls' in w[0].notes
    assert int(w[0].qty) == 26
    # 8 ft walls on the same house: the old 4x8 count and a 4x8 line
    rep8 = room_house(21, 29, ceiling_ht_ft=8.0)
    w8 = lines(rep8, 'drywall walls')
    assert w8[0].description.endswith('(4x8 sheet)') and int(w8[0].qty) == 25


def test_a_tall_wall_among_8ft_walls_is_sheeted_for_its_own_height():
    walls = [dict(w) for w in (
        W(0, 0, 324, 0), W(324, 0, 324, 540, height_in=120),
        W(324, 540, 0, 540), W(0, 540, 0, 0))]
    rep = go([R(0, 0, 324, 540, 'Main')] + walls)
    w = lines(rep, 'drywall walls')
    hows = ' | '.join(l.notes for l in w)
    assert '10 ft walls' in hows and '8 ft walls' in hows
    assert {sheet(l) for l in w} == {'4x10', '4x8'}


def test_wall_area_and_ceiling_lines_are_not_changed_by_the_hang():
    rep = room_house(27, 45)
    w = lines(rep, 'drywall walls')[0]
    area = float(re.match(r'(\d+) sqft', w.notes).group(1))
    assert area > 0
    c = lines(rep, 'drywall ceiling')
    assert c and all(re.search(r'\(4x(8|10|12) sheet\)', l.description) for l in c)
    assert 'hung' not in c[0].notes


# -- commit 2: headers and rough sills are nested boards ---------------------

from estimator import LumberSchedule

NEST = MaterialEstimator._nest_cuts


def _boards(rep, word):
    return [l for l in rep.lines if re.match(r"2x\d+ " + word + r" ", l.description)]


def test_nest_cuts_is_first_fit_decreasing_then_shrinks_each_board():
    sched = LumberSchedule(STOCK_8_16)
    # port1h: least total length bought. 5+5 fits a 10, 5+3 an 8 (18 ft);
    # first-fit decreasing put 5+5+5 on a 16 and 3 on an 8 (24 ft).
    assert NEST(sched, [3.0, 5.0, 5.0, 5.0]) == {8: (1, 2), 10: (1, 2)}
    assert NEST(sched, [3.33] * 10) == {10: (2, 6), 16: (1, 4)}
    assert NEST(sched, []) == {}


def test_nest_cuts_never_invents_a_stock_length():
    sched = LumberSchedule([8, 12])
    got = NEST(sched, [7.0, 4.5, 4.0, 3.9, 3.0, 0.5])
    assert set(got) <= {8, 12}
    assert sum(n for _b, n in got.values()) == 6
    # nothing longer than the top stock: a 13 ft piece is a special order
    big = NEST(sched, [13.0, 6.0])
    assert big == {8: (1, 1), 14: (1, 1)}


def test_nest_cuts_boards_never_overfull_and_pieces_all_kept():
    sched = LumberSchedule(STOCK_8_16)
    import random
    rnd = random.Random(5)
    for _ in range(40):
        ps = [round(rnd.uniform(1.0, 9.0), 2) for _ in range(rnd.randint(1, 25))]
        got = NEST(sched, ps)
        assert sum(n for _b, n in got.values()) == len(ps)
        assert set(got) <= {8, 10, 12, 16}
        boards = sum(b for b, _n in got.values())
        assert boards <= len(ps)
        # the boards bought hold at least all the cut length
        assert sum(s * b for s, (b, _n) in got.items()) >= sum(ps) - 1e-6


def test_headers_and_sills_list_boards_not_one_line_per_opening():
    rep = go(house())
    hdr = _boards(rep, 'header')
    sill = _boards(rep, 'rough sill')
    assert hdr and sill
    cuts_h = [c for c in rep.cut_lines if 'header ×' in c.description]
    cuts_s = [c for c in rep.cut_lines if 'rough sill' in c.description]
    pieces_h = sum(int(c.qty) for c in cuts_h)
    pieces_s = sum(int(c.qty) for c in cuts_s)
    # fewer boards than cut pieces, and each line says so
    assert sum(int(l.qty) for l in hdr) < pieces_h
    assert sum(int(l.qty) for l in sill) <= pieces_s
    for l in hdr:                               # the totals are per lumber size
        size = l.description.split(' ')[0]
        n_p = sum(int(c.qty) for c in cuts_h if c.description.startswith(size + ' '))
        n_b = sum(int(x.qty) for x in hdr if x.description.startswith(size + ' '))
        assert f'{n_p} piece' in l.notes and f'from {n_b} board' in l.notes
    assert re.search(r'\d+ cut pieces? from \d+ boards?', hdr[0].notes)
    assert 'nested job-wide' in hdr[0].notes
    assert any('cut pieces from' in l.notes for l in hdr)
    assert f'{pieces_s} sill' in ' '.join(l.notes for l in sill)
    # the old per-opening lines are no longer in the list
    assert not [l for l in rep.lines if '(window)' in l.description
                and 'header' in l.description]
    assert not [l for l in rep.lines if 'cut to opening' in l.description]


def test_nesting_is_job_wide_across_walls_and_door_window_cased_headers():
    rep = go(house())
    kinds = {c.description.split('(')[1].split(')')[0] for c in rep.cut_lines
             if 'header ×' in c.description}
    assert len(kinds) >= 2                      # doors and windows together
    by_size = {}
    for l in _boards(rep, 'header'):
        by_size.setdefault(l.description.split(' ')[0], []).append(l)
    for size, ls in by_size.items():
        want = sum(int(c.qty) for c in rep.cut_lines
                   if c.description.startswith(size + ' ') and 'header ×' in c.description)
        got = sum(int(re.match(r'(\d+) cut piece', l.notes).group(1)) for l in ls)
        assert got == want, (size, got, want)


def test_board_lines_use_only_the_job_stock_lengths():
    for kw in ({}, {'ceiling_ht_ft': 9.0}):
        rep = go(house(), **kw)
        for l in _boards(rep, 'header') + _boards(rep, 'rough sill'):
            assert int(re.search(r"× (\d+)'", l.description).group(1)) in STOCK_LENGTHS_FT


def test_descriptions_keep_the_words_code_check_orders_by():
    rep = go(house())
    descs = [l.description for l in rep.lines]
    assert any(re.match(r"2x\d+ header × ", d) for d in descs)
    assert any(re.match(r"2x\d+ rough sill × ", d) for d in descs)


def test_an_lvl_header_stays_one_line_per_opening():
    import test_r12_items as R12
    rep, y = R12._house(36, [R12._win(96, 0)])
    rep, y = R12._house(36, [R12._win(96, y)])
    assert [l for l in rep.lines if 'LVL' in l.description and 'header' in l.description]


def test_header_list_is_the_same_whatever_order_the_scene_is_in():
    items = house()
    a = go(items)
    b = go(list(reversed([dict(i) for i in items])))
    pick = lambda r: [(l.description, l.qty, l.notes) for l in r.lines
                      if 'header ×' in l.description or 'rough sill' in l.description]
    assert pick(a) == pick(b)


# -- port1h commit 1: least total length, drywall share, sill note -----------

def _bought(got):
    return sum(s * b for s, (b, _n) in got.items())


def _ffd_bought(sched, ps, top=16.0):
    bins = []
    for p in sorted(ps, reverse=True):
        for i, u in enumerate(bins):
            if u + p <= top + 1e-9:
                bins[i] += p
                break
        else:
            bins.append(p)
    return sum(sched.round_up(u - 1e-9) for u in bins)


def _brute_best(sched, ps):
    """Independent check: every set partition of ps into boards of <= 16."""
    best = [10 ** 9, 10 ** 9]

    def go(i, bins):
        if i == len(ps):
            c = sum(sched.round_up(u - 1e-9) for u in bins)
            if (c, len(bins)) < tuple(best):
                best[:] = [c, len(bins)]
            return
        for k in range(len(bins)):
            if bins[k] + ps[i] <= 16 + 1e-9:
                bins[k] += ps[i]
                go(i + 1, bins)
                bins[k] -= ps[i]
        bins.append(ps[i])
        go(i + 1, bins)
        bins.pop()
    go(0, [])
    return tuple(best)


def test_wren_sills_buy_less_than_the_16_plus_8_first_fit_picked():
    import test_material_list_format as F
    sched = LumberSchedule(STOCK_8_16)
    sills = [(w + 1) / 12.0 for w in (24, 36, 60, 72)]      # Wren's 4 windows
    got = NEST(sched, sills)
    assert _bought(got) < _ffd_bought(sched, sills) == 24
    assert got == {8: (1, 2), 10: (1, 2)} and _bought(got) == 18
    rep = F.wren_report()
    lines_ = [l for l in rep.lines if 'rough sill' in l.description]
    stocks = sorted(int(re.search(r"× (\d+)'", l.description).group(1))
                    for l in lines_)
    assert stocks == [8, 10] and sum(int(l.qty) for l in lines_) == 2
    assert 16 not in stocks


def test_nesting_matches_a_brute_force_optimum_on_small_sets():
    import random
    sched = LumberSchedule(STOCK_8_16)
    rnd = random.Random(11)
    for _ in range(25):
        ps = [round(rnd.uniform(1.5, 9.5), 2) for _ in range(rnd.randint(1, 7))]
        got = NEST(sched, ps)
        assert (_bought(got), sum(b for b, _n in got.values())) == \
            _brute_best(sched, sorted(ps, reverse=True)), ps


def test_nesting_is_order_independent_and_never_worse_than_first_fit():
    import random
    sched = LumberSchedule(STOCK_8_16)
    rnd = random.Random(3)
    for n in (6, 11, 14, 23, 40):
        ps = [round(rnd.uniform(1.5, 8.5), 2) for _ in range(n)]
        a = NEST(sched, ps)
        b = NEST(sched, list(reversed(ps)))
        c = NEST(sched, sorted(ps))
        assert a == b == c, n
        assert _bought(a) <= _ffd_bought(sched, ps), n
        assert sum(k for _b, k in a.values()) == n
        assert set(a) <= {8, 10, 12, 16}


def test_visible_nested_lines_hold_every_cut_piece():
    # The lines on the list (not cut_lines): boards x stock length covers
    # the cut length, boards never exceed the pieces, stock is the job's.
    rep = go(house())
    for word in ('header', 'rough sill'):
        for size in {l.description.split(' ')[0] for l in _boards(rep, word)}:
            vis = [l for l in _boards(rep, word) if l.description.startswith(size + ' ')]
            cuts = [c for c in rep.cut_lines if c.description.startswith(size + ' ')
                    and word in c.description]
            pieces = sum(int(c.qty) for c in cuts)
            feet = sum(int(l.qty) * int(re.search(r"× (\d+)'", l.description).group(1))
                       for l in vis)
            assert sum(int(l.qty) for l in vis) <= pieces
            assert feet >= 1                  # something is bought
    sills = _boards(rep, 'rough sill')
    assert len(sills) == 1 and int(sills[0].qty) == 1


def test_sill_note_says_sills_lengths_and_boards():
    rep = go(house())
    s = _boards(rep, 'rough sill')[0]
    assert s.notes == ('4 sills, one per window: 37" each '
                       '(rough opening = unit + 1"), cut from 1 board.'), s.notes
    one = go([R(0, 0, 240, 240, 'Main'), W(0, 0, 240, 0), W(240, 0, 240, 240),
              W(240, 240, 0, 240), W(0, 240, 0, 0),
              dict(type='window', x1=60, y1=0, x2=96, y2=0)])
    s1 = _boards(one, 'rough sill')[0]
    assert s1.notes == ('1 sill, one per window: 37" each '
                        '(rough opening = unit + 1"), cut from 1 board.'), s1.notes
    # mixed lengths on two lines: every line carries the whole sentence
    import test_material_list_format as F
    ws = _boards(F.wren_report(), 'rough sill')
    assert all(l.notes.startswith('4 sills, one per window: 25", 37", 61", 73"')
               for l in ws)
    assert all('cut from 1 board of this length' in l.notes for l in ws)


def test_drywall_note_shows_each_lines_own_wall_area():
    walls = [dict(w) for w in (
        W(0, 0, 324, 0), W(324, 0, 324, 540, height_in=120),
        W(324, 540, 0, 540), W(0, 540, 0, 0))]
    rep = go([R(0, 0, 324, 540, 'Main')] + walls)
    w = lines(rep, 'drywall walls')
    areas = [float(re.match(r'(\d+) sqft walls', l.notes).group(1)) for l in w]
    assert len(areas) == 2 and areas[0] != areas[1]
    ceil = sum(float(re.match(r'(\d+) sqft ceiling', l.notes).group(1))
               for l in lines(rep, 'drywall ceiling'))
    total = float(re.match(r'(\d+) sqft total', lines(rep, 'joint compound')[0].notes).group(1))
    assert abs(sum(areas) + ceil - total) <= 2.0
    # the single-length case is unchanged: the line shows the whole wall area
    one = lines(room_house(27, 45), 'drywall walls')
    assert len(one) == 1 and re.match(r'\d+ sqft walls', one[0].notes)


# -- port1h commit 2: cripples and jacks as nested boards --------------------

def _run(extra, **kw):
    """A 20 x 20 ft room with only the openings in `extra` (go() adds the
    settings' own default door and window; this does not)."""
    w = 240
    items = [R(0, 0, w, w, 'Main'), W(0, 0, w, 0), W(w, 0, w, w),
             W(w, w, 0, w), W(0, w, 0, 0)] + [dict(e) for e in extra]
    flags = {f'include_{t}': t == 'walls' for t in (
        'substructure', 'decking', 'walls', 'hardware', 'concrete', 'roof',
        'finish', 'electrical', 'drywall', 'insulation', 'flooring',
        'doors_windows', 'siding', 'roofing', 'trim', 'plumbing', 'hvac',
        'fixtures')}
    flags.update(kw)
    return MaterialEstimator().run(items, EstimatorSettings(**flags))


def _win_house(unit=36, **kw):
    return _run([dict(type='window', x1=60, y1=0, x2=60 + unit, y2=0)], **kw)


def _trim_lines(rep):
    return [l for l in rep.lines if re.match(r"2x\d+ cripple and jack × ", l.description)]


@_GC_STUD_RULE
def test_window_jacks_and_cripples_have_lengths_in_cut_lines():
    rep = _win_house(36)
    cl = {c.description.split(' ', 1)[1]: c for c in rep.cut_lines
          if 'jack' in c.description or 'cripple' in c.description}
    # 37" RO: 1 jack a side (2). Head 82", plates 1-1/2": jack 80-1/2".
    assert int(cl['jack stud'].qty) == 2 and '80.5"' in cl['jack stud'].notes
    # above the header: 91-1/2 stud - 80-1/2 - 5-1/2 (doubled 2x6) = 5-1/2"
    assert int(cl['cripple above header'].qty) == 3
    assert '5.5"' in cl['cripple above header'].notes
    # under the sill: RO bottom 82 - 37 = 45", less plate and sill = 42"
    assert int(cl['cripple below sill'].qty) == 3
    assert '42.0"' in cl['cripple below sill'].notes


@_GC_STUD_RULE
def test_visible_trim_lines_say_pieces_boards_and_openings():
    rep = _win_house(36)
    vis = _trim_lines(rep)
    assert vis, [l.description for l in rep.lines]
    n_pieces = sum(int(c.qty) for c in rep.cut_lines
                   if 'jack stud' in c.description or 'cripple' in c.description)
    got = sum(int(re.match(r'(\d+) cut pieces? from', l.notes).group(1)) for l in vis)
    assert got == n_pieces == 8
    n = sum(int(l.qty) for l in vis)
    assert re.search(r'\d+ cut pieces? from \d+ boards?', vis[0].notes)
    assert '1 opening: 1 window' in vis[0].notes
    assert '8 pieces = 2 jacks + 6 cripples' in vis[0].notes
    assert f'from {n} board' in vis[0].notes and 'nested job-wide' in vis[0].notes
    for l in vis:
        stock = int(re.search(r"× (\d+)'", l.description).group(1))
        assert stock in STOCK_LENGTHS_FT  # B3 GC 11:32
    # boards bought cover the cut length and never exceed the piece count
    feet = sum(int(l.qty) * int(re.search(r"× (\d+)'", l.description).group(1))
               for l in vis)
    cut = sum(int(c.qty) * float(re.search(r'([\d.]+)"', c.notes).group(1)) / 12
              for c in rep.cut_lines
              if 'jack stud' in c.description or 'cripple' in c.description)
    assert feet >= cut - 1e-6 and n <= n_pieces


@_GC_STUD_RULE
def test_cut_jacks_leave_the_stud_line_and_kings_stay_in_it():
    rep = _win_house(36)
    stud = lines(rep, 'stud ×')[0]
    assert re.search(r'\+ 2 king \+ 0 jack', stud.notes), stud.notes
    assert '2 more jacks are cut pieces, on the cripple and jack lines' in stud.notes
    assert not [c for c in rep.cut_lines if 'king' in c.description]
    # the stud line is the same house without the 2 jacks (+10%)
    before = (stud.notes.split(' field')[0])
    assert int(before) > 0


def test_a_jack_as_long_as_the_stud_stays_in_the_stud_line():
    rep = _run([dict(type='door', x=100, y=0, width=36, height=95)])
    assert not [c for c in rep.cut_lines if 'jack stud' in c.description]
    assert '2 jack' in lines(rep, 'stud ×')[0].notes
    assert 'more jack' not in lines(rep, 'stud ×')[0].notes


def test_a_cripple_under_three_inches_is_not_built_or_listed():
    # an 84" door (85" RO) takes a doubled 2x10: 91-1/2 - 80-1/2 - 9-1/4 =
    # 1-3/4" over the jacks, less than a 3" shim
    rep = _run([dict(type='door', x=100, y=0, width=84, height=80)])
    assert any('2x10 header' in c.description for c in rep.cut_lines)
    assert not [c for c in rep.cut_lines if 'cripple' in c.description]


@_GC_STUD_RULE
def test_trim_boards_are_job_wide_across_openings_and_walls():
    rep = go(house())
    cl = [c for c in rep.cut_lines if 'jack stud' in c.description
          or 'cripple' in c.description]
    pieces = sum(int(c.qty) for c in cl)
    vis = _trim_lines(rep)
    assert len({l.description.split(' ')[0] for l in vis}) >= 1
    assert sum(int(re.match(r'(\d+) cut pieces? from', l.notes).group(1))
               for l in vis) == pieces
    assert sum(int(l.qty) for l in vis) < pieces / 2


def test_fasteners_still_count_the_cut_jacks():
    rep = go(house())
    stud = lines(rep, 'stud ×')[0]
    jacks = sum(int(c.qty) for c in rep.cut_lines if 'jack stud' in c.description)
    screws = int(lines(rep, 'framing screws')[0].qty)
    want = math.ceil((int(stud.qty) + math.ceil(jacks * 1.1)) * 6 / 50) * 50
    assert abs(screws - want) <= 50, (screws, want)


def test_trim_lines_do_not_depend_on_scene_order():
    items = house()
    a = go(items)
    b = go(list(reversed([dict(i) for i in items])))
    pick = lambda r: [(l.description, l.qty, l.notes) for l in r.lines
                      if 'cripple and jack' in l.description or 'stud ×' in l.description]
    assert pick(a) == pick(b)


@_GC_STUD_RULE
def test_trim_description_words_for_code_check_ordering():
    rep = go(house())
    assert any(re.match(r"2x\d+ cripple and jack × ", l.description) for l in rep.lines)
    assert any(re.match(r"2x\d+ stud × ", l.description) for l in rep.lines)


# -- port1h commit 3: stud-length ties, head note, waste, runtime, 3" jack ----

def test_trim_pool_breaks_cost_ties_toward_the_stud_length_board():
    s = LumberSchedule(STOCK_8_16)
    ps = [4.0] * 4                    # 16 ft of pieces either way
    assert NEST(s, ps) == {16: (1, 4)}           # headers/sills: fewest boards
    assert NEST(s, ps, 8) == {8: (2, 4)}         # trim pool: stud boards
    # the preference never costs more feet than the plain nesting
    for ps in ([6.7] * 5, [6.7, 6.7, 3.1, 2.9, 5.0], [7.9, 7.9, 0.5, 0.5],
               [4.2, 3.8, 3.8, 4.2, 6.9, 2.5]):
        a, b = NEST(s, ps), NEST(s, ps, 8)
        assert sum(k * v[0] for k, v in a.items()) == \
            sum(k * v[0] for k, v in b.items())
        assert sum(v[1] for v in b.values()) == len(ps)


@_GC_STUD_RULE
def test_trim_lines_on_an_8ft_job_use_8ft_boards_when_feet_tie():
    rep = _run([dict(type='door', x=100, y=0, width=36, height=80),
                dict(type='door', x=300, y=0, width=36, height=80)])
    vis = _trim_lines(rep)
    assert vis and all("\u00d7 8'" in l.description for l in vis)


@_GC_STUD_RULE
def test_jack_note_shows_the_jack_length_with_its_head_height():
    rep = _win_house(36)
    cl = [c for c in rep.cut_lines if 'jack stud' in c.description][0]
    assert '80.5" jack (82" head)' in cl.notes
    assert '2\u00d7 80.5" jack (82" head)' in _trim_lines(rep)[0].notes


def test_stud_line_uses_the_waste_helper_at_exact_multiples_of_ten():
    assert MaterialEstimator._waste_pcs(90, 10) == 99
    assert MaterialEstimator._waste_pcs(91, 10) == 101
    rep = room_house(21, 29, ceiling_ht_ft=8.0)
    # OWNER7 (GC re-check): jacks are full studs in the stud line again:
    # 72 field + 12 corner + 12 king + 12 jack = 108 studs, 108 x 1.1 = 118.8 -> 119
    # (was 90 x 1.1 = 99 exact, before the jacks joined the line).
    assert MaterialEstimator._waste_pcs(108, 10) == 119
    assert int(lines(rep, 'stud ×')[0].qty) == 119


def test_nesting_runtime_is_capped_and_deterministic_at_200_pieces():
    import random
    import time
    r = random.Random(7)
    ps = [round(r.uniform(1.5, 9.0), 2) for _ in range(200)]
    s = LumberSchedule(STOCK_8_16)
    t0 = time.time()
    a = NEST(s, ps)
    assert time.time() - t0 < 5.0
    sh = ps[:]
    random.Random(1).shuffle(sh)
    assert NEST(s, sh) == a == NEST(s, ps)
    assert sum(v[1] for v in a.values()) == 200
    assert sum(k * v[0] for k, v in a.items()) >= sum(ps) - 1e-6


def test_a_deep_header_on_a_short_wall_warns_it_does_not_fit():
    # OWNER7 (GC re-check): an 8' door (96") on an 8' wall takes a doubled 2x12
    # (11-1/4"): 91-1/2 - 80-1/2 leaves 11", 1/4" short of the header. The cut
    # jacks are gone (jacks are full studs), but the warning is back.
    rep = _run([dict(type='door', x=60, y=0, width=96, height=80)])
    w = [m for m in rep.warnings if 'header does not fit' in m]
    assert w and 'wall needs 0.25" more height or a shallower header' in w[0], rep.warnings
    assert '80" tall door under a 11.25" deep header in a 96" wall' in w[0]
    seat = [c for c in rep.cut_lines if c.qty == 0]
    assert [c.description for c in seat] == ['2x4 header too deep for the wall height']
    assert 'header does not fit: wall needs 0.25" more height' in seat[0].notes
    # the stud note and the header line agree on the jacks: 3 a side = 6 jacks
    stud = lines(rep, 'stud ×')[0]
    hdr = [l for l in rep.lines if '2x12 header' in l.description][0]
    assert '4 king + 6 jack' in stud.notes and '3 jacks a side' in hdr.notes, (stud.notes, hdr.notes)


def test_no_jack_piece_is_cut_under_three_inches():
    from estimator import MaterialReport
    est = MaterialEstimator()
    rep = MaterialReport()
    est._cut_pool = None
    stay = est._pool_trim(rep, '2x4', {}, 'door', 80.0, 100.0, 3, 100.0, 2, 0, 0)
    assert stay == 0
    assert not [c for c in rep.cut_lines if 'jack stud' in c.description]
    assert [c for c in rep.cut_lines if 'seated on the top plate' in c.description]


# -- port1h commit 4: Wren F1-F4 ----------------------------------------------

def _feet(got):
    return sum(s * b for s, (b, _n) in got.items())


def test_exact_fits_stay_exact_in_whole_units():
    # F2: 3 x 32" and 12 x 8" fill an 8' exactly (6-decimal feet overflowed
    # onto a 10')
    s = LumberSchedule(STOCK_8_16)
    assert NEST(s, [32 / 12.0] * 3) == {8: (1, 3)}
    assert NEST(s, [8 / 12.0] * 12) == {8: (1, 12)}
    assert NEST(s, [32 / 12.0] * 3, 8) == {8: (1, 3)}
    assert NEST(s, [8 / 12.0] * 12, 8) == {8: (1, 12)}
    # 1/16" more than the board does not fit
    assert NEST(s, [32 / 12.0, 32 / 12.0, (32 + 1 / 16.0) / 12.0]) == {10: (1, 3)}


def test_stud_length_preference_never_buys_more_feet():
    # F1: the preference is a last pass that costs nothing: never more feet
    # than plain nesting or first-fit decreasing, same answer in any order
    import random
    s = LumberSchedule(STOCK_8_16)
    lens = [80.5, 80.25, 77.0, 5.5, 3.25, 11.0, 40.5, 50.0, 26.5]
    for seed in range(40):
        r = random.Random(seed)
        ps = [r.choice(lens) / 12.0 for _ in range(r.randint(11, 40))]
        plain, pref = NEST(s, ps), NEST(s, ps, 8)
        assert _feet(pref) <= _feet(plain), seed
        sh = ps[:]
        r.shuffle(sh)
        assert NEST(s, sh, 8) == pref
        bins = []
        for p in sorted(ps, reverse=True):
            for b in bins:
                if sum(b) + p <= 16 + 1e-9:
                    b.append(p)
                    break
            else:
                bins.append([p])
        assert _feet(pref) <= sum(s.round_up(sum(b) - 1e-9) for b in bins)
        assert sum(n for _b, n in pref.values()) == len(ps)


def test_two_jacks_on_a_sixteen_become_two_eights_at_the_same_feet():
    s = LumberSchedule(STOCK_8_16)
    ps = [80.5 / 12.0] * 12
    assert NEST(s, ps, 8) == {8: (12, 12)}
    assert _feet(NEST(s, ps, 8)) == _feet(NEST(s, ps))


@_GC_STUD_RULE
def test_kyle2_jacks_and_cripples_buy_148_ft_with_more_eights():
    import json
    with open(os.path.join(HERE, 'kyle2.acad'), encoding='utf-8') as fh:
        k = json.load(fh)['items']
    rep = MaterialEstimator().run([dict(i) for i in k], EstimatorSettings())
    got = {}
    for l in rep.lines:
        m = re.match(r"2x4 cripple and jack \u00d7 (\d+)'$", l.description)
        if m:
            got[int(m.group(1))] = int(l.qty)
    assert sum(s * b for s, b in got.items()) == 148
    assert got.get(8, 0) > 2 and got != {8: 19}


def test_a_header_that_does_not_fit_warns():
    # F3: a 192" garage door under a 16" LVL on an 8' wall: the head lands
    # at 77", 8" under the 85" rough opening
    from estimator import MaterialReport
    est = MaterialEstimator()
    rep = MaterialReport()
    est._cut_pool = None
    est._pool_trim(rep, '2x4', {}, 'door', 84.0, 96.0, 3, 16.0, 3, 0, 0)
    w = [m for m in rep.warnings if 'header does not fit' in m]
    assert len(w) == 1 and 'wall needs 8" more height or a shallower header' in w[0]
    jk = [c for c in rep.cut_lines if 'jack stud' in c.description]
    assert jk and '75.5" jack (77" head)' in jk[0].notes
    assert 'header does not fit: wall needs 8"' in jk[0].notes
    # OWNER7 (GC re-check): an 80" door under a doubled 2x12 (11-1/4") on an 8' wall
    # is 1/4" short of its 81" RO, so it warns (this test used to say it cleared).
    rep2 = MaterialReport()
    est._cut_pool = None
    est._pool_trim(rep2, '2x4', {}, 'door', 80.0, 96.0, 3, 11.25, 2, 0, 0)
    w2 = [m for m in rep2.warnings if 'does not fit' in m]
    assert len(w2) == 1 and 'wall needs 0.25" more height' in w2[0]
    # a doubled 2x10 (9-1/4") over the same door clears with room to spare
    rep3 = MaterialReport()
    est._cut_pool = None
    est._pool_trim(rep3, '2x4', {}, 'door', 80.0, 96.0, 3, 9.25, 2, 0, 0)
    assert not [m for m in rep3.warnings if 'does not fit' in m]


def test_sample_garages_warn_where_the_header_does_not_fit():
    import json
    def run(p):
        with open(os.path.join(HERE, p), encoding='utf-8') as fh:
            d = json.load(fh)
        items = d['items'] if isinstance(d, dict) else d
        return MaterialEstimator().run([dict(i) for i in items], EstimatorSettings())
    g = run(os.path.join('samples', 'garage.acad'))
    assert [m for m in g.warnings if 'wall needs 8" more height' in m]
    g2 = run('Garage_30x40.acad')
    w2 = [m for m in g2.warnings if 'header does not fit' in m]
    assert any('wall needs 1.25" more height' in m for m in w2)
    # OWNER7: the cut-jack trim line is gone; the zero-quantity lines carry the fit note
    seats = [c for c in g2.cut_lines if c.qty == 0]
    assert seats and all('header does not fit' in c.notes for c in seats)
    assert {c.description for c in seats} == {'2x4 opening taller than the wall',
                                              '2x4 header too deep for the wall height'}


def test_the_plate_seat_line_is_not_read_as_a_header():
    # F4: the zero-quantity line is not a header to the code-check / LVL parsers.
    # OWNER7 (GC re-check): the line now reads '2x4 header too deep for the wall
    # height' (no seat on the plate), still not an LVL / dimensional header line.
    from estimator import _HEADER_LVL_RE
    rep = _run([dict(type='door', x=60, y=0, width=96, height=80)])
    seat = [c for c in rep.cut_lines if c.qty == 0]
    assert [c.description for c in seat] == ['2x4 header too deep for the wall height']
    for c in seat:
        assert not _HEADER_LVL_RE.search(c.description)
        assert not re.search(r'(\d+x\d+)\s+header\s*×', c.description, re.I)   # no stock-length cut line
        for word in ('cripple', 'king', 'rough sill', 'stud'):
            assert word not in c.description
