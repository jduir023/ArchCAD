"""cp-r12 (Code Prince): 2015 IRC Table R507.6 deck beams, lesser-of with 2021
R507.5(1), and the round option on max_deck_beam_span_ft.

Run from the repo root:  python -m pytest tests/test_cp_r12.py -q
"""
from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import pytest

import code_tables as ct
from code_tables import (max_deck_beam_span_ft, max_deck_beam_span_2015_ft,
                         max_deck_beam_span_governing, min_deck_beam)
from test_cp_r11 import _INDEP as _INDEP21


def _ftin(text):
    return [int(a) * 12 + int(b) for a, b in
            (t.split('-') for t in text.split())]


# Independent transcription of 2015 IRC Table R507.6 (ft-in at "deck joist
# span less than or equal to" 6, 8, 10, 12, 14, 16, 18 ft), read from the ICC
# training slides "2015 IRC Residential Deck Construction" (Table R507.6
# slide). code_tables was parsed from the UpCodes 2015 IRC chapter 5 text.
# Labels are as printed: 'SP' = Southern pine; 'G' = the one printed group
# Douglas fir-larch, hem-fir, spruce-pine-fir, redwood, western cedars,
# ponderosa pine, red pine.
_INDEP15 = {
    ('SP', '2-2x6'): '6-11 5-11 5-4 4-10 4-6 4-3 4-0',
    ('SP', '2-2x8'): '8-9 7-7 6-9 6-2 5-9 5-4 5-0',
    ('SP', '2-2x10'): '10-4 9-0 8-0 7-4 6-9 6-4 6-0',
    ('SP', '2-2x12'): '12-2 10-7 9-5 8-7 8-0 7-6 7-0',
    ('SP', '3-2x6'): '8-2 7-5 6-8 6-1 5-8 5-3 5-0',
    ('SP', '3-2x8'): '10-10 9-6 8-6 7-9 7-2 6-8 6-4',
    ('SP', '3-2x10'): '13-0 11-3 10-0 9-2 8-6 7-11 7-6',
    ('SP', '3-2x12'): '15-3 13-3 11-10 10-9 10-0 9-4 8-10',
    ('G', '3x6or2-2x6'): '5-5 4-8 4-2 3-10 3-6 3-1 2-9',
    ('G', '3x8or2-2x8'): '6-10 5-11 5-4 4-10 4-6 4-1 3-8',
    ('G', '3x10or2-2x10'): '8-4 7-3 6-6 5-11 5-6 5-1 4-8',
    ('G', '3x12or2-2x12'): '9-8 8-5 7-6 6-10 6-4 5-11 5-7',
    ('G', '4x6'): '6-5 5-6 4-11 4-6 4-2 3-11 3-8',
    ('G', '4x8'): '8-5 7-3 6-6 5-11 5-6 5-2 4-10',
    ('G', '4x10'): '9-11 8-7 7-8 7-0 6-6 6-1 5-8',
    ('G', '4x12'): '11-5 9-11 8-10 8-1 7-6 7-0 6-7',
    ('G', '3-2x6'): '7-4 6-8 6-0 5-6 5-1 4-9 4-6',
    ('G', '3-2x8'): '9-8 8-6 7-7 6-11 6-5 6-0 5-8',
    ('G', '3-2x10'): '12-0 10-5 9-4 8-6 7-10 7-4 6-11',
    ('G', '3-2x12'): '13-11 12-1 10-9 9-10 9-1 8-6 8-1',
}


def _code_keys(group, label):
    """Table keys that a printed 2015 row label stands for."""
    m = re.match(r'(\d)-2x(\d+)$', label)
    if m:
        return [(int(m.group(1)), '2x' + m.group(2))]
    m = re.match(r'3x(\d+)or2-2x(\d+)$', label)
    if m:
        return [(1, '3x' + m.group(1)), (2, '2x' + m.group(2))]
    m = re.match(r'4x(\d+)$', label)
    assert m, label
    return [(1, '4x' + m.group(1))]


