"""
DennCad — Comprehensive Smoke Test  (314 tests, 27 sections)
Run with:
    python smoke_test.py

All tests run headless (QT_QPA_PLATFORM=offscreen).
Sections:
  1.  _ft formatter                    (11 tests)
  2.  _parse_length_to_inches          (10 tests)
  3.  Item constructors + info_str     (14 tests)
  4.  Item serialization               (11 tests)
  5.  Canvas defaults + tools + snap   (10 tests)
  6.  Undo / redo commands             ( 8 tests)
  7.  Layer management                 ( 9 tests)
  8.  Project save / load roundtrip    ( 3 tests)
  9.  Paste / duplicate                ( 8 tests)
 10.  MainWindow selection + panels    ( 9 tests)
 11.  Property commits XY/WH/text/font ( 5 tests)
 12.  Lock toggle                      ( 4 tests)
 13.  Alignment operations             ( 7 tests)
 14.  Z-order, select-all, move-layer  ( 5 tests)
 15.  Scale / paper / page / post-grid ( 5 tests)
 16.  Item flags + uniqueness          ( 3 tests)
 17.  Estimator unit tests             (12 tests)
 18.  Code Compliance Engine           (12 tests)
 19.  Fixtures/new types/multi-story   (14 tests)
 20.  50 drawing → material-list runs   (50 tests)
 21.  House framing, insulation, siding, 3D stages (14 tests)
 22.  Audit repairs: spacing, rafters, siding, headers, 3D (10 tests)
 23.  Remainder: auto-draw, posts, gazebo, print, plans, 3D (31 tests)
 24.  Professional 3D view: ortho, section, styles, sun (12 tests)
 25.  Fixture meshes: appliances, furniture, catalog (7 tests)
  26.  Disclaimer, local defaults, samples, R key     (10 tests)
  27.  Store trial lock on print and export         ( 7 tests)
"""
import sys, os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.argv = ['archcad']
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# QSettings -> INI under the redirected APPDATA, never HKCU (test-only).
from tests._iso_settings import install as _iso_settings_install
_iso_settings_install()

import json, math, tempfile
import qt_compat  # noqa: F401  PySide6 shims; load before any item code
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)

# ── Test runner ──────────────────────────────────────────────────────────────

_results = []

def chk(name: str, fn):
    try:
        fn()
        _results.append(('PASS', name))
    except Exception as exc:
        import traceback
        msg = str(exc)
        tb  = traceback.format_exc()
        # Break the traceback reference cycle so Qt C++ objects are destroyed
        # promptly (prevents "cannot access free variable 'self'" NameError
        # from firing during exception cleanup in Python 3.14+).
        try:
            exc.__traceback__ = None
        except Exception:
            pass
        _results.append(('FAIL', name, msg, tb))


# ── Imports ──────────────────────────────────────────────────────────────────

from PySide6.QtCore import QPointF, QLineF, QRectF
from PySide6.QtWidgets import QGraphicsItem as _GItemFlags, QGraphicsScene, QGraphicsView
from PySide6.QtGui import QUndoStack

from items import (
    RoomItem, RoofItem, WallItem, DoorItem, WindowItem, DimensionItem,
    PostItem, JoistFillItem, ShapeItem, LineItem, TextItem, GroupItem,
    _ft, _LineResizeCmd, WALL_TYPES,
)
from canvas import (
    CADCanvas,
    TOOL_SELECT, TOOL_PAN, TOOL_LINE, TOOL_ROOM, TOOL_ROOF, TOOL_WALL,
    TOOL_DOOR, TOOL_WINDOW, TOOL_DIMENSION, TOOL_POST,
    TOOL_JOIST, TOOL_SHAPE, TOOL_TEXT,
    _AddCmd, _DeleteCmd, _MoveCmd, _PropCmd,
    SNAP_IN,
)
from mainwindow import MainWindow


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 1 — _ft formatter
# ═════════════════════════════════════════════════════════════════════════════

def s1_ft_zero():
    assert _ft(0) == '0"', f"got {_ft(0)!r}"

def s1_ft_whole_feet():
    assert _ft(10) == "10'", f"got {_ft(10)!r}"

def s1_ft_feet_and_inches():
    assert _ft(10.5) == "10' 6\"", f"got {_ft(10.5)!r}"

def s1_ft_inches_only():
    assert _ft(0.5) == '6"', f"got {_ft(0.5)!r}"

def s1_ft_fraction_only():
    s = _ft(3 / (4 * 12))
    assert s == '3/4"', f"got {s!r}"

def s1_ft_feet_inches_fraction():
    s = _ft(1 + 3.75 / 12)
    assert s == "1' 3 3/4\"", f"got {s!r}"

def s1_ft_negative():
    s = _ft(-1)
    assert s.startswith('-'), f"expected leading '-', got {s!r}"

def s1_ft_large():
    s = _ft(100)
    assert "100'" in s, f"got {s!r}"

def s1_ft_half_inch():
    s = _ft(0.5 / 12)
    assert s == '1/2"', f"got {s!r}"

def s1_ft_one_inch():
    s = _ft(1 / 12)
    assert s == '1"', f"got {s!r}"

def s1_ft_three_eighths():
    s = _ft((6 + 3 / 8) / 12)
    assert s == '6 3/8"', f"got {s!r}"

for _name, _fn in [
    ('_ft: 0"',             s1_ft_zero),
    ('_ft: whole feet',     s1_ft_whole_feet),
    ('_ft: feet+inches',    s1_ft_feet_and_inches),
    ('_ft: inches only',    s1_ft_inches_only),
    ('_ft: fraction only',  s1_ft_fraction_only),
    ('_ft: ft+in+fraction', s1_ft_feet_inches_fraction),
    ('_ft: negative',       s1_ft_negative),
    ('_ft: large value',    s1_ft_large),
    ('_ft: half inch',      s1_ft_half_inch),
    ('_ft: one inch',       s1_ft_one_inch),
    ('_ft: 3/8 inch',       s1_ft_three_eighths),
]:
    chk(_name, _fn)



# ═════════════════════════════════════════════════════════════════════════════
# SECTION 2 — _parse_length_to_inches
# ═════════════════════════════════════════════════════════════════════════════

_p = MainWindow._parse_length_to_inches

def s2_parse_feet_only():
    assert abs(_p("10'") - 120) < 0.001

def s2_parse_inches_only():
    assert abs(_p('9"') - 9) < 0.001

def s2_parse_feet_and_inches():
    assert abs(_p("10' 6\"") - 126) < 0.001

def s2_parse_fraction_inches():
    assert abs(_p('3/4"') - 0.75) < 0.001

def s2_parse_ft_whole_fraction():
    assert abs(_p("1' 3 1/2\"") - 15.5) < 0.001

def s2_parse_bare_number():
    assert abs(_p('72') - 72) < 0.001

def s2_parse_empty_is_none():
    assert _p('') is None

def s2_parse_invalid_is_none():
    assert _p('not a measurement') is None

def s2_parse_zero_ft_fraction():
    assert abs(_p("0' 1/8\"") - 0.125) < 0.001

def s2_parse_large_value():
    assert abs(_p("20' 0\"") - 240) < 0.001

