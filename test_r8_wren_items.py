# -*- coding: utf-8 -*-
"""
DennCad qb-r8 (CQ, Nov 28 2026 3:24 AM) on top of b09f8d5, from Wren's
int-r8 walk (RESULTS ... 'int-r8 walk', D5).

A) A pole barn preset's rooms are one shell, counted once from the outline.
B) kyle2's deck boards do not depend on the foundation type.
C) exterior_6 walls frame with the Walls page stud setting (owner, 3:30 AM).
D) Gable-end wall metal ordered full length + 2 spares (owner, 3:32 AM).
E) House floor girders sized by IRC R502.5 / Table R602.7(2) (CQ, 3:38 AM).

Run:  python -m pytest test_r8_wren_items.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import MaterialEstimator, EstimatorSettings  # noqa: E402


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _q(rep, *subs):
    return sum(float(ln.qty) for ln in _lines(rep, *subs))


# -- A) pole barn: one shell, not a sum of the preset's rooms -----------------

def _R(label, x, y, w, h):
    return dict(type='room', label=label, x=x * 12, y=y * 12, w=w * 12, h=h * 12)


# The '30x40x12 + Shop/Office' preset (floorplan pb_shop): an open bay over
# 72% of the depth, then Shop 62% / Office 24% / Bath 14% across the back.
# Each room is also a size row (Wren: Bath 4.2x11.2, Office 7.2x11.2, Shop
# 18.6x11.2, Open Bay 30x28.8).
PB_ROOMS = [_R('Open Bay', 0, 0, 30, 28.8), _R('Shop', 0, 28.8, 18.6, 11.2),
            _R('Office', 18.6, 28.8, 7.2, 11.2), _R('Bath', 25.8, 28.8, 4.2, 11.2)]
# The preset's own settings (_P_pole_barn(30, 40, 12)).
PB_KW = dict(building_type='pole_barn', pb_col_size='6x6', pb_col_spacing_ft=8.0,
             pb_col_embed_ft=4.4, pb_col_height_ft=12, pb_girt_spacing_in=36,
             pb_truss_spacing_ft=4, pb_purlin_spacing_in=24,
             pb_roof_cladding='metal', pb_wall_cladding='metal',
             pb_skirt_type='pt_skirt', pb_floor_type='gravel', waste_pct=10,
             rafter_overhang_ft=1.5, roof_pitch=4,
             include_walls=True, include_hardware=True, include_concrete=True,
             include_roof=True, include_roofing=True, include_siding=True,
             include_doors_windows=True)


def _preset():
    secs = [dict(label=r['label'], width_ft=r['w'] / 12, length_ft=r['h'] / 12)
            for r in PB_ROOMS]
    return MaterialEstimator().run([dict(r) for r in PB_ROOMS],
                                   EstimatorSettings(building_sections=secs, **PB_KW))


def _plain():
    return MaterialEstimator().run([], EstimatorSettings(
        building_sections=[dict(label='Main', width_ft=30, length_ft=40)], **PB_KW))


def _rows(rep):
    return [(ln.description, ln.qty, ln.unit) for ln in rep.lines]


def test_plain_30x40_barn_matches_the_hand_count():
    rep = _plain()
    # Posts: 40 ft eave walls at 8 ft = 5 bays, 6 posts; 30 ft gables
    # ceil(30 / 8) = 4 bays, 5 posts; 2 x 6 + 2 x 5 - 4 corners = 18.
    assert int(_q(rep, 'column ×')) == 18
    assert int(_q(rep, 'post hole')) == 18           # one hole per post
    # Girts: ceil(12 ft / 3 ft) = 4 rows; qb-r10 (Wren int-r9): the band is
    # the eave walls' top row, so 2 x 5 eave bays (8 ft) x 3 = 30 and 2 x 4
    # gable bays (7.5 ft) x 4 = 32; +10% per bay length: ceil(33) = 33 +
    # ceil(35.2) = 36 = 69 pieces of 2x4 x 8' (was 4 rows all round: 80).
    assert int(_q(rep, '2x4 ×')) == 69
    # Bands: both faces of both eave walls = 4 runs x 40 ft = 160 lf; each
    # run 16 + 16 + 8 (joints on posts): 8 x 16' + 4 x 8', +10% = 9 + 5.
    assert int(_q(rep, 'band', "16'")) == 9 and int(_q(rep, 'band', "8'")) == 5
    # Knee braces: one per truss-bearing (eave wall) post, 2 x 6 = 12.
    assert int(_q(rep, 'knee brace')) == 12
    # Trusses: ceil(40 / 4) + 1 = 11.
    assert int(_q(rep, 'prefab roof truss')) == 11
    # Wall metal (item D): eave walls 2 x ceil(40 / 3) = 2 x 14 = 28
    # full-height sheets (qb-gc3 owner default D: the 12 ft wall height,
    # 144"; was 12 + 1 ft = 156"), + 2 spares.
    assert int(_q(rep, "metal wall panel (3' wide")) == 28
    assert int(_q(rep, 'wall panel, spare')) == 2
    # Gable metal: 30 ft end = 10 sheets; high-edge rise at 3, 6, 9, 12,
    # 15 ft x 4/12 = 12/24/36/48/60", mirrored: 2 each per end x 2 ends,
    # each ordered full length: 144" + rise = 156/168/180/192/204".
    ends = {ln.description: int(ln.qty) for ln in _lines(rep, 'gable end')}
    assert ends == {f'Metal wall panel, gable end × {144 + n}"': 4
                    for n in (60, 48, 36, 24, 12)}, ends
    # Roof metal: eave 40 + 2 x 1.5 = 43 ft / 3 = 15 per slope x 2 = 30,
    # +10% = 33; length (15 + 1.5) x 1.054 = 17.39 ft = 208.7" + 1.5" = 210.2", cut 211" (B3 GC-A43: round up).
    roof = _lines(rep, 'metal roofing (')
    assert [(ln.description, int(ln.qty)) for ln in roof] == [
        ('Metal roofing (15-sheets @ 211")', 33)]


def test_preset_rooms_are_one_shell_counted_once():
    # Before (b09f8d5): posts 38, girts 169, bands 14 x 12' + 9 x 16',
    # knee braces 28, holes 38, trusses 21, wall sheets 86, 22 gable cuts
    # lines, 4 roof-metal lines (25 + 11 + 11 + 11).
    rep = _preset()
    assert _rows(rep) == _rows(_plain())
    assert int(_q(rep, 'column ×')) == 18
    assert 'outline of 4 drawn rooms' in _lines(rep, 'column ×')[0].notes


def test_a_size_row_with_no_drawn_room_is_kept():
    # Two separate buildings typed as rows (nothing drawn): still summed.
    rep = MaterialEstimator().run([], EstimatorSettings(
        building_sections=[dict(label='A', width_ft=30, length_ft=40),
                           dict(label='B', width_ft=20, length_ft=20)], **PB_KW))
    assert int(_q(rep, 'column ×')) == 18 + 12
    m = MaterialEstimator()
    secs = [dict(label='A', width_ft=30, length_ft=28.8),
            dict(label='X', width_ft=12, length_ft=12)]
    assert m._pb_outline_sections(secs, PB_ROOMS) == secs


# -- B) kyle2: the floor surface does not depend on the foundation ------------
# Cause found (no estimator change needed): kyle2 has no deck room.  Its
# "deck boards" are the house's own first floor, priced as deck boards
# only because the bare EstimatorSettings() default is
# decking_type='deck_board'.  The live dock sends decking_type='plywood'
# (building_type 'building', foundation 'posts'), so the same floor is
# priced as Advantech subfloor and no deck boards show, for every
# foundation.  Slab has no framed first floor, so it has neither.

def _kyle2(**kw):
    with open(os.path.join(HERE, 'kyle2.acad'), encoding='utf-8') as fh:
        items = json.load(fh)['items']
    return MaterialEstimator().run([dict(i) for i in items],
                                   EstimatorSettings(**kw))


def _rows_of(rep, sub):
    return sorted((ln.description, float(ln.qty)) for ln in _lines(rep, sub))


FRAMED = ('posts', 'footer_block', 'concrete_wall')


def test_kyle2_deck_boards_same_for_every_framed_foundation():
    # Default settings (decking_type 'deck_board', foundation 'posts').
    ref = _rows_of(_kyle2(), 'deck board')
    assert ref, 'kyle2 default settings list deck boards'
    for fd in FRAMED:
        assert _rows_of(_kyle2(foundation_type=fd), 'deck board') == ref, fd
    # Slab: no framed first floor, so no first-floor surface at all.
    assert _rows_of(_kyle2(foundation_type='slab'), 'deck board') == []


def test_kyle2_dock_defaults_use_subfloor_for_every_foundation():
    dock = dict(building_type='building', decking_type='plywood')
    ref = _rows_of(_kyle2(foundation_type='posts', **dock), 'subfloor sheet')
    assert ref, 'dock defaults list the first-floor subfloor'
    for fd in FRAMED:
        rep = _kyle2(foundation_type=fd, **dock)
        assert _rows_of(rep, 'deck board') == [], fd
        assert _rows_of(rep, 'subfloor sheet') == ref, fd


# -- C) exterior walls frame with the Walls page stud setting -----------------
# kyle2's 12 walls are all drawn 'exterior_6'.  The stud, plate and cripple
# lines follow EstimatorSettings.stud_size, and the wall's framed depth for
# corner / T geometry is the stud depth + 1" (2x4: 4.5", 2x6: 6.5"), not
# the drawn 6".  Pole barn framing does not read stud_size.

def _framing(rep):
    return [ln.description for ln in rep.lines
            if any(k in ln.description for k in (' stud', ' plate', ' cripple'))
            and ln.description[:2] == '2x']


def test_exterior_6_walls_use_the_stud_setting():
    # OWNER7 (GC re-check): the drawn value rules. kyle2's walls are all drawn
    # 'exterior_6', so they frame as 2x6 whatever the Walls page stud setting
    # says (the setting only frames walls that do not carry a drawn size).
    for sz in ('2x4', '2x6'):
        rows = _framing(_kyle2(foundation_type='concrete_wall', stud_size=sz))
        assert any(r.startswith('2x6 stud') for r in rows), rows
        assert any(r.startswith('2x6 bottom plate') for r in rows), rows
        assert any(r.startswith('2x6 top plate') for r in rows), rows
        assert not any(r.startswith('2x4') for r in rows), (sz, rows)
    est = MaterialEstimator()
    ext6 = {'wall_type': 'exterior_6'}
    assert est._wall_thick_in(ext6, 3.5) == 4.5
    assert est._wall_thick_in(ext6, 5.5) == 6.5
    assert est._wall_thick_in({'wall_type': 'exterior_8'}, 3.5) == 8.0


def test_pole_barn_headers_ignore_the_stud_setting():
    def rows(sz):
        rep = MaterialEstimator().run([], EstimatorSettings(
            building_sections=[dict(label='Main', width_ft=30, length_ft=40)],
            **dict(PB_KW, stud_size=sz)))
        return [(ln.description, ln.qty, ln.notes) for ln in rep.lines]
    assert rows('2x4') == rows('2x6')


# -- D) gable-end wall metal: full-length sheets, + 2 spares ------------------
# 30x40x16 sample: panel = 16 ft post + 1 ft = 17 ft = 204".  Gable end
# 30 ft = 10 sheets of 3 ft; the rise at each sheet's high edge (3, 6, 9,
# 12, 15 ft from the eave corner, 4/12) is 12/24/36/48/60", mirrored, so
# 2 per end x 2 ends = 4 each, ordered 204" + rise = 216..264".  No
# rise-only pieces.  Eave walls 2 x ceil(40 / 3) = 28 at 204".  Spares: 2
# at the eave sheet length (204").  Before: 47 + 4 = 51 @ 204" and
# rise-only cuts 4 each @ 60/48/36/24/12".

def _barn16():
    return MaterialEstimator().run([], EstimatorSettings(
        building_sections=[dict(label='Main', width_ft=30, length_ft=40)],
        **dict(PB_KW, pb_col_height_ft=16)))


def test_gable_end_sheets_are_ordered_full_length():
    rep = _barn16()
    ends = {ln.description: int(ln.qty) for ln in _lines(rep, 'gable end')}
    # qb-gc3 owner default D: a 16 ft wall takes 192" sheets (was 204").
    assert ends == {f'Metal wall panel, gable end × {n}"': 4
                    for n in (252, 240, 228, 216, 204)}, ends
    assert not _lines(rep, 'gable cut')
    for ln in _lines(rep, 'gable end'):
        assert '192" eave panel +' in ln.notes and 'cuts the rake on site' in ln.notes
    full = _lines(rep, "metal wall panel (3' wide")
    assert [(ln.description, int(ln.qty)) for ln in full] == [
        ("Metal wall panel (3' wide × 16' tall)", 28)]


def test_two_spare_full_height_wall_sheets():
    rep = _barn16()
    spare = _lines(rep, 'wall panel, spare')
    # Owner ruling (GC, Dec 6 2026 10:42 PM CT): the spares are the LONGEST gable
    # sheet (eave height + the full gable rise): 192" + 60" = 252", not the eave
    # wall sheet length.
    assert [(ln.description, int(ln.qty)) for ln in spare] == [
        ('Metal wall panel, spare × 252"', 2)]
    assert "doesn't break where intended" in spare[0].notes
    assert 'longest gable sheet' in spare[0].notes
    assert MaterialEstimator._PB_EXTRA_WALL_SHEETS == 2
    text = rep.render_list()
    # 28 eave-wall sheets at 192"; the 4 gable sheets + 2 spares read 6 at 252"
    assert '\n28@192"\n6@252"\n4@240"\n4@228"\n4@216"\n4@204"\n' in text


def test_whole_perimeter_option_reads_49_at_204(monkeypatch):
    # GC's reading (11/28 3:36 AM): perimeter 2 x (30 + 40) = 140 lf / 3 ft
    # = 46.7 -> 47 full-height + 2 spares = 49 @ 204".  Kept behind
    # _PB_GABLE_WALLS_IN_FULL (default False): those 47 include the 20
    # end-wall sheets (2 x 30 / 3) that the full-length gable sheets
    # already are, so the default orders 28 eave-wall sheets + 2 = 30.
    monkeypatch.setattr(MaterialEstimator, '_PB_GABLE_WALLS_IN_FULL', True)
    rep = _barn16()
    assert int(_q(rep, "metal wall panel (3' wide")) == 47
    # qb-gc3 owner default D: 192" on the 16 ft wall (was 204"); the 2 spares
    # are the longest gable sheet (252"), listed with the gable sheets.
    assert '\n47@192"\n6@252"\n' in rep.render_list()


# -- E) house floor girders sized by IRC R502.5 / Table R602.7(2) ------------
# The takeoff reads Prince's code_tables.max_girder_span_in (imported), one
# floor, at 2 x the joist bay, as the Code Check does.  kyle2 at 8 ft posts:
#   wings 30 ft, 2 girders, 10.0 ft bays -> 20 ft table width:
#     2-2x8 6'-2", 2-2x10 7'-4", 3-2x8 7'-9" < 8 ft; 2-2x12 8'-7" fits.
#   center 41 ft, 2 girders, 13.7 ft bays -> 27.4 ft:
#     2-2x12 7'-2", 3-2x10 7'-7" < 8 ft; 3-2x12 9'-0" fits.
# Before (b09f8d5 + cp-r9): 2-2x8 wings, 2-2x10 center = 4 girder ERRORs.

from code_tables import KY_DEFAULTS  # noqa: E402
from estimator import CodeChecker  # noqa: E402
from code_checks_irc import takeoff_girder_groups  # noqa: E402

K2_KW = dict(foundation_type='footer_block', building_type='building',
             num_stories=2, include_roof=True)


def test_kyle2_takeoff_and_code_check_agree_no_girder_errors():
    with open(os.path.join(HERE, 'kyle2.acad'), encoding='utf-8') as fh:
        items = json.load(fh)['items']
    for fd in ('footer_block', 'concrete_wall'):
        kw = dict(K2_KW, foundation_type=fd)
        rep = MaterialEstimator().run([dict(i) for i in items], EstimatorSettings(**kw))
        groups = takeoff_girder_groups(rep.lines)
        # qb-gc3 owner defaults A/B: 3-ply 2x10, posts every 8 ft, one
        # girder per wing (15 ft bays), 2 on the 41 ft center. UX2-4a: posts are tightened to
        # the Table R602.7(2) maximum (7'-7" at kyle2's 27.4 ft width), never past it.
        assert [(g['place'], g['plies'], g['size'], g['post_ft']) for g in groups] == [
            ('crawl space', 3, '2x10', 7.58), ('crawl space', 3, '2x10', 7.33),
            ('crawl space', 3, '2x10', 7.33), ('second floor', 3, '2x10', 7.58)]
        for ln in rep.lines:
            if 'girder' in ln.description and 'joist span' in (ln.notes or ''):
                assert 'IRC R502.5, Table R602.7(2)' in ln.notes
                assert 'R502.3.1' not in ln.notes
        chk = CodeChecker().run([dict(i) for i in items], EstimatorSettings(**kw),
                                KY_DEFAULTS.copy())
        rows = [i for i in chk.issues if i.element.startswith(('Girder', 'Cantilever'))]
        # The owner kept 3-ply 2x10 at 8 ft "with code warnings": the Code
        # Check still reads the note and reports each as past Table
        # R602.7(2) (the takeoff warns too). Was 4 OK rows on 3-2x12/2-2x12.
        # qb-gc3 follow-up (owner/CQ): default A past the table is a WARN.
        # UX2-4a: the drawn 8 ft is an ERROR on every row (no owner-default WARN); the takeoff
        # already uses the table spacing, so it no longer warns.
        # UX1-fix (GC ruling): the tightened-spacing ERROR no longer skips the floors-above check,
        # so each of the 3 crawl cantilevers also gets a WARN (two-floor limit): 4 ERROR + 3 WARN.
        errs = [r for r in rows if r.severity == 'ERROR']
        warns = [r for r in rows if r.severity == 'WARN']
        assert len(rows) == 7 and len(errs) == 4 and len(warns) == 3, rows
        assert all(r.provided == '8 ft between posts (drawn)' for r in errs), errs
        assert all(r.location.startswith('crawl space') and 'two floors' in r.required
                   and 'bearing wall above' in r.check for r in warns), warns
        assert not any('past IRC Table R602.7(2)' in w for w in rep.warnings)
        for g, r in zip(groups, rows):
            assert f"{g['plies']}-ply {g['size']}" in r.required
        assert not _lines(rep, 'footing (added posts)')


def test_house_girder_picks_the_smallest_that_spans():
    m = MaterialEstimator()
    # qb-gc3 owner default A: from 2-2x8, 2-2x10, 3-2x8, 3-2x10 the smallest
    # that spans; none does -> 3-2x10 at the drawn spacing (code warning).
    assert m._house_girder(10.0, 8.0)[:2] == ('3-2x10', 8.0)   # 20 ft: fits
    assert m._house_girder(13.7, 8.0)[:2] == ('3-2x10', 7.58)  # 27.4 ft: past, tightened to 7'-7"
    assert 'Posts tightened from 8 ft to 7.58 ft' in m._house_girder(13.7, 8.0)[3]
    assert m._house_girder(13.7, 8.0, True)[:2] == ('2-2x12', 7.16)   # Prefer 2-ply
    assert m._house_girder(6.0, 6.0)[:2] == ('2-2x8', 6.0)     # 12 ft: 7'-9"
    assert m._house_girder(4.0, 6.0)[:2] == ('2-2x8', 6.0)     # under 12 ft: read at 12


# Tightening: one 41 x 60 ft room on a block crawl, posts drawn at 10 ft.
# 2 girders, 13.7 ft bays, 27.4 ft table width; 3-ply 2x12 max
# 114 - 21 x 3.4 / 12 = 108.05" -> 108" = 9 ft < 10 ft, so posts tighten to
# 9 ft: along the 60 ft girder 0, 9, ... 54, 60 = 8 posts (was 7 at 10 ft),
# 1 more per girder x 2 = 2 added posts.  qb-r9: a crawl lists the girder
# posts only, 2 x 8 = 16, each on one footing (was a 6 x 7 grid = 42 + 2
# and a separate 'added posts' footing line).
TIGHT = [{'type': 'room', 'id': 'm', 'x': 0, 'y': 0, 'w': 492, 'h': 720,
          'label': 'Main'}]


def _tight(sp):
    kw = dict(foundation_type='footer_block', building_type='building',
              num_stories=1, post_spacing_x_ft=sp, post_spacing_y_ft=sp)
    rep = MaterialEstimator().run([dict(i) for i in TIGHT], EstimatorSettings(**kw))
    chk = CodeChecker().run([dict(i) for i in TIGHT], EstimatorSettings(**kw),
                            KY_DEFAULTS.copy())
    return rep, [i for i in chk.issues if i.element.startswith(('Girder', 'Cantilever'))]


def test_posts_tighten_when_no_girder_spans_the_drawn_spacing():
    # UX2-4a: no beam spans the drawn 10 ft, so the 3-ply 2x10 posts tighten to its Table
    # R602.7(2) maximum (7.58 ft; 9 posts x 2 girders = 18) and Code Check errors on the drawn 10 ft.
    rep, rows = _tight(10)
    g = takeoff_girder_groups(rep.lines)
    assert [(x['plies'], x['size'], x['post_ft']) for x in g] == [(3, '2x10', 7.58)]
    note = _lines(rep, '3-ply 2x10 cantilever')[0].notes
    assert 'Posts tightened from 10 ft to 7.58 ft' in note, note
    assert int(_q(rep, 'cantilever post 12" dia. sonotube')) == 18
    assert int(_q(rep, 'post ×')) == 18
    assert [(r.severity, r.provided) for r in rows] == [('ERROR', '10 ft between posts (drawn)')]
    # Prefer 2-ply tightens: 2-2x12 at 7'-2" (7.16 ft), 10 posts x 2 = 20,
    # each on one footing, and the Code Check reads it OK.
    kw = dict(foundation_type='footer_block', building_type='building', num_stories=1,
              post_spacing_x_ft=10, post_spacing_y_ft=10, prefer_2ply_beams=True)
    two = MaterialEstimator().run([dict(i) for i in TIGHT], EstimatorSettings(**kw))
    chk = CodeChecker().run([dict(i) for i in TIGHT], EstimatorSettings(**kw),
                            KY_DEFAULTS.copy())
    g2 = takeoff_girder_groups(two.lines)
    assert [(x['plies'], x['size'], x['post_ft']) for x in g2] == [(2, '2x12', 7.16)]
    assert int(_q(two, 'post ×')) == 20
    assert not _lines(two, 'footing (added posts)')
    assert [(i.severity, i.provided) for i in chk.issues
            if i.element.startswith(('Girder', 'Cantilever'))] == [
        ('OK', '7.16 ft between posts')]
    # At 8 ft: also past the table (7'-7"), so the same 7.58 ft posts, 9 x 2 = 18, and an ERROR on
    # the drawn 8 ft (UX2-4a: no owner-default WARN).
    rep8, rows8 = _tight(8)
    assert not _lines(rep8, 'footing (added posts)')
    assert [r.severity for r in rows8] == ['ERROR']
    assert int(_q(rep8, 'post ×')) == 18
