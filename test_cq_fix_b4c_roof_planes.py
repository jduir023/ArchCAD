# -*- coding: utf-8 -*-
"""GC-check-INTEG roof-on #2 / #3 (2026-12-06).

Rafters follow the drawn roof planes at the drawn spacing: with two or more
drawn roof pieces over one roof mass, each piece is framed on its own box
and its own drawn ridge. kyle2 (four pieces) was framed as one 116 x 50 ft
gable: 76 rafters before B4-9 (ridge on Y), 176 after (ridge on the long
X side) and a single 120 ft LVL. LVL ridges are listed as supplier lengths
up to 24 ft, spliced only over a post or bearing.
"""
import json
import os

import pytest

import estimator as E
from estimator import MaterialEstimator, lvl_ridge_pieces
from roof_hardware_data import station_count
import test_takeoff_accuracy as T

HERE = os.path.dirname(os.path.abspath(__file__))
KYLE2 = os.path.join(HERE, 'kyle2.acad')


def _kyle2_items():
    with open(KYLE2, encoding='utf-8') as f:
        return [dict(i) for i in json.load(f)['items']]


def _run(items, **kw):
    return MaterialEstimator().run(items, T._settings(T._sections(False), **kw))


STICK_B = dict(roof_framing='stick', roof_pitch=4,
               foundation_type='footer_block', ceiling_ht_ft=12.0)


def _qty(rep, needle):
    return sum(l.qty for l in rep.lines
               if l.category == 'Roof Framing' and needle in l.description)


@pytest.mark.parametrize('ridge, want', [
    (54, (3, 18)), (120, (5, 24)), (24, (1, 24)), (43, (2, 22)),
    (8.5, (1, 10)), (34, (2, 18)), (60, (3, 20)), (0, (0, 0)),
])
def test_lvl_pieces_are_supplier_lengths(ridge, want):
    n, length = lvl_ridge_pieces(ridge)
    assert (n, length) == want
    if n:
        assert length in E.LVL_STOCK_LENGTHS_FT and length <= 24
        assert n * length >= ridge


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_kyle2_common_rafters_follow_the_drawn_pieces():
    rep = _run(_kyle2_items(), **STICK_B)
    # Upper roof 56 x 41 ft ridge X (eave 56 ft), two wings 30 x 50 ft ridge
    # X (eave 30 ft), at the drawn 16 in. spacing, both sides.
    want = 2 * (station_count(672, 16) + 2 * station_count(360, 16))
    assert want == 182
    assert _qty(rep, ' rafter ×') - _qty(rep, 'barge') - _qty(rep, 'hip rafter') \
        - _qty(rep, 'jack rafter') - _qty(rep, '2x6 rafter') == want
    # The ridgeless strip (56 x 9 ft) is a hip, as the 3D view draws it.
    assert _qty(rep, 'hip rafter') == 4
    assert _qty(rep, 'jack rafter') > 0
    # No 116 ft plan-box gable any more.
    assert not any("× 120'" in l.description for l in rep.lines)


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_kyle2_lvl_is_stock_pieces_with_pe_note():
    rep = _run(_kyle2_items(), **STICK_B)
    lvl = [l for l in rep.lines if 'engineered ridge beam (LVL)' in l.description]
    assert lvl
    for l in lvl:
        length = int(l.description.split('×')[1].strip().rstrip("'"))
        assert length in E.LVL_STOCK_LENGTHS_FT and length <= 24
        assert 'size by LVL supplier or licensed PE' in l.notes
        assert 'spliced only over a post or bearing' in l.notes
    # Upper roof 56 + 2 x 2 ft rakes = 60 lf (3 x 20); wings 34 lf (2 x 18 each).
    got = sorted((l.description, l.qty) for l in lvl)
    assert got == [("engineered ridge beam (LVL) × 18'", 4),
                   ("engineered ridge beam (LVL) × 20'", 3)], got


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_kyle2_trusses_follow_the_drawn_pieces():
    rep = _run(_kyle2_items())                     # preset A: hip trusses
    units = sum(l.qty for l in rep.lines if l.category == 'Roof Framing'
                and 'roof truss' in l.description)
    want = station_count(672, 24) * 2 + 2 * station_count(360, 24)
    assert units == want, units
    # Spans are the drawn pieces' own (41, 9, 50 ft), not the 50 ft box.
    spans = sorted({l.description.split("'")[0] for l in rep.lines
                    if l.category == 'Roof Framing'
                    and l.description.endswith('chords)')})
    assert spans == ['41', '50', '9'], spans


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_flag_off_keeps_the_plan_box(monkeypatch):
    monkeypatch.setattr(E, 'ROOF_FRAME_PER_DRAWN_PIECE', False)
    rep = _run(_kyle2_items(), **STICK_B)
    assert _qty(rep, '2x8 rafter') == 2 * station_count(1392, 16) == 176


def test_one_drawn_piece_keeps_the_plan_box_path(monkeypatch):
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'label': 'Shop'},
             {'type': 'roof', 'x': -24, 'y': -24, 'w': 528, 'h': 408,
              'pitch': 6, 'ridge': 'x'}]
    on = _run([dict(i) for i in items], **STICK_B)
    monkeypatch.setattr(E, 'ROOF_FRAME_PER_DRAWN_PIECE', False)
    off = _run([dict(i) for i in items], **STICK_B)
    key = lambda r: sorted((l.category, l.description, l.qty) for l in r.lines)
    assert key(on) == key(off)


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_kyle2_ceiling_joists_parallel_to_the_drawn_rafters():
    rep = _run(_kyle2_items(), **STICK_B)
    cj = [l for l in rep.lines if 'ceiling joist' in l.description]
    notes = ' '.join(l.notes or '' for l in cj)
    # Wings: rafters span the 50 ft Y side (ridge X), so do the joists.
    assert 'spanning 50.0 ft' in notes
    assert 'spanning 41.0 ft' in notes          # centre room under Upper roof
    assert sum(l.qty for l in cj) == 2 * (station_count(672, 16)
                                          + 2 * station_count(360, 16))

@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_kyle2_ridge_cap_is_the_drawn_pieces_ridges():
    rep = _run(_kyle2_items(), **STICK_B)
    cap = [l for l in rep.lines if l.description.startswith('Ridge cap shingles')]
    assert len(cap) == 1
    # Upper 56 + 4 = 60, wings 30 + 4 = 34 each, strip hip 56 - 9 = 47 (+ hips).
    assert cap[0].notes.startswith('175 lf ridge + ')
    # Area / eaves stay on the plan outline (no shared edge counted twice).
    und = next(l for l in rep.lines if l.description.startswith('Synthetic roof underlayment'))
    assert und.notes == '6337 sqft roof area'
