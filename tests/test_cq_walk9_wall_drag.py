"""cq-walk9 (owner pt942u item 5): dragging a wall end in 3D lengthens / shortens
that same wall in 2D and keeps its corners joined (one undo puts it all back)."""
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication, QGraphicsScene

import edit3d
import resize_handles
from items import WallItem, RoomItem

_app = QApplication.instance() or QApplication([])


def _box():
    sc = QGraphicsScene()
    n = WallItem(0, 0, 240, 0, 'exterior_6')
    e = WallItem(240, 0, 240, 144, 'exterior_6')
    s = WallItem(240, 144, 0, 144, 'exterior_6')
    w = WallItem(0, 144, 0, 0, 'exterior_6')
    for it in (n, e, s, w):
        sc.addItem(it)
    return sc, n, e, s, w


def _joined(walls):
    ends = [p for w in walls for p in edit3d.wall_endpoints(w)]
    for p in ends:
        assert sum(1 for q in ends if abs(p[0] - q[0]) < 0.5 and abs(p[1] - q[1]) < 0.5) >= 2, p


def test_drag_east_end_lengthens_the_same_wall_corners_joined():
    sc, n, e, s, w = _box()
    a, idx = resize_handles.resize_from_plan_delta(n, (240.0, 0.0), (288.0, 0.0))
    assert idx == 1
    assert edit3d.scene_line(n) == (0.0, 0.0, 288.0, 0.0)
    assert edit3d.scene_line(e) == (288.0, 0.0, 288.0, 144.0)     # east wall moved with the end
    assert edit3d.scene_line(s) == (288.0, 144.0, 0.0, 144.0)     # south wall stretched to it
    assert edit3d.scene_line(w) == (0.0, 144.0, 0.0, 0.0)
    _joined([n, e, s, w])


def test_drag_shortens_and_undo_restores_everything():
    sc, n, e, s, w = _box()
    a = resize_handles.adapter_for(n)
    before = a.state()
    resize_handles.resize_from_plan_delta(n, (0.0, 0.0), (48.0, 0.0))
    assert edit3d.scene_line(n) == (48.0, 0.0, 240.0, 0.0)
    assert edit3d.scene_line(w) == (48.0, 144.0, 48.0, 0.0)
    _joined([n, e, s, w])
    cmd = resize_handles.ResizeCmd(a, before, a.state())
    cmd.redo()
    cmd.undo()
    assert edit3d.scene_line(n) == (0.0, 0.0, 240.0, 0.0)
    assert edit3d.scene_line(w) == (0.0, 144.0, 0.0, 0.0)
    assert edit3d.scene_line(s) == (240.0, 144.0, 0.0, 144.0)


def test_free_end_only_moves_that_wall():
    sc = QGraphicsScene()
    a = WallItem(0, 0, 120, 0)
    b = WallItem(300, 300, 400, 300)
    sc.addItem(a)
    sc.addItem(b)
    resize_handles.resize_from_plan_delta(a, (120.0, 0.0), (96.0, 0.0))
    assert edit3d.scene_line(a) == (0.0, 0.0, 96.0, 0.0)
    assert edit3d.scene_line(b) == (300.0, 300.0, 400.0, 300.0)


def test_room_edge_follows_the_moved_corner_wall():
    sc, n, e, s, w = _box()
    room = RoomItem(240, 144)
    sc.addItem(room)
    resize_handles.resize_from_plan_delta(n, (240.0, 0.0), (288.0, 0.0))
    x, y, rw, rh = edit3d.room_rect(room)
    assert abs(x) < 0.5 and abs(rw - 288.0) < 0.5 and abs(rh - 144.0) < 0.5
