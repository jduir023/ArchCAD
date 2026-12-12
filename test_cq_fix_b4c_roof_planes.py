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
        - _qty(rep, 'jack rafter') - _qty(rep, '2x6 rafter') == want + 20   # OWNER6 GC: +10% waste on the Upper roof commons (43 -> 48, 139 -> 154)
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
        assert 'joints at' in l.notes
    # GC-check-INTEG-f101ca4 #2 / 27c34f1 #3: no silent equal lengths.
    # Upper roof 58 lf (both rakes now exterior, +1 ft each) = 24+24+10;
    # each wing 30 + 1 ft drawn rake overhang = 31 = 24+8; strip hip 47 = 24+24.
    got = sorted((l.description, l.qty) for l in lvl)
    assert got == [("engineered ridge beam (LVL) × 10'", 1),
                   ("engineered ridge beam (LVL) × 24'", 6),
                   ("engineered ridge beam (LVL) × 8'", 2)], got
    spl = [w for w in rep.warnings if w.startswith('LVL splice at ')]
    assert len(spl) == 5, spl
    assert all(w.endswith(E.LVL_SPLICE_WARNING) for w in spl)
    assert any('"Main roof (1 of 2)"' in w for w in spl)
    assert any('"Main roof (2 of 2)"' in w for w in spl)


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
    # Wings span the short 30 ft side, not the 50 ft run (GC-check-INTEG-27c34f1 #2).
    assert 'spanning 30.0 ft' in notes
    assert 'spanning 50.0 ft' not in notes
    assert 'spanning 41.0 ft' in notes          # centre room under Upper roof
    assert sum(l.qty for l in cj) == 2 * (station_count(672, 16)
                                          + 2 * station_count(600, 16)) == 242
    assert E.CEILING_JOIST_LAP_NEEDS_BEARING in notes
    assert 'No drawn bearing wall or beam' in notes
    assert E.CEILING_JOIST_LAP_NEEDS_BEARING in rep.warnings

@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_kyle2_ridge_cap_is_the_drawn_pieces_ridges():
    rep = _run(_kyle2_items(), **STICK_B)
    cap = [l for l in rep.lines if l.description.startswith('Ridge cap shingles')]
    assert len(cap) == 1
    # Upper 56 (rakes inside), wings 30 + 1 ft exterior rake = 31 each,
    # strip hip 56 - 9 = 47 (+ hips).
    assert cap[0].notes.startswith('167 lf ridge + ')
    # Roofing uses the same clipped piece area as the sheathing (#1 / #3).
    und = next(l for l in rep.lines if l.description.startswith('Synthetic roof underlayment'))
    sh = next(l for l in rep.lines if l.description.startswith('Architectural shingles'))
    osb = next(l for l in rep.lines if l.description.startswith('7/16" OSB roof sheathing'))
    # One geometry for stick, trusses and 3D: the Upper's ridge is off-centre
    # and both faces hold the drawn 4/12 (owner Dec 6 2026, 9:17 PM CT; the
    # short side's eave is higher), so the area is 6662 sqft (6615 with the
    # far face at 2.56/12 between 28a4434 and this rule).
    assert und.notes == '6662 sqft roof area'
    assert '6662 sqft' in sh.notes and '6662 sqft' in osb.notes



# ---- GC-check-INTEG-f101ca4 (kyle2 / kyles held) -------------------------

KYLES = os.path.join(HERE, 'kyles monstrosity.acad')


def _items(path):
    with open(path, encoding='utf-8') as f:
        return [dict(i) for i in json.load(f)['items']]


def _osb(rep):
    l = next(l for l in rep.lines if l.description.startswith('7/16" OSB roof sheathing'))
    return l.qty, l.notes


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_f101_1_piece_warnings_are_carried():
    rep = _run(_kyle2_items(), **STICK_B)
    roofw = [w for w in rep.warnings if 'roof' in w.lower() or 'rafter' in w.lower()
             or 'ridge' in w.lower() or 'ceiling joist' in w.lower()]
    assert len(roofw) >= 7, roofw
    assert 'Ceiling joists need a center bearing wall or beam to lap on.' in rep.warnings


