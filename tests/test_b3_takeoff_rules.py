"""Batch 3 (code and construction accuracy, 2024 IRC) takeoff rules.

Each rule is a small named function in takeoff_rules.py (3D can reuse it);
the code values sit in irc2024_tables.py (one edit for a future edition).
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import irc2024_tables as T
import takeoff_rules as R
from estimator import EstimatorSettings, MaterialEstimator


def test_edition_constant():
    assert T.IRC_EDITION == '2024 IRC'


def test_a01_a02_deck_ledger():
    assert R.deck_ledger_size('2x6') == '2x8'
    assert R.deck_ledger_size('2x10') == '2x10'
    n, oc, past = R.deck_ledger_fastener_count(240, 16)
    assert (n, oc, past) == (23, 11, False)
    assert R.deck_ledger_fastener_count(240, 20)[2] is True


def test_a28_a30_hangers_caps():
    assert R.deck_joist_hanger_model('2x10') == 'LUS210'
    assert R.deck_joist_hanger_model('2x12') == 'LUS210'
    assert '6x6' in R.deck_beam_post_cap(3, '6x6')[0] or '3-ply' in R.deck_beam_post_cap(3, '6x6')[0]
    assert '2-ply' in R.deck_beam_post_cap(2, '4x4')[0]


def test_a12_a50_deck_stair():
    assert R.deck_stair_risers(36) == 5          # 36/7.75 -> 5 risers (no cap of 8)
    assert R.deck_stair_risers(96) == 13
    plan = R.deck_stair_plan(36, 240)
    assert plan['risers'] == 5 and plan['treads'] == 4
    assert plan['handrail'] and plan['guard'] and plan['closed_risers']
    assert R.deck_stair_plan(20, 240)['guard'] is False


def test_a13_nesting():
    # 66 blocks of 14.5" nest into a handful of 8 ft boards, not 66 boards
    got = R.nest_cut_pieces([14.5 / 12] * 66, [8, 10, 12, 16], waste_pct=10)
    assert sum(got.values()) < 20
    assert len(got) == 1                         # one stock length per piece size


def test_a04_crawl_vents():
    n, need = R.crawl_vent_count(1200, 45, False)
    assert n == 26 and abs(need - 1152) < 1
    assert R.crawl_vent_count(1200, 45, True)[0] < n
    assert R.crawl_vent_count(100, 45, False)[0] >= 4


def test_a05_attic_vent_nfa():
    assert abs(R.attic_vent_nfa_sqin(1200) - 1152) < 1


def test_a08_tall_wall_warning_never_auto_sizes():
    assert R.tall_stud_warning('2x4', 8) is None
    w = R.tall_stud_warning('2x6', 12)
    assert w and 'R602.3(6)' in w and 'PE' in w
    assert R.tall_stud_warning('2x6', 10) is None


def test_a07_collar_ties():
    assert R.collar_ties_required(False, False) is True
    assert R.collar_ties_required(False, True) is False


def test_a20_anchor_bolts_per_piece():
    # OWNER6 (GC home 49): bolts per plate piece, 16 ft + 14 ft = 4 + 3
    assert R.anchor_bolts_for_run(30) == 7
    assert R.anchor_bolts_for_run(40) == 10       # 16 + 16 + 8 ft = 4 + 4 + 2


def test_a32_insulation():
    assert R.insulation_warnings(None, 38, 13)                 # zone not set
    ws = R.insulation_warnings('4A', 38, 13)
    assert any('R-49' in w for w in ws) and any('provisional' in w.lower() for w in ws)
    assert R.interior_poly_allowed('4A') is False
    assert R.interior_poly_allowed('5') is True


def test_a43_metal_sheet_cut():
    assert R.metal_sheet_cut_in(150.2) == 152


def test_a15_trusses_on_columns():
    assert R.trusses_on_columns(30, 9, 4) == 2
    assert R.trusses_on_columns(32, 9, 5) == 5


def test_a31_cantilever_post():
    assert R.cantilever_post_size('4x4', 3) == '6x6'
    assert R.cantilever_post_size('4x4', 2) == '4x4'


def test_a19_drawn_size_warning():
    rows = [{'width_ft': 20, 'length_ft': 30}]
    rooms = [{'x': 0, 'y': 0, 'w': 360, 'h': 480}]
    assert R.drawn_size_mismatch_warning(rows, [], rooms)
    assert R.drawn_size_mismatch_warning([{'width_ft': 30, 'length_ft': 40}], [], rooms) is None


def _pole_barn():
    items = [{"type": "room", "x": 0, "y": 0, "w": 360, "h": 480, "label": "Barn"}]
    return MaterialEstimator().run(items, EstimatorSettings(building_type='pole_barn'))


def test_pole_barn_brackets_and_carriers():
    rep = _pole_barn()
    by = {ln.description: ln.qty for ln in rep.lines}
    assert by['Truss-to-column bracket (Simpson H10 or equal)'] == 4
    assert by['Truss-to-carrier connector (per post-frame supplier)'] == 14
    assert any('size rows' in w for w in rep.warnings)


# ── Owner 2026-12-06 8:28: roof material is a choice on every type ─────────

_BOX = [{"type": "room", "x": 0, "y": 0, "w": 240, "h": 288, "label": "Box"}]


def _run(bt, **kw):
    s = EstimatorSettings(building_type=bt)
    s.include_roofing = True
    for k, v in kw.items():
        setattr(s, k, v)
    return MaterialEstimator().run([dict(i) for i in _BOX], s)


def _metal_trim(rep):
    return [ln.description for ln in rep.lines if R.is_metal_roof_trim(ln.description)]


def test_roof_material_follows_the_choice_not_the_type():
    s = EstimatorSettings(building_type='carport')
    assert R.roof_material(s) == 'metal'                 # unchanged default
    s.os_roof_type = 'shingles'
    assert R.roof_material(s) == 'shingles'
    s = EstimatorSettings(building_type='pole_barn')
    s.pb_roof_cladding = 'shingles'
    assert R.roof_material(s) == 'shingles'
    s = EstimatorSettings(building_type='building')
    s.roofing_type = 'metal'
    assert R.roof_material(s) == 'metal'
    s.roof_material = 'shingles'                         # one key wins on every type
    assert R.roof_material(s) == 'shingles'


def test_shingled_roof_never_gets_metal_trim_on_any_type():
    cases = [('building', {'roofing_type': 'shingles'}),
             ('porch', {'roofing_type': 'shingles'}),
             ('carport', {'os_roof_type': 'shingles'}),
             ('gazebo', {}),
             ('pole_barn', {'pb_roof_cladding': 'shingles'})]
    for bt, kw in cases:
        rep = _run(bt, **kw)
        assert not _metal_trim(rep), (bt, _metal_trim(rep))


def test_metal_roof_available_on_every_type():
    cases = [('building', {'roofing_type': 'metal'}),
             ('porch', {'roofing_type': 'metal'}),
             ('carport', {}),
             ('gazebo', {'os_roof_type': 'metal'}),
             ('pole_barn', {})]
    for bt, kw in cases:
        rep = _run(bt, **kw)
        descs = ' | '.join(ln.description.lower() for ln in rep.lines)
        assert 'metal' in descs and 'architectural shingles' not in descs, bt


def test_code_edition_module_exposes_roof_cites():
    assert T.cite('attic_vent') == '2024 IRC R806.2'
    assert T.cite('ice_barrier') == '2024 IRC R905.1.2'
    assert T.cite('drip_edge') == '2024 IRC R905.2.8.5'
    assert T.ATTIC_VENT_SQFT_PER_NFA == 150


# -- 9:26 steering (GC B2-recheck / B4) ---------------------------------------

def test_station_count_is_ceil_plus_one():
    assert R.station_count(360, 16) == 24          # was floor+1 = 23
    assert R.station_count(480, 16) == 31          # exact multiple unchanged
    assert R.station_count(192, 16) == 13
    assert R.station_count(0, 16) == 0
    pos = R.station_positions_in(360, 16)
    assert pos[-1] == 360 and max(b - a for a, b in zip(pos, pos[1:])) <= 16
    from roof_hardware_data import truss_stations_in
    assert truss_stations_in(360, 16) == pos


def test_crawl_courses_from_grade_to_joist_bottom():
    # B3 GC 14:53: default footing bottom is the 24 in frost floor.
    assert [R.crawl_block_courses(c) for c in (18, 24, 30, 36)] == [4, 5, 6, 7]
    assert R.crawl_stem_wall_in(30) == 44.5        # 30 + (24 - 8) - 1.5
    # Geometry at an explicit 12 in bottom (the old default):
    assert [R.crawl_block_courses(c, 12) for c in (18, 24, 30, 36)] == [3, 4, 4, 5]
    assert R.crawl_stem_wall_in(30, 12) == 32.5
    assert R.crawl_floor_above_grade_in(30, 9.25, 0.75) == 40.0
    assert R.crawl_clearance_warning(18) is None
    assert '2024 IRC R317.1' in R.crawl_clearance_warning(16)   # OWNER7: wood clearance is R317.1


def test_ice_barrier_off_by_default_on_house_garage_shed():
    for bt in ('building', 'garage', 'shed'):
        rep = _run(bt)
        descs = [ln.description for ln in rep.lines]
        assert not any('Ice & water' in d for d in descs), bt
        vent = [ln for ln in rep.lines if ln.description.startswith('Roof vent (static')]
        assert vent and '1/150' in vent[0].notes and '2024 IRC R806.2' in vent[0].notes, bt
    rep = _run('building', include_ice_barrier=True)
    ice = [ln for ln in rep.lines if 'Ice & water' in ln.description]
    assert ice and '2024 IRC R905.1.2' in ice[0].notes
    # GC 10:29: R905.1.2 exception, detached unconditioned garage / shed
    # stay off even with the toggle on.
    for bt in ('garage', 'shed'):
        rep = _run(bt, include_ice_barrier=True)
        assert not any('Ice & water' in ln.description for ln in rep.lines), bt
    # GC 11:15: detached unconditioned pole barns are exempt; no attached /
    # conditioned flag exists, so a pole barn is exempt as detached. A
    # conditioned or attached structure (future flag) is never exempt.
    assert R.ice_barrier_exempt('pole_barn')
    assert not R.ice_barrier_exempt('pole_barn', conditioned=True)
    assert not R.ice_barrier_exempt('garage', attached=True)
    assert not R.ice_barrier_exempt('building')
    assert R.ice_barrier_courses(12, 6) == 2       # (12 + 24) x 1.118 = 40 in


def test_deck_beam_reads_the_2024_table_only():
    from code_tables import max_deck_beam_span_2024, deck_beam_2024_column
    # GC 10:29: ten joist-span & cantilever columns. 16&0 is c6 (index 5);
    # GC 11:32: all 360 cells loaded; SP 2-2x10 c6 (16&0) is 7-8.
    assert deck_beam_2024_column(16, 0) == 5 and deck_beam_2024_column(16, 1) == 6
    assert deck_beam_2024_column(16, 2.5) == 7 and deck_beam_2024_column(16, 3) is None
    assert deck_beam_2024_column(15, 0) == 5 and deck_beam_2024_column(6, 0) == 0
    assert max_deck_beam_span_2024('2x10', 2, 16, 'SP') == (92 / 12, '2024')
    # GC example: DF-L 16 ft joists, 12 ft beam, posts at 6'-0": 2-2x8 with
    # no cantilever, 2-2x10 with a 1 ft joist cantilever (c7, 7-0).
    assert max_deck_beam_span_2024('2x8', 2, 16, 'DF-L') == (6.0, '2024')
    spec, post_sp, col, note, pe = MaterialEstimator()._deck_beam_from_table(16.0, 12.0, 'DF-L', 0)
    assert (spec, post_sp, pe) == ('2-2x8', 6.0, False)
    spec, post_sp, col, note, pe = MaterialEstimator()._deck_beam_from_table(
        16.0, 12.0, 'DF-L', 0, cantilever_ft=1.0)
    assert spec == '2-2x10' and '1 ft joist cantilever' in note
    # under 6 ft reads the 6 ft column; past 18 ft is supplier/PE
    assert max_deck_beam_span_2024('2x10', 2, 4, 'SP') == max_deck_beam_span_2024('2x10', 2, 6, 'SP')
    assert max_deck_beam_span_2024('2x10', 2, 19, 'SP') == (None, None)
    assert MaterialEstimator._deck_beam_table_cite('2015') == '2024 IRC Table R507.5(1)'


def test_no_older_edition_cite_in_takeoff_output():
    import re
    old = re.compile(r'(?:IRC 20(?:15|18|21)|20(?:15|18|21) IRC|KRC|Kentucky)')
    for bt in ('building', 'garage', 'shed', 'carport', 'pole_barn', 'gazebo', 'porch'):
        rep = _run(bt)
        text = ' '.join([ln.notes or '' for ln in rep.lines] + list(rep.warnings))
        assert not old.search(text), (bt, old.findall(text))
    assert T.cite('ceiling_joists') == '2024 IRC R802.5'
    assert T.cite('rafters') == '2024 IRC R802.4'
    assert T.cite('ceiling_joist_lap') == '2024 IRC R802.5.2.1'
    assert T.cite('rafter_ties') == '2024 IRC R802.5.2.2'
    assert T.CEILING_JOIST_TABLES == 'Tables R802.5.1(1) and R802.5.1(2)'
    assert T.RAFTER_TABLES == 'Tables R802.4.1(1) through R802.4.1(9)'
    assert T.cite('crawl_clearance') == '2024 IRC R317.1'   # OWNER7 (GC re-check): wood-to-ground clearance
    assert T.cite('crawl_access') == '2024 IRC R408.4'


def test_frost_depth_moves_the_footing_and_courses():
    # B3 GC 14:53: 24 in is a floor. Under-floor values (but > 0) raise to 24.
    assert R.footing_bottom_in(None) == 24.0 and R.footing_bottom_in(8) == 24.0
    assert R.footing_bottom_in(0) == 24.0 and R.footing_bottom_in(24) == 24.0
    assert R.footing_bottom_in(30) == 30.0
    assert [R.crawl_block_courses(c, 24) for c in (18, 24, 30)] == [4, 5, 6]
    assert R.frost_raised_note(18) == 'Frost depth 18 in raised to the 24 in minimum.'
    assert R.frost_raised_note(None) == '' and R.frost_raised_note(30) == ''
    assert R.frost_raised_note(0) == ''          # invalid: confirm warning, not raise
    assert R.pier_footing_depth_in(42, None) == 42
    assert R.pier_footing_depth_in(18, None) == 24
    assert R.pier_footing_depth_in(42, 36) == 42
    assert R.pier_footing_depth_in(30, 36) == 36
    assert R.footing_above_frost_warning(42, 24) is None
    assert 'R403.1.4' in R.footing_above_frost_warning(18, 24, 'Post footing')


def test_collar_tie_uses_the_drawn_roof_span():
    import json
    import test_takeoff_accuracy as TA
    with open(os.path.join(ROOT, 'kyle2.acad'), encoding='utf-8') as fh:
        items = json.load(fh)['items']
    s = TA._settings(TA._sections(False), roof_framing='stick', roof_pitch=4,
                     foundation_type='footer_block', ceiling_ht_ft=12.0)
    rep = MaterialEstimator().run([dict(i) for i in items], s)
    ties = [ln for ln in rep.lines if 'collar tie' in ln.description]
    # ~13.7 ft tie (41 ft drawn roof / 3) -> 14 ft stock (GC 11:15/11:32:
    # 14 ft is stock). Was 40 ft, then 16 ft.
    assert ties and ties[0].description == "2x4 collar tie × 14'", ties[0].description
    assert '~13.7 ft' in ties[0].notes


def test_wind_and_snow_tooltips_cite_the_figures():
    assert T.cite('wind_map') == '2024 IRC Figure R301.2(2)'
    assert T.cite('snow_map') == '2024 IRC Figure R301.2(3)'

def test_stock_lengths_add_14_ft():
    # GC 11:15 / 11:32: 14 ft is stock; app default 8/10/12/14/16 everywhere.
    import estimator as E
    assert R.STOCK_LENGTHS_FT == (8, 10, 12, 14, 16)
    assert E.EstimatorSettings().stock_lengths_ft == list(R.STOCK_LENGTHS_FT)
    assert E.LumberSchedule()._stock == list(R.STOCK_LENGTHS_FT)
    assert E.SQUASH_BLOCK_STOCK_FT == R.STOCK_LENGTHS_FT      # 2x6 lumber
    assert E.OSB_RIM_STOCK_FT == (8, 10, 12, 16)              # OSB rim product, owner call
    assert E.CEILING_JOIST_MAX_STOCK_FT == 16
    assert E.ceiling_joist_stock_ft(24) == 14
    assert E.ceiling_joist_stock_ft(24, [8, 10, 12, 16]) == 16   # follows the job list
    src = open(E.__file__.replace('estimator.py', 'mainwindow.py'), encoding='utf-8').read()
    assert "'8,10,12,14,16 ft')  # B3 GC 11:32 default" in src
    assert 'for d in (8, 10, 12, 16):' in src     # footing diameter, untouched


def test_deck_beam_ranks_2ply_ahead_of_1ply_at_a_post_tie():
    # GC 11:15: same post count -> 2-ply (standard BCS cap) over 1-ply.
    spec, post_sp, _c, note, pe = MaterialEstimator()._deck_beam_from_table(16, 11, 'SP', 0)
    assert not pe and spec == '2-2x8' and abs(post_sp - 77 / 12) < 1e-9   # SP c6 6-5
    spec, post_sp, *_ = MaterialEstimator()._deck_beam_from_table(12, 20, 'SP', 0)
    assert spec == '2-2x8' and abs(post_sp - 91 / 12) < 1e-9                # SP c4 7-7
    spec, *_ = MaterialEstimator()._deck_beam_from_table(16, 12, 'DF-L', 0)
    assert spec == '2-2x8'


def test_house_cantilever_ply_joints_land_on_posts():
    # GC 11:15: with 14 ft stock a 40 ft girder on 8 ft posts is not cut
    # 14 + 14 + 12 (joints mid-bay); plies use 16 + 16 + 8.
    import test_r3_list_cleanup_allowances as W
    g = sorted((ln.description, int(ln.qty)) for ln in W.wren().lines
               if '3-ply 2x10 cantilever' in ln.description)
    assert g == [("3-ply 2x10 cantilever × 10'", 3), ("3-ply 2x10 cantilever × 16'", 6)], g   # UX2-4a: 7.58 ft posts


def test_frost_confirm_warning_text_is_ready():
    # B3 GC 14:53: owner wording for the 24 in floor.
    w = R.frost_confirm_warning(None)
    assert w == R.FROST_CONFIRM_WARNING
    assert w == ('24 in minimum used; confirm local frost depth with the '
                 'building department, code may require deeper.')
    assert R.frost_confirm_warning(24) == ''


def test_frost_warning_on_every_job_with_footings_until_set():
    """B3 GC 14:53: 24 in floor; every job with footings warns until a
    frost depth is set. A set value of 24 matches the unset floor, so
    line qty stays the same for default 42 in piers."""
    w = R.FROST_CONFIRM_WARNING
    for bt in ('building', 'deck', 'shed', 'garage', 'pole_barn', 'pergola',
               'carport', 'gazebo', 'porch'):
        rep = _run(bt) if bt != 'pole_barn' else _pole_barn()
        assert w in rep.warnings, bt
        assert rep.warnings.count(w) == 1
        s = EstimatorSettings(building_type=bt)
        s.frost_depth_set = True
        s.frost_depth_in = 24.0
        items = [{"type": "room", "x": 0, "y": 0, "w": 360, "h": 480, "label": "X"}]
        rep2 = MaterialEstimator().run(items, s)
        assert w not in rep2.warnings, bt
        rep1 = MaterialEstimator().run(items, EstimatorSettings(building_type=bt))
        assert ([(l.description, l.qty) for l in rep1.lines]
                == [(l.description, l.qty) for l in rep2.lines]), bt
    # A 4 in pad with no edge line still does not use the generic warning.
    # A slab edge / perimeter footing job uses the slab wording (B3 GC 15:30).
    assert R.frost_confirm_job_warning(['Concrete slab (ready-mix)'], False) == ''
    assert R.frost_confirm_job_warning(
        ['Slab edge / perimeter footing concrete (ready-mix)'], False) == R.FROST_CONFIRM_WARNING_SLAB
    assert R.frost_confirm_job_warning(
        ['Slab edge / perimeter footing concrete (ready-mix)'], True) == ''
    assert R.frost_confirm_job_warning(['Post hole concrete'], False) == w
    assert R.frost_confirm_job_warning(['Post hole concrete'], True) == ''


def test_saved_frost_depth_counts_only_when_sane():
    """B3 GC 14:27: a saved frost depth is set only if it is a number > 0 and
    <= 120 in; otherwise it is ignored and the warning shows."""
    for ok in (1, 12, 24.5, '36', 120):
        assert R.frost_depth_is_set(ok), ok
    for bad in (0, -6, 121, 500, 'deep', '', None, True, False, float('nan')):
        assert not R.frost_depth_is_set(bad), bad
    items = [{"type": "room", "x": 0, "y": 0, "w": 240, "h": 240, "label": "D"}]
    w = R.FROST_CONFIRM_WARNING
    for v, shows in ((0, True), (-1, True), (500, True), ('x', True), (None, True), (30, False)):
        s = EstimatorSettings(building_type='deck')
        s.frost_depth_set, s.frost_depth_in = True, v
        assert (w in MaterialEstimator().run(items, s).warnings) is shows, v


def test_one_frost_default_for_takeoff_and_code_checker():
    """B3 GC 14:53: DEFAULT_FROST_DEPTH_IN = 24 is the one source and floor;
    the code checker requires 24 and adds the confirm-local note."""
    import code_tables as C
    from estimator import CodeChecker
    assert T.DEFAULT_FROST_DEPTH_IN == 24 and T.FROST_DEPTH_MAX_IN == 120
    assert C.KY_DEFAULTS['frost_depth_in'] == T.DEFAULT_FROST_DEPTH_IN
    assert C.footing_depth_required() == 24
    assert C.footing_depth_required(18) == 24 and C.footing_depth_required(30) == 30
    assert R.FROST_CONFIRM_WARNING.startswith('24 in minimum used')
    items = [{"type": "post", "x": 0, "y": 0}]
    s = EstimatorSettings(building_type='deck')
    rep = CodeChecker().run(items, s, dict(C.KY_DEFAULTS))
    notes = [i for i in rep.issues if i.location == 'job' and 'confirm local frost depth' in i.check]
    assert len(notes) == 1 and notes[0].severity == 'WARN'
    assert notes[0].check == R.FROST_CONFIRM_WARNING
    depth = [i for i in rep.issues if i.check.startswith(('Footing depth', 'Depth below frost'))]
    assert depth and all(i.required == '24"' for i in depth)
    # A set job value above the floor: no note, required is that value.
    s.frost_depth_set, s.frost_depth_in = True, 30
    rep30 = CodeChecker().run(items, s, dict(C.KY_DEFAULTS))
    assert not [i for i in rep30.issues if i.location == 'job']
    assert all(i.required == '30"' for i in rep30.issues if i.check.startswith(('Footing depth', 'Depth below frost')))
    # A set value under the floor is used as 24, with the raise note.
    s.frost_depth_in = 18
    rep18 = CodeChecker().run(items, s, dict(C.KY_DEFAULTS))
    raised = [i for i in rep18.issues if i.location == 'job']
    assert len(raised) == 1 and 'raised to the 24 in minimum' in raised[0].check
    assert all(i.required == '24"' for i in rep18.issues if i.check.startswith(('Footing depth', 'Depth below frost')))
    # Slab jobs get the R403.3 / edge wording.
    s_slab = EstimatorSettings(foundation_type='slab', building_type='building')
    slab_cc = CodeChecker().run(
        [{"type": "room", "x": 0, "y": 0, "w": 360, "h": 480, "label": "X"}],
        s_slab, dict(C.KY_DEFAULTS))
    slab_notes = [i for i in slab_cc.issues if i.location == 'job']
    assert len(slab_notes) == 1 and slab_notes[0].check == R.FROST_CONFIRM_WARNING_SLAB
    assert 'R403.3' in slab_notes[0].check


def test_ceil_qty_drops_float_noise():
    """B3 GC 15:30: buy counts use ceil(round(x, 6)) so 25.000000000000004
    is 25, not 26."""
    assert R.ceil_qty(25.000000000000004) == 25
    assert R.ceil_qty(25.0) == 25
    assert R.ceil_qty(25.6) == 26
    assert R.ceil_qty(0) == 0
    assert R.ceil_qty('12.000000000000002') == 12
    # 128 lf of 2 continuous bars in 10 ft stock is 25.6 → 26 (real fraction).
    assert R.ceil_qty(128 * 2 / 10) == 26


def test_slab_edge_reaches_the_frost_floor():
    """B3 GC 15:30: slab turned-down edge / perimeter footing bottoms at
    footing_bottom_in() (24 in floor, or the job frost if deeper)."""
    import math
    assert R.SLAB_THICK_IN == 4.0 and R.SLAB_EDGE_WIDTH_IN == 16.0
    assert R.slab_edge_bottom_in(None) == 24.0
    assert R.slab_edge_bottom_in(8) == 24.0          # existing 2x8 forms
    assert R.slab_edge_bottom_in(30) == 30.0
    # 140 lf outer, 16" wide: centerline is 140 - 4*(16/12). 20" below the 4 in pad.
    cl140 = 140 - 4 * (16/12)
    assert abs(R.slab_edge_centerline_ft(140) - cl140) < 1e-9
    assert abs(R.slab_edge_extra_cuft(140) - cl140 * (16/12) * (20/12)) < 1e-9
    items = [{"type": "room", "x": 0, "y": 0, "w": 360, "h": 480, "label": "X"}]
    s = EstimatorSettings(foundation_type='slab', building_type='building')
    rep = MaterialEstimator().run(items, s)
    assert R.FROST_CONFIRM_WARNING_SLAB in rep.warnings
    assert R.FROST_CONFIRM_WARNING not in rep.warnings
    pad = [ln for ln in rep.lines if ln.description.startswith('Concrete slab')]
    edge = [ln for ln in rep.lines if 'slab edge' in ln.description.lower()
            or 'perimeter footing concrete' in ln.description.lower()]
    forms = [ln for ln in rep.lines if 'form board' in ln.description.lower()]
    exc = [ln for ln in rep.lines if 'excavation' in ln.description.lower()]
    bars = [ln for ln in rep.lines if 'slab edge footing' in ln.description.lower()
            and 'rebar' in ln.description.lower()]
    assert pad and edge and forms and exc and bars
    # 30x40 room, 140 lf: 1 exposed 2x8 course (trench earth-formed),
    # bars on the 140 lf outer ring with 20 in laps (same helper as crawl),
    # excavation to 24 in on the centerline.
    assert int(forms[0].qty) == R.ceil_qty(140 / 16) * R.slab_edge_form_courses()
    assert R.slab_edge_form_courses() == 1
    assert int(bars[0].qty) == R.continuous_bar_pieces(140, 2)
    assert 'earth-formed' in (forms[0].notes or '')
    assert '24' in (exc[0].notes or '')
    assert 'centerline' in (exc[0].notes or '')
    assert R.FROST_CONFIRM_WARNING_SLAB in (edge[0].notes or '')
    s.frost_depth_set, s.frost_depth_in = True, 24.0
    rep2 = MaterialEstimator().run(items, s)
    assert R.FROST_CONFIRM_WARNING_SLAB not in rep2.warnings
    # A set 24 in frost matches the unset floor, so line qty stays the same.
    assert ([(l.description, l.qty) for l in rep.lines]
            == [(l.description, l.qty) for l in rep2.lines])


def test_slab_edge_corners_forms_and_laps_on_128_lf():
    """B3 16:06 follow-up: (P-4W) volume, earth-formed trench, 40 db laps.

    128 lf house, 16 in edge, 24 in frost floor. Concrete and excavation
    drop the four doubled 16×16 corner squares (~0.46 cy of edge concrete
    with 10% waste). Forms stay 1 course of 2×8. Bars pick up a 20 in lap
    per splice on the centerline ring.
    """
    w_ft = 16 / 12
    cl = 128 - 4 * w_ft
    assert abs(R.slab_edge_centerline_ft(128) - cl) < 1e-9
    # Extra concrete: 20 in below the 4 in pad, no waste here.
    extra = cl * w_ft * (20 / 12)
    assert abs(R.slab_edge_extra_cuft(128) - extra) < 1e-9
    # About 0.46 cy less than the old P×W×H (with 10% waste) on this house.
    old_extra = 128 * w_ft * (20 / 12)
    assert abs((old_extra - extra) * 1.10 / 27 - 0.48) < 0.01
    assert R.slab_edge_form_courses() == 1
    assert R.slab_edge_form_courses(4) == 1
    assert R.slab_edge_form_courses(8) == 1
    assert R.slab_edge_form_courses(9) == 2
    assert R.bar_lap_in(4) == 20.0
    # GC 16:28: one helper, sticks = ceil_qty(run / (stock - lap)) * bars.
    # 128 lf closed loop, 10 ft stock, 20 in lap: ceil(128/8.333)=16 * 2 = 32.
    # Same count for the slab-edge ring and the crawl footing (outer P, not centerline).
    assert R.continuous_bar_pieces(128, 2) == 32
    assert R.continuous_bar_pieces(128, 2) == R.ceil_qty(128 / (10 - 20/12)) * 2
    items = [{"type": "room", "x": 0, "y": 0, "w": 384, "h": 384, "label": "X"}]
    s = EstimatorSettings(foundation_type='slab', building_type='building')
    rep = MaterialEstimator().run(items, s)
    edge = [ln for ln in rep.lines if 'perimeter footing concrete' in ln.description.lower()
            or (ln.description.startswith('Slab edge') and 'concrete' in ln.description.lower())]
    forms = [ln for ln in rep.lines if 'form board' in ln.description.lower()]
    exc = [ln for ln in rep.lines if 'excavation' in ln.description.lower()]
    bars = [ln for ln in rep.lines if 'slab edge footing' in ln.description.lower()
            and 'rebar' in ln.description.lower()]
    assert edge and forms and exc and bars
    # Buy volume is extra + 10% waste, reported as ready-mix cu yd via _add_concrete.
    assert int(forms[0].qty) == R.ceil_qty(128 / 16) * 1 == 8
    assert int(bars[0].qty) == 32
    assert abs(float(exc[0].qty) - round(cl * w_ft * (24 / 12) / 27.0, 2)) < 1e-9
    crawl = EstimatorSettings(foundation_type='footer_block', building_type='building')
    crep = MaterialEstimator().run(items, crawl)
    cbars = [ln for ln in crep.lines if ln.description.startswith('#4 rebar for footing')]
    # OWNER6 (GC home rebar 60): continuous bars plus corner bars, +10% waste
    assert cbars and int(cbars[0].qty) == 40
    assert '20 in lap' in (cbars[0].notes or '')


def test_r507_5_all_360_cells_and_book_check_guard():
    # GC 11:32: all 360 2024 cells loaded; next-column fallback is a guard.
    import code_tables as C
    n = sum(len(row) for g in C.DECK_BEAM_2024_CELLS_IN.values() for row in g.values())
    assert n == 360 and all(None not in row for g in C.DECK_BEAM_2024_CELLS_IN.values()
                            for row in g.values())
    assert C.deck_beam_2024_cells('SP', (2, '2x8'))[5] == 77          # c6 16&0 6-5
    # Printed cells kept as is ...
    assert C.DECK_BEAM_2024_CELLS_IN['RW'][(2, '2x10')][0] == 146      # 12-2
    assert C.DECK_BEAM_2024_CELLS_IN['RW'][(2, '2x12')][0] == 141      # 11-9
    # ... but a beam never spans farther than the next-deeper one.
    assert C.max_deck_beam_span_2024('2x10', 2, 6, 'RW')[0] == 141 / 12
    assert C.max_deck_beam_span_2024('2x10', 1, 18, 'DF-L', cantilever_ft=3)[0] == 45 / 12
    assert len(C.DECK_BEAM_2024_BOOK_CHECK) == 3


# -- B3 GC 12:00 ---------------------------------------------------------------

def _lf(d):
    return sum(k * v for k, v in d.items())


def test_continuous_runs_buy_least_feet_and_more_stock_never_buys_more():
    """Every continuous run uses fill_run_best: 8-16 ft never buys more than
    8/10/12/16 ft, and neither buys more than the old greedy fill."""
    from estimator import LumberSchedule
    new, old = LumberSchedule([8, 10, 12, 14, 16]), LumberSchedule([8, 10, 12, 16])
    for q in range(1, 481):
        ft = q / 4.0
        a, b, g = _lf(new.fill_run_best(ft)), _lf(old.fill_run_best(ft)), _lf(old.fill_run(ft))
        assert a >= ft - 1e-9 and a <= b <= g, (ft, a, b, g)
    assert _lf(new.fill_run_best(30)) == 30 and _lf(old.fill_run(30)) == 36


def test_estimator_has_no_greedy_continuous_run_left():
    import pathlib, re
    src = (pathlib.Path(__file__).resolve().parents[1] / 'estimator.py').read_text(encoding='utf-8')
    calls = [ln for ln in src.splitlines() if re.search(r'\.fill_run\(', ln)
             and 'self.fill_run(' not in ln]
    assert calls == [], calls


def test_cut_pool_more_stock_never_buys_more_feet():
    """20 x 40 in headers: the first-fit heuristic bought 5 x 14' (70 ft);
    the pool is also nested without 14' and keeps 6 x 10' + 8' (68 ft)."""
    from estimator import LumberSchedule, MaterialEstimator as M
    pcs = [40 / 12.0] * 20
    feet = lambda r: sum(s * b for s, (b, _k) in r.items())   # noqa: E731
    a = feet(M._nest_cuts(LumberSchedule([8, 10, 12, 14, 16]), pcs))
    b = feet(M._nest_cuts(LumberSchedule([8, 10, 12, 16]), pcs))
    assert a <= b == 68 and a == 68


