# -*- coding: utf-8 -*-
"""
DennCad qb-r14 (CQ 6:31 AM / GC 6:32 AM) on top of bbef67f + f4e444d:
deck beams from code_tables.max_deck_beam_span_ft (IRC 2021 Table
R507.5(1)), next joist-span column up, minimum 3 posts per beam.
"""
import csv
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from code_tables import max_deck_beam_span_ft, DECK_BEAM_R507_5_JOIST_FT
from estimator import MaterialEstimator, EstimatorSettings
import test_takeoff_accuracy as T


def _beam_lines(rep):
    return [ln for ln in rep.lines
            if 'beam' in ln.description.lower()
            and 'Deck' in (ln.category or '')
            and 'joist' not in ln.description.lower()]


def _deck_posts(rep):
    return [ln for ln in rep.lines if 'drawn posts' in (ln.notes or '')]


def test_max_deck_beam_span_ft_2_2x10_sp_at_16_is_6ft4():
    # Quoted from code_tables (Prince / GC): 2-2x10 SP, 16 ft joist span.
    assert max_deck_beam_span_ft('2x10', 2, 16, 'SP') == 6 + 4 / 12
    assert 16 in DECK_BEAM_R507_5_JOIST_FT


def test_joist_span_uses_next_column_not_interpolation():
    # 15.1 ft interpolates between 14 (6'-9") and 16 (6'-4"). The takeoff
    # must use the next column up (16), read from DECK_BEAM_R507_5_JOIST_FT.
    col = MaterialEstimator._deck_beam_joist_column(15.1)
    assert col == 16
    assert col in DECK_BEAM_R507_5_JOIST_FT
    interpolated = max_deck_beam_span_ft('2x10', 2, 15.1, 'SP')
    tabulated = max_deck_beam_span_ft('2x10', 2, col, 'SP')
    assert tabulated == 6 + 4 / 12
    assert interpolated != tabulated
    # B3 10:29 (GC-check-B3): 2024 R507.5(1) joist-span & cantilever columns.
    # 15.1 ft rounds up to 16&0 (c6; B3 GC 11:32 all 360 cells loaded):
    # SP 2-2x8 at 6'-5" on 3 posts (12 ft / 2 = 6 ft).
    spec, post_sp, used, note, pe = MaterialEstimator()._deck_beam_from_table(
        15.1, 12.0, 'SP', 0)
    assert not pe and used == 16 and abs(post_sp - 77 / 12) < 1e-9 and spec == '2-2x8'
    assert 'Max post spacing 6\'-5" per 2024 IRC Table R507.5(1), SP No.2, 40 psf, joist span 16 ft' in note


def test_wren_rear_deck_2x10_spacing_and_four_drawn_posts_pass():
    # Wren Rear Deck is 11 x 16 ft, attached: 16 ft joist span, 11 ft beam
    # (12' stock). 2-2x10 SP at column 16 is 6'-4"; 3 posts (min) on 11 ft
    # are 5'-6" spans, under the table. 4 drawn posts pass; no warning.
    # B3 10:29 (GC-check-B3): 2024 R507.5(1) joist-span & cantilever columns.
    # 16&0 is SP c6 (GC 11:32 cells). GC 11:15: at a post tie 2-ply ranks
    # ahead of 1-ply, so 2-2x8 at 6'-5" on 3 posts (5'-6" spans), BCS cap.
    rep = T.drawing_report()
    beams = _beam_lines(rep)
    assert beams and '2-ply 2x8' in beams[0].description and int(beams[0].qty) == 2
    note = 'Max post spacing 6\'-5" per 2024 IRC Table R507.5(1), SP No.2, 40 psf, joist span 16 ft'
    assert beams[0].notes == note
    posts = _deck_posts(rep)
    assert posts and int(posts[0].qty) == 4
    assert '3 per beam' in posts[0].notes
    assert not any('drawn deck posts' in w and 'beam table wants' in w
                   for w in rep.warnings)