@pytest.mark.parametrize('ridge, sup, pieces, joints', [
    (56, [], [24, 24, 8], [(24.0, False), (48.0, False)]),
    (40, [20.0], [20, 20], [(20.0, True)]),
    (44, [22.0, 30.0], [22, 22], [(22.0, True)]),
    (24, [10.0], [24], []),
    (60, [20.0, 40.0], [20, 20, 20], [(20.0, True), (40.0, True)]),
    (50, [30.0], [24, 8, 20], [(24.0, False), (30.0, True)]),
])
def test_f101_2_splice_plan_prefers_supports(ridge, sup, pieces, joints):
    got_p, got_j = E.lvl_splice_plan(ridge, sup)
    assert sorted(got_p) == sorted(pieces) and got_j == joints, (got_p, got_j)
    assert all(p in E.LVL_STOCK_LENGTHS_FT for p in got_p)


def test_f101_2_joint_over_a_drawn_post_has_no_warning():
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'label': 'A'},
             {'type': 'room', 'x': 480, 'y': 0, 'w': 480, 'h': 360, 'label': 'B'},
             {'type': 'roof', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'pitch': 4,
              'ridge': 'x', 'overhang_in': 0, 'label': 'West'},
             {'type': 'roof', 'x': 480, 'y': 0, 'w': 480, 'h': 360, 'pitch': 4,
              'ridge': 'x', 'overhang_in': 0, 'label': 'East'},
             {'type': 'post', 'x': 240, 'y': 180}, {'type': 'post', 'x': 720, 'y': 180}]
    rep = _run(items, **STICK_B)
    lvl = [l for l in rep.lines if 'ridge beam (LVL)' in l.description]
    assert lvl and all('(over post/bearing)' in l.notes for l in lvl), [l.notes for l in lvl]
    assert not [w for w in rep.warnings if w.startswith('LVL splice at ')]


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_f101_3_kyle2_shared_edges_sheathed_once():
    q, notes = _osb(_run(_kyle2_items(), **STICK_B))
    assert 'shared edges and nested roofs once' in notes
    # Upper rakes + south eave are 9 ft above the lower roofs, so they
    # keep an overhang: 6513 + ~149 sqft, 224 + 6 sheets (#3).
    # (GC-check-INTEG-28a4434 #2: one peak for the off-center Upper ridge,
    # 6615 sqft and 228 sheets; owner Dec 6 2026 9:17 PM CT: 4/12 on both
    # slopes again, 6662 sqft and 230 sheets.)
    assert '6662 sqft' in notes and q == 230


@pytest.mark.skipif(not os.path.exists(KYLES), reason='kyles not here')
def test_f101_3_kyles_nested_roof_framed_once():
    for kw in (STICK_B, {}):
        rep = _run(_items(KYLES), **kw)
        assert any('lies inside' in w and 'nested roof' in w for w in rep.warnings)
        q, notes = _osb(rep)
        assert '6831 sqft' in notes and q == 235, notes
    rep = _run(_items(KYLES), **STICK_B)
    assert _qty(rep, '2x8 rafter') == 115                # once, not 2 x 115 (B3 stations ceil(L/s)+1; was 113)
    rep = _run(_items(KYLES))
    assert sum(l.qty for l in rep.lines if 'Hip roof truss' in l.description) == 57


def test_f101_4_piece_values_and_legacy_overhang():
    base = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 240, 'label': 'A'},
            {'type': 'room', 'x': 360, 'y': 0, 'w': 360, 'h': 240, 'label': 'B'}]
    a = dict(type='roof', x=0, y=0, w=360, h=240, ridge='x', label='A roof')
    b = dict(type='roof', x=360, y=0, w=360, h=240, ridge='x', label='B roof')
    rep = _run(base + [dict(a, pitch=8, overhang_in=0), dict(b)], **STICK_B)
    s = MaterialEstimator()
    st = T._settings(T._sections(False), **STICK_B)
    pa = s._piece_settings(st, dict(a, pitch=8, overhang_in=0))
    pb = s._piece_settings(st, dict(b))
    assert pa.roof_pitch == 8 and pa.rafter_overhang_ft == 0
    assert pb.roof_pitch == st.roof_pitch and pb.rafter_overhang_ft == st.rafter_overhang_ft
    assert st.rafter_overhang_ft == 2.0                    # legacy 24 in
    assert s._piece_ridge_at({'ridge_at': 0.39}) == 0.39
    assert s._piece_ridge_at({}) == 0.5
    assert s._piece_ridge_at({'ridge_at': 0.01}) == 0.08


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_f101_5_no_tie_strip_gets_lvl_not_a_ridge_board():
    rep = _run(_kyle2_items(), **STICK_B)
    assert not any('ridge board' in l.description for l in rep.lines
                   if l.category == 'Roof Framing')
    assert any('no ceiling joists or rafter ties' in w for w in rep.warnings)


