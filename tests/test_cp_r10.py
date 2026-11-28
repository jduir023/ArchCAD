"""cp-r10 (Code Prince): Code Check on scenes with no rooms (max() of an empty
sequence), and the 2021 IRC Table R602.7(1) header lookup.

Run from the repo root:  python -m pytest tests/test_cp_r10.py -q
"""
from __future__ import annotations

import doctest
import itertools
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import code_tables as ct
from code_tables import KY_DEFAULTS, header_span_r602_7_1
from estimator import CodeChecker, EstimatorSettings


def _wall(x1, y1, x2, y2, wt='exterior_6'):
    return {'type': 'wall', 'id': f'w{x1}{y1}{x2}{y2}', 'x1': x1, 'y1': y1,
            'x2': x2, 'y2': y2, 'wall_type': wt}


_WALLS = [_wall(0, 0, 336, 0), _wall(336, 0, 336, 480), _wall(336, 480, 0, 480),
          _wall(0, 480, 0, 0), _wall(0, 240, 336, 240, 'interior_4')]
_ROOM = {'type': 'room', 'id': 'r', 'x': 0, 'y': 0, 'w': 336, 'h': 480, 'label': 'Bedroom 1'}

_SETTINGS = [
    dict(),
    dict(foundation_type='concrete_wall', include_roof=True, num_stories=2),
    dict(foundation_type='footer_block', building_type='building', include_roof=True,
         roof_framing='truss'),
    dict(foundation_type='slab', include_roof=True),
    dict(building_type='deck'),
    dict(building_type='porch', foundation_type='posts', include_roof=True),
    dict(building_type='pole_barn', include_roof=True),
]


def _run(items, **kw):
    return CodeChecker().run([dict(i) for i in items], EstimatorSettings(**kw),
                             KY_DEFAULTS.copy())


# -- (1) no rooms: max()/min() of an empty sequence ------------------------------
# Root cause: CodeChecker._check_rafters called MaterialEstimator._plan_span(rooms)
# (estimator.py, max(xs) / min(xs) over the room corners) with rooms == [], which
# raises "max() iterable argument is empty" whenever include_roof is on.

@pytest.mark.parametrize('kw', _SETTINGS)
@pytest.mark.parametrize('name,items', [
    ('walls only', _WALLS), ('empty scene', []), ('rooms without walls', [_ROOM])])
def test_code_check_survives_a_scene_with_no_rooms_or_no_walls(name, items, kw):
    report = _run(items, **kw)
    assert report is not None


def test_scenes_with_posts_stairs_openings_and_no_rooms_do_not_throw():
    parts = [
        [{'type': 'post', 'id': 'p1', 'x': 0, 'y': -120, 'size': 3.5}],
        [{'type': 'fixture', 'id': 's', 'fixture_type': 'st_straight', 'x': 0, 'y': 0,
          'w': 36, 'h': 120, 'rotation': 0}],
        [{'type': 'door', 'id': 'dr', 'x': 100, 'y': 0, 'w': 36, 'h': 80, 'story': 1}],
        [{'type': 'window', 'id': 'wn', 'x': 50, 'y': 0, 'w': 36, 'h': 48, 'story': 1}],
        [{'type': 'joist_fill', 'id': 'jf', 'x': 0, 'y': -120, 'w': 180, 'h': 120, 'label': ''}],
        [{'type': 'roof', 'id': 'rf', 'x': 0, 'y': 0, 'w': 336, 'h': 480, 'pitch': 4}],
    ]
    kw = dict(foundation_type='concrete_wall', include_roof=True, num_stories=2)
    for k in (1, 2):
        for combo in itertools.combinations(range(len(parts)), k):
            items = _WALLS + [i for n in combo for i in parts[n]]
            _run(items, **kw)
            _run([i for n in combo for i in parts[n]], **kw)


