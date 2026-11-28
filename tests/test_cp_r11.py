"""cp-r11 (Code Prince): 2021 IRC Table R507.5(1) deck-beam span lookup.

Run from the repo root:  python -m pytest tests/test_cp_r11.py -q
"""
from __future__ import annotations

import copy
import doctest
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import code_tables as ct
from code_tables import max_deck_beam_span_ft, min_deck_beam, DECK_BEAM_SPANS


# Independent transcription of 2021 IRC Table R507.5(1) (ft-in at joist
# spans 6, 8, 10, 12, 14, 16, 18 ft) from joistspan.com/deck-beams.
# code_tables was parsed from the UpCodes chapter 5 text.
_INDEP = {
    ('SP', 1, '2x6'): '4-7 4-0 3-7 3-3 3-0 2-10 2-8',
    ('SP', 1, '2x8'): '5-11 5-1 4-7 4-2 3-10 3-7 3-5',
    ('SP', 1, '2x10'): '7-0 6-0 5-5 4-11 4-7 4-3 4-0',
    ('SP', 1, '2x12'): '8-3 7-1 6-4 5-10 5-5 5-0 4-9',
    ('SP', 2, '2x6'): '6-11 5-11 5-4 4-10 4-6 4-3 4-0',
    ('SP', 2, '2x8'): '8-9 7-7 6-9 6-2 5-9 5-4 5-0',
    ('SP', 2, '2x10'): '10-4 9-0 8-0 7-4 6-9 6-4 6-0',
    ('SP', 2, '2x12'): '12-2 10-7 9-5 8-7 8-0 7-5 7-0',
    ('SP', 3, '2x6'): '8-6 7-5 6-8 6-1 5-8 5-3 4-11',
    ('SP', 3, '2x8'): '10-11 9-6 8-6 7-9 7-2 6-8 6-4',
    ('SP', 3, '2x10'): '13-0 11-2 10-0 9-2 8-6 7-11 7-6',
    ('SP', 3, '2x12'): '15-3 13-3 11-10 10-9 10-0 9-4 8-10',
    ('DF-L/HF/SPF', 1, '2x6'): '4-1 3-6 3-0 2-8 2-5 2-3 2-1',
    ('DF-L/HF/SPF', 1, '2x8'): '5-6 4-8 4-0 3-6 3-2 2-11 2-9',
    ('DF-L/HF/SPF', 1, '2x10'): '6-8 5-10 5-1 4-6 4-1 3-9 3-6',
    ('DF-L/HF/SPF', 1, '2x12'): '7-9 6-9 6-0 5-6 5-0 3-9 3-6',
    ('DF-L/HF/SPF', 2, '2x6'): '6-1 5-3 4-9 4-4 3-11 3-7 3-3',
    ('DF-L/HF/SPF', 2, '2x8'): '8-2 7-1 6-4 5-9 5-2 4-8 4-4',
    ('DF-L/HF/SPF', 2, '2x10'): '10-0 8-7 7-9 7-0 6-6 6-0 5-6',
    ('DF-L/HF/SPF', 2, '2x12'): '11-7 10-0 8-11 8-2 7-7 7-1 6-8',
    ('DF-L/HF/SPF', 3, '2x6'): '7-8 6-8 6-0 5-6 5-1 4-9 4-6',
    ('DF-L/HF/SPF', 3, '2x8'): '10-3 8-10 7-11 7-3 6-8 6-3 5-11',
    ('DF-L/HF/SPF', 3, '2x10'): '12-6 10-10 9-8 8-10 8-2 7-8 7-2',
    ('DF-L/HF/SPF', 3, '2x12'): '14-6 12-7 11-3 10-3 9-6 8-11 8-5',
    ('RW', 1, '2x6'): '4-2 3-7 3-1 2-9 2-6 2-3 2-2',
    ('RW', 1, '2x8'): '5-4 4-7 4-1 3-7 3-3 3-0 2-10',
    ('RW', 1, '2x10'): '6-6 5-7 5-0 4-7 4-2 3-10 3-7',
    ('RW', 1, '2x12'): '7-6 6-6 5-10 5-4 4-11 4-7 4-4',
    ('RW', 2, '2x6'): '6-2 5-4 4-10 4-5 4-0 3-8 3-4',
    ('RW', 2, '2x8'): '7-10 6-10 6-1 5-7 5-2 4-10 4-5',
    ('RW', 2, '2x10'): '9-7 8-4 7-5 6-9 6-3 5-10 5-6',
    ('RW', 2, '2x12'): '11-1 9-8 8-7 7-10 7-3 6-10 6-5',
    ('RW', 3, '2x6'): '7-8 6-9 6-0 5-6 5-1 4-9 4-6',
    ('RW', 3, '2x8'): '9-10 8-6 7-7 6-11 6-5 6-0 5-8',
    ('RW', 3, '2x10'): '12-0 10-5 9-4 8-6 7-10 7-4 6-11',
    ('RW', 3, '2x12'): '13-11 12-1 10-9 9-10 9-1 8-6 8-1',
}