COLS = (6, 8, 10, 12, 14, 16, 18)
# species -> (2021 group in _INDEP21, 2015 group in _INDEP15)
SPECIES = {
    'SP': ('SP', 'SP'),
    'DF-L': ('DF-L/HF/SPF', 'G'),
    'HF': ('DF-L/HF/SPF', 'G'),
    'SPF': ('DF-L/HF/SPF', 'G'),
    'redwood': ('RW', 'G'),
    'Western red cedar': ('RW', 'G'),
    'ponderosa pine': ('RW', 'G'),
    'red pine': ('RW', 'G'),
}


def _expected_governing(species, plies, size, col):
    """Lesser of independent 2015 and 2021 cells at a tabulated column."""
    g21, g15 = SPECIES[species]
    v21 = _ftin(_INDEP21[(g21, plies, size)])[col] if (g21, plies, size) in _INDEP21 else None
    v15 = None
    for (g, lab), txt in _INDEP15.items():
        if g == g15 and (plies, size) in _code_keys(g, lab):
            v15 = _ftin(txt)[col]
    return v21, v15


def test_2015_table_matches_independent_transcription():
    tab = ct.DECK_BEAM_R507_6_SPANS_IN
    assert ct.DECK_BEAM_R507_6_JOIST_FT == COLS
    assert set(tab) == {'SP', 'DF-L/HF/SPF/RW'}
    seen = {'SP': set(), 'DF-L/HF/SPF/RW': set()}
    for (g, lab), txt in _INDEP15.items():
        name = 'SP' if g == 'SP' else 'DF-L/HF/SPF/RW'
        for key in _code_keys(g, lab):
            assert tab[name][key] == tuple(_ftin(txt)), (g, lab)
            seen[name].add(key)
    assert set(tab['SP']) == seen['SP']
    assert set(tab['DF-L/HF/SPF/RW']) == seen['DF-L/HF/SPF/RW']
    # 20 printed rows (8 + 12), 140 cells; 4 of the printed DF-group rows
    # are 'a x N or 2-2 x N', so 8 + 16 keys.
    assert len(_INDEP15) == 20
    assert len(tab['SP']) == 8 and len(tab['DF-L/HF/SPF/RW']) == 16


def test_2015_no_one_ply_2x_rows():
    for name, tab in ct.DECK_BEAM_R507_6_SPANS_IN.items():
        assert not any(p == 1 and s.startswith('2x') for p, s in tab)
    assert max_deck_beam_span_2015_ft('2x10', 1, 8, 'SP') is None


def test_2015_values_are_table_cells_and_step_up():
    f = max_deck_beam_span_2015_ft
    assert f('2x10', 2, 6, 'SP') == 124 / 12
    assert f('2x10', 2, 16, 'SP') == (6 * 12 + 4) / 12
    assert f('2x10', 2, 16.0001, 'SP') == 6.0           # next column up (18)
    assert f('2x10', 2, 10.5, 'SP') == 88 / 12          # 12 ft column
    assert f('2x10', 2, 4, 'SP') == 124 / 12            # <= 6 reads 6
    assert f('2x10', 2, 18, 'SP') == 6.0
    assert f('2x10', 2, 18.5, 'SP') is None
    assert f('2x10', 2, float('nan'), 'SP') is None
    assert f('2x10', 2, 'x', 'SP') is None
    assert f('2x10', 2, 8, 'DF-L') == (7 * 12 + 3) / 12
    assert f('4x10', 1, 8, 'DF-L') == (8 * 12 + 7) / 12
    assert f('3x10', 1, 8, 'DF-L') == f('2x10', 2, 8, 'DF-L')
    assert f('2-2x10', 2, 8, 'DF-L') == f('2x10', 2, 8, 'DF-L')
    assert f('2-2x10', 3, 8, 'DF-L') is None             # conflicting plies
    assert f('2x14', 2, 8, 'SP') is None


