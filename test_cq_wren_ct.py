# -*- coding: utf-8 -*-
"""Regression tests for Wren 2's PC click-through of cq-fix-ux1 @ 6f760a3 (BUG-6f760a3-1, -2, -3)."""
import math
import os
import shutil
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))


def _win(tmp_path, rel='samples/garage.acad'):
    tmp_path.mkdir(exist_ok=True)
    from tests._offscreen import app as _make_app
    from mainwindow import MainWindow
    app = _make_app()
    dst = tmp_path / os.path.basename(rel)
    shutil.copyfile(os.path.join(HERE, rel), dst)
    w = MainWindow()
    assert w._canvas.open_project(str(dst))
    app.processEvents()
    return w


def _dispose(w):
    from tests._offscreen import dispose_window
    dispose_window(w)


def _rooms(w):
    return [i for i in w._canvas.scene().items() if getattr(i, 'item_type', '') == 'room']


def _walls(w):
    from items import WallItem
    return [i for i in w._canvas.scene().items() if isinstance(i, WallItem)]


# -- BUG-1: a plain 2D drag of a wall carries the room --------------------------------------------

def _mouse(cv, kind, vp_pt):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    t = {'press': QEvent.Type.MouseButtonPress, 'move': QEvent.Type.MouseMove,
         'release': QEvent.Type.MouseButtonRelease}[kind]
    btn = Qt.MouseButton.NoButton if kind == 'release' else Qt.MouseButton.LeftButton
    btns = Qt.MouseButton.NoButton if kind == 'release' else Qt.MouseButton.LeftButton
    if kind == 'move':
        btn = Qt.MouseButton.NoButton
    p = QPointF(float(vp_pt.x()), float(vp_pt.y()))
    ev = QMouseEvent(t, p, cv.viewport().mapToGlobal(p), Qt.MouseButton.LeftButton if kind != 'move' else btn,
                     btns, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(cv.viewport(), ev)


def _drag_wall_2d(w, wall, dx, dy, along=0.5):
    from PySide6.QtCore import QPointF
    import edit3d
    cv = w._canvas
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    cv.resize(1000, 800)
    QApplication.instance().processEvents()
    cv.resetTransform()
    cv.scale(2.0, 2.0)                                   # 0.5 in per pixel
    cv.centerOn(QPointF(200.0, 144.0))
    QApplication.instance().processEvents()
    x1, y1, x2, y2 = edit3d.scene_line(wall)
    mid = QPointF(x1 + (x2 - x1) * along, y1 + (y2 - y1) * along)
    cv.scene().clearSelection()
    a = cv.mapFromScene(mid)
    b = cv.mapFromScene(QPointF(mid.x() + dx, mid.y() + dy))
    _mouse(cv, 'press', a)
    steps = 6
    for k in range(1, steps + 1):
        _mouse(cv, 'move', type(a)(round(a.x() + (b.x() - a.x()) * k / steps),
                                   round(a.y() + (b.y() - a.y()) * k / steps)))
    _mouse(cv, 'release', b)


def test_wct1_2d_right_wall_drag_carries_the_room_and_is_one_undo(tmp_path):
    import edit3d
    w = _win(tmp_path)
    try:
        cv = w._canvas
        room = _rooms(w)[0]
        assert edit3d.room_rect(room) == (0.0, 0.0, 288.0, 288.0)
        wall = max(_walls(w), key=lambda x: min(edit3d.scene_line(x)[0], edit3d.scene_line(x)[2]))
        n0 = cv._undo_stack.count()
        _drag_wall_2d(w, wall, 24.0, 0.0)
        assert round(min(edit3d.scene_line(wall)[0], edit3d.scene_line(wall)[2])) == 312     # the wall moved
        x, y, rw, rh = edit3d.room_rect(room)
        assert (round(x), round(y), round(rw), round(rh)) == (0, 0, 312, 288)               # and the room follows
        assert cv._undo_stack.count() == n0 + 1                                              # one undo step
        cv._undo_stack.undo()
        assert round(min(edit3d.scene_line(wall)[0], edit3d.scene_line(wall)[2])) == 288
        assert edit3d.room_rect(room) == (0.0, 0.0, 288.0, 288.0)
        cv._undo_stack.redo()
        assert round(edit3d.room_rect(room)[2]) == 312
    finally:
        _dispose(w)


def test_wct1_2d_wall_drag_inward_and_horizontal_wall_and_unrelated_rooms(tmp_path):
    import edit3d
    from items import RoomItem
    w = _win(tmp_path)
    try:
        cv = w._canvas
        room = _rooms(w)[0]
        far = RoomItem(96, 96)                     # a room nowhere near the dragged wall stays as it is
        far.setPos(900.0, 900.0)
        cv.scene().addItem(far)
        bottom = [x for x in _walls(w) if edit3d.scene_line(x)[1] == edit3d.scene_line(x)[3] == 288.0][0]
        _drag_wall_2d(w, bottom, 0.0, -48.0, along=0.15)       # the bottom wall in by 4 ft (clear of the door)
        assert round(edit3d.room_rect(room)[3]) == 240 and round(edit3d.room_rect(room)[2]) == 288
        assert edit3d.room_rect(far) == (900.0, 900.0, 96.0, 96.0)
    finally:
        _dispose(w)


def test_wct1_rooms_dragged_with_their_walls_are_not_resized_twice(tmp_path):
    import edit3d
    from PySide6.QtCore import QPointF
    w = _win(tmp_path)
    try:
        room = _rooms(w)[0]
        wall = max(_walls(w), key=lambda x: min(edit3d.scene_line(x)[0], edit3d.scene_line(x)[2]))
        wall.moveBy(24.0, 0.0)                     # the canvas has already moved the item when it asks
        assert edit3d.rooms_follow_moved_walls([(wall, QPointF(0, 0), QPointF(24, 0))])
        # the room is part of the same drag (box selection): it translates, it is not also stretched
        assert edit3d.rooms_follow_moved_walls(
            [(wall, QPointF(0, 0), QPointF(24, 0)), (room, QPointF(0, 0), QPointF(24, 0))]) == {}
        # both vertical walls moved by the same amount: the room keeps its width
        left = min(_walls(w), key=lambda x: min(edit3d.scene_line(x)[0], edit3d.scene_line(x)[2]))
        left.moveBy(24.0, 0.0)
        mv = edit3d.rooms_follow_moved_walls([(wall, QPointF(0, 0), QPointF(24, 0)),
                                              (left, QPointF(0, 0), QPointF(24, 0))])
        (orect, nrect), = mv.values()
        assert nrect[2] == orect[2] and nrect[0] == orect[0] + 24.0
    finally:
        _dispose(w)


# -- BUG-2: a selected room resizes from its drawn handle in 3D ------------------------------------

class _Ev:
    def __init__(self, view_pt, shift=False):
        from PySide6.QtCore import QPointF
        self._p = QPointF(*view_pt)
        self._shift = shift

    def position(self):
        return self._p

    def button(self):
        from PySide6.QtCore import Qt
        return Qt.MouseButton.LeftButton

    def modifiers(self):
        from PySide6.QtCore import Qt
        return Qt.KeyboardModifier.ShiftModifier if self._shift else Qt.KeyboardModifier.NoModifier

    def accept(self):
        pass


class _View:
    """Enough of a 3D view for the controller: camera + ray, and a pick that returns a wall."""

    def __init__(self, cam, w=800, h=500):
        self._cam = cam
        self._size = (w, h)
        self.pick_res = {'hit': True, 'pos': (0.0, 0.0, 48.0)}

    def _wh(self):
        return self._size

    def ray_at(self, x, y):
        import viewer3d_denngl as vd
        return vd.DennGLWidget.ray_at(self, x, y)

    def pick_at(self, x, y, emit=False):
        return self.pick_res


def _ctl3d(w, monkeypatch, cam_center=(300.0, 300.0, 40.0)):
    import edit3d
    monkeypatch.setattr(w, '_refresh_3d_from_plan', lambda throttle=False, force=False: None)
    view = _View({'az': 0.85, 'el': 0.58, 'center': np.array(cam_center), 'dist': 1500.0})
    ctl = edit3d.Drag3DController(view)
    ctl.host = w
    w._edit3d_on = True
    shown = []

    class _G:
        def show(self, boxes):
            shown.append(len(boxes))

        def hide(self):
            shown.append('hide')
    ctl._ghost_w = _G()
    return view, ctl, shown


def _house_room(w):
    rooms = [r for r in _rooms(w)]
    assert rooms
    return max(rooms, key=lambda r: r.rect().width() * r.rect().height())


def test_wct2_selected_room_resizes_when_its_drawn_handle_is_dragged_even_if_the_pick_is_a_wall(tmp_path, monkeypatch):
    import edit3d
    w = _win(tmp_path, 'samples/house.acad')
    try:
        view, ctl, shown = _ctl3d(w, monkeypatch)
        room = _house_room(w)
        walls = _walls(w)
        sc = w._canvas.scene()
        sc.clearSelection()
        room.setSelected(True)
        # whatever is under the handle (the pick returns a wall there), the drawn handle wins
        monkeypatch.setattr(w, '_3d_item_for_pick', lambda res: walls[0])
        hits = edit3d.selected_room_handle_hits(w, view)
        assert len(hits) == 8
        r0 = edit3d.room_rect(room)
        n0 = w._canvas._undo_stack.count()
        for room_, idx, sp, plan in hits:
            if idx != 4:                                   # bottom-right corner handle
                continue
            tgt = edit3d.screen_point(view, plan[0] + 48.0, plan[1] + 24.0, 0.0)
            assert ctl.on_press(_Ev((sp[0] + 3, sp[1] - 2), True))
            assert ctl.on_move(_Ev(tgt, True))
            assert shown and all(n == 4 for n in shown)    # an outline of the room, no rebuild
            assert ctl.on_release(_Ev(tgt, True))
        r1 = edit3d.room_rect(room)
        assert r1[:2] == r0[:2]                            # the opposite corner stayed
        assert round(r1[2] - r0[2]) == 48 and round(r1[3] - r0[3]) == 24
        assert w._canvas._undo_stack.count() == n0 + 1      # one undo step
        w._canvas._undo_stack.undo()
        assert edit3d.room_rect(room) == r0
    finally:
        w._edit3d_on = False
        _dispose(w)


def test_wct2_room_handle_needs_selection_edit_on_and_a_press_on_the_handle(tmp_path, monkeypatch):
    import edit3d
    w = _win(tmp_path, 'samples/house.acad')
    try:
        view, ctl, shown = _ctl3d(w, monkeypatch)
        room = _house_room(w)
        walls = _walls(w)
        monkeypatch.setattr(w, '_3d_item_for_pick', lambda res: walls[0])
        w._canvas.scene().clearSelection()
        x, y, rw, rh = edit3d.room_rect(room)
        sp = edit3d.screen_point(view, x + rw, y + rh, 0.0)
        assert ctl.room_handle_at(*sp) is None                    # not selected: no handles
        room.setSelected(True)
        assert ctl.room_handle_at(*sp)[0] is room
        assert ctl.room_handle_at(sp[0] + 40, sp[1] + 40) is None  # not on a handle
        w._edit3d_on = False
        assert ctl.room_handle_at(*sp) is None                    # Edit in 3D off: nothing can edit
        w._edit3d_on = True
        # a press far from every handle still behaves as before (the picked wall, not the room)
        far = edit3d.screen_point(view, x + rw * 0.3, y + rh * 0.3, 0.0)
        assert ctl.on_press(_Ev(far, False))
        assert ctl._st['kind'] == 'wall'
    finally:
        w._edit3d_on = False
        _dispose(w)


