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
    QTimer,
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


def _file_dir_settings():
    """Where the last-used folder lives: the active settings profile. The real app
    keeps NativeFormat; an isolated profile (INI settings, a test or walk profile)
    keeps it in its own INI and never reads or writes HKCU last_file_dir."""
    return QSettings(QSettings.defaultFormat(), QSettings.Scope.UserScope,
                     _FILE_DIR_ORG, _FILE_DIR_APP)


def _profile_root():
    """Root folder of an isolated settings profile (INI settings), else None."""
    try:
        if QSettings.defaultFormat() != QSettings.Format.IniFormat:
            return None
        fn = _file_dir_settings().fileName()
    except Exception:
        _crash_log.note_swallowed('canvas._profile_root')
        return None
    if not fn:
        return None
    here = _Path(fn).expanduser().resolve().parent
    for anc in (here,) + tuple(here.parents):
        if anc.name.lower() == 'appdata':
            return anc.parent
    return here.parent.parent if len(here.parents) >= 2 else None


SAVE_EXT = '.acad'
# Names people type for a DennCad drawing that are not the file type DennCad saves.
_SAVE_EXT_ALIASES = ('.dcad', '.denncad', '.dennc')


def normalize_save_path(path: str):
    """(path to write, status note). A name that already ends in .acad keeps it; a
    DennCad-looking extension (.dcad) becomes .acad with a note for the status bar
    instead of turning into name.dcad.acad; anything else gets .acad added."""
    p = _Path(path)
    ext = p.suffix.lower()
    if ext == SAVE_EXT:
        return path, ''
    if ext in _SAVE_EXT_ALIASES:
        new = str(p.with_suffix(SAVE_EXT))
        return new, (f'DennCad drawings are {SAVE_EXT} files: saved as {_Path(new).name} '
                     f'(not {p.name}).')
    return path + SAVE_EXT, ''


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
        _file_dir_settings().setValue(_FILE_DIR_KEY, folder)
    except Exception:
        _crash_log.note_swallowed('canvas.remember_file_dir')
        pass


def default_projects_dir() -> str:
    """Documents\\DennCad, created if missing. Never the app/worktree folder.
    An isolated settings profile uses its own Documents\\DennCad (ranch walk: Save As
    opened the real OneDrive Documents from a walk profile)."""
    root = _profile_root()
    if root is not None:
        dest = root / 'Documents' / 'DennCad'
        try:
            dest.mkdir(parents=True, exist_ok=True)
        except Exception:
            _crash_log.note_swallowed('canvas.default_projects_dir.profile')
        if dest.is_dir() and not _is_app_source_dir(dest):
            return str(dest.resolve())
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
        stored = _file_dir_settings().value(_FILE_DIR_KEY, '', type=str)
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
SCENE_HALF  = 1440  # 120 ft each way at start; grows to fit (CP-UI-027)
SCENE_GROW  = 600   # 50 ft margin kept around the drawing when the sheet grows
ZOOM_MIN    = 0.02  # view scale limits, px per inch (CP-UI-025)
ZOOM_MAX    = 50.0
ENDPOINT_SNAP_PX = 10   # wall-end snap reach in screen pixels (CP-UI-019)

# ── Tool IDs ─────────────────────────────────────────────────────────────────

TOOL_SELECT    = 'select'
TOOL_PAN       = 'pan'
TOOL_ROOM      = 'room'
TOOL_ROOF      = 'roof'
TOOL_DECK      = 'deck'      # Deck feature: draws a Deck-kind room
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
    """data: list of (item, old_QPointF, new_QPointF)

    merge_key (CP-UI-026): arrow-key nudges of the same selection fold into
    one undo step; mouse drags and typed moves pass None and never merge.
    """
    _MERGE_ID = 0x4D56  # 'MV'

    def __init__(self, data, parent=None, merge_key=None):
        super().__init__(f'Move {len(data)} item(s)', parent)
        self._data = data
        self._merge_key = merge_key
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

    def id(self):
        return self._MERGE_ID if self._merge_key is not None else -1

    def mergeWith(self, other):
        if (not isinstance(other, _MoveCmd) or self._merge_key is None
                or other._merge_key != self._merge_key
                or len(other._data) != len(self._data)
                or any(a[0] is not b[0] for a, b in zip(self._data, other._data))):
            return False
        self._data = [(it, old, o_new) for (it, old, _n), (_i, _o, o_new)
                      in zip(self._data, other._data)]
        return True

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
    """Generic property change: stores apply/revert callables.

    Contract (CQ-30): the caller applies the change itself, then pushes the
    command.  QUndoStack.push() calls redo() once at once; that first redo is
    a no-op so the change is not applied twice.  Later redos call apply_fn,
    undo calls revert_fn.

    merge_key (CP-UI-059): commands pushed one after another with the same
    non-None key fold into one undo step (e.g. four spin-box clicks on the
    same wall's thickness).  The first command keeps its revert_fn (the
    value before the run) and takes the newest apply_fn.
    """
    _MERGE_ID = 0x5043  # 'PC'

    def __init__(self, label: str, apply_fn, revert_fn, parent=None,
                 merge_key=None):
        super().__init__(label, parent)
        self._apply  = apply_fn
        self._revert = revert_fn
        self._first  = True
        self._merge_key = merge_key

    def id(self):
        return self._MERGE_ID if self._merge_key is not None else -1

    def mergeWith(self, other):
        if (not isinstance(other, _PropCmd) or self._merge_key is None
                or other._merge_key != self._merge_key):
            return False
        self._apply = other._apply
        return True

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


def _auto_posts_clean(raw):
    """The saved Auto-fill Posts settings ({'spacing_x_ft', 'spacing_y_ft', 'post_size_in',
    'skip_existing'}), only the parts that are valid, or None."""
    if not isinstance(raw, dict):
        return None
    out = {}
    for k, lo, hi in (('spacing_x_ft', 1.0, 9999.0), ('spacing_y_ft', 1.0, 9999.0),
                      ('post_size_in', 1.0, 24.0)):
        try:
            v = float(raw.get(k))
        except (TypeError, ValueError):
            continue
        if lo <= v <= hi:
            out[k] = v
    if isinstance(raw.get('skip_existing'), bool):
        out['skip_existing'] = raw['skip_existing']
    return out or None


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


def exterior_door_default(item, user_pick=False) -> bool:
    """A-frame walk bug 2: a plain Interior door the tool stamped on an outside wall (front,
    side or rear entry) is a Solid exterior door. A style picked in the Door tool is kept.
    True when changed."""
    try:
        if (isinstance(item, DoorItem) and not user_pick and item.door_style == 'interior'
                and not getattr(item, '_style_user', False) and item.on_exterior_wall()):
            item.set_style('entry')
            return True
    except Exception:
        _log.debug('exterior door default skipped', exc_info=True)
    return False