def test_minimum_three_posts_per_beam():
    # A short attached deck: table spacing would allow 2 posts; floor is 3.
    house = {'type': 'room', 'x': 0, 'y': 0, 'w': 120, 'h': 192, 'label': 'Main'}
    deck = {'type': 'room', 'x': 0, 'y': 192, 'w': 96, 'h': 96, 'label': 'Rear Deck'}
    walls = [
        {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 120, 'y2': 0},
        {'type': 'wall', 'x1': 120, 'y1': 0, 'x2': 120, 'y2': 192},
        {'type': 'wall', 'x1': 120, 'y1': 192, 'x2': 0, 'y2': 192},
        {'type': 'wall', 'x1': 0, 'y1': 192, 'x2': 0, 'y2': 0},
    ]
    s = T._settings([], post_height_ft=3.0, num_stories=1)
    rep = MaterialEstimator().run([house, deck, *walls], s)
    posts = [ln for ln in rep.lines
             if 'Deck' in (ln.category or '') and ' post ' in f' {ln.description.lower()} '
             and 'guard' not in ln.description.lower() and 'drawn' not in (ln.notes or '')]
    # No drawn posts: counted from the table, at least 3.
    assert posts and int(posts[0].qty) >= 3
    assert MaterialEstimator._posts_per_beam(8.0, 6 + 4 / 12) == 3


def test_beyond_the_table_is_supplier_pe_and_none():
    assert max_deck_beam_span_ft('2x10', 2, 19, 'SP') is None
    assert MaterialEstimator._deck_beam_joist_column(19) is None
    spec, post_sp, col, note, pe = MaterialEstimator()._deck_beam_from_table(
        19.0, 12.0, 'SP', 0)
    assert pe and post_sp is None and col is None
    assert 'per supplier/PE' in note
    assert 'past 2024 IRC Table R507.5(1)' in note  # B3 9:26: 2024 only
    # A 20 ft joist span on a real attached deck emits the same note.
    house = {'type': 'room', 'x': 0, 'y': 0, 'w': 144, 'h': 192, 'label': 'Main'}
    deck = {'type': 'room', 'x': 0, 'y': 192, 'w': 144, 'h': 240, 'label': 'Rear Deck'}
    walls = [
        {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 144, 'y2': 0},
        {'type': 'wall', 'x1': 144, 'y1': 0, 'x2': 144, 'y2': 192},
        {'type': 'wall', 'x1': 144, 'y1': 192, 'x2': 0, 'y2': 192},
        {'type': 'wall', 'x1': 0, 'y1': 192, 'x2': 0, 'y2': 0},
    ]
    s = T._settings([], post_height_ft=3.0, num_stories=1)
    rep = MaterialEstimator().run([house, deck, *walls], s)
    beams = _beam_lines(rep)
    assert beams and 'per supplier/PE' in beams[0].notes


def test_snow_over_40_psf_is_supplier_pe():
    house = {'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 192, 'label': 'Main'}
    deck = {'type': 'room', 'x': 0, 'y': 192, 'w': 132, 'h': 192, 'label': 'Rear Deck'}
    walls = [
        {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 240, 'y2': 0},
        {'type': 'wall', 'x1': 240, 'y1': 0, 'x2': 240, 'y2': 192},
        {'type': 'wall', 'x1': 240, 'y1': 192, 'x2': 0, 'y2': 192},
        {'type': 'wall', 'x1': 0, 'y1': 192, 'x2': 0, 'y2': 0},
    ]
    s = T._settings([], post_height_ft=3.0, num_stories=1, ground_snow_psf=50)
    rep = MaterialEstimator().run([house, deck, *walls], s)
    beams = _beam_lines(rep)
    assert beams
    assert 'over 40 psf' in beams[0].notes and 'per supplier/PE' in beams[0].notes
    # 40 psf and unset still use the 40 psf table.
    _, _, _, note, pe = MaterialEstimator()._deck_beam_from_table(16, 11, 'SP', 40)
    assert not pe and "6'-5\"" in note  # B3 GC 11:32: SP c6 2-2x8 (2-ply first)
    _, _, _, note0, pe0 = MaterialEstimator()._deck_beam_from_table(16, 11, 'SP', 0)
    assert not pe0 and "6'-5\"" in note0


def test_beam_cantilever_limit_is_quarter_of_adjacent_span():
    # If a beam overhang is used, it stays ≤ 1/4 of the adjacent post span.
    assert MaterialEstimator._max_beam_overhang_ft(6.0) == 1.5
    assert MaterialEstimator._max_beam_overhang_ft(6 + 4 / 12) == (6 + 4 / 12) / 4
    src = open(__import__('estimator', fromlist=['__file__']).__file__, encoding='utf-8').read()
    assert '_max_beam_overhang_ft' in src
    assert '1/4' in src
