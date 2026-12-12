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


