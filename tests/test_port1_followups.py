# -*- coding: utf-8 -*-
"""port1 follow-ups from the feature walk: (c) door look + first Interior size,
(d) multi-wall finish, (e) room-dimension labels, (f) material-list notice,
(g) plan marks for cladding/wainscot."""
from __future__ import annotations

import types
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QStyleOptionGraphicsItem

from tests._offscreen import app
from items import DoorItem, WallItem
from canvas import CADCanvas
from metal_palette import WallFinish, METAL_COLORS_BY_NAME

ROOT = Path(__file__).resolve().parents[1]
WREN = ROOT / 'test_data' / 'wren-test-house-20261127.acad'
RED = METAL_COLORS_BY_NAME['red']
GALV = METAL_COLORS_BY_NAME['galvalume']


def _canvas():
    app()
    c = CADCanvas()
    c.resize(800, 600)
    return c


def _house(c, w=360, h=240, x=0, y=0, kind='exterior_6'):
    walls = [WallItem(x, y, x + w, y, kind), WallItem(x + w, y, x + w, y + h, kind),
             WallItem(x + w, y + h, x, y + h, kind), WallItem(x, y + h, x, y, kind)]
    for wl in walls:
        c.scene().addItem(wl)
    return walls



def _image_bytes(img: QImage) -> bytes:
    """Pixel bytes of a QImage. PySide6 constBits() is a memoryview."""
    buf = img.constBits()
    n = img.sizeInBytes()
    if isinstance(buf, memoryview):
        return bytes(buf[:n])
    return bytes(memoryview(buf)[:n])


def _render(item) -> bytes:
    r = item.boundingRect()
    img = QImage(int(r.width()) + 2, int(r.height()) + 2, QImage.Format.Format_ARGB32)
    img.fill(QColor(255, 255, 255, 0))
    p = QPainter(img)
    p.translate(-r.left() + 1, -r.top() + 1)
    item.paint(p, QStyleOptionGraphicsItem())
    p.end()
    return _image_bytes(img)


# ── (c) ──────────────────────────────────────────────────────────────────────

def test_c_interior_and_entry_doors_look_different_defaults_unchanged():
    app()
    a, b = DoorItem(36), DoorItem(36)
    b.set_style('entry')
    assert _render(a) != _render(b)
    c = DoorItem(36)
    c.set_style('interior', 'left', 'in')
    assert _render(a) == _render(c)


def test_c_first_interior_pick_offers_32_inches():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        cv = win._canvas
        assert cv._door_width == 32 and cv._door_style == 'interior'
        win._cmb_door_style.activated.emit(win._cmb_door_style.findData('interior'))
        assert (cv._door_width, cv._door_height) == (32, 80.0)
        # A width picked afterwards is kept.
        win._cmb_door.setCurrentIndex(3)
        assert cv._door_width == 36
    finally:
        win.close()


# ── (d) ──────────────────────────────────────────────────────────────────────

def test_d_wall_finish_frame_applies_to_all_selected_walls_with_undo():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        cv = win._canvas
        walls = _house(cv)
        for w in walls:
            w.setSelected(True)
        win._on_selection_changed(list(walls))
        assert not win._prop_wfin_frame.isHidden()
        win._prop_wcolor.setCurrentIndex(win._prop_wcolor.findData(RED))
        assert all(w.finish.color == RED for w in walls)
        win._prop_wclad.setCurrentIndex(win._prop_wclad.findData('metal'))
        assert all(w.finish.cladding == 'metal' for w in walls)
        win._prop_wthick.setValue(8.0)
        assert all(w.thickness_in() == 8.0 for w in walls)
        cv._undo_stack.undo()
        assert all(w.thickness_in() == 6.0 for w in walls)
        cv._undo_stack.undo()
        cv._undo_stack.undo()
        assert all(w.finish == WallFinish() for w in walls)
        cv._undo_stack.redo()
        assert all(w.finish.color == RED for w in walls)
    finally:
        win.close()


def test_d_mixed_values_are_left_alone():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        cv = win._canvas
        walls = _house(cv)
        walls[0].set_finish(WallFinish(color=RED))
        walls[1].set_finish(WallFinish(color=GALV))
        for w in walls:
            w.setSelected(True)
        win._on_selection_changed(list(walls))
        assert win._prop_wcolor.currentData() == win._WFIN_MIXED
        win._prop_wclad.setCurrentIndex(win._prop_wclad.findData('siding'))
        assert [w.finish.color for w in walls] == [RED, GALV, None, None]
        assert all(w.finish.cladding == 'siding' for w in walls)
        # one wall alone: no mixed entry, its own value
        for w in walls:
            w.setSelected(False)
        walls[0].setSelected(True)
        win._on_selection_changed([walls[0]])
        assert win._prop_wcolor.findData(win._WFIN_MIXED) < 0
        assert win._prop_wcolor.currentData() == RED
    finally:
        win.close()


# ── (e) ──────────────────────────────────────────────────────────────────────

