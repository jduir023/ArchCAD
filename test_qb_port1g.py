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

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import EstimatorSettings, MaterialEstimator
import test_takeoff_accuracy as T
from test_qb_port1f import go, house, lines, R, W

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