def test_2015_species_mapping():
    f = max_deck_beam_span_2015_ft
    for sp in ('DF-L', 'HF', 'SPF', 'redwood', 'Western red cedar',
               'ponderosa pine', 'red pine'):
        assert f('2x8', 2, 12, sp) == 58 / 12, sp
    assert f('2x8', 2, 12, 'SP') == 74 / 12
    # None / unrecognised: the shorter group per column
    assert f('2x8', 2, 12, None) == 58 / 12
    assert f('2x8', 2, 12, 'unobtainium') == 58 / 12
    # 4x6 exists only in the shared group, so an unknown species has no cell
    assert f('4x6', 1, 8, None) is None
    assert f('4x6', 1, 8, 'DF-L') == 66 / 12


def test_governing_is_lesser_of_per_cell_with_edition():
    n_cells = n15 = n21 = nboth = 0
    for species in SPECIES:
        for (g21, plies, size) in _INDEP21:
            if g21 != SPECIES[species][0]:
                continue
            for col, x in enumerate(COLS):
                v21, v15 = _expected_governing(species, plies, size, col)
                got, ed = max_deck_beam_span_governing(size, plies, x, species)
                n_cells += 1
                if v15 is None:
                    assert got == v21 / 12 and ed == '2021', (species, plies, size, x)
                    n21 += 1
                elif v15 < v21:
                    assert got == v15 / 12 and ed == '2015', (species, plies, size, x)
                    n15 += 1
                elif v21 < v15:
                    assert got == v21 / 12 and ed == '2021', (species, plies, size, x)
                    n21 += 1
                else:
                    assert got == v21 / 12 and ed == 'both', (species, plies, size, x)
                    nboth += 1
    # 8 species x 12 rows x 7 columns, grouped per species name
    assert n_cells == 8 * 12 * 7
    assert n15 > 0 and n21 > 0 and nboth > 0


def test_governing_counts():
    """Cells where 2015 governs, per 2021 species group (252 cells in all)."""
    counts = {}
    for grp, sp in (('SP', 'SP'), ('DF-L/HF/SPF', 'DF-L'), ('RW', 'redwood')):
        c15 = c21 = cb = 0
        for (g21, plies, size) in _INDEP21:
            if g21 != grp:
                continue
            for x in COLS:
                _, ed = max_deck_beam_span_governing(size, plies, x, sp)
                c15 += ed == '2015'
                c21 += ed == '2021'
                cb += ed == 'both'
        assert c15 + c21 + cb == 84
        counts[grp] = (c15, c21, cb)
        # same count from the independent transcriptions, no code lookup
        i15 = i21 = ib = 0
        for (g21, plies, size) in _INDEP21:
            if g21 != grp:
                continue
            for col in range(7):
                v21, v15 = _expected_governing(sp, plies, size, col)
                if v15 is None or v21 < v15:
                    i21 += 1
                elif v15 < v21:
                    i15 += 1
                else:
                    ib += 1
        assert (i15, i21, ib) == (c15, c21, cb)
    # (2015 governs, 2021 governs or is the only table, equal)
    assert counts == {'SP': (2, 31, 51), 'DF-L/HF/SPF': (50, 28, 6),
                      'RW': (31, 28, 25)}, counts
    assert sum(c[0] for c in counts.values()) == 83


def test_governing_edition_examples():
    g = max_deck_beam_span_governing
    # 2015 shorter: DF 2-2x6 at 16 ft is 3-1 (2015) vs 3-7 (2021)
    assert g('2x6', 2, 16, 'DF-L') == (37 / 12, '2015')
    # 2015 shorter: SP 3-2x6 at 6 ft is 8-2 (2015) vs 8-6 (2021)
    assert g('2x6', 3, 6, 'SP') == (98 / 12, '2015')
    # 2021 shorter: SP 2-2x12 at 16 ft is 7-5 (2021) vs 7-6 (2015)
    assert g('2x12', 2, 16, 'SP') == (89 / 12, '2021')
    # equal in both
    assert g('2x10', 2, 6, 'SP') == (124 / 12, 'both')
    # 2021 only (1-ply 2x)
    assert g('2x10', 1, 8, 'SP') == (72 / 12, '2021')
    # 2015 only (solid 4x)
    assert g('4x10', 1, 8, 'DF-L') == (103 / 12, '2015')
    # neither
    assert g('2x14', 2, 8, 'SP') == (None, None)
    assert g('2x10', 2, 19, 'SP') == (None, None)
    # under 6 ft: no 2021 reading, 2015 '<= 6' column
    assert g('2x10', 2, 4, 'SP') == (124 / 12, '2015')


