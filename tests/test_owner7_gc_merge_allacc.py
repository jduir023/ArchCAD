# -*- coding: utf-8 -*-
"""OWNER7 (GC-check-MERGE-ALLACC-f9cb14c): fixes for the 9 FAILs, on synthetic
drawings built here (no saved drawings), estimator only (no Qt)."""
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (HERE, os.path.dirname(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from estimator import EstimatorSettings, MaterialEstimator  # noqa: E402


def _lines(rep, *subs):
    return [l for l in rep.lines if all(s.lower() in l.description.lower() for s in subs)]


def _q(rep, *subs):
    return sum(float(l.qty) for l in _lines(rep, *subs))


def _stock(rep, *subs):
    out = {}
    for l in _lines(rep, *subs):
        m = re.search(r"× (\d+)'", l.description)
        if m:
            out[int(m.group(1))] = out.get(int(m.group(1)), 0) + int(l.qty)
    return out


# -- deck -------------------------------------------------------------------

def _deck(w_ft=16, d_ft=12, stair_x=120, deck_h=42.0, **kw):
    """A deck on the front of a 24 x 24 ft house, 3 posts, a straight stair on
    the front edge and a guard drawn along it."""
    items = [
        {'type': 'room', 'x': 0.0, 'y': -288.0, 'w': 288.0, 'h': 288.0, 'label': 'House'},
        {'type': 'room', 'x': 48.0, 'y': 0.0, 'w': w_ft * 12.0, 'h': d_ft * 12.0,
         'label': 'Deck', 'deck_height_in': deck_h},
        {'type': 'wall', 'x1': 0.0, 'y1': -288.0, 'x2': 288.0, 'y2': -288.0, 'wall_type': 'exterior_6'},
        {'type': 'wall', 'x1': 288.0, 'y1': -288.0, 'x2': 288.0, 'y2': 0.0, 'wall_type': 'exterior_6'},
        {'type': 'wall', 'x1': 288.0, 'y1': 0.0, 'x2': 0.0, 'y2': 0.0, 'wall_type': 'exterior_6'},
        {'type': 'wall', 'x1': 0.0, 'y1': 0.0, 'x2': 0.0, 'y2': -288.0, 'wall_type': 'exterior_6'},
        {'type': 'joist_fill', 'x': 48.0, 'y': 0.0, 'w': w_ft * 12.0, 'h': d_ft * 12.0,
         'spacing': 16.0, 'direction': 'v', 'label': '', 'blocking_rows': 0, 'beam_size': ''},
        {'type': 'post', 'x': 48.0, 'y': d_ft * 12.0 - 12, 'size': 5.5},
        {'type': 'post', 'x': 48.0 + w_ft * 6.0, 'y': d_ft * 12.0 - 12, 'size': 5.5},
        {'type': 'post', 'x': 48.0 + w_ft * 12.0, 'y': d_ft * 12.0 - 12, 'size': 5.5},
        {'type': 'fixture', 'fixture_type': 'st_straight', 'x': float(stair_x),
         'y': d_ft * 12.0, 'w': 36.0, 'h': 36.0, 'rotation': 0.0},
    ]
    return MaterialEstimator().run(items, EstimatorSettings(building_type='deck', **kw))


def test_deck_footing_concrete_carries_the_ten_percent_waste():
    rep = _deck()
    bags = _lines(rep, 'footing 80 lb')
    assert len(bags) == 1
    cuft = 3 * math.pi * 0.75 ** 2 * 3.5 * 1.1          # 3 x 18 in x 3.5 ft + 10%
    assert int(bags[0].qty) == math.ceil(cuft / 0.60)
    assert '10% waste' in bags[0].notes


def test_deck_guard_runs_beside_the_stair_share_a_board():
    rep = _deck()
    posts = _q(rep, 'guard post ×')
    rails = _stock(rep, 'guard rail ×')
    cap = _stock(rep, 'rail cap ×')
    # every rail row holds every run: bought feet cover the guard length twice
    guard_lf = float(re.search(r'(\d+) lf of 36" guard', _lines(rep, 'guard post ×')[0].notes).group(1))
    assert sum(s * n for s, n in rails.items()) >= 2 * guard_lf - 1e-6
    assert sum(s * n for s, n in cap.items()) >= guard_lf - 1e-6
    # the rail cap is one row of the rail boards
    assert {s: n * 2 for s, n in cap.items()} == rails
    assert posts >= 1


def test_deck_two_short_runs_that_fit_one_board_are_one_board():
    # 16 x 12 deck, stair at x = 120 in: front runs of 7 + 6 ft beside the stair
    rep = _deck()
    assert _stock(rep, 'guard rail ×') == {12: 4, 14: 2}
    assert _stock(rep, 'rail cap ×') == {12: 2, 14: 1}