def test_roof_on_with_no_rooms_says_so_with_a_warn():
    for items in (_WALLS, []):
        report = _run(items, include_roof=True)
        rows = [i for i in report.issues if i.element.startswith('Rafter span R802.4.1')]
        assert len(rows) == 1
        assert rows[0].severity == 'WARN' and rows[0].provided == 'no rooms drawn'
        assert rows[0].check.isascii() and rows[0].required.isascii()


def test_roof_off_with_no_rooms_adds_no_roof_row():
    report = _run(_WALLS, include_roof=False)
    assert not [i for i in report.issues if i.element.startswith('Rafter')]


def test_a_room_scene_still_gets_its_rafter_rows():
    report = _run([_ROOM] + _WALLS, include_roof=True)
    assert [i for i in report.issues if i.element.startswith('Rafter')]
    assert not [i for i in report.issues if i.provided == 'no rooms drawn']


def test_spacing_helpers_accept_an_empty_table():
    assert ct._spacing_covered({}, 16) is None
    assert ct._nearest_spacing({}, 16) == 0


# -- (2) Table R602.7(1) --------------------------------------------------------
# Independent transcription of every cell of the 2021 IRC Table R602.7(1) as
# ft-in/NJ from joistspan.com/headers (code_tables was parsed from the UpCodes
# chapter 6 text). Columns: 30 psf at 12/24/36 ft | 50 psf | 70 psf.
_INDEP = {
    ('roof_ceiling', 1, '2x6'): '4-0/1 3-1/2 2-7/2 | 3-5/1 2-8/2 2-3/2 | 3-0/2 2-4/2 2-0/2',
    ('roof_ceiling', 1, '2x8'): '5-1/2 3-11/2 3-3/2 | 4-4/2 3-4/2 2-10/2 | 3-10/2 3-0/2 2-6/3',
    ('roof_ceiling', 1, '2x10'): '6-0/2 4-8/2 3-11/2 | 5-2/2 4-0/2 3-4/3 | 4-7/2 3-6/3 3-0/3',
    ('roof_ceiling', 1, '2x12'): '7-1/2 5-5/2 4-7/3 | 6-1/2 4-8/3 3-11/3 | 5-5/2 4-2/3 3-6/3',
    ('roof_ceiling', 2, '2x4'): '4-0/1 3-1/1 2-7/1 | 3-5/1 2-7/1 2-2/1 | 3-0/1 2-4/1 2-0/1',
    ('roof_ceiling', 2, '2x6'): '6-0/1 4-7/1 3-10/1 | 5-1/1 3-11/1 3-3/2 | 4-6/1 3-6/2 2-11/2',
    ('roof_ceiling', 2, '2x8'): '7-7/1 5-9/1 4-10/2 | 6-5/1 5-0/2 4-2/2 | 5-9/1 4-5/2 3-9/2',
    ('roof_ceiling', 2, '2x10'): '9-0/1 6-10/2 5-9/2 | 7-8/2 5-11/2 4-11/2 | 6-9/2 5-3/2 4-5/2',
    ('roof_ceiling', 2, '2x12'): '10-7/2 8-1/2 6-10/2 | 9-0/2 6-11/2 5-10/2 | 8-0/2 6-2/2 5-2/3',
    ('roof_ceiling', 3, '2x8'): '9-5/1 7-3/1 6-1/1 | 8-1/1 6-3/1 5-3/2 | 7-2/1 5-6/2 4-8/2',
    ('roof_ceiling', 3, '2x10'): '11-3/1 8-7/1 7-3/2 | 9-7/1 7-4/2 6-2/2 | 8-6/1 6-7/2 5-6/2',
    ('roof_ceiling', 3, '2x12'): '13-2/1 10-1/2 8-6/2 | 11-3/2 8-8/2 7-4/2 | 10-0/2 7-9/2 6-6/2',
    ('roof_ceiling', 4, '2x8'): '10-11/1 8-4/1 7-0/1 | 9-4/1 7-2/1 6-0/1 | 8-3/1 6-4/1 5-4/2',
    ('roof_ceiling', 4, '2x10'): '12-11/1 9-11/1 8-4/1 | 11-1/1 8-6/1 7-2/2 | 9-10/1 7-7/2 6-4/2',
    ('roof_ceiling', 4, '2x12'): '15-3/1 11-8/1 9-10/2 | 13-0/1 10-0/2 8-5/2 | 11-7/1 8-11/2 7-6/2',
    ('roof_ceiling_1_center_floor', 1, '2x6'): '3-3/1 2-7/2 2-2/2 | 3-0/2 2-4/2 2-0/2 | 2-9/2 2-2/2 1-10/2',
    ('roof_ceiling_1_center_floor', 1, '2x8'): '4-1/2 3-3/2 2-9/2 | 3-9/2 3-0/2 2-6/3 | 3-6/2 2-9/2 2-4/3',
    ('roof_ceiling_1_center_floor', 1, '2x10'): '4-11/2 3-10/2 3-3/3 | 4-6/2 3-6/3 3-0/3 | 4-1/2 3-3/3 2-9/3',
    ('roof_ceiling_1_center_floor', 1, '2x12'): '5-9/2 4-6/3 3-10/3 | 5-3/2 4-2/3 3-6/3 | 4-10/3 3-10/3 3-3/4',
    ('roof_ceiling_1_center_floor', 2, '2x4'): '3-3/1 2-6/1 2-2/1 | 3-0/1 2-4/1 2-0/1 | 2-8/1 2-2/1 1-10/1',
    ('roof_ceiling_1_center_floor', 2, '2x6'): '4-10/1 3-9/1 3-3/2 | 4-5/1 3-6/2 3-0/2 | 4-1/1 3-3/2 2-9/2',
    ('roof_ceiling_1_center_floor', 2, '2x8'): '6-1/1 4-10/2 4-1/2 | 5-7/2 4-5/2 3-9/2 | 5-2/2 4-1/2 3-6/2',
    ('roof_ceiling_1_center_floor', 2, '2x10'): '7-3/2 5-8/2 4-10/2 | 6-8/2 5-3/2 4-5/2 | 6-1/2 4-10/2 4-1/2',
    ('roof_ceiling_1_center_floor', 2, '2x12'): '8-6/2 6-8/2 5-8/2 | 7-10/2 6-2/2 5-3/3 | 7-2/2 5-8/2 4-10/3',
    ('roof_ceiling_1_center_floor', 3, '2x8'): '7-8/1 6-0/1 5-1/2 | 7-0/1 5-6/2 4-8/2 | 6-5/1 5-1/2 4-4/2',
    ('roof_ceiling_1_center_floor', 3, '2x10'): '9-1/1 7-2/2 6-1/2 | 8-4/1 6-7/2 5-7/2 | 7-8/2 6-1/2 5-2/2',
    ('roof_ceiling_1_center_floor', 3, '2x12'): '10-8/2 8-5/2 7-2/2 | 9-10/2 7-8/2 6-7/2 | 9-0/2 7-1/2 6-1/2',
    ('roof_ceiling_1_center_floor', 4, '2x8'): '8-10/1 6-11/1 5-11/1 | 8-1/1 6-4/1 5-5/2 | 7-5/1 5-11/1 5-0/2',
    ('roof_ceiling_1_center_floor', 4, '2x10'): '10-6/1 8-3/2 7-0/2 | 9-8/1 7-7/2 6-5/2 | 8-10/1 7-0/2 6-0/2',
    ('roof_ceiling_1_center_floor', 4, '2x12'): '12-4/1 9-8/2 8-3/2 | 11-4/2 8-11/2 7-7/2 | 10-4/2 8-3/2 7-0/2',
    ('roof_ceiling_1_clear_floor', 1, '2x6'): '2-11/2 2-3/2 1-11/2 | 2-9/2 2-1/2 1-9/2 | 2-7/2 2-0/2 1-8/2',
    ('roof_ceiling_1_clear_floor', 1, '2x8'): '3-9/2 2-10/2 2-5/3 | 3-6/2 2-8/2 2-3/3 | 3-3/2 2-6/3 2-2/3',
    ('roof_ceiling_1_clear_floor', 1, '2x10'): '4-5/2 3-5/3 2-10/3 | 4-2/2 3-2/3 2-8/3 | 3-11/2 3-0/3 2-6/3',
    ('roof_ceiling_1_clear_floor', 1, '2x12'): '5-2/2 4-0/3 3-4/3 | 4-10/3 3-9/3 3-2/4 | 4-7/3 3-6/3 3-0/4',
    ('roof_ceiling_1_clear_floor', 2, '2x4'): '2-11/1 2-3/1 1-10/1 | 2-9/1 2-1/1 1-9/1 | 2-7/1 2-0/1 1-8/1',
    ('roof_ceiling_1_clear_floor', 2, '2x6'): '4-4/1 3-4/2 2-10/2 | 4-1/1 3-2/2 2-8/2 | 3-10/1 3-0/2 2-6/2',
    ('roof_ceiling_1_clear_floor', 2, '2x8'): '5-6/2 4-3/2 3-7/2 | 5-2/2 4-0/2 3-4/2 | 4-10/2 3-9/2 3-2/2',
    ('roof_ceiling_1_clear_floor', 2, '2x10'): '6-7/2 5-0/2 4-2/2 | 6-1/2 4-9/2 4-0/2 | 5-9/2 4-5/2 3-9/3',
    ('roof_ceiling_1_clear_floor', 2, '2x12'): '7-9/2 5-11/2 4-11/3 | 7-2/2 5-7/2 4-8/3 | 6-9/2 5-3/3 4-5/3',
    ('roof_ceiling_1_clear_floor', 3, '2x8'): '6-11/1 5-3/2 4-5/2 | 6-5/1 5-0/2 4-2/2 | 6-1/1 4-8/2 4-0/2',
    ('roof_ceiling_1_clear_floor', 3, '2x10'): '8-3/2 6-3/2 5-3/2 | 7-8/2 5-11/2 5-0/2 | 7-3/2 5-7/2 4-8/2',
    ('roof_ceiling_1_clear_floor', 3, '2x12'): '9-8/2 7-5/2 6-2/2 | 9-0/2 7-0/2 5-10/2 | 8-6/2 6-7/2 5-6/3',
    ('roof_ceiling_1_clear_floor', 4, '2x8'): '8-0/1 6-1/1 5-1/2 | 7-5/1 5-9/2 4-10/2 | 7-0/1 5-5/2 4-7/2',
    ('roof_ceiling_1_clear_floor', 4, '2x10'): '9-6/1 7-3/2 6-1/2 | 8-10/1 6-10/2 5-9/2 | 8-4/1 6-5/2 5-5/2',
    ('roof_ceiling_1_clear_floor', 4, '2x12'): '11-2/2 8-6/2 7-2/2 | 10-5/2 8-0/2 6-9/2 | 9-10/2 7-7/2 6-5/2',
    ('roof_ceiling_2_center_floors', 1, '2x6'): '2-8/2 2-1/2 1-10/2 | 2-7/2 2-0/2 1-9/2 | 2-5/2 1-11/2 1-8/2',
    ('roof_ceiling_2_center_floors', 1, '2x8'): '3-5/2 2-8/2 2-4/3 | 3-3/2 2-7/2 2-2/3 | 3-1/2 2-5/3 2-1/3',
    ('roof_ceiling_2_center_floors', 1, '2x10'): '4-0/2 3-2/3 2-9/3 | 3-10/2 3-1/3 2-7/3 | 3-8/2 2-11/3 2-5/3',
    ('roof_ceiling_2_center_floors', 1, '2x12'): '4-9/3 3-9/3 3-2/4 | 4-6/3 3-7/3 3-1/4 | 4-3/3 3-5/3 2-11/4',
    ('roof_ceiling_2_center_floors', 2, '2x4'): '2-8/1 2-1/1 1-9/1 | 2-6/1 2-0/1 1-8/1 | 2-5/1 1-11/1 1-7/1',
    ('roof_ceiling_2_center_floors', 2, '2x6'): '4-0/1 3-2/2 2-8/2 | 3-9/1 3-0/2 2-7/2 | 3-7/1 2-10/2 2-5/2',
    ('roof_ceiling_2_center_floors', 2, '2x8'): '5-0/2 4-0/2 3-5/2 | 4-10/2 3-10/2 3-3/2 | 4-7/2 3-7/2 3-1/2',
    ('roof_ceiling_2_center_floors', 2, '2x10'): '6-0/2 4-9/2 4-0/2 | 5-8/2 4-6/2 3-10/3 | 5-5/2 4-3/2 3-8/3',
    ('roof_ceiling_2_center_floors', 2, '2x12'): '7-0/2 5-7/2 4-9/3 | 6-8/2 5-4/3 4-6/3 | 6-4/2 5-0/3 4-3/3',
    ('roof_ceiling_2_center_floors', 3, '2x8'): '6-4/1 5-0/2 4-3/2 | 6-0/1 4-9/2 4-1/2 | 5-8/2 4-6/2 3-10/2',
    ('roof_ceiling_2_center_floors', 3, '2x10'): '7-6/2 5-11/2 5-1/2 | 7-1/2 5-8/2 4-10/2 | 6-9/2 5-4/2 4-7/2',
    ('roof_ceiling_2_center_floors', 3, '2x12'): '8-10/2 7-0/2 5-11/2 | 8-5/2 6-8/2 5-8/3 | 8-0/2 6-4/2 5-4/3',
    ('roof_ceiling_2_center_floors', 4, '2x8'): '7-3/1 5-9/1 4-11/2 | 6-11/1 5-6/2 4-8/2 | 6-7/1 5-2/2 4-5/2',
    ('roof_ceiling_2_center_floors', 4, '2x10'): '8-8/1 6-10/2 5-10/2 | 8-3/2 6-6/2 5-7/2 | 7-10/2 6-2/2 5-3/2',
    ('roof_ceiling_2_center_floors', 4, '2x12'): '10-2/2 8-1/2 6-10/2 | 9-8/2 7-8/2 6-7/2 | 9-2/2 7-3/2 6-2/2',
    ('roof_ceiling_2_clear_floors', 1, '2x6'): '2-3/2 1-9/2 1-5/2 | 2-3/2 1-9/2 1-5/3 | 2-2/2 1-8/2 1-5/3',
    ('roof_ceiling_2_clear_floors', 1, '2x8'): '2-10/2 2-2/3 1-10/3 | 2-10/2 2-2/3 1-10/3 | 2-9/2 2-1/3 1-10/3',
    ('roof_ceiling_2_clear_floors', 1, '2x10'): '3-4/2 2-7/3 2-2/3 | 3-4/3 2-7/3 2-2/4 | 3-3/3 2-6/3 2-2/4',
    ('roof_ceiling_2_clear_floors', 1, '2x12'): '4-0/3 3-0/3 2-7/4 | 4-0/3 3-0/4 2-7/4 | 3-10/3 3-0/4 2-6/4',
    ('roof_ceiling_2_clear_floors', 2, '2x4'): '2-3/1 1-8/1 1-4/1 | 2-3/1 1-8/1 1-4/1 | 2-2/1 1-8/1 1-4/2',
    ('roof_ceiling_2_clear_floors', 2, '2x6'): '3-4/1 2-6/2 2-2/2 | 3-4/2 2-6/2 2-2/2 | 3-3/2 2-6/2 2-1/2',
    ('roof_ceiling_2_clear_floors', 2, '2x8'): '4-3/2 3-3/2 2-8/2 | 4-3/2 3-3/2 2-8/2 | 4-1/2 3-2/2 2-8/3',
    ('roof_ceiling_2_clear_floors', 2, '2x10'): '5-0/2 3-10/2 3-2/3 | 5-0/2 3-10/2 3-2/3 | 4-10/2 3-9/3 3-2/3',
    ('roof_ceiling_2_clear_floors', 2, '2x12'): '5-11/2 4-6/3 3-9/3 | 5-11/2 4-6/3 3-9/3 | 5-8/2 4-5/3 3-9/3',
    ('roof_ceiling_2_clear_floors', 3, '2x8'): '5-3/1 4-0/2 3-5/2 | 5-3/2 4-0/2 3-5/2 | 5-1/2 3-11/2 3-4/2',
    ('roof_ceiling_2_clear_floors', 3, '2x10'): '6-3/2 4-9/2 4-0/2 | 6-3/2 4-9/2 4-0/2 | 6-1/2 4-8/2 4-0/3',
    ('roof_ceiling_2_clear_floors', 3, '2x12'): '7-5/2 5-8/2 4-9/3 | 7-5/2 5-8/2 4-9/3 | 7-2/2 5-6/3 4-8/3',
    ('roof_ceiling_2_clear_floors', 4, '2x8'): '6-1/1 4-8/2 3-11/2 | 6-1/1 4-8/2 3-11/2 | 5-11/1 4-7/2 3-10/2',
    ('roof_ceiling_2_clear_floors', 4, '2x10'): '7-3/2 5-6/2 4-8/2 | 7-3/2 5-6/2 4-8/2 | 7-0/2 5-5/2 4-7/2',
    ('roof_ceiling_2_clear_floors', 4, '2x12'): '8-6/2 6-6/2 5-6/2 | 8-6/2 6-6/2 5-6/2 | 8-3/2 6-4/2 5-4/3',
}


