"""
DennCad — Drawing canvas
Scene unit = 1 inch.  Grid minor = 12 in (1 ft).  Grid major = 48 in (4 ft).
Default zoom: 2 px/in  →  1 ft = 24 px on screen.
"""

import crash_log as _crash_log  # CQ-08: logged, not silent
import copy
import json
import logging
import math
import uuid

import project_io

_log = logging.getLogger('denncad.canvas')

import qt_compat  # noqa: F401  PySide6 shims; load before any item code
from PySide6.QtWidgets import (
    QGraphicsView, QGraphicsScene, QFileDialog, QMessageBox, QGraphicsItem,
    QInputDialog, QMenu,
)
from pathlib import Path as _Path

from PySide6.QtCore  import (
    Qt, QPointF, QLineF, QRectF, Signal, QEvent, QSettings, QStandardPaths,
)
from PySide6.QtGui   import (QPainter, QPen, QBrush, QColor, QImage, QPixmap,
                           QUndoStack, QUndoCommand, QPolygonF)

from items import (RoomItem, RoofItem, WallItem, DoorItem, WindowItem,
                   CasedOpeningItem, is_cased_catalog_key, cased_width_from_catalog,
                   DimensionItem, PostItem, JoistFillItem,
                   ShapeItem, LineItem, TextItem, GroupItem,
                   set_print_mode, parse_story)
from fixtures import FixtureItem


