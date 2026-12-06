"""Owner t883u/t886u: the means-of-egress rows added to the app's Code Check
(code_checks_irc.check_means_of_egress) with the values in code_tables."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from code_tables import KY_DEFAULTS, EGRESS_DOOR_MIN_CLEAR_W_IN, HALLWAY_MIN_WIDTH_IN
from estimator import CodeChecker, EstimatorSettings


def _run(items, **kw):
    return CodeChecker().run(items, EstimatorSettings(**kw), KY_DEFAULTS.copy())


def _rows(rep, prefix):
    return [i for i in rep.issues if i.element.startswith(prefix)]


def _room(x, y, w, h, label):
    return {'type': 'room', 'id': f'r{x}{y}{label}', 'x': x, 'y': y, 'w': w, 'h': h, 'label': label}


def _walls(x, y, w, h):
    pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
    return [{'type': 'wall', 'id': f'w{i}', 'x1': a[0], 'y1': a[1], 'x2': b[0], 'y2': b[1],
             'wall_type': 'exterior_6'} for i, (a, b) in enumerate(zip(pts, pts[1:]))]


def _door(x, y, w, style, h=80):
    return {'type': 'door', 'id': f'd{x}{style}', 'x': x, 'y': y, 'width': w, 'height': h,
            'rotation': 0, 'door_style': style}


def _house(door_w=36, style='entry', hall_w=48):
    items = [_room(0, 0, 288, 192, 'Living'), _room(0, 192, 288, hall_w, 'Hall')]
    items += _walls(0, 0, 288, 192 + hall_w)
    items.append(_door(120, 0, door_w, style))
    return items


def test_exit_door_36_entry_passes():
    rows = _rows(_run(_house()), 'Exit door R311.2')
    assert [r.severity for r in rows] == ['OK']


def test_exit_door_too_narrow_fails():
    assert EGRESS_DOOR_MIN_CLEAR_W_IN == 32
    rows = _rows(_run(_house(door_w=30)), 'Exit door R311.2')
    assert [r.severity for r in rows] == ['ERROR']


def test_overhead_door_is_not_an_exit_door():
    rows = _rows(_run(_house(door_w=120, style='overhead')), 'Exit door R311.2')
    assert [r.severity for r in rows] == ['ERROR']


def test_hall_width_uses_the_table_value():
    assert HALLWAY_MIN_WIDTH_IN == 36
    assert [r.severity for r in _rows(_run(_house(hall_w=48)), 'Hallway R311.6')] == ['OK']
    assert [r.severity for r in _rows(_run(_house(hall_w=24)), 'Hallway R311.6')] == ['ERROR']


def test_shed_needs_a_man_door():
    shed = [_room(0, 0, 120, 144, 'Shed')] + _walls(0, 0, 120, 144)
    no_door = _rows(_run(shed, building_type='shed'), 'Exit door R311')
    assert no_door and no_door[0].severity == 'ERROR'
    ok = _rows(_run(shed + [_door(42, 0, 36, 'entry')], building_type='shed'), 'Exit door R311')
    assert ok and ok[0].severity == 'OK'
