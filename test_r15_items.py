# -*- coding: utf-8 -*-
"""
DennCad qb-r15 (CQ 7:01 AM / GC recheck of f98d99a): 3-ply 6x6 and
cap, prefer_2ply_beams, freestanding footing tributary, middle-beam
span + PE note, supplier/PE warnings.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import MaterialEstimator, EstimatorSettings
import test_takeoff_accuracy as T


BOTH_SIDES = ('beam carries joists from both sides: outside Table '
              'R507.5, supplier/PE to confirm')


def _house_and_deck(dw=240, dh=144, hx=0, hy=0, hw=240, hh=192, label='Rear Deck'):
    house = {'type': 'room', 'x': hx, 'y': hy, 'w': hw, 'h': hh, 'label': 'Main'}
    deck = {'type': 'room', 'x': 0, 'y': hh, 'w': dw, 'h': dh, 'label': label}
    walls = [
        {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': hw, 'y2': 0},
        {'type': 'wall', 'x1': hw, 'y1': 0, 'x2': hw, 'y2': hh},
        {'type': 'wall', 'x1': hw, 'y1': hh, 'x2': 0, 'y2': hh},
        {'type': 'wall', 'x1': 0, 'y1': hh, 'x2': 0, 'y2': 0},
    ]
    return [house, deck, *walls]


def _deck_lines(rep, *need):
    out = []
    for ln in rep.lines:
        if 'Deck' not in (ln.category or ''):
            continue
        blob = f'{ln.description} {ln.notes}'
        if all(n.lower() in blob.lower() for n in need):
            out.append(ln)
    return out


def test_prefer_2ply_beams_defaults_false():
    assert EstimatorSettings().prefer_2ply_beams is False


def test_three_ply_beam_gets_6x6_abu66_and_3ply_cap():
    # qb-gc3 owner (posts no more than 8 ft apart): the 20 x 12 deck now
    # takes 2-2x10 on 4 posts, so this uses a 16 x 16 attached deck (16 ft
    # beam, 16 ft joists): 3-2x12 at 9'-4", 3 posts at 8 ft. 3-ply needs a
    # 6x6, ABU66, and a 3-ply cap (R507.5.1), even when the post setting is
    # 4x4.
    s = T._settings([], post_height_ft=3.0, num_stories=1, post_size='4x4')
    rep = MaterialEstimator().run(_house_and_deck(192, 192), s)
    beams = [ln for ln in rep.lines
             if 'Deck' in (ln.category or '') and '3-ply 2x12 beam' in ln.description]
    assert beams
    posts = [ln for ln in rep.lines
             if 'Deck' in (ln.category or '')
             and ' post ' in f' {ln.description.lower()} '
             and 'guard' not in ln.description.lower()]
    assert posts and '6x6' in posts[0].description and int(posts[0].qty) == 3
    assert '4x4' not in posts[0].description
    bases = [ln for ln in rep.lines if 'Deck' in (ln.category or '')
             and 'ABU66 post base' in ln.description]
    caps = [ln for ln in rep.lines if 'Deck' in (ln.category or '')
            and 'post-to-beam cap (3-ply on 6x6)' in ln.description]
    assert bases and int(bases[0].qty) == 3
    assert caps and int(caps[0].qty) == 3
    assert 'R507.5.1' in caps[0].notes
    assert 'full bearing' in caps[0].notes
    for ln in bases + caps:
        assert 'anchor' not in ln.description.lower()
        assert 'anchor' not in (ln.notes or '').lower()
    # No leftover 2-ply BCS cap on this 3-ply beam.
    assert not [ln for ln in rep.lines if 'Deck' in (ln.category or '')
                and 'BCS2-2/4 post-to-beam cap' in ln.description]  # B3 GC-A30
    ftg = [ln for ln in rep.lines if 'Deck' in (ln.category or '')
           and 'footing tube form' in ln.description]
    assert ftg and '20"' in ftg[0].description and '64 sqft' in ftg[0].notes


def test_prefer_2ply_beams_picks_2ply_with_more_posts():
    s = T._settings([], post_height_ft=3.0, num_stories=1, post_size='4x4',
                    prefer_2ply_beams=True)
    rep = MaterialEstimator().run(_house_and_deck(240, 144), s)
    # 2-2x10 at 7'-4" and 2-2x12 at 8'-7" both need 4 posts; the
    # shallower 2-ply wins. Footings stay 16" at 40 sf.
    beams = [ln for ln in rep.lines
             if 'Deck' in (ln.category or '') and '2-ply 2x10 beam' in ln.description]
    assert beams
    assert not [ln for ln in rep.lines
                if 'Deck' in (ln.category or '') and '3-ply' in ln.description]
    posts = [ln for ln in rep.lines
             if 'Deck' in (ln.category or '')
             and ' post ' in f' {ln.description.lower()} '
             and 'guard' not in ln.description.lower()]
    assert posts and '4x4' in posts[0].description and int(posts[0].qty) == 4
    bases = [ln for ln in rep.lines if 'Deck' in (ln.category or '')
             and 'ABU44 post base' in ln.description]
    caps = [ln for ln in rep.lines if 'Deck' in (ln.category or '')
            and 'BCS2-2/4 post-to-beam cap' in ln.description]  # B3 GC-A30
    assert bases and caps and int(bases[0].qty) == 4
    ftg = [ln for ln in rep.lines if 'Deck' in (ln.category or '')
           and 'footing tube form' in ln.description]
    assert ftg and '16"' in ftg[0].description and '40 sqft' in ftg[0].notes


def test_freestanding_20x16_footings_are_18_in():
    # Joists 16 ft, beam run 20 ft, two edge beams, 2-2x12 at 7'-5"
    # (4 posts/beam). Tributary is (16/2)*(20/(4-1)) = 53 sf -> 18",
    # not the old (16/(2*2))*... = 27 sf -> 14".
    house = {'type': 'room', 'x': 0, 'y': 2000, 'w': 240, 'h': 192, 'label': 'Main'}
    deck = {'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 192, 'label': 'Deck'}
    s = T._settings([], post_height_ft=3.0, num_stories=1)
    rep = MaterialEstimator().run([house, deck], s)
    ftg = [ln for ln in rep.lines if 'Deck' in (ln.category or '')
           and 'footing tube form' in ln.description]
    assert ftg, 'expected deck footing line'
    assert '18"' in ftg[0].description, ftg[0].description
    assert '14"' not in ftg[0].description
    assert '53 sqft' in ftg[0].notes
    assert MaterialEstimator._posts_per_beam(20.0, 7 + 5 / 12) == 4


def test_middle_beam_uses_sum_of_adjoining_spans_and_pe_note():
    # 20 ft joist span, 2 dropped beams: last bay 8 ft, 24" cantilever
    # leaves a 10 ft front bay; middle beam is sized at 10+8 = 18 ft,
    # not a flat 8.0, and the both-sides PE note is printed.
    assert MaterialEstimator._middle_beam_design_span_ft(20.0, 2, 2.0, 8.0) == 18.0
    room = {'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 360, 'label': 'Deck'}
    s = EstimatorSettings(building_type='deck', post_height_ft=3.0, post_size='4x4')
    rep = MaterialEstimator().run([room], s)
    beams = [ln for ln in rep.lines if 'cantilever beam' in ln.description.lower()
             and ln.notes]
    assert beams
    note = beams[0].notes
    assert BOTH_SIDES in note
    assert 'sized for a 8.0 ft joist span' not in note
    assert 'sized for a 18.0 ft joist span' in note
    assert 'joist span 18 ft' in note
    assert BOTH_SIDES in rep.warnings


def test_joist_span_over_18_and_snow_over_40_are_report_warnings():
    house = {'type': 'room', 'x': 0, 'y': 0, 'w': 144, 'h': 192, 'label': 'Main'}
    long = {'type': 'room', 'x': 0, 'y': 192, 'w': 144, 'h': 240, 'label': 'Rear Deck'}
    walls = [
        {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 144, 'y2': 0},
        {'type': 'wall', 'x1': 144, 'y1': 0, 'x2': 144, 'y2': 192},
        {'type': 'wall', 'x1': 144, 'y1': 192, 'x2': 0, 'y2': 192},
        {'type': 'wall', 'x1': 0, 'y1': 192, 'x2': 0, 'y2': 0},
    ]
    s = T._settings([], post_height_ft=3.0, num_stories=1)
    rep = MaterialEstimator().run([house, long, *walls], s)
    assert any('past IRC 2015 Table R507.6 / 2021 Table R507.5(1)' in w and 'per supplier/PE' in w
               for w in rep.warnings)

    deck = {'type': 'room', 'x': 0, 'y': 192, 'w': 132, 'h': 192, 'label': 'Rear Deck'}
    walls2 = [
        {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 240, 'y2': 0},
        {'type': 'wall', 'x1': 240, 'y1': 0, 'x2': 240, 'y2': 192},
        {'type': 'wall', 'x1': 240, 'y1': 192, 'x2': 0, 'y2': 192},
        {'type': 'wall', 'x1': 0, 'y1': 192, 'x2': 0, 'y2': 0},
    ]
    house2 = {'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 192, 'label': 'Main'}
    s2 = T._settings([], post_height_ft=3.0, num_stories=1, ground_snow_psf=50)
    rep2 = MaterialEstimator().run([house2, deck, *walls2], s2)
    assert any('over 40 psf' in w and 'per supplier/PE' in w for w in rep2.warnings)

BOTH_NOTE = (
    "Max post spacing 6'-4\" per IRC 2015 Table R507.6 / 2021 Table R507.5(1) "
    "(both), SP No.2, 40 psf, joist span 16 ft")


def test_governing_edition_label_2015():
    # DF-L 2x group is shorter in 2015 than 2021. A 16 ft joist / 12 ft
    # beam picks 3-2x8 at 6'-0" (2015); the note cites R507.6 only.
    from code_tables import max_deck_beam_span_governing
    ft, ed = max_deck_beam_span_governing('2x8', 3, 16, 'DF-L', round='up')
    assert ed == '2015'
    expect = (
        "Max post spacing 6'-0\" per IRC 2015 Table R507.6, DF-L No.2, "
        "40 psf, joist span 16 ft")
    spec, post_sp, col, note, pe = MaterialEstimator()._deck_beam_from_table(
        16.0, 12.0, 'DF-L', 0)
    assert not pe and spec == '3-2x8' and col == 16
    assert note == expect
    assert MaterialEstimator._deck_beam_table_cite('2015') == 'IRC 2015 Table R507.6'


def test_governing_edition_label_2021():
    # SP 2-2x12 at 16 ft: 2021 is 7'-5", 2015 is 7'-6"; lesser governs.
    # A 20 ft beam needs 4 posts at 7'-5" vs 5 at 6'-4", so 2-2x12 wins.
    from code_tables import max_deck_beam_span_governing
    ft, ed = max_deck_beam_span_governing('2x12', 2, 16, 'SP', round='up')
    assert ed == '2021' and abs(ft - (7 + 5 / 12)) < 1e-9
    expect = (
        "Max post spacing 7'-5\" per IRC 2021 Table R507.5(1), SP No.2, "
        "40 psf, joist span 16 ft")
    spec, post_sp, col, note, pe = MaterialEstimator()._deck_beam_from_table(
        16.0, 20.0, 'SP', 0)
    assert not pe and spec == '2-2x12' and col == 16
    assert note == expect
    assert MaterialEstimator._deck_beam_table_cite('2021') == 'IRC 2021 Table R507.5(1)'


def test_governing_edition_label_both_and_wren_deck():
    # SP 2-2x10 at 16 ft: 2015 and 2021 are both 6'-4".
    from code_tables import max_deck_beam_span_governing
    ft, ed = max_deck_beam_span_governing('2x10', 2, 16, 'SP', round='up')
    assert ed == 'both' and abs(ft - (6 + 4 / 12)) < 1e-9
    assert MaterialEstimator._deck_beam_table_cite('both') == (
        'IRC 2015 Table R507.6 / 2021 Table R507.5(1) (both)')
    spec, post_sp, col, note, pe = MaterialEstimator()._deck_beam_from_table(
        16.0, 11.0, 'SP', 0)
    assert not pe and spec == '2-2x10' and col == 16
    assert note == BOTH_NOTE
    # Wren Rear Deck: same cell, 3 posts needed, 4 drawn, no shortfall.
    rep = T.drawing_report()
    beams = [ln for ln in rep.lines
             if 'Deck' in (ln.category or '') and '2x10' in ln.description
             and 'beam' in ln.description.lower()
             and 'joist' not in ln.description.lower()]
    assert beams and beams[0].notes == BOTH_NOTE
    posts = [ln for ln in rep.lines if 'drawn posts' in (ln.notes or '')]
    assert posts and int(posts[0].qty) == 4
    assert '3 per beam' in posts[0].notes
    assert not any('drawn deck posts' in w and 'beam table wants' in w
                   for w in rep.warnings)
