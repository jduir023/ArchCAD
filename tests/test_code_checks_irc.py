"""pytest coverage for code_checks_irc.py (DennCad FAIL 8, IRC code checks).

Run from the repo root:  python -m pytest tests/test_code_checks_irc.py -q
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from code_tables import KY_DEFAULTS, stair_risers, stair_min_run_in, anchor_bolts_for_plate
from estimator import CodeChecker, CodeReport, EstimatorSettings
import code_checks_irc as irc


def _rows(report: CodeReport, prefix: str):
    return [i for i in report.issues if i.element.startswith(prefix)]


def _run(items, **kw) -> CodeReport:
    return CodeChecker().run(items, EstimatorSettings(**kw), KY_DEFAULTS.copy())


def _room(x, y, w, h, label='', story=1):
    d = {'type': 'room', 'id': f'r{x}{y}', 'x': x, 'y': y, 'w': w, 'h': h, 'label': label}
    if story > 1:
        d['_story'] = story
    return d


def _wall(x1, y1, x2, y2, wt='exterior_6'):
    return {'type': 'wall', 'id': f'w{x1}{y1}{x2}{y2}', 'x1': x1, 'y1': y1,
            'x2': x2, 'y2': y2, 'wall_type': wt}


def _box_walls(x, y, w, h):
    return [_wall(x, y, x + w, y), _wall(x + w, y, x + w, y + h),
            _wall(x + w, y + h, x, y + h), _wall(x, y + h, x, y)]


def _stair(ftype='st_straight', w=36, h=120, x=0, y=0):
    return {'type': 'fixture', 'id': f's{ftype}{x}', 'fixture_type': ftype,
            'x': x, 'y': y, 'w': w, 'h': h, 'rotation': 0}


# ── every IRC row cites its section ──────────────────────────────────────────

def test_every_irc_row_cites_a_section():
    items = (_box_walls(0, 0, 336, 480)
             + [_room(0, 0, 168, 144, 'Bedroom 1'), _stair()])
    report = _run(items, foundation_type='concrete_wall', include_roof=True,
                  roof_framing='truss', truss_type='hip', num_stories=2)
    irc_rows = [i for i in report.issues
                if any(i.element.startswith(p) for p in (
                    'Stair', 'Handrail', 'Guard', 'Egress', 'Anchor', 'Stud',
                    'Fireblocking', 'Roof uplift', 'Roof trusses', 'Spiral', 'Ships'))]
    assert irc_rows
    for row in irc_rows:
        assert ' R' in row.element, row.element


# ── R311.7 stairs ────────────────────────────────────────────────────────────

def test_stair_math():
    assert stair_risers(106.0) == 14          # 106 / 7.75 = 13.7
    assert stair_min_run_in(106.0) == 130.0   # 13 treads x 10"
    assert stair_risers(7.75) == 1


def test_straight_stair_too_short_run_is_error():
    # 8 ft ceiling + 2x10 floor = 106" rise needs 130" of run; 120" drawn.
    report = _run([_stair(w=37, h=120)], floor_system='2x10', ceiling_ht_ft=8.0)
    run = _rows(report, 'Stair riser/tread R311.7.5')
    assert len(run) == 1 and run[0].severity == 'ERROR'
    width = _rows(report, 'Stair width R311.7.1')
    assert width[0].severity == 'OK'
    assert _rows(report, 'Stair headroom R311.7.2')[0].severity == 'WARN'


def test_straight_stair_long_enough_is_ok():
    report = _run([_stair(w=36, h=132)], floor_system='2x10', ceiling_ht_ft=8.0)
    assert _rows(report, 'Stair riser/tread R311.7.5')[0].severity == 'OK'


def test_narrow_stair_is_error():
    report = _run([_stair(w=30, h=140)])
    assert _rows(report, 'Stair width R311.7.1')[0].severity == 'ERROR'


@pytest.mark.parametrize('w, sev', [
    (35.9, 'ERROR'), (30, 'ERROR'),
    (36, 'WARN'), (36.5, 'WARN'), (36.9, 'WARN'),
    (37, 'OK'), (42, 'OK'),
])
def test_stair_width_is_framed_width_with_drywall_allowance(w, sev):
    # Drawn to the framing: 37" less 1/2" drywall each side is 36" clear.
    row = _rows(_run([_stair(w=w, h=140)]), 'Stair width R311.7.1')[0]
    assert row.severity == sev, (w, row)
    assert '37"' in row.required and '36" clear' in row.required
    if sev == 'WARN':
        assert 'clear width not modeled' in row.check


def test_tall_flight_needs_landing():
    report = _run([_stair(w=36, h=200)], ceiling_ht_ft=12.0, floor_system='tji')
    assert _rows(report, 'Stair flight rise R311.7.3')[0].severity == 'ERROR'


def test_spiral_and_ships_ladder():
    report = _run([_stair('st_spiral', 40, 40), _stair('st_ships', 30, 96, x=200)])
    assert _rows(report, 'Spiral stair R311.7.10.1')[0].severity == 'ERROR'   # 20" radius
    assert _rows(report, 'Ships ladder R311.7.12')[0].severity == 'WARN'


def test_no_stairs_no_stair_rows():
    report = _run([_room(0, 0, 120, 120, 'Living')])
    assert not _rows(report, 'Stair')
    assert not _rows(report, 'Handrail')


# ── R311.7.8 handrails ───────────────────────────────────────────────────────

def test_handrail_symbol_next_to_stair_warns_height_unverified():
    rail = {'type': 'fixture', 'id': 'h1', 'fixture_type': 'st_handrail',
            'x': 36, 'y': 0, 'w': 3, 'h': 120, 'rotation': 0}
    report = _run([_stair(), rail])
    row = _rows(report, 'Handrail R311.7.8')[0]
    assert row.severity == 'WARN' and 'symbol drawn' in row.provided


def test_handrail_from_stair_takeoff_warns_height_unverified():
    report = _run([_stair('stairs_straight', 36, 132)])
    row = _rows(report, 'Handrail R311.7.8')[0]
    assert row.severity == 'WARN' and 'takeoff' in row.provided


def test_stair_without_size_warns_not_defaulted():
    st = {'type': 'fixture', 'id': 'sx', 'fixture_type': 'st_straight', 'x': 0, 'y': 0}
    report = _run([st])
    row = _rows(report, 'Stair R311.7')
    assert len(row) == 1 and row[0].severity == 'WARN'
    assert not _rows(report, 'Stair width')


def test_missing_handrail_is_error():
    # Wren int-r1 O: 4+ risers and no handrail drawn or ordered is an ERROR.
    report = _run([_stair('st_straight', 36, 132)])
    row = _rows(report, 'Handrail R311.7.8')[0]
    assert row.severity == 'ERROR' and row.provided == 'none drawn or in takeoff'


# ── R312 guards ──────────────────────────────────────────────────────────────

def _deck():
    jf = {'type': 'joist_fill', 'id': 'j1', 'x': 0, 'y': 0, 'w': 120, 'h': 144,
          'spacing': 16, 'direction': 'h', 'label': 'deck', 'blocking_rows': 1,
          'beam_size': ''}
    return [jf]


def test_high_deck_without_guard_is_error():
    # R312.1.1: more than 30" above grade with no guard drawn is an ERROR.
    # A post next to the fill uses post + beam + joist + board = 55.5".
    items = _deck() + [{'type': 'post', 'id': 'p1', 'x': 0, 'y': 0}]
    report = _run(items, post_height_ft=3.0, surface_mode='walls')
    row = _rows(report, 'Guard R312.1.1')[0]
    assert row.severity == 'ERROR' and row.provided == 'none drawn'
    assert '36' in row.required and '55.5' in row.required
    assert 'above grade' in row.required


def test_high_deck_with_4in_balusters_is_ok():
    items = _deck() + [{'type': 'post', 'id': 'p1', 'x': 0, 'y': 0}]
    report = _run(items, post_height_ft=3.0, surface_mode='rails_4')
    ht = _rows(report, 'Guard height R312.1.2')[0]
    op = _rows(report, 'Guard openings R312.1.3')[0]
    assert ht.severity == 'OK' and op.severity == 'OK'
    assert '55.5' in ht.required and '36' in ht.required
    assert 'above grade' in ht.required
    assert '55.5' in op.required and 'above grade' in op.required


def test_55in_balusters_fail_4in_sphere():
    items = _deck() + [{'type': 'post', 'id': 'p1', 'x': 0, 'y': 0}]
    report = _run(items, post_height_ft=3.0, surface_mode='rails_55')
    op = _rows(report, 'Guard openings R312.1.3')[0]
    assert op.severity == 'ERROR'
    assert '55.5' in op.required and 'above grade' in op.required


def test_low_deck_needs_no_guard():
    report = _run(_deck(), post_height_ft=0.5, joist_size='2x6', beam_size='2x6')
    row = _rows(report, 'Guard R312.1.1')[0]
    assert row.severity == 'OK' and row.required.startswith('guard where')
    assert 'above grade' in row.required


def test_floor_joist_fill_is_not_a_deck():
    jf = dict(_deck()[0], label='')
    report = _run([jf])
    assert not _rows(report, 'Guard')


# ── R310 egress ──────────────────────────────────────────────────────────────

def _window(x1, y1, x2, y2, h):
    return {'type': 'window', 'id': f'win{x1}{y1}', 'x1': x1, 'y1': y1,
            'x2': x2, 'y2': y2, 'height': h}


def test_bedroom_without_window_is_error():
    report = _run([_room(0, 0, 144, 144, 'Bedroom 1')])
    assert _rows(report, 'Egress R310.1')[0].severity == 'ERROR'


def test_bedroom_small_window_is_error():
    report = _run([_room(0, 0, 144, 144, 'Bedroom 2'), _window(40, 0, 64, 0, 24)])
    assert _rows(report, 'Egress R310.2.1')[0].severity == 'ERROR'


def test_bedroom_big_window_warns_to_verify_net_clear_and_sill():
    report = _run([_room(0, 0, 144, 144, 'Master Bedroom'), _window(40, 0, 76, 0, 48)])
    row = _rows(report, 'Egress R310.2')[0]
    assert row.severity == 'WARN' and 'verify' in row.provided


def test_window_without_height_warns_not_defaulted():
    win = {'type': 'window', 'id': 'wn', 'x1': 40, 'y1': 0, 'x2': 76, 'y2': 0}
    report = _run([_room(0, 0, 144, 144, 'Bedroom 3'), win])
    row = _rows(report, 'Egress R310.2.1')[0]
    assert row.severity == 'WARN' and 'height not in drawing' in row.provided


# 30" x 26" rough opening = 5.4 sf: under 5.7, over 5.0.
_WIN_54 = (40, 0, 70, 0, 26)


def test_grade_floor_bedroom_uses_5_sf():
    # Slab: story-1 floor is at grade, so R310.2.1's 5.0 sf exception applies.
    report = _run([_room(0, 0, 144, 144, 'Bedroom 1'), _window(*_WIN_54)],
                  foundation_type='slab')
    row = _rows(report, 'Egress R310.2')[0]
    assert row.severity == 'WARN', row
    assert '5 sf' in row.required and 'grade floor' in row.required
    assert 'only as a grade-floor opening' in row.provided


def test_raised_first_floor_bedroom_uses_5_7_sf():
    # Posts 3 ft + beam + joist puts the floor > 44" up: not a grade-floor opening.
    report = _run([_room(0, 0, 144, 144, 'Bedroom 1'), _window(*_WIN_54)],
                  foundation_type='posts', post_height_ft=3.0)
    row = _rows(report, 'Egress R310.2.1')[0]
    assert row.severity == 'ERROR' and '5.7 sf' in row.required


def test_second_floor_bedroom_uses_5_7_sf():
    win = dict(_window(*_WIN_54), _story=2)
    report = _run([_room(0, 0, 144, 144, 'Bedroom 2', story=2), win],
                  foundation_type='slab')
    row = _rows(report, 'Egress R310.2.1')[0]
    assert row.severity == 'ERROR' and '5.7 sf' in row.required


def test_basement_bedroom_story_0_is_below_grade_5_sf():
    room = _room(0, 0, 144, 144, 'Bedroom 4')
    room['_story'] = 0            # story 0 must not be coerced to 1
    win = dict(zip(('x1', 'y1', 'x2', 'y2', 'height'), _WIN_54))
    win.update(type='window', id='bw', _story=0)
    report = _run([room, win], foundation_type='concrete_wall')
    row = _rows(report, 'Egress R310.2')[0]
    assert row.severity == 'WARN' and 'below grade' in row.required
    assert irc._story_of(room) == 0


def test_basement_story_0_without_window_is_error_over_200_sf():
    room = _room(0, 0, 240, 240, 'Basement')
    room['_story'] = 0
    report = _run([room], foundation_type='concrete_wall')
    row = _rows(report, 'Basement egress R310.1')
    assert len(row) == 1 and row[0].severity == 'ERROR'
    assert 'below grade' in row[0].required


def test_small_mechanical_basement_only_warns():
    room = _room(0, 0, 120, 120, 'Mech')      # 100 sf, R310.1 exception range
    room['_story'] = 0
    report = _run([room], foundation_type='concrete_wall')
    assert _rows(report, 'Basement egress R310.1')[0].severity == 'WARN'


def _legacy_walls(x, y, w, h):
    # OWNER5: a drawn 6 in exterior wall now frames 2x6 (the wall thickness
    # drives the stud size); the legacy untyped 'exterior' wall keeps the
    # Walls page stud setting these table checks exercise.
    return [dict(wl, wall_type='exterior') for wl in _box_walls(x, y, w, h)]


def test_six_inch_walls_check_as_2x6_like_the_takeoff():
    report = _run(_box_walls(0, 0, 240, 240), stud_size='2x4', stud_spacing=24,
                  num_stories=2)
    row = _rows(report, 'Studs R602.3(5)')[0]
    assert row.provided.startswith('2x6') and row.severity == 'OK'


def test_basement_walls_raise_story_count_and_warn_if_wood():
    walls = _legacy_walls(0, 0, 240, 240)
    base = [dict(w, _story=0, id=w['id'] + 'b') for w in walls]
    report = _run(walls + base, stud_size='2x4', stud_spacing=16, num_stories=2)
    rows = _rows(report, 'Studs R602.3(5)')
    by_loc = {r.location: r for r in rows}
    assert by_loc['bearing walls, story 1'].severity == 'OK'
    assert by_loc['basement walls'].severity == 'WARN'   # 2x4 under two floors
    assert irc._stories(walls + base, EstimatorSettings(num_stories=2)) == 3


def test_bath_is_not_a_bedroom():
    report = _run([_room(0, 0, 96, 96, 'Bedroom bath')])
    assert not _rows(report, 'Egress')


# ── R403.1.6 anchor bolts ────────────────────────────────────────────────────

def test_anchor_bolt_plate_count():
    assert anchor_bolts_for_plate(28) == 6
    assert anchor_bolts_for_plate(40) == 8
    assert anchor_bolts_for_plate(3) == 2
    assert anchor_bolts_for_plate(6) == 2     # ends within 12": 4 ft between
    assert anchor_bolts_for_plate(8) == 2     # 6 ft between end bolts
    assert anchor_bolts_for_plate(8.5) == 3
    assert anchor_bolts_for_plate(14) == 3


def test_anchor_bolts_poured_wall_ok():
    items = [_room(0, 0, 336, 480, 'Living')] + _box_walls(0, 0, 336, 480)
    report = _run(items, foundation_type='concrete_wall')
    row = _rows(report, 'Anchor bolts R403.1.6')
    assert len(row) == 1
    # Strict: 6+8+6+8 = 28 (corners count per plate). QB's takeoff now
    # orders the same per-plate count, so the check is OK.
    assert row[0].required.startswith('>= 28 ')
    assert row[0].severity == 'OK'
    assert 'takeoff 34' in row[0].provided   # OWNER6: bolts per stock piece (16 ft runs)


def _bolt_report(ordered, items=None, **kw):
    from estimator import MaterialReport
    take = MaterialReport()
    take.add('Concrete & Footings', '1/2"×10" anchor bolt (embedded in wall)', ordered, 'each')
    items = items or ([_room(0, 0, 336, 480, 'Living')] + _box_walls(0, 0, 336, 480))
    report = CodeReport()
    irc.run_irc_checks(report, items,
                       EstimatorSettings(foundation_type='concrete_wall', **kw),
                       KY_DEFAULTS.copy(), takeoff=take)
    return _rows(report, 'Anchor bolts R403.1.6')[0]


def test_bolts_strict_count_ok_warn_error_boundaries():
    # 28 strict, 24 once-per-corner, 4 shared corners.
    assert _bolt_report(28).severity == 'OK'
    assert _bolt_report(30).severity == 'OK'
    assert _bolt_report(27).severity == 'WARN'
    assert _bolt_report(24).severity == 'WARN'      # short by exactly the corners
    assert _bolt_report(23).severity == 'ERROR'     # short beyond the corners
    assert _bolt_report(10).severity == 'ERROR'


def test_bolts_corners_counted_per_plate_not_shared():
    strict, once, lf, basis = irc._required_bolts(_box_walls(0, 0, 336, 480))
    assert (strict, once) == (28, 24)
    assert strict - once == 4                       # four corners


def test_split_wall_counts_as_one_plate():
    whole = irc._required_bolts(_box_walls(0, 0, 336, 480))
    split = [_wall(0, 0, 168, 0), _wall(168, 0, 336, 0)] + _box_walls(0, 0, 336, 480)[1:]
    assert irc._required_bolts(split) == whole
    assert whole[:2] == (28, 24)


def test_notched_outline_needs_more_bolts_than_its_box():
    # U-shaped plan: the 9 ft notch adds 18 lf the bounding box does not see.
    walls = [_wall(0, 0, 360, 0), _wall(360, 0, 360, 108), _wall(360, 108, 1032, 108),
             _wall(1032, 108, 1032, 0), _wall(1032, 0, 1392, 0), _wall(1392, 0, 1392, 600),
             _wall(1392, 600, 0, 600), _wall(0, 600, 0, 0)]
    strict, once, lf, basis = irc._required_bolts(walls)
    assert basis == 'exterior walls' and round(lf) == 350
    assert once == 58 and strict == 58 + 8          # eight corners


def test_anchor_bolts_short_takeoff_is_error():
    from estimator import MaterialReport
    take = MaterialReport()
    take.add('Concrete & Footings', '1/2"×10" anchor bolt (embedded in wall)', 10, 'each')
    items = [_room(0, 0, 336, 480, 'Living')] + _box_walls(0, 0, 336, 480)
    report = CodeReport()
    irc.run_irc_checks(report, items, EstimatorSettings(foundation_type='concrete_wall'),
                       KY_DEFAULTS.copy(), takeoff=take)
    assert _rows(report, 'Anchor bolts R403.1.6')[0].severity == 'ERROR'


def test_post_foundation_has_no_anchor_bolt_row():
    report = _run([_room(0, 0, 240, 240)] + _box_walls(0, 0, 240, 240), foundation_type='posts')
    assert not _rows(report, 'Anchor bolts')


# ── R602.3 studs, fireblocking ───────────────────────────────────────────────

def test_2x4_at_24_under_a_floor_is_error():
    items = _legacy_walls(0, 0, 240, 240)
    report = _run(items, stud_size='2x4', stud_spacing=24, num_stories=2)
    assert _rows(report, 'Studs R602.3(5)')[0].severity == 'ERROR'


def test_2x4_at_16_two_story_ok_and_2x6_at_24_ok():
    items = _box_walls(0, 0, 240, 240)
    assert _rows(_run(items, stud_size='2x4', stud_spacing=16, num_stories=2),
                 'Studs R602.3(5)')[0].severity == 'OK'
    assert _rows(_run(items, stud_size='2x6', stud_spacing=24, num_stories=2),
                 'Studs R602.3(5)')[0].severity == 'OK'


def test_tall_walls_warn_height_and_warn_fireblocking():
    items = _box_walls(0, 0, 240, 240)
    for size in ('2x4', '2x6'):
        report = _run(items, ceiling_ht_ft=12.0, stud_size=size)
        # R602.3.1 / Table R602.3(6) can allow it: WARN, never a false ERROR.
        assert _rows(report, 'Stud height R602.3(5)')[0].severity == 'WARN'
        fb = _rows(report, 'Fireblocking R602.8')[0]
        assert fb.severity == 'WARN'                 # fireblocking is not modeled
        assert 'R302.11' in fb.check and '12 ft' in fb.check


def test_normal_walls_fireblocking_ok():
    report = _run(_box_walls(0, 0, 240, 240), ceiling_ht_ft=8.0)
    assert _rows(report, 'Fireblocking R602.8')[0].severity == 'OK'


def test_rail_mode_has_no_stud_rows():
    report = _run(_box_walls(0, 0, 240, 240), surface_mode='rails')
    assert not _rows(report, 'Stud')


# ── R802.11 uplift, R802.10 trusses ──────────────────────────────────────────

_HOUSE = [_room(0, 0, 336, 480, 'Living')]


def test_truss_roof_ties_counted_and_capacity_row_follows():
    # The count row is verified (OK). Capacity vs Table R802.11 is its own row,
    # WARN here because the project carries no design wind speed or exposure.
    report = _run(_HOUSE, include_roof=True, roof_framing='truss', truss_type='hip')
    row = _rows(report, 'Roof uplift R802.11.1')
    assert len(row) == 1 and row[0].severity == 'OK'
    assert 'Roof uplift capacity row' in row[0].check
    cap = _rows(report, 'Roof uplift capacity R802.11')
    assert len(cap) == 1 and cap[0].severity == 'WARN'
    assert '(assumed)' in cap[0].required


def test_truss_roof_with_no_truss_lines_warns():
    from estimator import MaterialReport
    report = CodeReport()
    irc.run_irc_checks(report, _HOUSE, EstimatorSettings(include_roof=True, roof_framing='truss'),
                       KY_DEFAULTS.copy(), takeoff=MaterialReport())
    row = _rows(report, 'Roof uplift R802.11.1')
    assert len(row) == 1 and row[0].severity == 'WARN' and 'no truss lines' in row[0].provided


def test_takeoff_failure_is_logged_and_reported(monkeypatch, caplog):
    import estimator

    def boom(self, items, settings):
        raise RuntimeError('takeoff exploded')
    monkeypatch.setattr(estimator.MaterialEstimator, 'run', boom)
    items = [_room(0, 0, 336, 480, 'Living')] + _box_walls(0, 0, 336, 480)
    with caplog.at_level('ERROR'):
        report = _run(items, foundation_type='concrete_wall', include_roof=True,
                      roof_framing='truss')
    assert any(r.exc_info for r in caplog.records), 'traceback was not logged'
    for prefix in ('Anchor bolts R403.1.6', 'Roof uplift R802.11.1'):
        row = _rows(report, prefix)[0]
        assert row.severity == 'WARN' and 'takeoff exploded' in row.provided


def test_hook_failure_is_logged_with_traceback(monkeypatch, caplog):
    def boom(*a, **k):
        raise ValueError('irc exploded')
    monkeypatch.setattr(irc, 'run_irc_checks', boom)
    with caplog.at_level('ERROR'):
        report = _run(_deck())
    assert any(r.exc_info for r in caplog.records), 'traceback was not logged'
    row = _rows(report, 'IRC checks')[0]
    assert row.severity == 'WARN' and 'irc exploded' in row.provided
    assert _rows(report, 'Joist Fill')           # the older rows still ran


def test_stick_roof_without_ties_warns():
    report = _run(_HOUSE, include_roof=True, roof_framing='stick')
    assert _rows(report, 'Roof uplift R802.11.1')[0].severity == 'WARN'


def test_no_roof_no_uplift_row():
    report = _run(_HOUSE, include_roof=False)
    assert not _rows(report, 'Roof uplift')


def _roof_takeoff(*rows):
    from estimator import MaterialReport
    take = MaterialReport()
    for desc, qty, unit, notes in rows:
        take.add('Roof Framing', desc, qty, unit, notes)
    return take


def _uplift(items, takeoff, ky=None, **kw):
    report = CodeReport()
    irc.run_irc_checks(report, items, EstimatorSettings(include_roof=True, **kw),
                       ky if ky is not None else KY_DEFAULTS.copy(), takeoff=takeoff)
    return _rows(report, 'Roof uplift R802.11.1')


def test_bought_trusses_ties_sufficient_count_is_ok():
    # 19 common + 2 gable-end = 21; 42 ties meet the 2-per-truss count.
    take = _roof_takeoff(
        ("28' Fink (common W) roof truss (6/12, 2x4 chords)", 19, 'each', ''),
        ("28' gable-end truss (6/12, 2x4 vertical web)", 2, 'each', ''),
        ('Hurricane tie / truss clip (Simpson H2.5A)', 42, 'each', '2 per truss'),
    )
    row = _uplift(_HOUSE, take, roof_framing='truss', truss_source='bought')[0]
    assert row.severity == 'OK'
    assert row.required.startswith('>= 42 ')
    assert row.provided == 'takeoff 42 ties for 21 trusses'
    assert 'site-built' not in row.provided and 'spacing' not in row.provided


def test_bought_trusses_ties_short_is_error():
    take = _roof_takeoff(
        ("28' Fink (common W) roof truss (6/12, 2x4 chords)", 19, 'each', ''),
        ("28' gable-end truss (6/12, 2x4 vertical web)", 2, 'each', ''),
        ('Hurricane tie / truss clip (Simpson H2.5A)', 40, 'each', ''),
    )
    row = _uplift(_HOUSE, take, roof_framing='truss', truss_source='bought')[0]
    assert row.severity == 'ERROR'
    assert row.required.startswith('>= 42 ')
    assert row.provided == 'takeoff 40 ties for 21 trusses'


def test_site_built_trusses_ties_sufficient_from_chord_notes():
    # qb-r5 drops the 'roof truss' unit lines. Count comes from chord notes.
    # Web lumber says 19 (commons only) and must not be used.
    times = '×'
    take = _roof_takeoff(
        ('Truss top-chord lumber (2x4) — board feet', 200, 'bd ft',
         f"2 {times} 16'4\" {times} 21 trusses (incl. 18\" overhang tails)"),
        ('Truss bottom-chord lumber (2x4) — board feet', 150, 'bd ft',
         f"28'0\" {times} 21 trusses"),
        ('Truss web lumber (2x4) — board feet', 80, 'bd ft',
         f'Fink web allowance ~45% of chord run {times} 19 trusses'),
        ('1/2" plywood gusset plates (site-built trusses)', 10, 'sheets',
         '~8 joints × 2 faces per truss'),
        ('Hurricane tie / truss clip (Simpson H2.5A)', 42, 'each', '2 per truss'),
    )
    row = _uplift(_HOUSE, take, roof_framing='truss', truss_source='site_built')[0]
    assert row.severity == 'OK'
    assert row.required.startswith('>= 42 ')
    assert row.provided == 'takeoff 42 ties for 21 trusses (site-built chord notes)'


def test_site_built_trusses_ties_short_is_error():
    times = '×'
    take = _roof_takeoff(
        ('Truss bottom-chord lumber (2x4) — board feet', 150, 'bd ft',
         f"28'0\" {times} 21 trusses"),
        ('Hurricane tie / truss clip (Simpson H2.5A)', 20, 'each', ''),
    )
    row = _uplift(_HOUSE, take, roof_framing='truss', truss_source='site_built')[0]
    assert row.severity == 'ERROR'
    assert row.required.startswith('>= 42 ')
    assert row.provided == 'takeoff 20 ties for 21 trusses (site-built chord notes)'


def test_site_built_trusses_fallback_roof_length_when_no_notes():
    # No chord notes and no unit lines: 28x40 plan @ 24" o.c. is 21 trusses.
    take = _roof_takeoff(
        ('1/2" plywood gusset plates (site-built trusses)', 10, 'sheets',
         '~8 joints × 2 faces per truss'),
        ('Hurricane tie / truss clip (Simpson H2.5A)', 42, 'each', '2 per truss'),
    )
    row = _uplift(_HOUSE, take, roof_framing='truss', truss_source='site_built',
                  truss_spacing_in=24)[0]
    assert row.severity == 'OK'
    assert row.required.startswith('>= 42 ')
    assert row.provided == 'takeoff 42 ties for 21 trusses (roof length / spacing + 1)'


def test_site_built_trusses_fallback_short_ties_is_error():
    take = _roof_takeoff(
        ('Hurricane tie / truss clip (Simpson H2.5A)', 10, 'each', ''),
    )
    row = _uplift(_HOUSE, take, roof_framing='truss', truss_source='site_built',
                  truss_spacing_in=24)[0]
    assert row.severity == 'ERROR'
    assert row.required.startswith('>= 42 ')
    assert '10 ties for 21 trusses' in row.provided
    assert 'roof length / spacing + 1' in row.provided


# ── Wren FAIL 8: Trusses + Hip must not flag a 2x12 rafter ───────────────────

def _wide_plan():
    # 52 ft wide: a 26 ft rafter run is past Table R802.4.1 at 24" o.c.
    return [_room(0, 0, 52 * 12, 40 * 12, 'House')]


def test_trusses_hip_no_rafter_error():
    report = _run(_wide_plan(), include_roof=True, roof_framing='truss',
                  truss_type='hip', truss_spacing_in=24, rafter_spacing=24)
    rafter_size = [i for i in report.issues if i.element == 'Rafter'
                   and i.check.startswith('Rafter size')]
    assert rafter_size == []
    assert not [i for i in report.issues if i.element == 'Rafter' and i.severity == 'ERROR']
    truss = _rows(report, 'Roof trusses R802.10.1')
    assert len(truss) == 1 and truss[0].severity == 'OK'
    assert 'Hip' in truss[0].provided


def test_stick_roof_still_flags_rafter_past_table():
    # 52 x 52 ft: no short way across, a 26 ft run is past Table R802.4.1.
    # (A 52 x 40 room spans the 40 ft way since int-r1 P.)
    plan = [_room(0, 0, 52 * 12, 52 * 12, 'House')]
    report = _run(plan, include_roof=True, roof_framing='stick', rafter_spacing=24)
    size = [i for i in report.issues if i.element == 'Rafter'
            and i.check.startswith('Rafter size')]
    assert size and size[0].severity == 'ERROR'
    assert not _rows(report, 'Roof trusses')


# ── the hook never breaks the older rows ─────────────────────────────────────

def test_hook_keeps_existing_rows_and_survives_bad_items():
    items = _deck() + [{'type': 'fixture', 'fixture_type': 'st_straight'},
                       {'type': 'room', 'label': 'Bedroom'}]
    report = _run(items)
    assert _rows(report, 'Joist Fill')
    assert _rows(report, 'Blocking')
    assert not _rows(report, 'IRC checks')   # the engine ran without error


# ── Wren int-r1 K: egress openings count only on the bedroom's floor ────────

def test_upstairs_bedroom_gets_no_credit_for_first_floor_window():
    # Untagged window = 1st floor; the bedroom above it has no egress.
    report = _run([_room(0, 0, 144, 144, 'Bedroom 3', story=2),
                   _window(40, 0, 88, 0, 48)])
    row = _rows(report, 'Egress R310.1')[0]
    assert row.severity == 'ERROR' and row.location == 'Bedroom 3'


def test_upstairs_bedroom_gets_no_credit_for_first_floor_door():
    door = {'type': 'door', 'id': 'd1', 'x': 72, 'y': 0, 'width': 32, 'height': 80}
    report = _run([_room(0, 0, 144, 144, 'Bedroom 3', story=2), door])
    row = _rows(report, 'Egress R310.1')[0]
    assert row.severity == 'ERROR' and 'a door is drawn' not in row.provided


def test_upstairs_bedroom_counts_its_own_story_window():
    win = dict(_window(40, 0, 88, 0, 48), _story=2)
    report = _run([_room(0, 0, 144, 144, 'Bedroom 3', story=2), win])
    assert not _rows(report, 'Egress R310.1')
    assert _rows(report, 'Egress R310.2')


def test_first_floor_door_still_counts_for_first_floor_bedroom():
    door = {'type': 'door', 'id': 'd1', 'x': 72, 'y': 0, 'width': 32, 'height': 80}
    report = _run([_room(0, 0, 144, 144, 'Bedroom 1'), door])
    assert _rows(report, 'Egress R310.1')[0].severity == 'WARN'


# ── Wren int-r1 L: IRC 2021 Table R507.3.1 footings ─────────────────────────

from code_tables import deck_footing_dia_in


def test_r507_3_1_table_values_40psf_1500():
    assert deck_footing_dia_in(5) == 8
    assert deck_footing_dia_in(20) == 12
    assert deck_footing_dia_in(40) == 16
    assert deck_footing_dia_in(80) == 22
    assert deck_footing_dia_in(160) == 31
    assert deck_footing_dia_in(48) == pytest.approx(17.2)   # interpolated


def test_r507_3_1_no_extrapolation_and_columns():
    assert deck_footing_dia_in(161) is None            # past the table
    assert deck_footing_dia_in(40, load_psf=80) is None
    assert deck_footing_dia_in(40, soil_psf=1200) is None
    assert deck_footing_dia_in(40, load_psf=45) == 17      # 50 psf column
    assert deck_footing_dia_in(40, soil_psf=2500) == 14    # 2000 psf column
    assert deck_footing_dia_in(160, 70, 3000) == 28


def _deck_posts(dx=144, dy=192, x0=-168, y0=336):
    return [{'type': 'post', 'id': f'p{i}', 'x': x0 + ox, 'y': y0 + oy, 'size': 3.5}
            for i, (ox, oy) in enumerate(((0, 0), (dx, 0), (0, dy), (dx, dy)))]


def test_footing_trib_from_drawn_posts():
    # 12 x 16 ft post grid at the deck corners: each corner post carries 6 x 8 = 48 sf.
    items = _deck_posts() + [_room(-168, 336, 144, 192, 'Rear Deck')]
    report = _run(items, footing_dia_in=12, footing_depth_in=30)
    dia = [i for i in _rows(report, 'Footing') if 'R507.3.1' in i.check
           and i.location.startswith('post')]
    assert len(dia) == 4
    for row in dia:
        # OWNER5 (GC-17 P1-D3): the row reads the footing the takeoff buys
        # for this deck (sized up from the 12 in setting), so it passes.
        assert row.severity == 'OK'
        assert row.provided == '18"'
        # F-3: required is the even-inch size the takeoff orders (table 17.2 -> 18).
        assert row.required == '18"' and '48 sq ft' in row.check
        assert 'from drawn posts' in row.check


def test_footing_from_drawn_posts_ok_when_big_enough():
    items = _deck_posts() + [_room(-168, 336, 144, 192, 'Rear Deck')]
    report = _run(items, footing_dia_in=18, footing_depth_in=30)
    dia = [i for i in _rows(report, 'Footing') if 'R507.3.1' in i.check]
    assert dia and all(i.severity == 'OK' for i in dia)


def test_footing_trib_includes_overhang_to_deck_edge():
    # Posts 2 ft in from the deck edge on x: 6 + 2 = 8 ft by 8 ft = 64 sf.
    items = _deck_posts(x0=0, y0=24, dx=144, dy=192) + [
        {'type': 'joist_fill', 'id': 'jf', 'x': -24, 'y': 24, 'w': 192, 'h': 192,
         'spacing': 16, 'direction': 'h', 'label': '', 'blocking_rows': 1,
         'beam_size': ''}]
    trib = irc.post_tributary_ft2([d for d in items if d['type'] == 'post'], items)
    assert trib == [pytest.approx(64.0)] * 4


def test_lone_post_falls_back_to_settings_spacing():
    items = [{'type': 'post', 'id': 'p', 'x': 0, 'y': 0}]
    report = _run(items, post_spacing_x_ft=8.0, post_spacing_y_ft=6.0,
                  footing_dia_in=24, footing_depth_in=30)
    row = [i for i in _rows(report, 'Footing') if 'R507.3.1' in i.check][0]
    assert 'settings post spacing' in row.check and '48 sq ft' in row.check


def test_footing_past_160_sf_warns_engineered():
    items = [{'type': 'post', 'trib_area_ft2': 170, 'footing_dia_in': 40,
              'footing_depth_in': 42}]
    report = _run(items)
    row = [i for i in _rows(report, 'Footing') if 'exceeds' in i.check][0]
    assert row.severity == 'WARN' and '160' in row.check


def test_footing_uses_snow_when_above_live():
    ky = dict(KY_DEFAULTS, ground_snow_psf=60)
    items = [{'type': 'post', 'trib_area_ft2': 40, 'footing_dia_in': 16,
              'footing_depth_in': 42}]
    report = CodeChecker().run(items, EstimatorSettings(), ky)
    row = [i for i in _rows(report, 'Footing') if 'R507.3.1' in i.check][0]
    # F-3: table 19 in orders as a 20 in tube; 16 in provided is still short.
    assert row.required == '20"' and row.severity == 'ERROR' and '60 psf' in row.check


# ── Wren int-r1 M: guards for raised decks and porches (R312.1.1) ───────────

def test_labelled_deck_room_with_posts_needs_guard_error():
    # Test-house shape: rooms only, 4 posts at the corners, 55.5" deck.
    items = _deck_posts() + [_room(-168, 336, 144, 192, 'Rear Deck')]
    report = _run(items, post_height_ft=3.0, surface_mode='walls')
    rows = _rows(report, 'Guard R312.1.1')
    assert len(rows) == 1
    row = rows[0]
    assert row.location == 'Rear Deck' and row.severity == 'ERROR'
    assert row.provided == 'none drawn'
    assert '36' in row.required and '55.5' in row.required
    assert 'above grade' in row.required


def test_deck_room_and_its_joist_fill_are_one_deck():
    jf = {'type': 'joist_fill', 'id': 'jf', 'x': -168, 'y': 360, 'w': 120, 'h': 144,
          'spacing': 16, 'direction': 'h', 'label': '', 'blocking_rows': 0,
          'beam_size': ''}
    items = _deck_posts() + [_room(-168, 336, 144, 192, 'Rear Deck'), jf]
    report = _run(items, post_height_ft=3.0)
    assert len(_rows(report, 'Guard R312.1.1')) == 1


def test_grade_porch_on_slab_needs_no_guard():
    report = _run([_room(0, 0, 180, 120, 'Front Porch')], foundation_type='slab')
    row = _rows(report, 'Guard R312.1.1')[0]
    assert row.severity == 'OK' and row.provided == 'not required'


def test_guard_symbol_still_warns_height_unverified():
    items = _deck_posts() + [_room(-168, 336, 144, 192, 'Rear Deck'),
                             {'type': 'fixture', 'id': 'g', 'fixture_type': 'st_guardrail',
                              'x': -168, 'y': 520, 'w': 144, 'h': 4}]
    report = _run(items, post_height_ft=3.0)
    row = _rows(report, 'Guard R312.1.1')[0]
    assert row.severity == 'WARN' and 'symbol drawn' in row.provided
    assert '36' in row.required and '55.5' in row.required
    assert 'above grade' in row.required


# ── Wren int-r1 P: rafter runs from real roofs, not the plan outline ────────

def _roof(x, y, w, h, **kw):
    d = {'type': 'roof', 'id': f'rf{x}{y}', 'x': x, 'y': y, 'w': w, 'h': h,
         'label': '', 'pitch': 6}
    d.update(kw)
    return d


def test_stick_rafter_uses_drawn_roof_runs():
    # Test house: 52 ft outline, but the roofs are 27 ft and 22 ft wide.
    items = [_room(-180, -144, 336, 480, 'Main'), _room(156, -144, 288, 288, 'Garage'),
             _roof(-168, -132, 324, 456), _roof(168, -132, 264, 276)]
    report = _run(items, include_roof=True, roof_framing='stick', rafter_spacing=24)
    size = [i for i in report.issues if i.element == 'Rafter'
            and i.check.startswith('Rafter size')]
    assert len(size) == 2
    assert '13.5 ft run' in size[0].check and '11.0 ft run' in size[1].check
    assert all('2024 IRC R802.4' in i.check for i in size)
    assert not [i for i in size if i.required == '2x12+']
    # Owner (2026-11-29): size up to 2x8 when Table R802.4.1(1) requires it.
    # 13.5 ft @ 24" requires 2x8, so the takeoff lists 2x8. The 11.0 ft run
    # is scored against that governing takeoff size (oversize is OK).
    assert all('takeoff' in i.provided and '2x12+' not in i.provided for i in size)
    assert size[0].required == '2x8' and size[1].required == '2x6'
    assert size[0].provided == '2x8 (takeoff)' and size[0].severity == 'OK'
    assert size[1].provided.startswith('2x8 (takeoff') and size[1].severity == 'OK'


def test_rafter_run_follows_ridge_axis_and_offset():
    runs = irc.rafter_runs([_roof(0, 0, 240, 360, ridge='x')])
    assert runs[0][1] == pytest.approx(15.0)       # 30 ft span / 2
    runs = irc.rafter_runs([_roof(0, 0, 240, 360, ridge_at=0.25)])
    assert runs[0][1] == pytest.approx(15.0)       # 20 ft x 0.75


def test_rafter_without_roof_uses_room_spans_not_envelope():
    items = [_room(0, 0, 28 * 12, 40 * 12, 'Main'), _room(28 * 12, 0, 24 * 12, 24 * 12, 'Garage'),
             _room(0, 40 * 12, 11 * 12, 16 * 12, 'Rear Deck')]
    runs = irc.rafter_runs(items)
    assert [r[0] for r in runs] == ['Main', 'Garage']
    assert runs[0][1] == pytest.approx(14.0) and 'no roof drawn' in runs[0][2]


# ── Wren int-r1 Q: overhang row names the member actually used ──────────────

def test_overhang_row_says_truss_when_trussed():
    items = [_room(0, 0, 336, 480, 'Main')]
    report = _run(items, include_roof=True, roof_framing='truss', truss_type='fink')
    over = [i for i in report.issues if 'overhang' in i.check.lower()]
    assert over and all(i.element == 'Truss' for i in over)


def test_overhang_row_says_rafter_when_stick():
    items = [_room(0, 0, 336, 480, 'Main')]
    report = _run(items, include_roof=True, roof_framing='stick')
    over = [i for i in report.issues if 'overhang' in i.check.lower()]
    assert over and all(i.element == 'Rafter' for i in over)


# ?? Wren int-r1 N: R502.7.1 blocking severity and auto-draw ?????????????????

def _blocking_bay(span_in=120, size='2x10', rows=0):
    return {'type': 'joist_fill', 'id': 'j1', 'x': 0, 'y': 0,
            'w': span_in, 'h': 200, 'spacing': 16, 'direction': 'h',
            'label': '', 'blocking_rows': rows, 'beam_size': '',
            'joist_size': size}


def test_blocking_2x12_or_shallower_is_warn_auto_fix():
    from code_tables import joist_deeper_than_2x12
    assert not joist_deeper_than_2x12('2x12')
    for size in ('2x8', '2x10', '2x12'):
        row = _rows(_run([_blocking_bay(size=size)]), 'Blocking')[0]
        assert row.severity == 'WARN' and row.auto_fixable is True, (size, row)
        assert 'R502.7.1' in row.check


def test_blocking_deeper_than_2x12_is_error_auto_fix():
    from code_tables import joist_deeper_than_2x12
    assert joist_deeper_than_2x12('2x14')
    row = _rows(_run([_blocking_bay(size='2x14')]), 'Blocking')[0]
    assert row.severity == 'ERROR' and row.auto_fixable is True
    assert 'R502.7.1' in row.check


def test_auto_draw_picks_up_auto_fix_warn_blocking():
    """AutoDrawEngine selects WARN Blocking rows that carry auto_fixable / auto_fix.

    A live CADCanvas is not constructed here: QGraphicsScene access-violates
    under pytest on this Windows/PySide6/3.14 stack. Smoke s19/s23 (unchanged)
    drive the real canvas with 2x10 bays, which are now WARN + auto_fixable.
    """
    from auto_draw import AutoDrawEngine

    class _Iss:
        def __init__(self, element="Blocking", severity="WARN",
                     auto_fixable=False, auto_fix=False):
            self.element = element
            self.severity = severity
            self.auto_fixable = auto_fixable
            self.auto_fix = auto_fix

    class _Rep:
        def __init__(self, issues):
            self.issues = issues

    class _Scene:
        def items(self):
            return []

    class _Canvas:
        def scene(self):
            return _Scene()
        _undo_stack = None

    eng = AutoDrawEngine()
    seen = []
    eng._draw_blocking = lambda *a, **k: seen.append(a[2]) or []
    eng._draw_beam = lambda *a, **k: seen.append("beam") or []
    canvas = _Canvas()

    n = eng.run(canvas, _Rep([_Iss(auto_fixable=True)]), EstimatorSettings())
    assert n == 0 and len(seen) == 1
    assert seen[0].severity == "WARN" and seen[0].auto_fixable

    seen.clear()
    n = eng.run(canvas, _Rep([_Iss(severity="ERROR", auto_fixable=True)]),
                EstimatorSettings())
    assert len(seen) == 1 and seen[0].severity == "ERROR"

    seen.clear()
    n = eng.run(canvas, _Rep([_Iss(severity="WARN", auto_fixable=False)]),
                EstimatorSettings())
    assert seen == [] and n == 0

    seen.clear()
    n = eng.run(canvas, _Rep([_Iss(auto_fixable=False, auto_fix=True)]),
                EstimatorSettings())
    assert len(seen) == 1 and seen[0].auto_fix is True

# ?? R403.1.6 fallback uses the takeoff outline, not the room bounding box ??

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TEST_HOUSE = os.path.join(_ROOT, 'test_data', 'wren-test-house-20261127.acad')
_KYLE2 = os.path.join(_ROOT, 'kyle2.acad')


def _load_acad(path):
    import json
    return json.load(open(path, encoding='utf-8'))['items']


def test_room_outline_excludes_porch_and_deck_uses_union():
    # Same shape as the Wren test house, rooms only: Main 28x40 + Garage 24x24
    # share a 24 ft wall (184 lf, 6 plates -> 38 bolts). Porch and deck must
    # not inflate that to the 52x66 bounding box (236 lf, 44 bolts).
    items = [_room(-180, -144, 336, 480, 'Main'),
             _room(156, -144, 288, 288, 'Garage'),
             _room(-168, -264, 180, 120, 'Front Porch'),
             _room(-168, 336, 132, 192, 'Rear Deck'),
             _room(-168, 144, 156, 192, 'Bedroom 1', story=2)]
    strict, once, lf, basis = irc._required_bolts(items)
    assert basis == 'enclosed room outline'
    assert round(lf) == 184
    assert strict == 38
    assert once == 32          # 6 plates, 6 shared corners


def test_test_house_bolts_agree_with_takeoff_38_ok():
    assert os.path.isfile(_TEST_HOUSE), _TEST_HOUSE
    items = _load_acad(_TEST_HOUSE)
    report = _run(items, foundation_type='concrete_wall')
    row = _rows(report, 'Anchor bolts R403.1.6')[0]
    assert row.severity == 'OK'
    assert row.required.startswith('>= 38 ')
    assert 'takeoff 47' in row.provided   # OWNER6: bolts per stock piece
    assert '184 lf' in row.check


def test_kyle2_bolts_agree_with_takeoff_66_ok():
    assert os.path.isfile(_KYLE2), _KYLE2
    items = _load_acad(_KYLE2)
    report = _run(items, foundation_type='concrete_wall')
    row = _rows(report, 'Anchor bolts R403.1.6')[0]
    assert row.severity == 'OK'
    assert row.required.startswith('>= 66 ')
    assert 'takeoff 92' in row.provided   # OWNER6: bolts per stock piece
    assert '350 lf' in row.check


def test_rafter_size_from_takeoff_lines_ignores_collar_and_ridge():
    from estimator import MaterialReport
    take = MaterialReport()
    take.add('Roof Framing', "2x12 rafter x 20'", 12, 'pcs')
    take.add('Roof Framing', "2x12 ridge board x 16'", 2, 'pcs')
    take.add('Roof Framing', "2x4 collar tie x 10'", 4, 'pcs')
    assert irc.rafter_size_from_takeoff_lines(take.lines) == '2x12'
    assert irc.rafter_size_from_takeoff_lines([]) is None


def test_rafter_undersized_takeoff_is_error(monkeypatch):
    monkeypatch.setattr(irc, 'takeoff_rafter_size', lambda items, settings: '2x6')
    items = [_room(0, 0, 52 * 12, 52 * 12, 'House')]   # 26 ft run, needs 2x12+
    report = _run(items, include_roof=True, roof_framing='stick', rafter_spacing=24)
    size = [i for i in report.issues if i.element == 'Rafter'
            and i.check.startswith('Rafter size')]
    assert size and size[0].severity == 'ERROR'
    assert '2x6 (takeoff)' in size[0].provided


def test_rafter_missing_takeoff_warns_unless_past_table(monkeypatch):
    monkeypatch.setattr(irc, 'takeoff_rafter_size', lambda items, settings: None)
    short = [_room(0, 0, 20 * 12, 24 * 12, 'House'),
             _roof(0, 0, 20 * 12, 24 * 12)]
    report = _run(short, include_roof=True, roof_framing='stick', rafter_spacing=24)
    size = [i for i in report.issues if i.element == 'Rafter'
            and i.check.startswith('Rafter size')]
    assert size and size[0].provided == 'not in takeoff'
    assert size[0].severity == 'WARN'


def test_rafter_oversize_takeoff_is_ok_with_note(monkeypatch):
    # CodeReport has no INFO severity; an over-order is OK with a note.
    monkeypatch.setattr(irc, 'takeoff_rafter_size', lambda items, settings: '2x12')
    items = [_room(0, 0, 20 * 12, 24 * 12, 'Main'), _roof(0, 0, 20 * 12, 24 * 12)]
    report = _run(items, include_roof=True, roof_framing='stick', rafter_spacing=24)
    size = [i for i in report.issues if i.element == 'Rafter'
            and i.check.startswith('Rafter size')]
    assert size and size[0].severity == 'OK'
    assert size[0].provided.startswith('2x12')
    assert 'larger than required' in size[0].provided
    assert 'takeoff' in size[0].provided


def test_rafter_spans_match_irc_2021_table_r802_4_1_1():
    """2021 IRC Table R802.4.1(1), Southern Pine #2, 20 psf roof live / 10 psf
    dead, ceiling not attached, L/Δ=180. Values are ft-in converted to
    decimal feet, rounded down to 0.01 ft. There is no 20 psf ground-snow
    rafter table; snow tables start at 30 psf (R802.4.1(3))."""
    import inspect
    from code_tables import RAFTER_SPANS, min_rafter
    src = inspect.getsource(inspect.getmodule(min_rafter))
    # The label must name the live-load table, not ground snow.
    assert "R802.4.1(1)" in src
    assert "roof live load 20 psf" in src
    # The table title must not call these values a 20 psf ground-snow table.
    label = src[src.index("Rafter spans"):src.index("RAFTER_SPANS")]
    title = next(ln for ln in label.splitlines() if "Southern Pine" in ln)
    assert "ground snow" not in title
    assert "There is no 20 psf ground-snow rafter table" in label

    def ft_in(feet, inches):
        return int((feet + inches / 12.0) * 100) / 100.0  # round down 0.01 ft

    want = {
        "2x4":  {12: ft_in(10, 4), 16: ft_in(9, 0),  19: ft_in(8, 2),  24: ft_in(7, 4)},
        "2x6":  {12: ft_in(15, 7), 16: ft_in(13, 6), 19: ft_in(12, 3), 24: ft_in(11, 0)},
        "2x8":  {12: ft_in(19, 8), 16: ft_in(17, 1), 19: ft_in(15, 7), 24: ft_in(13, 11)},
        "2x10": {12: ft_in(23, 5), 16: ft_in(20, 3), 19: ft_in(18, 6), 24: ft_in(16, 6)},
        "2x12": {12: 26.00,        16: ft_in(23, 10),19: ft_in(21, 9), 24: ft_in(19, 6)},
    }
    for size, cols in want.items():
        for sp, span in cols.items():
            assert RAFTER_SPANS[size][sp] == span, (size, sp, RAFTER_SPANS[size][sp], span)
    assert min_rafter(11.0, 24) == "2x6"
    assert min_rafter(13.5, 24) == "2x8"
    assert min_rafter(19.51, 24) == "2x12+"

# ?? R802.11 capacity vs demand (2021 IRC Table R802.11, Simpson H2.5A) ???????

_WIND_115_B = dict(KY_DEFAULTS, wind_speed_mph=115, wind_exposure='B')
_NAILS = ('Teco / connector nails 1-1/2" (per lb)', 7, 'lbs', '~8 nails per connector')
_H25A = ('Hurricane tie / truss clip (Simpson H2.5A)', 42, 'each', '2 per truss')


def _cap_takeoff(tie=_H25A, nails=_NAILS, count=21):
    """A bought-truss takeoff for the 28 x 40 ft _HOUSE: 21 trusses at 24 in."""
    rows = [("28' Fink (common W) roof truss (4/12, 2x4 chords)", 19, 'each', ''),
            ("28' gable-end truss (4/12, 2x4 vertical web)", 2, 'each', '')]
    if tie is not None:
        rows.append((tie[0], count * 2, tie[2], tie[3]))
    if nails is not None:
        rows.append(nails)
    return _roof_takeoff(*rows)


def _cap(items, take, ky=None, **kw):
    report = CodeReport()
    irc.run_irc_checks(report, items, EstimatorSettings(include_roof=True, **kw),
                       ky if ky is not None else KY_DEFAULTS.copy(), takeoff=take)
    return _rows(report, 'Roof uplift capacity R802.11')


def test_table_r802_11_matches_published_2021_irc_values():
    # Independent cells read from 2021 IRC Table R802.11 (UpCodes) and checked
    # against the ICC 2021 IRC Essentials slide and two published readings.
    from code_tables import UPLIFT_TABLE
    B, C = UPLIFT_TABLE['B'], UPLIFT_TABLE['C']
    # (exposure, spacing, span) -> (110<5,110>=5,115<5,115>=5,120<5,120>=5,130<5,130>=5,140<5,140>=5)
    assert B[24][28] == (158, 138, 198, 176, 242, 218, 334, 306, 432, 400)
    assert B[24][32][2:4] == (218, 194) and B[24][36][2:4] == (240, 212)
    assert B[12][12] == (48, 43, 59, 53, 70, 64, 95, 88, 122, 113)
    assert B[16][24][4:6] == (144, 130)
    assert C[24][28] == (332, 304, 390, 358, 450, 416, 578, 538, 716, 670)
    assert C[16][24][6:8] == (340, 318) and C[16][48][8:10] == (745, 697)
    assert C[12][48] == (256, 234, 302, 278, 349, 323, 450, 420, 560, 524)
    assert C[24][48][8:10] == (1120, 1048)
    for expo in (B, C):
        assert sorted(expo) == [12, 16, 24]
        for rows in expo.values():
            assert sorted(rows) == [12, 18, 24, 28, 32, 36, 42, 48]
            assert all(len(v) == 10 for v in rows.values())


def test_uplift_demand_reads_table_and_interpolates_only_between_columns():
    d = irc.uplift_demand_lb
    assert d('B', 115, 28, 24, 4)[0] == 198 and d('B', 115, 28, 24, 5)[0] == 176
    assert d('B', 115, 28, 24, 12)[0] == 176          # >= 5:12 column
    assert d('C', 120, 28, 24, 5)[0] == 416
    # span between 18 and 24 ft at 115 mph, >= 5:12: 132 + (2/6)(158-132) = 140.7
    lb, why, interp = d('B', 115, 20, 24, 5)
    assert lb == 141 and interp and not why
    # wind between 115 and 120 at 28 ft, 24 in, < 5:12: (198 + 242) / 2 = 220
    assert d('B', 117.5, 28, 24, 4)[0] == 220
    # Exposure D reads Exposure C at the next higher tabulated speed
    assert d('D', 115, 28, 24, 5)[0] == d('C', 120, 28, 24, 5)[0] == 416
    # outside the table: no number
    for args in (('B', 105, 28, 24, 4), ('B', 150, 28, 24, 4), ('B', 115, 10, 24, 4),
                 ('B', 115, 60, 24, 4), ('B', 115, 28, 19.2, 4), ('A', 115, 28, 24, 4),
                 ('D', 140, 28, 24, 4)):
        lb, why, _ = d(*args)
        assert lb is None and why, args


def test_tie_capacity_table_values_are_simpson_c_c_2021():
    from code_tables import TIE_UPLIFT_CAPACITY_LB
    h = TIE_UPLIFT_CAPACITY_LB['h2.5a']
    assert h['truss_2x4_chord'] == 260
    assert h['rafter_1_5in_nails'] == {'DF/SP': 625, 'SPF/HF': 540, 'Southern pine': 635}
    assert 'C-C-2021' in h['source']


def test_capacity_ok_when_tie_meets_demand_and_wind_is_from_the_project():
    # 28 ft, 24 in o.c., < 5:12, 115 mph B: 198 lb. H2.5A on a 2x4 chord: 260 lb.
    rows = _cap(_HOUSE, _cap_takeoff(), ky=_WIND_115_B, roof_framing='truss',
                truss_spacing_in=24)
    assert len(rows) == 1 and rows[0].severity == 'OK'
    assert rows[0].required == ('uplift >= 198 lb per connection (Table R802.11, '
                                '115 mph, Exp B, 28 ft span, 24" o.c., < 5:12 pitch)')
    assert rows[0].provided.startswith('H2.5A 260 lb (2x4 truss bottom chord')
    assert 'R802.11.1' in rows[0].check


def test_capacity_under_demand_is_error_with_numbers():
    ky = dict(_WIND_115_B, wind_speed_mph=130)           # 334 lb > 260 lb
    rows = _cap(_HOUSE, _cap_takeoff(), ky=ky, roof_framing='truss', truss_spacing_in=24)
    assert rows[0].severity == 'ERROR'
    assert 'uplift >= 334 lb per connection' in rows[0].required
    assert '130 mph' in rows[0].required and '28 ft span' in rows[0].required
    assert rows[0].provided.startswith('H2.5A 260 lb')
    ky = dict(_WIND_115_B, wind_exposure='C')            # 390 lb > 260 lb
    rows = _cap(_HOUSE, _cap_takeoff(), ky=ky, roof_framing='truss', truss_spacing_in=24)
    assert rows[0].severity == 'ERROR' and '390 lb' in rows[0].required


def test_capacity_with_assumed_wind_is_warn_and_says_so():
    rows = _cap(_HOUSE, _cap_takeoff(), roof_framing='truss', truss_spacing_in=24)
    assert rows[0].severity == 'WARN'
    assert '115 mph (assumed)' in rows[0].required and 'Exp B (assumed)' in rows[0].required
    assert 'assumed' in rows[0].check
    # Only the speed is supplied: the exposure is still assumed.
    ky = dict(KY_DEFAULTS, wind_speed_mph=115)
    rows = _cap(_HOUSE, _cap_takeoff(), ky=ky, roof_framing='truss', truss_spacing_in=24)
    assert rows[0].severity == 'WARN'
    assert 'Exp B (assumed)' in rows[0].required and '115 mph,' in rows[0].required
    # An under-capacity tie with assumed wind is a WARN, not an ERROR.
    ky = dict(KY_DEFAULTS, wind_speed_mph=130)
    rows = _cap(_HOUSE, _cap_takeoff(), ky=ky, roof_framing='truss', truss_spacing_in=24)
    assert rows[0].severity == 'WARN' and '334 lb' in rows[0].required


def test_capacity_unknown_product_is_warn_with_demand_shown():
    take = _cap_takeoff(tie=('Hurricane tie / truss clip (Acme X9 strap)', 42, 'each', ''))
    rows = _cap(_HOUSE, take, ky=_WIND_115_B, roof_framing='truss', truss_spacing_in=24)
    assert rows[0].severity == 'WARN'
    assert 'tie capacity unknown' in rows[0].provided and 'Acme X9' in rows[0].provided
    assert 'uplift >= 198 lb per connection' in rows[0].required
    # A different Simpson model (stainless) is not H2.5A either.
    take = _cap_takeoff(tie=('Hurricane tie / truss clip (Simpson H2.5ASS)', 42, 'each', ''))
    rows = _cap(_HOUSE, take, ky=_WIND_115_B, roof_framing='truss', truss_spacing_in=24)
    assert rows[0].severity == 'WARN' and 'tie capacity unknown' in rows[0].provided


def test_capacity_unknown_without_the_connector_nails_in_takeoff():
    rows = _cap(_HOUSE, _cap_takeoff(nails=None), ky=_WIND_115_B, roof_framing='truss',
                truss_spacing_in=24)
    assert rows[0].severity == 'WARN' and 'tie capacity unknown' in rows[0].provided
    assert 'nails' in rows[0].provided


def test_capacity_unknown_on_a_2x6_bottom_chord():
    rows = _cap(_HOUSE, _cap_takeoff(), ky=_WIND_115_B, roof_framing='truss',
                truss_spacing_in=24, truss_chord='2x6')
    assert rows[0].severity == 'WARN' and 'tie capacity unknown' in rows[0].provided
    assert '2x6' in rows[0].provided


def test_capacity_out_of_table_is_error_engineered():
    # 150 mph is past the table (110-140 mph): ERROR, engineered connection.
    ky = dict(_WIND_115_B, wind_speed_mph=150)
    # OWNER6 (GC P2-S3): trusses past the table are a WARN that sizes the
    # tie to the uplift reaction on the truss design drawings.
    _TD = 'uplift per the truss design drawings ('
    rows = _cap(_HOUSE, _cap_takeoff(), ky=ky, roof_framing='truss', truss_spacing_in=24)
    assert rows[0].severity == 'WARN'
    assert rows[0].required.startswith(_TD)
    assert '150 mph' in rows[0].required
    assert 'R802.11' in rows[0].check and 'truss design drawings' in rows[0].check
    # 150 mph Exposure C, the example from Wren's walk.
    ky = dict(_WIND_115_B, wind_speed_mph=150, wind_exposure='C')
    rows = _cap(_HOUSE, _cap_takeoff(), ky=ky, roof_framing='truss', truss_spacing_in=24)
    assert rows[0].severity == 'WARN' and _TD in rows[0].required
    # Stick-framed (R802.11.2) stays an ERROR: engineered connection.
    rows = _cap(_HOUSE, _cap_takeoff(), ky=ky)
    assert rows[0].severity == 'ERROR' and 'engineered' in rows[0].required
    # 19.2 in o.c. is not a tabulated spacing; the table has 12, 16 and 24.
    rows = _cap(_HOUSE, _cap_takeoff(count=26), ky=_WIND_115_B, roof_framing='truss',
                truss_spacing_in=19.2)
    assert rows[0].severity == 'WARN' and _TD in rows[0].required
    assert '19.2" o.c.' in rows[0].required
    # Overhang past 24 in (footnote c).
    rows = _cap(_HOUSE, _cap_takeoff(), ky=_WIND_115_B, roof_framing='truss',
                truss_spacing_in=24, rafter_overhang_ft=3.0)
    assert rows[0].severity == 'WARN' and 'overhang' in rows[0].required
    # Span under 12 ft.
    small = [_room(0, 0, 10 * 12, 20 * 12, 'Shed')]
    rows = _cap(small, _roof_takeoff(('10\' Fink roof truss', 11, 'each', ''),
                                    _H25A, _NAILS),
                ky=_WIND_115_B, roof_framing='truss', truss_spacing_in=24)
    assert rows[0].severity == 'WARN' and _TD in rows[0].required


def test_capacity_out_of_table_with_assumed_wind_stays_warn():
    # Overhang past footnote c with the wind not in the project: WARN, as before.
    rows = _cap(_HOUSE, _cap_takeoff(), roof_framing='truss', truss_spacing_in=24,
                rafter_overhang_ft=3.0)
    assert rows[0].severity == 'WARN'
    assert 'uplift per the truss design drawings' in rows[0].required   # OWNER6
    assert 'assumed' in rows[0].check
    # Only the exposure is assumed: still WARN.
    ky = dict(KY_DEFAULTS, wind_speed_mph=150)
    rows = _cap(_HOUSE, _cap_takeoff(), ky=ky, roof_framing='truss', truss_spacing_in=24)
    assert rows[0].severity == 'WARN' and 'truss design drawings' in rows[0].required


def test_capacity_site_built_uses_same_demand_as_bought():
    times = '\u00d7'
    site = _roof_takeoff(
        ('Truss bottom-chord lumber (2x4) \u2014 board feet', 150, 'bd ft',
         f"28'0\" {times} 21 trusses"),
        _H25A, _NAILS)
    for take, src in ((_cap_takeoff(), 'bought'), (site, 'site_built')):
        report = CodeReport()
        irc.run_irc_checks(report, _HOUSE,
                           EstimatorSettings(include_roof=True, roof_framing='truss',
                                             truss_spacing_in=24, truss_source=src),
                           _WIND_115_B, takeoff=take)
        count = _rows(report, 'Roof uplift R802.11.1')[0]
        cap = _rows(report, 'Roof uplift capacity R802.11')[0]
        assert count.severity == 'OK', (src, count)
        assert cap.severity == 'OK' and 'uplift >= 198 lb' in cap.required, (src, cap)


def test_capacity_short_tie_count_still_errors_and_shows_capacity():
    report = CodeReport()
    irc.run_irc_checks(report, _HOUSE,
                       EstimatorSettings(include_roof=True, roof_framing='truss',
                                         truss_spacing_in=24),
                       _WIND_115_B, takeoff=_cap_takeoff(count=10))
    assert _rows(report, 'Roof uplift R802.11.1')[0].severity == 'ERROR'
    assert _rows(report, 'Roof uplift capacity R802.11')[0].severity == 'OK'


def test_capacity_two_roofs_use_the_governing_span():
    # House 28 ft + garage 24 ft: the 28 ft roof governs (198 lb); 24 ft is 178 lb.
    items = [_room(0, 0, 336, 480, 'Living'), _room(336, 0, 288, 288, 'Garage')]
    rows = _cap(items, _cap_takeoff(), ky=_WIND_115_B, roof_framing='truss',
                truss_spacing_in=24)
    assert rows[0].severity == 'OK'
    assert '198 lb' in rows[0].required and '28 ft span' in rows[0].required
    assert '24 ft roof needs 178 lb' in rows[0].check


def test_stick_roof_no_ties_toenail_exception_ok_only_with_project_wind():
    # 198 lb <= 200 lb: toe-nailing is allowed (R802.11 exception 1).
    take = _roof_takeoff(('2x8 rafter x 16\'', 20, 'pcs', ''))
    report = CodeReport()
    irc.run_irc_checks(report, _HOUSE,
                       EstimatorSettings(include_roof=True, roof_framing='stick',
                                         rafter_spacing=24),
                       _WIND_115_B, takeoff=take)
    assert _rows(report, 'Roof uplift R802.11.1')[0].severity == 'OK'
    cap = _rows(report, 'Roof uplift capacity R802.11')[0]
    assert cap.severity == 'OK' and 'uplift >= 198 lb' in cap.required
    assert 'toe-nail' in cap.provided
    # Same roof, wind assumed: WARN on both rows.
    report = CodeReport()
    irc.run_irc_checks(report, _HOUSE,
                       EstimatorSettings(include_roof=True, roof_framing='stick',
                                         rafter_spacing=24),
                       KY_DEFAULTS.copy(), takeoff=take)
    assert _rows(report, 'Roof uplift R802.11.1')[0].severity == 'WARN'
    assert _rows(report, 'Roof uplift capacity R802.11')[0].severity == 'WARN'


def test_stick_roof_no_ties_over_200_lb_is_error_with_project_wind():
    ky = dict(_WIND_115_B, wind_speed_mph=130)           # 334 lb > 200 lb
    take = _roof_takeoff(('2x8 rafter x 16\'', 20, 'pcs', ''))
    report = CodeReport()
    irc.run_irc_checks(report, _HOUSE,
                       EstimatorSettings(include_roof=True, roof_framing='stick',
                                         rafter_spacing=24),
                       ky, takeoff=take)
    cap = _rows(report, 'Roof uplift capacity R802.11')[0]
    assert cap.severity == 'ERROR' and 'uplift >= 334 lb' in cap.required
    assert cap.provided == 'no connectors in takeoff'
    assert _rows(report, 'Roof uplift R802.11.1')[0].severity == 'ERROR'


def test_stick_roof_with_h25a_ties_uses_lowest_published_species_value():
    # 0.131 x 1-1/2 nails: DF/SP 625, SPF/HF 540, Southern pine 635 -> 540 lb.
    take = _roof_takeoff(('Hurricane tie (Simpson H2.5A)', 40, 'each', ''), _NAILS)
    ky = dict(_WIND_115_B, wind_speed_mph=130)           # 334 lb < 540 lb
    report = CodeReport()
    irc.run_irc_checks(report, _HOUSE,
                       EstimatorSettings(include_roof=True, roof_framing='stick',
                                         rafter_spacing=24), ky, takeoff=take)
    cap = _rows(report, 'Roof uplift capacity R802.11')[0]
    assert cap.severity == 'OK' and cap.provided.startswith('H2.5A 540 lb')
    assert 'R802.11.2' in cap.check


def test_test_house_truss_capacity_row_both_sources():
    items = _load_acad(_TEST_HOUSE)
    for src in ('bought', 'site_built'):
        for ky, sev in ((KY_DEFAULTS.copy(), 'WARN'), (_WIND_115_B, 'OK')):
            report = _run_ky(items, ky, include_roof=True, roof_framing='truss',
                             truss_source=src, truss_spacing_in=24)
            count = _rows(report, 'Roof uplift R802.11.1')[0]
            cap = _rows(report, 'Roof uplift capacity R802.11')[0]
            assert count.severity == 'OK' and 'for 34 trusses' in count.provided
            assert cap.severity == sev, (src, cap)
            assert 'uplift >= 198 lb per connection' in cap.required
            assert cap.provided.startswith('H2.5A 260 lb')
            assert '24 ft roof needs 178 lb' in cap.check


def _run_ky(items, ky, **kw) -> CodeReport:
    return CodeChecker().run(items, EstimatorSettings(**kw), ky)