def _inches(text):
    ft, inch = text.split('-')
    return int(ft) * 12 + int(inch)


def test_the_table_has_three_species_groups_and_every_row():
    assert ct.DECK_BEAM_R507_5_JOIST_FT == (6, 8, 10, 12, 14, 16, 18)
    sizes = {(1, '2x6'), (1, '2x8'), (1, '2x10'), (1, '2x12'),
             (2, '2x6'), (2, '2x8'), (2, '2x10'), (2, '2x12'),
             (3, '2x6'), (3, '2x8'), (3, '2x10'), (3, '2x12')}
    for g in ('SP', 'DF-L/HF/SPF', 'RW'):
        assert set(ct.DECK_BEAM_R507_5_SPANS_IN[g]) == sizes, g
    assert len(_INDEP) == 36


def test_every_stored_cell_matches_the_independent_transcription():
    cells = 0
    for (group, plies, size), text in _INDEP.items():
        want = tuple(_inches(t) for t in text.split())
        assert len(want) == 7
        assert ct.DECK_BEAM_R507_5_SPANS_IN[group][(plies, size)] == want, (group, plies, size)
        species = {'SP': 'SP', 'DF-L/HF/SPF': 'DF-L', 'RW': 'redwood'}[group]
        for joist, inches in zip(ct.DECK_BEAM_R507_5_JOIST_FT, want):
            got = max_deck_beam_span_ft(size, plies, joist, species)
            assert got == inches / 12.0, (group, plies, size, joist, got, inches)
            cells += 1
    assert cells == 252


def test_df_l_hf_and_spf_share_one_row():
    for plies, size in ((2, '2x10'), (1, '2x8'), (3, '2x12')):
        a = max_deck_beam_span_ft(size, plies, 12, 'DF-L')
        b = max_deck_beam_span_ft(size, plies, 12, 'HF')
        c = max_deck_beam_span_ft(size, plies, 12, 'SPF')
        assert a == b == c and a is not None
        assert a != max_deck_beam_span_ft(size, plies, 12, 'SP')


def test_cq_example_cell_is_the_verified_r507_5_value_not_the_legacy_8_9():
    # CQ: "SP #2 should match DECK_BEAM_SPANS (2-2x10 at 16' gives 8.9)".
    # The verified Table R507.5(1) value is 6-4, not 8.9.
    assert DECK_BEAM_SPANS['2-2x10'][16] == 8.9
    assert max_deck_beam_span_ft('2x10', 2, 16, 'SP') == 6 + 4 / 12
    assert max_deck_beam_span_ft('2x10', 2, 16, 'SP') != 8.9


