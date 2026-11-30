# -*- coding: utf-8 -*-
"""Port item 1: wall-hosted doors and windows (Premier Plan Studio).

An opening placed on a wall stores wall_id + offset_in and follows the wall
when it moves or changes length. Old .acad files load with the same
positions; openings that already sit on a wall are bound in place.
"""
from __future__ import annotations

import json
import math
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QLineF, QPointF

from tests._offscreen import app
from items import DoorItem, WallItem, WindowItem, _LineResizeCmd
from canvas import CADCanvas, _MoveCmd

ROOT = Path(__file__).resolve().parents[1]
WREN = ROOT / 'test_data' / 'wren-test-house-20261127.acad'


def _canvas():
    app()
    return CADCanvas()


def _wall(c, x1=0, y1=0, x2=240, y2=0, kind='exterior_6'):
    w = WallItem(x1, y1, x2, y2, kind)
    c.scene().addItem(w)
    return w


def _place(c, item, x, y, width):
    c.scene().addItem(item)
    hit = c._nearest_wall_hit(QPointF(x, y))
    assert hit is not None
    c._place_opening_on_wall(item, hit, width)
    return item


def test_placed_door_is_hosted_and_round_trips_in_dict():
    c = _canvas()
    w = _wall(c)
    d = _place(c, DoorItem(36), 100, 2, 36)
    assert d.wall_id == w.item_id
    assert d.offset_in == 82.0          # centered on x=100, start 100 - 18
    dd = d.to_dict()
    assert dd['wall_id'] == w.item_id and dd['offset_in'] == 82.0
    d2 = DoorItem.from_dict(dd)
    assert d2.wall_id == w.item_id and d2.offset_in == 82.0


def test_free_door_dict_has_no_new_keys():
    d = DoorItem(36)
    d.setPos(10, 20)
    assert set(d.to_dict()) == {'type', 'id', 'x', 'y', 'width', 'height', 'rotation'}
    win = WindowItem(36, 0, 36)
    assert set(win.to_dict()) == {'type', 'id', 'x1', 'y1', 'x2', 'y2', 'height'}


def test_door_and_window_follow_a_moved_wall_and_undo():
    c = _canvas()
    w = _wall(c)
    d = _place(c, DoorItem(36), 100, 0, 36)
    win = _place(c, WindowItem(48, 0, 36), 190, 0, 48)
    old = QPointF(w.pos())
    c._undo_stack.push(_MoveCmd([(w, old, QPointF(0, 120))]))
    assert (d.pos().x(), d.pos().y()) == (82.0, 120.0)
    assert (win.pos().x(), win.pos().y()) == (166.0, 120.0)
    c._undo_stack.undo()
    assert (d.pos().x(), d.pos().y()) == (82.0, 0.0)
    assert (win.pos().x(), win.pos().y()) == (166.0, 0.0)


def test_rotated_wall_carries_angle():
    c = _canvas()
    w = _wall(c)
    d = _place(c, DoorItem(36), 60, 0, 36)
    w.setLine(QLineF(0, 0, 0, 240))          # now vertical, +y
    assert abs(d.rotation() - 90.0) < 1e-6
    assert abs(d.pos().x()) < 1e-6 and abs(d.pos().y() - 42.0) < 1e-6


def test_drag_slides_along_the_wall():
    c = _canvas()
    _wall(c)
    d = _place(c, DoorItem(36), 100, 0, 36)
    d.setPos(150, 37)                       # dragged off the wall
    assert d.pos().y() == 0.0 and d.pos().x() == 150.0
    assert d.offset_in == 150.0
    d.setPos(500, 0)                        # past the end: clamped flush
    assert d.offset_in == 240 - 36


def test_shortened_wall_clamps_and_undo_restores_offset():
    c = _canvas()
    w = _wall(c)
    d = _place(c, DoorItem(36), 200, 0, 36)     # offset 182
    c._undo_stack.push(_LineResizeCmd(w, QLineF(w.line()), QLineF(0, 0, 120, 0)))
    assert d.offset_in == 84.0 and d.pos().x() == 84.0
    c._undo_stack.undo()
    assert d.offset_in == 182.0 and d.pos().x() == 182.0 and d.wall_id == w.item_id


def test_wall_shorter_than_opening_detaches_it():
    c = _canvas()
    w = _wall(c)
    d = _place(c, DoorItem(36), 100, 0, 36)
    w.setLine(QLineF(0, 0, 30, 0))
    assert d.wall_id is None
    assert d.pos().x() == 82.0                 # stays at its last pose
    w.setLine(QLineF(0, 0, 100, 0))            # 82+36 does not fit yet
    assert d.wall_id is None
    w.setLine(QLineF(0, 0, 240, 0))            # fits at the stored offset
    assert d.wall_id == w.item_id and d.offset_in == 82.0 and d.pos().x() == 82.0


