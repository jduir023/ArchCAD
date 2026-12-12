# -*- coding: utf-8 -*-
"""
DennCad qb-r9 (CQ, Nov 28 2026 3:55 AM) on top of 17d2c2d.

1) Posts foundation: a grid point on the shared edge of two floor regions is
   one post, so the post line equals the footings.
2) Wren test house: the drawn Rear Deck posts are the deck's posts only.

Run:  python -m pytest test_r9_posts_once.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import MaterialEstimator, EstimatorSettings  # noqa: E402


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _q(rep, *subs):
    return sum(float(ln.qty) for ln in _lines(rep, *subs))


def _kyle2(**kw):
    with open(os.path.join(HERE, 'kyle2.acad'), encoding='utf-8') as fh:
        items = json.load(fh)['items']
    return MaterialEstimator().run([dict(i) for i in items], EstimatorSettings(**kw))


# -- 1) kyle2 on posts: 134 posts, 134 footings --------------------------------
# First floor, 8 ft grid each way, last line at the edge:
#   Left wing  (0, 0) 30 x 50 ft: x 0, 8, 16, 24, 30 = 5; y 0, 8, ... 48, 50 = 8
#       -> 40 posts
#   Right wing (86, 0) 30 x 50 ft: the same 40
#   Center     (30, 9) 56 x 41 ft: x 0, 8, ... 56 = 8; y 9, 17, ... 49, 50 = 7
#       -> 56 posts
#   40 + 40 + 56 = 136 grid points, listed before qb-r9 as 136 posts.
# Shared: the center's side lines x = 30 and x = 86 ft are the wings' inner
# lines. Center y = 9, 17, 25, 33, 41, 49, 50 ft; wing y = 0, 8, ... 48, 50 ft;
# common y = 50 only, so 2 points (30, 50) and (86, 50) are listed twice.
# Distinct: 136 - 2 = 134 posts = 134 footings.

def test_kyle2_posts_foundation_posts_equal_footings():
    rep = _kyle2(foundation_type='posts')
    # qb-r11: 16 upper-floor cantilever posts are a separate line (with their
    # own base and cap, no footing). The first-floor grid is still 134.
    assert int(_q(rep, '4x4 post ×')) == 134
    assert int(_q(rep, 'cantilever post ×')) == 18       # UX2-4a: 7.58 ft upper posts
    assert int(_q(rep, '12" dia. sonotube tube form')) == 134
    assert int(sum(ln.qty for ln in _lines(rep, 'post base')
                   if 'cantilever' not in ln.description.lower())) == 134
    assert int(_q(rep, 'cantilever post base')) == 18
    assert '(134 footings)' in _lines(rep, 'post footing concrete')[0].notes
    # The 2x10 floor package counts the same distinct grid, plus the 16.
    rep2 = _kyle2(foundation_type='posts', floor_system='2x10')
    assert int(_q(rep2, '4x4 post ×')) == 134
    assert int(_q(rep2, 'cantilever post ×')) == 18


def test_one_region_grid_is_unchanged():
    # 20 x 30 ft on posts at 8 ft: x 0, 8, 16, 20 = 4; y 0, 8, 16, 24, 30 = 5
    # = 20 posts, 20 footings (nothing shared).
    room = [{'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 360, 'label': 'Main'}]
    rep = MaterialEstimator().run(room, EstimatorSettings(foundation_type='posts'))
    assert int(_q(rep, 'post ×')) == 20
    assert int(_q(rep, '12" dia. sonotube tube form')) == 20


# -- 2) Wren test house: the deck's drawn posts are the deck's only ----------
# test_data Wren house, concrete_wall, 8 ft posts, 2x10 floor package.
# House: Main 28 x 40 ft, joist span 28 ft -> 1 girder along the 40 ft side,
#   posts 0, 8, 16, 24, 32, 40 = 6 under the girder, 6 cantilever post footings.
# Rear Deck room (-14, 28) to (-3, 44) ft, 11 x 16 ft. Drawn posts at
#   (-14, 28), (-2, 28), (-14, 44), (-2, 44) ft: all at the deck room (the
#   two at x = -2 ft are 1 ft past its edge, inside the 2 ft tolerance) = 4.
# Before: house line 6 + 4 = 10 "under the cantilevers"; deck line its own beam
#   layout, 3 posts, 3 footings (the drawn 4 never on the deck).
# After: house 6, deck 4 (4 footings, 4 bases, 4 caps); 6 + 4 = 10 drawn and
#   cantilever posts, each listed once.

import test_r3_list_cleanup_allowances as R3  # noqa: E402


def test_wren_deck_posts_leave_the_house_girder_line():
    with open(R3.T.ACAD, encoding='utf-8') as fh:
        items = json.load(fh)['items']
    assert len([i for i in items if i.get('type') == 'post']) == 4
    rep = MaterialEstimator().run(items, R3.T._settings(R3.T._sections(False)))
    house = [ln for ln in _lines(rep, "6x6 post ×") if ':' not in ln.description]
    assert [(ln.qty, 'under the cantilevers' in ln.notes) for ln in house] == [(7, True)]     # UX2-4a: 7.58 ft table spacing
    assert int(_q(rep, 'cantilever post 12" dia. sonotube')) == 7
    deck = _lines(rep, 'rear deck: pt 4x4 post ×')
    assert [int(ln.qty) for ln in deck] == [4] and '4 drawn posts' in deck[0].notes
    assert int(_q(rep, 'rear deck:', 'footing tube form')) == 4
    assert int(_q(rep, 'rear deck:', 'post base')) == 4
    assert int(_q(rep, 'rear deck:', 'post-to-beam cap')) == 4
    assert int(house[0].qty) + int(deck[0].qty) == 11     # UX2-4a: 7 house + 4 deck