def test_interpolation_is_linear_between_joist_span_columns():
    # 2-2x10 SP: 9-0 at 8 ft, 8-0 at 10 ft; 9 ft is halfway.
    assert max_deck_beam_span_ft('2x10', 2, 9, 'SP') == 8.5
    # 14 to 16: 6-9 (81") and 6-4 (76"); 15 ft is halfway.
    assert max_deck_beam_span_ft('2x10', 2, 15, 'SP') == (81 + 76) / 2 / 12
    # 7 ft is a quarter of the way from 6 (10-4 = 124") to 8 (9-0 = 108").
    assert max_deck_beam_span_ft('2x10', 2, 7, 'SP') == (124 + (108 - 124) * 0.5) / 12
    # Exactly on a column is the tabulated value, not a neighbour.
    assert max_deck_beam_span_ft('2x10', 2, 6, 'SP') == 10 + 4 / 12
    assert max_deck_beam_span_ft('2x10', 2, 18, 'SP') == 6.0


def test_outside_the_table_is_none_no_extrapolation():
    assert max_deck_beam_span_ft('2x10', 2, 5.9, 'SP') is None
    assert max_deck_beam_span_ft('2x10', 2, 18.1, 'SP') is None
    assert max_deck_beam_span_ft('2x10', 2, 0, 'SP') is None
    assert max_deck_beam_span_ft('2x10', 2, 24, 'SP') is None
    assert max_deck_beam_span_ft('2x14', 2, 12, 'SP') is None
    assert max_deck_beam_span_ft('2x4', 2, 12, 'SP') is None
    assert max_deck_beam_span_ft('2x10', 4, 12, 'SP') is None
    assert max_deck_beam_span_ft('2x10', 0, 12, 'SP') is None
    assert max_deck_beam_span_ft('2x10', 2, 'wide', 'SP') is None
    assert max_deck_beam_span_ft('2x10', None, 12, 'SP') is None
    assert max_deck_beam_span_ft(None, 2, 12, 'SP') is None
    assert max_deck_beam_span_ft('2x10', 2, float('nan'), 'SP') is None
    assert max_deck_beam_span_ft('2x10', 2, float('inf'), 'SP') is None


def test_unknown_species_uses_the_most_conservative_column():
    # 2-2x10 at 16 ft: SP 6-4, DF-L/HF/SPF 6-0, Redwood 5-10. Shortest is 5-10.
    cons = max_deck_beam_span_ft('2x10', 2, 16, None)
    assert cons == 5 + 10 / 12
    for bad in (None, '', 'oak', 'SYP-WRONG', 0, [], 'unknown'):
        assert max_deck_beam_span_ft('2x10', 2, 16, bad) == cons
    # Conservative is no longer than any recognised group, at every column.
    for plies, size in ((1, '2x6'), (2, '2x10'), (3, '2x12'), (1, '2x12')):
        for j in ct.DECK_BEAM_R507_5_JOIST_FT:
            cons = max_deck_beam_span_ft(size, plies, j, None)
            known = [max_deck_beam_span_ft(size, plies, j, sp)
                     for sp in ('SP', 'DF-L', 'HF', 'SPF', 'redwood', 'WRC',
                                'ponderosa pine', 'red pine')]
            assert cons == min(known)


def test_species_aliases_match_the_existing_helpers():
    assert max_deck_beam_span_ft('2x8', 2, 10, 'southern pine') == (
        max_deck_beam_span_ft('2x8', 2, 10, 'SP'))
    assert max_deck_beam_span_ft('2x8', 2, 10, 'douglas fir-larch') == (
        max_deck_beam_span_ft('2x8', 2, 10, 'DF-L'))
    assert max_deck_beam_span_ft('2x8', 2, 10, 'hem fir') == (
        max_deck_beam_span_ft('2x8', 2, 10, 'HF'))
    assert max_deck_beam_span_ft('2x8', 2, 10, 'spruce pine fir') == (
        max_deck_beam_span_ft('2x8', 2, 10, 'SPF'))
    # Redwood group aliases.
    rw = max_deck_beam_span_ft('2x10', 2, 16, 'redwood')
    assert rw == 5 + 10 / 12
    for alias in ('WRC', 'western red cedar', 'Ponderosa pine', 'red pine', 'RW'):
        assert max_deck_beam_span_ft('2x10', 2, 16, alias) == rw