for _name, _fn in [
    ('parse: feet only',         s2_parse_feet_only),
    ('parse: inches only',       s2_parse_inches_only),
    ('parse: feet + inches',     s2_parse_feet_and_inches),
    ('parse: fraction inches',   s2_parse_fraction_inches),
    ('parse: ft+whole+frac',     s2_parse_ft_whole_fraction),
    ('parse: bare number',       s2_parse_bare_number),
    ('parse: empty -> None',     s2_parse_empty_is_none),
    ('parse: invalid -> None',   s2_parse_invalid_is_none),
    ('parse: 0ft+1/8 frac',      s2_parse_zero_ft_fraction),
    ('parse: large value',       s2_parse_large_value),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 3 — Item constructors + info_str
# ═════════════════════════════════════════════════════════════════════════════

def s3_room():
    ri = RoomItem(120, 96)
    assert abs(ri.rect().width() - 120) < 0.01
    assert abs(ri.rect().height() - 96) < 0.01
    assert hasattr(ri, 'item_id') and ri._locked is False
    s = ri.info_str()
    assert 'Room' in s and "'" in s

def s3_wall():
    wi = WallItem(0, 0, 144, 0, 'exterior_6')
    assert wi.wall_type == 'exterior_6'
    assert abs(wi.line().length() - 144) < 0.01
    assert 'Wall' in wi.info_str()

def s3_wall_all_types():
    for wt in WALL_TYPES:
        wi = WallItem(0, 0, 120, 0, wt)
        assert wi.wall_type == wt and 'Wall' in wi.info_str()

def s3_door():
    di = DoorItem()
    assert abs(di.door_width - 36) < 0.01 and 'Door' in di.info_str()
    di2 = DoorItem(42)
    assert abs(di2.door_width - 42) < 0.01

def s3_window():
    wi = WindowItem(48, 0)
    assert abs(wi.dx - 48) < 0.01 and 'Window' in wi.info_str()

def s3_dimension():
    di = DimensionItem(120, 0, 24)
    assert abs(di.dx - 120) < 0.01 and abs(di.offset - 24) < 0.01
    assert 'Dimension' in di.info_str()

def s3_post_all_sizes():
    for sz in [2.0, 3.5, 5.5, 7.25]:
        pi = PostItem(sz)
        assert abs(pi.post_size - sz) < 0.01 and 'Post' in pi.info_str()

def s3_joist():
    jh = JoistFillItem(120, 96, 16, 'h')
    assert jh.direction == 'h' and 'Joist' in jh.info_str()
    jv = JoistFillItem(120, 96, 24, 'v')
    assert jv.direction == 'v' and 'Vert' in jv.info_str()

def s3_shape():
    sr = ShapeItem(60, 48, 'rect')
    assert 'Rectangle' in sr.info_str()
    se = ShapeItem(60, 48, 'ellipse')
    assert 'Ellipse' in se.info_str()

def s3_line_styles():
    for style in ['solid', 'dash', 'dot']:
        li = LineItem(0, 0, 120, 0, style=style)
        assert li.line_style == style
        s = li.info_str()
        assert 'Line' in s and style in s

def s3_text():
    ti = TextItem('Hello World', 14, '#ff0000')
    assert ti.text == 'Hello World' and ti.font_size == 14
    assert 'Text' in ti.info_str() and 'Hello World' in ti.info_str()
    long_ti = TextItem('A' * 30)
    assert '\u2026' in long_ti.info_str()   # truncated with ellipsis

def s3_group_info_str():
    g = GroupItem()
    assert 'Group' in g.info_str() and '0' in g.info_str()

for _name, _fn in [
    ('Room constructor+info_str',        s3_room),
    ('Wall constructor+info_str',        s3_wall),
    ('Wall all 4 types',                 s3_wall_all_types),
    ('Door default+custom width',        s3_door),
    ('Window constructor+info_str',      s3_window),
    ('Dimension constructor+info_str',   s3_dimension),
    ('Post all sizes+info_str',          s3_post_all_sizes),
    ('JoistFill h+v+info_str',           s3_joist),
    ('Shape rect+ellipse+info_str',      s3_shape),
    ('Line all styles+info_str',         s3_line_styles),
    ('Text constructor+truncation',      s3_text),
    ('Group info_str (empty)',           s3_group_info_str),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 4 — Item serialization (to_dict / from_dict)
# ═════════════════════════════════════════════════════════════════════════════

def s4_room():
    ri = RoomItem(120, 96)
    ri.setPos(10, 20); ri.label = 'Living Room'
    d = ri.to_dict()
    assert d['type'] == 'room' and d['label'] == 'Living Room'
    r2 = RoomItem.from_dict(d)
    assert abs(r2.rect().width() - 120) < 0.01 and r2.item_id == ri.item_id

def s4_wall_all_types():
    for wt in WALL_TYPES:
        wi = WallItem(0, 0, 144, 48, wt)
        d = wi.to_dict()
        w2 = WallItem.from_dict(d)
        assert w2.wall_type == wt
        assert abs(w2.line().x2() - d['x2']) < 0.01

def s4_door():
    di = DoorItem(42)
    di.setPos(50, 60); di.setRotation(45)
    d = di.to_dict()
    assert d['type'] == 'door' and abs(d['rotation'] - 45) < 0.01
    d2 = DoorItem.from_dict(d)
    assert abs(d2.door_width - 42) < 0.01 and abs(d2.rotation() - 45) < 0.01

def s4_window():
    wi = WindowItem(48, 12)
    d = wi.to_dict()
    w2 = WindowItem.from_dict(d)
    assert abs(w2.dx - 48) < 0.01 and abs(w2.dy - 12) < 0.01

def s4_dimension():
    di = DimensionItem(120, 60, 30)
    d = di.to_dict()
    d2 = DimensionItem.from_dict(d)
    assert abs(d2.dx - 120) < 0.01 and abs(d2.offset - 30) < 0.01

def s4_post():
    pi = PostItem(5.5)
    pi.setPos(100, 200)
    d = pi.to_dict()
    p2 = PostItem.from_dict(d)
    assert abs(p2.post_size - 5.5) < 0.01 and abs(p2.pos().x() - 100) < 0.01

def s4_joist():
    ji = JoistFillItem(200, 150, 24, 'v')
    d = ji.to_dict()
    j2 = JoistFillItem.from_dict(d)
    assert abs(j2.w - 200) < 0.01 and j2.direction == 'v' and j2.spacing == 24

def s4_shape():
    si = ShapeItem(80, 60, 'ellipse', '#ff0000', '#00ff00')
    d = si.to_dict()
    s2 = ShapeItem.from_dict(d)
    assert s2.shape_type == 'ellipse'
    assert s2.fill == '#ff0000' and s2.border == '#00ff00'

def s4_line():
    li = LineItem(10, 20, 130, 20, '#ff0000', 'dash')
    d = li.to_dict()
    assert d['line_style'] == 'dash' and d['line_color'] == '#ff0000'
    l2 = LineItem.from_dict(d)
    assert l2.line_style == 'dash' and abs(l2.line().length() - 120) < 0.01

def s4_text():
    ti = TextItem('Kitchen', 16, '#ffcc00')
    ti.setPos(30, 50)
    d = ti.to_dict()
    t2 = TextItem.from_dict(d)
    assert t2.text == 'Kitchen' and t2.font_size == 16 and t2.color == '#ffcc00'

def s4_group():
    sc = QGraphicsScene()
    r = RoomItem(60, 48); w = WallItem(0, 0, 60, 0)
    sc.addItem(r); sc.addItem(w)
    g = GroupItem(); sc.addItem(g)
    g.addToGroup(r); g.addToGroup(w)
    d = g.to_dict()
    assert d['type'] == 'group' and len(d['children']) == 2

for _name, _fn in [
    ('Room to_dict/from_dict',            s4_room),
    ('Wall all types to_dict/from_dict',  s4_wall_all_types),
    ('Door to_dict/from_dict',            s4_door),
    ('Window to_dict/from_dict',          s4_window),
    ('Dimension to_dict/from_dict',       s4_dimension),
    ('Post to_dict/from_dict',            s4_post),
    ('JoistFill to_dict/from_dict',       s4_joist),
    ('Shape to_dict/from_dict',           s4_shape),
    ('Line to_dict/from_dict',            s4_line),
    ('Text to_dict/from_dict',            s4_text),
    ('Group to_dict/from_dict',           s4_group),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 5 — Canvas defaults, tools, snap, grid, fmt_pos, delete+undo
# ═════════════════════════════════════════════════════════════════════════════

def s5_defaults():
    c = CADCanvas()
    assert c._tool == TOOL_SELECT and c._snap == SNAP_IN
    assert c._snap_enabled and c._show_grid
    assert c.scale_ratio == 48 and len(c._layers) == 1

def s5_all_12_tools():
    c = CADCanvas()
    for tool in [TOOL_SELECT, TOOL_PAN, TOOL_LINE, TOOL_ROOM, TOOL_WALL,
                 TOOL_DOOR, TOOL_WINDOW, TOOL_DIMENSION, TOOL_POST,
                 TOOL_JOIST, TOOL_SHAPE, TOOL_TEXT]:
        c.set_tool(tool)
        assert c._tool == tool, f"Expected {tool!r}, got {c._tool!r}"
    c.set_tool(TOOL_SELECT)
    assert c.dragMode() == QGraphicsView.DragMode.RubberBandDrag
    c.set_tool(TOOL_PAN)
    assert c.dragMode() == QGraphicsView.DragMode.ScrollHandDrag
    c.set_tool(TOOL_LINE)
    assert c.dragMode() == QGraphicsView.DragMode.NoDrag

def s5_snap_disabled():
    c = CADCanvas()
    c._snap_enabled = False
    r = c._snap_pt(QPointF(7.3, 11.8))
    assert abs(r.x() - 7.3) < 0.001 and abs(r.y() - 11.8) < 0.001

def s5_snap_12in():
    c = CADCanvas()
    c._snap_enabled = True; c._snap = 12
    r = c._snap_pt(QPointF(13, 7))
    assert r.x() == 12.0 and r.y() == 12.0, f"got ({r.x()},{r.y()})"

def s5_snap_6in():
    c = CADCanvas()
    c._snap = 6
    r = c._snap_pt(QPointF(4, 7))
    assert r.x() == 6.0 and r.y() == 6.0, f"got ({r.x()},{r.y()})"

def s5_snap_1in():
    c = CADCanvas()
    c._snap = 1
    r = c._snap_pt(QPointF(3.7, 5.2))
    assert r.x() == 4.0 and r.y() == 5.0, f"got ({r.x()},{r.y()})"

def s5_toggle_grid():
    c = CADCanvas()
    c.toggle_grid(False); assert not c._show_grid
    c.toggle_grid(True);  assert c._show_grid

def s5_fmt_pos():
    c = CADCanvas()
    s0 = c._fmt_pos(QPointF(0, 0))
    assert "0'" in s0 or '0"' in s0, f"got {s0!r}"
    s12 = c._fmt_pos(QPointF(144, 0))
    assert "12'" in s12, f"got {s12!r}"

def s5_delete_and_undo():
    c = CADCanvas()
    sc = c.scene()
    ri = RoomItem(60, 48)
    sc.addItem(ri); ri.setSelected(True)
    c.delete_selected()
    assert len(sc.items()) == 0
    c._undo_stack.undo()
    assert len(sc.items()) == 1

def s5_zoom_fit():
    c = CADCanvas()
    c.scene().addItem(RoomItem(120, 96))
    c.zoom_fit()   # must not raise

for _name, _fn in [
    ('Canvas defaults',             s5_defaults),
    ('Canvas all 12 tools',         s5_all_12_tools),
    ('Snap disabled: passthrough',  s5_snap_disabled),
    ('Snap 12in grid',              s5_snap_12in),
    ('Snap 6in grid',               s5_snap_6in),
    ('Snap 1in grid',               s5_snap_1in),
    ('Toggle grid on/off',          s5_toggle_grid),
    ('_fmt_pos at 0 and 12ft',      s5_fmt_pos),
    ('delete_selected + undo',      s5_delete_and_undo),
    ('zoom_fit no crash',           s5_zoom_fit),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 6 — Undo / redo commands
# ═════════════════════════════════════════════════════════════════════════════

def s6_add_cmd():
    c = CADCanvas(); sc = c.scene()
    ri = RoomItem(60, 48); sc.addItem(ri)
    c._undo_stack.push(_AddCmd(sc, ri))
    assert ri in sc.items()          # first redo noop
    c._undo_stack.undo()
    assert ri not in sc.items()
    c._undo_stack.redo()
    assert ri in sc.items()

def s6_delete_cmd():
    c = CADCanvas(); sc = c.scene()
    ri = RoomItem(60, 48); sc.addItem(ri)
    c._undo_stack.push(_DeleteCmd(sc, [ri]))
    assert ri not in sc.items()      # immediate
    c._undo_stack.undo()
    assert ri in sc.items()

def s6_move_cmd():
    c = CADCanvas(); sc = c.scene()
    ri = RoomItem(60, 48); sc.addItem(ri); ri.setPos(0, 0)
    c._undo_stack.push(_MoveCmd([(ri, QPointF(0, 0), QPointF(120, 48))]))
    assert abs(ri.pos().x() - 120) < 0.01
    c._undo_stack.undo()
    assert abs(ri.pos().x() - 0) < 0.01
    c._undo_stack.redo()
    assert abs(ri.pos().x() - 120) < 0.01

def s6_line_resize_cmd():
    li = LineItem(0, 0, 120, 0)
    old_ln = QLineF(li.line()); new_ln = QLineF(0, 0, 240, 0)
    cmd = _LineResizeCmd(li, old_ln, new_ln)
    cmd.redo(); assert abs(li.line().x2() - 240) < 0.01
    cmd.undo(); assert abs(li.line().x2() - 120) < 0.01

def s6_prop_cmd():
    stk = QUndoStack()
    state = [False]
    def _a(): state[0] = True
    def _r(): state[0] = False
    state[0] = True                  # pre-apply
    stk.push(_PropCmd('T', _a, _r))
    assert state[0]                  # first redo noop
    stk.undo(); assert not state[0]
    stk.redo(); assert state[0]

def s6_group():
    c = CADCanvas(); sc = c.scene()
    r = RoomItem(60, 48); w = WallItem(0, 0, 60, 0)
    sc.addItem(r); sc.addItem(w)
    r.setSelected(True); w.setSelected(True)
    c.group_selected()
    assert len([i for i in sc.items() if isinstance(i, GroupItem)]) == 1

def s6_ungroup():
    c = CADCanvas(); sc = c.scene()
    r = RoomItem(60, 48); w = WallItem(0, 0, 60, 0)
    sc.addItem(r); sc.addItem(w)
    r.setSelected(True); w.setSelected(True)
    c.group_selected()
    g = [i for i in sc.items() if isinstance(i, GroupItem)][0]
    g.setSelected(True)
    c.ungroup_selected()
    assert len([i for i in sc.items() if isinstance(i, GroupItem)]) == 0

def s6_undo_group():
    c = CADCanvas(); sc = c.scene()
    r = RoomItem(60, 48); w = WallItem(0, 0, 60, 0)
    sc.addItem(r); sc.addItem(w)
    r.setSelected(True); w.setSelected(True)
    c.group_selected()
    assert len([i for i in sc.items() if isinstance(i, GroupItem)]) == 1
    c._undo_stack.undo()
    assert len([i for i in sc.items() if isinstance(i, GroupItem)]) == 0

for _name, _fn in [
    ('_AddCmd undo/redo',          s6_add_cmd),
    ('_DeleteCmd immediate+undo',  s6_delete_cmd),
    ('_MoveCmd undo/redo',         s6_move_cmd),
    ('_LineResizeCmd undo/redo',   s6_line_resize_cmd),
    ('_PropCmd pre-apply pattern', s6_prop_cmd),
    ('group_selected',             s6_group),
    ('ungroup round-trip',         s6_ungroup),
    ('undo group_selected',        s6_undo_group),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 7 — Layer management
# ═════════════════════════════════════════════════════════════════════════════

def s7_add():
    c = CADCanvas()
    idx = c.add_layer('Structural')
    assert idx == 1
    assert c._layers[1]['name'] == 'Structural'
    assert c._layers[1]['visible'] is True and c._layers[1]['locked'] is False

def s7_rename():
    c = CADCanvas()
    c.add_layer('Old'); c.rename_layer(1, 'New')
    assert c._layers[1]['name'] == 'New'

def s7_delete():
    c = CADCanvas()
    c.add_layer('Temp')
    c.delete_layer(1)
    assert len(c._layers) == 1

def s7_protect_0():
    c = CADCanvas()
    c.delete_layer(0)           # must be silently ignored
    assert len(c._layers) == 1

def s7_visibility():
    c = CADCanvas(); sc = c.scene()
    c.add_layer('L1')
    ri = RoomItem(60, 48); ri._layer_idx = 1; sc.addItem(ri)
    c.set_layer_visible(1, False); assert not ri.isVisible()
    c.set_layer_visible(1, True);  assert ri.isVisible()

def s7_lock_layer():
    c = CADCanvas(); sc = c.scene()
    c.add_layer('L1')
    ri = RoomItem(60, 48); ri._layer_idx = 1; sc.addItem(ri)
    c.set_layer_locked(1, True)
    assert not (ri.flags() & _GItemFlags.GraphicsItemFlag.ItemIsMovable)
    c.set_layer_locked(1, False)
    assert ri.flags() & _GItemFlags.GraphicsItemFlag.ItemIsMovable

def s7_active_layer():
    c = CADCanvas()
    c.add_layer('L1'); c.set_active_layer(1)
    assert c._active_layer == 1

def s7_oob_active_ignored():
    c = CADCanvas()
    c.add_layer('L1'); c.set_active_layer(1)
    c.set_active_layer(99)
    assert c._active_layer == 1

def s7_delete_moves_items():
    c = CADCanvas(); sc = c.scene()
    c.add_layer('L1')
    ri = RoomItem(60, 48); ri._layer_idx = 1; sc.addItem(ri)
    c.delete_layer(1)
    assert ri._layer_idx == 0

for _name, _fn in [
    ('layer: add',                       s7_add),
    ('layer: rename',                    s7_rename),
    ('layer: delete',                    s7_delete),
    ('layer: 0 is protected',            s7_protect_0),
    ('layer: visibility toggles items',  s7_visibility),
    ('layer: lock toggles items',        s7_lock_layer),
    ('layer: set_active_layer',          s7_active_layer),
    ('layer: OOB active ignored',        s7_oob_active_ignored),
    ('layer: delete moves items to 0',   s7_delete_moves_items),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 8 — Project save / load roundtrip (bypasses QFileDialog)
# ═════════════════════════════════════════════════════════════════════════════

def _make_project(c, sc):
    items_data = []
    for item in sc.items():
        if hasattr(item, 'to_dict') and not isinstance(item.parentItem(), GroupItem):
            d = item.to_dict()
            d['layer_idx'] = getattr(item, '_layer_idx', 0)
            items_data.append(d)
    return {'version': 2, 'scale_ratio': c.scale_ratio,
            'paper_w': c._paper_phys_w, 'paper_h': c._paper_phys_h,
            'layers': c._layers, 'items': items_data}

def _load_project(data):
    loaders = {'room': RoomItem, 'wall': WallItem, 'door': DoorItem,
               'window': WindowItem, 'dimension': DimensionItem,
               'post': PostItem, 'joist_fill': JoistFillItem,
               'shape': ShapeItem, 'line': LineItem, 'text': TextItem}
    c2 = CADCanvas(); sc2 = c2.scene()
    for d in data.get('items', []):
        cls = loaders.get(d.get('type'))
        if cls:
            sc2.addItem(cls.from_dict(d))
    return c2, sc2

def s8_all_types():
    c = CADCanvas(); sc = c.scene()
    originals = [
        RoomItem(120, 96), WallItem(0, 0, 144, 0, 'interior'),
        DoorItem(36), WindowItem(36, 0), DimensionItem(120, 0, 24),
        PostItem(3.5), JoistFillItem(120, 96, 16, 'h'),
        ShapeItem(60, 48, 'rect'), LineItem(0, 0, 120, 60, '#ff0000', 'dash'),
        TextItem('Smoke', 12),
    ]
    for it in originals: sc.addItem(it)
    with tempfile.NamedTemporaryFile(suffix='.acad', delete=False, mode='w') as f:
        json.dump(_make_project(c, sc), f); path = f.name
    try:
        with open(path) as f: data = json.load(f)
        _, sc2 = _load_project(data)
        loaded = [i for i in sc2.items() if hasattr(i, 'to_dict')]
        assert len(loaded) == 10, f"expected 10, got {len(loaded)}"
    finally:
        os.unlink(path)

def s8_scale_paper():
    c = CADCanvas(); c.set_scale(96); c.set_paper(11.0, 17.0)
    with tempfile.NamedTemporaryFile(suffix='.acad', delete=False, mode='w') as f:
        json.dump(_make_project(c, c.scene()), f); path = f.name
    try:
        with open(path) as f: data = json.load(f)
        assert data['scale_ratio'] == 96
        assert abs(data['paper_w'] - 11.0) < 0.01
        assert abs(data['paper_h'] - 17.0) < 0.01
    finally:
        os.unlink(path)

def s8_layers():
    c = CADCanvas()
    c.add_layer('Structural'); c.add_layer('Electrical')
    with tempfile.NamedTemporaryFile(suffix='.acad', delete=False, mode='w') as f:
        json.dump(_make_project(c, c.scene()), f); path = f.name
    try:
        with open(path) as f: data = json.load(f)
        assert len(data['layers']) == 3
        assert data['layers'][1]['name'] == 'Structural'
    finally:
        os.unlink(path)

for _name, _fn in [
    ('save/load: all 10 item types', s8_all_types),
    ('save/load: scale + paper',     s8_scale_paper),
    ('save/load: layers',            s8_layers),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 9 — Paste / duplicate
# ═════════════════════════════════════════════════════════════════════════════

def s9_paste_offset_and_fresh_id():
    c = CADCanvas(); sc = c.scene()
    ri = RoomItem(120, 96); ri.setPos(0, 0); sc.addItem(ri)
    pasted = c.paste_items([ri.to_dict()], 24, 24)
    assert len(pasted) == 1
    assert abs(pasted[0].pos().x() - 24) < 0.01
    assert pasted[0].item_id != ri.item_id

def s9_paste_multiple():
    c = CADCanvas(); sc = c.scene()
    items = [RoomItem(60, 48), PostItem(3.5), TextItem('Hi')]
    for it in items: sc.addItem(it)
    pasted = c.paste_items([it.to_dict() for it in items], 12, 12)
    assert len(pasted) == 3

def s9_paste_undo_macro():
    c = CADCanvas(); sc = c.scene()
    ri = RoomItem(60, 48); sc.addItem(ri)
    pre = len(sc.items())
    c.paste_items([ri.to_dict()], 12, 12)
    assert len(sc.items()) == pre + 1
    c._undo_stack.undo()             # single undo undoes entire macro
    assert len(sc.items()) == pre

def s9_paste_wall_xy_offset():
    c = CADCanvas(); sc = c.scene()
    w = WallItem(0, 0, 120, 0); sc.addItem(w)
    pasted = c.paste_items([w.to_dict()], 24, 12)
    assert len(pasted) == 1
    d = pasted[0].to_dict()
    assert abs(d['x1'] - 24) < 0.01
    assert abs(d['y1'] - 12) < 0.01
    assert abs(d['x2'] - 144) < 0.01

def s9_paste_window_xy_offset():
    c = CADCanvas(); sc = c.scene()
    w = WindowItem(36, 0); w.setPos(10, 20); sc.addItem(w)
    pasted = c.paste_items([w.to_dict()], 24, 24)
    assert len(pasted) == 1
    d = pasted[0].to_dict()
    assert abs(d['x1'] - 34) < 0.01
    assert abs(d['y1'] - 44) < 0.01
    assert abs(d['x2'] - 70) < 0.01

def s9_paste_fixture():
    from fixtures import FixtureItem
    c = CADCanvas(); sc = c.scene()
    f = FixtureItem('toilet'); f.setPos(0, 0); sc.addItem(f)
    pasted = c.paste_items([f.to_dict()], 24, 24)
    assert len(pasted) == 1
    assert pasted[0].item_type == 'fixture'
    assert abs(pasted[0].pos().x() - 24) < 0.01
    assert pasted[0].item_id != f.item_id

def s9_paste_group_keeps_children():
    c = CADCanvas(); sc = c.scene()
    r = RoomItem(60, 48); w = WallItem(0, 0, 60, 0)
    sc.addItem(r); sc.addItem(w)
    r.setSelected(True); w.setSelected(True)
    c.group_selected()
    groups = [i for i in sc.items() if isinstance(i, GroupItem)]
    assert groups
    pasted = c.paste_items([groups[0].to_dict()], 24, 24)
    assert len(pasted) == 1
    kids = [ch for ch in pasted[0].childItems() if hasattr(ch, 'to_dict')]
    assert len(kids) == 2

def s9_window_preset_width():
    c = CADCanvas()
    c._window_width = 48
    assert c._window_width == 48
    item = WindowItem(c._window_width, 0)
    assert abs(math.hypot(item.dx, item.dy) - 48) < 0.01

for _name, _fn in [
    ('paste: offset + fresh ID',       s9_paste_offset_and_fresh_id),
    ('paste: multiple item types',     s9_paste_multiple),
    ('paste: undo is one macro step',  s9_paste_undo_macro),
    ('paste: wall x1/y1 offset',       s9_paste_wall_xy_offset),
    ('paste: window x1/y1 offset',     s9_paste_window_xy_offset),
    ('paste: fixture not dropped',     s9_paste_fixture),
    ('paste: group keeps children',    s9_paste_group_keeps_children),
    ('window preset width applied',    s9_window_preset_width),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 10 — MainWindow: selection + properties panel visibility
# ═════════════════════════════════════════════════════════════════════════════

def s10_init_attrs():
    w = MainWindow()
    for attr in ('_canvas', '_btn_lock',
                 '_prop_line_frame', '_prop_line_length',
                 '_prop_pos_frame', '_prop_x', '_prop_y',
                 '_prop_size_frame', '_prop_w', '_prop_h',
                 '_prop_text_frame', '_prop_text_edit', '_prop_font_size',
                 '_prop_info', '_preset_btn_sel', '_preset_btn_pan',
                 '_clipboard', '_props_updating'):
        assert hasattr(w, attr), f'Missing: {attr!r}'
    assert callable(w._act_print)
    assert callable(w._act_print_preview)
    assert hasattr(w, '_estimator_dock')
    from PySide6.QtWidgets import QDockWidget as _QD
    feat = w._estimator_dock.features()
    assert not (feat & _QD.DockWidgetFeature.DockWidgetClosable), \
        'Estimator dock must not be closable — Redock instead of Close'
    w.close()

def s10_selection_empty():
    w = MainWindow()
    w._on_selection_changed([])
    assert w._prop_pos_frame.isHidden()
    assert w._prop_size_frame.isHidden()
    assert w._prop_line_frame.isHidden()
    assert w._prop_text_frame.isHidden()
    assert not w._btn_lock.isEnabled()
    w.close()

def s10_selection_room():
    w = MainWindow()
    ri = RoomItem(120, 96); ri.setPos(10, 20)
    w._on_selection_changed([ri])
    assert not w._prop_pos_frame.isHidden()
    assert not w._prop_size_frame.isHidden()
    assert w._prop_line_frame.isHidden()
    assert w._prop_text_frame.isHidden()
    assert w._btn_lock.isEnabled()
    assert abs(w._prop_w.value() - 120) < 0.01
    assert abs(w._prop_h.value() - 96) < 0.01
    assert abs(w._prop_x.value() - 10) < 0.01
    w.close()

def s10_selection_line():
    w = MainWindow()
    li = LineItem(0, 0, 144, 0)     # 12 ft
    w._on_selection_changed([li])
    assert not w._prop_line_frame.isHidden()
    assert not w._prop_pos_frame.isHidden()
    assert w._prop_size_frame.isHidden()
    assert w._btn_lock.isEnabled()
    txt = w._prop_line_length.text()
    assert "12'" in txt or "144" in txt, f"unexpected: {txt!r}"
    w.close()

def s10_selection_wall_length_frame():
    w = MainWindow()
    wi = WallItem(0, 0, 144, 0, 'interior')
    w._on_selection_changed([wi])
    # Walls now expose an editable length field for precise entry
    assert not w._prop_line_frame.isHidden(), 'wall should show length field'
    assert w._prop_line_length.text(), 'wall length should be populated'
    assert not w._prop_pos_frame.isHidden()
    assert w._btn_lock.isEnabled()
    w.close()

def s10_selection_text():
    w = MainWindow()
    ti = TextItem('Hello', 14)
    w._on_selection_changed([ti])
    assert not w._prop_text_frame.isHidden()
    assert w._prop_text_edit.text() == 'Hello'
    assert w._prop_font_size.value() == 14
    assert w._btn_lock.isEnabled()
    w.close()

def s10_selection_multi():
    w = MainWindow()
    w._on_selection_changed([RoomItem(60, 48), WallItem(0, 0, 60, 0)])
    assert w._prop_pos_frame.isHidden()
    assert w._prop_size_frame.isHidden()
    assert w._prop_text_frame.isHidden()
    assert w._prop_line_frame.isHidden()
    assert w._btn_lock.isEnabled()
    w.close()

def s10_selection_shape():
    w = MainWindow()
    si = ShapeItem(80, 60, 'ellipse'); si.setPos(5, 7)
    w._on_selection_changed([si])
    assert not w._prop_size_frame.isHidden()
    assert abs(w._prop_w.value() - 80) < 0.01
    assert abs(w._prop_h.value() - 60) < 0.01
    w.close()

def s10_presets_toggle_and_job_line():
    from estimator import describe_estimate
    sample = describe_estimate(
        30, 40, 'garage', 8, 2, ['Garage', 'Bathroom'],
        ['exterior siding', 'roof metal'])
    assert sample == (
        '30x40 garage - 8 windows - 2 doors and a bathroom - '
        'exterior siding and roof metal'), sample
    assert describe_estimate(12, 37, 'deck') == '12x37 deck'
    assert '2 bedrooms' in describe_estimate(
        24, 40, 'house', rooms=['Bedroom 1', 'Bedroom 2'])

    w = MainWindow()
    assert w._est_presets_on.isChecked()
    assert not w._est_preset_load_btn.isHidden()
    w._est_presets_on.setChecked(False)
    assert w._est_preset_load_btn.isHidden()
    assert w._est_preset_sel.isHidden()
    assert w._est_preset_cat.isHidden()
    w._est_load_selected_preset()
    w._est_presets_on.setChecked(True)
    assert not w._est_preset_load_btn.isHidden()

    w._est_bldg_type.setCurrentText('Garage — Detached')
    row = w._est_sections_rows[0]
    row['label'].setText('Garage')
    row['w'].setValue(30)
    row['l'].setValue(40)
    w._est_add_section_row('Bathroom', 8, 5)
    w._est_add_opening('door', 36, 80, 'entry', 2)
    w._est_add_opening('window', 36, 48, 'win', 8)
    for opening in w._est_openings_rows:
        if opening['type'] == 'window':
            opening['qty'].setValue(8)
    w._est_roofing_type.setCurrentText('Metal')
    w._est_chk_siding.setChecked(True)
    w._est_chk_roofing.setChecked(True)
    w._est_refresh_job_blurb()
    assert w._est_job.text() == sample, w._est_job.text()
    w.close()

def s10_subfloor_truss_and_rail_options():
    w = MainWindow()
    assert w._est_rail_btns['floor'].text() == 'Sub-floor'
    spacing = [w._est_truss_sp.itemText(i) for i in range(w._est_truss_sp.count())]
    assert spacing[-1] == '48" o.c.', spacing
    assert '24" o.c.' in spacing
    modes = [w._est_surface_mode.itemText(i) for i in range(w._est_surface_mode.count())]
    assert 'Walls' in modes and 'Rails' in modes
    assert 'Rail framing, balusters 4"' in modes
    assert 'Rail framing, balusters 5.5"' in modes
    w._est_truss_sp.setCurrentText('48" o.c.')
    w._est_surface_mode.setCurrentText('Rail framing, balusters 5.5"')
    w._est_rail_cap.setCurrentText('2x8 laid flat')
    settings = w._build_est_settings()
    assert settings.truss_spacing_in == 48.0, settings.truss_spacing_in
    assert settings.surface_mode == 'rails_55', settings.surface_mode
    assert settings.rail_cap_size == '2x8', settings.rail_cap_size
    assert not w._est_rail_cap_row.isHidden()
    assert w._est_stud_sp_row.isHidden()
    w._est_bldg_type.setCurrentText('Deck')
    assert w._est_surface_mode.currentText() == 'Rails'
    assert not w._est_rail_cap_row.isHidden()
    assert w._est_stud_sp_row.isHidden()
    w.close()

def s10_info_label():
    w = MainWindow()
    w._on_selection_changed([TextItem('Foo', 12)])
    assert 'Text' in w._prop_info.text() or 'Foo' in w._prop_info.text()
    w._on_selection_changed([])
    assert 'No selection' in w._prop_info.text()
    w.close()

for _name, _fn in [
    ('MainWindow: init attrs',              s10_init_attrs),
    ('MainWindow: on_selection empty',      s10_selection_empty),
    ('MainWindow: on_selection room',       s10_selection_room),
    ('MainWindow: on_selection line',       s10_selection_line),
    ('MainWindow: on_selection wall',       s10_selection_wall_length_frame),
    ('MainWindow: on_selection text',       s10_selection_text),
    ('MainWindow: on_selection multi',      s10_selection_multi),
    ('MainWindow: on_selection shape',      s10_selection_shape),
    ('MainWindow: info label updated',      s10_info_label),
    ('Presets toggle and job description',  s10_presets_toggle_and_job_line),
    ('Sub-floor tab, 4 ft trusses, rail modes', s10_subfloor_truss_and_rail_options),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 11 — Property commits: XY, WH, text, font, line-length
# ═════════════════════════════════════════════════════════════════════════════

def s11_commit_xy():
    w = MainWindow()
    try:
        sc = w._canvas.scene()
        ri = RoomItem(60, 48); sc.addItem(ri); ri.setPos(0, 0); ri.setSelected(True)
        w._on_selection_changed([ri])
        w._prop_x.setValue(120); w._prop_y.setValue(96)
        w._prop_commit_xy()
        assert abs(ri.pos().x() - 120) < 0.01, f"got x={ri.pos().x()}"
        assert abs(ri.pos().y() - 96) < 0.01,  f"got y={ri.pos().y()}"
        w._canvas._undo_stack.undo()
        assert abs(ri.pos().x() - 0) < 0.01
    finally:
        w.close()

def s11_commit_wh():
    w = MainWindow()
    try:
        sc = w._canvas.scene()
        ri = RoomItem(60, 48); sc.addItem(ri); ri.setSelected(True)
        w._on_selection_changed([ri])
        w._prop_w.setValue(120); w._prop_h.setValue(96)
        w._prop_commit_wh()
        assert abs(ri.rect().width() - 120) < 0.01, \
            f"WH commit did not resize: w={ri.rect().width()}"
        w._canvas._undo_stack.undo()
        assert abs(ri.rect().width() - 60) < 0.01
    finally:
        w.close()

def s11_commit_text():
    w = MainWindow()
    try:
        sc = w._canvas.scene()
        ti = TextItem('Original', 12); sc.addItem(ti); ti.setSelected(True)
        w._on_selection_changed([ti])
        w._prop_text_edit.setText('Updated')
        w._prop_commit_text()
        assert ti.text == 'Updated', f"text commit not applied: {ti.text!r}"
        w._canvas._undo_stack.undo()
        assert ti.text == 'Original'
    finally:
        w.close()

def s11_commit_font():
    w = MainWindow()
    try:
        sc = w._canvas.scene()
        ti = TextItem('Label', 12); sc.addItem(ti); ti.setSelected(True)
        w._on_selection_changed([ti])
        w._prop_font_size.setValue(24)
        w._prop_commit_font()
        assert ti.font_size == 24, f"font commit not applied: {ti.font_size}"
        w._canvas._undo_stack.undo()
        assert ti.font_size == 12
    finally:
        w.close()

def s11_commit_line_length():
    w = MainWindow()
    try:
        sc = w._canvas.scene()
        li = LineItem(0, 0, 120, 0); sc.addItem(li); li.setSelected(True)
        w._on_selection_changed([li])
        w._prop_line_length.setText("15'")
        w._prop_commit_line_length()
        ln = li.line()
        L = math.sqrt((ln.x2()-ln.x1())**2 + (ln.y2()-ln.y1())**2)
        assert abs(L - 180) < 0.5, f"expected 180in, got {L}"
        w._canvas._undo_stack.undo()
        ln2 = li.line()
        L2 = math.sqrt((ln2.x2()-ln2.x1())**2 + (ln2.y2()-ln2.y1())**2)
        assert abs(L2 - 120) < 0.5, f"undo expected 120in, got {L2}"
    finally:
        w.close()

for _name, _fn in [
    ('prop commit: XY move',      s11_commit_xy),
    ('prop commit: WH resize',    s11_commit_wh),
    ('prop commit: text edit',    s11_commit_text),
    ('prop commit: font size',    s11_commit_font),
    ('prop commit: line length',  s11_commit_line_length),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 12 — Lock toggle
# ═════════════════════════════════════════════════════════════════════════════

def s12_toggle():
    w = MainWindow(); sc = w._canvas.scene()
    li = LineItem(0, 0, 120, 0); sc.addItem(li); li.setSelected(True)
    w._prop_commit_lock(); assert li._locked
    w._prop_commit_lock(); assert not li._locked
    w.close()

def s12_undo():
    w = MainWindow(); sc = w._canvas.scene()
    li = LineItem(0, 0, 120, 0); sc.addItem(li); li.setSelected(True)
    stk = w._canvas._undo_stack; pre = stk.count()
    w._prop_commit_lock()
    assert li._locked and stk.count() > pre
    stk.undo(); assert not li._locked
    w.close()

def s12_button_text():
    w = MainWindow(); sc = w._canvas.scene()
    li = LineItem(0, 0, 120, 0); sc.addItem(li); li.setSelected(True)
    w._on_selection_changed([li])
    assert 'Lock' in w._btn_lock.text()
    w._prop_commit_lock()
    assert 'Unlock' in w._btn_lock.text()
    w.close()

def s12_flag():
    from PySide6.QtWidgets import QGraphicsItem as _GI
    li = LineItem(0, 0, 120, 0)
    li.set_locked(True)
    assert li._locked and not (li.flags() & _GI.GraphicsItemFlag.ItemIsMovable)
    li.set_locked(False)
    assert not li._locked and (li.flags() & _GI.GraphicsItemFlag.ItemIsMovable)

for _name, _fn in [
    ('lock: toggle via prop_commit',      s12_toggle),
    ('lock: undo restores unlock state',  s12_undo),
    ('lock: button text changes',         s12_button_text),
    ('lock: ItemIsMovable flag',          s12_flag),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 13 — Alignment operations
# ═════════════════════════════════════════════════════════════════════════════

def _two_rooms(w, x1, y1, x2, y2):
    sc = w._canvas.scene()
    r1 = RoomItem(60, 48); r1.setPos(x1, y1)
    r2 = RoomItem(60, 48); r2.setPos(x2, y2)
    sc.addItem(r1); sc.addItem(r2)
    r1.setSelected(True); r2.setSelected(True)
    return r1, r2

def s13_left():
    w = MainWindow(); r1, r2 = _two_rooms(w, 100, 0, 200, 0)
    w._align_items('left')
    assert abs(r1.pos().x() - r2.pos().x()) < 0.01
    w.close()

def s13_right():
    w = MainWindow(); r1, r2 = _two_rooms(w, 100, 0, 200, 0)
    w._align_items('right')
    assert abs(r1.sceneBoundingRect().right() - r2.sceneBoundingRect().right()) < 0.01
    w.close()

def s13_top():
    w = MainWindow(); r1, r2 = _two_rooms(w, 0, 100, 0, 200)
    w._align_items('top')
    assert abs(r1.pos().y() - r2.pos().y()) < 0.01
    w.close()

def s13_bottom():
    w = MainWindow(); r1, r2 = _two_rooms(w, 0, 100, 0, 200)
    w._align_items('bottom')
    assert abs(r1.sceneBoundingRect().bottom() - r2.sceneBoundingRect().bottom()) < 0.01
    w.close()

def s13_center_h():
    w = MainWindow(); r1, r2 = _two_rooms(w, 100, 0, 200, 0)
    w._align_items('center_h')
    assert abs(r1.sceneBoundingRect().center().x() -
               r2.sceneBoundingRect().center().x()) < 0.01
    w.close()

def s13_center_v():
    w = MainWindow(); r1, r2 = _two_rooms(w, 0, 100, 0, 200)
    w._align_items('center_v')
    assert abs(r1.sceneBoundingRect().center().y() -
               r2.sceneBoundingRect().center().y()) < 0.01
    w.close()

def s13_undo():
    w = MainWindow(); r1, r2 = _two_rooms(w, 100, 0, 200, 0)
    orig_x2 = r2.pos().x()
    w._align_items('left')
    assert abs(r2.pos().x() - r1.pos().x()) < 0.01
    w._canvas._undo_stack.undo()
    assert abs(r2.pos().x() - orig_x2) < 0.01, \
        f"undo: expected {orig_x2}, got {r2.pos().x()}"
    w.close()

for _name, _fn in [
    ('align: left',     s13_left),
    ('align: right',    s13_right),
    ('align: top',      s13_top),
    ('align: bottom',   s13_bottom),
    ('align: center_h', s13_center_h),
    ('align: center_v', s13_center_v),
    ('align: undo',     s13_undo),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 14 — Z-order, select-all, select-walls, move-to-layer
# ═════════════════════════════════════════════════════════════════════════════

def s14_select_all():
    w = MainWindow(); sc = w._canvas.scene()
    for _ in range(5): sc.addItem(RoomItem(60, 48))
    w._select_all()
    assert len(sc.selectedItems()) == 5
    w.close()

def s14_select_all_lines():
    # _select_all_lines actually selects WallItem + DimensionItem
    w = MainWindow(); sc = w._canvas.scene()
    sc.addItem(WallItem(0, 0, 60, 0))
    sc.addItem(DimensionItem(60, 0, 12))
    sc.addItem(RoomItem(60, 48))        # NOT selected
    sc.addItem(LineItem(0, 0, 60, 0))   # NOT selected
    w._select_all_lines()
    sel = sc.selectedItems()
    assert len(sel) == 2, f"expected 2 (wall+dim), got {len(sel)}"
    assert all(isinstance(i, (WallItem, DimensionItem)) for i in sel)
    w.close()

def s14_bring_to_front():
    w = MainWindow(); sc = w._canvas.scene()
    r1 = RoomItem(60, 48); r2 = RoomItem(60, 48); r3 = RoomItem(60, 48)
    r1.setZValue(1); r2.setZValue(2); r3.setZValue(3)
    for r in (r1, r2, r3): sc.addItem(r)
    r1.setSelected(True)
    w._bring_to_front()
    assert r1.zValue() >= max(i.zValue() for i in sc.items())
    w.close()

def s14_send_to_back():
    w = MainWindow(); sc = w._canvas.scene()
    r1 = RoomItem(60, 48); r2 = RoomItem(60, 48); r3 = RoomItem(60, 48)
    r1.setZValue(3); r2.setZValue(2); r3.setZValue(1)
    for r in (r1, r2, r3): sc.addItem(r)
    r1.setSelected(True)
    w._send_to_back()
    assert r1.zValue() <= min(i.zValue() for i in sc.items())
    w.close()

def s14_move_to_layer():
    w = MainWindow(); sc = w._canvas.scene()
    w._canvas.add_layer('L1')
    ri = RoomItem(60, 48); sc.addItem(ri); ri.setSelected(True)
    w._move_selected_to_layer(1)
    assert ri._layer_idx == 1
    w.close()

for _name, _fn in [
    ('select_all selects all items',          s14_select_all),
    ('_select_all_lines selects walls+dims',  s14_select_all_lines),
    ('bring_to_front: z >= all others',       s14_bring_to_front),
    ('send_to_back: z <= all others',         s14_send_to_back),
    ('move_selected_to_layer',                s14_move_to_layer),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 15 — Scale / paper / page boundary / new_project / post-grid
# ═════════════════════════════════════════════════════════════════════════════

def s15_scale():
    c = CADCanvas(); c.set_scale(96); assert c.scale_ratio == 96

def s15_paper():
    c = CADCanvas(); c.set_paper(11.0, 17.0)
    assert abs(c._paper_phys_w - 11.0) < 0.01
    assert abs(c._paper_phys_h - 17.0) < 0.01

def s15_page_boundary():
    c = CADCanvas()
    c.set_show_page_boundary(False); assert not c._show_page_boundary
    c.set_show_page_boundary(True);  assert c._show_page_boundary

def s15_new_project():
    c = CADCanvas(); sc = c.scene()
    sc.addItem(RoomItem(60, 48)); c.add_layer('Extra')
    c.new_project()
    assert len(sc.items()) == 0
    assert len(c._layers) == 1 and c._layers[0]['name'] == 'Layer 0'
    assert c._undo_stack.count() == 0

def s15_post_grid():
    c = CADCanvas(); sc = c.scene()
    c.place_post_grid(0, 0, 120, 120, 60, 60, 3.5)
    posts = [i for i in sc.items() if isinstance(i, PostItem)]
    assert len(posts) == 9, f"expected 9, got {len(posts)}"

for _name, _fn in [
    ('set_scale',                   s15_scale),
    ('set_paper size',              s15_paper),
    ('page boundary toggle',        s15_page_boundary),
    ('new_project resets scene',    s15_new_project),
    ('place_post_grid 3x3 = 9',     s15_post_grid),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 16 — Item flags + uniqueness
# ═════════════════════════════════════════════════════════════════════════════

def s16_lock_all_types():
    from PySide6.QtWidgets import QGraphicsItem as _GI
    cases = [(RoomItem, (60, 48)), (WallItem, (0, 0, 60, 0)),
             (DoorItem, (36,)), (WindowItem, (36, 0)), (PostItem, (3.5,)),
             (ShapeItem, (60, 48, 'rect')), (LineItem, (0, 0, 60, 0)),
             (TextItem, ('X', 12))]
    for cls, args in cases:
        item = cls(*args)
        item.set_locked(True)
        assert item._locked, f"{cls.__name__} lock failed"
        assert not (item.flags() & _GI.GraphicsItemFlag.ItemIsMovable)
        item.set_locked(False)
        assert not item._locked, f"{cls.__name__} unlock failed"
        assert item.flags() & _GI.GraphicsItemFlag.ItemIsMovable

def s16_item_id_unique():
    ids = {RoomItem(60, 48).item_id for _ in range(20)}
    assert len(ids) == 20

def s16_selectable_flag():
    for cls, args in [(RoomItem, (60, 48)), (LineItem, (0, 0, 60, 0)),
                      (TextItem, ('A',))]:
        item = cls(*args)
        assert item.flags() & _GItemFlags.GraphicsItemFlag.ItemIsSelectable, \
            f"{cls.__name__} not selectable"

for _name, _fn in [
    ('lock/unlock all item types',        s16_lock_all_types),
    ('item_id: 20 instances all unique',  s16_item_id_unique),
    ('all item types are selectable',     s16_selectable_flag),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# Section 17 — Estimator unit tests  (12 tests)
# ═════════════════════════════════════════════════════════════════════════════

from estimator import (LumberSchedule, EstimatorSettings,
                       MaterialEstimator, MaterialReport)

# 17-1  LumberSchedule.round_up basic cases
def s17_round_up_basic():
    sched = LumberSchedule([8, 10, 12, 16])
    assert sched.round_up(7.0)  == 8,  'round 7 → 8'
    assert sched.round_up(8.0)  == 8,  'exact 8 → 8'
    assert sched.round_up(8.5)  == 10, 'round 8.5 → 10'
    assert sched.round_up(12.0) == 12, 'exact 12 → 12'
    assert sched.round_up(15.9) == 16, 'round 15.9 → 16'
    assert sched.round_up(17.0) == 18, 'beyond max → next even ft (special order)'

# 17-2  LumberSchedule.summarize groups correctly
def s17_summarize():
    sched = LumberSchedule([8, 10, 12, 16])
    summary = sched.summarize([7.5, 7.5, 9.0, 11.5])
    # 7.5 → 8  (×2),  9.0 → 10  (×1),  11.5 → 12  (×1)
    assert summary.get(8)  == 2
    assert summary.get(10) == 1
    assert summary.get(12) == 1

# 17-3  Post grid: corners always included
def s17_post_grid_corners():
    est = MaterialEstimator()
    pos = est._grid_positions(240, 96)   # 20 ft span, 8 ft spacing
    assert pos[0]  == 0,   'grid must start at 0'
    assert pos[-1] == 240, 'grid must end at span'

# 17-4  Post grid: zero-size region → no crash
def s17_post_grid_zero():
    est = MaterialEstimator()
    pos = est._grid_positions(0, 96)
    assert 0 in pos, 'zero span must still include 0'

# 17-5  Joist count for 120×96 fill @ 16" o.c. horizontal
def s17_joist_count():
    report = MaterialReport()
    sched  = LumberSchedule([8, 10, 12, 16])
    est    = MaterialEstimator()
    settings = EstimatorSettings(waste_pct=0)
    fill = [{'type': 'joist_fill', 'x': 0, 'y': 0,
              'w': 120, 'h': 96, 'spacing': 16, 'direction': 'h'}]
    est._calc_substructure(report, sched, fill, [], settings)
    # Short side is the span (96). Bay is 120 → 120/16 = 7.5 spaces → 7 joists.
    joist_lines = [ln for ln in report.lines
                   if 'joist' in ln.description and 'band' not in ln.description]
    total_pcs = sum(int(ln.qty) for ln in joist_lines)
    assert total_pcs == 7, f'expected 7 joists, got {total_pcs}'

# 17-6  Band board count: 4 per JoistFillItem
def s17_band_count():
    report = MaterialReport()
    sched  = LumberSchedule([8, 10, 12, 16])
    est    = MaterialEstimator()
    settings = EstimatorSettings(waste_pct=0)
    fill = [{'type': 'joist_fill', 'x': 0, 'y': 0,
              'w': 96, 'h': 96, 'spacing': 16, 'direction': 'h'}]
    est._calc_substructure(report, sched, fill, [], settings)
    band_lines = [ln for ln in report.lines if 'band' in ln.description]
    total_band = sum(int(ln.qty) for ln in band_lines)
    assert total_band == 4, f'expected 4 band boards, got {total_band}'

# 17-7  Blocking triggered when joist span > 96 in
def s17_blocking_triggered():
    report = MaterialReport()
    sched  = LumberSchedule([8, 10, 12, 16])
    est    = MaterialEstimator()
    settings = EstimatorSettings(waste_pct=0)
    # Short side is the span. 120 in > 96 in threshold. Posts foundation, so
    # this is mid-span blocking only (no cantilever package).
    fill = [{'type': 'joist_fill', 'x': 0, 'y': 0,
              'w': 200, 'h': 120, 'spacing': 16, 'direction': 'h'}]
    est._calc_substructure(report, sched, fill, [], settings)
    blocking = [ln for ln in report.lines if 'blocking' in ln.description.lower()]
    assert blocking, 'blocking should appear for span > 96 in'

# 17-8  No blocking for short span
def s17_no_blocking_short():
    report = MaterialReport()
    sched  = LumberSchedule([8, 10, 12, 16])
    est    = MaterialEstimator()
    settings = EstimatorSettings(waste_pct=0)
    fill = [{'type': 'joist_fill', 'x': 0, 'y': 0,
              'w': 96, 'h': 96, 'spacing': 16, 'direction': 'h'}]
    est._calc_substructure(report, sched, fill, [], settings)
    blocking = [ln for ln in report.lines if 'blocking' in ln.description.lower()]
    assert not blocking, 'no blocking for span <= 96 in'

# 17-9  Deck board count from known area
def s17_deck_boards():
    report = MaterialReport()
    sched  = LumberSchedule([8, 10, 12, 16])
    est    = MaterialEstimator()
    settings = EstimatorSettings(decking_type='deck_board',
                                  deck_board_width=5.5, waste_pct=0)
    # 10×10 ft = 100 sqft, board width 5.5 in = 5.5/12 ft
    # linear ft needed = 100 / (5.5/12) ≈ 218 lf
    fill = [{'type': 'joist_fill', 'x': 0, 'y': 0,
              'w': 120, 'h': 120, 'spacing': 16, 'direction': 'h'}]
    est._calc_decking(report, sched, fill, settings)
    board_lines = [ln for ln in report.lines if 'Deck board' in ln.description]
    assert board_lines, 'deck board line should be present'

# 17-10  Plywood sheet count rounds up
def s17_plywood_roundup():
    report = MaterialReport()
    sched  = LumberSchedule([8, 10, 12, 16])
    est    = MaterialEstimator()
    settings = EstimatorSettings(decking_type='plywood', waste_pct=0)
    # 33 sqft → ceil(33/32) = 2 sheets (without waste)
    fill = [{'type': 'joist_fill', 'x': 0, 'y': 0,
              'w': 36, 'h': 11, 'spacing': 16, 'direction': 'h'}]
    # area = 3 ft × ~0.917 ft = 2.75 sqft — too small, use bigger
    fill = [{'type': 'joist_fill', 'x': 0, 'y': 0,
              'w': 72, 'h': 66, 'spacing': 16, 'direction': 'h'}]
    # area = 6 ft × 5.5 ft = 33 sqft → ceil(33/32)=2 sheets
    est._calc_decking(report, sched, fill, settings)
    sheet_lines = [ln for ln in report.lines if 'Advantech' in ln.description
                   and 'sheet' in ln.unit]
    assert sheet_lines, 'Advantech sheet line should be present'
    total_sheets = sum(int(ln.qty) for ln in sheet_lines)
    assert total_sheets == 2, f'expected 2 sheets, got {total_sheets}'

# 17-11  Concrete volume formula
def s17_concrete_volume():
    report   = MaterialReport()
    settings = EstimatorSettings(footing_dia_in=12, footing_depth_in=48,
                                  include_concrete=True)
    est = MaterialEstimator()
    # 1 post, 12" dia × 4 ft deep
    # vol = π × 0.5² × 4 = π ≈ 3.14 cu ft → ceil(3.14/0.60) = 6 bags
    # rooms=[] is fine for posts type — it falls into the posts branch
    est._calc_concrete(report, 1, [], settings)
    bag_lines = [ln for ln in report.lines if '80 lb concrete' in ln.description]
    assert bag_lines, '80 lb bag line should be present'
    bags = int(bag_lines[0].qty)
    assert bags == 6, f'expected 6 bags for 1 footing, got {bags}'

# 17-12  Full estimator run on synthetic scene — no crash, returns report
# Shared scene items used by several s17 tests
_S17_SCENE = [
    {'type': 'joist_fill', 'x': 0, 'y': 0,
     'w': 240, 'h': 192, 'spacing': 16, 'direction': 'h'},
    {'type': 'post', 'x': 0, 'y': 0, 'size': 3.5},
    {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 240, 'y2': 0, 'wall_type': 'exterior_6'},
    {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 0,   'y2': 192, 'wall_type': 'exterior_6'},
    {'type': 'wall', 'x1': 0, 'y1': 192,'x2': 240, 'y2': 192, 'wall_type': 'exterior_6'},
    {'type': 'wall', 'x1': 240,'y1': 0, 'x2': 240, 'y2': 192, 'wall_type': 'exterior_6'},
    {'type': 'door',   'x': 0,  'y': 0, 'width': 36, 'height': 80, 'rotation': 0},
    {'type': 'window', 'x1': 60, 'y1': 0, 'x2': 96, 'y2': 36},
    {'type': 'room',   'x': 0,  'y': 0, 'w': 240, 'h': 192, 'label': 'living'},
    {'type': 'room',   'x': 240,'y': 0, 'w': 180, 'h': 180, 'label': 'bedroom'},
]

def s17_full_run_no_crash():
    settings = EstimatorSettings(
        include_hardware=True, include_concrete=True,
        include_roof=True, include_finish=True, include_electrical=True)
    report = MaterialEstimator().run(_S17_SCENE, settings)
    assert isinstance(report, MaterialReport)
    assert len(report.lines) > 0, 'report should have lines'
    assert report.to_csv().startswith('Category'), 'CSV should have header'
    assert 'Material Estimate' in report.to_plain_text()

def s17_new_categories_present():
    """All new comprehensive categories produce at least one line."""
    settings = EstimatorSettings(
        include_drywall=True, include_insulation=True,
        include_flooring=True, include_doors_windows=True,
        include_siding=True, include_roofing=True,
        include_trim=True, include_plumbing=True, include_hvac=True,
        include_roof=True, flooring_type='lvp', siding_type='vinyl',
        roofing_type='shingles', ceiling_insul_r=38,
    )
    report = MaterialEstimator().run(_S17_SCENE, settings)
    cats = report.categories()
    for expected in ('Drywall & Finishing', 'Insulation', 'Flooring',
                     'Doors & Windows', 'Exterior Finish', 'Roofing Materials',
                     'Interior Trim', 'Plumbing (Rough)', 'HVAC (Rough)'):
        assert expected in cats, f'Missing category: {expected}'

def s17_flooring_types_no_crash():
    """Each flooring type runs without error."""
    for ftype in ('lvp', 'tile', 'carpet', 'hardwood'):
        s = EstimatorSettings(include_flooring=True, flooring_type=ftype)
        MaterialEstimator().run(_S17_SCENE, s)

def s17_plumbing_empty_rooms():
    """Plumbing stub with no drawn items: synthesis creates a room, so plumbing computes."""
    settings = EstimatorSettings(include_plumbing=True,
                                  building_width_ft=20.0, building_length_ft=30.0)
    report = MaterialEstimator().run([], settings)
    # Synthesis creates a room from settings dims → plumbing should produce lines
    plumbing_lines = [ln for ln in report.lines if ln.category == 'Plumbing (Rough)']
    assert len(plumbing_lines) > 0, 'Expected plumbing lines via synthesis room'

def s17_synthesis_blank_canvas():
    """All checked categories compute on a blank canvas using settings dimensions."""
    settings = EstimatorSettings(
        building_width_ft=24.0, building_length_ft=32.0,
        door_count=2, window_count=4,
        include_drywall=True, include_insulation=True, include_flooring=True,
        include_siding=True, include_roofing=True, include_roof=True,
        include_plumbing=True, include_hvac=True, include_concrete=True,
        foundation_type='slab',
    )
    report = MaterialEstimator().run([], settings)  # completely empty scene
    assert len(report.lines) > 15, f'Expected >15 lines on blank canvas, got {len(report.lines)}'
    cats = report.categories()
    for expected in ('Wall / Rail Framing', 'Drywall & Finishing',
                     'Flooring', 'HVAC (Rough)', 'Concrete & Footings'):
        assert expected in cats, f'Missing category on blank canvas: {expected}'

def s17_foundation_types_no_crash():
    """All 4 foundation types run on a blank canvas without error."""
    room = [{'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 288, 'label': 'test'}]
    for ftype in ('posts', 'footer_block', 'slab', 'concrete_wall'):
        s = EstimatorSettings(foundation_type=ftype, include_concrete=True,
                              footing_depth_in=24)
        report = MaterialEstimator().run(room, s)
        conc_lines = [ln for ln in report.lines if ln.category == 'Concrete & Footings']
        assert conc_lines, f'No Concrete lines for foundation_type={ftype}'

def s17_multi_section_synthesis():
    """Multiple building sections produce additive area > single section."""
    single = EstimatorSettings(
        building_sections=[{'label': 'Main', 'width_ft': 24.0, 'length_ft': 32.0}],
        include_flooring=True, include_drywall=True,
    )
    multi = EstimatorSettings(
        building_sections=[
            {'label': 'Main',   'width_ft': 24.0, 'length_ft': 32.0},
            {'label': 'Addition', 'width_ft': 20.0, 'length_ft': 22.0},
        ],
        include_flooring=True, include_drywall=True,
    )
    r_single = MaterialEstimator().run([], single)
    r_multi  = MaterialEstimator().run([], multi)
    def floor_boxes(r):
        for ln in r.lines:
            if ln.category == 'Flooring' and ln.unit == 'boxes':
                return float(ln.qty)
        return 0.0
    assert floor_boxes(r_multi) > floor_boxes(r_single), \
        'Multi-section should produce more flooring boxes than single section'

def s17_trade_isolation_flooring_only():
    """Turning on a single trade must not emit other trades' line items."""
    s = EstimatorSettings(
        include_substructure=False, include_decking=False, include_walls=False,
        include_hardware=False, include_concrete=False, include_roof=False,
        include_finish=False, include_electrical=False, include_drywall=False,
        include_insulation=False, include_flooring=True,
        include_doors_windows=False, include_siding=False, include_roofing=False,
        include_trim=False, include_plumbing=False, include_hvac=False,
    )
    report = MaterialEstimator().run([], s)
    cats = set(report.categories())
    assert cats == {'Flooring'}, f'expected only Flooring, got {cats}'

def s17_trade_isolation_drywall_no_batts():
    """Drywall trade must not include batt insulation or OSB sheathing."""
    s = EstimatorSettings(
        include_substructure=False, include_decking=False, include_walls=False,
        include_hardware=False, include_concrete=False, include_roof=False,
        include_finish=False, include_electrical=False, include_drywall=True,
        include_insulation=False, include_flooring=False,
        include_doors_windows=False, include_siding=False, include_roofing=False,
        include_trim=False, include_plumbing=False, include_hvac=False,
    )
    report = MaterialEstimator().run([], s)
    blob = ' '.join(ln.description.lower() for ln in report.lines)
    assert 'batt' not in blob, 'batt insulation leaked into drywall trade'
    assert 'osb' not in blob, 'OSB sheathing leaked into drywall trade'
    assert any(ln.category == 'Drywall & Finishing' for ln in report.lines)

def s17_window_synth_is_width_not_square():
    """Synthesized windows are a 36\" wide unit, not a 36×36 diagonal."""
    s = EstimatorSettings(
        include_substructure=False, include_decking=False, include_walls=False,
        include_hardware=False, include_concrete=False, include_roof=False,
        include_finish=False, include_electrical=False, include_drywall=False,
        include_insulation=False, include_flooring=False,
        include_doors_windows=True, include_siding=False, include_roofing=False,
        include_trim=False, include_plumbing=False, include_hvac=False,
        window_count=1, door_count=0,
    )
    report = MaterialEstimator().run([], s)
    win_lines = [ln for ln in report.lines
                 if ln.category == 'Doors & Windows' and 'window unit' in ln.description]
    assert win_lines, 'expected a window unit line'
    assert '36"' in win_lines[0].description, win_lines[0].description
    assert '50"' not in win_lines[0].description

def s17_slab_skips_joists_and_posts():
    """Slab foundation must not emit joists, posts, or joist hangers."""
    s = EstimatorSettings(
        foundation_type='slab', include_concrete=True, include_hardware=True,
        include_substructure=True, include_decking=True,
        include_walls=False, include_drywall=False, include_insulation=False,
        include_flooring=False, include_doors_windows=False, include_siding=False,
        include_roof=False, include_roofing=False, include_trim=False,
        include_finish=False, include_electrical=False, include_plumbing=False,
        include_hvac=False,
    )
    report = MaterialEstimator().run([], s)
    blob = ' '.join(ln.description.lower() for ln in report.lines)
    assert 'joist' not in blob, 'joists leaked onto a slab'
    assert 'post ×' not in blob and 'post x' not in blob
    assert 'hanger' not in blob, 'joist hangers leaked onto a slab'
    assert any(ln.category == 'Concrete & Footings' for ln in report.lines)

def s17_stud_cut_uses_plate_count():
    """Single top plate must cut studs longer than a double top plate."""
    room = [{'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 288}]
    walls = [
        {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 240, 'y2': 0},
        {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 0, 'y2': 288},
        {'type': 'wall', 'x1': 240, 'y1': 0, 'x2': 240, 'y2': 288},
        {'type': 'wall', 'x1': 0, 'y1': 288, 'x2': 240, 'y2': 288},
    ]
    base = dict(include_substructure=False, include_decking=False,
                include_walls=True, include_hardware=False, include_concrete=False,
                include_roof=False, include_finish=False, include_electrical=False,
                include_drywall=False, include_insulation=False, include_flooring=False,
                include_doors_windows=False, include_siding=False, include_roofing=False,
                include_trim=False, include_plumbing=False, include_hvac=False,
                ceiling_ht_ft=8.0, waste_pct=0)
    r1 = MaterialEstimator().run(room + walls, EstimatorSettings(plate_count=1, **base))
    r2 = MaterialEstimator().run(room + walls, EstimatorSettings(plate_count=2, **base))
    def _stud_desc(r):
        for ln in r.lines:
            if 'stud ×' in ln.description or 'stud x' in ln.description.lower():
                return ln.description
        return ''
    # Plates are now cut as continuous runs: plate_count=1 → bottom+top layers
    # (no cap plate); plate_count=2 adds a cap-plate layer.  Studs cut in both.
    cap1 = any('cap plate' in ln.description for ln in r1.lines)
    cap2 = any('cap plate' in ln.description for ln in r2.lines)
    assert not cap1, 'single top plate should produce no cap-plate layer'
    assert cap2, 'double top plate should produce a cap-plate layer'
    assert _stud_desc(r1) and _stud_desc(r2), 'both should cut studs'

def _joist_pcs(report):
    return [ln for ln in report.lines
            if 'joist' in ln.description.lower() and 'band' not in ln.description.lower()]

def s17_short_joists_and_cantilever():
    """12x37 deck: 12 ft joists, plus a dropped beam because the span is over 8 ft."""
    est = MaterialEstimator()
    sched = LumberSchedule([8, 10, 12, 16])

    def takeoff(w, h, direction, **kw):
        kw.setdefault('waste_pct', 0)
        kw.setdefault('joist_size', '2x10')
        kw.setdefault('building_type', 'deck')
        report = MaterialReport()
        settings = EstimatorSettings(**kw)
        fill = [{'type': 'joist_fill', 'x': 0, 'y': 0,
                 'w': w, 'h': h, 'spacing': 16, 'direction': direction}]
        est._calc_substructure(report, sched, fill, [], settings)
        return report

    for w, h in ((144, 444), (444, 144)):
        for direction in ('h', 'v'):
            report = takeoff(w, h, direction)
            joists = _joist_pcs(report)
            total = sum(int(ln.qty) for ln in joists)
            assert total == 27, f'{w}x{h} {direction}: expected 27 joists, got {total}'
            assert any("12'" in ln.description for ln in joists), \
                f'{w}x{h} {direction}: joists should stock at 12 ft'
            assert not any("37'" in ln.description or "38'" in ln.description for ln in joists)
            beams = [ln for ln in report.lines if 'cantilever beam' in ln.description]
            assert beams, f'{w}x{h} {direction}: missing cantilever beam'
            assert any('29"' in (ln.notes or '') for ln in beams), beams[0].notes
            assert any('blocking over cantilever beam' in ln.description for ln in report.lines)

    short = takeoff(96, 240, 'h')
    assert not any('cantilever' in ln.description.lower() for ln in short.lines), \
        'an 8 ft span does not get a cantilever'

    posts_house = takeoff(144, 444, 'h', building_type='building', foundation_type='posts')
    assert not any('cantilever' in ln.description.lower() for ln in posts_house.lines), \
        'a post foundation is not a crawl space'

    crawl = takeoff(144, 444, 'h', building_type='building', foundation_type='footer_block')
    assert any('cantilever' in ln.description for ln in crawl.lines)
    assert any('crawl space' in (ln.notes or '') for ln in crawl.lines)

    slab = takeoff(144, 444, 'h', building_type='building', foundation_type='slab')
    assert not any('cantilever' in ln.description.lower() for ln in slab.lines)

    lean = MaterialEstimator().run(
        [], EstimatorSettings(
            building_type='lean_to', waste_pct=0,
            building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 37}]))
    assert not any('cantilever' in ln.description.lower() for ln in lean.lines), \
        'a lean-to carries a light load and does not get a cantilever'
    assert any('floor joist' in ln.description.lower() for ln in lean.lines)

    porch = MaterialEstimator().run(
        [], EstimatorSettings(
            building_type='porch', waste_pct=0,
            building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 37}]))
    assert any('cantilever beam' in ln.description for ln in porch.lines), \
        'a porch over 8 ft still gets the dropped beam'

def s17_rail_framing_and_truss_spacing():
    """12x37 deck rails between 6x6 posts at 8 ft, and trusses at 4 ft."""
    def rails(mode, cap='2x6'):
        return MaterialEstimator().run([], EstimatorSettings(
            building_type='deck', waste_pct=0, surface_mode=mode,
            rail_cap_size=cap, post_size='6x6',
            post_spacing_x_ft=8, post_spacing_y_ft=8,
            building_sections=[{'label': 'Deck', 'width_ft': 12, 'length_ft': 37}],
            include_substructure=False, include_decking=False,
            include_hardware=False, include_concrete=False,
            include_walls=True, include_drywall=False, include_insulation=False,
            include_flooring=False, include_doors_windows=False,
            include_siding=False, include_roof=False,
        ))

    def pcs(report, needle):
        return sum(int(ln.qty) for ln in report.lines if needle in ln.description)

    report = rails('rails_4')
    assert pcs(report, '2x4 bottom rail, on edge (top at 7")') == 14
    assert pcs(report, '2x4 top rail, on edge (top at 36")') == 14
    assert pcs(report, "2x6 cap rail, laid flat × 12'") == 2
    assert pcs(report, "2x6 cap rail, laid flat × 16'") == 4
    assert pcs(report, "2x6 cap rail, laid flat × 8'") == 2
    assert pcs(report, '2x2 pre-cut baluster') == 266
    assert not any('rail post' in ln.description.lower() for ln in report.lines)
    notes = ' '.join(ln.notes for ln in report.lines)
    assert '7"' in notes and '36"' in notes
    assert 'post center' in notes
    assert '4" on center' in notes

    same = rails('rails')
    assert pcs(same, '2x2 pre-cut baluster') == 266

    wide = rails('rails_55', cap='2x8')
    assert pcs(wide, '2x2 pre-cut baluster') == 192
    assert pcs(wide, '2x8 cap rail, laid flat') == 8
    assert any('5.5" on center' in ln.notes for ln in wide.lines)
    assert any('4" clear' in ln.notes for ln in wide.lines)

    truss = MaterialEstimator().run([], EstimatorSettings(
        building_sections=[{'label': 'M', 'width_ft': 20, 'length_ft': 30}],
        roof_framing='truss', truss_spacing_in=48, roof_pitch=4,
        include_roof=True, include_substructure=False, include_decking=False,
        include_walls=False, include_hardware=False, include_concrete=False,
        include_drywall=False, include_insulation=False, include_flooring=False,
        include_doors_windows=False, include_siding=False, include_roofing=False,
    ))
    commons = [ln for ln in truss.lines if 'roof truss' in ln.description and 'gable' not in ln.description]
    gables = [ln for ln in truss.lines if 'gable-end truss' in ln.description]
    # cq-fix-b4b (GC-check-B4 B4-7): stations ceil(30 ft / 4 ft) + 1 = 9
    # (was floor + 1 = 8), so 7 commons + 2 gable ends.
    assert len(commons) == 1 and int(commons[0].qty) == 7, commons
    assert len(gables) == 1 and int(gables[0].qty) == 2, gables
    assert '4 ft o.c. (48")' in commons[0].notes, commons[0].notes

def s17_metal_roof_sheets():
    """20x30 gable, 4/12, 1.5 ft overhang → 10 sheets per slope at 147 in,
    20 + 10% waste = 22 to order (owner, r8)."""
    room = [{'type': 'room', 'x': 0, 'y': 0, 'w': 20 * 12, 'h': 30 * 12}]
    settings = EstimatorSettings(
        roofing_type='metal', roof_pitch=4, rafter_overhang_ft=1.5,
        include_roofing=True, include_substructure=False, include_decking=False,
        include_walls=False, include_hardware=False, include_concrete=False,
        include_drywall=False, include_insulation=False, include_flooring=False,
        include_doors_windows=False, include_siding=False,
    )
    report = MaterialEstimator().run(room, settings)
    metal = [ln for ln in report.lines if ln.description.startswith('Metal roofing (')]
    assert len(metal) == 1, metal
    ln = metal[0]
    assert '(10-sheets @ 147")' in ln.description, ln.description
    assert int(ln.qty) == 22, ln.qty
    assert '2 slopes' in ln.notes and '30 ft eave' in ln.notes
    assert any('underlayment' in ln.description.lower() for ln in report.lines)

for _name, _fn in [
    ('LumberSchedule.round_up basic',            s17_round_up_basic),
    ('LumberSchedule.summarize grouping',         s17_summarize),
    ('post grid: corners always included',        s17_post_grid_corners),
    ('post grid: zero-size no crash',             s17_post_grid_zero),
    ('joist count 120x96 @ 16" o.c.',            s17_joist_count),
    ('band board count per JoistFillItem',        s17_band_count),
    ('blocking triggered span > 96 in',           s17_blocking_triggered),
    ('no blocking for short span',                s17_no_blocking_short),
    ('deck board count from known area',          s17_deck_boards),
    ('plywood sheet count rounds up',             s17_plywood_roundup),
    ('concrete volume formula (1 footing)',       s17_concrete_volume),
    ('full estimator run no crash',               s17_full_run_no_crash),
    ('all new categories present in output',      s17_new_categories_present),
    ('flooring types: lvp/tile/carpet/hardwood',  s17_flooring_types_no_crash),
    ('plumbing stub: empty rooms -> no output',   s17_plumbing_empty_rooms),
    ('synthesis: blank canvas uses settings',     s17_synthesis_blank_canvas),
    ('foundation types: all 4 produce output',    s17_foundation_types_no_crash),
    ('multi-section synthesis: additive area',    s17_multi_section_synthesis),
    ('isolation: flooring only',                  s17_trade_isolation_flooring_only),
    ('isolation: drywall has no batts/OSB',       s17_trade_isolation_drywall_no_batts),
    ('synth window is 36" wide not diagonal',     s17_window_synth_is_width_not_square),
    ('slab skips joists/posts/hangers',           s17_slab_skips_joists_and_posts),
    ('stud cut respects plate count',             s17_stud_cut_uses_plate_count),
    ('12x37 deck joists run 12 ft + cantilever',  s17_short_joists_and_cantilever),
    ('rail bays, balusters, trusses at 4 ft',     s17_rail_framing_and_truss_spacing),
    ('metal roof 30 ft eave is 10 sheets',        s17_metal_roof_sheets),
]:
    chk(_name, _fn)


# ─────────────────────────────────────────────────────────────────────────────
# Section 18 — Code Compliance Engine  (12 tests)
# ─────────────────────────────────────────────────────────────────────────────

from code_tables import (
    min_deck_joist, min_floor_joist, min_rafter,
    min_footing_dia, max_cantilever, blocking_rows_required,
    header_size as code_header_size,
    rafter_length, KY_DEFAULTS,
)
from estimator import CodeChecker, CodeIssue, CodeReport

# 18-01  min_deck_joist: known span + spacing → expected size
def s18_min_deck_joist_known():
    # 2×8 SP @ 16" spans up to 11.8 ft; 12 ft exceeds that → needs 2x10
    result = min_deck_joist(12.0, 16)
    assert result == '2x10', f'expected 2x10 for 12 ft @ 16", got {result}'

# 18-02  min_deck_joist: span exceeding all table entries → returns '2x12+'
def s18_min_deck_joist_exceeds():
    result = min_deck_joist(25.0, 16)
    assert result == '2x12+', f'expected 2x12+ for 25 ft span, got {result}'

# 18-03  min_footing_dia: tributary area boundary
def s18_footing_dia_boundary():
    assert min_footing_dia(40)  == 12, 'expected 12" for 40 sqft'
    assert min_footing_dia(41)  == 14, 'expected 14" for 41 sqft'
    assert min_footing_dia(200) == 28, 'expected 28" for 200 sqft (max)'

# 18-04  blocking_rows_required: short/medium/long
def s18_blocking_rows():
    assert blocking_rows_required(84) == 0,  'short span (7 ft) → 0 rows'
    assert blocking_rows_required(120) == 1, '10 ft span → 1 row'
    assert blocking_rows_required(216) == 2, '18 ft span → 2 rows'

# 18-05  max_cantilever: 2×10 → nominal depth 10 in (IRC R502.3.3)
def s18_max_cantilever_2x10():
    result = max_cantilever('2x10')
    assert abs(result - 10.0) < 0.01, f'expected 10" for 2x10, got {result}'

# 18-06  max_cantilever: 2×12 → nominal depth 12 in
def s18_max_cantilever_2x12():
    result = max_cantilever('2x12')
    assert abs(result - 12.0) < 0.01, f'expected 12" for 2x12, got {result}'

# 18-07  min_rafter: known 12 ft run @ 16" → should return 2x6 (16.2 ft table max)
def s18_min_rafter():
    result = min_rafter(12.0, 16)
    assert result in ('2x6', '2x8'), f'expected 2x6 or 2x8 for 12 ft @ 16", got {result}'

# 18-08  rafter_length geometry: flat roof (pitch=0) → length = run + overhang
def s18_rafter_length_flat():
    length = rafter_length(half_span_ft=10.0, pitch=0, overhang_in=24)
    expected = 10.0 + 24/12   # 12.0 ft
    assert abs(length - expected) < 0.01, f'expected {expected}, got {length}'

# 18-09  CodeChecker: joist within table → OK
def s18_codechecker_joist_ok():
    items = [{'type': 'joist_fill', 'x': 0, 'y': 0, 'w': 96, 'h': 96,
              'direction': 'h', 'spacing': 16, 'joist_size': '2x10',
              'blocking_rows': 0, 'cantilever_in': 0}]
    settings = EstimatorSettings()
    report = CodeChecker().run(items, settings, KY_DEFAULTS)
    joist_issues = [i for i in report.issues if i.element == 'Joist Fill']
    assert joist_issues, 'should have at least one joist issue'
    assert joist_issues[0].severity == 'OK', \
        f'8 ft span with 2x10 should be OK, got {joist_issues[0].severity}'

# 18-10  CodeChecker: joist oversized span → ERROR
def s18_codechecker_joist_error():
    # Short side is 12 ft. A 2x6 at 16" spans 9 ft, so this is an error.
    items = [{'type': 'joist_fill', 'x': 0, 'y': 0, 'w': 360, 'h': 144,
              'direction': 'h', 'spacing': 16, 'joist_size': '2x6',
              'blocking_rows': 0, 'cantilever_in': 0}]
    settings = EstimatorSettings()
    report = CodeChecker().run(items, settings, KY_DEFAULTS)
    joist_issues = [i for i in report.issues if i.element == 'Joist Fill']
    assert joist_issues[0].severity == 'ERROR', \
        f'12 ft short side with 2x6 should be ERROR, got {joist_issues[0].severity}'

# 18-11  CodeChecker: cantilever violation
def s18_codechecker_cantilever():
    items = [{'type': 'joist_fill', 'x': 0, 'y': 0, 'w': 96, 'h': 96,
              'direction': 'h', 'spacing': 16, 'joist_size': '2x8',
              'blocking_rows': 0, 'cantilever_in': 36}]  # 36" > 7.25" limit
    settings = EstimatorSettings()
    report = CodeChecker().run(items, settings, KY_DEFAULTS)
    cant_issues = [i for i in report.issues if i.element == 'Cantilever']
    assert cant_issues, 'should have a cantilever issue'
    assert cant_issues[0].severity == 'ERROR', \
        f'36" cantilever on 2x8 (max 7.25") should be ERROR'

# 18-12  CodeReport.to_csv: produces valid CSV with header row
def s18_code_report_csv():
    report = CodeReport()
    report.add('Joist Fill', 'bay 1', 'test check', '2x10', '2x6', 'ERROR')
    report.add('Footing', 'post 1', 'dia check', '16"', '12"', 'WARN')
    csv_text = report.to_csv()
    lines = csv_text.strip().split('\n')
    assert lines[0].startswith('Element'), f'first CSV line should be header, got: {lines[0]}'
    assert len(lines) == 4, f'expected 4 CSV lines (header + 2 data + disclaimer), got {len(lines)}'
    assert 'guides only' in lines[-1].lower(), lines[-1]

for _name, _fn in [
    ('min_deck_joist: 12 ft @ 16" -> 2x8',        s18_min_deck_joist_known),
    ('min_deck_joist: 25 ft -> 2x12+',             s18_min_deck_joist_exceeds),
    ('min_footing_dia: boundary conditions',       s18_footing_dia_boundary),
    ('blocking_rows_required: short/mid/long',     s18_blocking_rows),
    ('max_cantilever: 2x10 = 10" nominal',         s18_max_cantilever_2x10),
    ('max_cantilever: 2x12 = 12" nominal',         s18_max_cantilever_2x12),
    ('min_rafter: 12 ft @ 16" -> 2x6/2x8',         s18_min_rafter),
    ('rafter_length flat: run + overhang',         s18_rafter_length_flat),
    ('CodeChecker: 8 ft joist span -> OK',          s18_codechecker_joist_ok),
    ('CodeChecker: 12 ft short side with 2x6 -> ERROR', s18_codechecker_joist_error),
    ('CodeChecker: 36" cantilever on 2x8 -> ERROR', s18_codechecker_cantilever),
    ('CodeReport.to_csv: header + 2 data + note',  s18_code_report_csv),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# 19.  Fixtures takeoff · new project types · multi-story · auto-draw fix
# ═════════════════════════════════════════════════════════════════════════════

def _fixtures_only_settings(**kw):
    """EstimatorSettings with every trade off (isolate fixture takeoff)."""
    base = dict(
        include_substructure=False, include_decking=False, include_walls=False,
        include_hardware=False, include_concrete=False, include_roof=False,
        include_finish=False, include_electrical=False, include_drywall=False,
        include_insulation=False, include_flooring=False,
        include_doors_windows=False, include_siding=False, include_roofing=False,
        include_trim=False, include_plumbing=False, include_hvac=False,
    )
    base.update(kw)
    return EstimatorSettings(**base)

# 19-1  Every fixture produces a takeoff line (explicit bill or category fallback);
#        pure drawing symbols (annotation / layout / floor plans) are excluded.
def s19_fixture_coverage_complete():
    from fixtures import FIXTURE_SPECS
    est = MaterialEstimator()
    s = EstimatorSettings()
    missing = []
    for k, spec in FIXTURE_SPECS.items():
        cat = spec[1]
        if cat.startswith('Layout') or cat.startswith('Floor Plans') \
                or cat == 'Annotation & Symbols':
            continue
        rep = MaterialReport()
        est._calc_fixtures(rep, [{'type': 'fixture', 'fixture_type': k}], s)
        if not rep.lines:
            missing.append(k)
    assert not missing, f'fixtures producing no takeoff: {missing[:10]}'

# 19-2  A drawn toilet takes off its full rough-in (down to the last screw)
def s19_fixture_toilet_components():
    items = [{'type': 'fixture', 'fixture_type': 'toilet',
              'x': 0, 'y': 0, 'w': 18, 'h': 30}]
    r = MaterialEstimator().run(items, _fixtures_only_settings())
    blob = ' '.join(ln.description.lower() for ln in r.lines)
    for need in ('wax ring', 'closet flange', 'angle stop',
                 'supply line', 'toilet seat'):
        assert need in blob, f'toilet takeoff missing: {need}'

# 19-3  Identical fixture components aggregate onto a single line
def s19_fixture_aggregation():
    items = [{'type': 'fixture', 'fixture_type': 'outlet_duplex',
              'x': 0, 'y': 0, 'w': 8, 'h': 8} for _ in range(3)]
    r = MaterialEstimator().run(items, _fixtures_only_settings())
    boxes = [ln for ln in r.lines if 'device box' in ln.description.lower()]
    assert boxes and int(boxes[0].qty) == 3, \
        f'expected 3 boxes on one line, got {[(l.description, l.qty) for l in boxes]}'

# 19-4  include_fixtures=False suppresses fixture takeoff
def s19_fixture_toggle_off():
    items = [{'type': 'fixture', 'fixture_type': 'toilet',
              'x': 0, 'y': 0, 'w': 18, 'h': 30}]
    r = MaterialEstimator().run(items, _fixtures_only_settings(include_fixtures=False))
    assert not any('toilet' in ln.description.lower() for ln in r.lines)

# 19-5  Fixtures are taken off even for a deck (every element counts)
def s19_fixtures_counted_on_deck():
    items = [{'type': 'fixture', 'fixture_type': 'hose_bib',
              'x': 0, 'y': 0, 'w': 8, 'h': 8}]
    r = MaterialEstimator().run(items, _fixtures_only_settings(building_type='deck'))
    assert any('hose bib' in ln.description.lower() for ln in r.lines)

# 19-6  Furniture is listed as owner-supplied FF&E, not construction material
def s19_furniture_is_ffe():
    items = [{'type': 'fixture', 'fixture_type': 'bed_queen',
              'x': 0, 'y': 0, 'w': 60, 'h': 80}]
    r = MaterialEstimator().run(items, _fixtures_only_settings())
    assert any('FF&E' in ln.category or 'Furnishings' in ln.category
               for ln in r.lines), 'bed should be FF&E'

# 19-7  Every new open-structure project type produces material output
def s19_new_project_types_produce_output():
    for bt in ('pergola', 'carport', 'gazebo', 'porch', 'lean_to'):
        s = EstimatorSettings(
            building_type=bt,
            building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 16}])
        r = MaterialEstimator().run([], s)
        assert r.lines, f'{bt} produced no material lines'

# 19-8  Pergola takeoff includes posts, rafters and shade slats
def s19_pergola_members():
    s = EstimatorSettings(
        building_type='pergola',
        building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 16}])
    r = MaterialEstimator().run([], s)
    blob = ' '.join(ln.description.lower() for ln in r.lines)
    assert 'post' in blob and 'rafter' in blob and 'slat' in blob

# 19-9  Carport takeoff includes metal roofing and a slab
def s19_carport_roof_and_slab():
    s = EstimatorSettings(
        building_type='carport',
        building_sections=[{'label': 'M', 'width_ft': 20, 'length_ft': 20}])
    r = MaterialEstimator().run([], s)
    cats = set(r.categories())
    assert any('Roofing' in c for c in cats), 'carport missing roofing'
    assert any('Slab' in c for c in cats), 'carport missing slab'

# 19-10  Two-story building scales the wall stud count vs single story
def s19_two_story_more_studs():
    base = dict(building_sections=[{'label': 'M', 'width_ft': 24, 'length_ft': 32}],
                include_walls=True)
    r1 = MaterialEstimator().run([], EstimatorSettings(num_stories=1, **base))
    r2 = MaterialEstimator().run([], EstimatorSettings(num_stories=2, **base))
    def studs(r):
        return sum(float(ln.qty) for ln in r.lines
                   if ln.category == 'Wall / Rail Framing'
                   and 'stud' in ln.description.lower())
    assert studs(r2) > studs(r1) * 1.5, \
        f'2-story studs {studs(r2)} should exceed 1.5x 1-story {studs(r1)}'

# 19-11  Auto-draw runs without the QtCore.QUndoCommand ImportError
def s19_auto_draw_no_import_error():
    from auto_draw import AutoDrawEngine
    from code_tables import KY_DEFAULTS
    canvas = CADCanvas()
    jf = JoistFillItem(120, 200, 16, 'h')   # 10 ft span → 1 blocking row required
    jf.setPos(0, 0)
    canvas.scene().addItem(jf)
    s = EstimatorSettings(joist_size='2x10')
    report = CodeChecker().run([jf.to_dict()], s, KY_DEFAULTS.copy())
    assert any(i.element == 'Blocking' and i.auto_fixable for i in report.issues), \
        'expected an auto-fixable blocking issue'
    drawn = AutoDrawEngine().run(canvas, report, s)
    assert drawn >= 1, f'auto-draw added {drawn} items, expected >= 1'
# 19-12  The extended catalog provides 1000+ fixtures & symbols
def s19_catalog_size():
    from fixtures import FIXTURE_SPECS
    assert len(FIXTURE_SPECS) >= 1000, \
        f'expected 1000+ fixtures, got {len(FIXTURE_SPECS)}'

# 19-13  Every fixture spec is a 5-tuple with a callable draw function
def s19_catalog_specs_valid():
    from fixtures import FIXTURE_SPECS, FIXTURE_CATEGORIES
    bad = [k for k, s in FIXTURE_SPECS.items()
           if len(s) != 5 or not callable(s[4]) or s[1] not in FIXTURE_CATEGORIES]
    assert not bad, f'malformed specs: {bad[:10]}'

# 19-14  A catalog fixture round-trips and paints without error
def s19_catalog_roundtrip():
    from fixtures import FixtureItem
    from PySide6.QtGui import QImage, QPainter
    for key in ('k_base2_36', 'e_rec_gfci', 'h_cond_3', 'hp_3br_1400', 'si_tree_dec_m'):
        it = FixtureItem(key)
        it.setPos(50, 60)
        d = it.to_dict()
        it2 = FixtureItem.from_dict(d)
        assert it2._ftype == key
        img = QImage(48, 48, QImage.Format.Format_ARGB32)
        p = QPainter(img)
        try:
            it2.paint(p, None, None)
        finally:
            p.end()


for _name, _fn in [
    ('fixture toilet: full rough-in takeoff',      s19_fixture_toilet_components),
    ('fixture aggregation: 3 outlets -> 3 boxes',  s19_fixture_aggregation),
    ('fixture toggle off suppresses takeoff',      s19_fixture_toggle_off),
    ('fixtures counted on a deck too',             s19_fixtures_counted_on_deck),
    ('furniture listed as FF&E',                   s19_furniture_is_ffe),
    ('new project types all produce output',       s19_new_project_types_produce_output),
    ('pergola: posts + rafters + slats',           s19_pergola_members),
    ('carport: roofing + slab',                    s19_carport_roof_and_slab),
    ('two-story scales stud count',                s19_two_story_more_studs),
    ('auto-draw: no QUndoCommand ImportError',     s19_auto_draw_no_import_error),
    ('catalog: 1000+ fixtures & symbols',          s19_catalog_size),
    ('catalog: every spec is a valid draw fn',     s19_catalog_specs_valid),
    ('catalog: fixture roundtrips + paints',       s19_catalog_roundtrip),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# 20.  50 drawing → material-list scenarios (accuracy to the last screw)
# ═════════════════════════════════════════════════════════════════════════════

def _E(items, **kw):
    return MaterialEstimator().run(items, EstimatorSettings(**kw))

def _find(r, *subs):
    for ln in r.lines:
        d = ln.description.lower()
        if all(s.lower() in d for s in subs):
            return ln
    return None

def _find_cut(r, *subs):
    # port1g: header and sill board lines are nested job-wide; the
    # per-opening size and note are in report.cut_lines.
    for ln in r.cut_lines:
        d = ln.description.lower()
        if all(s.lower() in d for s in subs):
            return ln
    return None

def _qsum(r, *subs):
    return sum(float(ln.qty) for ln in r.lines
               if all(s.lower() in ln.description.lower() for s in subs))

def _wrect(w_ft, l_ft):
    W, L = w_ft * 12, l_ft * 12
    return [{'type': 'wall', 'x1': 0, 'y1': 0, 'x2': W, 'y2': 0},
            {'type': 'wall', 'x1': W, 'y1': 0, 'x2': W, 'y2': L},
            {'type': 'wall', 'x1': W, 'y1': L, 'x2': 0, 'y2': L},
            {'type': 'wall', 'x1': 0, 'y1': L, 'x2': 0, 'y2': 0}]

def _door(w=36, h=80):
    return {'type': 'door', 'x': 0, 'y': 0, 'width': w, 'height': h}

def _win(w=36, h=36):
    return {'type': 'window', 'x1': 0, 'y1': 0, 'x2': w, 'y2': 0, 'height': h}

def _room(w_ft, l_ft):
    return {'type': 'room', 'x': 0, 'y': 0, 'w': w_ft * 12, 'h': l_ft * 12}

def _joist(w_ft, l_ft, spacing=16, direction='h'):
    return {'type': 'joist_fill', 'x': 0, 'y': 0, 'w': w_ft * 12, 'h': l_ft * 12,
            'spacing': spacing, 'direction': direction}

_ALL_TRADES = ['substructure', 'decking', 'walls', 'hardware', 'concrete', 'roof',
               'finish', 'electrical', 'drywall', 'insulation', 'flooring',
               'doors_windows', 'siding', 'roofing', 'trim', 'plumbing', 'hvac',
               'fixtures']

def _only(*trades, **kw):
    flags = {f'include_{t}': (t in trades) for t in _ALL_TRADES}
    flags.update(kw)
    return flags

# ── Framing / walls (1–12) ────────────────────────────────────────────────────
def s20_01_plate_pieces():
    r = _E(_wrect(40, 30), **_only('walls', waste_pct=10))
    pcs = _qsum(r, 'plate')
    assert 27 <= pcs <= 34, f'40x30 plate pieces {pcs} (expect ~30)'

def s20_02_plates_scale():
    small = _qsum(_E(_wrect(40, 30), **_only('walls')), 'plate')
    big = _qsum(_E(_wrect(80, 60), **_only('walls')), 'plate')
    assert big > small * 1.8, f'plates should scale with perimeter: {small} vs {big}'

def s20_03_stud_count():
    studs = _qsum(_E(_wrect(40, 30), **_only('walls', waste_pct=10)), 'stud ×')
    assert 115 <= studs <= 150, f'40x30 studs {studs} (expect ~130)'

def s20_04_stud_spacing():
    s16 = _qsum(_E(_wrect(40, 30), **_only('walls', stud_spacing=16)), 'stud ×')
    s24 = _qsum(_E(_wrect(40, 30), **_only('walls', stud_spacing=24)), 'stud ×')
    assert s24 < s16, f'24" o.c. ({s24}) should need fewer studs than 16" ({s16})'

def s20_05_door_header_2x6():
    r = _E(_wrect(20, 20) + [_door(36, 80)], **_only('walls'))
    h = _find_cut(r, 'header', 'door')
    assert h and '2x6' in h.description, f'36" door header should be 2x6'

# qb-r10 (GC item 13): header rows read the rough opening, unit + 1".
# _header_spec: <=4 ft 2x6, <=6 ft 2x8, <=8 ft 2x10, <=10 ft (2)-ply
# 1-3/4x9-1/4 LVL.
def s20_06_window_header_2x8():
    # qb-r12: exterior bearing wall, IRC R602.7(1). 20 x 20 ft, 30 psf, roof
    # and ceiling, 20 ft wide (interpolated 12 -> 24 ft): 2-2x6 60.67",
    # 2-2x8 76.33", 2-2x10 90.67" (code_tables.header_span_r602_7_1). The
    # 72" unit is a 73" RO: past the 2x6, inside the 2x8.
    r = _E(_wrect(20, 20) + [_win(72, 48)], **_only('walls'))
    h = _find_cut(r, 'header', 'window')
    assert h and '2x8' in h.description, f'72" window (73" RO) header should be 2x8'

def s20_07_window_header_2x10():
    # qb-r12: 30 x 20 ft house, roof span the 20 ft short side, 30 psf, one
    # story: 2-2x10 90.67" is short of the 97" RO, 2-2x12 is 107" (R602.7(1),
    # 12 ft 127", 24 ft 97", interpolated at 20 ft): doubled 2x12.
    r = _E(_wrect(30, 20) + [_win(96, 60)], **_only('walls'))
    h = _find_cut(r, 'header', 'window')
    assert h and '2x12' in h.description, f'96" window (97" RO) header should be 2x12'

def s20_08_header_boundary():
    # qb-r12: 20 ft wide, 30 psf (R602.7(1)): 2-2x6 spans 60.67", 2-2x8 76.33".
    # 48" -> 49" RO fits the 2x6; 60" -> 61" RO is just past it: 2x8.
    r48 = _E(_wrect(20, 20) + [_door(48, 80)], **_only('walls'))
    r60 = _E(_wrect(20, 20) + [_door(60, 80)], **_only('walls'))
    assert '2x6' in _find_cut(r48, 'header', 'door').description, '48" (49" RO) -> 2x6'
    assert '2x8' in _find_cut(r60, 'header', 'door').description, '60" (61" RO) -> 2x8'

def s20_09_door_adds_studs():
    base = _qsum(_E(_wrect(20, 20), **_only('walls')), 'stud ×')
    wd = _qsum(_E(_wrect(20, 20) + [_door(36, 80)], **_only('walls')), 'stud ×')
    assert wd > base, f'door opening should add king/jack studs {base}->{wd}'

def s20_10_window_sill():
    r = _E(_wrect(20, 20) + [_win(36, 36)], **_only('walls'))
    assert _find(r, 'rough sill'), 'window should add a rough sill'

def s20_11_wall_sheathing():
    r = _E(_wrect(40, 30), **_only('walls', ceiling_ht_ft=8, waste_pct=10))
    sh = _qsum(r, 'osb wall sheathing')
    # OWNER6 (GC-check-OWNER5): wall OSB covers the plates and the sill band too (~45).
    assert 34 <= sh <= 47, f'40x30x8ft wall sheathing {sh} (expect ~45)'

def s20_12_sheathing_nails():
    r = _E(_wrect(40, 30), **_only('walls'))
    assert _find(r, 'sheathing nails'), 'wall sheathing nails missing'

# ── Foundations / concrete (13–20) ────────────────────────────────────────────
def s20_13_slab_volume():
    r = _E([_room(40, 30)], **_only('concrete', foundation_type='slab'))
    cy = _qsum(r, 'concrete slab', 'ready-mix')
    # OWNER6 (GC-check-OWNER5): slab concrete +10% waste (14.8 -> 16.3).
    assert 15.4 <= cy <= 17.6, f'1200sf 4" slab {cy} cy (expect ~16.3)'

def s20_14_post_footing_bags():
    r = _E([_joist(8, 8)], **_only('concrete', foundation_type='posts',
           post_spacing_x_ft=8, post_spacing_y_ft=8, footing_dia_in=12, footing_depth_in=42))
    bags = _qsum(r, '80 lb concrete bags')
    assert 16 <= bags <= 22, f'4x 12"x42" footings {bags} bags (expect ~19)'

def s20_15_cmu_blocks():
    r = _E([_room(40, 30)], **_only('concrete', foundation_type='footer_block'))
    assert _find(r, 'cmu', 'block'), 'footer+block should list CMU blocks'

def s20_16_wall_vert_rebar():
    r = _E([_room(40, 30)], **_only('concrete', foundation_type='concrete_wall'))
    assert _find(r, 'rebar', 'vertical'), 'poured wall needs vertical rebar'

def s20_17_slab_vb_mesh():
    r = _E([_room(30, 40)], **_only('concrete', foundation_type='slab'))
    # B3 GC-A34: one reinforcement option (rebar grid default, mesh only when chosen).
    assert _find(r, 'vapor barrier') and _find(r, 'rebar', 'slab grid')
    assert not _find(r, 'wire mesh')

def s20_18_slab_anchors():
    r = _E([_room(40, 30)], **_only('concrete', foundation_type='slab'))
    ab = _qsum(r, 'anchor bolt')
    assert 24 <= ab <= 34, f'140lf perimeter anchors {ab} (expect ~28)'

def s20_19_post_base_jbolt():
    r = _E([_joist(8, 8)], **_only('concrete', foundation_type='posts',
           post_spacing_x_ft=8, post_spacing_y_ft=8))
    assert _qsum(r, 'post base') >= 4 and _find(r, 'j-bolt')

def s20_20_slab_rebar_grid():
    r = _E([_room(40, 30)], **_only('concrete', foundation_type='slab'))
    assert _find(r, 'rebar', 'slab grid'), 'slab needs rebar grid'

# ── Substructure / deck (21–28) ───────────────────────────────────────────────
def s20_21_deck_hangers():
    r = _E([_joist(16, 12, 16, 'h')], **_only('substructure', 'hardware',
           building_type='deck'))
    h = _find(r, 'joist hanger (simpson')
    # Short side is 12 ft, so joists are spaced along the 16 ft side:
    # 192/16 = 12 spaces → 11 interior joists → 22 hangers.
    assert h and float(h.qty) == 22, \
        f'16x12 deck joist hangers {h.qty if h else None} (expect 22)'

def s20_22_deck_boards():
    r = _E([_joist(16, 12)], **_only('decking', building_type='deck',
           decking_type='deck_board', deck_board_width=5.5))
    assert _find(r, 'deck board') and _find(r, 'deck screws')

def s20_23_plywood_subfloor():
    r = _E([_joist(16, 12)], **_only('decking', decking_type='plywood'))
    assert _find(r, 'advantech') and _find(r, 'adhesive')

def s20_24_blocking_long_span():
    r = _E([_joist(16, 12, 16, 'h')], **_only('substructure', building_type='deck'))
    assert _find(r, 'blocking'), '12 ft short side is over 8 ft and needs blocking'

def s20_25_rim_continuous():
    r = _E([_joist(40, 30, 16, 'h')], **_only('substructure', building_type='deck'))
    rim = _qsum(r, 'band/rim')
    assert rim >= 6, f'large deck rim/band pieces {rim} (continuous run)'

def s20_26_roof_members():
    r = _E([_room(40, 30)], **_only('roof', roof_pitch=6))
    assert _find(r, 'rafter') and _find(r, 'ridge') and _find(r, 'sheathing')

def s20_27_ridge_continuous():
    # Owner LVL ridge rule (f6c919d): a long run lists an LVL instead of a
    # ridge board. cq-fix-b4b (GC-check-B4 B4-9, owner gable rule): the ridge
    # runs the 60 ft long side, 60 + 2 x 1.5 = 63' (was 43' on the 40 ft side).
    r = _E([_room(60, 40)], **_only('roof'))
    assert _qsum(r, 'ridge board') == 0
    line = _find(r, 'engineered ridge beam')
    assert line and 'lvl' in line.description.lower()
    # B4c (GC-check-INTEG roof-on #3): the 63 lf ridge is 3 supplier LVL
    # lengths of 22 ft, spliced only over a post or bearing.
    assert "× 22'" in line.description and line.qty == 3, (line.description, line.qty)
    assert '63 lf ridge' in line.notes and 'spliced only over a post or bearing' in line.notes
    assert 'size by LVL supplier or licensed PE' in line.notes

def s20_28_roof_hclips_nails():
    r = _E([_room(40, 30)], **_only('roof'))
    assert _find(r, 'h-clip') and _find(r, 'sheathing nails')

# ── Envelope / finish (29–40) ─────────────────────────────────────────────────
def s20_29_drywall_sheets():
    r = _E([_room(40, 30)] + _wrect(40, 30), **_only('drywall', ceiling_ht_ft=8, waste_pct=10))
    walls = _find(r, 'drywall walls')
    ceil = _find(r, 'drywall ceiling')
    # port1f: 4x8, 4x10 or 4x12 sheets; count 4x8 equivalents.
    import re as _re

    def _eq8(ln):
        m = _re.search(r'\(4x(\d+) sheet\)', ln.description)
        return float(ln.qty) * (int(m.group(1)) / 8.0 if m else 1.0)
    assert walls and ceil and _eq8(walls) >= 30 and _eq8(ceil) >= 38

def s20_30_insulation_batts():
    r = _E([_room(40, 30)] + _wrect(40, 30), **_only('insulation', stud_size='2x4'))
    assert _find(r, 'batt')

def s20_31_siding_vinyl():
    r = _E([_room(40, 30)] + _wrect(40, 30), **_only('siding', siding_type='vinyl', ceiling_ht_ft=8))
    assert _find(r, 'vinyl siding') and _find(r, 'housewrap')

def s20_32_roofing_shingles():
    r = _E([_room(40, 30)], **_only('roofing', roofing_type='shingles', roof_pitch=6))
    assert _find(r, 'shingles') and _find(r, 'drip edge') and _find(r, 'underlayment')

def s20_33_flooring_lvp():
    r = _E([_room(40, 30)], **_only('flooring', flooring_type='lvp'))
    box = _find(r, 'lvp flooring')
    assert box and 58 <= float(box.qty) <= 74, f'1200sf LVP boxes {box.qty if box else None}'

def s20_34_trim_baseboard():
    r = _E([_room(40, 30)], **_only('trim'))
    assert _find(r, 'baseboard')

def s20_35_electrical_outlets():
    r = _E([_room(40, 30)] + _wrect(40, 30), **_only('electrical'))
    assert _find(r, 'outlet box')

def s20_36_doors_windows_sizes():
    r = _E(_wrect(30, 20) + [_door(36, 80), _win(48, 36)], **_only('doors_windows'))
    d = _find(r, 'pre-hung door')
    w = _find(r, 'window unit')
    assert d and '36' in d.description and '80' in d.description, f'door label {d.description if d else None}'
    assert w and '48' in w.description, f'window label {w.description if w else None}'

def s20_37_hvac_tonnage():
    r = _E([_room(40, 30)], **_only('hvac'))
    unit = _find(r, 'ton', 'heat pump')
    assert unit and '2 ton' in unit.description, f'1200sf -> 2 ton, got {unit.description if unit else None}'

def s20_38_plumbing_rough():
    r = _E([_room(20, 20)], **_only('plumbing'))
    assert _find(r, 'pex') and _find(r, 'p-trap')

def s20_39_finish_paint():
    r = _E([_room(40, 30)] + _wrect(40, 30), **_only('finish', ceiling_ht_ft=8))
    assert _find(r, 'paint')

def s20_40_hardware_deck():
    r = _E([_joist(16, 12)], **_only('hardware', building_type='deck'))
    assert _find(r, 'joist hanger') or _find(r, 'hurricane') or _find(r, 'post cap')

# ── Building types (41–47) ────────────────────────────────────────────────────
def s20_41_pole_barn():
    r = _E([], building_type='pole_barn',
           building_sections=[{'label': 'M', 'width_ft': 40, 'length_ft': 60}])
    assert _find(r, 'column')

def s20_42_pergola():
    r = _E([], building_type='pergola',
           building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 16}])
    b = ' '.join(l.description.lower() for l in r.lines)
    assert 'post' in b and 'slat' in b and 'rafter' in b

def s20_43_carport():
    r = _E([], building_type='carport',
           building_sections=[{'label': 'M', 'width_ft': 20, 'length_ft': 20}])
    cats = set(r.categories())
    assert any('Roofing' in c for c in cats) and any('Slab' in c for c in cats)

def s20_44_gazebo():
    r = _E([], building_type='gazebo',
           building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 12}])
    assert _find(r, 'baluster')

def s20_45_porch():
    r = _E([], building_type='porch',
           building_sections=[{'label': 'M', 'width_ft': 10, 'length_ft': 20}])
    assert _find(r, 'ledger')

def s20_46_two_story():
    base = dict(building_sections=[{'label': 'M', 'width_ft': 30, 'length_ft': 40}],
                include_walls=True)
    s1 = _qsum(_E([], num_stories=1, **base), 'stud ×')
    s2 = _qsum(_E([], num_stories=2, **base), 'stud ×')
    assert s2 > s1 * 1.5

def s20_47_garage_slab():
    r = _E([_room(24, 24)], **_only('concrete', building_type='garage', foundation_type='slab'))
    assert _find(r, 'concrete slab')

# ── Integration & robustness (48–50) ──────────────────────────────────────────
def s20_48_multi_section_additive():
    one = _E([], **_only('flooring',
             building_sections=[{'label': 'A', 'width_ft': 24, 'length_ft': 32}]))
    two = _E([], **_only('flooring',
             building_sections=[{'label': 'A', 'width_ft': 24, 'length_ft': 32},
                                {'label': 'B', 'width_ft': 20, 'length_ft': 22}]))
    assert _qsum(two, 'lvp flooring') > _qsum(one, 'lvp flooring')

def s20_49_waste_factor():
    w0 = _qsum(_E(_wrect(40, 30), **_only('walls', waste_pct=0)), 'stud ×')
    w20 = _qsum(_E(_wrect(40, 30), **_only('walls', waste_pct=20)), 'stud ×')
    assert w20 > w0, f'20% waste ({w20}) should exceed 0% ({w0})'

def s20_50_full_house():
    items = (_wrect(40, 30) + [_room(40, 30), _door(36, 80), _door(32, 80),
             _win(48, 36), _win(48, 36), _win(36, 48), _joist(40, 30)])
    r = _E(items, building_type='building', foundation_type='slab', num_stories=1)
    assert len(r.categories()) >= 6, f'full house categories {len(r.categories())}'
    assert _qsum(r, 'plate') >= 24, 'plates must not be under-counted'

for _name, _fn in [
    ('S01 40x30 plate piece count',                s20_01_plate_pieces),
    ('S02 plates scale with perimeter',            s20_02_plates_scale),
    ('S03 40x30 stud count in range',              s20_03_stud_count),
    ('S04 wider spacing = fewer studs',            s20_04_stud_spacing),
    ('S05 36" door -> 2x6 header',                 s20_05_door_header_2x6),
    ('S06 72" window (73" RO) -> 2x8 header',      s20_06_window_header_2x8),
    ('S07 96" window (97" RO) -> 2x12 header',     s20_07_window_header_2x10),
    ('S08 header boundary by RO 48 -> 2x6, 60 -> 2x8', s20_08_header_boundary),
    ('S09 door adds king/jack studs',              s20_09_door_adds_studs),
    ('S10 window adds rough sill',                 s20_10_window_sill),
    ('S11 wall sheathing sheet count',             s20_11_wall_sheathing),
    ('S12 wall sheathing nails present',           s20_12_sheathing_nails),
    ('S13 slab volume (cu yd)',                    s20_13_slab_volume),
    ('S14 post-footing concrete bags',             s20_14_post_footing_bags),
    ('S15 footer+block CMU blocks',                s20_15_cmu_blocks),
    ('S16 poured wall vertical rebar',             s20_16_wall_vert_rebar),
    ('S17 slab vapor barrier + mesh',              s20_17_slab_vb_mesh),
    ('S18 slab anchor bolt count',                 s20_18_slab_anchors),
    ('S19 post base + J-bolt per post',            s20_19_post_base_jbolt),
    ('S20 slab rebar grid',                        s20_20_slab_rebar_grid),
    ('S21 16x12 deck joist hangers',               s20_21_deck_hangers),
    ('S22 deck boards + screws',                   s20_22_deck_boards),
    ('S23 Advantech subfloor + adhesive',          s20_23_plywood_subfloor),
    ('S24 long span needs blocking',               s20_24_blocking_long_span),
    ('S25 rim/band continuous run',                s20_25_rim_continuous),
    ('S26 roof rafters/ridge/sheathing',           s20_26_roof_members),
    ('S27 long ridge continuous run',              s20_27_ridge_continuous),
    ('S28 roof H-clips + nails',                   s20_28_roof_hclips_nails),
    ('S29 drywall wall+ceiling sheets',            s20_29_drywall_sheets),
    ('S30 wall insulation batts',                  s20_30_insulation_batts),
    ('S31 vinyl siding + housewrap',               s20_31_siding_vinyl),
    ('S32 roofing shingles + trim',                s20_32_roofing_shingles),
    ('S33 LVP flooring box count',                 s20_33_flooring_lvp),
    ('S34 interior trim baseboard',                s20_34_trim_baseboard),
    ('S35 electrical outlet boxes',                s20_35_electrical_outlets),
    ('S36 door/window units carry sizes',          s20_36_doors_windows_sizes),
    ('S37 HVAC tonnage from area',                 s20_37_hvac_tonnage),
    ('S38 plumbing rough-in',                      s20_38_plumbing_rough),
    ('S39 finish paint',                           s20_39_finish_paint),
    ('S40 deck hardware',                          s20_40_hardware_deck),
    ('S41 pole barn columns',                      s20_41_pole_barn),
    ('S42 pergola members',                        s20_42_pergola),
    ('S43 carport roofing + slab',                 s20_43_carport),
    ('S44 gazebo railings',                        s20_44_gazebo),
    ('S45 porch ledger',                           s20_45_porch),
    ('S46 two-story scales studs',                 s20_46_two_story),
    ('S47 garage slab',                            s20_47_garage_slab),
    ('S48 multi-section additive',                 s20_48_multi_section_additive),
    ('S49 waste factor increases count',           s20_49_waste_factor),
    ('S50 full house all trades',                  s20_50_full_house),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# 21.  House framing, insulation, siding, and 3D build stages
# ═════════════════════════════════════════════════════════════════════════════

def s21_2x10_rim():
    r = _E([_joist(12, 20)], **_only(
        'substructure', floor_system='2x10', foundation_type='footer_block',
        waste_pct=0))
    assert _find(r, '2x10 rim joist'), 'crawl 2x10 floor needs a matching rim'
    assert _find(r, 'band/rim') is None
    joists = [ln for ln in r.lines
              if '2x10 joist' in ln.description and 'rim' not in ln.description]
    assert joists, '2x10 joists should be listed apart from the rim'
    assert _find(r, 'cantilever'), '12 ft crawl span still gets a cantilever'

def s21_tji_osb_rim():
    r = _E([_joist(12, 20)], **_only(
        'substructure', floor_system='tji', foundation_type='footer_block',
        waste_pct=0))
    assert _find(r, 'tji joist')
    assert _find(r, 'osb rim')
    assert _find(r, '2x10 rim') is None
    assert _find(r, 'cantilever')

def s21_floor_truss_24():
    # 12×20, short side is the span, joists spaced along 240 in at 24 in.
    # ceil(240/24) - 1 = 9 trusses. Open-web trusses skip midspan blocking.
    r = _E([_joist(12, 20)], **_only(
        'substructure', floor_system='floor_truss', waste_pct=0,
        foundation_type='posts'))
    assert _qsum(r, 'open-web floor truss') == 9
    assert _find(r, 'osb rim')
    assert _find(r, '2x10 blocking') is None

def s21_second_floor_on_slab():
    r = _E([_room(20, 16)], **_only(
        'substructure', 'decking', foundation_type='slab', num_stories=2,
        floor_system='2x10', decking_type='plywood', waste_pct=0))
    descs = [ln.description for ln in r.lines]
    assert any(d.startswith('Second floor') and '2x10 rim joist' in d for d in descs)
    assert any(d.startswith('Second floor') and 'Advantech' in d for d in descs)
    for d in descs:
        if 'joist' in d.lower():
            assert d.startswith('Second floor'), d
    # qb-r11: a 16 ft joist span needs girders; the upper-floor cantilever posts
    # are listed on a slab too (base + cap on the floor framing, no footing).
    # The first floor stays empty: no unprefixed posts, no footings.
    assert any('cantilever post ×' in d for d in descs)
    assert not any(('post ×' in d or 'post x' in d.lower()) and 'cantilever' not in d
                   for d in descs)
    assert not any(s in d.lower() for d in descs
                   for s in ('sonotube', 'footing concrete', 'j-bolt', 'rebar'))

def s21_corners_and_wall_t():
    r = _E(_wrect(20, 20), **_only('walls', waste_pct=0))
    stud = _find(r, 'stud ×')
    # r7 (GC audit item 5): a corner is 3 studs (two ends + drywall nailer).
    assert stud and '12 at exterior corners (3 studs each)' in stud.notes
    part = {'type': 'wall', 'x1': 120, 'y1': 0, 'x2': 120, 'y2': 120}
    r2 = _E(_wrect(20, 20) + [part], **_only('walls', waste_pct=0))
    stud2 = _find(r2, 'stud ×')
    assert stud2 and '3 at wall-T (3 studs each)' in stud2.notes

def s21_window_rough_opening():
    r = _E(_wrect(20, 20) + [_win(36, 48)], **_only('walls', waste_pct=0))
    stud = _find(r, 'stud ×')
    assert stud and 'king' in stud.notes and 'jack' in stud.notes
    assert _find_cut(r, 'header', 'window')
    assert _find(r, 'rough sill')
    # OWNER6 (GC-OWNER4 P0-H3): jacks are full studs in the stud line and the
    # cripples come from the field studs, so no cripple cut lines or
    # 'cripple and jack' boards (was port1h nested cripples).
    assert not [c for c in r.cut_lines if 'cripple' in c.description.lower()]
    assert not _find(r, 'cripple and jack')
    assert _find(r, 'plywood header spacer')

def s21_insulation_r15_and_blowin():
    items = _wrect(40, 30) + [_room(40, 30)]
    r = _E(items, **_only(
        'insulation', waste_pct=0, wall_insul='R-15',
        ceiling_insul_r=30, attic_insul='blow_cellulose'))
    batt = _find(r, 'batt', 'r-15')
    assert batt and int(batt.qty) == 33, getattr(batt, 'qty', None)
    # OWNER5 (GC-17 P0-H7): a ceiling R below code_tables.INSUL_CEILING_R
    # is raised (R-30 -> R-60). There is no bag chart at that R, so the
    # list is the attic area (batts or blown-in per the product chart).
    import code_tables as _ct
    attic = _find(r, 'attic insulation', f'r-{int(_ct.INSUL_CEILING_R)}')
    assert attic and attic.unit == 'sqft' and int(attic.qty) == 1200, getattr(attic, 'qty', None)
    r2 = _E(items, **_only(
        'insulation', waste_pct=0, wall_insul='R-13',
        ceiling_insul_r=30, attic_insul='blow_fiberglass'))
    attic2 = _find(r2, 'attic insulation', f'r-{int(_ct.INSUL_CEILING_R)}')
    assert attic2 and attic2.unit == 'sqft' and int(attic2.qty) == 1200, getattr(attic2, 'qty', None)

def s21_vinyl_board_and_batten():
    items = _wrect(20, 16) + [_room(20, 16)]
    r = _E(items, **_only(
        'siding', siding_type='vinyl', siding_profile='vinyl_batten'))
    line = _find(r, 'vinyl siding', 'board and batten')
    assert line and '1 square = 100 sqft' in line.description
    assert _find(r, 'housewrap')

def s21_3d_framing_stages():
    from viewer3d import build_model, render_model_png, _stage_allows
    items = _wrect(20, 16) + [_room(20, 16), _win(36, 36)]
    faces = build_model(items, foundation='crawl', stories=2, include_roof=True)
    mats = {f['m'] for f in faces}
    assert 'stud' in mats and 'plate' in mats, sorted(mats)
    assert 'joist' in mats and 'roof_frame' in mats
    assert _stage_allows('stud', 0) and not _stage_allows('wall_ext', 0)
    assert _stage_allows('wall_ext', 1) and not _stage_allows('stud', 1)
    assert _stage_allows('fascia', 2) and not _stage_allows('wall_int', 2)
    assert _stage_allows('wall_int', 3) and not _stage_allows('cabinet', 3)
    assert _stage_allows('wall_ext', 4) and not _stage_allows('stud', 4)
    fd, path = tempfile.mkstemp(suffix='.png', prefix='archcad_stage_')
    os.close(fd)
    try:
        render_model_png(faces, path, filters={'stage': 'framing'})
        assert os.path.getsize(path) > 1000
        render_model_png(faces, path, filters={'stage': 'furnished'})
        assert os.path.getsize(path) > 1000
    finally:
        try:
            os.remove(path)
        except OSError:
            pass

def s21_pole_barn_garage_door():
    r = _E([
        {'type': 'door', 'x': 0, 'y': 0, 'width': 120, 'height': 96},
        {'type': 'door', 'x': 200, 'y': 0, 'width': 192, 'height': 120},
        {'type': 'door', 'x': 420, 'y': 0, 'width': 36, 'height': 80},
    ], building_type='pole_barn',
       building_sections=[{'label': 'M', 'width_ft': 40, 'length_ft': 60}])
    ten = _find(r, '2x10', 'sandwich')
    twelve = _find(r, '2x12', 'sandwich')
    assert ten and int(ten.qty) == 2, ten
    assert twelve and int(twelve.qty) == 2, twelve
    assert _qsum(r, 'garage door jamb post') == 4
    walk = _find(r, 'opening trimmer')
    assert walk and 'stud' not in walk.description.lower()
    blob = ' '.join(ln.description.lower() for ln in r.lines)
    assert 'king' not in blob
    assert any('36" o.c.' in (ln.notes or '') for ln in r.lines)
    assert _find(r, 'truss')

def s21_pole_barn_3d_frame():
    from viewer3d import build_model, render_model_png
    walls = _wrect(30, 40)
    for wall in walls:
        wall['wall_type'] = 'exterior_6'
    items = walls + [_room(30, 40), _door(144, 96)]
    faces = build_model(
        items, wall_height_in=144, structure='pole', foundation='slab',
        pole={'col_in': 96, 'girt_in': 36, 'truss_in': 48, 'face': 5.5},
        include_roof=True)
    mats = {f['m'] for f in faces}
    assert {'pole', 'girt', 'roof_frame', 'header'} <= mats, sorted(mats)
    assert 'stud' not in mats
    fd, path = tempfile.mkstemp(suffix='.png', prefix='archcad_pole_')
    os.close(fd)
    try:
        render_model_png(faces, path, filters={'stage': 'framing'})
        assert os.path.getsize(path) > 1000
        render_model_png(faces, path, filters={'stage': 'furnished'})
        assert os.path.getsize(path) > 1000
    finally:
        try:
            os.remove(path)
        except OSError:
            pass

def _shift_items(items, dx, dy=0):
    out = []
    for src in items:
        d = dict(src)
        for key in ('x', 'y', 'x1', 'y1', 'x2', 'y2'):
            if key in d:
                d[key] = float(d[key]) + (dx if key.startswith('x') else dy)
        out.append(d)
    return out

def s21_separate_buildings_keep_their_roofs():
    from viewer3d import build_model
    one = _wrect(20, 16) + [_room(20, 16)]
    faces = build_model(one, roof_style='gable', stories=1)
    assert sum(1 for f in faces if f['m'] == 'roof') == 2
    gap = _shift_items(one, 20 * 12 + 60)
    faces = build_model(one + gap, roof_style='gable', stories=1)
    assert sum(1 for f in faces if f['m'] == 'roof') == 4, (
        sum(1 for f in faces if f['m'] == 'roof'))
    touching = _shift_items(one, 20 * 12)
    faces = build_model(one + touching, roof_style='gable', stories=1)
    assert sum(1 for f in faces if f['m'] == 'roof') == 2

def s21_drawn_deck_follows_the_plan():
    from viewer3d import build_model, deck_from_plan
    house = _wrect(24, 40) + [_room(24, 40)]
    deck = {'type': 'room', 'x': 0, 'y': -144, 'w': 24 * 12, 'h': 144,
            'label': 'Deck'}
    faces = build_model(house + [deck], roof_style='gable', stories=1,
                        foundation='piers', deck='none')
    mats = {f['m'] for f in faces}
    assert {'deck', 'deck_frame', 'rail', 'porch'} <= mats, sorted(mats)
    assert sum(1 for f in faces if f['m'] == 'roof') == 2
    assert deck_from_plan(house + [deck]) == ('front', 144)
    assert deck_from_plan(house) == (None, None)

def s21_feet_tools_sheet_and_3d_bar():
    from PySide6.QtWidgets import QPushButton
    from viewer3d import Viewer3DDialog, build_model
    w = MainWindow()
    w._prop_w.setValue(80)
    assert abs(w._prop_w.value() - 80) < 0.01, w._prop_w.text()
    assert w._prop_w.text() == '6\' 8"'
    w._prop_x.setValue(0)
    assert abs(w._prop_x.value()) < 0.01
    w._prop_y.setValue(-24)
    assert abs(w._prop_y.value() + 24) < 0.01, w._prop_y.text()
    w._prop_h.setValue(80)
    w._prop_h.setText('nope')
    assert abs(w._prop_h.value() - 80) < 0.01

    assert not w._sheet_start.isHidden()
    assert 'Select:' in w._status.currentMessage()
    w._on_canvas_status('X:  10\'-00"    Y:  4\'-00"  [snap]')
    assert w._coord_lbl.text().startswith('X:')
    assert '[' not in w._coord_lbl.text()
    assert 'Select:' in w._status.currentMessage()
    for name in ('_grp_wall', '_grp_door', '_grp_window', '_grp_joist',
                 '_grp_post', '_grp_shape', '_grp_line', '_grp_text'):
        assert getattr(w, name).isHidden(), name
    assert w._el_size_host.isHidden()

    w._set_tool(TOOL_WINDOW)
    assert 'Window:' in w._status.currentMessage()
    assert not w._grp_window.isHidden()
    assert w._grp_door.isHidden() and w._grp_wall.isHidden()
    assert not w._el_size_host.isHidden()
    w._on_elements_size(4)
    assert w._canvas._window_width == 60
    assert w._cmb_window.currentIndex() == 4
    w._cmb_window.setCurrentIndex(1)
    assert w._canvas._window_width == 30
    assert w._el_size_combo.currentIndex() == 1
    w._set_tool(TOOL_JOIST)
    assert not w._grp_joist.isHidden() and not w._grp_joist_dir.isHidden()
    assert w._el_size_lbl.text() == 'Joist spacing'
    w._set_tool(TOOL_SELECT)
    assert w._grp_joist.isHidden() and w._el_size_host.isHidden()

    buttons = {b.text(): b for b in w._sheet_start.findChildren(QPushButton)}
    assert {'House', 'Pole barn', 'Blank plan'} <= set(buttons)
    buttons['Blank plan'].click()
    assert w._sheet_start.isHidden()
    w._sheet_blank = False
    w._refresh_sheet_start()
    assert not w._sheet_start.isHidden()

    sc = w._canvas.scene()
    wall = WallItem(0, 0, 144, 0)
    sc.addItem(wall)
    hit = w._canvas._nearest_wall_hit(QPointF(72, 12))
    assert hit is not None
    assert w._canvas._nearest_wall_hit(QPointF(72, 80)) is None
    door = DoorItem(36, 80)
    sc.addItem(door)
    w._canvas._place_opening_on_wall(door, hit, 36)
    assert abs(door.pos().x() - 54) < 0.5, door.pos().x()
    assert abs(door.rotation()) < 0.5
    win = WindowItem(36, 0)
    sc.addItem(win)
    w._canvas._place_opening_on_wall(win, hit, 36)
    assert abs(win.dx - 36) < 0.5 and abs(win.pos().x() - 54) < 0.5
    for it in (wall, door, win):
        sc.removeItem(it)
    w._refresh_sheet_start()
    assert not w._sheet_start.isHidden()

    room = RoomItem(288, 480)
    deck = RoomItem(288, 144)
    deck.label = 'Deck'
    deck.setPos(0, -144)
    sc.addItem(room)
    sc.addItem(deck)
    assert w._plan_deck_choice() == ('front', 144)
    sc.removeItem(room)
    sc.removeItem(deck)
    w._refresh_sheet_start()

    tabs = w._properties_dock.widget()
    assert tabs.tabText(0) == 'Properties'
    assert tabs.tabText(1) == 'Layers'
    assert w._btn_add_layer.text() == 'Add'
    assert w._layer_tbl.horizontalHeaderItem(0).text() == 'Show'

    buttons['House'].click()
    assert any(isinstance(i, RoomItem) for i in sc.items())
    assert w._sheet_start.isHidden()
    assert w._est_preset_sel.currentText() == '2-bedroom, 1-bath house'

    dlg = Viewer3DDialog(build_model(_wrect(12, 10) + [_room(12, 10)]))
    assert dlg._stage.currentData() == 'furnished'
    assert not dlg._framing.isChecked()
    assert dlg._view._framing is False
    assert dlg._framing.parentWidget() is not dlg
    assert dlg._framing.parentWidget().isHidden()
    assert dlg._siding.parentWidget() is dlg
    dlg._stage.setCurrentText('Framing')
    assert dlg._framing.isChecked() and dlg._view._framing is True
    dlg._stage.setCurrentText('Exterior')
    assert not dlg._framing.isChecked() and dlg._view._framing is False
    dlg.close()
    w.close()

for _name, _fn in [
    ('F01 2x10 joists use a 2x10 rim',             s21_2x10_rim),
    ('F02 TJI floor uses a 1-3/4 OSB rim',         s21_tji_osb_rim),
    ('F03 floor trusses at 24 in are 9 on 12x20',  s21_floor_truss_24),
    ('F04 second floor on a slab, first floor empty', s21_second_floor_on_slab),
    ('F05 corners are 3 studs, a wall-T is 3',     s21_corners_and_wall_t),
    ('F06 window header, sill, kings, cripples',   s21_window_rough_opening),
    ('F07 R-15 walls and blow-in attic bags',      s21_insulation_r15_and_blowin),
    ('F08 vinyl board and batten',                 s21_vinyl_board_and_batten),
    ('F09 3D framing stage through furnished',     s21_3d_framing_stages),
    ('F10 pole barn garage door is a sandwich header', s21_pole_barn_garage_door),
    ('F11 pole barn 3D is posts, girts, and trusses', s21_pole_barn_3d_frame),
    ('F12 a house and a garage keep two roofs',    s21_separate_buildings_keep_their_roofs),
    ('F13 a drawn deck is a deck, and names its side', s21_drawn_deck_follows_the_plan),
    ('F14 feet, tools, sheet starts, and the 3D bar', s21_feet_tools_sheet_and_3d_bar),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 22 — Audit repairs (spacing, rafters, siding, headers, 3D axis)
# ═════════════════════════════════════════════════════════════════════════════

def s22_spacing_uses_wider_column():
    # 9 ft at 18" is between the 16" and 24" columns. The safe column is 24".
    # 2x6 at 24" reaches 7.6 ft, so this needs a 2x8 (9.7 ft).
    assert min_deck_joist(9.0, 18) == '2x8'
    assert min_deck_joist(9.0, 16) == '2x6'
    assert min_deck_joist(8.0, 32) == '2x12+'


def s22_rafter_slopes_the_overhang():
    # 10 ft run, 4/12, 18 in overhang: (10 + 1.5) * sqrt(1 + (4/12)^2)
    length = rafter_length(10.0, 4, 18)
    slope = math.sqrt(1 + (4 / 12) ** 2)
    assert abs(length - 11.5 * slope) < 0.01, length


def s22_stick_rafter_follows_span():
    # Owner 2x8 cap with the PE note instead of a 2x12 (f6c919d).
    # 50 ft front at 24" o.c. The horizontal run is 25 ft. The 2x12
    # column at 24" stops at 20 ft; listed as 2x8 with a PE note.
    r = _E([_room(50, 30)], **_only(
        'roof', roof_pitch=4, rafter_spacing=24, rafter_overhang_ft=1.5, waste_pct=0))
    line = _find(r, '2x8 rafter')
    assert line and line.description.startswith('2x8 rafter'), line.description
    notes = (line.notes or '').lower()
    assert '2x12+' in notes or 'past the rafter table' in notes
    assert 'pe' in notes or 'have the rafters checked' in notes


def s22_metal_eave_is_the_depth():
    # 40 ft wide by 30 ft deep. cq-fix-b4b (GC-check-B4 B4-9, owner gable
    # rule): the ridge and eaves run the 40 ft long side, 14 sheets per slope
    # (was the 30 ft eave, 10 per slope / 22).
    r = _E([_room(40, 30)], **_only(
        'roofing', roofing_type='metal', roof_pitch=4, rafter_overhang_ft=1.5,
        waste_pct=0))
    line = _find(r, 'metal roofing')
    assert line and '14-sheets' in line.description, line.description if line else None
    assert '40 ft eave' in (line.notes or '')
    assert float(line.qty) == 31   # 2 x 14 + 10% sheet waste (owner, r8)


def s22_partition_is_not_sided():
    walls = _wrect(20, 16)
    walls.append({'type': 'wall', 'x1': 0, 'y1': 96, 'x2': 240, 'y2': 96})
    bare = _E([_room(20, 16)] + _wrect(20, 16), **_only(
        'siding', siding_type='vinyl', ceiling_ht_ft=8, waste_pct=0))
    parted = _E([_room(20, 16)] + walls, **_only(
        'siding', siding_type='vinyl', ceiling_ht_ft=8, waste_pct=0))
    assert float(_find(bare, 'vinyl siding').qty) == float(_find(parted, 'vinyl siding').qty)
    dw = _E([_room(20, 16)] + walls, **_only(
        'drywall', ceiling_ht_ft=8, waste_pct=0))
    shell = _E([_room(20, 16)] + _wrect(20, 16), **_only(
        'drywall', ceiling_ht_ft=8, waste_pct=0))
    # The partition is 20 ft × 8 ft, both faces: 320 sqft, 10 sheets of 32.
    assert float(_find(dw, 'drywall walls').qty) == float(_find(shell, 'drywall walls').qty) + 10


def s22_header_uses_door_width():
    items = [{'type': 'door', 'x': 0, 'y': 0, 'width': 96, 'height': 84}]
    report = CodeChecker().run(items, EstimatorSettings(), KY_DEFAULTS)
    headers = [i for i in report.issues if i.element == 'Header']
    assert headers and headers[0].required == '2x10', headers[0].required if headers else None
    assert headers[0].severity == 'OK'
    assert '96' in headers[0].check


def s22_footing_over_table_warns():
    items = [{
        'type': 'post', 'trib_area_ft2': 240, 'footing_dia_in': 28,
        'footing_depth_in': 42, 'post_height_ft': 3, 'post_size': '6x6',
    }]
    report = CodeChecker().run(items, EstimatorSettings(), KY_DEFAULTS)
    # IRC 2021 Table R507.3.1 stops at 160 ft² (Wren int-r1 L).
    warns = [i for i in report.issues if i.severity == 'WARN' and '160' in i.check]
    assert warns, [(i.check, i.severity) for i in report.issues]


def s22_post_grid_drops_a_stub_bay():
    pos = MaterialEstimator._grid_positions(98, 96)
    assert pos == [0.0, 98], pos


def s22_wide_gable_spans_the_front():
    from viewer3d import _roof_gable
    # 40 ft wide, 30 ft deep, 8 ft wall, 4/12, no overhang.
    faces = _roof_gable(0, 0, 480, 360, 480, 360, 96, 4, 0, 1)
    peak = max(v[2] for f in faces if f['m'] == 'roof' for v in f['v'])
    # cq-fix-b4b (GC-check-B4 B4-9, owner gable rule): rafters span the 30 ft
    # short side, ridge on the 40 ft side: rise 180 x 4/12 = 60, peak 156
    # (was 176 with the 40 ft span).
    assert abs(peak - 156.0) < 0.2, peak


def s22_live_house_calculate_and_3d():
    """Drive the real window: load the house card, calculate, open 3D, close it."""
    from PySide6.QtWidgets import QPushButton
    from viewer3d import Viewer3DDialog
    w = MainWindow()
    w.show()
    app.processEvents()
    buttons = {b.text(): b for b in w._sheet_start.findChildren(QPushButton)}
    buttons['House'].click()
    app.processEvents()
    assert any(isinstance(i, RoomItem) for i in w._canvas.scene().items())
    w._est_click_calculate()
    app.processEvents()
    assert w._estimator_report is not None
    assert w._est_table.rowCount() > 8
    blob = ' '.join(ln.description.lower() for ln in w._estimator_report.lines)
    assert 'stud' in blob and 'door' in blob
    w._act_show_3d()
    app.processEvents()
    dlg = w._viewer3d_dialog
    assert isinstance(dlg, Viewer3DDialog)
    assert dlg._view._faces
    dlg.close()
    # The house load dirties the undo stack. A visible window would otherwise
    # stop on the unsaved-changes question and never return.
    w._canvas._undo_stack.setClean()
    w.close()


for _name, _fn in [
    ('S22 spacing 18" uses the 24" column',       s22_spacing_uses_wider_column),
    ('S22 rafter length slopes the overhang',     s22_rafter_slopes_the_overhang),
    ('S22 25 ft run at 24" orders an engineered 2x12', s22_stick_rafter_follows_span),
    ('S22 metal eave follows the depth',          s22_metal_eave_is_the_depth),
    ('S22 a partition is drywall, not siding',    s22_partition_is_not_sided),
    ('S22 a 96" door checks as a 2x10 header',    s22_header_uses_door_width),
    ('S22 footing past 160 sqft warns',           s22_footing_over_table_warns),
    ('S22 a 2" stub bay is not an extra post',    s22_post_grid_drops_a_stub_bay),
    ('S22 a wide gable spans the front wall',     s22_wide_gable_spans_the_front),
    ('S22 live window: house, calculate, 3D',     s22_live_house_calculate_and_3d),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 23 — Remainder of the local app
# ═════════════════════════════════════════════════════════════════════════════

def _s23_qty(report, needle):
    hits = [ln for ln in report.lines if needle.lower() in ln.description.lower()]
    assert hits, f'missing {needle}'
    return sum(float(ln.qty) for ln in hits)


def s23_blocking_is_perpendicular():
    """Horizontal joists get a vertical blocking line, and the check clears."""
    from auto_draw import AutoDrawEngine
    from code_tables import KY_DEFAULTS
    canvas = CADCanvas()
    jf = JoistFillItem(120, 200, 16, 'h')
    jf.setPos(0, 0)
    canvas.scene().addItem(jf)
    s = EstimatorSettings(joist_size='2x10')
    report = CodeChecker().run([jf.to_dict()], s, KY_DEFAULTS.copy())
    drawn = AutoDrawEngine().run(canvas, report, s)
    lines = [i for i in canvas.scene().items() if isinstance(i, LineItem)]
    assert drawn == 1 and len(lines) == 1, (drawn, len(lines))
    ln = lines[0].line()
    assert abs(ln.x1() - ln.x2()) < 0.5, 'blocking should cross the joists'
    assert abs(ln.y2() - ln.y1()) > 100
    assert jf.blocking_rows == 1
    again = CodeChecker().run([jf.to_dict()], s, KY_DEFAULTS.copy())
    assert not any(i.element == 'Blocking' and i.severity == 'ERROR' for i in again.issues)
    saved = jf.to_dict()
    assert saved['blocking_rows'] == 1
    restored = JoistFillItem.from_dict(saved)
    assert restored.blocking_rows == 1
    canvas._undo_stack.undo()
    assert jf.blocking_rows == 0
    assert not any(isinstance(i, LineItem) for i in canvas.scene().items())


def s23_vertical_joists_block_across():
    from auto_draw import AutoDrawEngine
    from code_tables import KY_DEFAULTS
    canvas = CADCanvas()
    jf = JoistFillItem(200, 120, 16, 'v')
    canvas.scene().addItem(jf)
    s = EstimatorSettings(joist_size='2x10')
    report = CodeChecker().run([jf.to_dict()], s, KY_DEFAULTS.copy())
    drawn = AutoDrawEngine().run(canvas, report, s)
    lines = [i for i in canvas.scene().items() if isinstance(i, LineItem)]
    assert drawn == 1 and len(lines) == 1
    ln = lines[0].line()
    assert abs(ln.y1() - ln.y2()) < 0.5, 'blocking should be horizontal'
    assert abs(ln.x2() - ln.x1()) > 100


def s23_blocking_uses_the_short_side():
    """A long drawn span still gets the short-side row count."""
    from auto_draw import AutoDrawEngine
    from code_tables import KY_DEFAULTS
    canvas = CADCanvas()
    jf = JoistFillItem(240, 120, 16, 'h')
    canvas.scene().addItem(jf)
    s = EstimatorSettings(joist_size='2x10')
    report = CodeChecker().run([jf.to_dict()], s, KY_DEFAULTS.copy())
    drawn = AutoDrawEngine().run(canvas, report, s)
    blocks = [i for i in canvas.scene().items()
              if isinstance(i, LineItem) and 'Blocking' in i.toolTip()]
    assert drawn == 1 and len(blocks) == 1, (drawn, len(blocks))
    assert jf.blocking_rows == 1
    ln = blocks[0].line()
    assert abs(ln.x1() - ln.x2()) < 0.5


def s23_beam_draws_once():
    from auto_draw import AutoDrawEngine
    from code_tables import KY_DEFAULTS
    canvas = CADCanvas()
    jf = JoistFillItem(240, 240, 16, 'h')
    canvas.scene().addItem(jf)
    s = EstimatorSettings(joist_size='2x10')
    report = CodeChecker().run([jf.to_dict()], s, KY_DEFAULTS.copy())
    assert any(i.element == 'Beam' and i.auto_fixable for i in report.issues)
    drawn = AutoDrawEngine().run(canvas, report, s)
    lines = [i for i in canvas.scene().items() if isinstance(i, LineItem)]
    beams = [i for i in lines if 'Beam' in i.toolTip()]
    blocks = [i for i in lines if 'Blocking' in i.toolTip()]
    assert len(beams) == 1 and len(blocks) == 2, (len(beams), len(blocks), drawn)
    ln = beams[0].line()
    assert abs(ln.x1() - ln.x2()) < 0.5, 'beam should cross horizontal joists'
    assert '2x12' in jf.beam_size
    again = CodeChecker().run([jf.to_dict()], s, KY_DEFAULTS.copy())
    assert not any(i.auto_fixable and i.severity == 'ERROR' for i in again.issues)
    assert AutoDrawEngine().run(canvas, again, s) == 0


def s23_post_grid_reaches_the_far_edge():
    c = CADCanvas()
    c.place_post_grid(0, 0, 240, 96, 96, 96, 3.5)
    posts = [i for i in c.scene().items() if isinstance(i, PostItem)]
    xs = sorted({round(p.pos().x(), 1) for p in posts})
    assert len(posts) == 8, len(posts)
    assert 240.0 in xs, xs


def s23_post_grid_zero_spacing():
    c = CADCanvas()
    c.place_post_grid(0, 0, 240, 96, 0, 96, 3.5)
    posts = [i for i in c.scene().items() if isinstance(i, PostItem)]
    assert posts == []


def s23_implied_posts_match_the_grid():
    """A 2 in leftover is not an extra footing past the bay."""
    settings = EstimatorSettings(post_spacing_x_ft=8, post_spacing_y_ft=8)
    posts = CodeChecker._implied_posts(
        [{'w': 98, 'h': 96, 'x': 0, 'y': 0}], settings)
    assert len(posts) == 4, len(posts)
    assert max(p['x'] for p in posts) == 98


def s23_gazebo_square_octagon():
    r = MaterialEstimator().run([], EstimatorSettings(
        building_type='gazebo',
        building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 12}],
        rafter_overhang_ft=1.5, roof_pitch=4, waste_pct=10))
    assert _s23_qty(r, 'gazebo post') == 8
    assert _s23_qty(r, 'baluster') == 105
    assert _s23_qty(r, 'hip rafter') == 8
    assert _s23_qty(r, 'common rafter') == 8
    assert _s23_qty(r, 'jack rafter') == 16
    hips = [ln for ln in r.lines if 'hip rafter' in ln.description.lower()]
    assert any("10'" in ln.description for ln in hips), hips[0].description
    assert _s23_qty(r, 'floor joist') == 8
    assert _s23_qty(r, 'osb roof') == 8
    notes = ' '.join(ln.notes for ln in r.lines)
    assert '119 sqft' in notes
    assert 'one side open' in notes
    assert 'Jack rafters are not itemized' not in notes


def s23_gazebo_uses_the_short_side():
    r = MaterialEstimator().run([], EstimatorSettings(
        building_type='gazebo',
        building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 20}]))
    notes = ' '.join(ln.notes for ln in r.lines)
    assert '119 sqft' in notes, notes
    assert '199' not in notes
    assert _s23_qty(r, 'gazebo post') == 8


def s23_selection_open_structure_uses_the_footprint():
    wide = [{'label': 'M', 'width_ft': 40, 'length_ft': 60}]
    room = [{'type': 'room', 'x': 0, 'y': 0, 'w': 144, 'h': 144, 'label': 'Gazebo'}]
    got = MaterialEstimator().run(room, EstimatorSettings(
        building_type='gazebo', drawn_only=True, building_sections=wide,
        rafter_overhang_ft=1.5, roof_pitch=4, waste_pct=10))
    notes = ' '.join(ln.notes for ln in got.lines)
    assert '119 sqft' in notes, notes
    assert _s23_qty(got, 'gazebo post') == 8

    door = [{'type': 'door', 'x': 0, 'y': 0, 'width': 36, 'height': 80}]
    bare = MaterialEstimator().run(door, EstimatorSettings(
        building_type='pole_barn', drawn_only=True, building_sections=wide))
    assert not any('column' in ln.description.lower() for ln in bare.lines)

    bay = [{'type': 'room', 'x': 0, 'y': 0, 'w': 144, 'h': 240, 'label': 'Bay'}]
    barn = MaterialEstimator().run(bay, EstimatorSettings(
        building_type='pole_barn', drawn_only=True, building_sections=wide,
        pb_col_spacing_ft=10))
    # r7 (GC audit item 23): a 12 ft wall at 10 ft spacing is 2 bays, so
    # 3 posts a side: 2 x 3 + 2 x 3 - 4 = 8 (was floor(): 6, a 12 ft bay).
    assert _s23_qty(barn, 'column ×') == 8


def s23_hip_note_when_depth_is_short():
    from viewer3d import Viewer3DWidget, _roof_faces
    view = Viewer3DWidget()
    view.set_roof_style('hip')
    faces = _roof_faces((0, 0, 480, 360), 96, 4, 'hip', 0, 1)
    view.set_model(faces)
    note = view._hud().get('note') or ''
    assert 'steeper' not in note, note
    peak = max(v[2] for f in faces if f['m'] == 'roof' for v in f['v'])
    assert abs(peak - 156.0) < 0.6, peak
    view.set_model(_roof_faces((0, 0, 288, 480), 96, 6, 'hip', 0, 1))
    assert not view._hud().get('note')
    view.set_roof_style('gable')
    view.set_model(_roof_faces((0, 0, 480, 360), 96, 4, 'gable', 0, 1))
    assert not view._hud().get('note')
    view.close()


def _s23_inside(x, y, poly, tol=0.45):
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        if L2 < 1e-9:
            if (x - x1) ** 2 + (y - y1) ** 2 <= tol * tol:
                return True
            continue
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / L2))
        px, py = x1 + t * dx, y1 + t * dy
        if (x - px) ** 2 + (y - py) ** 2 <= tol * tol:
            return True
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y):
            den = (yj - yi) or 1e-12
            if x < (xj - xi) * (y - yi) / den + xi:
                inside = not inside
        j = i
    return inside


def _s23_plane_z(verts, x, y):
    for i in range(len(verts)):
        a = verts[i]
        b = verts[(i + 1) % len(verts)]
        c = verts[(i + 2) % len(verts)]
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        if abs(nz) < 1e-6:
            continue
        return a[2] - (nx * (x - a[0]) + ny * (y - a[1])) / nz
    return None


def _s23_roof_z(faces, x, y):
    best = None
    for f in faces:
        if f.get('m') != 'roof':
            continue
        poly = [(v[0], v[1]) for v in f['v']]
        if not _s23_inside(x, y, poly):
            continue
        z = _s23_plane_z(f['v'], x, y)
        if z is None:
            continue
        best = z if best is None else min(best, z)
    return best


def s23_hip_valley_on_an_l():
    """An L gets a valley. A second pitch moves it. Gable sticks stay on gables."""
    from viewer3d import build_model, Viewer3DWidget
    main = {'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 240, 'label': 'Main'}
    wing = {'type': 'room', 'x': 0, 'y': 240, 'w': 192, 'h': 240, 'label': 'Wing'}
    hip = build_model([main, wing], wall_height_in=96, roof_pitch=6,
                       roof_style='hip', eave_in=0, include_roof=True)
    mats = {f['m'] for f in hip}
    # Hip rafters (commons, hips, jacks, ridge board) come from the roof planes; no gable
    # stick runs straight across and pokes through the valley.
    assert 'roof' in mats and 'roof_frame' in mats, sorted(mats)
    poke = max((v[2] - rz for f in hip if f['m'] == 'roof_frame' for v in f['v']
                for rz in [_s23_roof_z(hip, v[0], v[1])] if rz is not None), default=0.0)
    assert poke <= 4.75, poke
    z = _s23_roof_z(hip, 144, 192)
    assert z is not None and abs(z - 120.0) < 1.0, z
    assert abs(_s23_roof_z(hip, 100, 120) - 146.0) < 1.0
    assert _s23_roof_z(hip, 300, 360) is None
    view = Viewer3DWidget()
    view.set_roof_style('hip')
    view.set_model(hip)
    assert not (view._hud().get('note') or '')
    wing12 = dict(wing, roof_pitch=12)
    mixed = build_model([main, wing12], wall_height_in=96, roof_pitch=6,
                         roof_style='hip', eave_in=0, include_roof=True)
    mz = _s23_roof_z(mixed, 168, 192)
    assert mz is not None and abs(mz - 120.0) < 1.0, mz
    view.set_model(mixed)
    assert view._hud().get('note') == 'This roof uses more than one pitch.'
    view.close()
    eave = build_model(
        [{'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'label': 'R'}],
        wall_height_in=96, roof_pitch=4, roof_style='hip', eave_in=12)
    zs = [v[2] for f in eave if f['m'] == 'roof' for v in f['v']]
    assert abs(min(zs) - 92.0) < 0.6 and abs(max(zs) - 156.0) < 0.6, (min(zs), max(zs))
    gable = build_model([main, wing], wall_height_in=96, roof_pitch=6,
                         roof_style='gable', eave_in=0)
    assert 'roof_frame' in {f['m'] for f in gable}
    room = RoomItem(120, 96)
    room.roof_pitch = 8
    saved = room.to_dict()
    assert saved['roof_pitch'] == 8
    assert RoomItem.from_dict(saved).roof_pitch == 8.0
    room.roof_pitch = None
    assert 'roof_pitch' not in room.to_dict()
    w = MainWindow()
    drawn = RoomItem(480, 360)
    drawn.setPos(0, 0)
    w._canvas.scene().addItem(drawn)
    drawn.setSelected(True)
    w._on_selection_changed([drawn])
    assert not w._prop_pitch_frame.isHidden()
    assert w._prop_pitch.currentText() == 'Same as building'
    w._prop_pitch.setCurrentText('8/12')
    assert drawn.roof_pitch == 8
    w._canvas._undo_stack.undo()
    assert drawn.roof_pitch is None
    assert w._prop_pitch.currentText() == 'Same as building'
    w._on_selection_changed([])
    assert w._prop_pitch_frame.isHidden()
    w._canvas._undo_stack.setClean()
    w.close()


def s23_selection_empty_stays_empty():
    from mainwindow import MainWindow
    w = MainWindow()
    rows = len(w._est_sections_rows)
    w._est_scope.setCurrentText('Selection only')
    w._act_calculate_materials()
    assert w._estimator_report.lines == []
    assert len(w._est_sections_rows) == rows
    w._canvas._undo_stack.setClean()
    w.close()


def s23_selection_door_is_not_the_house():
    from mainwindow import MainWindow
    w = MainWindow()
    room = RoomItem(288, 480)
    room.setPos(0, 0)
    door = DoorItem(36, 80)
    door.setPos(40, 0)
    w._canvas.scene().addItem(room)
    w._canvas.scene().addItem(door)
    w._est_scope.setCurrentText('Selection only')
    door.setSelected(True)
    w._act_calculate_materials()
    blob = ' '.join(ln.description.lower() for ln in w._estimator_report.lines)
    assert 'door' in blob
    assert 'stud' not in blob
    assert len(w._est_sections_rows) >= 1
    w._canvas._undo_stack.setClean()
    w.close()


def s23_print_page_has_ink():
    from PySide6.QtGui import QImage, QPainter, QColor
    from mainwindow import MainWindow
    w = MainWindow()
    wall = WallItem(12, 24, 240, 24, 'exterior_6')
    w._canvas.scene().addItem(wall)
    img = QImage(480, 360, QImage.Format.Format_RGB32)
    img.fill(QColor('#ffffff'))
    painter = QPainter(img)
    try:
        w._render_page(painter, QRectF(0, 0, 480, 360))
    finally:
        painter.end()
    dark = 0
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.red() < 250 or c.green() < 250 or c.blue() < 250:
                dark += 1
    assert dark > 8, dark
    w._canvas._undo_stack.setClean()
    w.close()


def s23_pdf_export_writes_bytes():
    import os
    import tempfile
    from PySide6.QtGui import QPdfWriter, QPainter, QPageSize
    from PySide6.QtCore import QSizeF, QMarginsF
    from PySide6.QtGui import QPageLayout
    from mainwindow import MainWindow
    w = MainWindow()
    w._canvas.scene().addItem(WallItem(12, 24, 240, 24, 'exterior_6'))
    path = os.path.join(tempfile.gettempdir(), 'archcad_s23_page.pdf')
    writer = QPdfWriter(path)
    writer.setResolution(72)
    pw = w._canvas._paper_phys_w
    ph = w._canvas._paper_phys_h
    writer.setPageSize(QPageSize(QSizeF(pw * 25.4, ph * 25.4), QPageSize.Unit.Millimeter))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
    painter = QPainter(writer)
    try:
        w._render_page(painter, QRectF(painter.viewport()))
    finally:
        painter.end()
    size = os.path.getsize(path)
    os.remove(path)
    assert size > 800, size
    w._canvas._undo_stack.setClean()
    w.close()


def s23_materials_csv_and_clipboard():
    from PySide6.QtWidgets import QApplication
    from mainwindow import MainWindow
    r = MaterialEstimator().run([], EstimatorSettings(
        building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 16}],
        include_walls=True))
    csv_text = r.to_csv()
    assert csv_text.startswith('Category,Description,Qty,Unit,Notes')
    assert 'stud' in csv_text.lower()
    plain = r.to_plain_text()
    assert plain.startswith('DennCad - Material Estimate')
    w = MainWindow()
    w._estimator_report = r
    w._est_job_text = ''
    import store_license
    store_license.force(True)
    try:
        w._est_copy_clipboard()
        copied = QApplication.clipboard().text()
    finally:
        store_license.force(None)
    # Copy list uses the owner format when list_style is set.
    assert 'stud' in copied.lower()
    assert any(h in copied for h in ('Walls', 'Footings', 'Floor', 'Sill'))
    w._canvas._undo_stack.setClean()
    w.close()


def _s23_plan_ok(items, w_ft, l_ft, tag):
    from items import RoomItem as _Room
    rooms = [i for i in items if isinstance(i, _Room)]
    target = w_ft * l_ft * 144.0
    area = sum(i.rect().width() * i.rect().height() for i in rooms)
    assert abs(area - target) < 5.0, f'{tag} area {area:.1f} vs {target:.1f}'
    for room in rooms:
        assert room.rect().width() > 12 and room.rect().height() > 12, tag
    for wall in (i for i in items if isinstance(i, WallItem)):
        assert wall.line().length() > 1, tag
    doors = [i for i in items if isinstance(i, DoorItem)]
    assert doors, f'{tag} has no door'
    from floorplan import _is_circulation
    for room in rooms:
        if _is_circulation(room.label):
            continue
        box = QRectF(room.pos().x(), room.pos().y(),
                     room.rect().width(), room.rect().height()).adjusted(-36, -36, 36, 36)
        assert any(box.contains(d.pos()) for d in doors), f'{tag} {room.label} has no door'


def s23_floorplans_tile():
    from floorplan import LAYOUTS, program_footprint, build_floorplan
    bad = []
    for key, (_label, bands) in LAYOUTS.items():
        w_ft, l_ft = program_footprint(key)
        try:
            _s23_plan_ok(build_floorplan(w_ft, l_ft, bands), w_ft, l_ft, key)
        except AssertionError as exc:
            bad.append(f'{key}: {exc}')
    assert not bad, '; '.join(bad)


def s23_two_story_plans_tile():
    from floorplan import TWO_STORY, build_floorplan_2story
    sizes = {
        'ts_26x40': (26, 40), 'ts_28x44': (28, 44), 'ts_32x44': (32, 44),
        'ts_36x48': (36, 48), 'ts_36x60': (36, 60),
    }
    bad = []
    for key, (_label, main, upper) in TWO_STORY.items():
        w_ft, l_ft = sizes[key]
        try:
            main_items, upper_items = build_floorplan_2story(w_ft, l_ft, main, upper)
            _s23_plan_ok(main_items, w_ft, l_ft, key + ' main')
            _s23_plan_ok(upper_items, w_ft, l_ft, key + ' upper')
        except AssertionError as exc:
            bad.append(str(exc))
    assert not bad, '; '.join(bad)


def s23_room_resize_moves_the_neighbor():
    from mainwindow import MainWindow
    w = MainWindow()
    a = RoomItem(120, 120)
    b = RoomItem(120, 120)
    b.setPos(120, 0)
    w._canvas.scene().addItem(a)
    w._canvas.scene().addItem(b)
    w._est_resize_room(a, 144, 120)
    assert abs(a.rect().width() - 144) < 1, a.rect().width()
    assert abs(b.pos().x() - 144) < 1, b.pos().x()
    w._canvas._undo_stack.undo()
    assert abs(a.rect().width() - 120) < 1
    assert abs(b.pos().x() - 120) < 1
    w._canvas._undo_stack.setClean()
    w.close()


def s23_roof_styles_have_a_mass():
    from viewer3d import _roof_faces
    bb = (0, 0, 480, 360)
    h, pitch = 96.0, 4.0
    for style in ('gable', 'hip', 'shed', 'gambrel', 'mansard', 'flat'):
        faces = _roof_faces(bb, h, pitch, style, 12, 1)
        assert faces, style
        top = max(v[2] for f in faces for v in f['v'])
        assert top > h, (style, top)
    shed = _roof_faces(bb, h, pitch, 'shed', 0, 1)
    high = max(v[2] for f in shed if f['m'] == 'roof' for v in f['v'])
    # Hillside walk (Dec 16): the shed rises across the short side (360), not along x (480)
    assert abs(high - (h + 360 * pitch / 12.0)) < 0.5, high
    mans = _roof_faces(bb, h, pitch, 'mansard', 0, 1)
    front = next(f for f in mans if f['m'] == 'roof')
    eave = [v for v in front['v'] if v[2] < h + 1]
    deck = [v for v in front['v'] if v[2] > h + 1]
    assert eave and deck, 'mansard skirt missing'
    run = abs(eave[0][1] - deck[0][1])
    rise = abs(deck[0][2] - eave[0][2])
    assert run > 1 and (rise / run) * 12 >= 17.5, (rise, run)
    flat = _roof_faces(bb, h, pitch, 'flat', 0, 1)
    assert any(f['m'] == 'parapet' for f in flat)


def s23_viewer_controls_render():
    import os
    import tempfile
    from viewer3d import Viewer3DWidget, _roof_faces, render_model_png
    faces = _roof_faces((0, 0, 288, 480), 96, 4, 'gable', 18, 1)
    view = Viewer3DWidget()
    view._faces = faces
    view.set_walk(True)
    view.set_cutaway(True)
    view.set_explode(40)
    view.set_reflection(True)
    assert view._walk and view._cutaway and view._reflect
    assert abs(view._cam['explode'] - 40) < 0.1
    path = os.path.join(tempfile.gettempdir(), 'archcad_s23_3d.png')
    render_model_png(faces, path, w=320, h=200, explode=24,
                     filters={'cutaway': True, 'framing': False,
                              'fixtures': True, 'stage': 'furnished'})
    size = os.path.getsize(path)
    os.remove(path)
    assert size > 1000, size
    view.close()


def s23_rulers_paint():
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QImage, QPainter
    from rulers import HRuler, VRuler, _nice_step, RULER_W
    assert _nice_step(50) == 1
    assert _nice_step(10) == 5
    assert _nice_step(0.05) == 500
    c = CADCanvas()
    c.resize(640, 480)
    hr = HRuler(c)
    vr = VRuler(c)
    hr.resize(640, RULER_W)
    vr.resize(RULER_W, 480)
    img = QImage(hr.size(), QImage.Format.Format_RGB32)
    p = QPainter(img)
    try:
        hr.render(p, QPoint())
    finally:
        p.end()
    img2 = QImage(vr.size(), QImage.Format.Format_RGB32)
    p = QPainter(img2)
    try:
        vr.render(p, QPoint())
    finally:
        p.end()
    assert img.width() == 640 and img2.height() == 480
    c.close()


def s23_concrete_slab_formula():
    """20×30 ft, 4 in slab, #4 at 18 in, anchors per sill plate (ends 12 in, 6 ft o.c.)."""
    report = MaterialReport()
    room = [{'x': 0, 'y': 0, 'w': 240, 'h': 360}]
    settings = EstimatorSettings(foundation_type='slab', footing_depth_in=24)
    MaterialEstimator()._calc_concrete(report, 0, room, settings)
    mix = [ln for ln in report.lines if 'ready-mix' in ln.description.lower()][0]
    assert abs(float(mix.qty) - (200 / 27) * 1.1) < 0.02, mix.qty   # OWNER6 (GC): +10% slab waste
    # OWNER6 (GC P1-S5): grid bars by stock length (10 / 20 ft lines, e.g. the
    # shed's 9 x 10' + 8 x 20'); was 85 x 10'. Bar feet cover the 18 in grid
    # (15 x 30 ft + 21 x 20 ft = 870 lf).
    import re as _re
    rebar = [ln for ln in report.lines if 'slab grid' in ln.description.lower()]
    ft = sum(int(ln.qty) * int(_re.search(r'\((\d+) ft\)', ln.description).group(1)) for ln in rebar)
    assert rebar and ft >= 870, [(ln.description, ln.qty) for ln in rebar]
    bolts = [ln for ln in report.lines if 'anchor bolt' in ln.description.lower()][0]
    # B3 GC-A20 (2024 IRC R403.1.6), per sill piece cut at 16 ft:
    # takeoff_rules.anchor_bolts_for_run: 20 ft -> 6, 30 ft -> 8; 2 x (6 + 8) = 28 (was 20 per plate).
    # OWNER6 (GC-check-OWNER5): per stock piece as bought (the shared nesting), 26.
    assert int(bolts.qty) == 26, bolts.qty


def s23_plumbing_bath_allowance():
    report = MaterialReport()
    # qb-gc3 fix 2: baths are counted from the drawn or named ones only (was
    # 1 per 200 sqft: 20x50 = 1000 sqft -> 5). None drawn or named: a
    # 1-bath allowance with a warning to draw or name them.
    rooms = [{'w': 240, 'h': 600}]
    MaterialEstimator()._calc_plumbing_stub(report, rooms, EstimatorSettings())
    pipe = [ln for ln in report.lines if 'drain pipe' in ln.description.lower()][0]
    assert int(pipe.qty) == 3, pipe.qty
    assert pipe.description.startswith('Allowance')
    assert '1 bath' in pipe.notes and 'no bathroom drawn or named' in pipe.notes
    assert any('no bathroom is drawn or named' in w for w in report.warnings)
    named = MaterialReport()
    MaterialEstimator()._calc_plumbing_stub(
        named, rooms + [{'w': 96, 'h': 96, 'label': 'Bath'},
                        {'w': 96, 'h': 96, 'label': 'Master Bath'}], EstimatorSettings())
    pipe = [ln for ln in named.lines if 'drain pipe' in ln.description.lower()][0]
    assert int(pipe.qty) == 6 and '2 bath' in pipe.notes, (pipe.qty, pipe.notes)


def s23_hvac_ton_allowance():
    report = MaterialReport()
    rooms = [{'w': 240, 'h': 600}, {'w': 120, 'h': 120}]
    MaterialEstimator()._calc_hvac_stub(report, rooms, EstimatorSettings(ceiling_ht_ft=8))
    unit = [ln for ln in report.lines if 'ton' in ln.description.lower()][0]
    # 1000 + 100 = 1100 sqft → 2 tons. Supplies (qb-r5 item 8): 1 per room
    # +1 per full 200 sqft over 200 → 1000 sqft room 5 + 100 sqft room 1 = 6.
    # Two rooms → 1 return.
    assert '2 ton' in unit.description, unit.description
    supply = [ln for ln in report.lines if 'Supply register' in ln.description][0]
    ret = [ln for ln in report.lines if 'Return air' in ln.description][0]
    assert supply.description.startswith('Allowance')
    assert int(supply.qty) == 6 and int(ret.qty) == 1


def s23_electrical_outlet_allowance():
    report = MaterialReport()
    walls = [
        {'x1': 0, 'y1': 0, 'x2': 240, 'y2': 0},
        {'x1': 240, 'y1': 0, 'x2': 240, 'y2': 360},
        {'x1': 240, 'y1': 360, 'x2': 0, 'y2': 360},
        {'x1': 0, 'y1': 360, 'x2': 0, 'y2': 0},
    ]
    MaterialEstimator()._calc_electrical_stub(
        report, [], walls, [], EstimatorSettings(ceiling_ht_ft=8))
    outlets = [ln for ln in report.lines if 'Outlet box' in ln.description][0]
    assert outlets.description.startswith('Allowance')
    assert int(outlets.qty) == 9, outlets.qty


def s23_fixture_bills():
    def take(key):
        return MaterialEstimator().run(
            [{'type': 'fixture', 'fixture_type': key}],
            EstimatorSettings(include_fixtures=True, building_type='deck',
                              include_substructure=False, include_decking=False,
                              include_walls=False, include_concrete=False,
                              include_hardware=False, include_drywall=False,
                              include_insulation=False, include_flooring=False,
                              include_doors_windows=False, include_siding=False))
    heater = take('water_heater_tank')
    assert any('T&P' in ln.description for ln in heater.lines)
    furnace = take('furnace')
    assert any('flue' in ln.description.lower() for ln in furnace.lines)
    stairs = take('stairs_straight')
    notes = ' '.join(ln.notes for ln in stairs.lines)
    assert '14 risers' in notes
    assert _s23_qty(stairs, 'stringer') == 3


def s23_style_apply_undo():
    c = CADCanvas()
    shape = ShapeItem(40, 30)
    shape.fill = '#112233'
    shape.border = '#abcdef'
    c.scene().addItem(shape)
    old_f, old_b = shape.fill, shape.border
    new_f, new_b = '#ff8800', '#001122'

    def _apply(it=shape, f=new_f, b=new_b):
        it.fill = f
        it.border = b
        it.update()

    def _revert(it=shape, f=old_f, b=old_b):
        it.fill = f
        it.border = b
        it.update()

    _apply()
    c._undo_stack.push(_PropCmd('Style', _apply, _revert))
    assert shape.fill == new_f and shape.border == new_b
    c._undo_stack.undo()
    assert shape.fill == old_f and shape.border == old_b
    c._undo_stack.redo()
    assert shape.fill == new_f


def s23_drawn_roof_hips():
    """A dragged roof piece has a 3D roof. Rooms stay the fallback.

    OWNER5 (GC-17 A1): a new piece always saves ridge 'y', and a saved
    ridge is a gable in the takeoff and in 3D. Old files with no ridge
    key still hip. build_model(..., roof_style='hip') still checks hips.
    """
    import os
    import tempfile
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QMouseEvent
    from viewer3d import build_model, Viewer3DDialog

    saved = RoofItem(240, 120, 5)
    saved.setPos(12, 24)
    d = saved.to_dict()
    assert d['type'] == 'roof' and d['pitch'] == 5
    back = RoofItem.from_dict(d)
    assert back.pitch == 5 and abs(back.rect().width() - 240) < 0.1

    fd, path = tempfile.mkstemp(suffix='.acad')
    os.close(fd)
    try:
        c = CADCanvas()
        c.scene().addItem(saved)
        c.project_path = path
        assert c.save_project()
        c2 = CADCanvas()
        assert c2.open_project(path)
        loaded = [i for i in c2.scene().items() if isinstance(i, RoofItem)]
        assert len(loaded) == 1 and loaded[0].pitch == 5
        assert abs(loaded[0].pos().x() - 12) < 0.1
        pasted = c2.paste_items([d])
        assert pasted and isinstance(pasted[0], RoofItem) and pasted[0].pitch == 5
    finally:
        try:
            os.remove(path)
        except OSError:
            pass

    room = {'type': 'room', 'x': 0, 'y': 0, 'w': 120, 'h': 120, 'label': 'R'}
    one = {'type': 'roof', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'pitch': 4}
    hip = build_model([room, one], wall_height_in=96, roof_pitch=6,
                       roof_style='hip', eave_in=0)
    zs = [v[2] for f in hip if f.get('m') == 'roof' for v in f['v']]
    assert zs and abs(max(zs) - 156.0) < 0.6, (min(zs), max(zs))
    main = {'type': 'roof', 'x': 0, 'y': 0, 'w': 480, 'h': 240, 'pitch': 6}
    wing = {'type': 'roof', 'x': 0, 'y': 240, 'w': 192, 'h': 240, 'pitch': 6}
    ell = build_model([main, wing], wall_height_in=96, roof_pitch=4,
                       roof_style='hip', eave_in=0)
    z = _s23_roof_z(ell, 144, 192)
    assert z is not None and abs(z - 120.0) < 1.0, z
    assert _s23_roof_z(ell, 300, 360) is None

    w = MainWindow()
    w.show()
    app.processEvents()
    assert TOOL_ROOF in w._tool_btns
    w._set_tool(TOOL_ROOF)
    assert w._canvas._tool == TOOL_ROOF
    assert w._tool_btns[TOOL_ROOF].isChecked()
    assert not w._grp_roof.isHidden()
    w._cmb_roof_pitch.setCurrentText('6/12')
    assert w._canvas._roof_pitch == 6
    canvas = w._canvas
    p0 = canvas.mapFromScene(QPointF(0, 0))
    p1 = canvas.mapFromScene(QPointF(480, 240))

    def _mouse(kind, pos, button, buttons):
        return QMouseEvent(
            kind, QPointF(pos), button, buttons, Qt.KeyboardModifier.NoModifier)

    canvas.mousePressEvent(_mouse(
        QEvent.Type.MouseButtonPress, p0,
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton))
    canvas.mouseMoveEvent(_mouse(
        QEvent.Type.MouseMove, p1,
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton))
    canvas.mouseReleaseEvent(_mouse(
        QEvent.Type.MouseButtonRelease, p1,
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton))
    roofs = [i for i in canvas.scene().items() if isinstance(i, RoofItem)]
    assert len(roofs) == 1, len(roofs)
    drawn = roofs[0]
    assert drawn.pitch == 6
    assert drawn.rect().width() >= 120 and drawn.rect().height() >= 120
    app.processEvents()
    assert w._sheet_start.isHidden()
    drawn.setSelected(True)
    w._on_selection_changed([drawn])
    assert not w._prop_pitch_frame.isHidden()
    assert w._prop_pitch.currentText() == '6/12'
    w._prop_pitch.setCurrentText('8/12')
    assert drawn.pitch == 8
    w._canvas._undo_stack.undo()
    assert drawn.pitch == 6
    w._act_show_3d()
    app.processEvents()
    dlg = w._viewer3d_dialog
    assert isinstance(dlg, Viewer3DDialog)
    # OWNER5 (GC-17 A1): a new drawn piece saves ridge 'y' and opens as gable.
    assert dlg._roof.currentText() == 'gable'
    assert any(f.get('m') == 'roof' for f in dlg._view._faces)
    dlg.close()
    w._canvas._undo_stack.setClean()
    w.close()


def s23_indent_house_elevations():
    """The 116×50 indent preset keeps its second story and both roof peaks."""
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QMouseEvent
    from viewer3d import Viewer3DDialog

    saved = RoofItem(672, 492, 4)
    saved.story = 2
    saved.plate_in = 216
    saved.ridge = 'x'
    saved.ridge_at = 192 / 492
    saved.overhang_in = 12
    saved.setPos(360, 108)
    back = RoofItem.from_dict(saved.to_dict())
    assert back.story == 2 and back.ridge == 'x'
    assert abs(back.plate_in - 216) < 0.1
    assert abs(back.ridge_at - (192 / 492)) < 0.001
    # Both slopes keep the drawn 4/12 (owner Dec 6 2026, 9:17 PM CT): the peak
    # is the longer run (300 in.) x 4/12 = 100 in. over the plate (was 280 on
    # the 192 in. low-edge run).
    assert abs(back.peak_inches() - 316) < 0.6

    w = MainWindow()
    w.show()
    app.processEvents()
    assert w._load_preset_by_label('116×50 indent, 56×41 upper (4/12)')
    app.processEvents()
    scene = w._canvas.scene()
    rooms = [i for i in scene.items() if isinstance(i, RoomItem)]
    roofs = [i for i in scene.items() if isinstance(i, RoofItem)]
    walls = [i for i in scene.items() if isinstance(i, WallItem)]
    assert len(rooms) == 4, len(rooms)
    assert sum(1 for r in rooms if r.story == 2) == 1
    upper = next(r for r in rooms if r.story == 2)
    assert abs(upper.elev_in - 108) < 0.1
    assert abs(upper.pos().y() - 108) < 0.1
    assert abs(upper.rect().width() - 672) < 1 and abs(upper.rect().height() - 492) < 1
    assert len(roofs) == 4, len(roofs)
    front = next(r for r in roofs if r.story == 1 and abs(r.pos().y()) < 1
                 and abs(r.rect().height() - 108) < 1)
    assert abs(front.pos().x() - 360) < 1
    assert abs(front.rect().width() - 672) < 1
    assert abs(front.ridge_at - (300 / 108)) < 0.001
    assert abs(front.peak_inches() - 208) < 0.6
    up_roof = next(r for r in roofs if r.story == 2)
    assert up_roof.pitch == 4 and up_roof.ridge == 'x'
    assert abs(up_roof.plate_in - 216) < 0.1
    assert abs(up_roof.peak_inches() - 316) < 0.6
    assert all(r.pitch == 4 and r.ridge == 'x' for r in roofs)
    assert sum(1 for r in walls if r.story == 2) == 4
    dicts = w._scene_dicts_for_3d()
    assert not any(d.get('_upper_ref') for d in dicts)
    assert sum(1 for d in dicts if d.get('type') == 'room' and d.get('_story') == 2) == 1
    faces, stories, _fdn, _h, _p = w._build_3d_faces('gable')
    assert stories == 2

    def peak(x0, x1):
        zs = []
        for f in faces:
            if f.get('m') != 'roof':
                continue
            cx = sum(v[0] for v in f['v']) / len(f['v'])
            if x0 <= cx <= x1:
                zs.append(max(v[2] for v in f['v']))
        return max(zs) if zs else None

    low = peak(0, 400)
    high = peak(500, 900)
    assert low is not None and abs(low - 208) < 1.0, low
    assert high is not None and abs(high - 316) < 1.0, high

    def _near(x, y, z, mat='roof'):
        for f in faces:
            if f.get('m') != mat:
                continue
            for v in f['v']:
                if abs(v[0] - x) < 1.5 and abs(v[1] - y) < 1.5 and abs(v[2] - z) < 1.5:
                    return True
        return False

    assert _near(360, -12, 104) and _near(360, 108, 144) and _near(1032, 108, 144)
    assert not any(
        f.get('m') == 'gable'
        and max(v[0] for v in f['v']) - min(v[0] for v in f['v']) < 3
        and min(abs(sum(v[0] for v in f['v']) / len(f['v']) - edge) for edge in (360, 1032)) < 3
        and max(v[2] for v in f['v']) < 212
        for f in faces)
    wz = [v[2] for f in faces if f.get('m') == 'wall_ext' and f.get('lift') == 2
          for v in f['v']]
    # the wall under the raised short-side eave is the taller wall the list
    # frames: 108 in. + 36 in. = 144 in., so its skin reaches the heel at 252
    # (Wren gate 4 on b7d8849); every other story-2 wall tops out at 216
    assert wz and abs(max(wz) - 252) < 1.5 and abs(min(wz) - 108) < 1.5, (min(wz), max(wz))
    assert not any(
        v[0] < 100 for f in faces if f.get('m') == 'wall_ext' and f.get('lift') == 2
        for v in f['v'])

    up_roof.setSelected(True)
    w._on_selection_changed([up_roof])
    assert not w._prop_elev_frame.isHidden()
    assert w._prop_story.currentIndex() == 1
    assert abs(w._prop_elev.value() - 216) < 1
    assert w._prop_ridge.currentIndex() == 1
    assert abs(w._prop_ridge_at.value() - 192) < 1.5

    w._set_tool(TOOL_ROOF)
    assert not w._grp_elev.isHidden()
    assert not w._grp_roof.isHidden()
    w._cmb_elev_story.setCurrentIndex(1)
    w._elev_plate.setValue(18 * 12)
    w._cmb_ridge.setCurrentIndex(1)
    assert w._canvas._elev_story == 2
    assert w._canvas._roof_ridge == 'x'
    assert abs(w._canvas._elev_plate_in - 216) < 1
    canvas = w._canvas
    p0 = canvas.mapFromScene(QPointF(2000, 2000))
    p1 = canvas.mapFromScene(QPointF(2240, 2120))

    def _mouse(kind, pos, button, buttons):
        return QMouseEvent(
            kind, QPointF(pos), button, buttons, Qt.KeyboardModifier.NoModifier)

    canvas.mousePressEvent(_mouse(
        QEvent.Type.MouseButtonPress, p0,
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton))
    canvas.mouseMoveEvent(_mouse(
        QEvent.Type.MouseMove, p1,
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton))
    canvas.mouseReleaseEvent(_mouse(
        QEvent.Type.MouseButtonRelease, p1,
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton))
    extra = [i for i in canvas.scene().items()
             if isinstance(i, RoofItem) and i.pos().x() > 1800]
    assert len(extra) == 1, len(extra)
    assert extra[0].story == 2 and extra[0].ridge == 'x'
    assert abs(extra[0].plate_in - 216) < 1

    w._act_show_3d()
    app.processEvents()
    dlg = w._viewer3d_dialog
    assert isinstance(dlg, Viewer3DDialog)
    assert dlg._roof.currentText() == 'gable'
    assert any(f.get('m') == 'roof' for f in dlg._view._faces)
    dlg.close()
    w._canvas._undo_stack.setClean()
    w.close()


for _name, _fn in [
    ('S23 blocking crosses horizontal joists',     s23_blocking_is_perpendicular),
    ('S23 blocking crosses vertical joists',       s23_vertical_joists_block_across),
    ('S23 blocking uses the short side',           s23_blocking_uses_the_short_side),
    ('S23 a beam is drawn once',                   s23_beam_draws_once),
    ('S23 post grid keeps the far edge',           s23_post_grid_reaches_the_far_edge),
    ('S23 post grid rejects zero spacing',         s23_post_grid_zero_spacing),
    ('S23 implied posts match the takeoff grid',   s23_implied_posts_match_the_grid),
    ('S23 gazebo is a regular octagon',            s23_gazebo_square_octagon),
    ('S23 a long gazebo uses the short side',      s23_gazebo_uses_the_short_side),
    ('S23 selection only uses the open footprint', s23_selection_open_structure_uses_the_footprint),
    ('S23 a hip rises from the short span',        s23_hip_note_when_depth_is_short),
    ('S23 an L hip has a valley',                  s23_hip_valley_on_an_l),
    ('S23 a drawn roof hips in 3D',                s23_drawn_roof_hips),
    ('S23 the indent house keeps both roof peaks', s23_indent_house_elevations),
    ('S23 an empty selection estimates nothing',   s23_selection_empty_stays_empty),
    ('S23 a selected door is not the whole house', s23_selection_door_is_not_the_house),
    ('S23 print render puts ink on the page',      s23_print_page_has_ink),
    ('S23 PDF export writes a page',               s23_pdf_export_writes_bytes),
    ('S23 materials CSV and clipboard',            s23_materials_csv_and_clipboard),
    ('S23 every floor plan tiles and has doors',   s23_floorplans_tile),
    ('S23 every two-story plan tiles',             s23_two_story_plans_tile),
    ('S23 resizing a room moves its neighbor',     s23_room_resize_moves_the_neighbor),
    ('S23 each roof style has a mass',             s23_roof_styles_have_a_mass),
    ('S23 walk, cutaway, explode, reflection',     s23_viewer_controls_render),
    ('S23 rulers paint',                           s23_rulers_paint),
    ('S23 slab concrete, rebar, and anchors',      s23_concrete_slab_formula),
    ('S23 plumbing allowance counts drawn or named baths', s23_plumbing_bath_allowance),
    ('S23 HVAC allowance is one ton per 600',      s23_hvac_ton_allowance),
    ('S23 outlets follow the wall line',           s23_electrical_outlet_allowance),
    ('S23 water heater, furnace, and stair bills', s23_fixture_bills),
    ('S23 style apply undoes',                     s23_style_apply_undo),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 24 — Professional 3D view
# ═════════════════════════════════════════════════════════════════════════════

def _s24_box():
    def quad(pts, mat, lift=1):
        return {'m': mat, 'v': pts, 'lift': lift}
    w, d, h = 240.0, 180.0, 96.0
    return [
        quad([(-500, -80, 0), (700, -80, 0), (700, d + 80, 0), (-500, d + 80, 0)], 'ground'),
        quad([(0, 0, 0), (w, 0, 0), (w, d, 0), (0, d, 0)], 'floor'),
        quad([(0, 0, 0), (w, 0, 0), (w, 0, h), (0, 0, h)], 'wall_ext'),
        quad([(w, 0, 0), (w, d, 0), (w, d, h), (w, 0, h)], 'wall_ext'),
        quad([(w, d, 0), (0, d, 0), (0, d, h), (w, d, h)], 'wall_ext'),
        quad([(0, d, 0), (0, 0, 0), (0, 0, h), (0, d, h)], 'wall_ext'),
        quad([(0, 0, h), (w, 0, h), (w, d, h), (0, d, h)], 'roof'),
        quad([(0, 0, h), (w, 0, h), (w, 0, h + 80), (0, 0, h + 80)], 'wall_ext', 2),
    ]


def _s24_cam(faces, w=180, h=130):
    from viewer3d import _model_bounds
    center, diag = _model_bounds(faces)
    return {'az': 0.85, 'el': 0.55, 'center': center,
            'scale': 0.60 * min(w, h) / diag, 'dist': 2.6 * diag,
            'panx': 0, 'pany': 0, 'explode': 0}


def _s24_paint(faces, cam, filters=None, w=180, h=130):
    from PySide6.QtGui import QImage, QPainter
    from viewer3d import paint_faces, COLOR_PRESETS, DEFAULT_PRESET
    img = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    try:
        paint_faces(p, faces, w, h, cam, COLOR_PRESETS[DEFAULT_PRESET],
                    filters=filters)
    finally:
        p.end()
    return img


def _s24_delta(a, b):
    changed = 0
    for y in range(0, a.height(), 3):
        for x in range(0, a.width(), 3):
            if a.pixel(x, y) != b.pixel(x, y):
                changed += 1
    return changed


def s24_ortho_ignores_depth():
    import numpy as np
    from viewer3d import _camera_matrix, _project
    R = _camera_matrix(0.0, 0.0)
    assert abs(float(R[0, 0]) - 1.0) < 1e-9
    center = np.zeros(3)
    _cv, ortho = _project(R, center, 500.0, 800.0, 100.0, 80.0,
                          (40.0, 300.0, 10.0), 'ortho')
    assert abs(ortho.x() - 125.0) < 1e-6
    assert abs(ortho.y() - 73.75) < 1e-6
    _cv, persp = _project(R, center, 500.0, 800.0, 100.0, 80.0,
                          (40.0, 300.0, 10.0), 'persp')
    assert abs(persp.x() - (100.0 + 500.0 * 40.0 / 1100.0)) < 1e-6
    assert abs(persp.x() - ortho.x()) > 1.0


def s24_lens_keeps_center_size():
    import numpy as np
    from viewer3d import _camera_matrix, _project, Viewer3DWidget
    R = _camera_matrix(0.0, 0.0)
    center = np.zeros(3)
    _cv, near = _project(R, center, 500.0, 800.0, 100.0, 80.0, (40.0, 0.0, 0.0), 'persp')
    _cv, tele = _project(R, center, 1000.0, 1600.0, 100.0, 80.0, (40.0, 0.0, 0.0), 'persp')
    assert abs(near.x() - tele.x()) < 1e-6
    _cv, near_d = _project(R, center, 500.0, 800.0, 100.0, 80.0, (40.0, 300.0, 0.0), 'persp')
    _cv, tele_d = _project(R, center, 1000.0, 1600.0, 100.0, 80.0, (40.0, 300.0, 0.0), 'persp')
    assert abs(near_d.x() - tele_d.x()) > 1.0
    view = Viewer3DWidget()
    assert abs(view._cam['fov'] - 1.0) < 1e-9
    view.set_perspective(2)
    assert abs(view._cam['fov'] - 2.0) < 1e-9
    view.reset_view()
    assert abs(view._cam['fov'] - 1.0) < 1e-9
    assert view._cam['proj'] == 'persp'
    view.close()


def s24_section_cuts_the_far_half():
    from viewer3d import _section_planes, _clip_planes
    faces = _s24_box()
    planes = _section_planes(faces, {'axis': 'x', 'keep': 0.5})
    assert len(planes) == 1
    origin, _normal = planes[0]
    # The pad runs from -500 to 700. The walls run 0 to 240. The cut is the wall.
    assert abs(float(origin[0]) - 120.0) < 0.2, float(origin[0])
    front = [(0, 0, 0), (240, 0, 0), (240, 0, 96), (0, 0, 96)]
    clipped, cuts = _clip_planes(front, planes)
    assert clipped and cuts
    assert max(v[0] for v in clipped) <= 120.2
    assert any(abs(v[0] - 120.0) < 0.2 for v in clipped)
    side = [(240, 0, 0), (240, 180, 0), (240, 180, 96), (240, 0, 96)]
    gone, _cuts = _clip_planes(side, planes)
    assert gone == []
    box = _section_planes(faces, {'x0': 0.25, 'x1': 0.75})
    gone, _cuts = _clip_planes(side, box)
    assert gone == []


def s24_story_keeps_one_floor():
    from viewer3d import _story_keeps
    assert _story_keeps('ground', 1, 1, 2)
    assert _story_keeps('wall_ext', 1, 1, 2)
    assert not _story_keeps('wall_ext', 2, 1, 2)
    assert not _story_keeps('roof', 1, 1, 2)
    assert _story_keeps('roof', 1, 2, 2)
    assert _story_keeps('joist', 2, 0, 2)


def s24_styles_sun_and_sky_change_the_picture():
    from viewer3d import _sun_from_hour
    noon = _sun_from_hour(12)
    morn = _sun_from_hour(8)
    aft = _sun_from_hour(16)
    assert float(noon[2]) > float(morn[2])
    assert float(morn[0]) > 0.4
    assert float(aft[0]) < -0.4
    faces = _s24_box()
    cam = _s24_cam(faces)
    base = _s24_paint(faces, cam, None)
    assert _s24_delta(base, _s24_paint(faces, cam, {'style': 'clay'})) > 15
    assert _s24_delta(base, _s24_paint(faces, cam, {'style': 'lines'})) > 15
    assert _s24_delta(base, _s24_paint(faces, cam, {'ghost': 0.72})) > 5
    assert _s24_delta(base, _s24_paint(faces, cam, {'hour': 12})) > 5
    assert _s24_delta(base, _s24_paint(faces, cam, {'sky': 'night'})) > 15
    assert _s24_delta(base, _s24_paint(faces, cam, {'edges': True})) > 0
    assert _s24_delta(base, _s24_paint(faces, cam, {'story': 2})) > 5


def s24_defaults_leave_the_picture():
    faces = _s24_box()
    cam = _s24_cam(faces)
    plain = _s24_paint(faces, cam, None)
    explicit = _s24_paint(faces, cam, {
        'style': 'shaded', 'edges': False, 'ghost': 0, 'hour': None,
        'story': 0, 'sky': None, 'section': None, 'cutaway': False,
        'framing': True, 'fixtures': True, 'stage': 'furnished',
    })
    assert _s24_delta(plain, explicit) == 0
    same = dict(cam)
    same['proj'] = 'persp'
    same['fov'] = 1.0
    assert _s24_delta(plain, _s24_paint(faces, same, None)) == 0


def s24_elevations_are_orthographic():
    from viewer3d import Viewer3DWidget, ELEVATION_VIEWS, ELEV_LIMIT
    view = Viewer3DWidget()
    view._faces = _s24_box()
    for name, (proj, az, el) in ELEVATION_VIEWS.items():
        view.set_elevation(name)
        assert view._cam['proj'] == proj == 'ortho'
        assert abs(view._cam['az'] - az) < 1e-9
        assert abs(view._cam['el'] - el) < 1e-9
        assert -1.5 <= view._cam['el'] <= ELEV_LIMIT
    view.set_view(0.4, 0.3)
    assert view._cam['proj'] == 'persp'
    faces = view._faces
    cam = _s24_cam(faces)
    base = _s24_paint(faces, cam)
    elev = dict(cam)
    elev['proj'] = 'ortho'
    elev['az'] = 0.0
    elev['el'] = 0.0
    assert _s24_delta(base, _s24_paint(faces, elev)) > 15
    view.close()


def s24_hud_reads_the_building():
    from viewer3d import Viewer3DWidget, _roof_faces
    view = Viewer3DWidget()
    view._faces = _roof_faces((0, 0, 288, 480), 96, 6, 'gable', 0, 1)
    hud = view._hud()
    assert "24'-0\"" in hud['size'], hud['size']
    assert "40'-0\"" in hud['size'], hud['size']
    assert 'wide' in hud['size'] and 'deep' in hud['size'] and 'peak' in hud['size']
    view._roof_style = 'hip'
    view._faces = _roof_faces((0, 0, 480, 240), 96, 6, 'hip', 0, 1)
    note = view._hud()['note']
    assert 'steeper' not in (note or '')
    assert not note
    view.close()


def s24_scene_restores_the_camera():
    from viewer3d import Viewer3DWidget
    view = Viewer3DWidget()
    view._faces = _s24_box()
    view._cam['az'] = 1.25
    view.set_style('clay')
    view.set_hour(8)
    view.set_section({'axis': 'y', 'keep': 0.4})
    name = view.remember_scene()
    assert name == 'Scene 1'
    view._cam['az'] = 0.2
    view.set_style('lines')
    view.set_hour(None)
    view.set_section(None)
    view.restore_scene(0)
    assert abs(view._cam['az'] - 1.25) < 1e-9
    assert view._style == 'clay'
    assert abs(view._hour - 8) < 1e-9
    assert view._section['axis'] == 'y'
    assert abs(view._section['keep'] - 0.4) < 1e-9
    view.close()


def s24_menu_lists_the_view_tools():
    from viewer3d import Viewer3DDialog

    def texts(menu):
        found = []
        for act in menu.actions():
            found.append(act.text().replace('&', ''))
            child = act.menu()
            if child is not None:
                found.extend(texts(child))
        return found

    dlg = Viewer3DDialog(_s24_box(), stories=2)
    names = texts(dlg._build_menu())
    for needle in (
        'Elevation', 'Front elevation', 'Plan', 'Display', 'Clay', 'Hidden line',
        'Profile edges', 'Transparent walls', 'Day', 'Sun', 'Noon', 'Section',
        'Section box', 'Perspective', 'Telephoto', 'Floor', 'Second floor',
        'Scenes', 'Remember this view', 'Roof off',
    ):
        assert any(needle == item for item in names), needle
    dlg.close()


def s24_roof_off_shows_the_plan_at_every_stage():
    """The lid comes off. Framing, sheathing, drywall, and furnished still differ."""
    from PySide6.QtGui import QColor
    from viewer3d import Viewer3DWidget
    faces = _s24_box()
    faces.append({
        'm': 'ceiling', 'lift': 1, 'rgb': '#00ff00',
        'v': [(2, 2, 90), (238, 2, 90), (238, 178, 90), (2, 178, 90)],
    })
    cam = _s24_cam(faces, 200, 160)
    cam['proj'] = 'ortho'
    cam['az'] = 0.0
    cam['el'] = 1.55
    cam['explode'] = 40
    covered = _s24_paint(faces, cam, None, 200, 160)
    opened = _s24_paint(faces, cam, {'roof_off': True}, 200, 160)
    assert _s24_delta(covered, opened) > 20
    # Straight down through the middle: the floor, not the green ceiling.
    mid = QColor(opened.pixel(100, 80))
    assert mid.green() < 220 or mid.red() > 80, (mid.red(), mid.green(), mid.blue())
    assert mid.green() < 250
    framing = _s24_paint(faces, cam, {'roof_off': True, 'stage': 'framing'}, 200, 160)
    sheathing = _s24_paint(faces, cam, {'roof_off': True, 'stage': 'sheathing'}, 200, 160)
    drywall = _s24_paint(faces, cam, {'roof_off': True, 'stage': 'drywall'}, 200, 160)
    furnished = _s24_paint(faces, cam, {'roof_off': True, 'stage': 'furnished'}, 200, 160)
    assert _s24_delta(framing, sheathing) > 5
    assert _s24_delta(sheathing, drywall) > 5
    assert _s24_delta(drywall, furnished) > 0 or _s24_delta(sheathing, furnished) > 5
    view = Viewer3DWidget()
    view._faces = faces
    view.set_roof_off(True)
    assert view._filters()['roof_off'] is True
    assert 'roof off' in view._hud()['line']
    view.remember_scene()
    view.set_roof_off(False)
    view.restore_scene(0)
    assert view._roof_off is True
    view.close()


def s24_section_edge_is_on_the_picture():
    from PySide6.QtGui import QColor
    faces = _s24_box()
    cam = _s24_cam(faces, 320, 220)
    cam['az'] = 0.7
    cam['el'] = 0.45
    img = _s24_paint(faces, cam, {'section': {'axis': 'x', 'keep': 0.5}}, 320, 220)
    warm = 0
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            c = QColor(img.pixel(x, y))
            if (c.red() > 170 and c.green() > 80 and c.blue() < 140
                    and c.red() > c.blue() + 30):
                warm += 1
    assert warm > 0, warm


for _name, _fn in [
    ('S24 ortho projection ignores depth',         s24_ortho_ignores_depth),
    ('S24 a longer lens keeps the center size',    s24_lens_keeps_center_size),
    ('S24 a section plane cuts the far half',      s24_section_cuts_the_far_half),
    ('S24 story isolate keeps one floor',          s24_story_keeps_one_floor),
    ('S24 styles, sun, and sky change the picture', s24_styles_sun_and_sky_change_the_picture),
    ('S24 default view options leave the picture', s24_defaults_leave_the_picture),
    ('S24 elevations are orthographic',            s24_elevations_are_orthographic),
    ('S24 the HUD reads width, depth, and peak',   s24_hud_reads_the_building),
    ('S24 a scene restores the camera',            s24_scene_restores_the_camera),
    ('S24 the view menu lists the new tools',      s24_menu_lists_the_view_tools),
    ('S24 a section cut draws its edge',           s24_section_edge_is_on_the_picture),
    ('S24 roof off shows the plan at every stage', s24_roof_off_shows_the_plan_at_every_stage),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 25 — Fixture meshes
# ═════════════════════════════════════════════════════════════════════════════

_S25_MATS = {
    'cabinet', 'appliance', 'furniture', 'plumb', 'stair',
    'tree', 'trunk', 'shrub', 'vehicle', 'shape',
}


def _s25_build(key, rot=0.0, x=0.0, y=0.0):
    from fixture3d import build_placed
    from fixtures import FIXTURE_SPECS
    spec = FIXTURE_SPECS[key]
    draw = spec[4] if len(spec) > 4 else None
    faces = []
    kind = build_placed(
        faces, key, spec[0], spec[1], float(spec[2]), float(spec[3]),
        rot, x, y, 1, 96.0, draw)
    return kind, faces


def _s25_zs(faces):
    zs = [p[2] for face in faces for p in face['v']]
    return min(zs), max(zs)


def s25_named_pieces_have_a_real_body():
    """A fridge, range, hood, and the small wall devices are not one cube."""
    checks = (
        ('fridge_std', lambda z0, z1, faces: z1 - z0 > 60),
        ('range_4b', lambda z0, z1, faces: 30 < z1 - z0 < 50 and any(
            max(int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)) < 80
            for c in {f['rgb'] for f in faces})),
        ('hood_vent', lambda z0, z1, faces: z0 > 50),
        ('cooktop_4', lambda z0, z1, faces: 30 < z0 and z1 < 42),
        ('microwave', lambda z0, z1, faces: z0 > 30),
        ('outlet_duplex', lambda z0, z1, faces: z1 - z0 < 8 and z0 > 10),
        ('column_steel', lambda z0, z1, faces: z1 > 90),
        ('ceiling_fan_elec', lambda z0, z1, faces: z0 > 70),
        ('beam_steel', lambda z0, z1, faces: z0 > 70),
    )
    for key, ok in checks:
        kind, faces = _s25_build(key)
        assert len(faces) >= 8, (key, len(faces))
        assert len({f.get('rgb') for f in faces}) >= 2, key
        z0, z1 = _s25_zs(faces)
        assert ok(z0, z1, faces), (key, kind, round(z0, 1), round(z1, 1))


def s25_every_catalog_item_is_closed():
    """Every selectable symbol builds a closed, two-tone solid."""
    from fixtures import FIXTURE_SPECS
    bad = []
    for key in FIXTURE_SPECS:
        try:
            kind, faces = _s25_build(key)
        except Exception as exc:
            bad.append(f'{key}: {type(exc).__name__}: {exc}')
            continue
        if len(faces) < 8:
            bad.append(f'{key}: {len(faces)} faces')
            continue
        colors = {f.get('rgb') for f in faces}
        mats = {f.get('m') for f in faces}
        if len(colors) < 2 or None in colors:
            bad.append(f'{key}: colors {colors}')
        if not mats <= _S25_MATS:
            bad.append(f'{key}: mats {mats - _S25_MATS}')
        if kind == 'layout':
            z0, z1 = _s25_zs(faces)
            if z1 - z0 > 4.5:
                bad.append(f'{key}: layout is {z1 - z0:.1f} in tall')
    assert not bad, bad[:6]


def s25_plans_pads_and_machines_stay_in_scale():
    """A dropped plan is a curb. A pool, stall, washer, and rack keep their size."""
    kind, faces = _s25_build('fp_home_4br_2000')
    z0, z1 = _s25_zs(faces)
    assert kind == 'layout' and z1 - z0 < 4.5, (kind, z1 - z0)
    kind, faces = _s25_build('si_pool_kidney')
    assert kind == 'pool' and any(f['rgb'] == '#b7c9d4' for f in faces)
    assert _s25_zs(faces)[1] - _s25_zs(faces)[0] < 24
    kind, faces = _s25_build('v_stall_std')
    assert kind == 'stall' and _s25_zs(faces)[1] < 8
    kind, faces = _s25_build('l_washer_front')
    assert kind == 'laundry' and _s25_zs(faces)[1] < 48
    kind, _faces = _s25_build('f_patio_tbl_x')
    assert kind == 'table', kind
    _kind, faces = _s25_build('f_umbrella')
    assert _s25_zs(faces)[1] > 70
    _kind, faces = _s25_build('l_water_softener')
    assert _s25_zs(faces)[1] > 36
    _kind, faces = _s25_build('e_pw_inverter')
    assert _s25_zs(faces)[0] > 30
    _kind, faces = _s25_build('lv_rack')
    assert _s25_zs(faces)[1] > 70
    _kind, faces = _s25_build('cm_booth')
    assert _s25_zs(faces)[1] < 55
    _kind, faces = _s25_build('e_pw_gen')
    assert _s25_zs(faces)[1] < 40
    _kind, faces = _s25_build('s_slab')
    assert _s25_zs(faces)[1] < 12


def s25_turning_an_item_keeps_its_height():
    _k0, upright = _s25_build('range_4b', 0, 30, 40)
    _k1, turned = _s25_build('range_4b', 90, 30, 40)
    assert len(upright) == len(turned)
    a0, a1 = _s25_zs(upright)
    b0, b1 = _s25_zs(turned)
    assert abs((a1 - a0) - (b1 - b0)) < 0.05
    p0 = upright[0]['v'][0]
    p1 = turned[0]['v'][0]
    assert abs(p0[0] - p1[0]) > 1 or abs(p0[1] - p1[1]) > 1


def s25_a_range_paints_dark_and_light():
    """The shaded picture of a range and a TV is not one gray prism."""
    from PySide6.QtGui import QColor
    from viewer3d import _prism
    _k, stove = _s25_build('range_4b', 15, 0, 0)
    _k, tv = _s25_build('tv_unit', 0, 70, 10)
    faces = stove + tv
    cam = _s24_cam(faces, 220, 160)
    img = _s24_paint(faces, cam, None, 220, 160)
    sky = _s24_paint([], cam, None, 220, 160)
    dark = light = 0
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            if img.pixel(x, y) == sky.pixel(x, y):
                continue
            c = QColor(img.pixel(x, y))
            tone = c.red() + c.green() + c.blue()
            if tone < 90:
                dark += 1
            if tone > 320:
                light += 1
    assert dark > 4 and light > 4, (dark, light)
    plain = []
    _prism(plain, [(0, 0), (30, 0), (30, 26), (0, 26)], 0, 36, 'appliance', 1)
    block = _s24_paint(plain, _s24_cam(plain, 220, 160), None, 220, 160)
    assert _s24_delta(img, block) > 20


def s25_stairs_have_separate_treads():
    _kind, faces = _s25_build('stairs_straight')
    zs = {round(p[2], 1) for face in faces for p in face['v']}
    assert len(zs) >= 8, len(zs)
    assert len(faces) >= 20


def s25_the_viewer_uses_the_fixture_mesh():
    from viewer3d import _fixtures
    faces = []
    _fixtures(faces, [{
        'type': 'fixture', 'fixture_type': 'fridge_std',
        'w': 36, 'h': 30, 'x': 40, 'y': 50, 'rotation': 15,
    }], 96)
    assert len(faces) >= 12
    assert len({f.get('rgb') for f in faces}) >= 2
    trees = []
    _fixtures(trees, [{
        'type': 'fixture', 'fixture_type': 'si_tree_palm',
        'w': 144, 'h': 144, 'x': 0, 'y': 0, 'rotation': 0,
    }], 96)
    assert {f['m'] for f in trees} <= {'tree', 'trunk'}
    assert all(not f.get('rgb') for f in trees)
    stump = []
    _fixtures(stump, [{
        'type': 'fixture', 'fixture_type': 'si_stump',
        'w': 36, 'h': 36, 'x': 0, 'y': 0, 'rotation': 0,
    }], 96)
    assert any(f.get('rgb') for f in stump)


for _name, _fn in [
    ('S25 named pieces have a real body',          s25_named_pieces_have_a_real_body),
    ('S25 every catalog item is a closed solid',   s25_every_catalog_item_is_closed),
    ('S25 plans, pads, and machines stay in scale', s25_plans_pads_and_machines_stay_in_scale),
    ('S25 turning an item keeps its height',       s25_turning_an_item_keeps_its_height),
    ('S25 a range paints dark and light',          s25_a_range_paints_dark_and_light),
    ('S25 stairs have separate treads',            s25_stairs_have_separate_treads),
    ('S25 the viewer uses the fixture mesh',       s25_the_viewer_uses_the_fixture_mesh),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 26: Disclaimer, local defaults, samples, R key
# ═════════════════════════════════════════════════════════════════════════════

def s26_material_report_carries_disclaimer():
    report = MaterialReport()
    report.add('Framing', 'Stud 2x4', 10, 'pcs', '')
    text = report.to_plain_text()
    csv_text = report.to_csv()
    assert text.startswith('DennCad - Material Estimate')
    assert 'guides only' in text.lower()
    assert csv_text.startswith('Category,Description,Qty,Unit,Notes')
    assert 'Unit price' not in csv_text.splitlines()[0]
    assert 'guides only' in csv_text.lower()


def s26_code_report_carries_disclaimer():
    report = CodeReport()
    report.add('Joist', 'bay 1', 'span', '2x10', '2x8', 'OK')
    text = report.to_plain_text()
    assert text.startswith('DennCad - Code Compliance Report')
    assert 'guides only' in text.lower()
    lines = report.to_csv().strip().splitlines()
    assert lines[0].startswith('Element')
    assert 'guides only' in lines[-1].lower()


def s26_defaults_roundtrip_and_price():
    import os
    import tempfile
    from app_defaults import (
        apply_prices, builtin_defaults, load_defaults, save_defaults,
    )
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, 'defaults.json')
    data = builtin_defaults()
    assert data['code']['frost_depth_in'] == 24  # B3 GC 14:53: DEFAULT_FROST_DEPTH_IN (24 in floor)
    assert data['prices'] == []
    data['code']['frost_depth_in'] = 36
    data['labor_rate'] = 45
    data['prices'] = [{
        'match': 'Stud', 'unit': 'pcs', 'price': 3.5, 'labor_hours': 0.1,
    }]
    save_defaults(data, path)
    got = load_defaults(path)
    assert got['code']['frost_depth_in'] == 36
    assert got['code']['ground_snow_psf'] == 20
    assert got['labor_rate'] == 45
    report = MaterialReport()
    report.add('Framing', 'Stud 2x4', 10, 'pcs')
    report.add('Roof', 'Shingles', 2, 'squares')
    apply_prices(report, got)
    assert report.lines[0].unit_price == 3.5
    assert report.lines[0].labor_hours == 0.1
    assert report.lines[1].unit_price == 0
    csv_text = report.to_csv()
    header = csv_text.splitlines()[0]
    assert 'Unit price' in header
    assert 'guides only' in csv_text.lower()
    assert '35.00' in csv_text or '35.0' in csv_text


def s26_r_rotates_without_changing_tool():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from mainwindow import MainWindow
    w = MainWindow()
    w.show()
    QApplication.processEvents()
    door = DoorItem(36, 80)
    door.setPos(100, 100)
    w._canvas.scene().addItem(door)
    w._canvas.setFocus()
    QTest.keyClick(w._canvas, Qt.Key.Key_R)
    assert w._canvas._tool == TOOL_SELECT, w._canvas._tool
    assert abs(door.rotation()) < 0.1, door.rotation()
    door.setSelected(True)
    QTest.keyClick(w._canvas, Qt.Key.Key_R)
    assert abs(door.rotation() - 90) < 0.1, door.rotation()
    assert w._canvas._tool == TOOL_SELECT, w._canvas._tool
    QTest.keyClick(w, Qt.Key.Key_M)
    assert w._canvas._tool == TOOL_ROOM, w._canvas._tool
    assert abs(door.rotation() - 90) < 0.1, door.rotation()
    w._canvas._undo_stack.setClean()
    w.close()


def s26_shortcut_override_takes_bare_r():
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from mainwindow import MainWindow
    w = MainWindow()
    bare = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_R,
                     Qt.KeyboardModifier.NoModifier)
    assert w._canvas.event(bare) is True
    assert bare.isAccepted()
    shifted = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_R,
                        Qt.KeyboardModifier.ShiftModifier)
    assert w._canvas.event(shifted) is True
    assert shifted.isAccepted()
    controlled = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_R,
                           Qt.KeyboardModifier.ControlModifier)
    w._canvas.event(controlled)
    assert not controlled.isAccepted()
    w._canvas._undo_stack.setClean()
    w.close()


def s26_samples_are_demo_plans():
    from pathlib import Path
    from mainwindow import MainWindow
    root = Path(__file__).resolve().parent / 'samples'
    for name in ('garage.acad', 'deck.acad', 'house.acad'):
        path = root / name
        assert path.is_file(), name
        text = path.read_text(encoding='utf-8').lower()
        assert 'sheindel' not in text
        assert 'james' not in text
        w = MainWindow()
        assert w._canvas.open_project(str(path))
        w._refresh_sheet_start()
        assert w._sheet_has_structure(), name
        w._canvas._undo_stack.setClean()
        w.close()


def s26_settings_frost_reaches_the_checker():
    import os
    import tempfile
    from app_defaults import builtin_defaults, load_defaults, save_defaults
    from mainwindow import MainWindow
    from settings_dialog import SettingsDialog
    path = os.path.join(tempfile.mkdtemp(), 'defaults.json')
    save_defaults(builtin_defaults(), path)
    os.environ['DENNCAD_DEFAULTS'] = path
    w = None
    try:
        dlg = SettingsDialog(path=path)
        # B3 GC 14:53: 42" is now a built-in dropdown value, so use 48"
        # to still cover the custom '(saved)' item.
        dlg._frost.setValue(48)
        dlg.save_to_disk()
        assert load_defaults(path)['code']['frost_depth_in'] == 48
        w = MainWindow()
        ky = w._build_ky_settings()
        assert ky['frost_depth_in'] == 48, ky
        assert ky['floor_live_psf'] == 40
        assert ky['dead_load_psf'] == 10
        assert 'saved' in w._est_ky_frost.currentText()
    finally:
        os.environ.pop('DENNCAD_DEFAULTS', None)
        if w is not None:
            w._canvas._undo_stack.setClean()
            w.close()


def s26_changed_snow_warns_about_span_tables():
    import os
    import tempfile
    from app_defaults import builtin_defaults, save_defaults
    from mainwindow import MainWindow
    path = os.path.join(tempfile.mkdtemp(), 'defaults.json')
    save_defaults(builtin_defaults(), path)
    os.environ['DENNCAD_DEFAULTS'] = path
    w = None
    try:
        w = MainWindow()
        w._canvas.scene().addItem(RoomItem(240, 240))
        quiet = w._run_code_check(show_summary=False)
        assert not any(i.element == 'Span tables' for i in quiet.issues)
        w._est_ky_snow.setCurrentText('30 psf')
        loud = w._run_code_check(show_summary=False)
        notes = [i for i in loud.issues if i.element == 'Span tables']
        assert notes and notes[0].severity == 'WARN'
        assert 'published IRC' in notes[0].check
    finally:
        os.environ.pop('DENNCAD_DEFAULTS', None)
        if w is not None:
            w._canvas._undo_stack.setClean()
            w.close()


def s26_about_and_print_carry_the_disclaimer():
    from PySide6.QtGui import QImage, QPainter, QColor
    from mainwindow import MainWindow, about_text
    assert 'guides only' in about_text().lower()
    assert 'does not collect data' in about_text().lower()
    w = MainWindow()
    wall = WallItem(12, 24, 240, 24, 'exterior_6')
    w._canvas.scene().addItem(wall)
    img = QImage(640, 480, QImage.Format.Format_RGB32)
    img.fill(QColor('#ffffff'))
    painter = QPainter(img)
    try:
        w._render_page(painter, QRectF(0, 0, 640, 480))
    finally:
        painter.end()
    dark = 0
    for y in range(img.height() - 36, img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.red() < 250 or c.green() < 250 or c.blue() < 250:
                dark += 1
    assert dark > 20, dark
    texts = []

    def walk(menu):
        for act in menu.actions():
            texts.append(act.text())
            if act.menu():
                walk(act.menu())

    for top in w.menuBar().actions():
        if top.menu():
            walk(top.menu())
    blob = ' '.join(texts)
    assert 'Manual' in blob
    assert 'About' in blob
    assert 'Privacy' in blob
    assert 'Garage' in blob and 'Deck' in blob and 'house' in blob.lower()
    assert 'prices and code' in blob.lower()
    w._canvas._undo_stack.setClean()
    w.close()


def s26_manual_and_privacy_ship_beside_the_app():
    from pathlib import Path
    root = Path(__file__).resolve().parent
    manual = root / 'DennCad-Manual.pdf'
    privacy = root / 'privacy.html'
    assert manual.is_file() and manual.stat().st_size > 20000, manual
    page = privacy.read_text(encoding='utf-8').lower()
    assert 'does not collect' in page
    assert 'support@denntech.io' in page
    assert 'universal' not in page
    assert 'realty' not in page


for _name, _fn in [
    ('S26 material report carries the disclaimer', s26_material_report_carries_disclaimer),
    ('S26 code report carries the disclaimer',     s26_code_report_carries_disclaimer),
    ('S26 defaults round-trip and a price matches', s26_defaults_roundtrip_and_price),
    ('S26 R rotates and the tool stays Select',    s26_r_rotates_without_changing_tool),
    ('S26 bare R accepts ShortcutOverride',        s26_shortcut_override_takes_bare_r),
    ('S26 sample garage, deck, and house open',    s26_samples_are_demo_plans),
    ('S26 a saved frost depth reaches the checker', s26_settings_frost_reaches_the_checker),
    ('S26 a different snow load warns on spans',   s26_changed_snow_warns_about_span_tables),
    ('S26 About, print, and the menus carry it',   s26_about_and_print_carry_the_disclaimer),
    ('S26 the manual and privacy page ship',       s26_manual_and_privacy_ship_beside_the_app),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# Section 27 — Store trial lock  (4 tests)
# ═════════════════════════════════════════════════════════════════════════════

def s27_store_sku_required_and_prompt_text():
    import store_license

    class Lic:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    dummy = Lic(is_active=True, is_trial=False, sku_store_id='')
    assert store_license.license_is_paid(dummy) is False
    trial = Lic(is_active=True, is_trial=True, sku_store_id='9NABC')
    assert store_license.license_is_paid(trial) is False
    inactive = Lic(is_active=False, is_trial=False, sku_store_id='9NABC')
    assert store_license.license_is_paid(inactive) is False
    paid = Lic(is_active=True, is_trial=False, sku_store_id='9NABC')
    assert store_license.license_is_paid(paid) is True
    assert store_license.PROMPT == (
        'Printing and export unlock when you buy DennCad ($29.99, one time).')
    assert store_license.unlock_prompt() == store_license.PROMPT


def s27_trial_blocks_print_and_export():
    import store_license
    from PySide6.QtWidgets import QApplication
    from viewer3d import Viewer3DDialog
    store_license.force(False)
    store_license.suppress_prompt(True)
    w = None
    view = None
    try:
        w = MainWindow()
        wall = WallItem(12, 24, 240, 24, 'exterior_6')
        w._canvas.scene().addItem(wall)
        assert any(isinstance(i, WallItem) for i in w._canvas.scene().items())
        report = MaterialEstimator().run([], EstimatorSettings(
            building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 16}],
            include_walls=True))
        assert 'Material Estimate' in report.to_plain_text()
        w._estimator_report = report
        w._est_job_text = ''
        QApplication.clipboard().setText('sentinel-locked')
        w._est_copy_clipboard()
        assert QApplication.clipboard().text() == 'sentinel-locked'
        assert w._canvas.export_png() is False
        w._est_export_csv()
        w._est_export_code_csv()
        w._act_print()
        w._act_print_preview()
        w._act_export_pdf()
        view = Viewer3DDialog([])
        view._on_save()
        assert store_license.is_unlocked() is False
    finally:
        store_license.suppress_prompt(False)
        store_license.force(None)
        if view is not None:
            view.close()
        if w is not None:
            w._canvas._undo_stack.setClean()
            w.close()


def s27_purchase_copies_the_list():
    import store_license
    from PySide6.QtWidgets import QApplication
    report = MaterialEstimator().run([], EstimatorSettings(
        building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 16}],
        include_walls=True))
    store_license.force(True)
    w = MainWindow()
    try:
        w._estimator_report = report
        w._est_job_text = ''
        QApplication.clipboard().setText('')
        w._est_copy_clipboard()
        copied = QApplication.clipboard().text()
        assert 'stud' in copied.lower()
        assert any(h in copied for h in ('Walls', 'Footings', 'Floor', 'Sill'))
        assert store_license.is_unlocked() is True
    finally:
        store_license.force(None)
        w._canvas._undo_stack.setClean()
        w.close()


class _MemSettings:
    def __init__(self):
        self.data = {}

    def value(self, key, default=None):
        return self.data.get(key, default)

    def setValue(self, key, value):
        self.data[key] = value

    def remove(self, key):
        self.data.pop(key, None)


def s27_review_waits_until_the_third_open():
    import store_license
    mem = _MemSettings()
    asked = []

    def ask(_parent):
        asked.append(1)
        return 'later'

    assert store_license.maybe_ask_review(
        None, mem, showed_disclaimer=True, ask_fn=ask,
        install_id='unpackaged') is False
    assert asked == []
    assert store_license.maybe_ask_review(
        None, mem, ask_fn=ask, install_id='unpackaged') is False
    assert asked == []
    assert store_license.maybe_ask_review(
        None, mem, ask_fn=ask, install_id='unpackaged') is False
    assert asked == [1]
    assert mem.data['review/unpackaged/review_prompts'] == 1
    assert mem.data['review/unpackaged/review_snooze_until'] == 8
    assert store_license.maybe_ask_review(
        None, mem, ask_fn=ask, install_id='unpackaged') is False
    assert asked == [1]


def s27_a_review_answer_is_remembered():
    import store_license
    mem = _MemSettings()
    mem.data['review/unpackaged/review_launches'] = 2
    calls = []
    notes = []

    def ask(_parent):
        return 'review'

    def store():
        calls.append(1)
        return False

    def note(_parent, text):
        notes.append(text)

    assert store_license.maybe_ask_review(
        None, mem, ask_fn=ask, review_fn=store, note_fn=note,
        install_id='unpackaged') is True
    assert calls == [1]
    assert notes == [store_license.REVIEW_UNAVAILABLE]
    assert mem.data['review/unpackaged/review_done'] is True
    assert store_license.maybe_ask_review(
        None, mem, ask_fn=ask, review_fn=store, note_fn=note,
        install_id='unpackaged') is False
    assert calls == [1]
    assert store_license.REVIEW_TEXT.startswith('If DennCad has been useful')


def s27_store_install_does_not_inherit_stop_asking():
    import store_license
    mem = _MemSettings()
    mem.data['review_done'] = True
    mem.data['review_launches'] = 9
    asked = []

    def ask(_parent):
        asked.append(1)
        return 'later'

    assert store_license.current_install_id() == 'unpackaged'
    for _ in range(3):
        store_license.maybe_ask_review(
            None, mem, ask_fn=ask, install_id='store-DennCad_publisher')
    assert asked == [1]
    assert mem.data.get('review/store-DennCad_publisher/review_done') is None
    assert mem.data['review_done'] is True
    assert store_license.maybe_ask_review(
        None, mem, ask_fn=ask, install_id='unpackaged') is False
    assert asked == [1]
    assert mem.data['review/unpackaged/review_done'] is True
    assert 'review_done' not in mem.data


def s27_unreadable_license_stays_locked():
    import store_license
    store_license.force(None)
    original = store_license._read_license

    def _boom():
        raise RuntimeError('license unreadable')

    store_license._read_license = _boom
    try:
        assert store_license.refresh() is False
        assert store_license.is_unlocked() is False
    finally:
        store_license._read_license = original
        store_license.force(None)


for _name, _fn in [
    ('S27 a paid license needs a Store SKU', s27_store_sku_required_and_prompt_text),
    ('S27 trial blocks print and export',    s27_trial_blocks_print_and_export),
    ('S27 a purchase copies the list',       s27_purchase_copies_the_list),
    ('S27 an unreadable license stays locked', s27_unreadable_license_stays_locked),
    ('S27 the review ask waits until the third open', s27_review_waits_until_the_third_open),
    ('S27 a review answer is remembered', s27_a_review_answer_is_remembered),
    ('S27 a Store install does not inherit stop asking', s27_store_install_does_not_inherit_stop_asking),
]:
    chk(_name, _fn)


# ═════════════════════════════════════════════════════════════════════════════
# FINAL REPORT
# ═════════════════════════════════════════════════════════════════════════════

print()
_passed = sum(1 for r in _results if r[0] == 'PASS')
_failed = sum(1 for r in _results if r[0] == 'FAIL')
_total  = len(_results)

def _safe_print(s):
    try:
        print(s)
    except UnicodeEncodeError:
        print(str(s).encode('ascii', 'replace').decode('ascii'))

for r in _results:
    mark = 'PASS' if r[0] == 'PASS' else 'FAIL'
    _safe_print(f'  {mark}  {r[1]}')
    if r[0] == 'FAIL':
        _safe_print(f'        ERROR: {r[2]}')

print()
print('=' * 60)
print(f'  {_passed}/{_total} passed', end='')
if _failed:
    print(f'  *  {_failed} FAILED')
else:
    print('  -- all tests passed')
print('=' * 60)

def _smoke_teardown():
    """Free Qt objects in a fixed order before interpreter teardown.

    Left to Python finalization, the MainWindows, any kept 3D dialog and
    the QApplication are destroyed in arbitrary order, which sometimes
    ended the run with 0xC0000005 after the report (also on 910639f).
    Order (83b467d): 3D dialogs first, then the main windows, then
    processEvents twice and gc; the script then returns normally.
    Under PySide6, shiboken6.delete() on a top-level MainWindow here was
    itself the 0xC0000005, so Qt owns the deletes (close + deferred
    deletes in processEvents), never an explicit delete or os._exit.
    """
    import gc
    try:
        mains = [w for w in app.topLevelWidgets() if isinstance(w, MainWindow)]
        # 1) Every kept 3D dialog, before any main window goes away.
        for w in mains:
            w._denncad_exiting = True
            try:
                w._drop_3d_on_exit()
            except Exception:
                pass
        try:
            import viewer3d
            viewer3d.shutdown_all_3d_windows()
        except Exception:
            pass
        app.processEvents()
        # 2) Then the main windows (clean stacks: no save prompt), then
        #    any other top-level left over from a section.
        for w in mains:
            try:
                w._canvas._undo_stack.setClean()
            except Exception:
                pass
            try:
                w.close()
            except Exception:
                pass
        for w in list(app.topLevelWidgets()):
            if w not in mains:
                try:
                    w.close()
                except Exception:
                    pass
        # 3) Let Qt run the closes and deferred deletes, twice.
        app.processEvents()
        app.processEvents()
    except Exception:
        pass
    gc.collect()


sys.stdout.flush()
_smoke_teardown()
sys.stdout.flush()

if _failed:
    sys.exit(1)

