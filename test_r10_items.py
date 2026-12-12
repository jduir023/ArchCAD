# -*- coding: utf-8 -*-
"""
DennCad qb-r10 (CQ, Nov 28 2026 4:05 AM, from GC's int-r9 recheck) on top
of 7f07a33.

a) Item 11: an opening off every wall on its floor, or overlapping a framed
   opening on the same wall by more than 1", is warned and not framed.
b) Item 13: kings / jacks and header size by rough opening (unit + 1").
c) The house girder note says it is preliminary.
d) The cased-opening flat jamb takes the waste factor.

Run:  python -m pytest test_r10_items.py
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import estimator as M  # noqa: E402
from estimator import MaterialEstimator, EstimatorSettings  # noqa: E402
import test_material_list_format as F  # noqa: E402


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _kj(rep):
    """(kings, jacks) of a report: kings from the stud line note, jacks from
    the cut jack pieces (port1h) plus any left in the stud line."""
    import re
    stud = _lines(rep, 'stud ×')[0]
    m = re.search(r'(\d+) king \+ (\d+) jack', stud.notes)
    cut = sum(int(c.qty) for c in rep.cut_lines if 'jack stud' in c.description)
    return int(m.group(1)), int(m.group(2)) + cut


def _q(rep, *subs):
    return sum(float(ln.qty) for ln in _lines(rep, *subs))


def W(x1, y1, x2, y2):
    return dict(type='wall', x1=x1, y1=y1, x2=x2, y2=y2)


RECT = [W(0, 0, 384, 0), W(384, 0, 384, 288), W(384, 288, 0, 288), W(0, 288, 0, 0)]
ROOM = dict(type='room', x=0, y=0, w=384, h=288, label='Living')
DOOR = dict(type='door', x=180, y=0, width=36, height=80)


WINDOW = dict(type='window', x1=60, y1=288, x2=96, y2=288)


def _house(extra=()):
    # A drawn window too, so no default (undrawn) windows are added.
    items = ([dict(w) for w in RECT] + [dict(ROOM), dict(DOOR), dict(WINDOW)]
             + [dict(x) for x in extra])
    return MaterialEstimator().run(items, EstimatorSettings(
        include_trim=True, include_finish=True, include_drywall=True))


def _rows(rep):
    return [(ln.description, ln.qty, ln.notes) for ln in rep.lines]


# -- a) item 11 ---------------------------------------------------------------

def test_overlapping_and_off_wall_openings_are_not_framed():
    # One 36" front door at x 180-216 on the south wall. Add a second 36"
    # door at x 190-226 (overlap 216 - 190 = 26") and a 36" window at y 120,
    # 120" inside the room (no wall within 18"). The first door along the
    # wall (x 180) is framed; the door at x 190 and the window are not: the
    # take-off equals the house with the one door, warnings aside.
    one = _house()
    two = _house([dict(type='door', x=190, y=0, width=36, height=80),
                  dict(type='window', x1=60, y1=120, x2=96, y2=120)])
    # Framing matches the one-door house; unframed openings still list unit,
    # hardware and casing (qb-r13), so the full lists differ.
    framing = lambda r: [(ln.description, ln.qty, ln.notes) for ln in r.lines
                         if ln.category == 'Wall / Rail Framing']
    assert framing(two) == framing(one)
    ky = MaterialEstimator._KY_JURISDICTION_NOTE
    assert [w for w in two.warnings
            if w != ky and not w.startswith('Climate zone not set')
            and 'confirm local frost depth' not in w.lower()
            and not w.startswith('Frost depth ')] == [  # B3 GC-A32 / GC 14:53
        'Window 36" at (60, 120)-(96, 120) is not along a wall (no wall on floor 1 '
        'within 18"); not framed.',
        'Door 36" and Door 36" overlap 26" on wall (0, 0)-(384, 0); Door 36" not framed.']
    assert int(_q(two, 'pre-hung door unit')) + int(_q(two, 'exterior door')) == \
           int(_q(one, 'pre-hung door unit')) + int(_q(one, 'exterior door')) + 1
    # Framed: the door and the 36" north window, each 37" RO <= 3'-6":
    # 1 king + 1 jack each end -> 4 kings, 4 jacks.
    assert _kj(one) == (4, 4), _kj(one)


def test_overlap_order_is_stable_and_frames_one():
    # Same pair drawn in the other order: still the door at x 180 is framed.
    a = _house([dict(type='door', x=190, y=0, width=36, height=80)])
    items = [dict(w) for w in RECT] + [dict(ROOM),
                                       dict(type='door', x=190, y=0, width=36, height=80),
                                       dict(DOOR), dict(WINDOW)]
    b = MaterialEstimator().run(items, EstimatorSettings(
        include_trim=True, include_finish=True, include_drywall=True))
    assert _rows(a) == _rows(b)
    assert int(_q(a, 'pre-hung door unit')) + int(_q(a, 'exterior door')) >= 1


def test_wren_kings_and_jacks_drop_by_the_unframed_openings():
    # Wren's house: 8 openings warned and now not framed:
    #   off a wall: Door 32", Window 72" x 2
    #   overlapping: Door 24" and Door 30" (under the Door 72"), Window 48"
    #   (Door 36" first), Window 72" (Door 72" first), Window 30" (Window
    #   72" first).
    # Trimmers per opening (_opening_trimmers rows; the same row by unit
    # width or by RO = unit + 1" for each of these):
    #   24/30/32" (25-33" RO <= 3'-6"): 2 kings, 2 jacks each -> 6 + 6
    #   48" (49" RO <= 5 ft): 4 kings, 2 jacks
    #   72" x 3 (73" RO <= 8 ft): 4 + 4 each -> 12 + 12
    #   30" window (31" RO): 2 + 2
    #   kings 6 + 4 + 12 + 2 = 24, jacks 6 + 2 + 12 + 2 = 22.
    # Before: 60 kings, 56 jacks. After a): 36 kings, 34 jacks.
    # After b) (rows by RO) the framed 42" door and 60" window move up a row:
    # 38 kings, 36 jacks (see test_trimmer_rows_and_header_by_rough_opening).
    # qb-r12: jacks per side = max(R602.7(1) NJ, the r10 row). Kings stay 38;
    # ten more jacks (46) on the openings whose table NJ is above the r10 row
    # (the 60" window at 27 ft is 3 jacks a side, and several 2-2x / LVL
    # headers pick up a second jack a side).
    # OWNER7 (GC re-check): 1 king a side at the 48 in. window, so 36 kings.
    assert _kj(F.wren_report()) == (36, 46), _kj(F.wren_report())
    w = F.wren_report().warnings
    assert sum(1 for m in w if m.endswith('not framed.')) == 8


# -- b) item 13 ---------------------------------------------------------------

def test_trimmer_rows_and_header_by_rough_opening():
    # _opening_trimmers rows (ft of RO): <=3.5 (2,2), <=5 (4,2), <=8 (4,4),
    # <=12 (4,6). RO = unit + 1". The house here is 32 x 24 ft, one story:
    # the header is IRC R602.7(1) (qb-r12), building width 24 ft (the short
    # side), 30 psf, roof and ceiling: 2-2x6 55", 2-2x8 69", 2-2x10 82",
    # 2-2x12 97" (code_tables.header_span_r602_7_1). Was the _header_spec
    # rows, which still size interior bearing walls (test_r12_items).
    for unit, size, kj in ((36, '2x6', (2, 2)),          # 37" RO <= 55"
                           (42, '2x6', (2, 2)),          # 43" <= 55" (OWNER7: 1 king a side to 5 ft)
                           (48, '2x6', (2, 2)),          # 49" <= 55"
                           (60, '2x8', (4, 4)),          # 61" > 55", <= 69"
                           (72, '2x10', (4, 4)),         # 73" > 69", <= 82"
                           (96, '2x12', (4, 6))):        # 97" > 82", <= 97"
        rep = MaterialEstimator().run(
            [dict(w) for w in RECT] + [dict(ROOM), dict(DOOR),
             dict(type='window', x1=24, y1=288, x2=24 + unit, y2=288)],
            EstimatorSettings())
        hdr = [ln for ln in rep.cut_lines if 'header ×' in ln.description
                and '(window)' in ln.description][0]
        assert hdr.description.startswith(size + ' header'), (unit, hdr)
        # + the 36" front door (37" RO): 2 kings, 2 jacks.
        k, j = kj[0] + 2, kj[1] + 2
        assert _kj(rep) == (k, j), (unit, _kj(rep))
    # Header length: RO + 1-1/2" per jack; 60" unit, 2 jacks a side now:
    # 61 + 4 x 1.5 = 67" (was 64" on the unit-width row).
    est = MaterialEstimator()
    assert est._header_len_in(60) == 67.0
    assert est._header_len_in(96) == 97 + 6 * 1.5


# -- c) preliminary girder note ---------------------------------------------

def test_girder_note_is_preliminary_and_code_check_still_reads_it():
    import code_checks_irc as C
    rep = F.wren_report()
    # qb-gc3 owner default A: 3-ply 2x10, posts every 8 ft, a code warning.
    g = [ln for ln in rep.lines if ln.description.startswith('3-ply 2x10 cantilever')][0]
    assert 'preliminary, verify with the building department or a PE' in g.notes
    # UX2-4a: posts are tightened to the table maximum (28 ft table width: 7'-7", 7.58 ft).
    assert 'Posts tightened from 8 ft to 7.58 ft: 3-ply 2x10 max 7\'-7"' in g.notes
    assert g.notes.endswith('Ply joints land on the post grid (about every 7.58 ft, last bay may be shorter). Sizing is '
                            'preliminary, verify with the building department or a PE '
                            'for point loads, a 2nd floor bearing on it, or a width '
                            'over 36 ft.'), g.notes
    # Prince's parse: 28 ft span / (1 + 1) = 14.0 ft bays, 1 girder 3-2x10,
    # posts 8 ft - unchanged by the added sentences.
    assert C.takeoff_girder_groups(rep.lines) == [
        {'place': 'crawl space', 'story': 1, 'joist_span_ft': 28.0, 'n': 1,
         'plies': 3, 'size': '2x10', 'bay_ft': 14.0, 'post_ft': 7.58,
         'kind': 'cantilever'}]


def test_barn_bands_stay_supplier_pe_without_the_girder_table():
    import test_r7_cq_items as R7
    barn = R7._barn()
    assert not [ln for ln in barn.lines
                if 'R602.7' in ln.description + (ln.notes or '')]
    bands = [ln for ln in barn.lines if ln.description.startswith('Band (truss carrier)')]
    assert bands and all(ln.notes.endswith('Size per supplier/PE.') for ln in bands)
    assert not [ln for ln in barn.lines if 'preliminary, verify' in (ln.notes or '')]


# -- d) cased-opening flat jamb waste ----------------------------------------

def test_cased_opening_flat_jamb_takes_10_pct_waste():
    import test_r5_cq_items as R5
    # One 32" x 80" cased opening: 2 legs + head = (2 x 80 + 32) / 12 = 16 lf,
    # 16 / 16 = 1.0 piece net -> was 1; x 1.10 = 1.1 -> 2 pieces.
    rep = MaterialEstimator().run(R5._items() + [R5._cased(32)], R5._settings())
    jamb = _lines(rep, 'cased opening flat jamb')[0]
    assert jamb.notes == '16 lf: 2 legs + head per opening, wall thickness 4.5", +10% waste'
    assert int(jamb.qty) == MaterialEstimator._waste_pcs(16 / 16, 10) == 2
    # Three 48" openings: 3 x (160 + 48) / 12 = 52 lf, 3.25 net -> 3.575 -> 4.
    three = MaterialEstimator().run(
        R5._items() + [R5._cased(48, x=i * 10) for i in range(3)], R5._settings())
    assert int(_lines(three, 'cased opening flat jamb')[0].qty) == 4


# -- girts: eave walls one row less (Wren int-r9) ---------------------------

def _girts(rep):
    return [ln for ln in rep.lines if ln.category == 'Pole Barn – Girts & Framing'
            and ln.description.startswith('2x4 ×')]


def test_eave_walls_get_one_girt_row_less_than_end_walls():
    # Wren's plain barn (test_r8_wren_items.PB_KW): 30 x 40, 12 ft walls,
    # posts 8 ft o.c., girts 36" o.c. Rows: ceil(12 / 3) = 4 above the PT
    # skirt board, the top one at the wall top. Eave walls (40 ft, trusses
    # bear there): the truss-carrier band is the top row -> 3 rows. End
    # walls (30 ft): 4 rows.
    #   Eave: 40 / 8 = 5 bays of 8 ft x 2 walls x 3 rows = 30 girts.
    #   End:  ceil(30 / 8) = 4 bays of 7.5 ft x 2 walls x 4 rows = 32 girts.
    #   +10% per bay length: ceil(33.0) = 33 + ceil(35.2) = 36 -> 69 x 8 ft.
    # Was 4 rows all round: 40 + 32 = 72 -> 44 + 36 = 80.
    import test_r8_wren_items as R8
    ln = _girts(R8._plain())
    assert len(ln) == 1 and ln[0].description == "2x4 × 8' lumber", ln
    assert int(ln[0].qty) == 33 + 36 == 69
    # lf: (30 x 8 + 32 x 7.5) x 1.1 = 528.
    assert ln[0].notes == ('36" o.c. horizontal wall nailers, one per bay: 3 rows on the '
                           'eave walls (the band is the top row), 4 on the end walls  '
                           '(528 lf + 10% waste). 2x4 girts laid flat: size and spacing for the '
                           'wind load per the building supplier or a PE')  # OWNER6 GC P1-B9
    # 16 ft walls at 36": ceil(16 / 3) = 6 rows; eaves 5, ends 6.
    # 10 bays x 5 = 50 -> 55, 8 bays x 6 = 48 -> 53: 108 (was 66 + 53 = 119).
    rep = MaterialEstimator().run([], EstimatorSettings(
        building_type='pole_barn', building_width_ft=30, building_length_ft=40,
        pb_col_height_ft=16, pb_col_spacing_ft=8, pb_girt_spacing_in=36))
    assert int(_girts(rep)[0].qty) == 55 + 53 == 108


# -- e) girder-post footings: rebar, post base, J-bolt, post cap --------------

def test_girder_post_footings_get_posts_foundation_hardware_and_rebar():
    import test_r9_girder_footings as G
    # kyle2 crawl (footer_block and concrete_wall): 32 first-floor girder
    # posts on 32 footings (qb-gc3 default B: one girder per wing), 12" x
    # 42" (3.5 ft). Posts-foundation rules:
    #   rebar: 2 bars x (3.5 + 1) ft = 9 lf per footing x 32 = 288 lf
    #          -> ceil(288 / 10) = 29 #4 x 10 ft
    #   post base: 4x4 post -> Simpson ABA44, 1 per post = 32, + 32 J-bolts
    #   post cap: Simpson BC, 1 per post = 32
    for fd in ('footer_block', 'concrete_wall'):
        rep = G._kyle2(foundation_type=fd)
        rb = _lines(rep, 'cantilever post #4 rebar')
        assert [(r.qty, r.notes) for r in rb] == [
            (31, '306 lf total, 2 per cantilever post footing')], rb       # UX2-4a: 34 footings
        # qb-r11: + 16 upper-floor bases and caps (no extra J-bolts).
        assert int(_q(rep, 'simpson cb66 cantilever post base')) == 34 + 18   # B3 GC-A31; UX2-4a
        assert int(_q(rep, 'cantilever post 1/2" j-bolt')) == 34
        assert int(_q(rep, 'simpson 3-ply-on-6x6 post cap (cantilever-to-post)')) == 34 + 18   # B3 GC-A31
        # Prince's anchor-bolt substrings ('anchor' + '1/2"') do not pick
        # the J-bolt up.
        assert not [ln for ln in rep.lines if 'girder' in ln.description.lower()
                    and 'anchor' in ln.description.lower()]
    # Wren: 6 cantilever posts: 6 x 9 = 54 lf -> 6 bars; 6 bases, 6 caps.
    w = F.wren_report()
    assert int(_q(w, 'cantilever post #4 rebar')) == 7
    assert int(_q(w, 'cantilever post base')) == 7 == int(_q(w, 'post cap (cantilever-to-post)'))
    # A 6x6 post takes the CB66 base, as on a posts foundation.
    six = G._kyle2(foundation_type='footer_block', post_size='6x6')
    assert int(_q(six, 'simpson cb66 cantilever post base')) == 34 + 18  # r11: upper posts; UX2-4a: 34 first floor


# -- f) second-floor cantilever posts in the cantilever post line ---------------------

def test_second_floor_girder_posts_are_counted_in_the_post_line():
    import test_r9_girder_footings as G
    # kyle2 second floor: Center 56 x 41 ft, joist span 41 ft -> 2 girders
    # along the 56 ft side, posts every 8 ft: 0, 8, ... 56 = 8 per girder
    # x 2 = 16. First floor: 32 (test_r9_girder_footings, qb-gc3 default B).
    # Line: 32 + 16 = 48. Footings stay 32 (the upper posts bear on the
    # floor below).
    for fd in ('footer_block', 'concrete_wall'):
        for fs in ('', '2x10'):
            rep = G._kyle2(foundation_type=fd, floor_system=fs)
            post = _lines(rep, 'post ×')
            if fs == '2x10':
                # OWNER6 (GC-check-OWNER5 home girder): auto floor framing (floor_system set) uses whole-house girder lines across the rooms: 34 crawl posts about 2 ft, cut 4 per 8 ft stick, + 16 upper = 25 sticks, on pads (no tube forms).
                assert len(post) == 1 and int(post[0].qty) == 28, (fd, fs, post)    # UX2-4a: 36 crawl posts
                assert '+ 18 upper-floor posts' in post[0].notes
                continue
            assert len(post) == 1 and int(post[0].qty) == 52, (fd, fs, post)    # UX2-4a: 34 + 18
            assert post[0].notes == ('52 posts × 8 ft stock  (under the cantilevers: 34 '
                                     'first floor on footings + 18 upper floor, '
                                     'bear on the cantilever or blocking below)')
            assert post[0].display == '52-6x6x8 treated post'   # B3 GC-A31
            assert int(_q(rep, 'cantilever post 12" dia. sonotube tube form')) == 34
    # One-story Wren: no upper girder, line unchanged.
    w = _lines(F.wren_report(), 'post ×')
    assert [(ln.qty, ln.notes) for ln in w if ln.category == 'Substructure'] == [
        (7, '7 posts × 8 ft stock  (under the cantilevers)')]     # UX2-4a: 7.58 ft table spacing