def _tags_clear(c, plan):
    from items import _ft
    rects = [c._tag_rect(t, x, y) for t, x, y in plan]
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert not a.intersects(b), (a, b)
    for it in c.scene().items():
        if isinstance(it, WallItem):
            x1, y1, x2, y2 = it.scene_line()
            import math
            ln = math.hypot(x2 - x1, y2 - y1)
            wr = c._tag_rect(_ft(ln / 12), (x1 + x2) / 2, (y1 + y2) / 2 - 6)
            for a in rects:
                assert not a.intersects(wr), (a, wr)


def test_e_room_labels_do_not_overlap_each_other_or_wall_tags():
    c = _canvas()
    _house(c)
    c.scene().addItem(WallItem(180, 0, 180, 240, 'interior'))
    plan = c.room_label_plan()
    texts = [t for t, _x, _y in plan]
    assert sum('sq ft' in t for t in texts) == 2
    assert len(plan) >= 6
    _tags_clear(c, plan)


def test_e_small_rooms_are_skipped():
    c = _canvas()
    _house(c)
    # 36x36 clear closet in the corner: 9 sq ft
    c.scene().addItem(WallItem(0, 42, 42, 42, 'exterior_6'))
    c.scene().addItem(WallItem(42, 0, 42, 42, 'exterior_6'))
    rooms = c.detected_rooms()
    assert any(r.area_sqft < 10 for r in rooms)
    plan = c.room_label_plan()
    assert not any(t == '9 sq ft' for t, _x, _y in plan)
    big = [r for r in rooms if r.area_sqft >= 10]
    assert sum('sq ft' in t for t, _x, _y in plan) == len(big)
    _tags_clear(c, plan)


# ── (f) ──────────────────────────────────────────────────────────────────────

def test_f_material_list_notice_only_when_finishes_or_styles_are_used():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        assert win._canvas.open_project(str(WREN))
        win._act_calculate_materials()
        assert 'not yet in the material list' not in win._est_warnings_text()
        assert 'not yet in the material list' not in win._est_owner_list_text(apply_filter=False)
        before = win._est_owner_list_text(apply_filter=False)
        wall = [i for i in win._canvas.scene().items() if isinstance(i, WallItem)][0]
        phrase = 'Some wall finishes / door styles are not yet in the material list'
        # Metal cladding with a color is read by the estimator now: no notice.
        wall.set_finish(WallFinish(cladding='metal', color=RED))
        win._est_refresh_warnings()
        assert phrase not in win._est_warnings_text()
        # Stone cladding is not priced: the notice shows, in every place.
        wall.set_finish(WallFinish(cladding='stone'))
        win._est_refresh_warnings()
        assert phrase in win._est_warnings_text()
        assert phrase in win._est_owner_list_text(apply_filter=False)
        assert not win._est_warnings.isHidden() and phrase in win._est_warnings.text()
        wall.set_finish(WallFinish())
        win._est_refresh_warnings()
        assert phrase not in win._est_warnings_text()
        # A door style is read now: no notice.
        door = [i for i in win._canvas.scene().items() if isinstance(i, DoorItem)][0]
        door.set_style('overhead')
        assert phrase not in win._est_warnings_text()
        door.set_style('interior', 'right', 'out')
        assert phrase not in win._est_warnings_text()
        assert win._est_owner_list_text(apply_filter=False) == before
    finally:
        win.close()


# ── (g) ──────────────────────────────────────────────────────────────────────

def test_g_plan_marks_for_cladding_and_wainscot():
    c = _canvas()
    walls = _house(c)
    top = walls[0]
    plain = _render(top)
    assert not top.has_finish_marks()
    top.set_finish(WallFinish(color=RED))
    assert not top.has_finish_marks()               # color alone: pen tint only
    top.set_finish(WallFinish())
    assert _render(top) == plain
    top.set_finish(WallFinish(cladding='siding'))
    sid = _render(top)
    assert top.has_finish_marks() and sid != plain
    top.set_finish(WallFinish(cladding='siding', wainscot='metal', wainscot_height_in=36.0))
    both = _render(top)
    assert both != sid
    top.set_finish(WallFinish(wainscot='stone', wainscot_height_in=36.0, stone_style='fieldstone'))
    assert _render(top) not in (plain, sid, both)
    top.set_finish(WallFinish(cladding='plain'))
    assert not top.has_finish_marks()


def test_g_marks_sit_on_the_outer_face():
    c = _canvas()
    walls = _house(c)
    n = c.wall_outward(walls[0].item_id)             # top wall
    assert n is not None and abs(n[0]) < 1e-6 and n[1] < -0.99
    n = c.wall_outward(walls[2].item_id)             # bottom wall
    assert n[1] > 0.99
    n = c.wall_outward(walls[1].item_id)             # right wall
    assert n[0] > 0.99
    assert walls[0].outward_normal()[1] < -0.99
    # no closed rooms: still a fixed side, never a crash
    c2 = _canvas()
    lone = WallItem(0, 0, 100, 0, 'exterior_6')
    c2.scene().addItem(lone)
    assert c2.wall_outward(lone.item_id) is None
    assert lone.outward_normal() == (0.0, -1.0)