def fire_rate_garage_door(item) -> bool:
    """Colonial walk bug 8: a plain interior (or glass) door between a Garage room and the
    living space becomes a solid exterior-grade door (IRC R302.5.1). True when changed."""
    try:
        if (isinstance(item, DoorItem) and item.door_style in ('interior', 'glass')
                and item.garage_to_house()):
            item.set_style('entry')
            return True
    except Exception:
        _log.debug('garage-to-house door style skipped', exc_info=True)
    return False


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
        self._door_type       = 'single'     # Barndo walk bug 6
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
        self._space_down      = False     # Space held: left-drag pans (CP-UI-008)
        self._wall_chain      = False     # click-click walls in progress (CP-UI-019)
        self._wall_chain_first = None     # first corner, to close a loop
        self._typed_len       = ''        # length typed while drawing walls
        self._snap_marker     = None      # QPointF of the wall end being snapped to
        self._grow_pending    = False     # scene-rect grow queued (CP-UI-027)
        self._plan_floor      = None      # None = all floors; else 0/1/2
        self._roof_dormer     = False     # Cape Cod walk want 5: Roof tool draws dormers
        self._roof_style      = ''        # active roof section preset key ('' = building default)
        self.roof_snap_enabled = True     # optional snap-to toggle for roof sections
        self._ghost_below     = True      # one floor shown: the floor below shows faded
        self._project_foundation = None   # 3D foundation key saved in the .acad
        self._auto_posts = None           # Tools > Auto-fill Posts settings saved in the .acad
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
        self._est_stock_lengths     = [8, 10, 12, 14, 16]  # B3 GC 11:32 (takeoff_rules.STOCK_LENGTHS_FT)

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
        scene.changed.connect(self._queue_scene_grow)

    # ── Tool ──────────────────────────────────────────────────────────────────

    def set_tool(self, tool: str):
        if self._wall_chain:
            self._end_wall_chain()
        self._tool = tool
        self._roof_dormer = False
        if tool == TOOL_SELECT:
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
            self.setCursor(Qt.CursorShape.ArrowCursor)
        elif tool == TOOL_PAN:
            # mousePressEvent scrolls the view itself (see _pan_last)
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

    def _nearest_room_edge_hit(self, pt: QPointF, reach: float = 36.0, story=None):
        """Closest point on a Room-tool room's edge within reach inches, or None.

        Hillside walk bug 1: a plan drawn with the Room tool has no wall items, so
        the Window and Door tools had nothing to land on. Same tuple as
        _nearest_wall_hit with no wall (index 7 None) and the room at index 8.
        Rooms hidden or faded on the shown floor, and Deck / Porch / Patio
        rooms, are skipped."""
        from items import RoomItem
        best = None
        best_d = float(reach)
        for item in self.scene().items():
            if not isinstance(item, RoomItem) or item is self._preview:
                continue
            if not item.isVisible() or getattr(item, '_plan_ghost', False):
                continue
            if getattr(item, 'kind', None) in ('Deck', 'Porch', 'Patio'):
                continue
            if story is not None and parse_story(getattr(item, 'story', 1), 1) != story:
                continue
            r = item.rect()
            pts = [item.mapToScene(r.topLeft()), item.mapToScene(r.topRight()),
                   item.mapToScene(r.bottomRight()), item.mapToScene(r.bottomLeft())]
            for i in range(4):
                a, b = pts[i], pts[(i + 1) % 4]
                x1, y1 = a.x(), a.y()
                dx, dy = b.x() - x1, b.y() - y1
                length = math.hypot(dx, dy)
                if length < 6.0:
                    continue
                t = ((pt.x() - x1) * dx + (pt.y() - y1) * dy) / (length * length)
                t = max(0.0, min(1.0, t))
                qx, qy = x1 + t * dx, y1 + t * dy
                dist = math.hypot(pt.x() - qx, pt.y() - qy)
                if dist < best_d - 1e-9:
                    best_d = dist
                    best = (qx, qy, dx / length, dy / length, length, x1, y1, None, item)
        return best

    def _opening_hit(self, pt: QPointF, reach: float = 36.0):
        """Where a door or window lands: a wall first, else a Room-tool room edge."""
        hit = self._nearest_wall_hit(pt, reach)
        if hit is not None:
            return hit
        return self._nearest_room_edge_hit(pt, reach)

    def add_opening_at(self, pt: QPointF, what: str = 'window'):
        """Right-click Add window / Add door on a wall or room edge: one undo step.
        Uses the Window / Door tool's current size and style. None when no edge is near."""
        hit = self._opening_hit(pt, 24.0)
        if hit is None:
            return None
        if what == 'door':
            if getattr(self, '_opening_kind', 'door') == 'cased':
                item = CasedOpeningItem(self._door_width)
                width = item.width_in
            else:
                item = DoorItem(self._door_width, getattr(self, '_door_height', 80))
                item.set_style(getattr(self, '_door_style', 'interior'),
                               getattr(self, '_door_swing', 'left'),
                               getattr(self, '_door_direction', 'in'))
                if item.door_style != 'overhead':
                    item.set_door_type(getattr(self, '_door_type', 'single'))
                width = item.door_width
        else:
            item = WindowItem(self._window_width, 0)
            width = float(self._window_width)
        self._apply_draw_elev(item)
        item.setPos(QPointF(hit[0], hit[1]))
        self.scene().addItem(item)
        self._place_opening_on_wall(item, hit, float(width))
        if not self._opening_fits_wall(item, hit):
            if isinstance(item, (DoorItem, WindowItem)):
                item.detach_from_wall()
            self.scene().removeItem(item)
            return None
        item._layer_idx = self._active_layer
        if isinstance(item, CasedOpeningItem):
            item._refresh_host_walls()
        self._apply_layer_state(item, notify=True)
        self._interior_door_default(item)
        self._undo_stack.push(_AddCmd(self.scene(), item))
        return item

    def _interior_door_default(self, item):
        """Lake house walk N3: a door the tool stamped Solid exterior (the style left
        over from an overhead / exterior pick) that lands between two rooms is an
        interior door. A style the user picked in the Door tool is kept."""
        try:
            if (isinstance(item, DoorItem) and not getattr(self, '_door_style_user', False)
                    and item.door_style == 'entry' and item.on_interior_partition()):
                item.set_style('interior')
            elif exterior_door_default(item, getattr(self, '_door_style_user', False)):
                pass
            if fire_rate_garage_door(item):
                self.status_notice.emit(
                    'Garage to house door: a solid exterior-grade door (IRC R302.5.1: solid '
                    'wood or steel 1-3/8 in, or 20-minute fire-rated, self-closing). It opens '
                    'into the garage, so it has no porch or stoop.')
        except Exception:
            _log.debug('interior door default skipped', exc_info=True)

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
        # On a Room-tool edge (no wall item): free, but counts as placed.
        item._room_edge = wall is None and len(hit) > 8 and hit[8] is not None
        host = wall if wall is not None else (hit[8] if len(hit) > 8 else None)
        if host is not None:
            if hasattr(item, 'story'):
                item.story = parse_story(getattr(host, 'story', 1), 1)
            if hasattr(item, 'elev_in'):
                he = getattr(host, 'elev_in', None)
                if he not in (None, '', 0, 0.0):
                    item.elev_in = float(he)
                elif parse_story(getattr(host, 'story', 1), 1) == 1:
                    item.elev_in = None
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

    # ── B6 editor helpers (CP-UI-019/022/024/025/027/031/033) ───────────────────

    def _wall_snap_pt(self, raw: QPointF, fallback: QPointF) -> QPointF:
        """A wall end within ENDPOINT_SNAP_PX screen pixels wins over the grid.

        Lets a 13' 6" wall meet the next wall exactly even on a 12" grid.
        Sets _snap_marker so drawForeground shows where it snapped.
        """
        if not self._snap_enabled:
            marker = None
            best = fallback
        else:
            m11 = abs(self.transform().m11()) or 1.0
            reach = ENDPOINT_SNAP_PX / m11
            best, best_d, marker = fallback, reach, None
            for item in self.scene().items():
                if (item is self._preview or not isinstance(item, WallItem)
                        or item.parentItem() is not None or not item.isVisible()):
                    continue
                ln = item.line()
                for end in (ln.p1(), ln.p2()):
                    q = item.mapToScene(end)
                    d = math.hypot(q.x() - raw.x(), q.y() - raw.y())
                    if d <= best_d:
                        best, best_d, marker = QPointF(q), d, QPointF(q)
        if marker != self._snap_marker:
            self._snap_marker = marker
            self.viewport().update()
        return best

    def _opening_fits_wall(self, item, hit=None) -> bool:
        """H-plan walk bug 2: a door / window / opening wider than the wall or room edge it
        lands on is refused at its first placement (it went in overhanging a 5 ft bay wall
        with no message). The same wall-fit rule and message as typing a width in
        Properties (items.opening_run_in). True when it fits or no wall length is known."""
        from items import opening_run_in, opening_width_in, opening_fit_text, opening_kind_name
        if item is None:
            return True
        width = opening_width_in(item)
        try:
            run = opening_run_in(item, [i for i in self.scene().items() if i is not item])
        except (AttributeError, TypeError, ValueError, RuntimeError):
            run = None
        if run is None:
            if hit is None:
                c = self._opening_center(item)
                hit = self._opening_hit(c, 2.0) if c is not None else None
            if hit is not None and len(hit) > 4:
                try:
                    run = float(hit[4])
                except (TypeError, ValueError):
                    run = None
        if run is None or width <= run + 0.5:
            return True
        self.status_notice.emit(opening_fit_text(opening_kind_name(item), width, run)
                                + '. Nothing was added; pick a narrower size or a longer wall.')
        return False

    @staticmethod
    def _opening_center(item):
        from items import opening_width_in
        w = opening_width_in(item)
        if isinstance(item, WindowItem):
            return item.mapToScene(float(item.dx) / 2.0, float(item.dy) / 2.0)
        if w > 0:
            return item.mapToScene(w / 2.0, 0.0)
        return item.pos()

    def _opening_on_wall(self, item) -> bool:
        """True when a door, window or cased opening sits on a wall."""
        if item is None:
            return False
        if isinstance(item, (DoorItem, WindowItem)):
            return bool(getattr(item, 'wall_id', None) or getattr(item, '_room_edge', False))
        hit = self._nearest_wall_hit(item.pos(), reach=1.0)
        if hit is None and getattr(item, '_room_edge', False):
            hit = self._nearest_room_edge_hit(item.pos(), reach=1.0)
        return hit is not None

    def _prompt_text_at(self, pt: QPointF):
        """Text tool: ask for the label once the click is done (CP-UI-024)."""
        text, ok = QInputDialog.getText(self, 'Add Text', 'Enter label:')
        if ok and text.strip():
            item = TextItem(text.strip(), self._text_size)
            item.setPos(pt)
            self.scene().addItem(item)
            item._layer_idx = self._active_layer
            self._apply_layer_state(item, notify=True)
            self._undo_stack.push(_AddCmd(self.scene(), item))

    def _apply_layer_state(self, item, notify: bool = False):
        """Give an item its layer's visibility and lock (CP-UI-031/032/033).

        The item's own lock (Lock button) and the layer lock are kept apart:
        it is movable only when neither is set, and selectable unless the
        layer is locked, so a hand-locked item can still be picked and
        unlocked.
        """
        idx = getattr(item, '_layer_idx', 0)
        layer = self._layers[idx] if 0 <= idx < len(self._layers) else None
        layer_locked = bool(layer and layer.get('locked'))
        self._sync_item_visible(item)
        if hasattr(item, 'to_dict'):
            own = bool(getattr(item, '_locked', False))
            item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable,
                         not (layer_locked or own))
            item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable,
                         not layer_locked)
        if notify and layer is not None and (layer_locked or not layer.get('visible', True)):
            state = 'hidden' if not layer.get('visible', True) else 'locked'
            if layer_locked and not layer.get('visible', True):
                state = 'hidden and locked'
            self.status_notice.emit(
                f'Drawn on layer \u201c{layer.get("name", "")}\u201d, which is {state}. '
                'Change it on the Layers tab.')

    def scale(self, sx, sy):
        """QGraphicsView.scale with zoom limits (CP-UI-025)."""
        cur = abs(self.transform().m11()) or 1.0
        target = cur * abs(sx)
        if sx == sy and sx > 0:
            clamped = min(max(target, ZOOM_MIN), ZOOM_MAX)
            if abs(clamped - target) > 1e-12:
                f = clamped / cur
                sx = sy = f
            if abs(sx - 1.0) < 1e-12:
                return
        super().scale(sx, sy)

    def _queue_scene_grow(self, *_):
        if self._grow_pending:
            return
        self._grow_pending = True
        QTimer.singleShot(0, self._grow_scene_rect)

    def _grow_scene_rect(self, extra: QPointF | None = None):
        """Grow (never shrink) the sheet to fit the drawing plus 50 ft (CP-UI-027)."""
        self._grow_pending = False
        try:
            sc = self.scene()
        except RuntimeError:
            return
        if sc is None:
            return
        rect = QRectF(sc.sceneRect())
        want = sc.itemsBoundingRect()
        if extra is not None:
            want = want.united(QRectF(extra, extra).adjusted(-1, -1, 1, 1))
        if want.isEmpty():
            return
        want = want.adjusted(-SCENE_GROW, -SCENE_GROW, SCENE_GROW, SCENE_GROW)
        if rect.contains(want):
            return
        sc.setSceneRect(rect.united(want))

    def _fmt_pos(self, pt: QPointF) -> str:
        # CP-UI-060: the same ft-in format as the plan labels and Properties.
        from items import _ft
        scale_str = f'  [{self.scale_ratio}:1 scale]'
        return f"X: {_ft(pt.x() / 12.0)}   Y: {_ft(pt.y() / 12.0)}{scale_str}"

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
        try:
            self._rh().paint(painter)          # UX2-2 resize handles
        except Exception:
            __import__('crash_log').note_swallowed('canvas.CADCanvas.drawForeground')
        super().drawForeground(painter, rect)
        mk = getattr(self, '_snap_marker', None)
        if mk is not None and self._tool == TOOL_WALL:
            # CP-UI-019: square on the wall end being snapped to.
            m11 = abs(self.transform().m11()) or 1.0
            h = 5.0 / m11
            painter.save()
            painter.setPen(QPen(QColor('#40d0ff'), 0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(mk.x() - h, mk.y() - h, 2 * h, 2 * h))
            painter.restore()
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
        import items as _items
        _items.lbl_frame_reset(painter)     # CP-UI-038: new frame, no labels yet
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

    def _rh(self):
        rh = getattr(self, '_resize_handles', None)
        if rh is None:
            import resize_handles
            rh = self._resize_handles = resize_handles.CanvasHandles(self)
        return rh

    def mousePressEvent(self, event):
        # UX2-2: a press on a resize handle of the selected item starts a resize (one undo step)
        if self._tool == TOOL_SELECT and self._rh().press(event):
            return
        # middle-mouse pan, and a left drag with the Pan tool (the Pan tool used to
        # fall through to the drawing code and never scrolled)
        if (event.button() == Qt.MouseButton.MiddleButton
                or (event.button() == Qt.MouseButton.LeftButton
                    and self._tool == TOOL_PAN)):
            self._pan_last = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        if self._tool == TOOL_SELECT:
            if (event.button() == Qt.MouseButton.LeftButton
                    and self._space_down):
                # Space + drag pans (CP-UI-008); a plain drag on empty space
                # now draws a selection box (RubberBandDrag, set_tool).
                self._sel_pan_last = event.position()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return
            if (event.button() == Qt.MouseButton.LeftButton
                    and event.modifiers() & Qt.KeyboardModifier.AltModifier):
                # Alt-click cycles through overlapping items under the cursor.
                if self.cycle_pick(event.pos()) is not None:
                    self._move_origins = {i: i.pos() for i in self.scene().selectedItems()}
                    event.accept()
                    return
            if event.button() == Qt.MouseButton.LeftButton:
                mods = event.modifiers()
                multi = bool(mods & (Qt.KeyboardModifier.ControlModifier
                                     | Qt.KeyboardModifier.ShiftModifier))
                if not multi:
                    stack = self._selectable_stack(event.pos())
                    pick = self._pick_stacked_item(stack, event.pos())
                    if pick is not None:
                        self._stack_raise = (pick, pick.zValue())
                        pick.setZValue(1_000_000.0)
            self._move_origins = {}
            super().mousePressEvent(event)
            # Record positions after Qt selects item(s), before any drag
            self._move_origins = {i: i.pos() for i in self.scene().selectedItems()}
            return

        if (event.button() == Qt.MouseButton.LeftButton
                and self._tool == TOOL_WALL and self._wall_chain
                and self._preview is not None):
            event.accept()      # the release places the next corner
            return

        if event.button() == Qt.MouseButton.LeftButton:
            raw_pt = self.mapToScene(event.position().toPoint())
            if self._tool == TOOL_ROOF:
                if getattr(self, 'roof_snap_enabled', True):
                    from roof_sections import snap_roof_point
                    pt = snap_roof_point(
                        raw_pt, self.scene(),
                        grid_step=(self._snap if getattr(self, '_snap_on', True) else None))
                else:
                    pt = raw_pt
            else:
                pt = self._snap_pt(raw_pt)
                if self._tool == TOOL_WALL:
                    pt = self._wall_snap_pt(raw_pt, pt)
            self._drawing    = True
            self._draw_start = pt

            if self._tool in (TOOL_ROOM, TOOL_DECK):
                self._preview = RoomItem(0, 0)
                if self._tool == TOOL_DECK:
                    self._preview.kind = 'Deck'
                    self._preview.label = ''
                    # Start with the design height so Properties never shows a blank field.
                    from takeoff_rules import DECK_DEFAULT_HEIGHT_IN
                    self._preview.deck_height_in = DECK_DEFAULT_HEIGHT_IN
                    for _k, _v in (getattr(self, '_deck_tool_opts', None) or {}).items():
                        setattr(self._preview, _k, _v)
                self._apply_draw_elev(self._preview)
                self._preview.setPos(pt)
                self._preview.setOpacity(0.60)
                self.scene().addItem(self._preview)

            elif self._tool == TOOL_ROOF:
                self._preview = RoofItem(0, 0, self._roof_pitch)
                if getattr(self, '_roof_style', ''):
                    self._preview.roof_style = str(self._roof_style)
                if getattr(self, '_roof_dormer', False):
                    self._preview.dormer = True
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
                    if self._preview.door_style != 'overhead':
                        self._preview.set_door_type(getattr(self, '_door_type', 'single'))
                self._apply_draw_elev(self._preview)
                self._preview.setPos(pt)
                self._preview.setOpacity(0.60)
                self.scene().addItem(self._preview)
                hit = self._opening_hit(pt)
                if hit:
                    width = (self._preview.width_in
                             if isinstance(self._preview, CasedOpeningItem)
                             else self._preview.door_width)
                    self._place_opening_on_wall(self._preview, hit, width)

            elif self._tool == TOOL_WINDOW:
                self._preview = WindowItem(self._window_width, 0)
                self._apply_draw_elev(self._preview)
                self._preview.setPos(pt)
                self._preview.setOpacity(0.60)
                self.scene().addItem(self._preview)
                hit = self._opening_hit(pt)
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
                self._apply_layer_state(post, notify=True)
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
                # CP-UI-024: ask after the click has finished, not inside
                # the press, so the release does not land in the dialog.
                self._drawing = False
                QTimer.singleShot(0, lambda p=QPointF(pt): self._prompt_text_at(p))

            elif self._tool == TOOL_FIXTURE and self._fixture_type:
                if is_cased_catalog_key(self._fixture_type):
                    width = cased_width_from_catalog(
                        self._fixture_type, self._door_width)
                    self._preview = CasedOpeningItem(width)
                    self._apply_draw_elev(self._preview)   # Walk #33 bug 1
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
                    # Walk #33 bug 1: stamp the active floor (Floor switcher /
                    # Design tab) on fixtures, windows and doors from the
                    # Elements panel, the same as rooms, decks and walls.
                    self._apply_draw_elev(item)
                    item._layer_idx = self._active_layer
                    self.scene().addItem(item)
                    self._apply_layer_state(item, notify=True)
                    self._undo_stack.push(_AddCmd(self.scene(), item))
                    self._drawing = False

            event.accept()

    def mouseMoveEvent(self, event):
        self._last_view_pos = event.position().toPoint()
        if getattr(self, '_resize_handles', None) is not None and self._resize_handles.move(event):
            return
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

        # middle-mouse pan / Pan tool left drag
        if (hasattr(self, '_pan_last')
                and event.buttons() & (Qt.MouseButton.MiddleButton
                                       | Qt.MouseButton.LeftButton)):
            delta = event.position() - self._pan_last
            self._pan_last = event.position()
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - int(delta.x()))
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - int(delta.y()))
            event.accept()
            return

        raw_scene = self.mapToScene(event.position().toPoint())
        pt = self._snap_pt(raw_scene)
        if self._tool == TOOL_WALL:
            pt = self._wall_snap_pt(raw_scene, pt)
            if (self._drawing and self._draw_start is not None
                    and event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                # Shift = ortho: keep the wall level or plumb (CP-UI-019).
                s = self._draw_start
                if abs(pt.x() - s.x()) >= abs(pt.y() - s.y()):
                    pt = QPointF(pt.x(), s.y())
                else:
                    pt = QPointF(s.x(), pt.y())
        elif self._snap_marker is not None:
            self._snap_marker = None
            self.viewport().update()
        self.status_message.emit(self._wall_len_prompt() if self._typed_len
                                 else self._fmt_pos(pt))

        if self._drawing and self._preview:
            s = self._draw_start
            if self._tool in (TOOL_ROOM, TOOL_ROOF, TOOL_DECK):
                cur_pt = pt
                if self._tool == TOOL_ROOF:
                    raw_m = self.mapToScene(event.position().toPoint())
                    if getattr(self, 'roof_snap_enabled', True):
                        from roof_sections import snap_roof_point
                        cur_pt = snap_roof_point(
                            raw_m, self.scene(), exclude=self._preview,
                            grid_step=(self._snap if getattr(self, '_snap_on', True) else None))
                    else:
                        cur_pt = raw_m
                x = min(s.x(), cur_pt.x())
                y = min(s.y(), cur_pt.y())
                w = abs(cur_pt.x() - s.x())
                h = abs(cur_pt.y() - s.y())
                self._preview.setPos(x, y)
                self._preview.setRect(0, 0, w, h)
                if self._tool == TOOL_ROOF:
                    self._preview.pitch = self._roof_pitch
            elif self._tool == TOOL_WALL:
                ln = self._preview.line()
                self._preview.setLine(ln.x1(), ln.y1(), pt.x(), pt.y())

            elif (self._tool == TOOL_DOOR
                    or isinstance(self._preview, CasedOpeningItem)):
                hit = self._opening_hit(pt)
                width = (self._preview.width_in
                         if isinstance(self._preview, CasedOpeningItem)
                         else self._preview.door_width)
                if hit:
                    self._place_opening_on_wall(self._preview, hit, width)
                else:
                    self._preview._room_edge = False
                    if isinstance(self._preview, DoorItem):
                        self._preview.detach_from_wall()
                    dx = pt.x() - self._draw_start.x()
                    dy = pt.y() - self._draw_start.y()
                    if math.hypot(dx, dy) > 1:
                        self._preview.setRotation(
                            math.degrees(math.atan2(dy, dx)))

            elif self._tool == TOOL_WINDOW:
                hit = self._opening_hit(pt)
                if hit:
                    self._place_opening_on_wall(
                        self._preview, hit, float(self._window_width))
                else:
                    self._preview._room_edge = False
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

    def _pick_stacked_item(self, stack, view_pos=None):
        """Prefer the room on the shown floor; on All floors, topmost then cycle."""
        roof = self._roof_over_pad(stack, view_pos)
        if roof is not None:
            return roof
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

    def _roof_over_pad(self, stack, view_pos):
        """Barndo walk bug 12: a click on a drawn roof picks the roof, not the porch /
        stoop / deck pad of a door (or a Deck / Porch / Patio room) that lies under it.
        A repeat click on the selected roof, Tab and Alt-click still reach the item below."""
        if not stack or view_pos is None or isinstance(stack[0], RoofItem):
            return None
        top = stack[0]
        if isinstance(top, DoorItem):
            hit = getattr(top, 'opening_hit', None)
            if hit is None or hit(self.mapToScene(view_pos)):
                return None                 # on the door itself: the door wins
        elif not (isinstance(top, RoomItem)
                  and str(getattr(top, 'kind', '') or '') in ('Deck', 'Porch', 'Patio')):
            return None
        roofs = [it for it in stack if isinstance(it, RoofItem)]
        want = getattr(self, '_plan_floor', None)
        if want is not None:
            want = parse_story(want, 1)
            roofs = [it for it in roofs if parse_story(getattr(it, 'story', 1), 1) == want] or roofs
        if not roofs or any(r.isSelected() for r in roofs):
            return None
        return roofs[0]

    def cycle_pick(self, view_pos, reverse=False):
        """Tab / Alt-click: select the next selectable item under view_pos (topmost
        first, wrapping), so an upper deck over a 1st-floor deck can be picked.
        Returns the picked item or None."""
        stack = [it for it in self._selectable_stack(view_pos)
                 if it is not getattr(self, '_preview', None)]
        if not stack:
            return None
        sel = [it for it in stack if it.isSelected()]
        if len(sel) == 1:
            i = stack.index(sel[0]) + (-1 if reverse else 1)
            pick = stack[i % len(stack)]
        else:
            pick = stack[-1] if reverse and len(stack) > 1 else stack[0]
        sc = self.scene()
        sc.blockSignals(True)
        sc.clearSelection()
        sc.blockSignals(False)
        pick.setSelected(True)
        try:
            what = pick.info_str().split('\n')[0] if hasattr(pick, 'info_str') else type(pick).__name__
            if getattr(pick, 'kind', None) in ('Deck', 'Porch', 'Patio'):
                what = str(pick.kind)
            st = getattr(pick, 'story', None)
            if st not in (None, ''):
                what += f' (floor {parse_story(st, 1)})'
            self.status_notice.emit(
                f'{what}: item {stack.index(pick) + 1} of {len(stack)} under the cursor. '
                'Tab or Alt-click picks the next one.')
        except Exception:
            _crash_log.note_swallowed('canvas.CADCanvas.cycle_pick')
        return pick

    def _cursor_view_pos(self):
        from PySide6.QtGui import QCursor
        p = self.viewport().mapFromGlobal(QCursor.pos())
        if self.viewport().rect().contains(p):
            return p
        return getattr(self, '_last_view_pos', None)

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
        if (event.button() == Qt.MouseButton.LeftButton and self._tool == TOOL_SELECT):
            # Cape Cod walk bug 14: a click on empty plan with nothing selected
            # (no selection change, so no signal) still shows Building properties.
            QTimer.singleShot(0, self._emit_if_nothing_selected)
        if getattr(self, '_resize_handles', None) is not None and self._resize_handles.release(event):
            return
        self._restore_stack_raise()
        # end select-mode left-drag pan
        if (event.button() == Qt.MouseButton.LeftButton
                and hasattr(self, '_sel_pan_last')):
            del self._sel_pan_last
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return

        if (event.button() == Qt.MouseButton.MiddleButton
                or (event.button() == Qt.MouseButton.LeftButton
                    and hasattr(self, '_pan_last'))):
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

        if (event.button() == Qt.MouseButton.LeftButton and self._drawing
                and self._tool == TOOL_WALL and self._preview is not None):
            self._wall_release()
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton and self._drawing:
            keep = False
            if self._preview:
                if self._tool in (TOOL_ROOM, TOOL_ROOF, TOOL_DECK):
                    r    = self._preview.rect()
                    min_sz = (1.0 if (self._tool == TOOL_ROOF
                                      and not getattr(self, 'roof_snap_enabled', True))
                              else self._snap)
                    keep = r.width() >= min_sz and r.height() >= min_sz
                elif self._tool == TOOL_WALL:
                    keep = self._preview.line().length() >= self._snap

                elif self._tool == TOOL_DOOR or isinstance(self._preview, CasedOpeningItem):
                    # CP-UI-022: an opening must sit on a wall.
                    keep = self._opening_on_wall(self._preview)
                    if not keep:
                        self.status_notice.emit(
                            'Click on a wall or room edge to place a door or opening '
                            '(within 3 ft of the line). Nothing was added.')
                    else:
                        keep = self._opening_fits_wall(self._preview)

                elif self._tool == TOOL_WINDOW:
                    keep = self._opening_on_wall(self._preview)
                    if not keep:
                        self.status_notice.emit(
                            'Click on a wall or room edge to place a window '
                            '(within 3 ft of the line). Nothing was added.')
                    else:
                        keep = self._opening_fits_wall(self._preview)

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
                    hook = getattr(self, '_upper_floor_elev_hook', None)
                    if hook is not None:        # Barndo walk bug 8
                        hook(self._preview)
                    if isinstance(self._preview, CasedOpeningItem):
                        self._preview._refresh_host_walls()
                    self._apply_layer_state(self._preview, notify=True)
                    self._interior_door_default(self._preview)
                    self._undo_stack.push(_AddCmd(self.scene(), self._preview))
                    # CP-UI-023: the Line tool stays active like the others.
                else:
                    self.scene().removeItem(self._preview)

            self._preview    = None
            self._drawing    = False
            self._draw_start = None
            if self._snap_marker is not None:
                self._snap_marker = None
                self.viewport().update()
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
                    self._push_move(moved)
                self._move_origins = {}

    def _push_move(self, moved):
        """One undo step for a finished select-mode drag.  BUG-6f760a3-1: a dragged wall carries the
        rooms whose edge lies on it (same rule as the 3D wall move), in the same undo step."""
        follow = {}
        if any(getattr(it, 'item_type', None) == 'wall' for it, _o, _n in moved):
            try:
                import edit3d
                follow = edit3d.rooms_follow_moved_walls(moved)
            except Exception:
                _crash_log.note_swallowed('canvas._push_move')
                follow = {}
        if not follow:
            self._undo_stack.push(_MoveCmd(moved))
            return
        import edit3d
        edit3d.apply_wall_lines(follow)

        def _a(m=dict(follow)):
            edit3d.apply_wall_lines(m)

        def _r(m=dict(follow)):
            edit3d.revert_wall_lines(m)
        st = self._undo_stack
        st.beginMacro(f'Move {len(moved)} item(s)')
        try:
            st.push(_MoveCmd(moved))
            st.push(_PropCmd('Rooms follow the wall', _a, _r))
        finally:
            st.endMacro()

    def scrollContentsBy(self, dx: int, dy: int):
        super().scrollContentsBy(dx, dy)
        self.viewport_changed.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.viewport_changed.emit()

    # ── Click-to-click walls and typed length (CP-UI-019) ─────────────────────
    # A drag still draws one wall.  A click without a drag starts a chain:
    # each later click adds a wall from the last corner.  Double-click, Esc,
    # Enter with nothing typed, or clicking the first corner again ends it.
    # While chaining, type a length (12'-6", 12 6, 150) and press Enter to
    # place a wall of exactly that length toward the mouse.

    def _wall_release(self):
        w = self._preview
        if w.line().length() >= self._snap:
            closes = (self._wall_chain and self._wall_chain_first is not None
                      and QLineF(w.mapToScene(w.line().p2()),
                                 self._wall_chain_first).length() < 0.5)
            self._commit_wall_preview(chain=self._wall_chain and not closes)
            if closes:
                self._end_wall_chain()
        elif not self._wall_chain:
            self._wall_chain = True
            self._wall_chain_first = QPointF(self._draw_start)
            self.status_notice.emit(
                'Click the next corner. Type a length and press Enter for an '
                'exact wall. Double-click or Esc to finish.')
        else:
            self._end_wall_chain()

    def _commit_wall_preview(self, chain: bool):
        w = self._preview
        end = w.mapToScene(w.line().p2())
        w._layer_idx = self._active_layer
        w.setOpacity(1.0)
        self._apply_layer_state(w, notify=True)
        self._undo_stack.push(_AddCmd(self.scene(), w))
        self._preview = None
        self._typed_len = ''
        if chain:
            self._draw_start = QPointF(end)
            self._preview = WallItem(end.x(), end.y(), end.x(), end.y(),
                                     self._wall_type)
            self._apply_draw_elev(self._preview)
            self._preview.setOpacity(0.60)
            self.scene().addItem(self._preview)
            self._drawing = True
        else:
            self._drawing = False
            self._draw_start = None
            if self._snap_marker is not None:
                self._snap_marker = None
                self.viewport().update()

    def _end_wall_chain(self):
        if self._preview is not None and self._preview.scene() is self.scene():
            self.scene().removeItem(self._preview)
        self._preview = None
        self._drawing = False
        self._draw_start = None
        self._wall_chain = False
        self._wall_chain_first = None
        self._typed_len = ''
        if self._snap_marker is not None:
            self._snap_marker = None
            self.viewport().update()

    def _wall_len_prompt(self) -> str:
        return f'Wall length: {self._typed_len}   (Enter places it, Esc cancels)'

    def _wall_typed_key(self, event) -> bool:
        k, t = event.key(), event.text()
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not self._typed_len:
                self._end_wall_chain()
                return True
            from rulers import parse_length_in
            text, self._typed_len = self._typed_len, ''
            L = parse_length_in(text)
            if L is None:
                self.status_notice.emit(
                    f'Could not read "{text}" as a length. Try 12\'-6", 12 6 or 150.')
                return True
            ln = self._preview.line()
            dx, dy = ln.dx(), ln.dy()
            n = math.hypot(dx, dy)
            ux, uy = (dx / n, dy / n) if n > 1e-6 else (1.0, 0.0)
            self._preview.setLine(ln.x1(), ln.y1(),
                                  ln.x1() + ux * L, ln.y1() + uy * L)
            self._commit_wall_preview(chain=True)
            return True
        if k == Qt.Key.Key_Backspace and self._typed_len:
            self._typed_len = self._typed_len[:-1]
            self.status_message.emit(self._wall_len_prompt())
            return True
        if t and len(t) == 1 and (t.isdigit() or (self._typed_len and t in '\'" -./')):
            self._typed_len += t
            self.status_message.emit(self._wall_len_prompt())
            return True
        return False

    def rename_room(self, item) -> bool:
        """Ask for a room name (double-click, or right-click Rename... - hillside walk
        want 6). One undo step; True when the name changed."""
        name, ok = QInputDialog.getText(
            self, 'Room Label',
            'Enter a name for this room/section:',
            text=item.label)
        if not ok:
            return False
        new = name.strip()
        old = item.label
        if new == old:
            return False

        def _a(it=item, v=new):
            it.label = v; it.update()

        def _r(it=item, v=old):
            it.label = v; it.update()
        _a()
        self._undo_stack.push(_PropCmd('Rename room', _a, _r))
        return True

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
            self.rename_room(item)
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

            selected = self._skip_locked(list(selected), 'deleted')
            if selected:
                self._undo_stack.push(_MultiDelCmd(self.scene(), selected))

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1.0 / 1.15
        self.scale(factor, factor)
        self.viewport_changed.emit()

    def event(self, event):
        """Bare R rotates. It must not also fire a window tool shortcut.
        Tab / Shift+Tab in Select cycles the items under the cursor (not focus)."""
        if (event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab)
                and self._tool == TOOL_SELECT
                and not (event.modifiers() & Qt.KeyboardModifier.ControlModifier)):
            pos = self._cursor_view_pos()
            if pos is not None:
                self.cycle_pick(pos, reverse=event.key() == Qt.Key.Key_Backtab
                                or bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            event.accept()
            return True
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

    def rotate_selected_roofs(self) -> int:
        """Rotate selected RoofItem(s) 90 degrees clockwise."""
        roofs = [it for it in self.scene().selectedItems() if isinstance(it, RoofItem)]
        if not roofs:
            return 0
        for it in roofs:
            it.rotate_90()
        self.selection_changed.emit(self.scene().selectedItems())
        return len(roofs)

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
        if (self._tool == TOOL_WALL and self._wall_chain
                and self._preview is not None and self._wall_typed_key(event)):
            event.accept()
            return

        if k in _ARROW:
            sel = [i for i in self.scene().selectedItems()
                   if hasattr(i, 'to_dict') and not getattr(i, '_locked', False)]
            if sel:
                # Shift = 1-inch fine step; otherwise the snap increment,
                # or 1 inch when snap is off (CP-UI-026).
                fine = bool(mods & Qt.KeyboardModifier.ShiftModifier) or not self._snap_enabled
                step  = 1.0 if fine else self._snap
                delta = _ARROW[k] * step
                data  = [(it, it.pos(), it.pos() + delta) for it in sel]
                # Consecutive nudges of the same items are one undo step.
                self._undo_stack.push(_MoveCmd(data, merge_key='nudge'))
                event.accept()
                return

        if k == Qt.Key.Key_Space and not event.isAutoRepeat():
            # Space + left-drag pans in Select (CP-UI-008).
            self._space_down = True
            if self._tool == TOOL_SELECT:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return

        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected()
        elif k == Qt.Key.Key_R:
            delta = -90.0 if mods & Qt.KeyboardModifier.ShiftModifier else 90.0
            self._rotate_selection(delta)
            event.accept()
            return
        elif k == Qt.Key.Key_Escape and self._wall_chain:
            self._end_wall_chain()
        elif k == Qt.Key.Key_Escape:
            if self._drawing and self._preview:
                self.scene().removeItem(self._preview)
                self._preview = None
                self._drawing = False
            elif self._tool not in (TOOL_SELECT, TOOL_PAN):
                # Cape Cod walk bug 16: Esc with nothing being drawn drops the
                # placement tool (Window, Door, Room ...) back to Select.
                self._esc_to_select()
            event.accept()
            return
        else:
            super().keyPressEvent(event)

    def _emit_if_nothing_selected(self):
        try:
            if not self.scene().selectedItems():
                self.selection_changed.emit([])
        except RuntimeError:
            pass

    def _esc_to_select(self):
        win = self.window()
        if hasattr(win, '_set_tool'):
            win._set_tool(TOOL_SELECT)
        else:
            self.set_tool(TOOL_SELECT)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_down = False
            if self._tool == TOOL_SELECT and not hasattr(self, '_sel_pan_last'):
                self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self._space_down = False
        super().focusOutEvent(event)

    def _skip_locked(self, items, verb: str):
        """Drop hand-locked items from an edit and say so (CP-UI-009)."""
        locked = [i for i in items if getattr(i, '_locked', False)]
        if locked:
            n = len(locked)
            self.status_notice.emit(
                f'{n} locked item{"s" if n != 1 else ""} not {verb}. '
                'Unlock it first (Properties > Unlock).')
        return [i for i in items if not getattr(i, '_locked', False)]

    def delete_selected(self):
        """Remove selected items via the undo stack. Locked items stay."""
        items = self._skip_locked(list(self.scene().selectedItems()), 'deleted')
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
               if isinstance(i, (DoorItem, WindowItem, FixtureItem, CasedOpeningItem, RoofItem))]
        sel = self._skip_locked(sel, 'rotated')
        if not sel:
            return
        cmds = []          # (label, apply, revert)
        notes = []         # shown once each, after the stack settles
        for item in sel:
            if isinstance(item, RoofItem):
                old_dir = int(getattr(item, 'slope_dir', 0) or 0) % 4
                old_ridge = item.ridge
                step = -1 if delta < 0 else 1
                new_dir = (old_dir + step) % 4
                new_ridge = 'x' if old_ridge != 'x' else 'y'
                def _apply_rf(it=item, sd=new_dir, rg=new_ridge):
                    it.slope_dir = sd
                    it.ridge = rg
                    it._ridge_saved = True
                    it.update()
                def _revert_rf(it=item, sd=old_dir, rg=old_ridge):
                    it.slope_dir = sd
                    it.ridge = rg
                    it._ridge_saved = True
                    it.update()
                cmds.append(('Rotate roof section 90°', _apply_rf, _revert_rf))
                continue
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

    def _restore_layer_state(self, state):
        """Restore a _layer_state snapshot (undo/redo of a layer change).

        cq-fix-integ: was _apply_layer_state (B1), renamed so it no longer shadows
        B6's per-item _apply_layer_state; items whose layer lock flips take B6's
        rule, so a hand lock (CP-UI-032) survives an undone/redone layer unlock.
        """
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
                self._apply_layer_state(it)
        self.layers_changed.emit()

    def _push_layer_change(self, label, before, after):
        """One undo step for a layer edit that is already applied."""
        self._undo_stack.push(_PropCmd(
            label, lambda: self._restore_layer_state(after),
            lambda: self._restore_layer_state(before)))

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
        moved = []
        for item in self.scene().items():
            li = getattr(item, '_layer_idx', 0)
            if li == idx:
                item._layer_idx = 0
                moved.append(item)
            elif li > idx:
                item._layer_idx = li - 1
        self._layers.pop(idx)
        if self._active_layer >= len(self._layers):
            self._active_layer = len(self._layers) - 1
        # CP-UI-033: moved items take Layer 0's visibility and lock.
        for item in moved:
            self._apply_layer_state(item)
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

    _GHOST_OPACITY = 0.28
    _BELOW = {2: 1, 1: 0}

    def _item_plan_ghost(self, item) -> bool:
        """One floor shown (2nd): the floor below stays on the plan, faded and not
        pickable, so upstairs rooms can be stacked over it."""
        want = getattr(self, '_plan_floor', None)
        if want is None or not getattr(self, '_ghost_below', True) or not hasattr(item, 'story'):
            return False
        below = self._BELOW.get(int(want))
        if int(want) == 0:
            # Cape Cod walk bug 13: on Basement the 1st floor's rooms and walls show
            # as faded outlines (no names) to line the basement up under the house;
            # its doors, windows, roofs and notes stay hidden.
            if getattr(item, 'item_type', '') not in ('room', 'wall'):
                return False
            below = 1
        return below is not None and parse_story(getattr(item, 'story', 1), 1) == below

    def _set_item_ghost(self, item, on: bool):
        F = QGraphicsItem.GraphicsItemFlag
        if on and not getattr(item, '_plan_ghost', False):
            item._plan_ghost = True
            item._ghost_saved = (item.opacity(), bool(item.flags() & F.ItemIsSelectable),
                                 bool(item.flags() & F.ItemIsMovable))
            item.setSelected(False)
            item.setOpacity(self._GHOST_OPACITY)
            item.setFlag(F.ItemIsSelectable, False)
            item.setFlag(F.ItemIsMovable, False)
        elif not on and getattr(item, '_plan_ghost', False):
            item._plan_ghost = False
            op, sel, mov = getattr(item, '_ghost_saved', (1.0, True, True))
            item.setOpacity(op)
            item.setFlag(F.ItemIsSelectable, sel)
            item.setFlag(F.ItemIsMovable, mov)

    def _sync_item_visible(self, item):
        ghost = self._item_plan_ghost(item)
        self._set_item_ghost(item, ghost)
        item.setVisible(self._item_layer_visible(item)
                        and (ghost or self._item_plan_visible(item)))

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
                    # CP-UI-032: a hand lock survives a layer unlock.
                    self._apply_layer_state(item)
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
        self._auto_posts = None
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
        ap = _auto_posts_clean(getattr(self, '_auto_posts', None))
        if ap:
            project['auto_posts'] = ap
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
            path, note = normalize_save_path(path)
            if note:
                self._save_note = note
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
        note = getattr(self, '_save_note', '')
        self._save_note = ''
        if note:
            try:
                win = self.window()
                if hasattr(win, 'statusBar'):
                    win.statusBar().showMessage(note, 10000)
            except Exception:
                _crash_log.note_swallowed('canvas.save_project.note')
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

    def _build_loaded_items(self, item_dicts, name='file', building_type=None):
        """Build every item off-scene first. Raises ProjectOpenError naming the
        first bad item, so a damaged file never touches the open drawing."""
        from door_styles import with_door_context
        item_dicts = with_door_context(item_dicts, building_type)   # UX1-fix: host wall + building type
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

    def open_project(self, path=None, *, as_template: bool = False) -> bool:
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
            _est = data.get('estimator') if isinstance(data.get('estimator'), dict) else {}
            built, unknown = self._build_loaded_items(
                data.get('items', []), name, building_type=_est.get('building_type'))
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
        self._auto_posts = _auto_posts_clean((data or {}).get('auto_posts'))
        if as_template:
            self.project_path = None
        else:
            self.project_path = path
            remember_file_dir(path)
        hook = getattr(self, '_after_open_hook', None)
        if hook is not None:              # Lake house walk carry-over 1 / N8
            try:
                hook()
            except Exception:
                _log.debug('after-open hook failed', exc_info=True)
        else:
            self.zoom_fit()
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
                        post_size: float, skip_existing: bool = False):
        """Place a grid of posts at spacing_x / spacing_y intervals (undoable).

        Uses the same grid as the material takeoff, so the far edge is a post
        and a leftover under 6 in stretches the last bay instead of adding a stub.
        """
        if spacing_x <= 0 or spacing_y <= 0:
            return
        from estimator import MaterialEstimator
        xs = MaterialEstimator._grid_positions(width, spacing_x)
        ys = MaterialEstimator._grid_positions(height, spacing_y)
        have = []
        if skip_existing:   # CP-UI-020: no doubled posts
            have = [(p.pos().x(), p.pos().y()) for p in self.scene().items()
                    if isinstance(p, PostItem) and p.parentItem() is None]
        posts = []
        for x in xs:
            for y in ys:
                px, py = origin_x + x, origin_y + y
                if any(abs(px - hx) < 1.0 and abs(py - hy) < 1.0 for hx, hy in have):
                    continue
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
        # CP-UI-047: say so before asking for a file name.
        rect = self.scene().itemsBoundingRect()
        if rect.isEmpty():
            QMessageBox.information(
                self, 'Export PNG', 'The drawing is empty, so there is nothing to export.')
            return False
        path = choose_file_path(
            self, 'Export PNG', 'PNG Images (*.png)', save=True)
        if not path:
            return False
        if not path.lower().endswith('.png'):
            path += '.png'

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