def _pb_ice(**kw):
    items = [{"type": "room", "x": 0, "y": 0, "w": 360, "h": 480, "label": "Barn"}]
    s = EstimatorSettings(building_type='pole_barn', pb_roof_cladding='shingles',
                          include_roofing=True, **kw)
    rep = MaterialEstimator().run(items, s)
    return [ln for ln in rep.lines if ln.description.startswith('Ice & water shield')]


def test_pole_barn_attached_or_heated_lists_the_ice_barrier():
    s = EstimatorSettings(building_type='pole_barn')
    assert s.pb_attached_or_heated is False
    # Off (default, old files) and on with the ice toggle off: no line.
    assert _pb_ice() == []
    assert _pb_ice(pb_attached_or_heated=True) == []
    settings = EstimatorSettings(building_type='pole_barn', pb_roof_cladding='shingles',
                                 include_roofing=True, pb_attached_or_heated=True)
    settings.include_ice_barrier = True
    items = [{"type": "room", "x": 0, "y": 0, "w": 360, "h": 480, "label": "Barn"}]
    rep = MaterialEstimator().run(items, settings)
    ice = [ln for ln in rep.lines if ln.description.startswith('Ice & water shield')]
    assert len(ice) == 1, [ln.description for ln in rep.lines if 'Ice' in ln.description]
    L = settings.building_length_ft
    eaves = 2 * L
    courses = R.ice_barrier_courses(settings.rafter_overhang_ft * 12.0, settings.roof_pitch)
    assert ice[0].qty == max(1, math.ceil(eaves * 3 * courses / 225))
    assert f'{eaves:.0f} lf of eaves' in ice[0].notes
    assert 'eave edge to 24 in inside the wall line (2024 IRC R905.1.2)' in ice[0].notes
    # Same toggle on a detached barn, or a metal roof: no line.
    settings.pb_attached_or_heated = False
    assert not [ln for ln in MaterialEstimator().run(items, settings).lines
                if ln.description.startswith('Ice & water shield')]
    settings.pb_attached_or_heated = True
    settings.pb_roof_cladding = 'metal'
    assert not [ln for ln in MaterialEstimator().run(items, settings).lines
                if ln.description.startswith('Ice & water shield')]