def test_size_text_is_flexible():
    a = max_deck_beam_span_ft('2x10', 2, 16, 'SP')
    assert max_deck_beam_span_ft(' 2X10 ', 2, 16, 'SP') == a
    assert max_deck_beam_span_ft('2-2x10', 2, 16, 'SP') == a
    assert max_deck_beam_span_ft('2-2x10', '2', '16', 'SP') == a
    # A ply count in the size string that disagrees with plies is not a row.
    assert max_deck_beam_span_ft('3-2x10', 2, 16, 'SP') is None


def test_docstring_example_runs():
    res = doctest.testmod(ct, verbose=False)
    assert res.failed == 0 and res.attempted >= 1


# The takeoff still sizes beams from DECK_BEAM_SPANS via min_deck_beam. Both
# must stay exactly as they were; the new function does not replace them.

_LEGACY_DECK_BEAM_SPANS = {
    "1-2x6":  {6: 5.6,  8: 4.9,  10: 4.4, 12: 4.0, 14: 3.7, 16: 3.4},
    "1-2x8":  {6: 7.2,  8: 6.2,  10: 5.6, 12: 5.1, 14: 4.7, 16: 4.4},
    "1-2x10": {6: 8.8,  8: 7.6,  10: 6.9, 12: 6.3, 14: 5.8, 16: 5.4},
    "1-2x12": {6: 10.2, 8: 8.9,  10: 7.9, 12: 7.3, 14: 6.8, 16: 6.3},
    "2-2x8":  {6: 11.4, 8: 10.0, 10: 9.1, 12: 8.4, 14: 7.7, 16: 7.2},
    "2-2x10": {6: 14.3, 8: 12.4, 10: 11.1, 12: 10.2, 14: 9.5, 16: 8.9},
    "2-2x12": {6: 16.8, 8: 14.6, 10: 13.1, 12: 12.0, 14: 11.2, 16: 10.4},
    "3-2x8":  {6: 14.2, 8: 12.5, 10: 11.4, 12: 10.5, 14: 9.7, 16: 9.1},
    "3-2x10": {6: 18.1, 8: 15.7, 10: 14.2, 12: 13.0, 14: 12.1, 16: 11.3},
    "3-2x12": {6: 21.2, 8: 18.4, 10: 16.6, 12: 15.2, 14: 14.1, 16: 13.2},
}


def test_legacy_deck_beam_table_is_unchanged():
    assert DECK_BEAM_SPANS == _LEGACY_DECK_BEAM_SPANS
    # Mutating the copy must not touch the module table.
    other = copy.deepcopy(_LEGACY_DECK_BEAM_SPANS)
    other['2-2x10'][16] = 0
    assert DECK_BEAM_SPANS['2-2x10'][16] == 8.9


def test_min_deck_beam_behavior_is_unchanged():
    # Uses DECK_BEAM_SPANS, rounds the joist span up, walks the specs in order.
    assert min_deck_beam(16, 8.9) == '2-2x10'
    assert min_deck_beam(16, 8.91) == '2-2x12'
    assert min_deck_beam(16, 8.9) != '3-2x8'          # 2-2x10 still wins at 8.9
    assert min_deck_beam(6, 5.6) == '1-2x6'
    assert min_deck_beam(6, 5.61) == '1-2x8'
    assert min_deck_beam(15, 8.9) == '2-2x10'         # 15 ft rounds up to 16
    assert min_deck_beam(16, 13.2) == '3-2x12'
    assert min_deck_beam(16, 13.3) == '3-2x12+'
    assert min_deck_beam(18, 6.0) == '1-2x12'         # joist past 16 uses the 16 col
    # A grid of (joist, beam) pairs, pinned so a later edit is obvious.
    pinned = {
        (8, 8.9): '1-2x12', (10, 9.1): '2-2x8', (10, 9.2): '2-2x10',
        (12, 10.2): '2-2x10', (14, 11.2): '2-2x12', (6, 14.3): '2-2x10',
        (6, 14.4): '2-2x12', (8, 18.4): '3-2x12', (8, 18.5): '3-2x12+',
    }
    for (j, b), spec in pinned.items():
        assert min_deck_beam(j, b) == spec, ((j, b), min_deck_beam(j, b), spec)
