# -*- coding: utf-8 -*-
"""
DennCad qb-r16 (CQ 7:31 AM): append the KY 2015 / 2021 R507.3.1 / DCA 6
sentence to the deck and porch footing note. Sizing stays 2021 R507.3.1.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import MaterialEstimator
import test_takeoff_accuracy as T
import test_r15_items as R15

KY_FOOTING = (
    '2015 IRC (KY) has no deck footing table; sized per 2021 R507.3.1 / '
    'AWC DCA 6; confirm with the local building official.')


def _footing_notes(rep):
    return [ln.notes for ln in rep.lines
            if 'Deck' in (ln.category or '')
            and 'footing tube form' in ln.description]


def test_attached_deck_footing_note_pins_full_ky_text():
    # 20 ft beam, 12 ft joists, attached: 3 posts, 60 sf, 20" (unchanged).
    s = T._settings([], post_height_ft=3.0, num_stories=1, post_size='4x4')
    rep = MaterialEstimator().run(R15._house_and_deck(240, 144), s)
    notes = _footing_notes(rep)
    assert notes, 'expected a deck footing line'
    assert notes[0] == (
        '3 footings, 60 sqft each (IRC R507.3.1) ' + KY_FOOTING)


def test_freestanding_deck_footing_note_pins_full_ky_text():
    # 20 x 16 freestanding: 8 posts, 53 sf, 18" (unchanged sizing).
    house = {'type': 'room', 'x': 0, 'y': 2000, 'w': 240, 'h': 192, 'label': 'Main'}
    deck = {'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 192, 'label': 'Deck'}
    s = T._settings([], post_height_ft=3.0, num_stories=1)
    rep = MaterialEstimator().run([house, deck], s)
    notes = _footing_notes(rep)
    assert notes, 'expected a deck footing line'
    assert notes[0] == (
        '8 footings, 53 sqft each (IRC R507.3.1) ' + KY_FOOTING)
