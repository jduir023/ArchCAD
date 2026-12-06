# -*- coding: utf-8 -*-
"""cq-fix-b4b: GC-check-B4 rows 7-14 and Wren's b9d4d18 walk gaps
(stations, ridge direction, crawl grade, roof checkbox default, ceiling
joists and the pier grid in 3D matching the takeoff)."""
import os
import sys
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import viewer3d
from viewer3d import framing_layout as fl
from estimator import (EstimatorSettings, MaterialEstimator, HOUSE_DEFAULT_FOUNDATION,
                       FOUNDATION_LABELS, FOUNDATION_WHEN_MISSING)
from roof_hardware_data import station_count, truss_stations_in
from code_checks_irc import first_floor_above_grade_in
from tests.test_cq_fix_b4 import _build, _room, _settings, _takeoff


def test_station_count_is_ceil_plus_one():
    assert station_count(480, 16) == 31          # exact: 30 + 1
    assert station_count(360, 16) == 24          # 22.5 -> 23 bays + 1 (was 23)
    assert station_count(360, 24) == 16
    assert station_count(0, 16) == 0           # nothing to frame
    assert len(truss_stations_in(360, 16)) == station_count(360, 16)


def test_ridge_runs_the_long_side():
    assert fl.ridge_along_y(240, 360) and not fl.ridge_along_y(480, 240)
    assert fl.ridge_along_y(300, 300)            # square keeps the old axis
    assert MaterialEstimator.ridge_along_y(240, 360) == fl.ridge_along_y(240, 360)
    assert MaterialEstimator._plan_span([_room(0, 0, 480, 240)]) == (20.0, 40.0)
    assert MaterialEstimator._plan_span([_room(0, 0, 240, 480)]) == (20.0, 40.0)


def test_crawl_grade_is_b3_grade_to_floor():
    s = _settings(foundation_type='footer_block')
    assert fl.grade_z('crawl', s) == -first_floor_above_grade_in(s)
    assert fl.grade_z('crawl', s) < -float(s.crawl_space_ht_in)   # floor depth counts


def test_house_default_foundation_new_houses_only():
    # Owner 10:25: new houses on a block crawl; old/missing keeps Posts.
    assert HOUSE_DEFAULT_FOUNDATION == 'footer_block'
    assert FOUNDATION_WHEN_MISSING == 'posts'
    assert EstimatorSettings().foundation_type == FOUNDATION_WHEN_MISSING
    assert EstimatorSettings().crawl_space_ht_in == 30.0


def test_3d_ceiling_joists_and_piers_match_the_takeoff():
    items = [_room(0, 0, 336, 480)]
    s = _settings(roof_framing='stick', foundation_type='posts')
    faces, d3 = _build(items, s, include_roof=True, roof_style='gable', foundation='piers')
    rep = MaterialEstimator().run([dict(i) for i in items], replace(s, include_roof=True))
    cj = sum(int(ln.qty) for ln in rep.lines if 'ceiling joist' in ln.description.lower())
    assert cj and d3.get('ceiling_joist') == cj
    tk = _takeoff(items, replace(s, include_roof=True))
    assert tk.get('sub_post') and d3.get('sub_post') == tk.get('sub_post')
    assert len(fl.pier_points(items, s)) == tk.get('sub_post')


def test_two_room_ceiling_joists_follow_each_room():
    items = [_room(0, 0, 480, 240, 'Main'), _room(0, 240, 192, 240, 'Wing')]
    s = _settings(roof_framing='stick')
    lines = fl.ceiling_joist_lines(items, s)
    rep = MaterialEstimator().run([dict(i) for i in items], replace(s, include_roof=True))
    cj = sum(int(ln.qty) for ln in rep.lines if 'ceiling joist' in ln.description.lower())
    # A 16 ft wing fits one stock board (no lap): one board per line there.
    assert len(lines) == 2 and cj == sum(
        len(j['offsets']) * (1 if j.get('single') else 2) for j in lines)
    main = [j for j in lines if j['box'][2] - j['box'][0] == 480.0]
    # Axis from the whole roof box (40x40 here: ridge along Y), as the takeoff:
    # Main's joists span its 40 ft at 16 stations along its 20 ft.
    assert len(main) == 1 and main[0]['along_y'] and len(main[0]['offsets']) == 16
