# -*- coding: utf-8 -*-
"""Optional polish after the port1 re-walk (cq-port1b)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QLineF, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QStyleOptionGraphicsItem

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
        # The estimator reads metal cladding with a color now: no notice.
        wall.set_finish(WallFinish(cladding='metal', color=RED))
        win._sync_port_notice()
        assert 'not yet in the material list' not in render_material_list(win._estimator_report)
        # Stone cladding is still not priced: the notice shows, same wording.
        wall.set_finish(WallFinish(cladding='stone'))
        win._sync_port_notice()
        text = render_material_list(win._estimator_report)
        phrase = 'Some wall finishes / door styles are not yet in the material list'
        assert phrase in text
        assert phrase in win._est_owner_list_text(apply_filter=False)
    finally:
        win.close()


# ── cq-port1b round 2: notices after the command settles ─────────────────────

def _build_house_window(c):
    from tests.test_port1_undo_regress import build
    return build(c)


def test_b1_detach_notice_survives_the_push_and_clears_on_undo_redo():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        w = _wall(c, 0, 0, 360, 0)
        d = _place(c, DoorItem(36), 100, 0, 36)
        _place(c, WindowItem(36, 0, 36), 220, 0, 36)
        c.scene().clearSelection()
        w.setSelected(True)
        stack = c._undo_stack
        n0 = stack.count()
        win._prop_line_length.setText("2'")
        win._prop_commit_line_length()
        app().processEvents()
        assert stack.count() == n0 + 1 and d.wall_id is None
        msg = win._status.currentMessage()
        assert msg.startswith('2 openings detached'), msg
        assert win._notice_undo_index == stack.index()
        app().processEvents()
        assert win._status.currentMessage() == msg
        stack.undo()
        assert d.wall_id == w.item_id
        assert win._status.currentMessage() == ''
        stack.redo()
        assert win._status.currentMessage() == ''      # a redo does not bring it back stale
        # a notice raised by a later push is not wiped by an earlier mark
        stack.undo()
        win._prop_line_length.setText("2'")
        win._prop_commit_line_length()
        assert win._status.currentMessage().startswith('2 openings detached')
        stack.undo()
        assert win._status.currentMessage() == ''
    finally:
        win.close()


def test_b1_single_opening_detach_notice_survives_too():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        w = _wall(c)
        _place(c, DoorItem(36), 100, 0, 36)
        c.scene().clearSelection()
        w.setSelected(True)
        win._prop_line_length.setText("2'")
        win._prop_commit_line_length()
        assert win._status.currentMessage().startswith('1 opening detached')
        c._undo_stack.undo()
        assert win._status.currentMessage() == ''
    finally:
        win.close()


def test_b2_refused_rotate_leaves_no_undo_entry_and_shows_the_warning_after():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        _wall(c)
        win_item = _place(c, WindowItem(36, 0, 36), 100, 0, 36)
        stack = c._undo_stack
        c.scene().clearSelection()
        win_item.setSelected(True)
        before = (stack.index(), stack.count(), stack.undoText())
        for delta in (1, -1):
            c._rotate_selection(delta)
            app().processEvents()
            assert (stack.index(), stack.count(), stack.undoText()) == before
            assert win._status.currentMessage() == (
                'This window stays on its wall. Detach it first to rotate it.')
            assert win._notice_undo_index == stack.index()
            win._status.clearMessage()
        # an open passage: same, no entry
        door = _place(c, DoorItem(36), 200, 0, 36)
        door.set_style('open')
        c.scene().clearSelection()
        door.setSelected(True)
        before = (stack.index(), stack.count(), stack.undoText())
        c._rotate_selection(1)
        assert (stack.index(), stack.count(), stack.undoText()) == before
        assert 'Open passages have no swing' in win._status.currentMessage()
    finally:
        win.close()


def test_b2_mixed_selection_pushes_one_macro_for_what_changed_and_warns_after():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        w = _wall(c)
        d = _place(c, DoorItem(36), 60, 0, 36)
        wi = _place(c, WindowItem(36, 0, 36), 160, 0, 36)
        stack = c._undo_stack
        n0 = stack.count()
        c.scene().clearSelection()
        d.setSelected(True)
        wi.setSelected(True)
        c._rotate_selection(1)
        assert stack.count() == n0 + 1
        assert stack.undoText().startswith('Rotate 1 item(s)')
        assert d.swing == 'right'
        assert 'Detach it first to rotate' in win._status.currentMessage()
        stack.undo()
        assert d.swing == 'left' and win._status.currentMessage() == ''
    finally:
        win.close()


def test_overhead_door_r_is_a_noted_no_op_and_shift_r_flips_in_out():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        _wall(c, 0, 0, 360, 0)
        ohd = _place(c, DoorItem(108), 180, 0, 108)
        ohd.set_style('overhead')
        stack = c._undo_stack
        c.scene().clearSelection()
        ohd.setSelected(True)
        state = ohd.style_state()
        before = (stack.index(), stack.count())
        c._rotate_selection(1)
        assert ohd.style_state() == state and (stack.index(), stack.count()) == before
        assert win._status.currentMessage() == (
            'Overhead doors have no swing. Use Shift+R to flip in/out.')
        win._status.clearMessage()
        c._rotate_selection(-1)
        assert ohd.style_state()[2] != state[2] and stack.count() == before[1] + 1
        assert stack.undoText().startswith('Rotate 1 item(s)')
        stack.undo()
        assert ohd.style_state() == state
    finally:
        win.close()


def test_room_resize_detaching_openings_on_several_walls_shows_one_total():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        from tests.test_port1_undo_regress import build, _room_and_window
        walls, ops = build(c)
        room = _room_and_window(c)
        heard = []
        c.status_notice.connect(heard.append)
        stack = c._undo_stack
        n0 = stack.count()
        win._est_resize_room(room, 30.0, 240.0)
        app().processEvents()
        gone = [o for o in ops.values() if o.wall_id is None]
        assert len(gone) >= 3
        assert len({o._host_last[0] for o in gone}) >= 2        # on more than one wall
        assert stack.count() == n0 + 1
        assert heard == [f'{len(gone)} openings detached: the wall is shorter than '
                         'they are. Lengthen the wall to put them back.']
        assert win._status.currentMessage() == heard[0]
        stack.undo()
        assert all(o.wall_id for o in ops.values())
        assert win._status.currentMessage() == ''
        heard.clear()
        stack.redo()
        assert heard == []                                       # redo is quiet
    finally:
        win.close()


def test_finish_notice_rules_house_and_pole_barn():
    from mainwindow import MainWindow
    f = MainWindow._finish_not_in_list
    R = RED
    # house list reads these: no notice
    assert not f(WallFinish(), False)
    assert not f(WallFinish(thickness_in=6.0), False)
    assert not f(WallFinish(cladding='metal', color=R), False)
    assert not f(WallFinish(wainscot='metal', wainscot_height_in=36.0, wainscot_color=R), False)
    assert not f(WallFinish(wainscot='stone', wainscot_height_in=36.0, stone_style='fieldstone'), False)
    assert not f(WallFinish(cladding='siding'), False)
    # still not in the list
    for clad in ('stone', 'concrete', 'plain'):
        assert f(WallFinish(cladding=clad), False)
    assert f(WallFinish(color=R), False)
    assert f(WallFinish(cladding='siding', color=R), False)
    # a pole barn list reads none of the per-wall finish keys
    for fin in (WallFinish(thickness_in=6.0), WallFinish(cladding='metal', color=R),
                WallFinish(wainscot='metal', wainscot_height_in=36.0)):
        assert f(fin, True)
    assert not f(WallFinish(), True)


def test_door_styles_alone_never_raise_the_material_list_notice():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        assert win._canvas.open_project(str(WREN))
        win._act_calculate_materials()
        door = [i for i in win._canvas.scene().items() if isinstance(i, DoorItem)][0]
        for style in ('overhead', 'open', 'glass', 'storefront'):
            door.set_style(style)
            win._est_refresh_warnings()
            assert 'not yet in the material list' not in win._est_warnings_text()
        win._estimator_report.list_style = 'pole_barn'
        wall = [i for i in win._canvas.scene().items() if isinstance(i, WallItem)][0]
        wall.set_finish(WallFinish(cladding='metal', color=RED))
        assert 'not yet in the material list' in win._est_warnings_text()
    finally:
        win.close()
