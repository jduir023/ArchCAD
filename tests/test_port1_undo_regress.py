# -*- coding: utf-8 -*-
"""port1 undo/redo regressions found in the feature walk (H1, H2) and the
follow-ups: preferred offset, status notices.

Scene is Wren's: 360x240 box with a wall down the middle (x=180), drawn
top, right, bottom, left, middle; openings placed the way her script did.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from tests._offscreen import app
from items import DoorItem, WallItem, WindowItem, RoomItem
from canvas import CADCanvas, _MoveCmd


def _place(c, item, x, y, width):
    c.scene().addItem(item)
    hit = c._nearest_wall_hit(QPointF(x, y))
    assert hit is not None, (x, y)
    c._place_opening_on_wall(item, hit, width)
    return item


def build(c):
    walls = {}
    for key, a, b in (('top', (0, 0), (360, 0)), ('right', (360, 0), (360, 240)),
                      ('bottom', (360, 240), (0, 240)), ('left', (0, 240), (0, 0)),
                      ('mid', (180, 0), (180, 240))):
        w = WallItem(a[0], a[1], b[0], b[1], 'exterior_6' if key != 'mid' else 'interior')
        c.scene().addItem(w)
        walls[key] = w
    ops = {
        'door_top': _place(c, DoorItem(36), 120, 0, 36),
        'win_top': _place(c, WindowItem(36, 0, 36), 264, 0, 36),
        'win_bot': _place(c, WindowItem(36, 0, 36), 300, 240, 36),
        'door_right': _place(c, DoorItem(36), 360, 120, 36),
        'win_l1': _place(c, WindowItem(36, 0, 36), 0, 96, 36),
        'win_l2': _place(c, WindowItem(36, 0, 36), 0, 156, 36),
    }
    return walls, ops


def snap(walls, ops):
    out = {}
    for k, w in walls.items():
        out[k] = tuple(round(v, 3) for v in w.scene_line())
    for k, o in ops.items():
        out[k] = (round(o.pos().x(), 3), round(o.pos().y(), 3),
                  round(o.offset_in, 3), o.wall_id)
    return out


def shifted(base, dx, dy):
    out = {}
    for k, v in base.items():
        if len(v) == 4 and not isinstance(v[3], str) and v[3] is not None:   # wall line
            out[k] = (v[0] + dx, v[1] + dy, v[2] + dx, v[3] + dy)
        else:
            out[k] = (v[0] + dx, v[1] + dy, v[2], v[3])
    return out


def _canvas():
    app()
    c = CADCanvas()
    c.resize(900, 700)
    return c


def _select_all(c):
    c.scene().clearSelection()
    for it in c.scene().items():
        if isinstance(it, (WallItem, DoorItem, WindowItem)):
            it.setSelected(True)


def test_scene_matches_wrens_numbers():
    c = _canvas()
    walls, ops = build(c)
    s = snap(walls, ops)
    assert s['door_top'][:3] == (102.0, 0.0, 102.0)
    assert s['door_right'][:3] == (360.0, 102.0, 102.0)
    assert s['win_top'][:3] == (246.0, 0.0, 246.0)
    assert s['win_bot'][:3] == (318.0, 240.0, 42.0)
    assert s['win_l1'][:3] == (0.0, 114.0, 126.0)
    assert s['win_l2'][:3] == (0.0, 174.0, 66.0)


def test_h1_nudge_12_moves_everything_exactly_and_undo_redo_restore():
    c = _canvas()
    c._snap = 12
    walls, ops = build(c)
    base = snap(walls, ops)
    _select_all(c)
    QTest.keyClick(c, Qt.Key.Key_Down)
    assert snap(walls, ops) == shifted(base, 0, 12)
    c._undo_stack.undo()
    assert snap(walls, ops) == base
    c._undo_stack.redo()
    assert snap(walls, ops) == shifted(base, 0, 12)
    c._undo_stack.undo()
    assert snap(walls, ops) == base


def test_h1_move_cmd_is_order_independent():
    for order in ('walls_first', 'openings_first'):
        c = _canvas()
        walls, ops = build(c)
        base = snap(walls, ops)
        items = list(walls.values()) + list(ops.values())
        if order == 'openings_first':
            items = list(ops.values()) + list(walls.values())
        data = [(it, QPointF(it.pos()), it.pos() + QPointF(0, 48)) for it in items]
        c._undo_stack.push(_MoveCmd(data))
        assert snap(walls, ops) == shifted(base, 0, 48), order
        c._undo_stack.undo()
        assert snap(walls, ops) == base, order
        c._undo_stack.redo()
        assert snap(walls, ops) == shifted(base, 0, 48), order


def test_h1_mouse_drag_48_then_undo_redo():
    c = _canvas()
    c._snap = 12
    c.show()
    walls, ops = build(c)
    c.resetTransform()
    c.centerOn(180, 120)
    base = snap(walls, ops)
    _select_all(c)
    vp = c.viewport()
    a = c.mapFromScene(QPointF(60, 0))
    b = c.mapFromScene(QPointF(60, 48))
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, a)
    for k in range(1, 11):
        from PySide6.QtCore import QPoint
        QTest.mouseMove(vp, QPoint(a.x() + (b.x() - a.x()) * k // 10,
                                   a.y() + (b.y() - a.y()) * k // 10))
        app().processEvents()
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, b)
    app().processEvents()
    assert snap(walls, ops) == shifted(base, 0, 48)
    c._undo_stack.undo()
    assert snap(walls, ops) == base
    c._undo_stack.redo()
    assert snap(walls, ops) == shifted(base, 0, 48)
    c._undo_stack.undo()
    assert snap(walls, ops) == base


def test_single_opening_still_slides_along_its_wall():
    c = _canvas()
    walls, ops = build(c)
    d = ops['door_top']
    walls['top'].setSelected(False)
    d.setSelected(True)
    c._undo_stack.push(_MoveCmd([(d, QPointF(d.pos()), d.pos() + QPointF(30, 20))]))
    assert d.pos().y() == 0.0 and d.offset_in == 132.0
    c._undo_stack.undo()
    assert d.offset_in == 102.0 and d.pos().x() == 102.0


def _room_and_window(c):
    from mainwindow import MainWindow  # noqa: F401
    r = RoomItem(360, 240)
    r.setPos(0, 0)
    c.scene().addItem(r)
    return r


def test_h2_estimator_room_resize_and_undo_restore_openings():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        walls, ops = build(c)
        room = _room_and_window(c)
        base = snap(walls, ops)
        win._est_resize_room(room, 240.0, 240.0)
        now = snap(walls, ops)
        assert now['win_top'][:3] == (204.0, 0.0, 204.0)        # 246+36 > 240: clamped in
        assert now['win_bot'][:3] == (198.0, 240.0, 42.0)       # keeps its offset from the wall start
        assert now['door_right'][:3] == (240.0, 102.0, 102.0)
        assert now['door_top'][:3] == (102.0, 0.0, 102.0)
        c._undo_stack.undo()
        assert snap(walls, ops) == base
        assert ops['win_top'].pos().x() == 246.0
        assert ops['win_bot'].pos().x() == 318.0
        c._undo_stack.redo()
        assert snap(walls, ops) == now
        c._undo_stack.undo()
        assert snap(walls, ops) == base
        # grow: openings keep their absolute offsets
        win._est_resize_room(room, 480.0, 240.0)
        grown = snap(walls, ops)
        assert grown['win_top'][:3] == (246.0, 0.0, 246.0)
        assert grown['win_bot'][:3] == (438.0, 240.0, 42.0)
        c._undo_stack.undo()
        assert snap(walls, ops) == base
        # shrink to the 36" minimum then undo
        win._est_resize_room(room, 36.0, 240.0)
        c._undo_stack.undo()
        assert snap(walls, ops) == base
        assert all(o.wall_id for o in ops.values())
    finally:
        win.close()


def test_a_clamped_opening_returns_to_its_offset_when_wall_regrows():
    c = _canvas()
    walls, ops = build(c)
    w = walls['top']
    win = ops['win_top']                     # offset 246, 36 wide
    w.setLine(0, 0, 240, 0)
    assert win.offset_in == 204.0 and win.pos().x() == 204.0
    w.setLine(0, 0, 300, 0)                  # 246+36 = 282 fits
    assert win.offset_in == 246.0 and win.pos().x() == 246.0
    w.setLine(0, 0, 240, 0)
    w.setLine(0, 0, 260, 0)                  # still too short: stays clamped
    assert win.offset_in == 224.0
    w.setLine(0, 0, 360, 0)
    assert win.offset_in == 246.0
    # an explicit slide forgets the old wish
    w.setLine(0, 0, 240, 0)
    win.setPos(win.pos() + QPointF(-30, 0))
    w.setLine(0, 0, 360, 0)
    assert win.offset_in == 174.0


def test_b_status_notices_for_detach_and_wall_delete():
    c = _canvas()
    msgs = []
    c.status_notice.connect(msgs.append)
    c.show()
    walls, ops = build(c)
    walls['left'].setLine(0, 30, 0, 0)        # 30" wall, 36" windows
    assert ops['win_l1'].wall_id is None
    assert any('2 openings detached' in m for m in msgs)
    msgs.clear()
    c.scene().clearSelection()
    walls['right'].setSelected(True)
    c.delete_selected()
    assert any('were on the deleted wall' in m for m in msgs)
    c._undo_stack.undo()
    assert ops['door_right'].wall_id == walls['right'].item_id