@pytest.mark.skipif(not os.path.exists(KYLES), reason='kyles not here')
def test_f101_5_hip_piece_warns_structural_ridge():
    rep = _run(_items(KYLES), **STICK_B)
    assert any(w.startswith('Hip roof piece "') and 'structural ridge beam unless '
               'the ceiling joists act as rafter ties' in w for w in rep.warnings)



@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_wren_g10_lvl_note_shares_add_up_to_the_qty():
    import re as _re
    rep = _run(_kyle2_items(), **STICK_B)
    for l in rep.lines:
        if 'engineered ridge beam (LVL) ×' not in l.description:
            continue
        ft = int(l.description.split('×')[1].strip().rstrip("'"))
        shares = [int(n) for n, f in _re.findall(r': (\d+) x (\d+) ft of ', l.notes)
                  if int(f) == ft]
        assert sum(shares) == l.qty, (l.description, l.qty, shares)



@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_owner_1514_ceiling_joists_inside_the_walls_under_each_piece():
    items = _kyle2_items()
    st = T._settings(T._sections(False), **STICK_B)
    lines = MaterialEstimator().piece_ceiling_joist_lines(items, st)
    got = sorted((ln['box'], ln['rf'].get('label'), len(ln['offsets'])) for ln in lines)
    # Wings at their 108 in plate, the second story (not the first-floor
    # Center under it) at 216 in; none over the porch strip (no walls);
    # nothing on the overhang or outside the rooms.
    # Wings: stations along the 50 ft eave (short-way span is 30 ft).
    # Upper: stations along the 56 ft eave (span 41 ft). Boxes unchanged.
    assert got == [((0.0, 0.0, 360.0, 600.0), 'Main roof', 39),
                   ((360.0, 108.0, 1032.0, 600.0), 'Upper roof', 43),
                   ((1032.0, 0.0, 1392.0, 600.0), 'Main roof', 39)], got
    by_along = {(ln['rf'].get('label'), round(ln['box'][0], 1)): ln['along_y']
                for ln in lines}
    # along_y True: stations along Y, joists span X (the 30 ft short side).
    assert by_along[('Main roof', 0.0)] is True
    assert by_along[('Main roof', 1032.0)] is True
    # Upper short side is Y (41 ft), stations along the 56 ft X eave.
    assert by_along[('Upper roof', 360.0)] is False
    rep = _run(_kyle2_items(), **STICK_B)
    cj = sum(l.qty for l in rep.lines if 'ceiling joist' in l.description)
    assert cj == 2 * sum(n for _b, _l, n in got) == 242


def test_owner_1514_room_under_another_story_gets_no_roof_joists():
    est = MaterialEstimator()
    g = {'x0': 0, 'y0': 0, 'x1': 480, 'y1': 360}
    low = {'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'label': 'Down'}
    up = {'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'label': 'Up', '_story': 2}
    wide = {'type': 'room', 'x': -48, 'y': 0, 'w': 576, 'h': 360, 'label': 'Wide'}
    assert [r['label'] for r in est._piece_under_rooms(g, [low], [low, up])] == ['Up']
    cut = est._piece_under_rooms(g, [wide], [])
    assert (cut[0]['x'], cut[0]['w']) == (0, 480)


def test_owner_1514_single_piece_and_trusses_keep_the_3d_chords():
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'label': 'Shop'},
             {'type': 'roof', 'x': -24, 'y': -24, 'w': 528, 'h': 408,
              'pitch': 6, 'ridge': 'x'}]
    st = T._settings(T._sections(False), **STICK_B)
    assert MaterialEstimator().piece_ceiling_joist_lines(items, st) is None
    if os.path.exists(KYLE2):
        st_t = T._settings(T._sections(False))          # truss preset
        assert MaterialEstimator().piece_ceiling_joist_lines(_kyle2_items(), st_t) is None


@pytest.mark.skipif(not os.path.exists(KYLES), reason='kyles not here')
def test_gc27c3_roofing_follows_clipped_piece_area():
    """Shingles and underlayment use the same area as the sheathing (#1)."""
    for path in (KYLE2, KYLES):
        if not os.path.exists(path):
            continue
        rep = _run(_items(path), **STICK_B)
        osb = next(l for l in rep.lines if l.description.startswith('7/16" OSB roof sheathing'))
        und = next(l for l in rep.lines if l.description.startswith('Synthetic roof underlayment'))
        sh = next(l for l in rep.lines if l.description.startswith('Architectural shingles'))
        area = osb.notes.split(' sqft')[0].split()[-1]
        assert area in und.notes and area in sh.notes, (path, osb.notes, und.notes, sh.notes)
    if os.path.exists(KYLES):
        rep = _run(_items(KYLES), **STICK_B)
        sh = next(l for l in rep.lines if l.description.startswith('Architectural shingles'))
        und = next(l for l in rep.lines if l.description.startswith('Synthetic roof underlayment'))
        assert sh.qty == 228 and und.qty == 18, (sh.qty, und.qty)


