"""Batch 3 (code and construction accuracy, 2024 IRC) takeoff rules.

Each rule is a small named function in takeoff_rules.py (3D can reuse it);
the code values sit in irc2024_tables.py (one edit for a future edition).
"""
from __future__ import annotations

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
    assert R.anchor_bolts_for_run(30) == 8
    assert R.anchor_bolts_for_run(40) == 9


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
