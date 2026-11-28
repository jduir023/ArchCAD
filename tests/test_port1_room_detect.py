# -*- coding: utf-8 -*-
"""Port item 2: automatic room detection from walls (Premier Plan Studio).

The overlay is derived from the walls: off by default, never saved, never
adds items, so drawings, files and takeoffs stay as they were.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from pytest import approx

from tests._offscreen import app
from items import WallItem
from canvas import CADCanvas
from metal_palette import WallFinish
from room_detect import WallSeg, detect_by_story, walls_from_acad_items

ROOT = Path(__file__).resolve().parents[1]
WREN = ROOT / 'test_data' / 'wren-test-house-20261127.acad'


def _canvas():
    app()
    return CADCanvas()


def _rect(c, w=480, h=360, kind='exterior_6', story=1, x=0, y=0):
    walls = [WallItem(x, y, x + w, y, kind), WallItem(x + w, y, x + w, y + h, kind),
             WallItem(x + w, y + h, x, y + h, kind), WallItem(x, y + h, x, y, kind)]
    for wl in walls:
        wl.story = story
        c.scene().addItem(wl)
    return walls


def test_story_zero_basement_is_kept():
    segs = [WallSeg('a', (0, 0), (240, 0), 6, story=0),
            WallSeg('b', (240, 0), (240, 240), 6, story=0),
            WallSeg('c', (240, 240), (0, 240), 6, story=0),
            WallSeg('d', (0, 240), (0, 0), 6, story=0)]
    out = detect_by_story(segs)
    assert list(out) == [0] and out[0].rooms[0].story == 0
    items = [{'type': 'wall', 'id': 'w', 'x1': 0, 'y1': 0, 'x2': 10, 'y2': 0,
              'wall_type': 'interior', '_story': 0},
             {'type': 'wall', 'id': 'v', 'x1': 0, 'y1': 0, 'x2': 10, 'y2': 0,
              'wall_type': 'interior', 'thickness_in': 10}]
    s0, s1 = walls_from_acad_items(items)
    assert s0.story == 0 and s1.story == 1 and s1.t == 10.0


def test_canvas_detects_rectangle_clear_inside_area():
    c = _canvas()
    _rect(c)
    rooms = c.detected_rooms()
    assert len(rooms) == 1
    assert rooms[0].area_sqft == approx(39.5 * 29.5, rel=1e-3)


def test_thickness_override_changes_clear_area():
    c = _canvas()
    walls = _rect(c)
    for w in walls:
        w.set_finish(WallFinish(thickness_in=12.0))
    assert c.detected_rooms()[0].area_sqft == approx(39 * 29, rel=1e-3)


def test_partition_makes_two_rooms_and_cache_follows_edits():
    c = _canvas()
    _rect(c)
    part = WallItem(240, 0, 240, 360, 'interior')
    c.scene().addItem(part)
    rooms = c.detected_rooms()
    assert len(rooms) == 2
    assert c.detected_rooms() is rooms           # cached
    part.setLine(0, 0, 0, 0)
    part.setLine(300, 0, 300, 360)
    rooms2 = c.detected_rooms()
    assert rooms2 is not rooms and len(rooms2) == 2


def test_stories_are_separate_and_plan_floor_filter_applies():
    c = _canvas()
    _rect(c, story=0)
    _rect(c, w=240, h=240, story=2, x=600)
    assert sorted(r.story for r in c.detected_rooms()) == [0, 2]
    c.set_plan_floor(2)
    assert [r.story for r in c.detected_rooms()] == [2]


def test_overlay_off_by_default_draws_when_on_and_adds_nothing():
    c = _canvas()
    _rect(c)
    c.resize(400, 300)
    n = len(c.scene().items())
    assert c._show_room_dims is False
    off = c.grab().toImage()
    c.set_show_room_dims(True)
    on = c.grab().toImage()
    assert len(c.scene().items()) == n
    assert off != on
    c.set_show_room_dims(False)
    assert c.grab().toImage() == off


def test_old_file_loads_unchanged_and_detection_is_not_saved():
    raw = json.loads(WREN.read_text(encoding='utf-8'))
    c = _canvas()
    assert c.open_project(str(WREN))
    before = sorted(json.dumps(i.to_dict(), sort_keys=True) for i in c.scene().items()
                    if hasattr(i, 'to_dict') and i.parentItem() is None)
    c.set_show_room_dims(True)
    c.detected_rooms()
    after = sorted(json.dumps(i.to_dict(), sort_keys=True) for i in c.scene().items()
                   if hasattr(i, 'to_dict') and i.parentItem() is None)
    assert before == after
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'w.acad')
        c.project_path = path
        assert c.save_project()
        saved = json.loads(Path(path).read_text(encoding='utf-8'))
        assert len(saved['items']) == len(raw['items'])
        assert 'rooms_detected' not in saved and 'detected' not in json.dumps(saved)


def test_view_menu_toggle():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        assert win._act_room_dims.isCheckable() and not win._act_room_dims.isChecked()
        win._act_room_dims.setChecked(True)
        assert win._canvas._show_room_dims is True
        win._act_room_dims.setChecked(False)
        assert win._canvas._show_room_dims is False
    finally:
        win.close()
