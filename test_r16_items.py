# -*- coding: utf-8 -*-
"""
DennCad qb-r16 (CQ 7:31 AM / 7:35 AM): append the KY 2015 / 2021 R507.3.1 /
AWC DCA 6 sentence to deck and porch footing notes. Sizing stays as it is.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import MaterialEstimator, EstimatorSettings
import test_takeoff_accuracy as T
import test_r15_items as R15

# B3 (owner 2026-12-06 7:22): national code, 2024 IRC (was the KY 2015 note).
KY_FOOTING = (
    'Deck footings sized per 2024 IRC Table R507.3.1 / AWC DCA 6; '
    'confirm with the local building official.')


def _house_deck_footing_notes(rep):
    return [ln.notes for ln in rep.lines
            if 'Deck' in (ln.category or '')
            and 'footing tube form' in ln.description]


def test_attached_deck_footing_note_pins_full_ky_text():
    # 20 ft beam, 12 ft joists, attached. qb-gc3 owner (posts no more than
    # 8 ft apart): 2-2x10 on 4 posts at 6'-8". B4h (GC): each footing is sized
    # per post: a beam carries half the joist span (R507.3.1 note e), so the 2
    # end posts carry 6 x 6.67 / 2 = 20 sf, the 2 inner posts 40 sf.
    s = T._settings([], post_height_ft=3.0, num_stories=1, post_size='4x4')
    rep = MaterialEstimator().run(R15._house_and_deck(240, 144), s)
    notes = _house_deck_footing_notes(rep)
    assert notes, 'expected a deck footing line'
    assert notes == [
        '2 footings, 20 sqft each (IRC R507.3.1) ' + KY_FOOTING,
        '2 footings, 40 sqft each (IRC R507.3.1) ' + KY_FOOTING]


def test_freestanding_deck_footing_note_pins_full_ky_text():
    # 20 x 16 freestanding: 8 posts. B4h (GC): sized per post, 4 end posts at
    # 27 sf and 4 inner posts at 53 sf (half the joist span per beam; was 53 / 107).
    house = {'type': 'room', 'x': 0, 'y': 2000, 'w': 240, 'h': 192, 'label': 'Main'}
    deck = {'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 192, 'label': 'Deck'}
    s = T._settings([], post_height_ft=3.0, num_stories=1)
    rep = MaterialEstimator().run([house, deck], s)
    notes = _house_deck_footing_notes(rep)
    assert notes, 'expected a deck footing line'
    assert notes == [
        '4 footings, 27 sqft each (IRC R507.3.1) ' + KY_FOOTING
        + ' If the yard has no 14 in. form, use 16 in. (1.80 cy).',
        '4 footings, 53 sqft each (IRC R507.3.1) ' + KY_FOOTING]


def _scenario(bt):
    # Same fixture as test_material_list_format._scenarios (30 x 40 room).
    barn = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}]
    return MaterialEstimator().run(barn, EstimatorSettings(building_type=bt))


def test_standalone_deck_scenario_footing_note_pins_full_ky_text():
    # 30 x 40 posts-foundation deck: 15 footings (qb-gc3 fix 9: posts under
    # the 3 beam lines only, 5 each; was the 20-point grid), 12" tube, note
    # on the existing Sonotube line; diameter unchanged.
    notes = [ln.notes for ln in _scenario('deck').lines
             if 'sonotube tube form' in (ln.description or '').lower()]
    assert notes, 'expected a standalone-deck footing tube line'
    assert notes[0] == ('15 posts × 3.5 ft depth ' + KY_FOOTING)


def test_standalone_porch_scenario_footing_note_pins_full_ky_text():
    # 30 x 40 porch: bags line had no note; KY sentence is the note.
    # Bag count and diameter stay on settings (unchanged).
    notes = [ln.notes for ln in _scenario('porch').lines
             if ln.description == '80 lb concrete bags (post footings)']
    assert notes, 'expected a porch post-footing bags line'
    assert notes[0] == KY_FOOTING