def test_governing_between_columns_each_table_by_its_own_rule():
    # 2021 interpolates, 2015 steps up. SP 2-2x10 at 15 ft:
    #   2021: halfway 14 (6-9 = 81) and 16 (6-4 = 76) -> 78.5 in
    #   2015: the 16 ft column -> 76 in
    v, ed = max_deck_beam_span_governing('2x10', 2, 15, 'SP')
    assert (v, ed) == (76 / 12, '2015')
    # DF 3-2x12 at 15 ft: 2021 DF 14-16 -> (114+107)/2 = 110.5; 2015 16 col = 102
    v, ed = max_deck_beam_span_governing('2x12', 3, 15, 'DF-L')
    assert (v, ed) == (102 / 12, '2015')
    # 2021 can govern between columns: SP 2-2x12 at 15 ft:
    #   2021 (96 + 89)/2 = 92.5 vs 2015 16 ft column 90 -> 2015 still.
    v, ed = max_deck_beam_span_governing('2x12', 2, 15, 'SP')
    assert (v, ed) == (90 / 12, '2015')
    # never longer than either table
    for sp in SPECIES:
        for size in ('2x6', '2x8', '2x10', '2x12'):
            for plies in (2, 3):
                for j in (6.5, 7, 9, 11.3, 13, 15, 17.9):
                    v, _ = max_deck_beam_span_governing(size, plies, j, sp)
                    a = max_deck_beam_span_ft(size, plies, j, sp)
                    b = max_deck_beam_span_2015_ft(size, plies, j, sp)
                    assert v <= a + 1e-12 and v <= b + 1e-12


def test_governing_unknown_species_most_conservative():
    for size, plies in (('2x8', 2), ('2x10', 3), ('2x12', 2)):
        for x in COLS:
            vals = [max_deck_beam_span_governing(size, plies, x, s)[0]
                    for s in ('SP', 'DF-L', 'redwood')]
            assert max_deck_beam_span_governing(size, plies, x, None)[0] <= min(vals) + 1e-12
            assert max_deck_beam_span_governing(size, plies, x, 'zzz')[0] <= min(vals) + 1e-12


# -- round option on max_deck_beam_span_ft ------------------------------------

def test_round_default_is_unchanged_interpolation():
    # r11 behaviour, pinned: interpolation between columns, None outside 6-18
    assert max_deck_beam_span_ft('2x10', 2, 15, 'SP') == 78.5 / 12
    assert max_deck_beam_span_ft('2x10', 2, 15, 'SP', round=None) == 78.5 / 12
    assert max_deck_beam_span_ft('2x10', 2, 16, 'SP') == 76 / 12
    assert max_deck_beam_span_ft('2x10', 2, 5.9, 'SP') is None
    assert max_deck_beam_span_ft('2x10', 2, 18.1, 'SP') is None
    assert max_deck_beam_span_ft('2x10', 2, 16, 'SP') == 6 + 4 / 12


def test_round_up_reads_next_column_up_and_never_lengthens():
    for sp in (None, 'SP', 'DF-L', 'redwood'):
        for size in ('2x6', '2x8', '2x10', '2x12'):
            for plies in (1, 2, 3):
                for j in (6, 6.01, 7, 8, 9.99, 10, 11, 13.5, 15, 17.5, 18):
                    up = max_deck_beam_span_ft(size, plies, j, sp, round='up')
                    col = next(x for x in COLS if j <= x)
                    assert up == max_deck_beam_span_ft(size, plies, col, sp), (sp, size, plies, j)
                    assert up <= max_deck_beam_span_ft(size, plies, j, sp) + 1e-12
    # the result is a table cell, not a rounded span: 6-4 is 6.333... ft
    assert max_deck_beam_span_ft('2x10', 2, 15, 'SP', round='up') == 76 / 12
    assert max_deck_beam_span_ft('2x10', 2, 15, 'SP', round='up') != 6.0


