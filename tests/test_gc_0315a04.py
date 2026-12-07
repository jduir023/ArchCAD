"""GC re-check of 0315a04: corner package, deck guard screws, rail-cap fasteners, ply-joint note."""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import pytest
from estimator import MaterialEstimator
import test_takeoff_accuracy as T

def _find(*names):
    for n in names:
        for r in (HERE, ROOT, os.path.join(ROOT, 'owner-test-drawings')):
            p = os.path.join(r, n)
            if os.path.exists(p):
                return p
    return ''

HOME = _find('OWNER4-home.acad')
DECK = _find('OWNER4-deck.acad')
KYLE2 = _find('kyle2.acad')


def _items(path):
    with open(path, encoding='utf-8') as f:
        return [dict(i) for i in json.load(f)['items']]


@pytest.mark.skipif(not HOME, reason='OWNER4-home.acad not here')
def test_home_books_six_corners_not_two_tees_at_the_ell():
    s = T._settings(T._sections(False), foundation_type='footer_block',
                    floor_system='2x10', roof_framing='stick', roof_pitch=6,
                    door_count=0, window_count=0, num_stories=1)
    rep = MaterialEstimator().run(_items(HOME), s)
    stud = next(l for l in rep.lines if l.description.startswith('2x6 stud'))
    assert '18 at exterior corners (3 studs each)' in (stud.notes or ''), stud.notes
    assert int(stud.qty) == 245, (stud.qty, stud.notes)
    s4 = next(l for l in rep.lines if l.description.startswith('2x4 stud'))
    assert int(s4.qty) == 164, (s4.qty, s4.notes)
    assert '3 at interior corners (3 studs each)' in (s4.notes or ''), s4.notes
    assert '21 at wall-T (3 studs each)' in (s4.notes or ''), s4.notes


@pytest.mark.skipif(not DECK, reason='OWNER4-deck.acad not here')
def test_deck_guard_screws_carry_waste_and_cap_gets_fasteners():
    s = T._settings(T._sections(False), building_type='deck', waste_pct=10)
    # footing bags: 35 on cq-merge-allacc; 26 after merging cq-fix-integ's half-span
    # tributary footings (2 x 14 in + 1 x 18 in, +10%)
    rep = MaterialEstimator().run(_items(DECK), s)
    gsc = next(l for l in rep.lines if '2-1/2" deck screws (balusters, rails)' in l.description)
    assert int(gsc.qty) == 432, (gsc.qty, gsc.notes)
    assert '392 net' in (gsc.notes or '') and '10%' in (gsc.notes or '')
    cap = next((l for l in rep.lines if 'screws (rail cap)' in l.description), None)
    assert cap is not None and int(cap.qty) == 37, cap
    assert '33 net' in (cap.notes or ''), cap.notes
    bags = next(l for l in rep.lines if 'Deck footing 80 lb concrete bags' in l.description)
    assert int(bags.qty) == 26, bags.qty


@pytest.mark.skipif(not KYLE2, reason='kyle2.acad not here')
def test_kyle2_ply_joint_note_names_the_post_grid():
    s = T._settings(T._sections(False), foundation_type='footer_block',
                    floor_system='2x10', roof_framing='stick', roof_pitch=4,
                    ceiling_ht_ft=12.0)
    rep = MaterialEstimator().run(_items(KYLE2), s)
    notes = [l.notes or '' for l in rep.lines if 'cantilever' in l.description.lower()
             and 'post grid' in (l.notes or '')]
    assert notes, 'expected the post-grid ply-joint note on a kyle2 cantilever line'
    assert all('last bay may be shorter' in n for n in notes)
    assert not any(re.search(r'Ply joints land on posts\.', n) for n in notes)