@pytest.mark.skipif(not os.path.exists(KYLES), reason='kyles not here')
def test_gc27c3_kyles_joists_one_path():
    """No rooms + walls: run() and the 3D foot rooms share the wall box (#4)."""
    items = _items(KYLES)
    st = T._settings(T._sections(False), **STICK_B)
    foot = MaterialEstimator()._foot_rooms_for_items(items, st)
    assert foot and foot[0].get('_from_walls')
    rep = _run(items, **STICK_B)
    cj = [l for l in rep.lines if 'ceiling joist' in l.description]
    # The room box is the real wall box (GC-check-INTEG-28a4434 #1, wall x
    # -70..545, y -76..1318), not a box at the origin: 50 ft span, 88 lines,
    # 176 boards (28a4434 had 44.8 ft / 168 with 83 joists short of the wall).
    assert sum(l.qty for l in cj) == 176
    assert 'spanning 50.0 ft' in ' '.join(l.notes or '' for l in cj)


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_gc27c3_trusses_honor_ridge_at():
    """Presets A (hip truss) and C (gable fink) honor Upper ridge_at 0.39 (#5)."""
    items = _kyle2_items()
    for kw in ({},  # preset A
               dict(foundation_type='slab', roof_framing='truss',
                    truss_type='fink', roofing_type='metal')):
        rep = _run(items, **kw)
        notes = ' '.join(l.notes or '' for l in rep.lines
                         if l.category == 'Roof Framing'
                         and "41'" in l.description and 'truss' in l.description)
        assert 'ridge at 0.39' in notes, notes
        # both faces at the drawn 4/12: (16 + 1) x 1.054 = 17'11", (25 + 1) x 1.054 = 27'5"
        assert 'TC 17' in notes and "27'" in notes, notes
        assert 'short-side eave raised 36.0' in notes, notes


@pytest.mark.skipif(not os.path.exists(KYLE2), reason='kyle2.acad not here')
def test_gc27c3_kyle2_b_warning_count():
    """Reconcile the kyle2 B warning count (GC saw 23, not 22)."""
    rep = _run(_kyle2_items(), **STICK_B)
    # 23 at 0e4b883 (Wren / GC count), plus the porch strip's no-bearing
    # warning (owner 4:20 PM) = 24; 16 roof + 1 = 17 roof warnings. Then
    # (GC-check-INTEG-28a4434 #4 / Wren 5:29 PM) the parallel-joist LVL
    # reason for the two wings gets its own line (+1) and each wing warns
    # that its east joist ends have no wall under them (+2) = 27.
    # B3 merge (2024 IRC): the KY / 2015 IRC note becomes the 'Code basis: 2024 IRC'
    # note and the ceiling-joist cite is reworded (both 1 for 1); two lines are new:
    # 'Climate zone not set' (N1102.1.3) and the 24 in minimum-frost note = 27 + 2 = 29.
    # B4g low-slope (2024 IRC R905.2.2 / R905.1.1): the Upper roof's far face
    # (ridge_at 0.39, 4:12 drawn = 2.56:12) and the 3:12 strip, both under
    # shingles' 4:12 double-underlayment line = 29 + 2 = 31.
    # OWNER6 (GC-check-OWNER5 home girder): whole-house girder lines across the rooms drop the
    # per-wing 30 ft cantilever-table and 15 ft joist-bay warnings (the wings now span 22.7 ft,
    # 11.3 ft bays) = 31 - 2 = 29. The two ceiling-joist-end warnings now say the LVL ceiling
    # beam is listed (1 for 1).
    # OWNER7 (GC-check-MERGE-ALLACC): + the plain 'upper posts sit off the crawl
    # posts, beams and pads need a licensed PE' warning (the girder-table warnings
    # carry the PE sentence in the same line, 1 for 1) = 29 + 1 = 30.
    assert len(rep.warnings) == 28, len(rep.warnings)     # UX2-4a: 2 fewer (no past-table girder warnings)
    assert E.CEILING_JOIST_LAP_NEEDS_BEARING in rep.warnings
