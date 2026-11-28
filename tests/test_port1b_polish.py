# -*- coding: utf-8 -*-
"""Optional polish after the port1 re-walk (cq-port1b)."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QLineF, QPointF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QStyleOptionGraphicsItem

from tests._offscreen import app
from items import DoorItem, WallItem, WindowItem, RoomItem, DimensionItem
from canvas import CADCanvas
from metal_palette import WallFinish, METAL_COLORS_BY_NAME

ROOT = Path(__file__).resolve().parents[1]
WREN = ROOT / 'test_data' / 'wren-test-house-20261127.acad'
RED = METAL_COLORS_BY_NAME['red']


def _canvas():
    app()
    c = CADCanvas()
    c.resize(800, 600)
    return c


def _place(c, item, x, y, width):
    c.scene().addItem(item)
    hit = c._nearest_wall_hit(QPointF(x, y))
    assert hit is not None
    c._place_opening_on_wall(item, hit, width)
    return item


def _wall(c, x1=0, y1=0, x2=240, y2=0, kind='exterior_6'):
    w = WallItem(x1, y1, x2, y2, kind)
    c.scene().addItem(w)
    return w


def _house(c, w=360, h=240):
    walls = [WallItem(0, 0, w, 0, 'exterior_6'), WallItem(w, 0, w, h, 'exterior_6'),
             WallItem(w, h, 0, h, 'exterior_6'), WallItem(0, h, 0, 0, 'exterior_6')]
    for wl in walls:
        c.scene().addItem(wl)
    return walls


def test_regrow_rehosts_at_stored_offset_after_too_short_detach():
    c = _canvas()
    w = _wall(c)
    d = _place(c, DoorItem(36), 100, 0, 36)    # offset 82
    w.setLine(QLineF(0, 0, 24, 0))
    assert d.wall_id is None and d.pos().x() == 82.0
    w.setLine(QLineF(0, 0, 100, 0))            # 82+36 does not fit
    assert d.wall_id is None
    w.setLine(QLineF(0, 0, 240, 0))
    assert d.wall_id == w.item_id and d.offset_in == 82.0 and d.pos().x() == 82.0


def test_manual_detach_is_not_rehosted_when_the_wall_grows():
    c = _canvas()
    w = _wall(c)
    d = _place(c, DoorItem(36), 100, 0, 36)
    d.detach_from_wall()
    assert d.wall_id is None
    w.setLine(QLineF(0, 0, 300, 0))
    assert d.wall_id is None


def test_multi_detach_is_one_combined_notice():
    c = _canvas()
    msgs = []
    c.status_notice.connect(msgs.append)
    w = _wall(c, 0, 0, 240, 0)
    _place(c, DoorItem(36), 60, 0, 36)
    _place(c, DoorItem(36), 120, 0, 36)
    _place(c, WindowItem(36, 0, 36), 180, 0, 36)
    w.setLine(QLineF(0, 0, 20, 0))
    hits = [m for m in msgs if 'detached' in m]
    assert len(hits) == 1 and hits[0].startswith('3 openings detached')


def test_delete_wall_notice_clears_after_undo():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        w = _wall(c)
        d = _place(c, DoorItem(36), 100, 0, 36)
        c.scene().clearSelection()
        w.setSelected(True)
        c.delete_selected()
        msg = win._status.currentMessage()
        assert 'Undo puts the wall' in msg and '1 door/window' in msg
        c._undo_stack.undo()
        assert d.wall_id == w.item_id
        assert 'Undo puts the wall' not in (win._status.currentMessage() or '')
    finally:
        win.close()


def test_hosted_rotate_flips_swing_and_side_with_undo():
    c = _canvas()
    msgs = []
    c.status_notice.connect(msgs.append)
    w = _wall(c)
    d = _place(c, DoorItem(36), 100, 0, 36)
    win = _place(c, WindowItem(36, 0, 36), 180, 0, 36)
    d.setSelected(True)
    win.setSelected(True)
    c._rotate_selection(90)
    assert d.wall_id == w.item_id and d.swing == 'right'
    assert win.wall_id == w.item_id
    assert any('Detach it first to rotate' in m for m in msgs)
    c._undo_stack.undo()
    assert d.swing == 'left'


def test_door_tool_defaults_to_interior_32():
    app()
    from mainwindow import MainWindow, _DOOR_W_IN
    win = MainWindow()
    try:
        assert win._canvas._door_width == 32 and win._canvas._door_style == 'interior'
        assert _DOOR_W_IN[win._cmb_door.currentIndex()] == 32
    finally:
        win.close()


def test_wainscot_dashes_have_a_light_halo_on_a_dark_fill():
    app()
    w = WallItem(0, 0, 240, 0, 'exterior_6')
    w.set_finish(WallFinish(wainscot='metal', wainscot_height_in=36,
                            wainscot_color=METAL_COLORS_BY_NAME['charcoal']))
    r = w.boundingRect()
    img = QImage(int(r.width()) + 4, int(r.height()) + 4, QImage.Format.Format_ARGB32)
    img.fill(QColor(20, 22, 28))
    p = QPainter(img)
    p.translate(-r.left() + 2, -r.top() + 2)
    w.paint(p, QStyleOptionGraphicsItem())
    p.end()
    lights = 0
    for y in range(img.height()):
        for x in range(img.width()):
            c = QColor(img.pixel(x, y))
            if c.red() > 200 and c.green() > 200 and c.blue() > 200:
                lights += 1
    assert lights > 20


def test_room_tags_avoid_room_names_and_dimension_labels():
    c = _canvas()
    _house(c)
    room = RoomItem(360, 240)
    room.label = 'Kitchen'
    room.setPos(0, 0)
    c.scene().addItem(room)
    dim = DimensionItem(360, 0, 24)
    dim.setPos(0, 0)
    c.scene().addItem(dim)
    plan = c.room_label_plan()
    assert plan
    from items import _ft
    taken = [c._tag_rect('Kitchen', 180, 120),
             c._tag_rect(f'{_ft(30)} \u00d7 {_ft(20)}', 180, 236),
             c._tag_rect(_ft(30), 180, 20)]  # dim line offset 24, mid y≈-4+off
    # Use the same occupancy the planner uses
    # Rebuild taken the way room_label_plan does, then ensure plan tags miss them
    # (room_label_plan already reserved those; just check no overlap)
    occ = []
    # pull the same helpers by running a probe: none of the placed tags
    # intersect the reserved name or dim rects that we can compute directly
    name = c._tag_rect('Kitchen', 180.0, 120.0)
    size = c._tag_rect(f'{_ft(30)} \u00d7 {_ft(20)}', 180.0, 236.0)
    # dimension: mid of offset line at (180, -24) in item space, pos (0,0)
    dmid = dim.mapToScene(QPointF(180, -24))
    drect = c._tag_rect(_ft(30), dmid.x(), dmid.y() - 4)
    for text, x, y in plan:
        r = c._tag_rect(text, x, y)
        assert not r.intersects(name), (text, r, name)
        assert not r.intersects(size), (text, r, size)
        assert not r.intersects(drect), (text, r, drect)


def test_material_list_notice_is_in_render_material_list_without_touching_estimator():
    app()
    from mainwindow import MainWindow
    from estimator import render_material_list
    win = MainWindow()
    try:
        assert win._canvas.open_project(str(WREN))
        win._act_calculate_materials()
        raw = render_material_list(win._estimator_report)
        assert 'not yet in the material list' not in raw
        wall = [i for i in win._canvas.scene().items() if isinstance(i, WallItem)][0]
        wall.set_finish(WallFinish(cladding='metal', color=RED))
        win._sync_port_notice()
        text = render_material_list(win._estimator_report)
        phrase = 'Some wall finishes / door styles are not yet in the material list'
        assert phrase in text
        assert phrase in win._est_owner_list_text(apply_filter=False)
    finally:
        win.close()
