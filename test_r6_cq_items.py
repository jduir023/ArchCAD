# -*- coding: utf-8 -*-
"""
DennCad round 6 (CQ, Nov 28 2026 1:12 AM) on top of int-r6 ea322a2.

1) Results must not depend on scene order: header phrase, the entered
   path (rows stacked in entry order put the porch or the deck against
   the house) and every quantity.
2) Deck joists came from the 10x12 joist fill, boards from the 11x16
   room: both from the room now.
3) The Floor header repeated the girder parenthetical: plain 'Floor'.
4) Posts + Bags: the footing bag line sat under Foundation: Footings.
6) Drawn-symbol lines use a plain hyphen, not an en dash.
+) A cased opening breaks the baseboard on both faces.

Run:  python test_r6_cq_items.py   (or: python -m pytest test_r6_cq_items.py)
"""
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import estimator as E  # noqa: E402
from estimator import MaterialEstimator, describe_estimate  # noqa: E402
import test_takeoff_accuracy as T  # noqa: E402


def _acad_items():
    with open(T.ACAD, encoding='utf-8') as fh:
        return json.load(fh)['items']


def _drawing(items, sections):
    return MaterialEstimator().run([dict(i) for i in items], T._settings(sections))


def _entered(sections, doors, wins):
    s = T._settings(sections)
    s.door_specs = [{'width_in': float(d['width']), 'height_in': float(d['height']),
                     'qty': 1} for d in doors]
    s.window_specs = [{'width_in': T._opening_w(w), 'height_in': float(w['height']),
                       'qty': 1} for w in wins]
    s.door_count, s.window_count = len(doors), len(wins)
    return MaterialEstimator().run([], s)


def _qty(rep):
    return sorted((ln.category, ln.description, round(float(ln.qty), 4), ln.unit)
                  for ln in rep.lines)


def _same(a, b, tag):
    assert a.render_list() == b.render_list(), tag
    assert _qty(a) == _qty(b), tag


# ── 1 ────────────────────────────────────────────────────────────────────────

def test_reversed_scene_drawing_path_is_identical():
    for items in (T.WREN_HOUSE, _acad_items()):
        secs = T._sections(False)
        fwd = _drawing(items, secs)
        _same(fwd, _drawing(list(reversed(items)), list(reversed(secs))), 'reversed')
        sh, ss = list(items), list(secs)
        random.Random(3).shuffle(sh)
        random.Random(3).shuffle(ss)
        _same(fwd, _drawing(sh, ss), 'shuffled')


def test_reversed_scene_entered_path_is_identical():
    doors = [i for i in T.WREN_HOUSE if i['type'] == 'door']
    wins = [i for i in T.WREN_HOUSE if i['type'] == 'window']
    for story in (True, False):
        secs = T._sections(story)
        fwd = _entered(secs, doors, wins)
        rev = _entered(list(reversed(secs)), list(reversed(doors)), list(reversed(wins)))
        _same(fwd, rev, f'entered story={story}')
        # The deck is the one standing off the porch, both ways.
        dw = [ln for ln in fwd.lines if 'drywall walls' in ln.description]
        assert dw and dw[0].qty == [ln for ln in rev.lines
                                    if 'drywall walls' in ln.description][0].qty
        for seed in (1, 5):
            sh = list(secs)
            random.Random(seed).shuffle(sh)
            _same(fwd, _entered(sh, doors, wins), f'entered shuffle {seed}')


def test_header_phrase_has_a_fixed_room_order():
    names = ['Bath', 'Bedroom 1', 'Bedroom 2', 'Bedroom 3', 'Rear Deck', 'Front Porch']
    a = describe_estimate(28, 40, 'house', 3, 2, names)
    b = describe_estimate(28, 40, 'house', 3, 2, list(reversed(names)))
    assert a == b, (a, b)
    assert a.endswith('3 bedrooms, a bath, a front porch, and a rear deck'), a


# ── 2 ────────────────────────────────────────────────────────────────────────

def test_deck_joists_and_boards_from_the_same_room():
    rep = _drawing(_acad_items(), T._sections(False))
    deck = [ln for ln in rep.lines if ln.category == MaterialEstimator.CAT_DECKS]
    area = [ln for ln in deck if 'total deck area' in ln.description.lower()]
    assert area and round(area[0].qty) == 176                       # 11 x 16
    joists = [ln for ln in deck if 'deck joist' in ln.description]
    # Ledger on the 11 ft side against the house; joists run the 16 ft.
    assert [(ln.description.split(': ')[-1], int(ln.qty)) for ln in joists] == [
        ("PT 2x12 deck joist × 16'", 11)], [(ln.description, ln.qty) for ln in joists]
    ledger = [ln for ln in deck if 'ledger' in ln.description and '×' in ln.description
              and 'lag' not in ln.description.lower()]
    assert [(ln.description.split(': ')[-1], int(ln.qty)) for ln in ledger] == [
        ("PT 2x12 ledger × 12'", 1)], [(ln.description, ln.qty) for ln in ledger]
    assert '36-deck board 5.5" wide x 12\'' in rep.render_list()


# ── 3 ────────────────────────────────────────────────────────────────────────

def test_floor_header_is_plain():
    text = _drawing(_acad_items(), T._sections(False)).render_list()
    assert '\nFloor\n\nCantilever\n' in text
    assert 'Floor (' not in text and 'splices over posts' not in text


# ── 4 ────────────────────────────────────────────────────────────────────────

def test_posts_and_bags_footing_concrete_under_footings():
    for supply, unit in (('bags', 'bags'), ('ready_mix', 'cu yd')):
        rep = MaterialEstimator().run(_acad_items(), T._settings(
            T._sections(False), foundation_type='posts', concrete_supply=supply))
        secs = {s: [ln for ln in lines] for s, _n, lines in rep.list_sections()}
        foot = [ln for ln in secs.get('Footings', [])
                if ln.unit == unit and 'garage' not in ln.description.lower()]
        assert foot, (supply, [ln.display for ln in secs.get('Footings', [])])
        assert not [ln for ln in secs.get('Foundation', [])
                    if ln.description in ('80 lb concrete bags',
                                          'Post footing concrete (ready-mix)')]
        assert any('rebar' in ln.description for ln in secs['Footings'])
    # The bag wording the smoke pins read is unchanged.
    bags = MaterialEstimator().run(_acad_items(), T._settings(
        T._sections(False), foundation_type='posts', concrete_supply='bags'))
    assert any(ln.description == '80 lb concrete bags' for ln in bags.lines)


# ── 6 ────────────────────────────────────────────────────────────────────────

def test_drawn_symbol_lines_use_plain_hyphens():
    text = _drawing(_acad_items(), T._sections(False)).render_list()
    assert '–' not in text
    assert '\n1-stair - straight\n' in text


# ── cased opening baseboard ─────────────────────────────────────────────────

def test_cased_opening_breaks_the_baseboard_on_both_faces():
    k = E.CASED_OPENING_KEYS
    co = {'type': k['type'], 'x': 0, 'y': 0, k['width']: 96, k['wall']: 4.5}
    plain = _drawing(_acad_items(), T._sections(False))
    cased = _drawing(_acad_items() + [co], T._sections(False))

    def base_lf(rep):
        ln = [ln for ln in rep.lines if ln.description.startswith('Baseboard')][0]
        return float(re.match(r'(\d+) lf', ln.notes).group(1))
    assert base_lf(plain) - base_lf(cased) == 16          # 2 faces x 8 ft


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