def file_dialog_geometry(parent, max_w=900, max_h=640, min_w=640, min_h=480):
    """A sane, centered rect for Open/Save dialogs (FAIL 9)."""
    from PySide6.QtCore import QRect
    host = parent.window() if parent is not None else None
    if host is not None:
        frame = host.frameGeometry()
        if frame.width() < 2 or frame.height() < 2:
            frame = host.geometry()
    else:
        frame = QRect(0, 0, 1280, 720)
    w = min(max_w, max(min_w, frame.width() - 80))
    h = min(max_h, max(min_h, frame.height() - 120))
    w = min(w, max(480, frame.width() - 40))
    h = min(h, max(360, frame.height() - 40))
    x = frame.x() + max(0, (frame.width() - w) // 2)
    y = frame.y() + max(0, (frame.height() - h) // 2)
    return QRect(int(x), int(y), int(w), int(h))



_LAST_FILE_DIR = None
_FILE_DIR_ORG = 'DennTech'
_FILE_DIR_APP = 'DennCad'
_FILE_DIR_KEY = 'last_file_dir'


def app_source_dir():
    """Folder that contains this module (the app / worktree directory)."""
    return _Path(__file__).resolve().parent


def _is_app_source_dir(path) -> bool:
    """True for the app/worktree folder or anything inside it (including samples)."""
    try:
        p = _Path(path).expanduser().resolve()
        root = app_source_dir()
        return p == root or root in p.parents
    except Exception:
        _crash_log.note_swallowed('canvas._is_app_source_dir')
        return False


def _looks_usable_dir(path) -> bool:
    try:
        p = _Path(path).expanduser()
        return bool(path) and p.is_dir() and not _is_app_source_dir(p)
    except Exception:
        _crash_log.note_swallowed('canvas._looks_usable_dir')
        return False


def remember_file_dir(path: str) -> None:
    """Remember the folder of a successfully opened or saved file."""
    global _LAST_FILE_DIR
    if not path:
        return
    try:
        folder = str(_Path(path).expanduser().resolve().parent)
    except Exception:
        _crash_log.note_swallowed('canvas.remember_file_dir')
        return
    if _is_app_source_dir(folder):
        return
    _LAST_FILE_DIR = folder
    try:
        QSettings(_FILE_DIR_ORG, _FILE_DIR_APP).setValue(_FILE_DIR_KEY, folder)
    except Exception:
        _crash_log.note_swallowed('canvas.remember_file_dir')
        pass


def default_projects_dir() -> str:
    """Documents\\DennCad, created if missing. Never the app/worktree folder."""
    docs = ''
    try:
        docs = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation)
    except Exception:
        _crash_log.note_swallowed('canvas.default_projects_dir')
        docs = ''
    base = _Path(docs) if docs else (_Path.home() / 'Documents')
    dest = base / 'DennCad'
    try:
        dest.mkdir(parents=True, exist_ok=True)
    except Exception:
        _crash_log.note_swallowed('canvas.default_projects_dir')
        pass
    if dest.is_dir() and not _is_app_source_dir(dest):
        return str(dest.resolve())
    if base.is_dir() and not _is_app_source_dir(base):
        return str(base.resolve())
    try:
        home = _Path.home()
        if home.is_dir() and not _is_app_source_dir(home):
            return str(home.resolve())
    except Exception:
        _crash_log.note_swallowed('canvas.default_projects_dir')
        pass
    return ''


def default_file_dir() -> str:
    """Last-used folder from QSettings, else Documents\\DennCad, never the app tree."""
    candidates = []
    if _LAST_FILE_DIR:
        candidates.append(_LAST_FILE_DIR)
    try:
        stored = QSettings(_FILE_DIR_ORG, _FILE_DIR_APP).value(
            _FILE_DIR_KEY, '', type=str)
        if stored:
            candidates.append(stored)
    except Exception:
        _crash_log.note_swallowed('canvas.default_file_dir')
        pass
    for c in candidates:
        if _looks_usable_dir(c):
            return str(_Path(c).expanduser().resolve())
    return default_projects_dir()


def prepare_file_dialog(parent, title, name_filter, save=False, start_dir=''):
    """Build an Open/Save dialog sized and centered over the parent window.

    Native Windows file dialogs often restore a maximized Explorer size and
    ignore Qt geometry, which put Open/Cancel under the taskbar. The Qt
    dialog is used so the size and position stick.

    The starting folder is the last-used project folder, else
    Documents\\DennCad, never the app, worktree, or samples directory.
    Only File > Sample open uses the samples folder (cq-r4 D).
    """
    folder = start_dir or default_file_dir()
    if folder and _is_app_source_dir(folder):
        folder = default_file_dir()
    dlg = QFileDialog(parent, title, folder or '', name_filter)
    dlg.setAcceptMode(
        QFileDialog.AcceptMode.AcceptSave if save
        else QFileDialog.AcceptMode.AcceptOpen)
    dlg.setFileMode(
        QFileDialog.FileMode.AnyFile if save
        else QFileDialog.FileMode.ExistingFile)
    dlg.setOption(QFileDialog.Option.DontUseNativeDialog, True)
    dlg.setWindowState(
        dlg.windowState() & ~Qt.WindowState.WindowMaximized)
    dlg.setGeometry(file_dialog_geometry(parent))
    if folder:
        dlg.setDirectory(folder)
    return dlg


def choose_file_path(parent, title, name_filter, save=False, start_dir=''):
    dlg = prepare_file_dialog(parent, title, name_filter, save, start_dir)
    if dlg.exec():
        files = dlg.selectedFiles()
        path = files[0] if files else ''
        if path:
            remember_file_dir(path)
        return path
    return ''


# ── Constants ─────────────────────────────────────────────────────────────────

GRID_MINOR  = 12    # inches (1 ft)
GRID_MAJOR  = 48    # inches (4 ft)
SNAP_IN     = 12    # default snap — 1 ft
SCENE_HALF  = 1440  # 120 ft each way  (240 ft total canvas)

# ── Tool IDs ─────────────────────────────────────────────────────────────────

TOOL_SELECT    = 'select'
TOOL_PAN       = 'pan'
TOOL_ROOM      = 'room'
TOOL_ROOF      = 'roof'
TOOL_WALL      = 'wall'
TOOL_DOOR      = 'door'
TOOL_WINDOW    = 'window'
TOOL_DIMENSION = 'dimension'
TOOL_POST      = 'post'
TOOL_JOIST     = 'joist'
TOOL_SHAPE     = 'shape'
TOOL_LINE      = 'line'
TOOL_TEXT      = 'text'
TOOL_FIXTURE   = 'fixture'

# ── Undo commands ─────────────────────────────────────────────────────────────

class _AddCmd(QUndoCommand):
    """Item is already in scene when pushed; first redo() is a no-op."""
    def __init__(self, scene, item, parent=None):
        super().__init__('Add item', parent)
        self._scene = scene
        self._item  = item
        self._first = True

    def undo(self): self._scene.removeItem(self._item)

    def redo(self):
        if self._first:
            self._first = False
            return
        self._scene.addItem(self._item)


class _DeleteCmd(QUndoCommand):
    def __init__(self, scene, items, parent=None):
        super().__init__(f'Delete {len(items)} item(s)', parent)
        self._scene = scene
        self._items = list(items)

    def undo(self):
        for item in self._items: self._scene.addItem(item)

    def redo(self):
        for item in self._items: self._scene.removeItem(item)


class _MoveCmd(QUndoCommand):
    """data: list of (item, old_QPointF, new_QPointF)"""
    def __init__(self, data, parent=None):
        super().__init__(f'Move {len(data)} item(s)', parent)
        self._data = data
        # Doors/windows moved together with their own wall go rigidly with it.
        # Their wall_id, offset and flip cannot change in such a move, so keep
        # them and put them back after every redo/undo, whatever the order.
        wall_ids = {it.item_id for it, _o, _n in data if isinstance(it, WallItem)}
        self._rigid = []
        for it, _o, _n in data:
            if (isinstance(it, (DoorItem, WindowItem)) and it.wall_id
                    and it.wall_id in wall_ids and it.parentItem() is None):
                self._rigid.append((it, it.wall_id, float(it.offset_in),
                                    bool(it._host_flip), it._host_pref))

    def _run(self, forward: bool):
        for it, *_r in self._rigid:
            it._host_rigid = True
        try:
            for item, old, new in self._data:
                item.setPos(new if forward else old)
        finally:
            for it, wid, off, flip, pref in self._rigid:
                it._host_rigid = False
                it.wall_id, it.offset_in, it._host_flip, it._host_pref = wid, off, flip, pref

    def undo(self):
        self._run(False)

    def redo(self):
        self._run(True)


class _GroupCmd(QUndoCommand):
    """Group items: redo = add group + addToGroup children; undo = removeFromGroup + remove group."""
    def __init__(self, scene, children, group, parent=None):
        super().__init__(f'Group {len(children)} item(s)', parent)
        self._scene    = scene
        self._children = children
        self._group    = group
        self._first    = True

    def undo(self):
        for child in list(self._group.childItems()):
            self._group.removeFromGroup(child)
        self._scene.removeItem(self._group)

    def redo(self):
        if self._first:
            self._first = False
            return
        self._scene.addItem(self._group)
        for child in self._children:
            self._group.addToGroup(child)


class _UngroupCmd(QUndoCommand):
    """Ungroup: redo = removeFromGroup + remove group; undo = add group + addToGroup children."""
    def __init__(self, scene, group, children, parent=None, sink=None):
        super().__init__('Ungroup', parent)
        self._scene    = scene
        self._group    = group
        self._children = children
        self._first    = True
        # Unknown-type children (CQ-07) become top-level unknown items while
        # ungrouped, so a save still writes them; undo puts them back.
        self._sink     = sink
        self._unknown  = list(getattr(group, '_unknown_children', None) or [])
        self._release_unknown()

    def _release_unknown(self):
        if self._sink is None or not self._unknown:
            return
        self._sink.extend(self._unknown)
        self._group._unknown_children = []

    def undo(self):
        self._scene.addItem(self._group)
        for child in self._children:
            self._group.addToGroup(child)
        if self._sink is not None and self._unknown:
            ids = {id(u) for u in self._unknown}
            self._sink[:] = [u for u in self._sink if id(u) not in ids]
            self._group._unknown_children = list(self._unknown)

    def redo(self):
        if self._first:
            self._first = False
            return
        for child in list(self._group.childItems()):
            self._group.removeFromGroup(child)
        self._scene.removeItem(self._group)
        self._release_unknown()


class _PropCmd(QUndoCommand):
    """Generic property change: stores apply/revert callables. First redo is a no-op."""
    def __init__(self, label: str, apply_fn, revert_fn, parent=None):
        super().__init__(label, parent)
        self._apply  = apply_fn
        self._revert = revert_fn
        self._first  = True

    def undo(self): self._revert()

    def redo(self):
        if self._first:
            self._first = False
            return
        self._apply()


FOUNDATION_KEYS = ('slab', 'crawl', 'poured', 'piers', 'grade', 'basement')


def _items_have_basement(items) -> bool:
    for d in items or ():
        if parse_story(d.get('_story', 1), 1) == 0:
            return True
        kids = d.get('children')
        if kids and _items_have_basement(kids):
            return True
    return False


def _same_file(a, b) -> bool:
    try:
        return _Path(str(a)).resolve() == _Path(str(b)).resolve()
    except OSError:
        return str(a) == str(b)


def _foundation_from_project(data) -> str | None:
    """Saved 3D foundation, or Basement when the file has basement items."""
    saved = (data or {}).get('foundation')
    if saved in FOUNDATION_KEYS:
        return saved
    items = list((data or {}).get('items') or ())
    if _items_have_basement(items):
        return 'basement'
    return None


# CP-UI-001: commands that only add, remove or (un)group items are not edits of
# a preset plan item; everything else that touches one makes it the builder's.
_PRESET_KEEP_CMDS = ('_AddCmd', '_DeleteCmd', '_GroupCmd', '_UngroupCmd', '_AutoDrawCmd')


def _cmd_items(cmd) -> list:
    """Scene items an undo command edits: its item fields, and the items its
    apply callable holds (bound self, closure cells, default args)."""
    out = []

    def take(v, depth=0):
        if isinstance(v, QGraphicsItem):
            out.append(v)
        elif depth < 2 and isinstance(v, (list, tuple, set)):
            for x in v:
                take(x, depth + 1)

    for name in ('_item', '_items', '_data', '_pairs'):
        take(getattr(cmd, name, None))
    for name in ('_apply', '_apply_fn'):
        fn = getattr(cmd, name, None)
        if fn is None:
            continue
        take(getattr(fn, '__self__', None))
        for cell in (getattr(fn, '__closure__', None) or ()):
            try:
                take(cell.cell_contents)
            except ValueError:          # empty cell
                pass
        for d in (getattr(fn, '__defaults__', None) or ()):
            take(d)
    return out


def clear_preset_tags(items) -> int:
    """Make edited preset-plan items the builder's own (CP-UI-001): clear
    _preset_plan on each, its parent groups, its children and the openings
    hosted on an edited wall, so the next preset load keeps them. Undo does not
    put the tag back. Returns how many tags were cleared."""
    seen, n = set(), 0
    todo = list(items)
    while todo:
        it = todo.pop()
        if id(it) in seen:
            continue
        seen.add(id(it))
        if getattr(it, '_preset_plan', False):
            it._preset_plan = False
            n += 1
        try:
            par = it.parentItem()
            if par is not None:
                todo.append(par)
            todo.extend(it.childItems())
            if isinstance(it, WallItem) and it.scene() is not None:
                wid = getattr(it, 'item_id', None)
                todo.extend(o for o in it.scene().items()
                            if isinstance(o, (DoorItem, WindowItem))
                            and wid and getattr(o, 'wall_id', None) == wid)
        except RuntimeError:            # C++ item already gone
            continue
    return n


class _NoticeUndoStack(QUndoStack):
    """QUndoStack that knows when a push or a macro is still running.

    A status-bar notice raised while a command is being pushed is tagged with
    the index the stack is about to reach, so the index change that finishes
    the push does not wipe it; a later undo or redo still does.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._push_depth = 0
        self._macro_depth = 0
        self._preset_hold = 0

    class _Hold:
        def __init__(self, stack):
            self._s = stack

        def __enter__(self):
            self._s._preset_hold += 1
            return self._s

        def __exit__(self, *exc):
            self._s._preset_hold -= 1
            return False

    def keeping_preset_tags(self):
        """Context: pushes inside are the preset/estimator drawing the plan,
        not builder edits, so _preset_plan tags stay (CP-UI-001)."""
        return _NoticeUndoStack._Hold(self)

    def push(self, cmd):
        if not self._preset_hold and type(cmd).__name__ not in _PRESET_KEEP_CMDS:
            try:
                clear_preset_tags(_cmd_items(cmd))
            except Exception:
                logging.getLogger(__name__).warning('preset tag clear failed', exc_info=True)
        self._push_depth += 1
        try:
            super().push(cmd)
        finally:
            self._push_depth -= 1

    def beginMacro(self, text):
        self._macro_depth += 1
        super().beginMacro(text)

    def endMacro(self):
        try:
            super().endMacro()
        finally:
            self._macro_depth -= 1

    def settling(self) -> bool:
        """True while a push or a macro has not yet moved the index."""
        return self._push_depth > 0 or self._macro_depth > 0


class CADCanvas(QGraphicsView):
    status_notice = Signal(str)   # short message for the status bar

    status_message    = Signal(str)
    selection_changed = Signal(list)    # list[QGraphicsItem]
    viewport_changed  = Signal()        # scroll or resize
    door_access_requested = Signal(object, str)   # (DoorItem, 'add_stairs' / 'remove_deck' ...)
    scale_changed     = Signal(float)   # scale_ratio updated
    layers_changed    = Signal()        # layer list modified

    def __init__(self, parent=None):
        scene = QGraphicsScene()
        scene.setSceneRect(-SCENE_HALF, -SCENE_HALF,
                           SCENE_HALF * 2, SCENE_HALF * 2)
        super().__init__(scene, parent)

        # ── state ─────────────────────────────────────────────────────────────
        self._tool         = TOOL_SELECT
        self._snap         = SNAP_IN
        self._show_grid    = True
        self._drawing      = False
        self._draw_start   = None    # QPointF (scene coords)
        self._preview      = None    # live preview item while drawing
        self.project_path  = None    # currently open file
        # ── tool parameters (set by mainwindow) ───────────────────────────────
        self._door_width      = 32    # inches (Interior default)
        self._door_height     = 80    # inches (style presets may change it)
        self._door_style      = 'interior'   # port item 6
        self._show_room_dims  = False   # port item 2: detected-room overlay (off)
        self._room_cache      = None    # (signature, rooms)
        self._door_swing      = 'left'
        self._door_direction  = 'in'
        self._opening_kind    = 'door'  # 'door' or 'cased'
        self._window_width    = 36    # inches
        self._joist_spacing   = 16.0  # inches o.c.
        self._joist_direction = 'h'   # 'h' or 'v'
        self._post_size       = 3.5   # inches
        self._wall_type       = 'interior'
        self._shape_type      = 'rect'    # 'rect' or 'ellipse'
        self._line_style      = 'solid'   # 'solid', 'dash', 'dot'
        self._text_size       = 12        # font size in points
        self._snap_enabled    = True
        self._fixture_type    = ''        # active fixture key for TOOL_FIXTURE
        self._roof_pitch      = 4         # rise per 12, for the Roof tool
        self._elev_story      = 1         # floor the next room, wall, or roof sits on
        self._stack_raise     = None      # (item, z) temporarily raised for stacked pick
        self._plan_floor      = None      # None = all floors; else 0/1/2
        self._project_foundation = None   # 3D foundation key saved in the .acad
        self._elev_floor_in   = 0.0       # floor or wall base; 0 is the first floor
        self._elev_wall_in    = 0.0       # 0 uses the building ceiling
        self._elev_plate_in   = 0.0       # 0 follows the walls
        self._elev_peak_in    = 0.0       # 0 follows the pitch
        self._roof_ridge      = 'y'       # 'y' spans the width, 'x' spans the depth
        self._undo_stack      = _NoticeUndoStack(self)
        self._move_origins: dict = {}
        # ── layers ───────────────────────────────────────────────────────────
        self._layers: list[dict] = [{'name': 'Layer 0', 'visible': True, 'locked': False}]
        self._active_layer: int  = 0        # ── page / scale ──────────────────────────────────────────────────────
        self.scale_ratio        = 48    # 1/4" = 1ft  (scene_in * ratio = page_in)
        self._paper_phys_w      = 8.5   # physical paper width  (inches)
        self._paper_phys_h      = 11.0  # physical paper height (inches)
        self._show_page_boundary = False

        # ── estimator settings (read by mainwindow estimator dock) ────────────
        self._est_post_spacing_x    = 8.0    # ft
        self._est_post_spacing_y    = 8.0    # ft
        self._est_post_height       = 3.0    # ft above grade
        self._est_joist_size        = '2x10'
        self._est_beam_size         = '3x10'
        self._est_decking_type      = 'deck_board'   # 'deck_board' | 'plywood'
        self._est_deck_board_width  = 5.5            # actual inches (5/4×6)
        self._est_waste_pct         = 10.0           # %
        self._est_stud_spacing      = 16             # inches o.c.
        self._est_stud_size         = '2x4'          # '2x4' | '2x6'
        self._est_plate_count       = 2              # top plates
        self._est_ceiling_ht        = 8.0            # ft
        self._est_roof_pitch        = 4              # in/12
        self._est_rafter_spacing    = 16             # inches o.c.
        self._est_footing_dia       = 12             # inches
        self._est_footing_depth     = 42             # inches
        self._est_surface_mode      = 'walls'        # 'walls' | 'rails'
        self._est_include_hardware  = True
        self._est_include_concrete  = True
        self._est_include_roof      = False
        self._est_include_finish    = False
        self._est_include_electrical = False
        self._est_stock_lengths     = [8, 10, 12, 16]

        # ── view settings ─────────────────────────────────────────────────────
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(
            QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QBrush(QColor('#0a0a0a')))
        self.setViewportUpdateMode(
            QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)

        # default zoom: 2 px/in
        self.scale(2.0, 2.0)
        self.centerOn(0, 0)

        def _on_sel_changed(_self=self, _scene=scene):
            try:
                _self.selection_changed.emit(_scene.selectedItems())
            except RuntimeError:
                pass  # C++ object deleted during teardown
        scene.selectionChanged.connect(_on_sel_changed)

    # ── Tool ──────────────────────────────────────────────────────────────────

    def set_tool(self, tool: str):
        self._tool = tool
        if tool == TOOL_SELECT:
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
            self.setCursor(Qt.CursorShape.ArrowCursor)
        elif tool == TOOL_PAN:
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.setCursor(Qt.CursorShape.CrossCursor)

    def toggle_grid(self, visible: bool | None = None):
        """Show/hide the grid.  Omit `visible` to toggle."""
        if visible is None:
            self._show_grid = not self._show_grid
        else:
            self._show_grid = bool(visible)
        self.scene().update()

    # ── Coordinate helpers ────────────────────────────────────────────────────

    def _nearest_wall_hit(self, pt: QPointF, reach: float = 36.0):
        """Closest point on a wall within ``reach`` inches, or None.

        Returns (qx, qy, ux, uy, length, x1, y1) with ux, uy the unit
        direction of the wall.
        """
        best = None
        best_d = float(reach)
        for item in self.scene().items():
            if item is self._preview or not isinstance(item, WallItem):
                continue
            ln = item.line()
            p = item.pos()
            x1 = p.x() + ln.x1()
            y1 = p.y() + ln.y1()
            x2 = p.x() + ln.x2()
            y2 = p.y() + ln.y2()
            dx, dy = x2 - x1, y2 - y1
            length = math.hypot(dx, dy)
            if length < 6.0:
                continue
            t = ((pt.x() - x1) * dx + (pt.y() - y1) * dy) / (length * length)
            t = max(0.0, min(1.0, t))
            qx, qy = x1 + t * dx, y1 + t * dy
            dist = math.hypot(pt.x() - qx, pt.y() - qy)
            if dist < best_d:
                best_d = dist
                best = (qx, qy, dx / length, dy / length, length, x1, y1, item)
        return best

    def _place_opening_on_wall(self, item, hit, width: float):
        """Sit an opening on the wall, centered on the closest point."""
        _qx, _qy, ux, uy, length, x1, y1 = hit[:7]
        along = (_qx - x1) * ux + (_qy - y1) * uy
        start = along - width / 2.0
        start = max(0.0, min(start, max(0.0, length - width)))
        hx = x1 + ux * start
        hy = y1 + uy * start
        hosted = isinstance(item, (DoorItem, WindowItem))
        if hosted:
            item.detach_from_wall()       # re-seat below; no slide on the old host
        if isinstance(item, (DoorItem, CasedOpeningItem)):
            item.setPos(hx, hy)
            item.setRotation(math.degrees(math.atan2(uy, ux)))
            if isinstance(item, CasedOpeningItem):
                wall = hit[7] if len(hit) > 7 else None
                if wall is not None:
                    item.prepareGeometryChange()
                    item.wall_thickness_in = wall.thickness_in()
                    item._refresh_host_walls()
        elif isinstance(item, WindowItem):
            item.setPos(hx, hy)
            item.dx = ux * width
            item.dy = uy * width
            item.prepareGeometryChange()
            item.update()
        wall = hit[7] if len(hit) > 7 else None
        if hosted and wall is not None:
            # Wall-hosted (wall_hosting.py): the opening now follows this wall.
            item.bind_to_wall(wall, start, False)

    def bind_openings_in_place(self, items=None) -> int:
        """Host free doors/windows that already sit on a wall, without moving them.

        Openings loaded with a wall_id keep it if that wall exists and still
        lines up; otherwise they are left free. Returns how many were bound.
        """
        from wall_hosting import OpeningHost, aligned_with, bind_in_place, is_flipped
        sc = self.scene()
        walls = [w for w in sc.items()
                 if isinstance(w, WallItem) and w.parentItem() is None
                 and w is not self._preview]
        by_id = {w.item_id: w for w in walls}
        geoms = [w.host_geom() for w in walls]
        pool = sc.items() if items is None else items
        bound = 0
        for op in pool:
            if not isinstance(op, (DoorItem, WindowItem)) or op.parentItem() is not None:
                continue
            if op.wall_id:
                wall = by_id.get(op.wall_id)
                geom = wall.host_geom() if wall is not None else None
                if geom is None or not aligned_with(op._host_angle(), geom):
                    op.detach_from_wall()
                else:
                    op._host_flip = is_flipped(op._host_angle(), geom)
                continue
            res = bind_in_place(OpeningHost.from_item_dict(op.to_dict()), geoms)
            if res:
                host, flipped = res
                op.bind_to_wall(by_id[host.wall_id], host.offset_in, flipped)
                bound += 1
        return bound

    def _snap_pt(self, pt: QPointF) -> QPointF:
        if not self._snap_enabled:
            return pt
        s = self._snap
        return QPointF(round(pt.x() / s) * s, round(pt.y() / s) * s)

    def _fmt_pos(self, pt: QPointF) -> str:
        def _fi(v):
            total = int(round(abs(v)))
            sign  = '-' if v < 0 else ' '
            return f"{sign}{total // 12}'-{total % 12:02d}\""
        scale_str = f'  [{self.scale_ratio}:1 scale]'
        return f"X: {_fi(pt.x())}   Y: {_fi(pt.y())}{scale_str}"

    # ── Detected rooms (port item 2, room_detect.py) ───────────────────────────

    def set_show_room_dims(self, on: bool) -> None:
        """Show clear-inside room areas and side lengths found from the walls.

        Derived only: nothing is added to the scene or saved.
        """
        self._show_room_dims = bool(on)
        self._room_cache = None
        self.viewport().update()

    def _room_wall_segs(self):
        from room_detect import WallSeg
        segs = []
        for it in self.scene().items():
            if not isinstance(it, WallItem) or not it.isVisible():
                continue
            ln = it.line()
            a = it.mapToScene(ln.p1())
            b = it.mapToScene(ln.p2())
            if QLineF(a, b).length() < 0.5:
                continue
            segs.append(WallSeg(
                id=str(it.item_id),
                a=(round(a.x(), 4), round(a.y(), 4)),
                b=(round(b.x(), 4), round(b.y(), 4)),
                t=float(it.thickness_in()),
                story=parse_story(getattr(it, 'story', 1), 1)))
        segs.sort(key=lambda w: w.id)
        return segs

    MIN_LABEL_ROOM_SQFT = 10.0   # smaller closed loops (closets, slivers) get no tags

    def _detect(self):
        """(rooms, outward-by-wall-id) found from the visible walls, cached per geometry."""
        from room_detect import detect_by_story
        segs = self._room_wall_segs()
        sig = tuple((w.id, w.a, w.b, w.t, w.story) for w in segs)
        if self._room_cache is not None and self._room_cache[0] == sig:
            return self._room_cache[1], self._room_cache[2]
        rooms, outward = [], {}
        try:
            for _story, det in sorted(detect_by_story(segs).items()):
                rooms.extend(det.rooms)
                for run in det.exterior:
                    ox, oy = outward.get(run.wall_id, (0.0, 0.0))
                    outward[run.wall_id] = (ox + run.outward[0] * run.length_in,
                                            oy + run.outward[1] * run.length_in)
        except Exception:
            _crash_log.note_swallowed('canvas.CADCanvas._detect')
            rooms, outward = [], {}
        self._room_cache = (sig, rooms, outward)
        return rooms, outward

    def detected_rooms(self) -> list:
        """Rooms found from the visible walls, all stories, cached per geometry."""
        return self._detect()[0]

    def wall_outward(self, wall_id):
        """Unit normal pointing away from the building for a wall, or None."""
        ox, oy = self._detect()[1].get(str(wall_id), (0.0, 0.0))
        n = math.hypot(ox, oy)
        return (ox / n, oy / n) if n > 1e-6 else None

    @staticmethod
    def _room_label_point(points):
        n = len(points)
        a = cx = cy = 0.0
        for i in range(n):
            x0, y0 = points[i]
            x1, y1 = points[(i + 1) % n]
            cr = x0 * y1 - x1 * y0
            a += cr
            cx += (x0 + x1) * cr
            cy += (y0 + y1) * cr
        if abs(a) > 1e-9:
            cx, cy = cx / (3 * a), cy / (3 * a)
        else:
            cx = sum(p[0] for p in points) / n
            cy = sum(p[1] for p in points) / n

        def inside(px, py):
            c = False
            for i in range(n):
                (ax, ay), (bx, by) = points[i], points[(i + 1) % n]
                if (ay > py) != (by > py) and px < (bx - ax) * (py - ay) / ((by - ay) or 1e-18) + ax:
                    c = not c
            return c

        if inside(cx, cy):
            return cx, cy
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        best, best_d = (cx, cy), -1.0
        for i in range(1, 12):
            for j in range(1, 12):
                px = min(xs) + (max(xs) - min(xs)) * i / 12
                py = min(ys) + (max(ys) - min(ys)) * j / 12
                if not inside(px, py):
                    continue
                d = min(math.hypot(px - x, py - y) for x, y in points)
                if d > best_d:
                    best, best_d = (px, py), d
        return best

    @staticmethod
    def _tag_rect(text, cx, cy):
        """Where items._lbl puts a tag: centred on cx, text baseline at cy."""
        w = len(text) * 5.2 + 8
        return QRectF(cx - w / 2, cy - 12, w, 14)

    def room_label_plan(self):
        """[(text, cx, cy)] for the room overlay with no two tags overlapping.

        Rooms under MIN_LABEL_ROOM_SQFT get none. Side tags sit inside their
        room, pushed away from the wall until clear of the other tags and of
        the walls' own length tags.
        """
        from room_detect import format_ft_in
        from items import _ft
        rooms = [r for r in self.detected_rooms()
                 if r.area_sqft >= self.MIN_LABEL_ROOM_SQFT and len(r.points) >= 3]
        taken = []
        from items import RoomItem, DimensionItem
        for it in self.scene().items():
            if not getattr(it, 'isVisible', lambda: True)():
                continue
            if isinstance(it, WallItem):
                x1, y1, x2, y2 = it.scene_line()
                ln = math.hypot(x2 - x1, y2 - y1)
                if ln > 1:
                    taken.append(self._tag_rect(_ft(ln / 12), (x1 + x2) / 2,
                                                (y1 + y2) / 2 - 6))
            elif isinstance(it, RoomItem):
                r = it.rect()
                p = it.pos()
                cx = p.x() + r.x() + r.width() / 2
                cy = p.y() + r.y() + r.height() / 2
                if it.label:
                    taken.append(self._tag_rect(it.label, cx, cy))
                taken.append(self._tag_rect(
                    f'{_ft(r.width() / 12)} × {_ft(r.height() / 12)}',
                    p.x() + r.x() + r.width() / 2,
                    p.y() + r.y() + r.height() - 4))
            elif isinstance(it, DimensionItem):
                L = math.hypot(it.dx, it.dy)
                if L > 0.1:
                    ux, uy = -it.dy / L, it.dx / L
                    mid = it.mapToScene(QPointF(
                        it.dx / 2 + ux * it.offset,
                        it.dy / 2 + uy * it.offset))
                    taken.append(self._tag_rect(_ft(L / 12), mid.x(), mid.y() - 4))
        plan = []

        def put(text, cx, cy, tries=((0, 0),)):
            for dx, dy in tries:
                r = self._tag_rect(text, cx + dx, cy + dy)
                if not any(r.intersects(t) for t in taken):
                    taken.append(r)
                    plan.append((text, cx + dx, cy + dy))
                    return True
            return False

        for r in sorted(rooms, key=lambda r: -r.area_sqft):
            cx, cy = self._room_label_point(r.points)
            put(f'{r.area_sqft:,.0f} sq ft', cx, cy,
                ((0, 0), (0, 14), (0, -14), (0, 28), (0, -28),
                 (20, 0), (-20, 0), (0, 42), (0, -42)))
        for r in rooms:
            cx, cy = self._room_label_point(r.points)
            for s in r.sides:
                (ax, ay), (bx, by) = s.inner_a, s.inner_b
                L = math.hypot(bx - ax, by - ay)
                if L < 24:
                    continue
                mx, my = (ax + bx) / 2, (ay + by) / 2
                dx, dy = cx - mx, cy - my
                d = math.hypot(dx, dy) or 1.0
                ux, uy = dx / d, dy / d
                text = format_ft_in(L)
                tw = len(text) * 5.2 + 8
                tries = []
                for k in (10, 24, 38):
                    # Push farther in along the room's inward direction; a
                    # vertical side needs half the tag width to clear the wall.
                    step = min(k + abs(ux) * tw / 2, d)
                    tries.append((ux * step, uy * step + 4))
                put(text, mx, my, tries)
        return plan

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        if not getattr(self, '_show_room_dims', False):
            return
        from items import _lbl
        rooms = [r for r in self.detected_rooms()
                 if r.area_sqft >= self.MIN_LABEL_ROOM_SQFT]
        if not rooms:
            return
        painter.save()
        pen = QPen(QColor('#7fd4a0'), 0, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(QColor(127, 212, 160, 28))
        for r in rooms:
            poly = QPolygonF([QPointF(x, y) for x, y in r.points])
            if not poly.boundingRect().intersects(rect):
                continue
            painter.drawPolygon(poly)
        for text, cx, cy in self.room_label_plan():
            _lbl(painter, text, cx, cy)
        painter.restore()

    # ── Grid ──────────────────────────────────────────────────────────────────

    def drawBackground(self, painter, rect):
        super().drawBackground(painter, rect)
        if not self._show_grid:
            return

        def _grid(step, color):
            pen = QPen(color, 0)
            painter.setPen(pen)
            x = float(int(rect.left()  / step) * step)
            y = float(int(rect.top()   / step) * step)
            while x <= rect.right()  + step:
                painter.drawLine(QLineF(x, rect.top(),    x, rect.bottom()))
                x += step
            while y <= rect.bottom() + step:
                painter.drawLine(QLineF(rect.left(), y, rect.right(), y))
                y += step

        _grid(GRID_MINOR, QColor('#1a1a1a'))
        _grid(GRID_MAJOR, QColor('#2a2a2a'))

        # origin cross (dashed)
        pen = QPen(QColor('#3a3a3a'), 0)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawLine(QLineF(rect.left(),  0, rect.right(),  0))
        painter.drawLine(QLineF(0, rect.top(), 0, rect.bottom()))

        # Page boundary
        if self._show_page_boundary:
            pw = self._paper_phys_w * self.scale_ratio
            ph = self._paper_phys_h * self.scale_ratio
            page_pen = QPen(QColor('#7090cc'), 0)
            page_pen.setCosmetic(True)
            page_pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(page_pen)
            painter.setBrush(QBrush(QColor(255, 255, 255, 12)))
            painter.drawRect(QRectF(0, 0, pw, ph))
            painter.setBrush(Qt.BrushStyle.NoBrush)

    # ── Mouse events ──────────────────────────────────────────────────────────

    def _apply_draw_elev(self, item):
        """Stamp the Design-tab elevation onto a room, wall, or roof."""
        story = parse_story(getattr(self, '_elev_story', 1), 1)
        if hasattr(item, 'story'):
            item.story = story
        floor = float(getattr(self, '_elev_floor_in', 0) or 0)
        if hasattr(item, 'elev_in'):
            item.elev_in = floor if (floor > 0.5 or story != 1) else None
        kind = getattr(item, 'item_type', '')
        if kind == 'wall':
            ht = float(getattr(self, '_elev_wall_in', 0) or 0)
            item.height_in = ht if ht > 1.0 else None
        if kind == 'roof':
            plate = float(getattr(self, '_elev_plate_in', 0) or 0)
            peak = float(getattr(self, '_elev_peak_in', 0) or 0)
            item.plate_in = plate if plate > 1.0 else None
            item.peak_in = peak if peak > 1.0 else None
            item.ridge = getattr(self, '_roof_ridge', 'y') or 'y'

    def mousePressEvent(self, event):
        # middle-mouse pan
        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan_last = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        if self._tool == TOOL_SELECT:
            if (event.button() == Qt.MouseButton.LeftButton
                    and self.itemAt(event.pos()) is None):
                # Drag on empty space → pan the canvas
                self._sel_pan_last = event.position()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return
            if event.button() == Qt.MouseButton.LeftButton:
                mods = event.modifiers()
                multi = bool(mods & (Qt.KeyboardModifier.ControlModifier
                                     | Qt.KeyboardModifier.ShiftModifier))
                if not multi:
                    stack = self._selectable_stack(event.pos())
                    pick = self._pick_stacked_item(stack)
                    if pick is not None:
                        self._stack_raise = (pick, pick.zValue())
                        pick.setZValue(1_000_000.0)
            self._move_origins = {}
            super().mousePressEvent(event)
            # Record positions after Qt selects item(s), before any drag
            self._move_origins = {i: i.pos() for i in self.scene().selectedItems()}
            return

        if event.button() == Qt.MouseButton.LeftButton:
            pt = self._snap_pt(self.mapToScene(event.position().toPoint()))
            self._drawing    = True
            self._draw_start = pt

            if self._tool == TOOL_ROOM:
                self._preview = RoomItem(0, 0)
                self._apply_draw_elev(self._preview)
                self._preview.setPos(pt)
                self._preview.setOpacity(0.60)
                self.scene().addItem(self._preview)

            elif self._tool == TOOL_ROOF:
                self._preview = RoofItem(0, 0, self._roof_pitch)
                self._apply_draw_elev(self._preview)
                self._preview.setPos(pt)
                self._preview.setOpacity(0.70)
                self.scene().addItem(self._preview)

            elif self._tool == TOOL_WALL:
                self._preview = WallItem(pt.x(), pt.y(), pt.x(), pt.y(),
                                         self._wall_type)
                self._apply_draw_elev(self._preview)
                self._preview.setOpacity(0.60)
                self.scene().addItem(self._preview)

            elif self._tool == TOOL_DOOR:
                if getattr(self, '_opening_kind', 'door') == 'cased':
                    self._preview = CasedOpeningItem(self._door_width)
                else:
                    self._preview = DoorItem(self._door_width,
                                             getattr(self, '_door_height', 80))
                    self._preview.set_style(
                        getattr(self, '_door_style', 'interior'),
                        getattr(self, '_door_swing', 'left'),
                        getattr(self, '_door_direction', 'in'))
                self._preview.setPos(pt)
                self._preview.setOpacity(0.60)
                self.scene().addItem(self._preview)
                hit = self._nearest_wall_hit(pt)
                if hit:
                    width = (self._preview.width_in
                             if isinstance(self._preview, CasedOpeningItem)
                             else self._preview.door_width)
                    self._place_opening_on_wall(self._preview, hit, width)

            elif self._tool == TOOL_WINDOW:
                self._preview = WindowItem(self._window_width, 0)
                self._preview.setPos(pt)
                self._preview.setOpacity(0.60)
                self.scene().addItem(self._preview)
                hit = self._nearest_wall_hit(pt)
                if hit:
                    self._place_opening_on_wall(
                        self._preview, hit, float(self._window_width))

            elif self._tool == TOOL_DIMENSION:
                self._preview = DimensionItem(0, 0)
                self._preview.setPos(pt)
                self._preview.setOpacity(0.65)
                self.scene().addItem(self._preview)

            elif self._tool == TOOL_POST:
                # Click-to-place: no drag; place immediately
                post = PostItem(self._post_size)
                post.setPos(pt)
                self.scene().addItem(post)
                post._layer_idx = self._active_layer
                self._undo_stack.push(_AddCmd(self.scene(), post))
                self._drawing = False   # no drag phase

            elif self._tool == TOOL_JOIST:
                self._preview = JoistFillItem(
                    0, 0, self._joist_spacing, self._joist_direction)
                self._preview.setPos(pt)
                self._preview.setOpacity(0.75)
                self.scene().addItem(self._preview)

            elif self._tool == TOOL_SHAPE:
                self._preview = ShapeItem(0, 0, self._shape_type)
                self._preview.setPos(pt)
                self._preview.setOpacity(0.65)
                self.scene().addItem(self._preview)

            elif self._tool == TOOL_LINE:
                # 1-inch snap for precise fractional measurements
                raw  = self.mapToScene(event.position().toPoint())
                pt1  = QPointF(round(raw.x()), round(raw.y())) if self._snap_enabled else raw
                self._preview = LineItem(pt1.x(), pt1.y(), pt1.x(), pt1.y(),
                                         style=self._line_style)
                self._preview.setOpacity(0.65)
                self.scene().addItem(self._preview)

            elif self._tool == TOOL_TEXT:
                text, ok = QInputDialog.getText(self, 'Add Text', 'Enter label:')
                if ok and text.strip():
                    item = TextItem(text.strip(), self._text_size)
                    item.setPos(pt)
                    self.scene().addItem(item)
                    item._layer_idx = self._active_layer
                    self._undo_stack.push(_AddCmd(self.scene(), item))
                self._drawing = False

            elif self._tool == TOOL_FIXTURE and self._fixture_type:
                if is_cased_catalog_key(self._fixture_type):
                    width = cased_width_from_catalog(
                        self._fixture_type, self._door_width)
                    self._preview = CasedOpeningItem(width)
                    self._preview.setPos(pt)
                    self._preview.setOpacity(0.60)
                    self.scene().addItem(self._preview)
                    hit = self._nearest_wall_hit(pt)
                    if hit:
                        self._place_opening_on_wall(
                            self._preview, hit, self._preview.width_in)
                    # Keep _drawing True so release commits like a door.
                else:
                    item = FixtureItem(self._fixture_type)
                    item.setPos(pt)
                    item._layer_idx = self._active_layer
                    self.scene().addItem(item)
                    self._undo_stack.push(_AddCmd(self.scene(), item))
                    self._drawing = False

            event.accept()

    def mouseMoveEvent(self, event):
        # select-mode left-drag pan (empty space)
        if (hasattr(self, '_sel_pan_last')
                and event.buttons() & Qt.MouseButton.LeftButton):
            delta = event.position() - self._sel_pan_last
            self._sel_pan_last = event.position()
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - int(delta.x()))
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - int(delta.y()))
            event.accept()
            return

        # middle-mouse pan
        if (hasattr(self, '_pan_last')
                and event.buttons() & Qt.MouseButton.MiddleButton):
            delta = event.position() - self._pan_last
            self._pan_last = event.position()
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - int(delta.x()))
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - int(delta.y()))
            event.accept()
            return

        pt = self._snap_pt(self.mapToScene(event.position().toPoint()))
        self.status_message.emit(self._fmt_pos(pt))

        if self._drawing and self._preview:
            s = self._draw_start
            if self._tool in (TOOL_ROOM, TOOL_ROOF):
                x = min(s.x(), pt.x())
                y = min(s.y(), pt.y())
                w = abs(pt.x() - s.x())
                h = abs(pt.y() - s.y())
                self._preview.setPos(x, y)
                self._preview.setRect(0, 0, w, h)
                if self._tool == TOOL_ROOF:
                    self._preview.pitch = self._roof_pitch
            elif self._tool == TOOL_WALL:
                ln = self._preview.line()
                self._preview.setLine(ln.x1(), ln.y1(), pt.x(), pt.y())

            elif (self._tool == TOOL_DOOR
                    or isinstance(self._preview, CasedOpeningItem)):
                hit = self._nearest_wall_hit(pt)
                width = (self._preview.width_in
                         if isinstance(self._preview, CasedOpeningItem)
                         else self._preview.door_width)
                if hit:
                    self._place_opening_on_wall(self._preview, hit, width)
                else:
                    if isinstance(self._preview, DoorItem):
                        self._preview.detach_from_wall()
                    dx = pt.x() - self._draw_start.x()
                    dy = pt.y() - self._draw_start.y()
                    if math.hypot(dx, dy) > 1:
                        self._preview.setRotation(
                            math.degrees(math.atan2(dy, dx)))

            elif self._tool == TOOL_WINDOW:
                hit = self._nearest_wall_hit(pt)
                if hit:
                    self._place_opening_on_wall(
                        self._preview, hit, float(self._window_width))
                else:
                    self._preview.detach_from_wall()
                    # Keep the preset width; drag only sets direction/angle
                    dx = pt.x() - self._draw_start.x()
                    dy = pt.y() - self._draw_start.y()
                    L  = math.hypot(dx, dy)
                    if L > 1:
                        w = float(self._window_width)
                        self._preview.dx = w * dx / L
                        self._preview.dy = w * dy / L
                        self._preview.prepareGeometryChange()
                        self._preview.update()

            elif self._tool == TOOL_DIMENSION:
                rel = pt - self._draw_start
                self._preview.dx = rel.x()
                self._preview.dy = rel.y()
                self._preview.prepareGeometryChange()
                self._preview.update()

            elif self._tool == TOOL_JOIST:
                s = self._draw_start
                x = min(s.x(), pt.x())
                y = min(s.y(), pt.y())
                self._preview.setPos(x, y)
                self._preview.w = abs(pt.x() - s.x())
                self._preview.h = abs(pt.y() - s.y())
                self._preview.prepareGeometryChange()
                self._preview.update()

            elif self._tool == TOOL_SHAPE:
                s = self._draw_start
                x = min(s.x(), pt.x())
                y = min(s.y(), pt.y())
                self._preview.setPos(x, y)
                self._preview.w = abs(pt.x() - s.x())
                self._preview.h = abs(pt.y() - s.y())
                self._preview.prepareGeometryChange()
                self._preview.update()

            elif self._tool == TOOL_LINE:
                # 1-inch snap so fractional inch measurements are visible while drawing
                raw_pt = self.mapToScene(event.position().toPoint())
                pt_ln  = QPointF(round(raw_pt.x()), round(raw_pt.y())) if self._snap_enabled else raw_pt
                ln = self._preview.line()
                self._preview.setLine(ln.x1(), ln.y1(), pt_ln.x(), pt_ln.y())

        if self._tool == TOOL_SELECT:
            super().mouseMoveEvent(event)
        else:
            event.accept()

    def _selectable_stack(self, view_pos):
        """Selectable scene items under a view position, topmost first."""
        out = []
        for it in self.items(view_pos):
            if it.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable:
                out.append(it)
        return out

    def _pick_stacked_item(self, stack):
        """Prefer the room on the shown floor; on All floors, topmost then cycle."""
        rooms = [it for it in stack if isinstance(it, (RoomItem, RoofItem))]
        if len(rooms) < 2:
            return None
        # A tighter item (wall, door, handle) on top keeps the default hit.
        if stack and not isinstance(stack[0], (RoomItem, RoofItem)):
            return None
        want = getattr(self, '_plan_floor', None)
        selected = [it for it in rooms if it.isSelected()]
        if want is None:
            # All floors: first click keeps the topmost; a repeat click cycles.
            if len(selected) == 1 and selected[0] in rooms:
                return rooms[(rooms.index(selected[0]) + 1) % len(rooms)]
            return None
        want = parse_story(want, 1)
        preferred = [
            it for it in rooms
            if parse_story(getattr(it, 'story', 1), 1) == want
        ]
        if preferred:
            if len(selected) == 1 and selected[0] in preferred and len(preferred) > 1:
                return preferred[(preferred.index(selected[0]) + 1) % len(preferred)]
            return preferred[0]
        if len(selected) == 1 and selected[0] in rooms:
            return rooms[(rooms.index(selected[0]) + 1) % len(rooms)]
        return None

    def _restore_stack_raise(self):
        saved = getattr(self, '_stack_raise', None)
        if saved is None:
            return
        self._stack_raise = None
        item, z = saved
        try:
            if item.scene() is not None:
                item.setZValue(z)
        except Exception:
            _crash_log.note_swallowed('canvas.CADCanvas._restore_stack_raise')
            pass

    def mouseReleaseEvent(self, event):
        self._restore_stack_raise()
        # end select-mode left-drag pan
        if (event.button() == Qt.MouseButton.LeftButton
                and hasattr(self, '_sel_pan_last')):
            del self._sel_pan_last
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return

        if event.button() == Qt.MouseButton.MiddleButton:
            if self._tool == TOOL_SELECT:
                self.setCursor(Qt.CursorShape.ArrowCursor)
            elif self._tool == TOOL_PAN:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.setCursor(Qt.CursorShape.CrossCursor)
            if hasattr(self, '_pan_last'):
                del self._pan_last
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton and self._drawing:
            keep = False
            if self._preview:
                if self._tool in (TOOL_ROOM, TOOL_ROOF):
                    r    = self._preview.rect()
                    keep = r.width() >= self._snap and r.height() >= self._snap
                elif self._tool == TOOL_WALL:
                    keep = self._preview.line().length() >= self._snap

                elif self._tool == TOOL_DOOR or isinstance(self._preview, CasedOpeningItem):
                    keep = True   # single-click placement

                elif self._tool == TOOL_WINDOW:
                    keep = True   # click-to-place at preset width

                elif self._tool == TOOL_DIMENSION:
                    keep = math.hypot(
                        self._preview.dx, self._preview.dy) >= self._snap

                elif self._tool == TOOL_JOIST:
                    keep = (self._preview.w >= self._snap and
                            self._preview.h >= self._snap)

                elif self._tool == TOOL_SHAPE:
                    keep = (self._preview.w >= self._snap and
                            self._preview.h >= self._snap)

                elif self._tool == TOOL_LINE:
                    keep = self._preview.line().length() >= self._snap

                if keep:
                    self._preview._layer_idx = self._active_layer
                    self._preview.setOpacity(1.0)
                    if isinstance(self._preview, CasedOpeningItem):
                        self._preview._refresh_host_walls()
                    self._undo_stack.push(_AddCmd(self.scene(), self._preview))
                    if self._tool == TOOL_LINE:
                        self.set_tool(TOOL_SELECT)
                else:
                    self.scene().removeItem(self._preview)

            self._preview    = None
            self._drawing    = False
            self._draw_start = None
            event.accept()
            return

        if self._tool == TOOL_SELECT:
            super().mouseReleaseEvent(event)
            if self._move_origins:
                moved = [
                    (item, old, item.pos())
                    for item, old in self._move_origins.items()
                    if abs(item.pos().x()-old.x()) + abs(item.pos().y()-old.y()) > 0.01
                ]
                if moved:
                    self._undo_stack.push(_MoveCmd(moved))
                self._move_origins = {}

    def scrollContentsBy(self, dx: int, dy: int):
        super().scrollContentsBy(dx, dy)
        self.viewport_changed.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.viewport_changed.emit()

    def mouseDoubleClickEvent(self, event):
        """Double-click a RoomItem or JoistFillItem to rename it."""
        if self._tool != TOOL_SELECT:
            super().mouseDoubleClickEvent(event)
            return
        item = self.itemAt(event.pos())
        if item is None:
            super().mouseDoubleClickEvent(event)
            return
        if isinstance(item, RoomItem):
            name, ok = QInputDialog.getText(
                self, 'Room Label',
                'Enter a name for this room/section:',
                text=item.label)
            if ok:
                new = name.strip()
                old = item.label
                if new != old:
                    def _a(it=item, v=new):
                        it.label = v; it.update()
                    def _r(it=item, v=old):
                        it.label = v; it.update()
                    _a()
                    self._undo_stack.push(_PropCmd('Rename room', _a, _r))
            event.accept()
            return
        if isinstance(item, JoistFillItem):
            cur = getattr(item, 'label', '')
            name, ok = QInputDialog.getText(
                self, 'Section Label',
                'Enter a name for this joist area/section:',
                text=cur)
            if ok:
                new = name.strip()
                old = cur
                if new != old:
                    def _a(it=item, v=new):
                        it.label = v; it.update()
                    def _r(it=item, v=old):
                        it.label = v; it.update()
                    _a()
                    self._undo_stack.push(_PropCmd('Rename section', _a, _r))
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        """Right-click context menu."""
        scene_pt = self.mapToScene(event.pos())
        selected = self.scene().selectedItems()

        menu = QMenu(self)

        act_add_text = menu.addAction('Add Text Here')

        # Exterior access on a selected door (or the door under the cursor).
        from items import DoorItem as _Door
        door = None
        if len(selected) == 1 and isinstance(selected[0], _Door):
            door = selected[0]
        else:
            under = self.itemAt(event.pos())
            if isinstance(under, _Door):
                door = under
        door_acts = {}
        if door is not None:
            menu.addSeparator()
            have = door.access.get('access', 'none')
            for what in ('stairs', 'porch', 'deck'):
                if have == what:
                    door_acts[menu.addAction(f'Remove exterior {what}')] = f'remove_{what}'
                else:
                    door_acts[menu.addAction(f'Add exterior {what}')] = f'add_{what}'
            if door.access.get('awning', 'none') == 'none':
                door_acts[menu.addAction('Add exterior awning')] = 'add_awning'
            else:
                door_acts[menu.addAction('Remove exterior awning')] = 'remove_awning'

        if selected:
            menu.addSeparator()
            act_del = menu.addAction(f'Delete Selected  ({len(selected)} item{"s" if len(selected) != 1 else ""})')
        else:
            act_del = None

        chosen = menu.exec(event.globalPos())

        if chosen in door_acts:
            if not door.isSelected():
                self.scene().clearSelection()
                door.setSelected(True)
            self.door_access_requested.emit(door, door_acts[chosen])
            return

        if chosen == act_add_text:
            text, ok = QInputDialog.getText(self, 'Add Text', 'Enter label:')
            if ok and text.strip():
                item = TextItem(text.strip(), self._text_size)
                item.setPos(self._snap_pt(scene_pt))
                item._layer_idx = self._active_layer
                self.scene().addItem(item)
                self._undo_stack.push(_AddCmd(self.scene(), item))

        elif act_del and chosen == act_del:
            from PySide6.QtGui import QUndoCommand

            class _MultiDelCmd(QUndoCommand):
                def __init__(self, sc, items):
                    super().__init__('Delete items')
                    self._sc    = sc
                    self._items = list(items)
                def redo(self):
                    for i in self._items:
                        self._sc.removeItem(i)
                def undo(self):
                    for i in self._items:
                        self._sc.addItem(i)

            self._undo_stack.push(_MultiDelCmd(self.scene(), selected))

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1.0 / 1.15
        self.scale(factor, factor)
        self.viewport_changed.emit()

    def event(self, event):
        """Bare R rotates. It must not also fire a window tool shortcut."""
        if (event.type() == QEvent.Type.ShortcutOverride
                and event.key() == Qt.Key.Key_R):
            mods = event.modifiers()
            blocked = (Qt.KeyboardModifier.ControlModifier
                       | Qt.KeyboardModifier.AltModifier
                       | Qt.KeyboardModifier.MetaModifier)
            if not (mods & blocked):
                event.accept()
                return True
        return super().event(event)

    def keyPressEvent(self, event):
        k    = event.key()
        mods = event.modifiers()

        # ── Arrow-key nudge ───────────────────────────────────────────────────
        _ARROW = {
            Qt.Key.Key_Left:  QPointF(-1,  0),
            Qt.Key.Key_Right: QPointF( 1,  0),
            Qt.Key.Key_Up:    QPointF( 0, -1),
            Qt.Key.Key_Down:  QPointF( 0,  1),
        }
        if k in _ARROW:
            sel = [i for i in self.scene().selectedItems()
                   if hasattr(i, 'to_dict') and not getattr(i, '_locked', False)]
            if sel:
                # Shift = 1-inch fine step; otherwise snap increment
                step  = (1.0 if mods & Qt.KeyboardModifier.ShiftModifier
                         else self._snap)
                delta = _ARROW[k] * step
                data  = [(it, it.pos(), it.pos() + delta) for it in sel]
                self._undo_stack.push(_MoveCmd(data))
                event.accept()
                return

        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected()
        elif k == Qt.Key.Key_R:
            delta = -90.0 if mods & Qt.KeyboardModifier.ShiftModifier else 90.0
            self._rotate_selection(delta)
            event.accept()
            return
        elif k == Qt.Key.Key_Escape:
            if self._drawing and self._preview:
                self.scene().removeItem(self._preview)
                self._preview = None
                self._drawing = False
        else:
            super().keyPressEvent(event)

    def delete_selected(self):
        """Remove selected items via the undo stack."""
        items = list(self.scene().selectedItems())
        if items:
            left = 0
            gone = {id(i) for i in items}
            for it in items:
                if isinstance(it, WallItem):
                    left += sum(1 for op in it.hosted_openings() if id(op) not in gone)
            self._undo_stack.push(_DeleteCmd(self.scene(), items))
            if left:
                self.status_notice.emit(
                    f'{left} door/window opening(s) were on the deleted wall and '
                    'now float free. Undo puts the wall and openings back.')

    def _rotate_selection(self, delta: float):
        """Rotate selected Door/Fixture/Window items by delta degrees (undoable).

        The commands are worked out first; the macro is opened only when at
        least one is pushed, so a refused rotate leaves no undo entry. Notices
        are shown after the stack settles.
        """
        import math as _math
        from items    import DoorItem, WindowItem, CasedOpeningItem
        from fixtures import FixtureItem
        sel = [i for i in self.scene().selectedItems()
               if isinstance(i, (DoorItem, WindowItem, FixtureItem, CasedOpeningItem))]
        if not sel:
            return
        cmds = []          # (label, apply, revert)
        notes = []         # shown once each, after the stack settles
        for item in sel:
            # A hosted door stays on the wall: R flips the swing hand,
            # Shift+R flips which side of the wall it opens to.
            if isinstance(item, DoorItem) and item.wall_id:
                old = item.style_state()
                style, swing, direction = old
                if item.style_obj().has_swing:
                    if delta < 0:
                        direction = 'out' if direction == 'in' else 'in'
                        label = 'Flip door side'
                    else:
                        swing = 'right' if swing == 'left' else 'left'
                        label = 'Flip door swing'
                elif style == 'overhead':
                    # An overhead door rolls up: no swing hand to flip.
                    if delta < 0:
                        direction = 'out' if direction == 'in' else 'in'
                        label = 'Flip door side'
                    else:
                        notes.append('Overhead doors have no swing. '
                                     'Use Shift+R to flip in/out.')
                        continue
                else:
                    notes.append(
                        'Open passages have no swing. Detach the opening to rotate it.')
                    continue
                new = (style, swing, direction)
                def _a(it=item, st=new):
                    it.restore_style_state(st)
                def _r(it=item, st=old):
                    it.restore_style_state(st)
                cmds.append((label, _a, _r))
                continue
            if isinstance(item, WindowItem) and item.wall_id:
                notes.append('This window stays on its wall. Detach it first to rotate it.')
                continue
            if isinstance(item, (DoorItem, FixtureItem, CasedOpeningItem)):
                old = item.rotation()
                new = (old + delta) % 360.0
                host = item.host_state() if isinstance(item, DoorItem) else None
                def _a(it=item, a=new):  it.setRotation(a)
                def _r(it=item, a=old, hs=host):
                    if hs is not None:
                        it.restore_host_state(hs)
                    else:
                        it.setRotation(a)
                cmds.append(('Rotate', _a, _r))
            else:  # free WindowItem
                old_dx, old_dy = item.dx, item.dy
                L = _math.hypot(old_dx, old_dy)
                if L < 0.1:
                    continue
                rad = _math.atan2(old_dy, old_dx) + _math.radians(delta)
                new_dx = L * _math.cos(rad)
                new_dy = L * _math.sin(rad)
                host = item.host_state()
                def _a(it=item, dx=new_dx, dy=new_dy):
                    it.prepareGeometryChange(); it.dx = dx; it.dy = dy; it.update()
                    if it.wall_id:
                        it.refresh_host_from_pose()
                        it.apply_host_pose()
                def _r(it=item, hs=host):
                    it.restore_host_state(hs)
                cmds.append(('Rotate', _a, _r))
        if cmds:
            self._undo_stack.beginMacro(f'Rotate {len(cmds)} item(s) {delta:+.0f}\u00b0')
            try:
                for label, _a, _r in cmds:
                    _a()
                    self._undo_stack.push(_PropCmd(label, _a, _r))
            finally:
                self._undo_stack.endMacro()
        for text in dict.fromkeys(notes):
            self.status_notice.emit(text)

    # ── Clipboard helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _offset_dict(d: dict, offset_x: float, offset_y: float) -> dict:
        """Shift any position keys used by CAD item serializers."""
        dc = dict(d)
        if 'x' in dc:
            dc['x'] = dc.get('x', 0) + offset_x
            dc['y'] = dc.get('y', 0) + offset_y
        if 'x1' in dc:
            dc['x1'] = dc.get('x1', 0) + offset_x
            dc['y1'] = dc.get('y1', 0) + offset_y
            dc['x2'] = dc.get('x2', 0) + offset_x
            dc['y2'] = dc.get('y2', 0) + offset_y
        return dc

    def paste_items(self, dicts: list, offset_x: float = 24.0,
                    offset_y: float = 24.0) -> list:
        """Create items from serialized dicts with positional offset, push to undo stack."""
        loaders = {
            RoomItem.item_type:      RoomItem,
            RoofItem.item_type:      RoofItem,
            WallItem.item_type:      WallItem,
            DoorItem.item_type:      DoorItem,
            CasedOpeningItem.item_type: CasedOpeningItem,
            WindowItem.item_type:    WindowItem,
            DimensionItem.item_type: DimensionItem,
            PostItem.item_type:      PostItem,
            JoistFillItem.item_type: JoistFillItem,
            ShapeItem.item_type:     ShapeItem,
            LineItem.item_type:      LineItem,
            TextItem.item_type:      TextItem,
            FixtureItem.item_type:   FixtureItem,
        }
        new_items = []
        # A pasted wall gets a fresh id; pasted doors/windows follow it.
        wall_ids = {d.get('id'): str(uuid.uuid4()) for d in dicts
                    if d.get('type') == WallItem.item_type and d.get('id')}
        self._undo_stack.beginMacro(f'Paste {len(dicts)} item(s)')
        for d in dicts:
            if d.get('type') == GroupItem.item_type:
                g = GroupItem.from_dict(self._offset_dict(d, offset_x, offset_y))
                g.item_id = str(uuid.uuid4())
                self.scene().addItem(g)
                for cd in d.get('children', []):
                    ccls = loaders.get(cd.get('type'))
                    if ccls:
                        child = ccls.from_dict(cd)
                        child.item_id = str(uuid.uuid4())
                        child._layer_idx = cd.get('layer_idx', 0)
                        g.addToGroup(child)
                    elif isinstance(cd, dict):
                        g._unknown_children = getattr(g, '_unknown_children', [])
                        g._unknown_children.append(copy.deepcopy(cd))   # CQ-07
                self._undo_stack.push(_AddCmd(self.scene(), g))
                new_items.append(g)
                continue
            cls = loaders.get(d.get('type'))
            if cls:
                dc = self._offset_dict(d, offset_x, offset_y)
                if dc.get('wall_id'):
                    if dc['wall_id'] in wall_ids:
                        dc['wall_id'] = wall_ids[dc['wall_id']]
                    else:
                        dc.pop('wall_id', None)
                        dc.pop('offset_in', None)
                item = cls.from_dict(dc)
                item.item_id    = wall_ids.get(d.get('id')) if cls is WallItem else None
                item.item_id    = item.item_id or str(uuid.uuid4())   # fresh id
                item._layer_idx = dc.get('layer_idx', 0)
                self.scene().addItem(item)
                self._undo_stack.push(_AddCmd(self.scene(), item))
                new_items.append(item)
        self._undo_stack.endMacro()
        self.bind_openings_in_place(new_items)
        # Select only pasted items
        for i in self.scene().items():
            i.setSelected(False)
        for item in new_items:
            item.setSelected(True)
        return new_items

    # ── Group / Ungroup ──────────────────────────────────────────────────────────────

    def group_selected(self):
        """Wrap all selected top-level CAD items into a GroupItem."""
        items = [
            i for i in self.scene().selectedItems()
            if hasattr(i, 'to_dict') and not isinstance(i.parentItem(), GroupItem)
        ]
        if len(items) < 2:
            return
        g = GroupItem()
        g._layer_idx = getattr(items[0], '_layer_idx', 0)
        self.scene().addItem(g)
        for item in items:
            g.addToGroup(item)
        self._undo_stack.push(_GroupCmd(self.scene(), items, g))
        for i in self.scene().selectedItems():
            i.setSelected(False)
        g.setSelected(True)

    def ungroup_selected(self):
        """Dissolve all selected GroupItems back to individual items."""
        groups = [i for i in self.scene().selectedItems()
                  if isinstance(i, GroupItem)]
        if not groups:
            return
        if len(groups) > 1:
            self._undo_stack.beginMacro(f'Ungroup {len(groups)} group(s)')
        for g in groups:
            children = [c for c in g.childItems() if hasattr(c, 'to_dict')]
            for child in list(g.childItems()):
                g.removeFromGroup(child)
                child.setSelected(True)
            self.scene().removeItem(g)
            if getattr(self, '_unknown_items', None) is None:
                self._unknown_items = []
            self._undo_stack.push(_UngroupCmd(self.scene(), g, children,
                                              sink=self._unknown_items))
        if len(groups) > 1:
            self._undo_stack.endMacro()

    # ── Layer management ──────────────────────────────────────────────────────────

    def get_layers(self) -> list:
        return list(self._layers)

    def set_active_layer(self, idx: int):
        if 0 <= idx < len(self._layers):
            self._active_layer = idx

    def _layer_state(self, with_items=False):
        items = None
        if with_items:
            items = [(it, getattr(it, '_layer_idx', 0))
                     for it in self.scene().items() if hasattr(it, 'to_dict')]
        return (copy.deepcopy(self._layers), self._active_layer, items)

    def _item_layer_locked(self, item, layers=None) -> bool:
        layers = self._layers if layers is None else layers
        idx = getattr(item, '_layer_idx', 0)
        return bool(0 <= idx < len(layers) and layers[idx].get('locked'))

    def _apply_layer_state(self, state):
        """Restore a _layer_state snapshot (undo/redo of a layer change)."""
        layers, active, items = state
        scene_items = [it for it in self.scene().items() if hasattr(it, 'to_dict')]
        was_locked = {id(it): self._item_layer_locked(it) for it in scene_items}
        if items is not None:
            for it, idx in items:
                it._layer_idx = idx
        self._layers = copy.deepcopy(layers)
        self._active_layer = max(0, min(int(active), len(self._layers) - 1))
        for it in scene_items:
            self._sync_item_visible(it)
            locked = self._item_layer_locked(it)
            if locked != was_locked[id(it)]:
                it.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, not locked)
                it.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, not locked)
        self.layers_changed.emit()

    def _push_layer_change(self, label, before, after):
        """One undo step for a layer edit that is already applied."""
        self._undo_stack.push(_PropCmd(
            label, lambda: self._apply_layer_state(after),
            lambda: self._apply_layer_state(before)))

    def add_layer(self, name: str = '') -> int:
        before = self._layer_state()
        idx = len(self._layers)
        self._layers.append({'name': name or f'Layer {idx}',
                             'visible': True, 'locked': False})
        self.layers_changed.emit()
        self._push_layer_change('Add layer', before, self._layer_state())
        return idx

    def delete_layer(self, idx: int):
        """Delete layer idx; items on it move to Layer 0.  Layer 0 is protected."""
        if len(self._layers) <= 1 or idx <= 0:
            return
        before = self._layer_state(with_items=True)
        for item in self.scene().items():
            li = getattr(item, '_layer_idx', 0)
            if li == idx:
                item._layer_idx = 0
            elif li > idx:
                item._layer_idx = li - 1
        self._layers.pop(idx)
        if self._active_layer >= len(self._layers):
            self._active_layer = len(self._layers) - 1
        self.layers_changed.emit()
        self._push_layer_change('Delete layer', before,
                                self._layer_state(with_items=True))

    def rename_layer(self, idx: int, name: str):
        if 0 <= idx < len(self._layers) and name.strip():
            if self._layers[idx]['name'] == name.strip():
                return
            before = self._layer_state()
            self._layers[idx]['name'] = name.strip()
            self.layers_changed.emit()
            self._push_layer_change('Rename layer', before, self._layer_state())

    def _item_layer_visible(self, item) -> bool:
        idx = getattr(item, '_layer_idx', 0)
        if 0 <= idx < len(self._layers):
            return bool(self._layers[idx]['visible'])
        return True

    def _item_plan_visible(self, item) -> bool:
        want = getattr(self, '_plan_floor', None)
        if want is None:
            return True
        if not hasattr(item, 'story'):
            return True
        return parse_story(getattr(item, 'story', 1), 1) == int(want)

    def _sync_item_visible(self, item):
        item.setVisible(self._item_layer_visible(item) and self._item_plan_visible(item))

    def set_plan_floor(self, story):
        """None shows all floors; 0/1/2 isolates that storey on the plan."""
        self._plan_floor = None if story in (None, '', 'all') else int(story)
        for item in self.scene().items():
            if hasattr(item, 'to_dict') or hasattr(item, 'story'):
                self._sync_item_visible(item)

    def set_layer_visible(self, idx: int, visible: bool):
        if 0 <= idx < len(self._layers):
            if bool(self._layers[idx]['visible']) == bool(visible):
                return
            before = self._layer_state()
            self._layers[idx]['visible'] = visible
            for item in self.scene().items():
                if getattr(item, '_layer_idx', 0) == idx:
                    self._sync_item_visible(item)
            self._push_layer_change(
                'Show layer' if visible else 'Hide layer', before, self._layer_state())

    def set_layer_locked(self, idx: int, locked: bool):
        if 0 <= idx < len(self._layers):
            if bool(self._layers[idx]['locked']) == bool(locked):
                return
            before = self._layer_state()
            self._layers[idx]['locked'] = locked
            for item in self.scene().items():
                if getattr(item, '_layer_idx', 0) == idx:
                    item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable,
                                 not locked)
                    item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable,
                                 not locked)
            self._push_layer_change(
                'Lock layer' if locked else 'Unlock layer', before, self._layer_state())
    # ── Zoom helpers ──────────────────────────────────────────────────────────

    # ── Scale / page ──────────────────────────────────────────────────────────

    def set_scale(self, ratio: float):
        self.scale_ratio = float(ratio)
        self.scale_changed.emit(float(ratio))
        self.scene().update()
        self.viewport_changed.emit()

    def set_paper(self, w_in: float, h_in: float):
        self._paper_phys_w = float(w_in)
        self._paper_phys_h = float(h_in)
        self.scene().update()

    def set_show_page_boundary(self, visible: bool):
        self._show_page_boundary = visible
        self.scene().update()

    def zoom_fit(self):
        rect = self.scene().itemsBoundingRect()
        if rect.isEmpty():
            return
        rect.adjust(-GRID_MAJOR, -GRID_MAJOR, GRID_MAJOR, GRID_MAJOR)
        self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
        self.viewport_changed.emit()

    # ── Project I/O ───────────────────────────────────────────────────────────

    def new_project(self):
        self.scene().clear()
        self._undo_stack.clear()
        self._undo_stack.setClean()
        self._layers = [{'name': 'Layer 0', 'visible': True, 'locked': False}]
        self._active_layer = 0
        self.layers_changed.emit()
        self.project_path = None
        self._project_foundation = None
        self._reset_file_state()

    def _reset_file_state(self):
        """Forget per-file data carried for round-trips (extras, unknown items)."""
        self._file_extra = {}
        self._unknown_items = []
        self._read_only = False
        self._file_version = project_io.CURRENT_VERSION

    def project_dict(self) -> dict:
        """The drawing as the .acad dict (no estimator block; save hooks add it)."""
        items_data = []
        for item in self.scene().items(Qt.SortOrder.AscendingOrder):
            if hasattr(item, 'to_dict'):
                # Skip items that are children of a group (serialized inside it)
                if isinstance(item.parentItem(), GroupItem):
                    continue
                d = item.to_dict()
                d['layer_idx'] = getattr(item, '_layer_idx', 0)
                items_data.append(d)
        # Item types this build does not know ride through unchanged (CQ-07).
        items_data.extend(copy.deepcopy(getattr(self, '_unknown_items', None) or []))
        project = {
            'version':      project_io.CURRENT_VERSION,
            'schema':       project_io.CURRENT_SCHEMA,
            'scale_ratio':  self.scale_ratio,
            'paper_w':      self._paper_phys_w,
            'paper_h':      self._paper_phys_h,
            'layers':       self._layers,
            'items':        items_data,
        }
        if getattr(self, '_project_foundation', None) in FOUNDATION_KEYS:
            project['foundation'] = self._project_foundation
        # Top-level blocks from the opened file (estimator, newer-build keys).
        for k, v in (getattr(self, '_file_extra', None) or {}).items():
            if k not in project:
                project[k] = copy.deepcopy(v)
        return project

    def add_save_hook(self, fn):
        """fn(project_dict) fills its block before the single atomic write."""
        hooks = list(getattr(self, '_save_hooks', None) or [])
        if fn not in hooks:
            hooks.append(fn)
        self._save_hooks = hooks

    def save_project(self, force_dialog: bool = False) -> bool:
        read_only_src = None
        if getattr(self, '_read_only', False):
            ans = QMessageBox.question(
                self, 'Read-only drawing',
                'This drawing was saved by a newer DennCad and is open read-only.\n\n'
                'Save a copy under a new name? This version may not keep '
                'everything the newer version stored in walls, doors and other items.',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if ans != QMessageBox.StandardButton.Yes:
                return False
            force_dialog = True
            read_only_src = self.project_path
        path = None if force_dialog else self.project_path

        if path is None:
            path = choose_file_path(
                self, 'Save Project',
                'DennCad Files (*.acad);;All Files (*)', save=True)
            if not path:
                return False
            if not path.endswith('.acad'):
                path += '.acad'
        if read_only_src and _same_file(path, read_only_src):
            QMessageBox.critical(
                self, 'Save Failed',
                'Choose a different name: the original file came from a newer '
                'DennCad and is left as it is.')
            return False

        try:
            project = self.project_dict()
            for hook in list(getattr(self, '_save_hooks', None) or []):
                try:
                    hook(project)
                except Exception:
                    # The drawing still saves; the hook's block keeps its last value.
                    _log.exception('save hook %r failed', hook)
            project_io.atomic_write_json(path, project)
        except project_io.ProjectSaveError as exc:
            _log.warning('save failed: %s', exc)
            QMessageBox.critical(self.window(), 'Save Failed', f'Could not save project:\n{exc}')
            return False
        except (OSError, TypeError, ValueError) as exc:
            _log.exception('save failed')
            QMessageBox.critical(self.window(), 'Save Failed',
                                 f'Could not save project:\n{exc}\n\n'
                                 'The file on disk was not changed.')
            return False

        self.project_path = path
        self._read_only = False
        remember_file_dir(path)
        self._undo_stack.setClean()
        return True

    def _confirm_open_newer(self, path, version) -> bool:
        name = _Path(str(path)).name
        ans = QMessageBox.question(
            self, 'Newer DennCad file',
            f'{name} was saved by a newer DennCad (file version {version}; this '
            f'version reads up to {project_io.CURRENT_VERSION}).\n\n'
            'Open it read-only? You can look and measure; Save will ask for a '
            'new name so the original is not changed.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        return ans == QMessageBox.StandardButton.Yes

    def _loader_classes(self):
        return {
            RoomItem.item_type:      RoomItem,
            RoofItem.item_type:      RoofItem,
            WallItem.item_type:      WallItem,
            DoorItem.item_type:      DoorItem,
            CasedOpeningItem.item_type: CasedOpeningItem,
            WindowItem.item_type:    WindowItem,
            DimensionItem.item_type: DimensionItem,
            PostItem.item_type:      PostItem,
            JoistFillItem.item_type: JoistFillItem,
            ShapeItem.item_type:     ShapeItem,
            LineItem.item_type:      LineItem,
            TextItem.item_type:      TextItem,
            FixtureItem.item_type:   FixtureItem,
        }

    def _build_loaded_items(self, item_dicts, name='file'):
        """Build every item off-scene first. Raises ProjectOpenError naming the
        first bad item, so a damaged file never touches the open drawing."""
        loaders = self._loader_classes()
        built, unknown = [], []
        for n, d in enumerate(item_dicts, 1):
            if not isinstance(d, dict):
                raise project_io.ProjectOpenError(
                    f'{name} is damaged: item {n} is not an item record.')
            kind = d.get('type')
            try:
                if kind == GroupItem.item_type:
                    g = GroupItem.from_dict(d)
                    kids = []
                    for cd in d.get('children', []) or []:
                        if not isinstance(cd, dict):
                            continue
                        ccls = loaders.get(cd.get('type'))
                        if ccls:
                            kids.append((ccls.from_dict(cd), cd.get('layer_idx', 0)))
                        else:
                            # Unknown child type: kept on the group for re-save (CQ-07).
                            g._unknown_children = getattr(g, '_unknown_children', [])
                            g._unknown_children.append(copy.deepcopy(cd))
                    if getattr(g, '_unknown_children', None):
                        _log.info('open: group %s keeps %d child(ren) of unknown type',
                                  g.item_id, len(g._unknown_children))
                    built.append(('group', g, kids, d))
                else:
                    cls = loaders.get(kind)
                    if cls:
                        built.append(('item', cls.from_dict(d), None, d))
                    else:
                        unknown.append(copy.deepcopy(d))
            except Exception as exc:
                _log.warning('open: item %d (%s) in %s failed: %r', n, kind, name, exc)
                raise project_io.ProjectOpenError(
                    f'{name} is damaged: item {n} ({kind or "no type"}) could not be '
                    f'read ({type(exc).__name__}: {exc}).') from exc
        if unknown:
            _log.info('open: %d item(s) of unknown type kept for re-save', len(unknown))
        return built, unknown

    def _view_state(self):
        return (self.scale_ratio, self._paper_phys_w, self._paper_phys_h,
                copy.deepcopy(self._layers), self._active_layer)

    def _restore_view_state(self, st):
        (self.scale_ratio, self._paper_phys_w, self._paper_phys_h,
         self._layers, self._active_layer) = st
        self.scale_changed.emit(self.scale_ratio)
        self.layers_changed.emit()

    def open_project(self, path=None) -> bool:
        if not path:
            path = choose_file_path(
                self, 'Open Project',
                'DennCad Files (*.acad);;All Files (*)')
            if not path:
                return False
        name = _Path(str(path)).name
        keep = '\n\nYour current drawing was not changed.'
        try:
            mig = project_io.migrate(project_io.read_project_json(path))
            data = mig.data
            read_only = False
            if mig.newer:
                if not self._confirm_open_newer(path, mig.from_version):
                    return False
                read_only = True
            built, unknown = self._build_loaded_items(data.get('items', []), name)
        except project_io.ProjectOpenError as exc:
            _log.warning('open failed: %s', exc)
            QMessageBox.critical(self, 'Open Failed', f'Could not open project:\n{exc}{keep}')
            return False

        # Detach (not delete) the current drawing so any late failure can put it back.
        scene = self.scene()
        old_items = [it for it in scene.items(Qt.SortOrder.AscendingOrder)
                     if it.parentItem() is None]
        old_view = self._view_state()
        for it in old_items:
            scene.removeItem(it)
        try:
            self._apply_loaded_project(data, built)
        except Exception as exc:
            _log.exception('open: applying %s failed; restoring the previous drawing', name)
            for it in [i for i in scene.items() if i.parentItem() is None]:
                scene.removeItem(it)
            for it in old_items:
                scene.addItem(it)
            self._restore_view_state(old_view)
            QMessageBox.critical(self, 'Open Failed',
                                 f'Could not open project:\n{name}: {type(exc).__name__}: {exc}{keep}')
            return False
        old_items.clear()
        self._undo_stack.clear()
        self._undo_stack.setClean()
        self._file_extra = project_io.extra_top_level(data)
        self._unknown_items = unknown
        self._read_only = read_only
        self._file_version = mig.from_version
        if mig.steps:
            _log.info('open: %s upgraded %s', name, ', '.join(mig.steps))

        self._project_foundation = _foundation_from_project(data)
        self.project_path = path
        remember_file_dir(path)
        return True

    def _apply_loaded_project(self, data, built):
        # Restore page settings if present (v2+)
        if 'scale_ratio' in data:
            self.scale_ratio    = data['scale_ratio']
            self._paper_phys_w  = data.get('paper_w', 8.5)
            self._paper_phys_h  = data.get('paper_h', 11.0)
            self.scale_changed.emit(self.scale_ratio)
        # Restore layers
        self._layers = data.get('layers',
                                [{'name': 'Layer 0', 'visible': True, 'locked': False}])
        self._active_layer = 0
        for kind, obj, kids, d in built:
            if kind == 'group':
                self.scene().addItem(obj)
                for child, layer_idx in kids:
                    child._layer_idx = layer_idx
                    obj.addToGroup(child)
            else:
                obj._layer_idx = d.get('layer_idx', 0)
                self.scene().addItem(obj)
        # Wall-hosted openings: keep saved hosts, bind old free ones in place.
        self.bind_openings_in_place()
        # Apply visibility and lock from restored layers (and the plan-floor filter).
        for item in self.scene().items():
            idx = getattr(item, '_layer_idx', 0)
            self._sync_item_visible(item)
            if 0 <= idx < len(self._layers) and self._layers[idx]['locked']:
                item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
                item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.layers_changed.emit()

    # ── Auto post grid ────────────────────────────────────────────────────────

    def place_post_grid(self, origin_x: float, origin_y: float,
                        width: float, height: float,
                        spacing_x: float, spacing_y: float,
                        post_size: float):
        """Place a grid of posts at spacing_x / spacing_y intervals (undoable).

        Uses the same grid as the material takeoff, so the far edge is a post
        and a leftover under 6 in stretches the last bay instead of adding a stub.
        """
        if spacing_x <= 0 or spacing_y <= 0:
            return
        from estimator import MaterialEstimator
        xs = MaterialEstimator._grid_positions(width, spacing_x)
        ys = MaterialEstimator._grid_positions(height, spacing_y)
        posts = []
        for x in xs:
            for y in ys:
                post = PostItem(post_size)
                post.setPos(origin_x + x, origin_y + y)
                post._layer_idx = self._active_layer
                self.scene().addItem(post)
                posts.append(post)
        if posts:
            self._undo_stack.beginMacro(f'Auto-fill {len(posts)} post(s)')
            for post in posts:
                self._undo_stack.push(_AddCmd(self.scene(), post))
            self._undo_stack.endMacro()

    # ── Export ────────────────────────────────────────────────────────────────

    def export_png(self) -> bool:
        import store_license
        if not store_license.allow(self):
            return False
        path = choose_file_path(
            self, 'Export PNG', 'PNG Images (*.png)', save=True)
        if not path:
            return False
        if not path.endswith('.png'):
            path += '.png'

        rect = self.scene().itemsBoundingRect()
        if rect.isEmpty():
            QMessageBox.information(self, 'Export', 'Nothing to export.')
            return False

        margin = GRID_MAJOR
        rect.adjust(-margin, -margin, margin, margin)

        scale = 3   # export at 3× resolution
        img = QImage(int(rect.width() * scale), int(rect.height() * scale),
                     QImage.Format.Format_ARGB32)
        img.fill(QColor('#ffffff'))

        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        set_print_mode(True)
        try:
            self.scene().render(painter, source=rect)
        finally:
            set_print_mode(False)
        painter.end()

        if not img.save(path):
            QMessageBox.critical(self, 'Export PNG', f'Could not write:\n{path}')
            return False
        QMessageBox.information(self, 'Export PNG', f'Saved:\n{path}')
        return True