def _cell(text):
    span, nj = text.split('/')
    ft, inch = span.split('-')
    return int(ft) * 12 + int(inch), int(nj)


def test_the_table_has_five_supporting_conditions_and_every_row():
    assert ct.HEADER_R602_7_1_SUPPORTING == (
        'roof_ceiling', 'roof_ceiling_1_center_floor', 'roof_ceiling_1_clear_floor',
        'roof_ceiling_2_center_floors', 'roof_ceiling_2_clear_floors')
    assert ct.HEADER_R602_7_1_SNOW_PSF == (30, 50, 70)
    assert ct.HEADER_R602_7_1_WIDTHS_FT == (12, 24, 36)
    sizes = {(1, '2x6'), (1, '2x8'), (1, '2x10'), (1, '2x12'), (2, '2x4'), (2, '2x6'),
             (2, '2x8'), (2, '2x10'), (2, '2x12'), (3, '2x8'), (3, '2x10'), (3, '2x12'),
             (4, '2x8'), (4, '2x10'), (4, '2x12')}
    for g in ct.HEADER_R602_7_1_SUPPORTING:
        assert set(ct.HEADER_R602_7_1[g]) == sizes, g
    assert len(_INDEP) == 75


def test_every_stored_cell_matches_the_independent_transcription():
    cells = 0
    for (g, plies, size), text in _INDEP.items():
        groups = [part.split() for part in text.split('|')]
        flat = [_cell(c) for grp in groups for c in grp]
        assert len(flat) == 9
        assert [tuple(c) for c in ct.HEADER_R602_7_1[g][(plies, size)]] == flat, (g, plies, size)
        for k, (span, nj) in enumerate(flat):
            snow = ct.HEADER_R602_7_1_SNOW_PSF[k // 3]
            width = ct.HEADER_R602_7_1_WIDTHS_FT[k % 3]
            assert header_span_r602_7_1(size, plies, width, snow, g) == (float(span), nj)
            cells += 1
    assert cells == 675


def test_quoted_rows_at_30_psf_roof_and_ceiling():
    # 2021 IRC Table R602.7(1), roof and ceiling, 30 psf, widths 12/24/36 ft.
    assert header_span_r602_7_1('2x8', 2, 12) == (91.0, 1)       # 7-7, 1 jack
    assert header_span_r602_7_1('2x8', 2, 24) == (69.0, 1)       # 5-9, 1 jack
    assert header_span_r602_7_1('2x8', 2, 36) == (58.0, 2)       # 4-10, 2 jacks
    assert header_span_r602_7_1('2x10', 2, 12) == (108.0, 1)     # 9-0
    assert header_span_r602_7_1('2x10', 2, 24) == (82.0, 2)      # 6-10
    assert header_span_r602_7_1('2x10', 2, 36) == (69.0, 2)      # 5-9
    assert header_span_r602_7_1('2x12', 2, 12) == (127.0, 2)     # 10-7
    assert header_span_r602_7_1('2x12', 2, 24) == (97.0, 2)      # 8-1
    assert header_span_r602_7_1('2x12', 2, 36) == (82.0, 2)      # 6-10


def test_building_width_is_interpolated_with_the_larger_nj():
    span, nj = header_span_r602_7_1('2x8', 2, 30)
    assert span == pytest.approx((69 + 58) / 2) and nj == 2      # NJ 1 and 2 -> 2
    span, nj = header_span_r602_7_1('2x8', 2, 18)
    assert span == pytest.approx((91 + 69) / 2) and nj == 1
    span, nj = header_span_r602_7_1('2x8', 2, 20)
    assert span == pytest.approx(91 + (69 - 91) * 8 / 12)


def test_snow_load_rounds_up_to_the_next_column():
    c30 = header_span_r602_7_1('2x10', 2, 24, 30)
    c50 = header_span_r602_7_1('2x10', 2, 24, 50)
    c70 = header_span_r602_7_1('2x10', 2, 24, 70)
    assert (c30[0], c50[0], c70[0]) == (82.0, 71.0, 63.0)
    for low in (0, 15, 20, 29.9, 30):
        assert header_span_r602_7_1('2x10', 2, 24, low) == c30
    for mid in (30.1, 40, 50):
        assert header_span_r602_7_1('2x10', 2, 24, mid) == c50
    for hi in (50.1, 60, 70):
        assert header_span_r602_7_1('2x10', 2, 24, hi) == c70
    assert header_span_r602_7_1('2x10', 2, 24, 70.1) is None


def test_outside_the_table_is_none_no_extrapolation():
    assert header_span_r602_7_1('2x8', 2, 11.9) is None
    assert header_span_r602_7_1('2x8', 2, 36.1) is None
    assert header_span_r602_7_1('2x4', 1, 24) is None            # no 1-ply 2x4 row
    assert header_span_r602_7_1('2x4', 3, 24) is None
    assert header_span_r602_7_1('2x6', 4, 24) is None
    assert header_span_r602_7_1('2x14', 2, 24) is None
    assert header_span_r602_7_1('2x8', 5, 24) is None
    assert header_span_r602_7_1('2x8', 2, 24, supporting='three_floors') is None
    assert header_span_r602_7_1('2x8', 2, 24, -1) is None
    assert header_span_r602_7_1('2x8', 2, 'wide') is None
    assert header_span_r602_7_1('2x8', None, 24) is None
    assert header_span_r602_7_1('2x8', 2, float('nan')) is None
    assert header_span_r602_7_1('2x8', 2, 24, float('inf')) is None
    assert header_span_r602_7_1(None, 2, 24) is None


def test_floors_shorten_the_span_and_size_text_is_flexible():
    base = header_span_r602_7_1('2x10', 2, 24)[0]
    one = header_span_r602_7_1('2x10', 2, 24, supporting='roof_ceiling_1_center_floor')[0]
    clear = header_span_r602_7_1('2x10', 2, 24, supporting='roof_ceiling_1_clear_floor')[0]
    two = header_span_r602_7_1('2x10', 2, 24, supporting='roof_ceiling_2_clear_floors')[0]
    assert base > one > clear > two
    assert header_span_r602_7_1('2-2x10', 2, 24) == header_span_r602_7_1(' 2X10 ', 2, 24)
    assert header_span_r602_7_1('2x10', '2', '24') == header_span_r602_7_1('2x10', 2, 24)


def test_docstring_example_runs():
    res = doctest.testmod(ct, verbose=False)
    assert res.failed == 0 and res.attempted >= 1