def test_round_up_edges_and_errors():
    f = max_deck_beam_span_ft
    assert f('2x10', 2, 4, 'SP', round='up') == 124 / 12   # under 6 reads the 6 column
    assert f('2x10', 2, 18, 'SP', round='up') == 6.0
    assert f('2x10', 2, 18.01, 'SP', round='up') is None   # no extrapolation
    assert f('2x14', 2, 8, 'SP', round='up') is None
    assert f('2x10', 2, float('nan'), 'SP', round='up') is None
    for bad in ('down', 'UP', True, 1):
        with pytest.raises(ValueError):
            f('2x10', 2, 8, 'SP', round=bad)
    # round is keyword-compatible: the old 4-argument call still works
    assert f('2x10', 2, 8, 'SP') == 108 / 12
    # governing passes round through to the 2021 side only
    v, ed = max_deck_beam_span_governing('2x10', 2, 15, 'SP', round='up')
    assert (v, ed) == (76 / 12, 'both')


def test_round_up_matches_min_deck_beam_input_rounding():
    """min_deck_beam rounds its joist-span input UP to a column (6..16) and
    caps at 16; round='up' is the same direction on R507.5(1)."""
    for j, col in ((7, 8), (9, 10), (11, 12), (13, 14), (15, 16)):
        assert (max_deck_beam_span_ft('2x10', 2, j, 'SP', round='up')
                == max_deck_beam_span_ft('2x10', 2, col, 'SP'))
        assert min_deck_beam(j, 8.9) == min_deck_beam(col, 8.9)


# -- defaults unchanged ---------------------------------------------------------

def test_default_return_of_max_deck_beam_span_ft_is_still_2021_only():
    for (g21, plies, size), txt in _INDEP21.items():
        sp = {'SP': 'SP', 'DF-L/HF/SPF': 'DF-L', 'RW': 'redwood'}[g21]
        for col, x in enumerate(COLS):
            assert max_deck_beam_span_ft(size, plies, x, sp) == _ftin(txt)[col] / 12
    # a 2015-only size is still None in the 2021 function
    assert max_deck_beam_span_ft('4x10', 1, 8, 'DF-L') is None


def test_legacy_min_deck_beam_untouched():
    assert min_deck_beam(8, 8.9) == '1-2x12'
    assert min_deck_beam(16, 8.9) == '2-2x10'
    assert min_deck_beam(16, 8.91) == '2-2x12'
    assert ct.DECK_BEAM_SPANS['2-2x10'][16] == 8.9


# -- DF-L/HF/SPF 1-2x12 at 16 and 18 ft ----------------------------------------

def test_df_1_2x12_cell_kept_at_the_lower_printed_value():
    tab = ct.DECK_BEAM_R507_5_SPANS_IN['DF-L/HF/SPF']
    assert tab[(1, '2x12')] == (93, 81, 72, 66, 60, 45, 42)
    assert tab[(1, '2x12')][5:] == tab[(1, '2x10')][5:] == (45, 42)  # 3-9, 3-6
    assert max_deck_beam_span_ft('2x12', 1, 16, 'DF-L') == (3 * 12 + 9) / 12
    assert max_deck_beam_span_ft('2x12', 1, 18, 'DF-L') == (3 * 12 + 6) / 12
    # the 14 ft cell (5-0) is longer than the 16 ft cell, so the quirk is
    # visible: this is the printed table, kept (it errs conservative)
    assert max_deck_beam_span_ft('2x12', 1, 14, 'DF-L') == 5.0
    assert max_deck_beam_span_governing('2x12', 1, 16, 'HF') == (3.75, '2021')
    src = open(os.path.join(os.path.dirname(HERE), 'code_tables.py'),
               encoding='utf-8').read()
    assert 'UNVERIFIED' in src and '1-2x12 at 16 and 18 ft' in src


def test_new_code_is_ascii_only():
    src = open(os.path.join(os.path.dirname(HERE), 'code_tables.py'),
               encoding='utf-8').read()
    a = src.index('IRC 2015 Table R507.6')
    b = src.index('def min_rafter')
    assert all(ord(c) < 128 for c in src[a:b])