def test_door_turned_180_keeps_its_swing_side_when_wall_moves():
    c = _canvas()
    w = _wall(c)
    d = _place(c, DoorItem(36), 100, 0, 36)      # hinge at 82
    d.setRotation(180)                            # hinge stays, leaf flips
    assert d.wall_id == w.item_id and d._host_flip
    assert d.offset_in == 82.0 - 36.0
    w.setPos(0, 60)
    assert abs(d.rotation() - 180.0) < 1e-6
    assert (d.pos().x(), d.pos().y()) == (82.0, 60.0)


def test_rotating_a_hosted_door_flips_swing_instead_of_detaching():
    c = _canvas()
    w = _wall(c)
    d = _place(c, DoorItem(36), 100, 0, 36)
    d.setSelected(True)
    c._rotate_selection(90)
    assert d.wall_id == w.item_id and d.swing == 'right' and abs(d.rotation()) < 1e-6
    c._rotate_selection(-90)
    assert d.swing == 'right' and d.direction == 'out'
    c._undo_stack.undo()
    assert d.style_state() == ('interior', 'right', 'in')
    c._undo_stack.undo()
    assert d.style_state() == ('interior', 'left', 'in') and d.wall_id == w.item_id


def test_paste_wall_and_door_rehosts_on_the_copy():
    c = _canvas()
    w = _wall(c)
    d = _place(c, DoorItem(36), 100, 0, 36)
    new = c.paste_items([w.to_dict(), d.to_dict()], 0, 96)
    nw = [i for i in new if isinstance(i, WallItem)][0]
    nd = [i for i in new if isinstance(i, DoorItem)][0]
    assert nw.item_id != w.item_id and nd.wall_id == nw.item_id
    nw.setPos(0, 24)
    assert nd.pos().y() == 120.0 and d.pos().y() == 0.0


def test_paste_door_alone_is_free():
    c = _canvas()
    _wall(c)
    d = _place(c, DoorItem(36), 100, 0, 36)
    nd = c.paste_items([d.to_dict()], 0, 300)[0]
    assert nd.wall_id is None


def test_save_writes_v3_and_reopens_hosted():
    c = _canvas()
    w = _wall(c)
    d = _place(c, DoorItem(36), 100, 0, 36)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'hosted.acad')
        c.project_path = path
        assert c.save_project()
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        assert data['version'] == 3 and data['schema'] == 'denncad-v3-hosted-openings'
        c2 = _canvas()
        assert c2.open_project(path)
        d2 = [i for i in c2.scene().items() if isinstance(i, DoorItem)][0]
        w2 = [i for i in c2.scene().items() if isinstance(i, WallItem)][0]
        assert d2.wall_id == w.item_id and d2.offset_in == 82.0
        w2.setPos(12, 0)
        assert d2.pos().x() == 94.0


def test_old_v2_file_loads_with_same_positions_and_binds_in_place():
    raw = json.loads(WREN.read_text(encoding='utf-8'))
    assert raw['version'] == 2
    c = _canvas()
    assert c.open_project(str(WREN))
    by_id = {i.item_id: i for i in c.scene().items() if hasattr(i, 'item_id')}
    bound = 0
    for d in raw['items']:
        if d['type'] not in ('door', 'window'):
            continue
        it = by_id[d['id']]
        out = it.to_dict()
        for k, v in d.items():
            if k == 'layer_idx':
                continue
            assert out[k] == v, (d['id'], k, out[k], v)
        bound += 1 if it.wall_id else 0
    # 6 of 19 openings sit on a drawn wall; the rest are on room edges only
    # and stay free (positions above are unchanged either way).
    assert bound == 6, bound


def test_old_file_takeoff_is_unchanged_by_hosting_keys():
    from estimator import MaterialEstimator
    import test_takeoff_accuracy as T
    raw = json.loads(WREN.read_text(encoding='utf-8'))['items']
    c = _canvas()
    c.open_project(str(WREN))
    loaded = [i.to_dict() for i in c.scene().items()
              if hasattr(i, 'to_dict') and i.parentItem() is None]
    assert any('wall_id' in d for d in loaded)
    s = T._settings(T._sections(False))
    a = MaterialEstimator().run([dict(d) for d in raw], s).render_list()
    b = MaterialEstimator().run(loaded, T._settings(T._sections(False))).render_list()
    assert a == b


def test_properties_wall_host_frame_offset_and_detach():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        w = _wall(c)
        d = _place(c, DoorItem(36), 100, 0, 36)
        d.setSelected(True)
        win._on_selection_changed([d])
        assert not win._prop_host_frame.isHidden()
        assert win._prop_host_offset.value() == 82.0
        win._prop_host_offset.setText("5' 0\"")
        win._prop_commit_host_offset()
        assert d.offset_in == 60.0 and d.pos().x() == 60.0
        win._prop_host_detach_clicked()
        assert d.wall_id is None
        c._undo_stack.undo()
        assert d.wall_id == w.item_id
        c._undo_stack.undo()
        assert d.offset_in == 82.0 and d.pos().x() == 82.0
        win._on_selection_changed([w])
        assert win._prop_host_frame.isHidden()
    finally:
        win.close()
