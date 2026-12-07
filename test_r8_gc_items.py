# -*- coding: utf-8 -*-
"""
DennCad qb-r8 (CQ, Nov 28 2026 3:00 AM) on top of 208e96e, from GC's
recheck of int8 (RECHECK-int8-2026-11-28) and his fix list.

Run:  python -m pytest test_r8_gc_items.py
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import estimator as E  # noqa: E402
from estimator import MaterialEstimator, EstimatorSettings  # noqa: E402

M = MaterialEstimator()


def W(x1, y1, x2, y2, **k):
    return dict(type='wall', x1=x1, y1=y1, x2=x2, y2=y2, **k)


RECT = [W(0, 0, 384, 0), W(384, 0, 384, 288), W(384, 288, 0, 288), W(0, 288, 0, 0)]
ROOM = dict(type='room', x=0, y=0, w=384, h=288, label='Living')
FRONT_DOOR = dict(type='door', x=180, y=0, width=36, height=80)


def _cuts(rep, *subs):
    """Per-opening header/sill cuts (port1g): the board lines are nested
    job-wide, the per-opening size, plies and note are in report.cut_lines."""
    return [ln for ln in rep.cut_lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _q(rep, *subs):
    return sum(float(ln.qty) for ln in _lines(rep, *subs))


def _plan(warnings):
    """Drop the jurisdiction note so plan-only warning lists still pin."""
    ky = MaterialEstimator._KY_JURISDICTION_NOTE
    # B3 (GC-A32): the climate-zone insulation note is not a plan warning.
    # B3 GC 12:54: nor is the job-level 'frost depth not set' notice.
    return [w for w in warnings if w != ky and not w.startswith('Climate zone not set')
            and 'confirm local frost depth' not in w.lower()
            and not w.startswith('Frost depth ')]


def _house(walls, extra=(), **kw):
    s = dict(include_drywall=True, include_insulation=True, include_siding=True,
             include_trim=True, include_finish=True)
    s.update(kw)
    items = [dict(w) for w in walls] + [dict(ROOM), dict(FRONT_DOOR)]
    items += [dict(x) for x in extra]
    return MaterialEstimator().run(items, EstimatorSettings(**s))


def _rows(rep):
    return [(ln.category, ln.description, ln.qty, ln.unit, ln.notes)
            for ln in rep.lines]


# -- item 3: a wall drawn twice is deduped once, up front ---------------------

def test_wall_drawn_twice_matches_single_draw_for_every_trade():
    one = _house(RECT)
    two = _house(RECT + [W(384, 0, 0, 0)])      # front wall again, reversed
    assert _rows(two) == _rows(one)
    # Before: plates 16' 7 -> 9, OSB 35 -> 43, drywall 29 -> 38, R-13 25 -> 32.
    assert int(_q(two, 'osb wall sheathing')) == 36   # OWNER6 (GC): OSB covers the plates
    assert int(_q(two, 'drywall walls')) == 29
    assert int(_q(two, 'batt insulation (r-13)')) == 25
    assert _plan(two.warnings) == ['Wall (0, 0)-(384, 0) is drawn 2 times; counted once.']
    assert not _plan(one.warnings)


# -- item 4: drawing warnings in the list text and the CSV --------------------

def test_warnings_in_list_text_plain_text_and_csv():
    import csv
    import io
    two = _house(RECT + [W(0, 0, 384, 0)])
    msg = 'Wall (0, 0)-(384, 0) is drawn 2 times; counted once.'
    ky = MaterialEstimator._KY_JURISDICTION_NOTE
    lst = two.render_list()
    assert E.WARNINGS_HEADER in lst and msg in lst and ky in lst
    assert E.WARNINGS_HEADER in two.to_plain_text() and msg in two.to_plain_text()
    rows = list(csv.reader(io.StringIO(two.to_csv())))
    assert ['Warning', msg, '', '', ''] in rows
    assert ['Warning', ky, '', '', ''] in rows
    assert rows[-1][0] == 'Note'                  # disclaimer stays last
    one = _house(RECT)
    # A table header on the clean box also emits the KY jurisdiction note.
    assert ky in one.render_list() and ky in one.to_plain_text()
    assert msg not in one.render_list()
    one_rows = list(csv.reader(io.StringIO(one.to_csv())))
    assert ['Warning', ky, '', '', ''] in one_rows
    assert not any(r and r[0] == 'Warning' and r[1] != ky
                   and not r[1].startswith('Climate zone not set')
                   and 'confirm local frost depth' not in r[1].lower()
                   and not r[1].startswith('Frost depth ') for r in one_rows)  # B3 GC 14:53


# -- item 5: trim waste, trusses ceil + 1 -------------------------------------

def _barn_default():
    return MaterialEstimator().run(
        [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}],
        EstimatorSettings(building_type='pole_barn'))


def test_trim_lines_carry_ten_pct_waste():
    rep = _house(RECT, waste_pct=10)
    flat = _house(RECT, waste_pct=0)
    for name in ('baseboard', 'base shoe', 'door casing'):
        assert '+10% waste' in _lines(rep, name)[0].notes, name
    for name in ('baseboard', 'base shoe'):      # 109 lf: 7 -> 8 pieces
        assert (int(_q(flat, name)), int(_q(rep, name))) == (7, 8), name
    car = MaterialEstimator().run(
        [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'C'}],
        EstimatorSettings(building_type='carport'))
    assert int(_q(car, 'rake + eave trim')) == math.ceil(66 / 10 * 1.1) == 8   # was 7
    # Barn corner trim: was 6; 7 with the waste (item 5); 9 by item 26's rule.
    # OWNER7 (GC re-check): 4 corners, one full-height piece each (12 ft = 144\")
    # + 1 spare = 5 x 144\".
    ct = [ln for ln in _barn_default().lines if ln.description.startswith('Corner trim (metal)')]
    assert len(ct) == 1 and int(ct[0].qty) == 5 and ct[0].description.endswith('144"'), ct


def test_barn_trusses_ceil_plus_one():
    rep = _barn_default()                      # 30 ft long at 4 ft o.c.
    assert int(_q(rep, 'prefab roof truss')) == math.ceil(30 / 4) + 1 == 9   # was 8
    # B3 GC-A15: only trusses that land on a column take the column bracket
    # (2 of 9 here); the other 7 bear on the carriers (2 connectors each).
    assert int(_q(rep, 'truss-to-column bracket')) == 4                       # was 18
    assert int(_q(rep, 'truss-to-carrier connector')) == 14
    s = EstimatorSettings(building_type='pole_barn', building_width_ft=30,
                          building_length_ft=42, pb_truss_spacing_ft=8.0)
    rep = MaterialEstimator().run([], s)
    assert int(_q(rep, 'prefab roof truss')) == 7          # GC N3: was 6 (8.4 ft bays)


# -- item 11: openings off a wall or overlapping warn (nothing removed) -------

def test_openings_off_a_wall_or_overlapping_warn_and_stay_counted():
    import test_material_list_format as F
    rep = F.wren_report()
    w = rep.warnings
    # GC item 11: three nested rear doors, a window run perpendicular to the
    # west wall, a window inside the garage, a door with no story drawn
    # against a 2nd-floor wall.
    # qb-r10: the later opening of an overlapping pair is not framed.
    assert ('Door 72" and Door 24" overlap 24" on wall (-180, 336)-(156, 336); '
            'Door 24" not framed.') in w
    assert ('Door 72" and Door 30" overlap 12" on wall (-180, 336)-(156, 336); '
            'Door 30" not framed.') in w
    assert any(m.startswith('Window 72" at (-180, 96)-(-108, 96) is not along a wall') for m in w)
    assert any(m.startswith('Window 72" at (156, 96)-(228, 96) is not along a wall') for m in w)
    assert any(m.startswith('Door 32" at (96, 192)-(128, 192) is not along a wall') for m in w)
    # qb-r10: the first door of each overlap is still framed and ordered.
    assert sum(1 for d in rep.lines if 'door' in d.description.lower()) > 0
    clean = _house(RECT, extra=[dict(type='window', x1=60, y1=0, x2=96, y2=0)])
    assert not _plan(clean.warnings)
    off = _house(RECT, extra=[dict(type='window', x1=60, y1=120, x2=96, y2=120),
                              dict(type='door', x=190, y=0, width=36, height=80)])
    assert _plan(off.warnings) == [
        'Window 36" at (60, 120)-(96, 120) is not along a wall (no wall on floor 1 '
        'within 18"); not framed.',
        'Door 36" and Door 36" overlap 26" on wall (0, 0)-(384, 0); Door 36" not framed.']


# -- item 13: header length from the rough opening ----------------------------

def test_header_length_runs_the_rough_opening_plus_jack_bearing():
    assert M._RO_SHIM_IN == 1.0
    # GC: a 72" unit with 2 jacks each end needs 79" of header, not 78".
    assert M._header_len_in(72) == 79.0
    assert M._header_len_in(36) == 36 + 1 + 3.0
    # A 90" window: 91" RO + 2 x 2 x 1.5 = 97" > 8 ft (was 96" on 8 ft).
    rep = _house(RECT, extra=[dict(type='window', x1=60, y1=0, x2=150, y2=0)])
    hdr = _cuts(rep, 'header ×', '(window)')[0]
    assert "× 10' (window)" in hdr.description, hdr
    assert hdr.notes.endswith('91" RO, 97" header'), hdr.notes
    # qb-r10 item 13: size and trimmer rows follow the rough opening: a 72"
    # unit is a 73" RO, past the 6 ft doubled 2x8 row -> doubled 2x10 (<= 8 ft).
    six = _house(RECT, extra=[dict(type='window', x1=60, y1=0, x2=132, y2=0)])
    assert _cuts(six, 'header ×', '(window)')[0].description == "2x10 header × 8' (window)"


# -- item 15: hip ridge cap = ridge + hips; one eave length -------------------

def test_hip_ridge_cap_counts_the_hips_and_one_eave_length():
    import test_material_list_format as F
    rep = F.wren_report()
    cap = _lines(rep, 'ridge cap shingles')[0]
    # GC: about 6 bundles (ridge + 4 hips per roof mass), was 2 (ridge only).
    assert int(cap.qty) == 6, cap
    assert cap.notes == '12 lf ridge + 171 lf hips + 10% waste', cap.notes
    drip = _lines(rep, 'drip edge')[0]
    gutter = _lines(rep, 'k-style gutter')[0]
    # One eave number for drip edge and gutter (was 192 vs 264).
    assert drip.notes.startswith('200 lf eaves (hip, no rakes)'), drip.notes
    assert gutter.notes == '200 lf of eaves', gutter.notes
    # A 24 x 36 hip at 6/12, 1 ft overhang: ridge 12 + 4 x 13 x 1.5 = 90 lf.
    s = EstimatorSettings(include_roofing=True, roofing_type='shingles',
                          roof_framing='truss', truss_type='hip', roof_pitch=6,
                          rafter_overhang_ft=1.0)
    e = M._hip_roof_edges([dict(type='room', x=0, y=0, w=288, h=432)], s)
    assert (e['ridge_lf'], round(e['hip_lf'], 6), e['eave_lf']) == (12.0, 78.0, 128.0)
    # A gable is unchanged: ridge only.
    s.truss_type = 'common'
    assert M._hip_roof_edges([dict(type='room', x=0, y=0, w=288, h=432)], s) is None


# -- item 16: door casing per face ---------------------------------------------

def test_door_casing_interior_two_faces_exterior_inside_face():
    import test_material_list_format as F
    cas = _lines(F.wren_report(), 'door casing')[0]
    # qb-r13: unframed openings still get casing. 259 lf, 4 interior both
    # faces + 6 exterior inside face, x 1.1 / 16 -> 18 pieces.
    assert int(cas.qty) == 18, cas
    assert cas.notes.startswith('259 lf: 4 interior doors both faces + 6 exterior '
                                'doors inside face'), cas.notes
    # One exterior 36x80 door: (2 x 82 + 41) / 12 = 17.1 lf, one face.
    one = _house(RECT, waste_pct=0)
    assert _lines(one, 'door casing')[0].notes.startswith('17 lf: 0 interior doors')
    # The same door on a partition: both faces, 34.2 lf.
    part = _house(RECT + [W(192, 0, 192, 288)], waste_pct=0,
                  extra=[dict(type='door', x=192, y=100, width=36, height=80, rotation=90)])
    assert _lines(part, 'door casing')[0].notes.startswith('51 lf: 1 interior doors both')


# -- item 17: threshold on exterior doors; no hinges or stops on pre-hung -----

def test_thresholds_exterior_only_no_hinges_or_stops_on_prehung():
    import test_material_list_format as F
    rep = F.wren_report()
    assert int(_q(rep, 'door threshold')) == 6            # qb-r13: unframed units still listed
    assert not _lines(rep, 'hinge pair')                  # was 20 pairs
    assert not _lines(rep, 'door stop molding')           # was 10
    assert int(_q(rep, 'pre-hung door unit')) == 10       # all 10 units, 8 unframed for framing only
    part = _house(RECT + [W(192, 0, 192, 288)],
                  extra=[dict(type='door', x=192, y=100, width=36, height=80, rotation=90)])
    assert int(_q(part, 'door threshold')) == 1           # the front door only


# -- item 18: baseboard on both faces of partitions ---------------------------

def test_baseboard_adds_both_faces_of_partitions():
    import test_material_list_format as F
    base = _lines(F.wren_report(), 'baseboard')[0]
    # 1st floor partitions inside Main: 27 + 27 + 7 + 9 + 3 = 73 ft, two
    # faces = 146 lf (the x=156 wall is Main's edge, already in its
    # perimeter). 312 room perimeters + 146 - 62 doors = 396, + 10% = 28 pcs
    # (was 268 lf, 17 pcs; GC's unverified estimate was about 560).
    # qb-r13: unframed doors still cut the baseboard. 396 lf, 28 pcs.
    assert base.notes.startswith('396 lf (room perimeters + 146 lf partition faces'), base.notes
    assert int(base.qty) == 28
    # A 32 x 24 box with one 24 ft partition and no doors: 112 + 48 lf.
    rep = _house(RECT + [W(192, 0, 192, 288)], waste_pct=0)
    one = _house(RECT, waste_pct=0)
    assert M._partition_lf_in_rooms([ROOM], RECT + [W(192, 0, 192, 288)]) == 24.0
    assert M._partition_lf_in_rooms([ROOM], RECT) == 0.0
    assert _lines(rep, 'baseboard')[0].notes.startswith('157 lf')   # 112 + 48 - 3
    assert _lines(one, 'baseboard')[0].notes.startswith('109 lf')   # 112 - 3


# -- item 26: pole barn metal trim as pieces @ length ---------------------------

def _barn_30x40():
    import test_r7_cq_items as R
    return R._barn()      # 30x40x16, 8 ft bays, metal roof + walls, 3 openings


def test_barn_corner_trim_and_trim_pieces():
    rep = _barn_30x40()
    # OWNER7 (GC re-check): 4 corners x one 16 ft piece (192\") + 1 spare = 5.
    ct = [ln for ln in rep.lines if ln.description.startswith('Corner trim (metal)')]
    assert len(ct) == 1 and int(ct[0].qty) == 5 and ct[0].description.endswith('192"'), ct
    got = {ln.description: int(ln.qty) for ln in rep.lines
           if 'Profile per supplier' in ln.notes and 'Corner' not in ln.description}
    # Eaves 2 x 43 = 86 lf; rakes 4 x 16.5 x 1.054 = 70 lf; base 140 - 12 - 3
    # = 125 lf; J: walk door 16.3 + window 12 = 28.3 lf; OH door 2 x 10 + 12 = 32 lf.
    assert got == {
        'Drip edge (metal, 10 ft)': 10, 'Eave / fascia trim (metal, 10 ft)': 10,
        'Rake trim (metal, 10 ft)': 8, 'Inside closure strip (eave, 3 ft)': 32,
        'Outside closure strip (ridge, 3 ft)': 32, 'Base trim (metal, 10 ft)': 14,
        'J-mold (metal, 10 ft)': 4, 'Overhead door trim (metal, 10 ft)': 4}, got
    lst = rep.render_list().split('\n')
    for head, line in (('Drip edge', '10@10\''), ('Rake', '8@10\''), ('Fascia', '10@10\''),
                       ('Base trim', '14@10\''), ('Jmold', '4@10\''),
                       ('OH door trim', '4@10\''), ('Corners', '5-192" corner'),
                       ('Closures', '32-inside closures (eave)')):
        assert lst[lst.index(head) + 1] == line, (head, lst[lst.index(head) + 1])


# -- item 27: no ridge board on a trussed barn; roof metal; gravel -------------

def test_barn_no_ridge_board_roof_metal_under_metal_gravel_not_concrete():
    rep = _barn_30x40()
    assert not _lines(rep, 'ridge board')                 # was 3 x 2x10 x 16'
    assert int(_q(rep, 'ridge cap')) == 5                  # ridge cap stays
    lst = rep.render_list().split('\n')
    metal = lst[lst.index('Metal'):lst.index('Drip edge')]
    assert metal[metal.index('Roof') + 1] == '33@211"', metal   # B3 GC-A43: cut length rounds up
    conc = lst[lst.index('Concrete'):lst.index('Metal')]
    assert not any('gravel' in x.lower() for x in conc), conc
    other = lst[lst.index('Other'):]
    assert '21 tons Crushed stone / gravel (4" depth, tons)' in other, other
    assert not any(x.startswith('Purlins') and 'ridge' in x for x in lst)
