"""
DennCad — CAD item classes
Scene coordinate unit: 1 = 1 inch
Grid minor: 12 in = 1 ft  |  Grid major: 48 in = 4 ft
"""

import copy
import math
import re
import uuid
import qt_compat  # noqa: F401  PySide6 shims; load before any item code
from PySide6.QtWidgets import (QGraphicsRectItem, QGraphicsLineItem, QGraphicsItem,
                             QGraphicsItemGroup, QStyleOptionGraphicsItem)
from PySide6.QtCore    import Qt, QRectF, QLineF, QPointF
from PySide6.QtGui     import (QPen, QBrush, QColor, QPainterPath,
                              QPolygonF, QFont, QFontMetricsF, QUndoCommand)
from door_styles import GARAGE_MIN_W_BARN_IN as _GARAGE_MIN_W_BARN_IN
from door_styles import (DOOR_STYLES, SWINGS, DIRECTIONS, DEFAULT_STYLE,
                         DEFAULT_SWING, DEFAULT_DIRECTION, DoorStyle,
                         validate_door_style, preset_for, DOOR_TYPES,
                         DEFAULT_DOOR_TYPE)
from metal_palette import (WallFinish, color_name, CLADDING, WAINSCOT_TYPES,
                          is_json_int, json_keep_num,
                           STONE_STYLES)
from wall_finish import finish_from_wall_dict

# ── Combined detach notice ────────────────────────────────────────────────────
# An edit that can shorten several walls at once (a room resize) collects every
# detached opening here and shows one total afterward, not one notice per wall.
_DETACH_SINKS: list = []


class collect_detached:
    """Context manager: openings detached inside it are listed, not announced."""

    def __enter__(self) -> list:
        self.gone: list = []
        _DETACH_SINKS.append(self.gone)
        return self.gone

    def __exit__(self, *exc) -> bool:
        _DETACH_SINKS.remove(self.gone)
        return False


def detach_notice_text(n: int) -> str:
    word = 'opening' if n == 1 else 'openings'
    return (f'{n} {word} detached: the wall is shorter than they are. '
            'Lengthen the wall to put them back.')


# ── Rotation undo command (used by _RotatableMixin) ───────────────────────────

class _RotateItemCmd(QUndoCommand):
    """Push after a drag-rotate gesture to make it undoable."""
    def __init__(self, item, old_angle: float, new_angle: float, parent=None):
        super().__init__('Rotate', parent)
        self._item = item
        self._old  = old_angle
        self._new  = new_angle

    def undo(self): self._item.setRotation(self._old)
    def redo(self): self._item.setRotation(self._new)


# ── Drag-rotation handle mixin ────────────────────────────────────────────────

class _RotatableMixin:
    """
    Adds a visible rotation-handle dot above the selected item.
    The user clicks and drags it to rotate around _rot_pivot_local().

    Subclasses must call _rot_setup() from __init__ and implement:
        _rot_pivot_local()  → QPointF   pivot point in item coords
        _rot_handle_local() → QPointF   handle circle centre in item coords
    They must also expand boundingRect() to include the handle area.
    """
    _ROT_R = 6   # handle circle radius (cosmetic pixels)

    def _rot_setup(self):
        self._rotating           = False
        self._rot_start_angle    = 0.0
        self._rot_start_rotation = 0.0
        self.setAcceptHoverEvents(True)

    # ── subclass interface ────────────────────────────────────────────────────

    def _rot_pivot_local(self) -> QPointF:
        raise NotImplementedError

    def _rot_handle_local(self) -> QPointF:
        raise NotImplementedError

    # ── hit-test ──────────────────────────────────────────────────────────────

    def _near_rot_handle(self, local_pos: QPointF) -> bool:
        hp = self._rot_handle_local()
        dx = local_pos.x() - hp.x()
        dy = local_pos.y() - hp.y()
        return (dx * dx + dy * dy) <= (self._ROT_R + 5) ** 2

    # ── drawing ───────────────────────────────────────────────────────────────

    def _draw_rot_handle(self, painter):
        if not self.isSelected():
            return
        hp = self._rot_handle_local()
        r  = self._ROT_R

        # Dashed stem from bounding-rect top-centre to handle
        br = self.boundingRect()
        stem_base = QPointF((br.left() + br.right()) / 2, br.top() + 2)
        stem_pen  = QPen(SEL_COLOR, 1)
        stem_pen.setCosmetic(True)
        stem_pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(stem_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(QLineF(stem_base, hp))

        # Handle circle
        cp = QPen(SEL_COLOR, 1.5)
        cp.setCosmetic(True)
        painter.setPen(cp)
        painter.setBrush(QBrush(QColor(20, 28, 52, 210)))
        painter.drawEllipse(QRectF(hp.x() - r, hp.y() - r, r * 2, r * 2))

        # Two short rotation-arrow arcs inside the circle
        painter.setBrush(Qt.BrushStyle.NoBrush)
        ar = r - 1.5
        arc_pen = QPen(SEL_COLOR, 1)
        arc_pen.setCosmetic(True)
        painter.setPen(arc_pen)
        for start_deg in (20, 200):
            arc_path = QPainterPath()
            arc_path.arcMoveTo(hp.x() - ar, hp.y() - ar, ar * 2, ar * 2, start_deg)
            arc_path.arcTo(QRectF(hp.x() - ar, hp.y() - ar, ar * 2, ar * 2),
                           start_deg, 120)
            painter.drawPath(arc_path)

    # ── mouse events ─────────────────────────────────────────────────────────

    def mousePressEvent(self, event):
        if (self.isSelected()
                and event.button() == Qt.MouseButton.LeftButton
                and self._near_rot_handle(event.pos())):
            self._rotating = True
            pivot = self.mapToScene(self._rot_pivot_local())
            m = event.scenePos()
            self._rot_start_angle    = math.degrees(
                math.atan2(m.y() - pivot.y(), m.x() - pivot.x()))
            self._rot_start_rotation = self.rotation()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._rotating:
            pivot = self.mapToScene(self._rot_pivot_local())
            m = event.scenePos()
            cur_angle = math.degrees(
                math.atan2(m.y() - pivot.y(), m.x() - pivot.x()))
            self.setRotation(self._rot_start_rotation
                             + (cur_angle - self._rot_start_angle))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._rotating:
            self._rotating = False
            old = self._rot_start_rotation
            new = self.rotation()
            if abs(new - old) > 0.05:
                # Navigate up to the canvas to access the undo stack
                scene = self.scene()
                stk = None
                if scene:
                    views = scene.views()
                    if views and hasattr(views[0], '_undo_stack'):
                        stk = views[0]._undo_stack
                if stk is not None:
                    # Revert → push undoable cmd → reapply via cmd
                    self.setRotation(old)
                    stk.push(_RotateItemCmd(self, old, new))
                # else: rotation stays applied; no undo record (e.g. in tests)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def hoverMoveEvent(self, event):
        if self.isSelected() and self._near_rot_handle(event.pos()):
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.unsetCursor()
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event):
        self.unsetCursor()
        super().hoverLeaveEvent(event)

# ── Colours / styles ──────────────────────────────────────────────────────────

WALL_COLOR  = QColor('#e0e8f0')
WALL_WIDTH  = 5          # cosmetic px

# Wall type registry:  key → (display_label, thickness_in_inches, color)
WALL_TYPES = {
    'interior':   ('Interior  (4")',    4.0,  QColor('#e0e8f0')),
    'exterior_6': ('Exterior  (6")',    6.0,  QColor('#c8d8f0')),
    'exterior_8': ('Exterior  (8")',    8.0,  QColor('#c8d8f0')),
    'structural': ('Structural (12")', 12.0,  QColor('#f0d0d0')),
}

ROOM_FILL   = QColor(40, 60, 95, 80)
ROOM_BORDER = QColor('#e0e8f0')
ROOM_BW     = 2          # cosmetic px

SEL_COLOR   = QColor('#ff6600')

# ── Print / PDF / PNG paper mode (dark ink on white) ──────────────────────────
PRINT_MODE = False


def set_print_mode(enabled: bool) -> None:
    """Switch item paint colours between on-screen (light-on-dark) and paper."""
    global PRINT_MODE, _LBL_BG, _LBL_PEN
    PRINT_MODE = bool(enabled)
    if PRINT_MODE:
        _LBL_BG  = QColor(255, 255, 255, 230)
        _LBL_PEN = QPen(QColor('#111111'), 0)
    else:
        _LBL_BG  = QColor(20, 28, 42, 210)
        _LBL_PEN = QPen(QColor('#ffffff'), 0)


def _ink(selected: bool = False, light: str = '#e0e8f0') -> QColor:
    """Stroke colour: orange if selected, black on paper, light on the dark canvas."""
    if selected:
        return SEL_COLOR
    if PRINT_MODE:
        c = QColor(light)
        return QColor('#111111') if c.lightness() > 140 else c
    return QColor(light)


# ── Selection highlight helper ────────────────────────────────────────────────

class _SelectableMixin:
    """Override paint to draw orange selection handles."""

    def _setup_base(self):
        self.item_id    = str(uuid.uuid4())
        self._layer_idx = 0
        self._locked    = False
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)

    def set_locked(self, locked: bool):
        self._locked = locked
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, not locked)



# ── Story helpers (1st floor=1, 2nd floor=2, Basement=0) ──────────────────────
# Combo order keeps 1st/2nd as indexes 0 and 1 so existing tests stay valid.

STORY_LABELS = ('1st floor', '2nd floor', 'Basement')


def parse_story(value, default=1) -> int:
    """Read a story number. 0 is basement. Missing or invalid use default."""
    if value is None or value == '':
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)


def story_to_index(story) -> int:
    return {1: 0, 2: 1, 0: 2}.get(parse_story(story, 1), 0)


def index_to_story(idx) -> int:
    try:
        return {0: 1, 1: 2, 2: 0}.get(int(idx), 1)
    except (TypeError, ValueError):
        return 1


def story_stamp(story):
    """Label for the Properties heading, or None on the default 1st floor."""
    s = parse_story(story, 1)
    if s == 1:
        return None
    if s == 0:
        return 'Story Basement'
    return f'Story {s}'


def write_story(d: dict, story) -> None:
    s = parse_story(story, 1)
    if s != 1:
        d['_story'] = s


# ── Room (rectangle) ──────────────────────────────────────────────────────────

_DECK_PORCH_RE = re.compile(r'deck|porch|balcony', re.IGNORECASE)


def is_deck_or_porch_label(label) -> bool:
    """True when a room label is a deck, porch, or balcony (Code Check)."""
    return bool(_DECK_PORCH_RE.search(str(label or '')))



# Per-room ceiling. Absent on old files; absent means flat. Only written
# when set to the non-default (cathedral) so a round-trip of an old file
# does not add the field. Code Queen can draw this in 3D from the same key.
CEILING_TYPE_DEFAULT = 'flat'
CEILING_TYPE_VALUES = ('flat', 'cathedral')


def normalize_ceiling_type(value, *, missing=CEILING_TYPE_DEFAULT) -> str:
    """Return 'flat' or 'cathedral'. None or a blank value uses *missing*."""
    if value is None:
        return missing
    text = str(value).strip().lower()
    if not text:
        return missing
    if text in ('cathedral', 'vaulted', 'vault'):
        return 'cathedral'
    if text in ('flat', 'level', 'standard'):
        return 'flat'
    return missing


def ceiling_type_from_dict(d) -> str:
    """Read ceiling_type from a room dict. A missing field is flat."""
    if not isinstance(d, dict) or 'ceiling_type' not in d:
        return CEILING_TYPE_DEFAULT
    return normalize_ceiling_type(d.get('ceiling_type'))


def write_ceiling_type(d: dict, value) -> None:
    """Write ceiling_type only when it is cathedral. Flat is omitted."""
    if normalize_ceiling_type(value) == 'cathedral':
        d['ceiling_type'] = 'cathedral'
    else:
        d.pop('ceiling_type', None)


DECK_OPTION_KEYS = ('joist_dir', 'joist_spacing', 'decking', 'decking_dir',
                    'attachment', 'footing_depth_in', 'post_size',
                    # hillside walk want 1: railing material, stairs to grade on/off
                    'rail_material', 'stairs_to_grade')
DECK_RAIL_MATERIALS = ('vinyl', 'wood', 'composite', 'aluminum', 'cable')


def room_deck_cover(cfg):
    """H-plan walk bug 4: a deck / porch room's own cover as a deck_cover.norm dict
    ({'style', 'roofing', 'pitch'}), or None when the room has none of its own (it then
    follows the plan-wide Deck cover). 'No cover' picked on the room is kept as style none."""
    if not isinstance(cfg, dict) or not cfg.get('style'):
        return None
    import deck_cover as _dcv
    return _dcv.norm(cfg)


class RoomItem(_SelectableMixin, QGraphicsRectItem):
    item_type = 'room'

    def __init__(self, w: float = 0, h: float = 0):
        QGraphicsRectItem.__init__(self, 0, 0, w, h)
        self._setup_base()
        self.setZValue(-10)          # floor area stays behind walls / doors / fixtures
        self.label = ''
        self.roof_pitch = None        # None follows the building pitch
        self.ridge_dir = None         # Tudor walk gap: 'x' / 'y' ridge (a cross gable); None auto
        self.story = 1
        self.elev_in = None           # floor elevation; None is story × ceiling
        self.deck_height_in = None    # walking-surface height; None/blank = unknown
        self.ceiling_type = CEILING_TYPE_DEFAULT  # 'flat' | 'cathedral'
        # Deck feature: Kind Room/Deck/Porch/Patio (None = not saved, old files)
        self.kind = None
        self.joist_dir = None          # 'x' | 'y' | None (auto)
        self.joist_spacing = None      # in o.c.
        self.decking = None            # '5/4 wood' | '2x' | 'composite'
        self.decking_dir = None        # 'perp' | 'diagonal'
        self.attachment = None         # 'auto' | 'attached' | 'freestanding'
        # H-plan walk bug 4: this deck / porch's own cover (awning / pergola) as a
        # deck_cover.norm dict; None follows the plan-wide Deck cover setting.
        self.deck_cover = None
        self.height_in = None          # wall height of this room; None = building walls
        self.fill_color = None         # '#rrggbb' from Style...; None = default room fill
        self.border_color = None       # '#rrggbb' from Style...; None = default border
        self.apply_style()

    def apply_style(self):
        """Pen and brush from the Style... colors (None keeps the default look).
        A picked fill keeps the default see-through amount so the grid and walls show."""
        pen = QPen(QColor(self.border_color) if self.border_color else ROOM_BORDER, ROOM_BW)
        pen.setCosmetic(True)
        self.setPen(pen)
        if self.fill_color:
            c = QColor(self.fill_color)
            c.setAlpha(ROOM_FILL.alpha())
            self.setBrush(QBrush(c))
        else:
            self.setBrush(QBrush(ROOM_FILL))
        self.update()

    # ── serialisation ─────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        r = self.rect()
        p = self.pos()
        d = {
            'type':  self.item_type,
            'id':    self.item_id,
            'x':     p.x(),
            'y':     p.y(),
            'w':     r.width(),
            'h':     r.height(),
            'label': self.label,
        }
        if self.roof_pitch:
            d['roof_pitch'] = self.roof_pitch
        if getattr(self, 'ridge_dir', None) in ('x', 'y'):
            d['ridge_dir'] = self.ridge_dir
        write_story(d, self.story)
        if self.elev_in:
            d['elev_in'] = float(self.elev_in)
        if self.deck_height_in is not None:
            d['deck_height_in'] = float(self.deck_height_in)
        write_ceiling_type(d, getattr(self, 'ceiling_type', CEILING_TYPE_DEFAULT))
        if getattr(self, 'kind', None):
            d['kind'] = str(self.kind)
        for k in DECK_OPTION_KEYS:
            v = getattr(self, k, None)
            if v not in (None, ''):
                d[k] = v
        own_cover = room_deck_cover(getattr(self, 'deck_cover', None))
        if own_cover is not None:
            d['deck_cover'] = own_cover
        if getattr(self, 'height_in', None):
            d['height_in'] = float(self.height_in)
        if getattr(self, 'fill_color', None):
            d['fill'] = str(self.fill_color)
        if getattr(self, 'border_color', None):
            d['border'] = str(self.border_color)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> 'RoomItem':
        item = cls(d['w'], d['h'])
        item.item_id = d['id']
        item.label   = d.get('label', '')
        raw = d.get('roof_pitch')
        try:
            item.roof_pitch = float(raw) if raw not in (None, '', 0, 0.0) else None
        except (TypeError, ValueError):
            item.roof_pitch = None
        item.ridge_dir = d.get('ridge_dir') if d.get('ridge_dir') in ('x', 'y') else None
        try:
            item.story = parse_story(d.get('_story', 1), 1)
        except (TypeError, ValueError):
            item.story = 1
        try:
            elev = d.get('elev_in')
            item.elev_in = float(elev) if elev not in (None, '', 0, 0.0) else None
        except (TypeError, ValueError):
            item.elev_in = None
        raw_dh = d.get('deck_height_in')
        if raw_dh in (None, ''):
            item.deck_height_in = None
        else:
            try:
                item.deck_height_in = float(raw_dh)
            except (TypeError, ValueError):
                item.deck_height_in = None
        item.ceiling_type = ceiling_type_from_dict(d)
        item.kind = d.get('kind') or None
        for k in DECK_OPTION_KEYS:
            setattr(item, k, d.get(k) if d.get(k) not in ('',) else None)
        item.deck_cover = room_deck_cover(d.get('deck_cover'))
        try:
            hv = d.get('height_in')
            item.height_in = float(hv) if hv not in (None, '', 0, 0.0) and float(hv) > 1.0 else None
        except (TypeError, ValueError):
            item.height_in = None
        for key, attr in (('fill', 'fill_color'), ('border', 'border_color')):
            v = d.get(key)
            setattr(item, attr, str(v) if v and QColor(str(v)).isValid() else None)
        item.apply_style()
        item.setPos(d['x'], d['y'])
        return item

    # ── info string for properties panel ──────────────────────────────────────

    def info_str(self) -> str:
        r = self.rect()
        w = r.width()  / 12
        h = r.height() / 12
        text = f"Room\n  {_ft(w)} × {_ft(h)}"
        stamp = story_stamp(self.story)
        if stamp:
            text += f"\n  {stamp}"
        if self.elev_in:
            text += f"\n  Floor {_ft(float(self.elev_in) / 12)}"
        if self.deck_height_in is not None:
            text += f"\n  Deck height {_ft(float(self.deck_height_in) / 12)}"
        if getattr(self, 'height_in', None):
            text += f"\n  Walls {_ft(float(self.height_in) / 12)}"
        if self.roof_pitch:
            text += f"\n  Roof {int(round(float(self.roof_pitch)))}/12"
        if getattr(self, 'ceiling_type', CEILING_TYPE_DEFAULT) == 'cathedral':
            text += f"\n  Cathedral ceiling"
        return text
    def paint(self, painter, option, widget=None):
        if PRINT_MODE:
            pen = QPen(_ink(self.isSelected()), ROOM_BW)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QBrush(QColor(0, 0, 0, 10)))
            painter.drawRect(self.rect())
        else:
            if parse_story(self.story, 1) == 0:
                painter.save()
                painter.setPen(QPen(_ink(self.isSelected()), 1.5))
                painter.setBrush(QBrush(QColor(70, 90, 130, 40)))
                painter.drawRect(self.rect())
                painter.restore()
            else:
                super().paint(painter, option, widget)
        if getattr(self, '_plan_ghost', False):
            # Hillside walk bug 4: a faded room from another floor (the floor below
            # shown under the one being drawn) is an outline only. Its name, story
            # stamp and size would read as rooms on this floor.
            return
        r  = self.rect()
        rw, rh = r.width(), r.height()
        font = QFont('Arial'); font.setPixelSize(9)
        painter.setFont(font)
        painter.setPen(QPen(_ink(self.isSelected()), 0))
        # Cape Cod walk bug 13: with All floors shown, each floor's tags sit in their own
        # band (basement lower, 2nd floor higher), so rooms stacked on the same footprint
        # do not print their names and sizes over each other.
        band = self._all_floors_band()
        stamp = story_stamp(self.story)
        if stamp:
            painter.drawText(
                QRectF(4, 4 + (12 if band < 0 else 0), rw - 8, 16),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, stamp)
        if self.label:
            painter.drawText(
                QRectF(4, 4 + band, rw - 8, rh - 8),
                Qt.AlignmentFlag.AlignCenter, self.label)
        elif getattr(self, 'kind', None) in ('Deck', 'Porch', 'Patio', 'Garage'):
            # Deck feature: an unnamed Deck / Porch / Patio (or Garage) shows its Kind.
            painter.drawText(
                QRectF(4, 4 + band, rw - 8, rh - 8),
                Qt.AlignmentFlag.AlignCenter, str(self.kind).upper())
        _lbl(painter, f'{_ft(rw / 12)} \u00d7 {_ft(rh / 12)}', rw / 2,
             rh - 4 - (12 if band > 0 else 24 if band < 0 else 0))

    def _all_floors_band(self) -> float:
        """Name offset (in) for this room's floor when every floor is shown."""
        st = parse_story(self.story, 1)
        if st == 1:
            return 0.0
        sc = self.scene()
        views = sc.views() if sc is not None else []
        if not views or getattr(views[0], '_plan_floor', None) is not None:
            return 0.0
        return 12.0 if st == 0 else -12.0


def _pitch_num(raw, default=4):
    """A roof pitch in inches of rise per 12 of run. Zero means unset."""
    try:
        n = int(round(float(raw)))
    except (TypeError, ValueError):
        return default
    return n if n > 0 else default


# ── Roof piece (axis-aligned rectangle the user drags) ───────────────────────

ROOF_PIECE_STYLES = ('gable', 'hip', 'shed', 'flat', 'gambrel', 'mansard')


class RoofItem(_SelectableMixin, QGraphicsRectItem):
    """One roof rectangle. Touching pieces share hips and valleys in 3D."""
    item_type = 'roof'

    def __init__(self, w: float = 0, h: float = 0, pitch: float = 4):
        QGraphicsRectItem.__init__(self, 0, 0, w, h)
        self._setup_base()
        self.setZValue(-4)            # over the room fill, under walls
        self.label = ''
        self.pitch = _pitch_num(pitch)
        self.story = 1
        self.plate_in = None          # eave height; None follows the walls
        self.peak_in = None           # ridge height; None follows the pitch
        self.ridge = 'y'              # 'y' spans the width, 'x' spans the depth
        # OWNER5 (GC-17 A1): a new piece always saves its ridge, 'y' too, so the
        # takeoff and 3D read it as a gable. A piece from an old file with no
        # 'ridge' key keeps saving none (old files load and re-save as before).
        self._ridge_saved = True
        self.ridge_at = None          # 0–1 from the low edge; None is the center
        self.overhang_in = None       # None uses the building overhang
        # Cape Cod walk bug 10 / want 1: the piece's own roof style ('' follows the
        # building's Roof style) and want 5 / bug 11: a dormer piece, built on the roof
        # under it in 3D.
        self.roof_style = ''
        self.dormer = False
        pen = QPen(QColor('#e8a040'), ROOM_BW)
        pen.setCosmetic(True)
        pen.setStyle(Qt.PenStyle.DashLine)
        self.setPen(pen)
        self.setBrush(QBrush(QColor(200, 120, 40, 55)))

    def to_dict(self) -> dict:
        r = self.rect()
        p = self.pos()
        d = {
            'type':  self.item_type,
            'id':    self.item_id,
            'x':     p.x(),
            'y':     p.y(),
            'w':     r.width(),
            'h':     r.height(),
            'label': self.label,
            'pitch': int(self.pitch),
        }
        write_story(d, self.story)
        if self.plate_in:
            d['plate_in'] = float(self.plate_in)
        if self.peak_in:
            d['peak_in'] = float(self.peak_in)
        if self.ridge == 'x' or getattr(self, '_ridge_saved', True):
            d['ridge'] = 'x' if self.ridge == 'x' else 'y'
        if self.ridge_at not in (None, ''):
            d['ridge_at'] = float(self.ridge_at)
        if self.overhang_in:
            d['overhang_in'] = float(self.overhang_in)
        if getattr(self, 'roof_style', ''):
            d['roof_style'] = str(self.roof_style)
        if getattr(self, 'dormer', False):
            d['dormer'] = True
        return d

    def plan_tag(self) -> str:
        """The roof tag on the plan (Barndo walk bug 7): the same pitch Properties shows,
        no pitch on a flat roof ("Flat 4/12" read as a contradiction), and a dormer says
        which dormer it builds (Gable / Shed dormer)."""
        pitch = f'{int(round(float(self.pitch)))}/12'
        if getattr(self, 'dormer', False):
            kind = 'Shed' if str(getattr(self, 'roof_style', '') or '') == 'shed' else 'Gable'
            return f'{kind} dormer {pitch}'
        style = self.effective_style()
        if style == 'flat':
            return 'Flat'
        if style != 'gable':
            return f'{style.capitalize()} {pitch}'
        return pitch

    def plan_tag_fit(self, painter, font):
        """Lake house walk carry-over 4: (box, font) that fit the plan tag inside a small
        roof piece (a 6 x 4 ft dormer cut "Gable dormer 6/12" off): wrap onto two lines,
        then shrink the font, never below 5 px."""
        from PySide6.QtGui import QFontMetricsF
        r = self.rect()
        box = QRectF(4, 4, max(1.0, r.width() - 8), max(1.0, r.height() - 18))
        tag = self.plan_tag()
        f = QFont(font)
        px = max(5, f.pixelSize() if f.pixelSize() > 0 else 11)
        flags = int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap)
        while True:
            f.setPixelSize(px)
            fm = QFontMetricsF(f)
            need = fm.boundingRect(box, flags, tag)
            if (need.width() <= box.width() + 0.5 and need.height() <= box.height() + 0.5) or px <= 5:
                return box, f
            px -= 1

    def effective_style(self) -> str:
        """The piece's own style, else the building's (set on the scene by the main
        window), else gable."""
        own = str(getattr(self, 'roof_style', '') or '')
        if own in ROOF_PIECE_STYLES:
            return own
        sc = self.scene()
        b = str(getattr(sc, '_denncad_roof_style', '') or '') if sc is not None else ''
        return b if b in ROOF_PIECE_STYLES else 'gable'

    @classmethod
    def from_dict(cls, d: dict) -> 'RoofItem':
        item = cls(d['w'], d['h'], d.get('pitch', d.get('roof_pitch', 4)))
        item.item_id = d['id']
        item.label   = d.get('label', '')
        try:
            item.story = parse_story(d.get('_story', 1), 1)
        except (TypeError, ValueError):
            item.story = 1
        item.ridge = 'x' if d.get('ridge') == 'x' else 'y'
        # OWNER6 (GC item 5): one-time upgrade of an old file. A roof with no
        # saved key is drawn with its ridge 'y', so it now carries 'y' in the
        # scene (and the next save), and the takeoff frames what is drawn.
        item._ridge_saved = True
        for attr, key in (
            ('plate_in', 'plate_in'),
            ('peak_in', 'peak_in'),
            ('overhang_in', 'overhang_in'),
        ):
            raw = d.get(key)
            try:
                setattr(item, attr, float(raw) if raw not in (None, '', 0, 0.0) else None)
            except (TypeError, ValueError):
                setattr(item, attr, None)
        raw = d.get('ridge_at')
        try:
            item.ridge_at = float(raw) if raw not in (None, '') else None
        except (TypeError, ValueError):
            item.ridge_at = None
        rs = str(d.get('roof_style') or '').lower()
        item.roof_style = rs if rs in ROOF_PIECE_STYLES else ''
        item.dormer = bool(d.get('dormer'))
        item.setPos(d['x'], d['y'])
        return item

    def _paint_roof_lines(self, painter, r):
        """Cape Cod walk bug 10: the plan shows the roof's ridge, and for a hip its four
        hips (mansard / gambrel: the break lines; shed: a heavy line on the high wall)."""
        style = self.effective_style()
        if getattr(self, 'dormer', False):
            # Barndo walk bug 7: a shed dormer shows its shed line, a gable one its ridge.
            style = 'shed' if str(getattr(self, 'roof_style', '') or '') == 'shed' else 'gable'
        x0, y0, x1, y1 = r.left(), r.top(), r.right(), r.bottom()
        w, h = x1 - x0, y1 - y0
        if w < 2 or h < 2:
            return
        painter.save()
        pen = QPen(QColor('#5a3a14') if PRINT_MODE else QColor('#f0b050'), 1.6)
        pen.setCosmetic(True)
        painter.setPen(pen)
        along_x = (self.ridge == 'x') if style == 'gable' else (w >= h)
        if style == 'gable':
            if along_x:
                painter.drawLine(QLineF(x0, (y0 + y1) / 2, x1, (y0 + y1) / 2))
            else:
                painter.drawLine(QLineF((x0 + x1) / 2, y0, (x0 + x1) / 2, y1))
        elif style == 'hip':
            if w >= h:
                cy, a = (y0 + y1) / 2, h / 2
                p0, p1 = QPointF(x0 + a, cy), QPointF(x1 - a, cy)
            else:
                cx, a = (x0 + x1) / 2, w / 2
                p0, p1 = QPointF(cx, y0 + a), QPointF(cx, y1 - a)
            painter.drawLine(QLineF(p0, p1))
            near0 = (QPointF(x0, y0), QPointF(x0, y1)) if w >= h else (QPointF(x0, y0), QPointF(x1, y0))
            near1 = (QPointF(x1, y0), QPointF(x1, y1)) if w >= h else (QPointF(x0, y1), QPointF(x1, y1))
            for c in near0:
                painter.drawLine(QLineF(c, p0))
            for c in near1:
                painter.drawLine(QLineF(c, p1))
        elif style in ('mansard', 'gambrel'):
            k = min(w, h) * 0.2
            if style == 'mansard':
                painter.drawRect(QRectF(x0 + k, y0 + k, w - 2 * k, h - 2 * k))
                for a, b in ((QPointF(x0, y0), QPointF(x0 + k, y0 + k)),
                             (QPointF(x1, y0), QPointF(x1 - k, y0 + k)),
                             (QPointF(x0, y1), QPointF(x0 + k, y1 - k)),
                             (QPointF(x1, y1), QPointF(x1 - k, y1 - k))):
                    painter.drawLine(QLineF(a, b))
            elif w >= h:
                for yy in (y0 + k, (y0 + y1) / 2, y1 - k):
                    painter.drawLine(QLineF(x0, yy, x1, yy))
            else:
                for xx in (x0 + k, (x0 + x1) / 2, x1 - k):
                    painter.drawLine(QLineF(xx, y0, xx, y1))
        elif style == 'shed':
            pen.setWidthF(3.0)
            painter.setPen(pen)
            # the high wall (the slope rises across the short side, as in 3D)
            if w <= h:
                painter.drawLine(QLineF(x1, y0, x1, y1))
            else:
                painter.drawLine(QLineF(x0, y1, x1, y1))
        painter.restore()

    def peak_inches(self):
        """Ridge height. A locked peak wins. Otherwise both slopes hold the
        drawn pitch and the peak is the longest run x pitch above the plate
        (the short side's eave sits higher; gable_roof_geometry)."""
        if self.peak_in:
            return float(self.peak_in)
        if not self.plate_in:
            return None
        r = self.rect()
        span = r.height() if self.ridge == 'x' else r.width()
        if span < 1:
            return None
        t = 0.5 if self.ridge_at is None else float(self.ridge_at)
        if t <= 1.0:
            t = min(0.92, max(0.08, t))
        run = span * t if t > 1.0 else max(span * t, span * (1.0 - t))
        return float(self.plate_in) + run * (float(self.pitch) / 12.0)

    def info_str(self) -> str:
        r = self.rect()
        w = r.width()  / 12
        h = r.height() / 12
        lines = [f"Roof", f"  {_ft(w)} × {_ft(h)}", f"  Pitch {int(self.pitch)}/12"]
        if getattr(self, 'dormer', False):
            lines[0] = self.plan_tag().rsplit(' ', 1)[0].capitalize()
        elif self.effective_style() == 'flat':
            lines[2] = "  Flat (low slope)"      # Barndo walk bug 7: no 'Flat 4/12'
        stamp = story_stamp(self.story)
        if stamp:
            lines.append(f"  {stamp}")
        if self.plate_in:
            lines.append(f"  Plate {_ft(float(self.plate_in) / 12)}")
        peak = self.peak_inches()
        if peak:
            lines.append(f"  Peak {_ft(peak / 12)}")
        if self.ridge == 'x':
            lines.append("  Ridge along the front")
        if self.ridge_at not in (None, ''):
            span = r.height() if self.ridge == 'x' else r.width()
            if float(self.ridge_at) > 1.0:
                lines.append("  Continues to the main ridge")
            run_lo = span * float(self.ridge_at)
            run_hi = span - run_lo
            if run_hi > 1 and run_lo > 1:
                if self.peak_in and self.plate_in:
                    rise = float(self.peak_in) - float(self.plate_in)
                    far = rise / run_hi * 12.0
                    if abs(far - float(self.pitch)) > 0.15:
                        lines.append(f"  Far slope {far:.1f}/12")
                else:
                    # Both slopes keep the drawn pitch; the short side's
                    # eave sits higher.
                    diff = abs(run_lo - run_hi) * float(self.pitch) / 12.0
                    if diff > 0.5:
                        lines.append(f"  Short-side eave {_ft(diff / 12)} higher")
        return "\n".join(lines)

    def paint(self, painter, option, widget=None):
        if PRINT_MODE:
            pen = QPen(_ink(self.isSelected(), '#8a5a20'), ROOM_BW)
            pen.setCosmetic(True)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(QBrush(QColor(0, 0, 0, 8)))
            painter.drawRect(self.rect())
        else:
            super().paint(painter, option, widget)
        r = self.rect()
        painter.save()
        painter.setClipRect(r)
        hatch = QPen(
            QColor('#5a3a14') if PRINT_MODE else QColor(232, 160, 64, 170), 0)
        hatch.setCosmetic(True)
        painter.setPen(hatch)
        x0, y0, x1, y1 = r.left(), r.top(), r.right(), r.bottom()
        span = (x1 - x0) + (y1 - y0)
        step = 24.0
        t = -span
        while t < span:
            painter.drawLine(QLineF(x0 + t, y1, x0 + t + (y1 - y0), y0))
            t += step
        painter.restore()
        rw, rh = r.width(), r.height()
        self._paint_roof_lines(painter, r)
        font = QFont('Arial')
        font.setPixelSize(11)
        painter.setFont(font)
        painter.setPen(QPen(_ink(self.isSelected(), '#e8a040'), 0))
        tag = self.plan_tag()
        box, font = self.plan_tag_fit(painter, font)
        painter.setFont(font)
        painter.drawText(box, int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap),
                         tag)
        _lbl(painter, f'{_ft(rw / 12)} \u00d7 {_ft(rh / 12)}', rw / 2, rh - 4)

# ── Wall (thick line) ─────────────────────────────────────────────────────────

# Keys a v3 wall dict may carry for its finish (metal_palette.WallFinish),
# plus the Plan Studio spellings validate_wall_finish accepts.
_WALL_FINISH_KEYS = ('cladding', 'material', 'color', 'thickness_in', 'thickness',
                     'wainscot', 'baseType', 'wainscot_height_in', 'baseHeight',
                     'wainscot_color', 'baseColor', 'stone_style', 'stoneStyle')


class WallItem(_SelectableMixin, QGraphicsLineItem):
    item_type = 'wall'

    def __init__(self, x1: float = 0, y1: float = 0,
                 x2: float = 0, y2: float = 0,
                 wall_type: str = 'interior'):
        QGraphicsLineItem.__init__(self, x1, y1, x2, y2)
        self._setup_base()
        self.wall_type = wall_type
        self.story = 1
        self.elev_in = None           # base of the wall; None is story × ceiling
        self.height_in = None         # None uses the building ceiling
        self.bearing = None           # None = unset (estimator default); True/False explicit
        self.finish = WallFinish()    # port item 4: thickness/color/cladding overrides
        self.wainscot_off = False     # True = this wall is left out of the building wainscot (default: on)
        self._apply_pen()

    # ── per-wall finish (port item 4) ─────────────────────────────────────────

    def type_color(self) -> QColor:
        return WALL_TYPES.get(self.wall_type, WALL_TYPES['interior'])[2]

    def plan_color(self) -> QColor:
        """Wall-type color unless a palette color is set on this wall."""
        c = getattr(self, 'finish', None)
        if c is not None and c.color:
            return QColor(c.color)
        return self.type_color()

    def set_finish(self, finish) -> None:
        self.prepareGeometryChange()
        self.finish = finish if finish is not None else WallFinish()
        self._apply_pen()
        self.update()
        sc = self.scene()
        if sc is not None:
            for it in sc.items():
                if isinstance(it, CasedOpeningItem):
                    it.sync_host_thickness()

    def _apply_pen(self):
        thickness, color = self.thickness_in(), self.plan_color()
        pen = QPen(color, thickness)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        self.setPen(pen)

    # ── serialisation ─────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        ln = self.line()
        p  = self.pos()
        d = {
            'type':      self.item_type,
            'id':        self.item_id,
            'x1':        p.x() + ln.x1(),
            'y1':        p.y() + ln.y1(),
            'x2':        p.x() + ln.x2(),
            'y2':        p.y() + ln.y2(),
            'wall_type': self.wall_type,
        }
        write_story(d, self.story)
        if self.elev_in:
            d['elev_in'] = json_keep_num(
                self.elev_in, getattr(self, '_elev_in_json_int', False))
        if self.height_in:
            d['height_in'] = json_keep_num(
                self.height_in, getattr(self, '_height_in_json_int', False))
        if self.bearing is not None:
            d['bearing'] = bool(self.bearing)
        d.update(self.finish.to_dict())   # only set fields; none by default
        if getattr(self, 'wainscot_off', False):
            d['wainscot_off'] = True      # written only when chosen, so old files stay byte-identical
        return d

    @classmethod
    def from_dict(cls, d: dict) -> 'WallItem':
        item = cls(d['x1'], d['y1'], d['x2'], d['y2'],
                   wall_type=d.get('wall_type', 'interior'))
        item.item_id = d['id']
        try:
            item.story = parse_story(d.get('_story', 1), 1)
        except (TypeError, ValueError):
            item.story = 1
        for attr, key in (('elev_in', 'elev_in'), ('height_in', 'height_in')):
            raw = d.get(key)
            try:
                setattr(item, attr, float(raw) if raw not in (None, '', 0, 0.0) else None)
            except (TypeError, ValueError):
                setattr(item, attr, None)
            setattr(item, f'_{attr}_json_int',
                    is_json_int(raw) and raw not in (None, '', 0, 0.0)
                    and getattr(item, attr) is not None)
        flag = d.get('bearing', d.get('load_bearing'))
        item.bearing = flag if isinstance(flag, bool) else None
        item.wainscot_off = d.get('wainscot_off') is True
        if any(k in d for k in _WALL_FINISH_KEYS):
            item.set_finish(finish_from_wall_dict(d, float(item.height_in or 96.0)))
        return item

    # ── info string ───────────────────────────────────────────────────────────

    def info_str(self) -> str:
        ln     = self.line()
        p      = self.pos()
        length = QLineF(p.x() + ln.x1(), p.y() + ln.y1(),
                        p.x() + ln.x2(), p.y() + ln.y2()).length()
        label  = WALL_TYPES.get(self.wall_type, WALL_TYPES['interior'])[0]
        # CP-UI-065: 'Interior Wall, 4"' instead of 'Wall (Interior (4"))'.
        name, _sp, size = label.partition(' (')
        head = f'{name} Wall, {size[:-1]}' if size.endswith(')') else f'{label} Wall'
        text = f"{head}\n  {_ft(length / 12)} long"
        stamp = story_stamp(self.story)
        if stamp:
            text += f"\n  {stamp}"
        if self.elev_in:
            text += f"\n  Base {_ft(float(self.elev_in) / 12)}"
        if self.height_in:
            text += f"\n  Height {_ft(float(self.height_in) / 12)}"
        if self.bearing is True:
            text += "\n  Load-bearing"
        elif self.bearing is False:
            text += "\n  Non-bearing"
        f = getattr(self, 'finish', None)
        if f is not None:
            if f.thickness_in is not None:
                text += f"\n  Thickness {f.thickness_in:g}\""
            if f.cladding:
                text += f"\n  {CLADDING.get(f.cladding, f.cladding)}"
            if f.color:
                text += f"\n  Color {color_name(f.color) or f.color}"
            if f.wainscot and f.wainscot != 'none':
                text += f"\n  {WAINSCOT_TYPES.get(f.wainscot, f.wainscot)}"
                if f.wainscot_height_in:
                    text += f" {_ft(float(f.wainscot_height_in) / 12)}"
                if f.wainscot_color:
                    text += f", {color_name(f.wainscot_color) or f.wainscot_color}"
            if f.stone_style:
                text += f"\n  {STONE_STYLES.get(f.stone_style, f.stone_style)}"
        return text

    def type_thickness_in(self) -> float:
        return float(WALL_TYPES.get(self.wall_type, WALL_TYPES['interior'])[1])

    def thickness_in(self) -> float:
        f = getattr(self, 'finish', None)
        if f is not None and f.thickness_in is not None:
            return float(f.thickness_in)
        return self.type_thickness_in()

    # ── hosted doors and windows (wall_hosting.py) ───────────────────────────

    def scene_line(self) -> tuple[float, float, float, float]:
        ln = self.line()
        p = self.pos()
        return (p.x() + ln.x1(), p.y() + ln.y1(), p.x() + ln.x2(), p.y() + ln.y2())

    def host_geom(self):
        from wall_hosting import WallGeom
        x1, y1, x2, y2 = self.scene_line()
        return WallGeom(id=self.item_id, x1=x1, y1=y1, x2=x2, y2=y2,
                        height_in=float(self.height_in or 96.0),
                        thickness_in=self.thickness_in(),
                        story=parse_story(self.story, 1))

    def hosted_openings(self) -> list:
        sc = self.scene()
        if sc is None:
            return []
        return [it for it in sc.items()
                if isinstance(it, (DoorItem, WindowItem))
                and getattr(it, 'wall_id', None) == self.item_id
                and it.parentItem() is None]

    def hosted_states(self) -> list:
        return [op.host_state() for op in self.hosted_openings()]

    def sync_hosted_openings(self) -> None:
        """Move hosted doors and windows with this wall (or detach if too short).

        Openings that were detached because this wall got too short are
        put back at their stored offset when they fit again.
        """
        if self.scene() is None or self.parentItem() is not None:
            return
        ops = self.hosted_openings()
        detached = []
        if ops:
            geom = self.host_geom()
            for op in ops:
                op.apply_host_pose(geom, detached=detached)
            if detached:
                if _DETACH_SINKS:
                    _DETACH_SINKS[-1].extend(
                        d for d in detached if d not in _DETACH_SINKS[-1])
                else:
                    detached[0]._host_notice(detach_notice_text(len(detached)))
        self.rehost_detached_openings()

    def rehost_detached_openings(self) -> None:
        """Bind openings that still remember this wall, if their offset fits."""
        from wall_hosting import MIN_WALL_LEN_IN
        sc = self.scene()
        if sc is None:
            return
        geom = self.host_geom()
        if geom.length < MIN_WALL_LEN_IN:
            return
        for it in list(sc.items()):
            if not isinstance(it, (DoorItem, WindowItem)) or it.parentItem() is not None:
                continue
            last = getattr(it, '_host_last', None)
            if not last or last[0] != self.item_id or it.wall_id:
                continue
            wid, off, flip, pref = last
            want = pref if pref is not None else off
            w = it._host_width()
            if want < -1e-6 or want + w > geom.length + 1e-6:
                continue
            it.wall_id = wid
            it.offset_in = float(want)
            it._host_flip = bool(flip)
            it._host_pref = None
            it._host_last = None
            it.apply_host_pose(geom)

    def setLine(self, *args):
        super().setLine(*args)
        self.sync_hosted_openings()

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.sync_hosted_openings()
        return super().itemChange(change, value)

    def boundingRect(self) -> QRectF:
        """Expand base rect to include the dimension label drawn above the line."""
        if self.has_finish_marks():
            # Cladding/wainscot lines sit just outside the wall face.
            m = self.thickness_in() / 2.0 + 14.0
            return super().boundingRect().adjusted(-m, -max(30.0, m), m, m)
        return super().boundingRect().adjusted(-4, -30, 4, 4)

    # ── plan marks for cladding / wainscot (port items 4-5) ──────────────────

    _CLAD_MARK = {'metal': '#8fa3ad', 'siding': '#d9c9a3', 'stone': '#9a8f80',
                  'concrete': '#a8a8a8'}
    _STONE_MARK = {'limestone': '#b5b5a8', 'fieldstone': '#8a7a66', 'sandstone': '#c9a46a'}

    def has_finish_marks(self) -> bool:
        f = getattr(self, 'finish', None)
        if f is None:
            return False
        return bool((f.cladding and f.cladding != 'plain')
                    or (f.wainscot and f.wainscot != 'none'))

    def outward_normal(self):
        """Unit vector for the outer face: away from the detected rooms, else
        the left side of the wall as drawn."""
        sc = self.scene()
        if sc is not None:
            for v in sc.views():
                fn = getattr(v, 'wall_outward', None)
                if fn is not None:
                    n = fn(self.item_id)
                    if n is not None:
                        return n
                    break
        ln = self.line()
        L = ln.length() or 1.0
        return (ln.dy() / L, -ln.dx() / L)

    def _paint_finish_marks(self, painter, ln, thickness):
        f = self.finish
        nx, ny = self.outward_normal()
        off = thickness / 2.0 + 3.0
        p1 = QPointF(ln.x1() + nx * off, ln.y1() + ny * off)
        p2 = QPointF(ln.x2() + nx * off, ln.y2() + ny * off)
        painter.save()
        if f.cladding and f.cladding != 'plain':
            col = QColor(f.color) if f.color else QColor(self._CLAD_MARK.get(f.cladding, '#cccccc'))
            pen = QPen(col, 2)
            pen.setCosmetic(True)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(pen)
            painter.drawLine(QLineF(p1, p2))
        if f.wainscot and f.wainscot != 'none':
            if f.wainscot == 'metal':
                col = QColor(f.wainscot_color) if f.wainscot_color else QColor('#8fa3ad')
                style = Qt.PenStyle.DashLine
            else:
                col = QColor(self._STONE_MARK.get(f.stone_style or '', '#8a7a66'))
                style = Qt.PenStyle.DotLine
            q = 3.0 if f.cladding and f.cladding != 'plain' else 0.0
            a = QPointF(p1.x() + nx * q, p1.y() + ny * q)
            b = QPointF(p2.x() + nx * q, p2.y() + ny * q)
            # Light halo so dashes stay visible on the dark canvas.
            halo = QPen(QColor(255, 255, 255, 220), 4, Qt.PenStyle.SolidLine)
            halo.setCosmetic(True)
            halo.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(halo)
            painter.drawLine(QLineF(a, b))
            pen = QPen(col, 2, style)
            pen.setCosmetic(True)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(pen)
            painter.drawLine(QLineF(a, b))
        painter.restore()

    def cased_opening_gaps(self) -> list[tuple[float, float]]:
        """Intervals (s0, s1) along this wall, in inches, that a cased opening cuts."""
        sc = self.scene()
        if sc is None:
            return []
        ln = self.line()
        pos = self.pos()
        x1 = pos.x() + ln.x1()
        y1 = pos.y() + ln.y1()
        x2 = pos.x() + ln.x2()
        y2 = pos.y() + ln.y2()
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 1:
            return []
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        nx, ny = -uy, ux
        reach = self.thickness_in() / 2.0 + 8.0
        gaps: list[tuple[float, float]] = []
        for it in sc.items():
            if not isinstance(it, CasedOpeningItem):
                continue
            w = float(it.width_in)
            ang = math.radians(it.rotation())
            op = it.pos()
            p0x, p0y = op.x(), op.y()
            p1x = p0x + w * math.cos(ang)
            p1y = p0y + w * math.sin(ang)
            mx, my = (p0x + p1x) / 2.0, (p0y + p1y) / 2.0
            if abs((mx - x1) * nx + (my - y1) * ny) > reach:
                continue
            s0 = (p0x - x1) * ux + (p0y - y1) * uy
            s1 = (p1x - x1) * ux + (p1y - y1) * uy
            if s0 > s1:
                s0, s1 = s1, s0
            if s1 < 0.5 or s0 > length - 0.5:
                continue
            gaps.append((max(0.0, s0), min(length, s1)))
        if not gaps:
            return []
        gaps.sort()
        merged = [gaps[0]]
        for a, b in gaps[1:]:
            pa, pb = merged[-1]
            if a <= pb + 0.5:
                merged[-1] = (pa, max(pb, b))
            else:
                merged.append((a, b))
        return merged

    def paint(self, painter, option, widget=None):
        thickness, color = self.thickness_in(), self.plan_color()
        ink = _ink(self.isSelected()) if PRINT_MODE or self.isSelected() else color
        ln = self.line()
        x1, y1, x2, y2 = ln.x1(), ln.y1(), ln.x2(), ln.y2()
        length = ln.length()
        gaps = self.cased_opening_gaps() if length > 1 else []
        if not gaps:
            if PRINT_MODE:
                pen = QPen(ink, thickness)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.drawLine(ln)
            else:
                super().paint(painter, option, widget)
        else:
            ux, uy = (x2 - x1) / length, (y2 - y1) / length
            segs = []
            cursor = 0.0
            for a, b in gaps:
                if a > cursor + 0.05:
                    segs.append((cursor, a))
                cursor = max(cursor, b)
            if length - cursor > 0.05:
                segs.append((cursor, length))
            for s0, s1 in segs:
                pen = QPen(ink, thickness)
                # Square ends at the jamb so the wall fill stops in the opening.
                cap = Qt.PenCapStyle.FlatCap
                if s0 <= 0.05 and s1 >= length - 0.05:
                    cap = Qt.PenCapStyle.RoundCap
                elif s0 <= 0.05:
                    cap = Qt.PenCapStyle.FlatCap
                pen.setCapStyle(cap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.drawLine(QLineF(
                    x1 + ux * s0, y1 + uy * s0,
                    x1 + ux * s1, y1 + uy * s1))
        if length > 1 and self.has_finish_marks():
            self._paint_finish_marks(painter, ln, thickness)
        mx = (x1 + x2) / 2
        my = (y1 + y2) / 2
        _lbl(painter, _ft(length / 12 if length else ln.length() / 12), mx, my - 6)


# ── Wall-hosted openings (port of Premier Plan Studio, wall_hosting.py) ──────

def _scene_wall(scene, wall_id):
    if scene is None or not wall_id:
        return None
    for it in scene.items():
        if isinstance(it, WallItem) and it.item_id == wall_id:
            return it
    return None


class _HostedOpeningMixin:
    """wall_id + offset_in for a door or window that follows its wall.

    offset_in is inches from the wall start to the near end of the opening.
    _host_flip is True when the item faces against the wall direction (a door
    turned 180 degrees); it is derived from the pose, not saved.
    """

    def _host_init(self):
        self.wall_id = None
        self.offset_in = 0.0
        self.story = 1
        self.elev_in = None
        self._host_flip = False
        self._host_syncing = False
        self._host_rigid = False      # True while a move command carries it with its wall
        self._host_pref = None        # offset wanted before a shorter wall clamped it
        self._host_last = None        # (wall_id, offset, flip, pref) after a too-short detach

    def _host_notice(self, text: str) -> None:
        """Tell the owner something about hosting (status bar), if a view listens."""
        sc = self.scene()
        if sc is None:
            return
        for v in sc.views():
            sig = getattr(v, 'status_notice', None)
            if sig is not None:
                sig.emit(text)
                break

    # subclasses: _host_width(), _host_angle(), _set_host_pose(pose)

    @property
    def hosted(self) -> bool:
        return bool(self.wall_id)

    def host_wall(self):
        return _scene_wall(self.scene(), self.wall_id)

    def _host_obj(self):
        from wall_hosting import OpeningHost
        return OpeningHost(id=self.item_id, kind=self.item_type,
                           width_in=self._host_width(), height_in=80.0,
                           wall_id=self.wall_id, offset_in=float(self.offset_in))

    def host_to_dict(self, d: dict) -> dict:
        write_story(d, getattr(self, 'story', 1))
        if getattr(self, 'elev_in', None):
            d['elev_in'] = float(self.elev_in)
        if self.wall_id:
            d['wall_id'] = self.wall_id
            d['offset_in'] = float(self.offset_in)
        return d

    def host_from_dict(self, d: dict) -> None:
        wid = d.get('wall_id')
        self.wall_id = str(wid) if wid else None
        try:
            self.offset_in = float(d.get('offset_in', 0) or 0)
        except (TypeError, ValueError):
            self.offset_in = 0.0
        try:
            self.story = parse_story(d.get('_story', 1), 1)
        except (TypeError, ValueError):
            self.story = 1
        try:
            elev = d.get('elev_in')
            self.elev_in = float(elev) if elev not in (None, '', 0, 0.0) else None
        except (TypeError, ValueError):
            self.elev_in = None

    def bind_to_wall(self, wall, offset_in: float, flipped: bool = False) -> None:
        self.wall_id = wall.item_id
        self.offset_in = float(offset_in)
        self._host_flip = bool(flipped)
        self._host_pref = None

    def detach_from_wall(self, remember: bool = False) -> None:
        last = (self.wall_id, float(self.offset_in), bool(self._host_flip),
                self._host_pref)
        if remember and self.wall_id:
            self._host_last = last
        else:
            self._host_last = None
        self.wall_id = None
        self.offset_in = 0.0
        self._host_flip = False
        self._host_pref = None

    def host_state(self):
        return (self, self.wall_id, float(self.offset_in), bool(self._host_flip),
                self._pose_state(), self._host_pref,
                getattr(self, '_host_last', None))

    def restore_host_state(self, state) -> None:
        _it, wid, off, flip, pose = state[:5]
        self.wall_id, self.offset_in, self._host_flip = wid, off, flip
        self._host_pref = state[5] if len(state) > 5 else None
        self._host_last = state[6] if len(state) > 6 else None
        self._host_syncing = True
        try:
            self._restore_pose_state(pose)
        finally:
            self._host_syncing = False

    def apply_host_pose(self, geom=None, detached=None) -> None:
        """Re-seat on the host wall after it moved or changed length.

        If the wall is too short the opening stays put, remembers its offset,
        and is appended to `detached` (or announced alone when that is None).
        """
        from wall_hosting import MIN_WALL_LEN_IN, clamp_offset_flush, hosted_pose
        if not self.wall_id:
            return
        if geom is None:
            wall = self.host_wall()
            if wall is None:
                return
            geom = wall.host_geom()
        w = self._host_width()
        if geom.length < MIN_WALL_LEN_IN or geom.length + 1e-6 < w:
            self.detach_from_wall(remember=True)
            if detached is not None:
                detached.append(self)
            elif _DETACH_SINKS:
                if self not in _DETACH_SINKS[-1]:
                    _DETACH_SINKS[-1].append(self)
            else:
                kind = 'Door' if getattr(self, 'item_type', '') == 'door' else 'Window'
                self._host_notice(
                    f'{kind} {w:g}" no longer fits its wall ({geom.length:g}" long) '
                    'and was detached. Lengthen the wall to put it back.')
            return
        # A wall that got shorter clamps the opening in; remember where it was
        # so the same spot comes back when the wall grows again.
        want = self._host_pref if self._host_pref is not None else float(self.offset_in)
        fit = clamp_offset_flush(geom.length, w, want)
        self._host_pref = want if abs(fit - want) > 1e-6 else None
        self.offset_in = fit
        pose = hosted_pose(self._host_obj(), geom, self._host_flip)
        self._host_syncing = True
        try:
            self._set_host_pose(pose)
        finally:
            self._host_syncing = False

    def refresh_host_from_pose(self) -> None:
        """Recompute flip and offset_in from where the item is now."""
        from wall_hosting import aligned_with, is_flipped, offset_from_origin
        wall = self.host_wall()
        if wall is None or self.parentItem() is not None:
            return
        geom = wall.host_geom()
        ang = self._host_angle()
        if not aligned_with(ang, geom):
            self.detach_from_wall()
            return
        self._host_flip = is_flipped(ang, geom)
        p = self.pos()
        self.offset_in = offset_from_origin(geom, p.x(), p.y(),
                                            self._host_width(), self._host_flip)

    def _host_item_change(self, change, value):
        """Slide a hosted opening along its wall instead of leaving it."""
        if (change == QGraphicsItem.GraphicsItemChange.ItemPositionChange
                and self.wall_id and not self._host_syncing
                and not self._host_rigid
                and self.parentItem() is None):
            wall = self.host_wall()
            # Moved together with its own wall (both selected): carry it
            # rigidly. Projecting here would depend on which moved first.
            if wall is not None and self.isSelected() and wall.isSelected():
                return value
            if wall is not None:
                from wall_hosting import hosted_pose, offset_from_origin
                self._host_pref = None
                geom = wall.host_geom()
                w = self._host_width()
                self.offset_in = offset_from_origin(
                    geom, value.x(), value.y(), w, self._host_flip)
                pose = hosted_pose(self._host_obj(), geom, self._host_flip)
                return QPointF(pose['x'], pose['y'])
        return value


# ── Door ─────────────────────────────────────────────────────────────────────

# Saved door keys for the exterior access (stairs / porch / deck / awning): nothing is added
# until the user adds it, and only non-default keys are saved (an old file's 'auto' reads as none).
import door_access3d as _da3
DOOR_ACCESS_DEFAULT = dict(_da3.ACCESS_DEFAULTS)
ACCESS_FOUNDATION = 'slab'     # 3D foundation kind the plan's default rise follows (set by the main window)


def set_access_foundation(kind) -> None:
    global ACCESS_FOUNDATION
    ACCESS_FOUNDATION = str(kind or 'slab')


class DoorItem(_HostedOpeningMixin, _SelectableMixin, _RotatableMixin, QGraphicsItem):
    item_type     = 'door'
    DEFAULT_WIDTH = 36   # 3 ft

    _ROT_OFFSET = 20   # gap between arc tip and handle, cosmetic px

    def __init__(self, width: float = 36, height: float = 80):
        QGraphicsItem.__init__(self)
        self._setup_base()
        self._rot_setup()
        self.door_width  = float(width)
        self.door_height = float(height)   # rough-opening height (in)
        self._host_init()
        # Port item 6: style / swing hand / in-out (defaults paint as before).
        self.door_style = DEFAULT_STYLE
        self._style_explicit = False   # UX1-fix: set by set_style()/from_dict; code-made doors stay inferred
        self.swing      = DEFAULT_SWING
        self.direction  = DEFAULT_DIRECTION
        # Overhead doors: how far the door is rolled up in 3D, 0 closed .. 1 open (omitted from the file at 0)
        self.open_frac  = 0.0
        # Barndo walk bug 6: single / double / slider / pocket / bifold (overhead is a style).
        self.door_type  = DEFAULT_DOOR_TYPE
        # Exterior access in the 3D view (t798u / t799u). Defaults are not saved.
        self.access     = dict(DOOR_ACCESS_DEFAULT)

    # ── exterior access (stairs / porch / deck / awning) ─────────────────────

    def access_state(self):
        return tuple(sorted(self.access.items()))

    def restore_access_state(self, st) -> None:
        self.access = dict(DOOR_ACCESS_DEFAULT)
        self.access.update(dict(st))
        self.update()

    def set_access(self, **kw) -> None:
        st = dict(self.access)
        st.update({k: v for k, v in kw.items() if k in DOOR_ACCESS_DEFAULT})
        self.restore_access_state(tuple(st.items()))

    # ── door style (port item 6) ──────────────────────────────────────────────

    def style_obj(self) -> DoorStyle:
        return DoorStyle(self.door_style, self.swing, self.direction)

    def set_style(self, style=None, swing=None, direction=None) -> None:
        s = validate_door_style({
            'door_style': self.door_style if style is None else style,
            'swing': self.swing if swing is None else swing,
            'direction': self.direction if direction is None else direction,
        })
        self.prepareGeometryChange()
        self.door_style, self.swing, self.direction = s.style, s.swing, s.direction
        if style is not None:
            self._style_explicit = True
        self.update()

    def style_state(self):
        return (self.door_style, self.swing, self.direction)

    def kind_of_door(self) -> str:
        """Barndo walk bug 6: the type shown in the Door tool and Properties."""
        if self.door_style == 'overhead':
            return 'overhead'
        return self.door_type if self.door_type in DOOR_TYPES else DEFAULT_DOOR_TYPE

    def set_door_type(self, kind) -> None:
        """Barndo walk bug 6: pick the door type. Overhead switches the style to the overhead
        garage door; any other type on an overhead door makes it a solid exterior door."""
        kind = kind if kind in DOOR_TYPES else DEFAULT_DOOR_TYPE
        if kind == 'overhead':
            if self.door_style != 'overhead':
                self.set_style('overhead')
            self.door_type = DEFAULT_DOOR_TYPE
        else:
            if self.door_style == 'overhead':
                self.set_style('entry')
            self.prepareGeometryChange()
            self.door_type = kind
        self.update()

    def type_state(self):
        return (self.door_style, self.door_type)

    def restore_type_state(self, st) -> None:
        self.set_style(st[0])
        self.prepareGeometryChange()
        self.door_type = st[1] if st[1] in DOOR_TYPES else DEFAULT_DOOR_TYPE
        self.update()

    def set_open_frac(self, frac) -> None:
        """Overhead door position, 0 (closed) .. 1 (fully open); anything else is clamped."""
        try:
            f = float(frac)
        except (TypeError, ValueError):
            f = 0.0
        if f != f:                                   # NaN
            f = 0.0
        self.open_frac = min(max(f, 0.0), 1.0)
        self.update()

    def restore_style_state(self, st) -> None:
        self.set_style(*st)

    # ── wall hosting ──────────────────────────────────────────────────────────

    def _host_width(self) -> float:
        return float(self.door_width)

    def _host_angle(self) -> float:
        return float(self.rotation())

    def _pose_state(self):
        return (QPointF(self.pos()), float(self.rotation()))

    def _restore_pose_state(self, pose) -> None:
        self.setPos(pose[0])
        self.setRotation(pose[1])

    def _set_host_pose(self, pose: dict) -> None:
        self.setPos(pose['x'], pose['y'])
        if abs(((self.rotation() - pose['angle_deg']) + 180.0) % 360.0 - 180.0) > 1e-6:
            self.setRotation(pose['angle_deg'])

    def itemChange(self, change, value):
        value = self._host_item_change(change, value)
        if (change == QGraphicsItem.GraphicsItemChange.ItemRotationHasChanged
                and self.wall_id and not self._host_syncing):
            self.refresh_host_from_pose()
            self.apply_host_pose()
        return super().itemChange(change, value)

    # ── rotation handle positions ─────────────────────────────────────────────

    def _rot_pivot_local(self) -> QPointF:
        return QPointF(0.0, 0.0)   # hinge

    def _rot_handle_local(self) -> QPointF:
        w = self.door_width
        return QPointF(w / 2, -(w + 4 + self._ROT_OFFSET))

    def boundingRect(self) -> QRectF:
        w, m = self.door_width, 4
        jl    = 8   # jamb tick half-length
        extra = self._ROT_OFFSET + self._ROT_R + 4
        # left=-8 covers hinge jamb; right=w+12 covers labels; bottom=28 covers jamb+labels
        r = QRectF(-jl, -w - m - extra, w + jl + m + 8, w + m * 2 + extra + 20)
        # The swing can be drawn on either side of the wall: Opens out, or (in a plan)
        # a door whose room is on its +y side (Cape Cod walk bug 4; moving the door can
        # change the side, so a placed door covers both).
        if getattr(self, 'direction', DEFAULT_DIRECTION) == 'out' or self.scene() is not None:
            r = r.united(QRectF(-jl, -m, w + jl + m + 8, w + m * 2 + 20))
        if getattr(self, 'door_type', '') == 'pocket':
            r = r.united(QRectF(-w - 2.0, -m - 4, w + 4.0, 2 * m + 8))   # Barndo walk bug 6: the pocket
        al = self._access_layout()
        if al:
            t0, t1, _d0, d1 = al[1]['foot']
            tm = max(abs(t0), abs(t1)) + 14
            r = r.united(QRectF(w / 2.0 - tm, -d1 - 24, 2 * tm, 2 * d1 + 48))
        return r

    def shape(self) -> QPainterPath:
        """Lake house walk N6: what a click picks is what is drawn, not the whole
        bounding box (a 16 ft overhead door's box reached 16 ft both sides of the wall,
        so an empty click 10 ft out selected it): the opening, the swing / track on the
        side it is drawn, its tags, any access pad, and the rotation handle."""
        w = float(self.door_width)
        path = QPainterPath()
        if getattr(self, '_in_shape', False):         # a scene query from inside shape()
            path.addRect(self.boundingRect())
            return path
        path.addRect(QRectF(-10.0, -24.0, w + 20.0, 48.0))        # opening + both tags
        self._in_shape = True
        try:
            side = 1.0 if self._swing_drawn_plus_y() else -1.0
        except Exception:
            side = 1.0
        finally:
            self._in_shape = False
        style = getattr(self, 'door_style', DEFAULT_STYLE)
        if style == 'overhead':
            # Colonial walk carry-over 2: the dashed overhead track inside the garage is
            # empty floor, not the door, so it is not clickable; the opening, its tags
            # and the rotation handle still pick the door.
            run = 0.0
        elif style == 'open' or self.kind_of_door() in ('slider', 'pocket', 'bifold'):
            run = 30.0
        elif style == 'storefront' or self.kind_of_door() == 'double':
            run = w / 2.0 + 6.0
        else:
            run = w + 6.0
        if run > 0.0:
            y0 = 0.0 if side > 0 else -run
            path.addRect(QRectF(-4.0, y0, w + 8.0, run))
        if getattr(self, 'door_type', '') == 'pocket':
            path.addRect(QRectF(-w - 2.0, -8.0, w + 4.0, 16.0))
        al = self._access_layout()
        if al:
            t0, t1, _d0, d1 = al[1]['foot']
            tm = max(abs(t0), abs(t1)) + 14
            path.addRect(QRectF(w / 2.0 - tm, -d1 - 24, 2 * tm, 2 * d1 + 48))
        if self.isSelected():
            h = self._rot_handle_local()
            rr = float(getattr(self, '_ROT_R', 6)) + 6.0
            path.addEllipse(h, rr, rr)
            path.addRect(QRectF(w / 2.0 - 3.0, min(0.0, h.y()), 6.0, abs(h.y())))
        path.setFillRule(Qt.FillRule.WindingFill)
        return path

    def opening_hit(self, scene_pt) -> bool:
        """Barndo walk bug 12: True on the door itself (jambs, leaf, swing either side),
        False out on its porch / stoop / deck pad, which a roof drawn over it wins."""
        p = self.mapFromScene(scene_pt)
        w = float(self.door_width)
        if QRectF(-10.0, -8.0, w + 20.0, 16.0).contains(p):
            return True                     # jambs and the opening in the wall
        try:
            plus = self._swing_drawn_plus_y()
        except Exception:               # no scene / rooms yet: the default side
            plus = True
        swing = QRectF(-4.0, 0.0, w + 8.0, w + 6.0) if plus else QRectF(-4.0, -w - 6.0, w + 8.0, w + 6.0)
        return swing.contains(p)

    # ── exterior access symbols in the plan ───────────────────────────────────

    def _access_layout(self):
        """(cfg, layout) for the access the user added, else None."""
        a = self.access
        if a.get('access', 'none') == 'none' and a.get('awning', 'none') == 'none':
            return None
        cfg = _da3.normalize(a)
        thr = -_da3.grade_for(ACCESS_FOUNDATION)           # threshold above grade (floor top is z = 0)
        return cfg, _da3.layout(cfg, float(self.door_width), 3.0, thr, self.direction == 'out')

    def _room_out_sign(self):
        """door_styles.door_outside_sign from the enclosed Room-tool rooms on this door's
        floor at the door (Cape Cod walk bug 4); None when undecided."""
        sc = self.scene()
        if sc is None:
            return None
        from door_styles import door_outside_sign
        w = float(self.door_width)
        mid = self.mapToScene(w / 2.0, 0.0)
        reach = 14.0
        st = parse_story(getattr(self, 'story', 1), 1)
        boxes = []
        for it in sc.items(QRectF(mid.x() - reach, mid.y() - reach, 2 * reach, 2 * reach),
                           Qt.ItemSelectionMode.IntersectsItemBoundingRect):
            if getattr(it, 'item_type', '') != 'room':
                continue
            if parse_story(getattr(it, 'story', 1), 1) != st:
                continue
            kind = str(getattr(it, 'kind', '') or '').lower()
            low = str(getattr(it, 'label', '') or '').lower()
            if kind in ('deck', 'porch', 'patio') or any(k in low for k in ('deck', 'porch', 'patio')):
                continue
            r = it.mapRectToScene(it.rect()) if hasattr(it, 'rect') else it.sceneBoundingRect()
            boxes.append((r.left(), r.top(), r.right(), r.bottom()))
        p = self.pos()
        return door_outside_sign(p.x(), p.y(), self.rotation(), w, boxes)

    def on_interior_partition(self) -> bool:
        """Lake house walk N3: True for an interior door: it sits on an interior wall, or
        both sides of it are inside enclosed Room-tool rooms on its floor (a garage, deck,
        porch or patio on either side makes it an outside door)."""
        sc = self.scene()
        if sc is None:
            return False
        wall = self.host_wall() if getattr(self, 'wall_id', None) else None
        if wall is not None:
            wt = str(getattr(wall, 'wall_type', '') or '').strip().lower()
            if wt:
                return not wt.startswith('exterior')
        w = float(self.door_width)
        st = parse_story(getattr(self, 'story', 1), 1)
        pts = [self.mapToScene(w / 2.0, s) for s in (-14.0, 14.0)]
        inside = [False, False]
        outside = [False, False]
        xs = [p.x() for p in pts]
        ys = [p.y() for p in pts]
        box = QRectF(min(xs) - 2, min(ys) - 2, max(xs) - min(xs) + 4, max(ys) - min(ys) + 4)
        for it in sc.items(box, Qt.ItemSelectionMode.IntersectsItemBoundingRect):
            if getattr(it, 'item_type', '') != 'room' or not hasattr(it, 'rect'):
                continue
            if parse_story(getattr(it, 'story', 1), 1) != st:
                continue
            r = it.mapRectToScene(it.rect())
            kind = str(getattr(it, 'kind', '') or '').lower()
            low = str(getattr(it, 'label', '') or '').lower()
            open_or_garage = (kind in ('deck', 'porch', 'patio', 'garage')
                              or any(k in low for k in ('deck', 'porch', 'patio', 'garage')))
            for i, p in enumerate(pts):
                if r.contains(p):
                    if open_or_garage:
                        outside[i] = True
                    else:
                        inside[i] = True
        return all(inside) and not any(outside)

    def on_exterior_wall(self) -> bool:
        """A-frame walk bug 2: True for a door on an outside wall: its host wall is an
        Exterior wall type, or one side of it is inside a room (a garage counts) and the
        other side is outdoors (no room, or only a deck, porch or patio)."""
        sc = self.scene()
        if sc is None or getattr(self, 'door_style', '') == 'overhead':
            return False
        wall = self.host_wall() if getattr(self, 'wall_id', None) else None
        if wall is not None:
            wt = str(getattr(wall, 'wall_type', '') or '').strip().lower()
            if wt:
                return wt.startswith('exterior')
        w = float(self.door_width)
        st = parse_story(getattr(self, 'story', 1), 1)
        pts = [self.mapToScene(w / 2.0, s) for s in (-14.0, 14.0)]
        xs = [p.x() for p in pts]
        ys = [p.y() for p in pts]
        box = QRectF(min(xs) - 2, min(ys) - 2, max(xs) - min(xs) + 4, max(ys) - min(ys) + 4)
        sides = [set(), set()]
        for it in sc.items(box, Qt.ItemSelectionMode.IntersectsItemBoundingRect):
            if getattr(it, 'item_type', '') != 'room' or not hasattr(it, 'rect'):
                continue
            if parse_story(getattr(it, 'story', 1), 1) != st:
                continue
            r = it.mapRectToScene(it.rect())
            kind = str(getattr(it, 'kind', '') or '').lower()
            low = str(getattr(it, 'label', '') or '').lower()
            if kind in ('deck', 'porch', 'patio') or any(k in low for k in ('deck', 'porch', 'patio')):
                what = 'open'
            else:
                what = 'inside'               # a room or a garage
            for i, p in enumerate(pts):
                if r.contains(p):
                    sides[i].add(what)
        a, b = sides
        return (('inside' in a and 'inside' not in b) or ('inside' in b and 'inside' not in a))

    def garage_to_house(self) -> bool:
        """Colonial walk bug 8: True for the door between a Garage room and the living space
        (one side in a garage, the other inside an enclosed room on its floor). IRC R302.5.1
        wants a solid or 20-minute fire-rated door there, and it opens into the garage, not
        outdoors, so it gets no porch / stoop access."""
        sc = self.scene()
        if sc is None or getattr(self, 'door_style', '') == 'overhead':
            return False
        w = float(self.door_width)
        st = parse_story(getattr(self, 'story', 1), 1)
        pts = [self.mapToScene(w / 2.0, s) for s in (-14.0, 14.0)]
        xs = [p.x() for p in pts]
        ys = [p.y() for p in pts]
        box = QRectF(min(xs) - 2, min(ys) - 2, max(xs) - min(xs) + 4, max(ys) - min(ys) + 4)
        sides = [set(), set()]
        for it in sc.items(box, Qt.ItemSelectionMode.IntersectsItemBoundingRect):
            if getattr(it, 'item_type', '') != 'room' or not hasattr(it, 'rect'):
                continue
            if parse_story(getattr(it, 'story', 1), 1) != st:
                continue
            r = it.mapRectToScene(it.rect())
            kind = str(getattr(it, 'kind', '') or '').lower()
            low = str(getattr(it, 'label', '') or '').lower()
            if kind == 'garage' or (not kind and 'garage' in low):
                what = 'garage'
            elif kind in ('deck', 'porch', 'patio') or any(k in low for k in ('deck', 'porch', 'patio')):
                what = 'open'
            else:
                what = 'inside'
            for i, p in enumerate(pts):
                if r.contains(p):
                    sides[i].add(what)
        a, b = sides
        return (('garage' in a and b == {'inside'}) or ('garage' in b and a == {'inside'}))

    def _swing_drawn_plus_y(self) -> bool:
        """True when the leaf is drawn on the local +y side. Opens out swings to the
        outside and Opens in to the inside of the room the door is on; with no room
        to tell (walls, interior doors) out is +y as before."""
        out = getattr(self, 'direction', DEFAULT_DIRECTION) == 'out'
        e = self._room_out_sign()
        if e is not None and e < 0:
            return not out
        return out

    def _access_ext_sign(self) -> float:
        """+1 when the plan's local +y side of the door is the outside (away from the walls' centre)."""
        sc = self.scene()
        if sc is None:
            return 1.0
        e = self._room_out_sign()
        if e is not None:
            return float(e)
        rect = None
        for it in sc.items():
            if getattr(it, 'item_type', '') == 'wall':
                r = it.sceneBoundingRect()
                rect = r if rect is None else rect.united(r)
        if rect is None:
            return 1.0
        c = rect.center()
        p0 = self.mapToScene(self.door_width / 2.0, 0.0)
        p1 = self.mapToScene(self.door_width / 2.0, 1.0)
        dot = (p1.x() - p0.x()) * (p0.x() - c.x()) + (p1.y() - p0.y()) * (p0.y() - c.y())
        return 1.0 if dot > 0 else -1.0

    def _paint_access(self, painter, col) -> None:
        al = self._access_layout()
        if not al:
            return
        cfg, L = al
        E = self._access_ext_sign()
        w2 = self.door_width / 2.0
        roof = cfg['roof'] if cfg['kind'] == 'porch' else 'none'
        solid = QPen(col, 1.5)
        solid.setCosmetic(True)
        thin = QPen(col, 1)
        thin.setCosmetic(True)
        dash = QPen(col, 1, Qt.PenStyle.DashLine)
        dash.setCosmetic(True)
        fill = QBrush(QColor(190, 160, 100, 55))
        painter.save()
        for sh in _da3.shapes2d(L, roof):
            kind = sh[0]
            if kind == 'rect':
                _k, t0, t1, d0, d1, role = sh
                xa, xb = sorted((w2 - E * t0, w2 - E * t1))
                ya, yb = sorted((E * d0, E * d1))
                r = QRectF(xa, ya, xb - xa, yb - ya)
                if role in ('awning', 'roof'):
                    painter.setPen(dash)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                elif role == 'flight':
                    painter.setPen(solid)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                else:
                    painter.setPen(solid)
                    painter.setBrush(fill)
                painter.drawRect(r)
                if role in ('deck', 'porch', 'stairs'):
                    name = {'stairs': 'Landing', 'deck': 'Deck', 'porch': 'Porch'}[role]
                    _lbl(painter, f'{name} {_ft(L["W"] / 12)} x {_ft(L["D"] / 12)}', r.center().x(),
                         r.center().y() - (0 if L['n'] == 0 else 0))
                elif role == 'awning':
                    _lbl(painter, f'Awning {_ft((t1 - t0) / 12)} x {_ft((d1 - d0) / 12)}',
                         r.center().x(), r.center().y())
            elif kind == 'line':
                _k, ta, da_, tb, db, role = sh
                painter.setPen(thin if role == 'tread' else dash)
                painter.drawLine(QLineF(w2 - E * ta, E * da_, w2 - E * tb, E * db))
            elif kind == 'arrow':
                _k, ta, da_, tb, db = sh
                x0, y0, x1, y1 = w2 - E * ta, E * da_, w2 - E * tb, E * db
                painter.setPen(solid)
                painter.drawLine(QLineF(x0, y0, x1, y1))
                ang = math.atan2(y1 - y0, x1 - x0)
                for da2 in (2.6, -2.6):
                    painter.drawLine(QLineF(x1, y1, x1 + 8 * math.cos(ang + da2), y1 + 8 * math.sin(ang + da2)))
                if L['n']:
                    _lbl(painter, 'UP', (x0 + x1) / 2.0 + 10 * math.sin(ang), (y0 + y1) / 2.0 - 10 * math.cos(ang))
        painter.restore()

    def paint(self, painter, option, widget=None):
        w   = self.door_width
        col = _ink(self.isSelected())
        pen = QPen(col, 2)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        depth = 6   # wall-opening depth — matches WindowItem so it reads like a window

        # Opening shown as a double line (window-style) across the width,
        # straddling the wall centreline and capped at both jambs.
        painter.drawLine(QLineF(0, -depth / 2, w, -depth / 2))
        painter.drawLine(QLineF(0,  depth / 2, w,  depth / 2))
        painter.drawLine(QLineF(0, -depth / 2, 0,  depth / 2))
        painter.drawLine(QLineF(w, -depth / 2, w,  depth / 2))

        style = getattr(self, 'door_style', DEFAULT_STYLE)
        out = self._swing_drawn_plus_y()     # Cape Cod walk bug 4: in / out follow the room
        side = 1.0 if out else -1.0          # -1 = swing above the wall line
        in_str = f'{int(w)}"'
        ft_str = _ft(w / 12)

        if style == 'overhead':
            # Overhead garage door: dashed panel track into the room, no arc.
            dash = QPen(col, 1, Qt.PenStyle.DashLine)
            dash.setCosmetic(True)
            painter.setPen(dash)
            run = min(w, 96.0)
            painter.drawRect(QRectF(0, min(side * depth / 2, side * run),
                                    w, abs(run - depth / 2)))
            painter.setPen(pen)
            _lbl(painter, ft_str, w / 2, side * run / 2)
            _lbl(painter, in_str, w / 2, -side * (depth / 2 + 12))
        elif style == 'open':
            # Open passage: jambs only, no leaf.
            _lbl(painter, ft_str, w / 2, side * (depth / 2 + 12))
            _lbl(painter, in_str, w / 2, -side * (depth / 2 + 12))
        elif self.kind_of_door() in ('slider', 'pocket', 'bifold'):
            self._paint_door_type(painter, pen, col, w, depth, side)
            _lbl(painter, ft_str, w / 2, side * (depth / 2 + 14))
            _lbl(painter, in_str, w / 2, -side * (depth / 2 + 12))
        else:
            painter.save()
            # Right-hand swing mirrors the hinge to the far jamb; 'out'
            # mirrors the swing to the other side of the wall.
            if getattr(self, 'swing', DEFAULT_SWING) == 'right':
                painter.translate(w, 0)
                painter.scale(-1, 1)
            if out:
                painter.scale(1, -1)
            pair = style == 'storefront' or self.kind_of_door() == 'double'
            leaves = ((0.0, w / 2), (w, -w / 2)) if pair else ((0.0, w),)
            for hx, lw in leaves:
                # Closed swing: leaf drawn to the open (90°) position + full
                # quarter arc back to the latch jamb.
                a = abs(lw)
                if style == 'entry':
                    # Solid exterior door: heavy slab so it reads apart from
                    # an interior door (same size, thin leaf).
                    heavy = QPen(col, 4)
                    heavy.setCosmetic(True)
                    painter.setPen(heavy)
                    painter.drawLine(QLineF(hx, 0, hx, -a))
                    painter.setPen(pen)
                else:
                    painter.drawLine(QLineF(hx, 0, hx, -a))             # door leaf
                if style in ('glass', 'storefront'):
                    thin = QPen(col, 1)
                    thin.setCosmetic(True)
                    painter.setPen(thin)
                    painter.drawLine(QLineF(hx + (2 if lw > 0 else -2), 0,
                                            hx + (2 if lw > 0 else -2), -a))
                    painter.setPen(pen)
                path = QPainterPath()
                path.moveTo(hx, -a)
                if lw > 0:
                    path.arcTo(QRectF(hx - a, -a, 2 * a, 2 * a), 90, -90)
                else:
                    path.arcTo(QRectF(hx - a, -a, 2 * a, 2 * a), 90, 90)
                painter.drawPath(path)
                # Hinge dot
                painter.drawEllipse(QRectF(hx - 3, -3, 6, 6))
            if style == 'entry':
                # Threshold across the opening.
                thin = QPen(col, 1)
                thin.setCosmetic(True)
                painter.setPen(thin)
                painter.drawLine(QLineF(0, 0, w, 0))
                painter.setPen(pen)
            painter.restore()

            # Labels: feet inside the swing, inches at the opening dimension.
            _lbl(painter, ft_str, w / 2, side * w / 2)            # feet — inside the swing
            _lbl(painter, in_str, w / 2, -side * (depth / 2 + 12))  # inches — across the opening

        self._paint_access(painter, col)

        # Rotation handle (only when selected)
        self._draw_rot_handle(painter)

    def _paint_door_type(self, painter, pen, col, w, depth, side) -> None:
        """Barndo walk bug 6: plan symbols for a slider (two offset panels), a pocket door
        (leaf plus the dashed pocket in the wall) and a bifold (folding panel zigzag)."""
        kind = self.kind_of_door()
        thin = QPen(col, 1)
        thin.setCosmetic(True)
        dash = QPen(col, 1, Qt.PenStyle.DashLine)
        dash.setCosmetic(True)
        if kind == 'slider':
            ov = min(4.0, w * 0.06)
            painter.drawRect(QRectF(0.0, -1.75, w / 2.0 + ov, 1.5))
            painter.drawRect(QRectF(w / 2.0 - ov, 0.25, w / 2.0 + ov, 1.5))
            painter.setPen(thin)
            a = side * (depth / 2.0 + 4.0)
            painter.drawLine(QLineF(w * 0.3, a, w * 0.7, a))
            painter.drawLine(QLineF(w * 0.7, a, w * 0.64, a - 2.5))
            painter.drawLine(QLineF(w * 0.7, a, w * 0.64, a + 2.5))
            painter.setPen(pen)
        elif kind == 'pocket':
            painter.drawRect(QRectF(0.0, -0.75, w, 1.5))
            painter.setPen(dash)
            painter.drawRect(QRectF(-w, -depth / 2.0 + 1.0, w, depth - 2.0))
            painter.setPen(pen)
        else:                                       # bifold
            n = 4 if w >= 30.0 else 2
            pw = w / n
            fold = side * min(pw * 0.8, 10.0)
            path = QPainterPath()
            path.moveTo(0.0, 0.0)
            for i in range(n):
                x0 = i * pw
                path.lineTo(x0 + pw / 2.0, fold)
                path.lineTo(x0 + pw, 0.0)
            painter.drawPath(path)

    def to_dict(self) -> dict:
        p = self.pos()
        d = {
            'type':     self.item_type,
            'id':       self.item_id,
            'x':        p.x(), 'y': p.y(),
            'width':    self.door_width,
            'height':   self.door_height,
            'rotation': self.rotation(),
        }
        d.update(self.style_obj().to_dict())   # omits defaults
        if 'door_style' not in d and getattr(self, '_style_explicit', False):
            try:
                wide = float(self.door_width or 0) >= _GARAGE_MIN_W_BARN_IN
            except (TypeError, ValueError):
                wide = False
            if wide:   # UX1-fix: a wide door keeps its style on re-open (no re-inference)
                d['door_style'] = self.door_style or DEFAULT_STYLE
        if self.kind_of_door() not in (DEFAULT_DOOR_TYPE, 'overhead'):
            d['door_type'] = self.door_type    # Barndo walk bug 6 (single is not saved)
        if self.open_frac > 0.0:               # BUG-6f760a3-3: saved so the 3D overhead door stays open
            d['open_frac'] = round(float(self.open_frac), 4)
        for k, v in self.access.items():       # omits defaults, so old files stay as they were
            if v != DOOR_ACCESS_DEFAULT[k]:
                d[k] = v
        return self.host_to_dict(d)

    @classmethod
    def from_dict(cls, d: dict) -> 'DoorItem':
        item = cls(d.get('width', cls.DEFAULT_WIDTH), d.get('height', 80))
        item.item_id = d['id']
        item.setPos(d['x'], d['y'])
        item.setRotation(d.get('rotation', 0))
        s = validate_door_style(d)
        item.door_style, item.swing, item.direction = s.style, s.swing, s.direction
        item._style_explicit = True   # resolved once at load (saved, or inferred for an old file)
        if d.get('door_type') in DOOR_TYPES and d.get('door_type') != 'overhead':
            item.door_type = d['door_type']
        if d.get('open_frac') is not None:
            item.set_open_frac(d.get('open_frac'))
        for k, dv in DOOR_ACCESS_DEFAULT.items():
            if k in d:
                try:
                    item.access[k] = type(dv)(d[k]) if dv is not None else d[k]
                except (TypeError, ValueError):
                    pass
        if item.access.get('access') not in _da3.KINDS:       # 'auto' from an earlier build
            item.access['access'] = 'none'
        item.host_from_dict(d)
        return item

    def info_str(self) -> str:
        head = 'Door'
        if self.door_style != DEFAULT_STYLE:
            head = DOOR_STYLES.get(self.door_style, 'Door')
        kind = self.kind_of_door()
        if kind not in (DEFAULT_DOOR_TYPE, 'overhead'):
            head += f' — {DOOR_TYPES[kind]}'     # Barndo walk bug 6
        # CP-UI-067: the width shows once here; Properties W has it in ft-in.
        return (f"{head}\n  {int(self.door_width)}\" \u00d7 {int(self.door_height)}\" (W\u00d7H)\n"
                f"  Angle: {self.rotation():.0f}\u00b0")



# ── Cased opening (no door slab) ─────────────────────────────────────────────

CASED_WIDTHS = (24, 30, 32, 36, 48, 60, 72, 96)
CASED_WIDTH_MIN = 24
CASED_WIDTH_MAX = 96
CASED_CASING_OUTSET = 2.0  # inches past each wall face


def clamp_cased_width(width_in: float) -> float:
    return max(CASED_WIDTH_MIN, min(CASED_WIDTH_MAX, float(width_in)))


def cased_opening_label(width_in: float) -> str:
    """Single plan label, e.g. 3'-0\" CO."""
    total = int(round(abs(float(width_in))))
    ft, inch = divmod(total, 12)
    return f"{ft}'-{inch}\" CO"


def cased_width_from_catalog(key: str, default: float = 36) -> float:
    if not key:
        return default
    if key == 'o_cased_custom' or not str(key).startswith('o_cased_'):
        return clamp_cased_width(default)
    try:
        return clamp_cased_width(int(str(key).rsplit('_', 1)[-1]))
    except ValueError:
        return clamp_cased_width(default)


def is_cased_catalog_key(key: str) -> bool:
    return bool(key) and str(key).startswith('o_cased_')


class CasedOpeningItem(_SelectableMixin, QGraphicsItem):
    """Interior cased opening: wall break, jamb ticks, optional header, no leaf."""

    item_type = 'cased_opening'
    DEFAULT_WIDTH = 36
    DEFAULT_THICKNESS = 4.0
    DEFAULT_HEIGHT = 80  # 3D rough-opening height; not a plan dimension

    def __init__(self, width_in: float = 36, wall_thickness_in: float = 4.0,
                 show_header: bool = True, height_in: float = 80):
        QGraphicsItem.__init__(self)
        self._setup_base()
        self.width_in = clamp_cased_width(width_in)
        self.wall_thickness_in = max(1.0, float(wall_thickness_in) or self.DEFAULT_THICKNESS)
        self.show_header = bool(show_header)
        self.height_in = float(height_in) or self.DEFAULT_HEIGHT
        self.setZValue(1)
        # Walk #33 bug 1: cased openings take the active floor like doors / windows.
        self.story = 1

    def sync_host_thickness(self) -> None:
        """Refresh wall_thickness_in from the nearest host wall, if any."""
        wall = self.host_wall()
        if wall is None:
            return
        t = wall.thickness_in()
        if abs(t - self.wall_thickness_in) > 0.05:
            self.prepareGeometryChange()
            self.wall_thickness_in = t

    def host_wall(self):
        sc = self.scene()
        if sc is None:
            return None
        w = float(self.width_in)
        ang = math.radians(self.rotation())
        op = self.pos()
        mx = op.x() + 0.5 * w * math.cos(ang)
        my = op.y() + 0.5 * w * math.sin(ang)
        best, best_d = None, 1e9
        for it in sc.items():
            if not isinstance(it, WallItem):
                continue
            ln = it.line()
            p = it.pos()
            x1, y1 = p.x() + ln.x1(), p.y() + ln.y1()
            x2, y2 = p.x() + ln.x2(), p.y() + ln.y2()
            dx, dy = x2 - x1, y2 - y1
            length = math.hypot(dx, dy)
            if length < 6:
                continue
            t = ((mx - x1) * dx + (my - y1) * dy) / (length * length)
            t = max(0.0, min(1.0, t))
            qx, qy = x1 + t * dx, y1 + t * dy
            dist = math.hypot(mx - qx, my - qy)
            if dist < best_d and dist <= it.thickness_in() / 2.0 + 8.0:
                best, best_d = it, dist
        return best

    def _refresh_host_walls(self) -> None:
        self.sync_host_thickness()
        sc = self.scene()
        if sc is None:
            return
        for it in sc.items():
            if isinstance(it, WallItem):
                it.update()

    def itemChange(self, change, value):
        watched = (
            QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged,
            QGraphicsItem.GraphicsItemChange.ItemRotationHasChanged,
            QGraphicsItem.GraphicsItemChange.ItemSceneHasChanged,
        )
        if change in watched:
            self._refresh_host_walls()
        return super().itemChange(change, value)

    def boundingRect(self) -> QRectF:
        t = self.wall_thickness_in
        outset = t / 2.0 + CASED_CASING_OUTSET
        w = self.width_in
        return QRectF(-4, -(outset + 4), w + 8, 2 * outset + 28)

    def paint(self, painter, option, widget=None):
        self.sync_host_thickness()
        w = self.width_in
        t = self.wall_thickness_in
        casing = CASED_CASING_OUTSET
        half = t / 2.0
        col = _ink(self.isSelected())

        # Jamb / casing ticks: span the host wall and a short casing outset.
        # Cosmetic so the ticks keep a minimum pixel width at every zoom.
        tick = QPen(col, 2)
        tick.setCosmetic(True)
        painter.setPen(tick)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        y0, y1 = -(half + casing), half + casing
        painter.drawLine(QLineF(0, y0, 0, y1))
        painter.drawLine(QLineF(w, y0, w, y1))

        if self.show_header:
            hp = QPen(col, 1)
            hp.setCosmetic(True)
            hp.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(hp)
            painter.drawLine(QLineF(0, 0, w, 0))

        _lbl(painter, cased_opening_label(w), w / 2.0, half + casing + 12)

    def to_dict(self) -> dict:
        p = self.pos()
        d = {
            'type': self.item_type,
            'id': self.item_id,
            'x': p.x(),
            'y': p.y(),
            'rotation': self.rotation(),
            'width_in': self.width_in,
            'wall_thickness_in': self.wall_thickness_in,
            'show_header': bool(self.show_header),
        }
        write_story(d, getattr(self, 'story', 1))
        return d

    @classmethod
    def from_dict(cls, d: dict) -> 'CasedOpeningItem':
        item = cls(
            d.get('width_in', d.get('width', cls.DEFAULT_WIDTH)),
            d.get('wall_thickness_in', cls.DEFAULT_THICKNESS),
            d.get('show_header', True),
            d.get('height_in', cls.DEFAULT_HEIGHT),
        )
        item.item_id = d.get('id', item.item_id)
        item.setPos(d.get('x', 0), d.get('y', 0))
        item.setRotation(d.get('rotation', 0))
        try:
            item.story = parse_story(d.get('_story', 1), 1)
        except (TypeError, ValueError):
            item.story = 1
        return item

    def info_str(self) -> str:
        hdr = 'header on' if self.show_header else 'header off'
        return (
            f"Cased opening\n  {cased_opening_label(self.width_in)}\n"
            f"  Wall {self.wall_thickness_in:g}\" thick\n  {hdr}"
        )


# ── Window ────────────────────────────────────────────────────────────────────

# Cape Cod walk bug 3: window types (Style... / Properties); 'auto' is the old look.
WINDOW_TYPES = (('auto', 'Auto (by size)'), ('double_hung', 'Double hung'),
                ('slider', 'Slider'), ('casement', 'Casement'), ('picture', 'Picture'),
                ('awning', 'Awning'))


class WindowItem(_HostedOpeningMixin, _SelectableMixin, QGraphicsItem):
    item_type = 'window'
    DEPTH     = 6    # wall thickness (inches)
    _TAB      = 14   # selection-tab leader length off the corner (inches)

    def __init__(self, dx: float = 36, dy: float = 0, height: float = 36):
        QGraphicsItem.__init__(self)
        self._setup_base()
        self.dx = float(dx)
        self.dy = float(dy)
        self.win_height = float(height)   # rough-opening height (in)
        self.win_type = 'auto'            # Cape Cod walk bug 3: WINDOW_TYPES key
        self.sill_in = None               # Lake house walk N4: sill above the floor; None = auto
        self._host_init()

    # ── wall hosting ──────────────────────────────────────────────────────────

    def _host_width(self) -> float:
        return math.hypot(self.dx, self.dy)

    def _host_angle(self) -> float:
        return math.degrees(math.atan2(self.dy, self.dx))

    def _pose_state(self):
        return (QPointF(self.pos()), float(self.dx), float(self.dy))

    def _restore_pose_state(self, pose) -> None:
        self.prepareGeometryChange()
        self.dx, self.dy = pose[1], pose[2]
        self.setPos(pose[0])
        self.update()

    def _set_host_pose(self, pose: dict) -> None:
        self.setPos(pose['x'], pose['y'])
        if abs(self.dx - pose['dx']) > 1e-6 or abs(self.dy - pose['dy']) > 1e-6:
            self.prepareGeometryChange()
            self.dx, self.dy = pose['dx'], pose['dy']
            self.update()

    def itemChange(self, change, value):
        value = self._host_item_change(change, value)
        return super().itemChange(change, value)

    def _corners(self):
        L = math.hypot(self.dx, self.dy)
        if L < 0.1:
            return None
        half       = self.DEPTH / 2
        ux, uy     = self.dx / L, self.dy / L
        px, py     = -uy * half,  ux * half
        c1 = QPointF(-px,          -py)
        c2 = QPointF(px,            py)
        c3 = QPointF(self.dx + px,  self.dy + py)
        c4 = QPointF(self.dx - px,  self.dy - py)
        return c1, c2, c3, c4

    def boundingRect(self) -> QRectF:
        L = math.hypot(self.dx, self.dy)
        if L < 0.1:
            return QRectF(-10, -10, 20, 20)
        half   = self.DEPTH / 2 + 4
        ux, uy = self.dx / L, self.dy / L
        px, py = -uy * half, ux * half
        tx = self.dx + (-uy) * (self.DEPTH / 2 + self._TAB)   # selection-tab tip
        ty = self.dy + ( ux) * (self.DEPTH / 2 + self._TAB)
        xs = [0, self.dx, px, -px, self.dx + px, self.dx - px, tx]
        ys = [0, self.dy, py, -py, self.dy + py, self.dy - py, ty]
        m  = 4
        return QRectF(min(xs) - m, min(ys) - m,
                      max(xs) - min(xs) + m * 2,
                      max(ys) - min(ys) + m * 2)

    def shape(self):
        path = QPainterPath()
        c = self._corners()
        if not c:
            path.addRect(self.boundingRect())
            return path
        c1, c2, c3, c4 = c
        path.addPolygon(QPolygonF([c1, c4, c3, c2]))           # frame
        L = math.hypot(self.dx, self.dy)
        if L > 0:
            ux, uy = self.dx / L, self.dy / L
            nx, ny = -uy, ux
            half   = self.DEPTH / 2
            sx, sy = self.dx + nx * half,               self.dy + ny * half
            tx, ty = self.dx + nx * (half + self._TAB), self.dy + ny * (half + self._TAB)
            w2 = 4
            path.addPolygon(QPolygonF([
                QPointF(sx + ux * w2, sy + uy * w2),
                QPointF(sx - ux * w2, sy - uy * w2),
                QPointF(tx - ux * w2, ty - uy * w2),
                QPointF(tx + ux * w2, ty + uy * w2)]))          # tab strip
            path.addEllipse(QPointF(tx, ty), 6, 6)              # tab tip grab
        return path

    def paint(self, painter, option, widget=None):
        corners = self._corners()
        if not corners:
            return
        c1, c2, c3, c4 = corners
        col = _ink(self.isSelected())
        pen = QPen(col, 2)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Outer rectangle  c1-c4-c3-c2
        poly = QPolygonF([c1, c4, c3, c2])
        painter.drawPolygon(poly)
        # Glass centre line
        glass = QPen(_ink(self.isSelected(), '#90bce0'), 1)
        glass.setCosmetic(True)
        painter.setPen(glass)
        painter.drawLine(QLineF(0, 0, self.dx, self.dy))
        L = math.hypot(self.dx, self.dy)
        if L > 0:
            _lbl(painter, f'{int(round(L))}"', self.dx / 2, self.dy / 2)
            # Selection tab — short leader off the far corner, perpendicular to
            # the glass, so the window can be grabbed clear of the wall.
            ux, uy = self.dx / L, self.dy / L
            nx, ny = -uy, ux
            half   = self.DEPTH / 2
            sx, sy = self.dx + nx * half,               self.dy + ny * half
            tx, ty = self.dx + nx * (half + self._TAB), self.dy + ny * (half + self._TAB)
            painter.setPen(pen)
            painter.drawLine(QLineF(sx, sy, tx, ty))
            painter.setBrush(QBrush(col))
            painter.drawEllipse(QPointF(tx, ty), 2.5, 2.5)
            painter.setBrush(Qt.BrushStyle.NoBrush)

    def to_dict(self) -> dict:
        p = self.pos()
        d = {
            'type': self.item_type,
            'id':   self.item_id,
            'x1':   p.x(),           'y1': p.y(),
            'x2':   p.x() + self.dx, 'y2': p.y() + self.dy,
            'height': self.win_height,
        }
        if getattr(self, 'win_type', 'auto') not in ('auto', '', None):
            d['win_type'] = str(self.win_type)
        if getattr(self, 'sill_in', None) is not None:
            d['sill_in'] = float(self.sill_in)       # Lake house walk N4
        return self.host_to_dict(d)

    @classmethod
    def from_dict(cls, d: dict) -> 'WindowItem':
        item = cls(d['x2'] - d['x1'], d['y2'] - d['y1'], d.get('height', 36))
        item.item_id = d['id']
        wt = str(d.get('win_type') or 'auto')
        item.win_type = wt if wt in dict(WINDOW_TYPES) else 'auto'
        try:
            s = d.get('sill_in')
            item.sill_in = None if s in (None, '') else max(0.0, float(s))
        except (TypeError, ValueError):
            item.sill_in = None
        item.setPos(d['x1'], d['y1'])
        item.host_from_dict(d)
        return item

    def info_str(self) -> str:
        w_in = math.hypot(self.dx, self.dy)
        s = f"Window\n  {int(round(w_in))}\" × {int(self.win_height)}\" (W×H)"
        wt = getattr(self, 'win_type', 'auto')
        if wt not in ('auto', '', None):
            s += f"\n  {dict(WINDOW_TYPES).get(wt, wt)}"
        if getattr(self, 'sill_in', None) is not None:
            s += f"\n  Sill {_ft(float(self.sill_in) / 12)}"
        return s


# ── Shared resize handles (Post, JoistFill, Dimension) ────────────────────────

_RESIZE_MIN = 1.5  # inches


class _GeomResizeCmd(QUndoCommand):
    """Undoable geometry change for Post, JoistFill, or Dimension."""

    def __init__(self, item, old_state, new_state, label='Resize', parent=None):
        super().__init__(label, parent)
        self._item = item
        self._old = dict(old_state)
        self._new = dict(new_state)

    def undo(self):
        self._item._apply_geom(self._old)

    def redo(self):
        self._item._apply_geom(self._new)


class _ResizeHandlesMixin:
    """Corner or endpoint handles, same idea as LineItem._drag_handle."""

    def _resize_setup(self):
        self._drag_handle = 0
        self._geom_before = None
        self.setAcceptHoverEvents(True)

    def _handle_r(self) -> float:
        """Handle radius in local units, about 7 screen pixels."""
        if self.scene() and self.scene().views():
            m11 = max(0.01, self.scene().views()[0].transform().m11())
        else:
            m11 = 2.0
        return 7.0 / m11

    def _handle_pad(self) -> float:
        return max(self._handle_r() * 2.0, 8.0)

    def _handle_points(self):
        raise NotImplementedError

    def _geom_state(self) -> dict:
        raise NotImplementedError

    def _apply_geom(self, state: dict):
        raise NotImplementedError

    def _resize_from_handle(self, idx: int, local_pos: QPointF):
        raise NotImplementedError

    def _paint_handles(self, painter):
        if not self.isSelected() or PRINT_MODE:
            return
        r = self._handle_r()
        hp = QPen(QColor('#ff6600'), 1.5)
        hp.setCosmetic(True)
        painter.save()
        painter.setPen(hp)
        painter.setBrush(QBrush(QColor('#ff9933')))
        for pt in self._handle_points():
            painter.drawEllipse(pt, r, r)
        painter.restore()

    def _hit_handle(self, local_pos: QPointF) -> int:
        r = self._handle_r() * 1.8
        best_i, best_d = 0, r + 1
        for i, pt in enumerate(self._handle_points(), start=1):
            d = (local_pos - pt).manhattanLength()
            if d <= r and d < best_d:
                best_i, best_d = i, d
        return best_i

    def mousePressEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton
                and self.isSelected()
                and not getattr(self, '_locked', False)):
            hit = self._hit_handle(event.pos())
            if hit:
                self._drag_handle = hit
                self._geom_before = self._geom_state()
                event.accept()
                return
        self._drag_handle = 0
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_handle:
            pt = event.pos()
            if self.scene() and self.scene().views():
                view = self.scene().views()[0]
                if getattr(view, '_snap_enabled', False):
                    spt = self.mapToScene(pt)
                    spt = QPointF(round(spt.x()), round(spt.y()))
                    pt = self.mapFromScene(spt)
            self.prepareGeometryChange()
            self._resize_from_handle(self._drag_handle, pt)
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag_handle and event.button() == Qt.MouseButton.LeftButton:
            old = self._geom_before
            new = self._geom_state()
            if old and old != new:
                if self.scene() and self.scene().views():
                    view = self.scene().views()[0]
                    if hasattr(view, '_undo_stack'):
                        view._undo_stack.push(
                            _GeomResizeCmd(self, old, new))
            self._drag_handle = 0
            self._geom_before = None
            event.accept()
            return
        super().mouseReleaseEvent(event)


# ── Dimension ─────────────────────────────────────────────────────────────────

class DimensionItem(_ResizeHandlesMixin, _SelectableMixin, QGraphicsItem):
    item_type = 'dimension'

    def __init__(self, dx: float = 120, dy: float = 0, offset: float = 24):
        QGraphicsItem.__init__(self)
        self._setup_base()
        self._resize_setup()
        self.dx     = float(dx)      # end point relative to item pos
        self.dy     = float(dy)
        self.offset = float(offset)  # perpendicular offset (inches)

    def boundingRect(self) -> QRectF:
        L = math.hypot(self.dx, self.dy)
        pad = self._handle_pad()
        if L < 0.1:
            return QRectF(-30 - pad, -30 - pad, 60 + pad * 2, 60 + pad * 2)
        ux, uy = -self.dy / L, self.dx / L
        off    = abs(self.offset) + 30
        xs = [0, self.dx,
              ux * off, -ux * off,
              self.dx + ux * off, self.dx - ux * off]
        ys = [0, self.dy,
              uy * off, -uy * off,
              self.dy + uy * off, self.dy - uy * off]
        m  = 20
        return QRectF(min(xs) - m, min(ys) - m,
                      max(xs) - min(xs) + m * 2,
                      max(ys) - min(ys) + m * 2)

    def _handle_points(self):
        return [QPointF(0, 0), QPointF(self.dx, self.dy)]

    def _geom_state(self) -> dict:
        p = self.pos()
        return {'x': p.x(), 'y': p.y(), 'dx': float(self.dx), 'dy': float(self.dy)}

    def _apply_geom(self, state: dict):
        self.prepareGeometryChange()
        self.dx = float(state['dx'])
        self.dy = float(state['dy'])
        self.setPos(state['x'], state['y'])
        self.update()

    def _resize_from_handle(self, idx: int, local_pos: QPointF):
        if idx == 1:
            p = self.pos()
            p2x, p2y = p.x() + self.dx, p.y() + self.dy
            spt = self.mapToScene(local_pos)
            self.setPos(spt)
            self.dx = p2x - spt.x()
            self.dy = p2y - spt.y()
        else:
            self.dx = float(local_pos.x())
            self.dy = float(local_pos.y())

    def paint(self, painter, option, widget=None):
        L = math.hypot(self.dx, self.dy)
        if L < 0.1:
            return
        col = _ink(self.isSelected())
        pen = QPen(col, 1)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # Perpendicular unit vector (offset direction)
        ux, uy = -self.dy / L, self.dx / L
        ox, oy = ux * self.offset, uy * self.offset

        # Dimension line endpoints
        e1x, e1y = ox,             oy
        e2x, e2y = self.dx + ox,   self.dy + oy
        overshoot, gap = 8, 3

        # Extension lines
        painter.drawLine(QLineF(ux * gap,              uy * gap,
                                e1x + ux * overshoot,  e1y + uy * overshoot))
        painter.drawLine(QLineF(self.dx + ux * gap,    self.dy + uy * gap,
                                e2x + ux * overshoot,  e2y + uy * overshoot))
        # Dimension line
        painter.drawLine(QLineF(e1x, e1y, e2x, e2y))

        # Tick marks (along the measured direction)
        tick = 5
        tx   = self.dx / L * tick
        ty   = self.dy / L * tick
        painter.drawLine(QLineF(e1x - tx, e1y - ty, e1x + tx, e1y + ty))
        painter.drawLine(QLineF(e2x - tx, e2y - ty, e2x + tx, e2y + ty))

        # Label
        label     = _ft(L / 12)
        mid_x     = (e1x + e2x) / 2
        mid_y     = (e1y + e2y) / 2
        angle_deg = math.degrees(math.atan2(self.dy, self.dx))
        if angle_deg > 90 or angle_deg <= -90:
            angle_deg += 180

        painter.save()
        painter.translate(mid_x, mid_y)
        painter.rotate(angle_deg)
        font = QFont('Arial')
        font.setPixelSize(9)
        painter.setFont(font)
        fm  = QFontMetricsF(font)
        tw  = fm.horizontalAdvance(label)
        painter.fillRect(QRectF(-tw / 2 - 2, -14, tw + 4, 12), _LBL_BG)
        painter.setPen(_LBL_PEN)
        painter.drawText(QPointF(-tw / 2, -4), label)
        painter.restore()
        self._paint_handles(painter)

    def to_dict(self) -> dict:
        p = self.pos()
        return {
            'type':   self.item_type,
            'id':     self.item_id,
            'x1':     p.x(),           'y1': p.y(),
            'x2':     p.x() + self.dx, 'y2': p.y() + self.dy,
            'offset': self.offset,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'DimensionItem':
        item = cls(d['x2'] - d['x1'], d['y2'] - d['y1'], d.get('offset', 24))
        item.item_id = d['id']
        item.setPos(d['x1'], d['y1'])
        return item

    def info_str(self) -> str:
        return f"Dimension\n  {_ft(math.hypot(self.dx, self.dy) / 12)}"



# ── Post (structural column) ──────────────────────────────────────────────────

class PostItem(_ResizeHandlesMixin, _SelectableMixin, QGraphicsItem):
    item_type = 'post'

    def __init__(self, size: float = 3.5):
        QGraphicsItem.__init__(self)
        self._setup_base()
        self._resize_setup()
        self.post_size = float(size)

    def boundingRect(self) -> QRectF:
        s, m = self.post_size, max(4, self._handle_pad())
        return QRectF(-s / 2 - m, -s / 2 - m, s + m * 2, s + m * 2 + 20)

    def _handle_points(self):
        s = self.post_size / 2.0
        return [QPointF(-s, -s), QPointF(s, -s), QPointF(s, s), QPointF(-s, s)]

    def _geom_state(self) -> dict:
        return {'post_size': float(self.post_size)}

    def _apply_geom(self, state: dict):
        self.prepareGeometryChange()
        self.post_size = max(_RESIZE_MIN, float(state['post_size']))
        self.update()

    def _resize_from_handle(self, idx: int, local_pos: QPointF):
        half = max(abs(local_pos.x()), abs(local_pos.y()), _RESIZE_MIN / 2.0)
        self.post_size = max(_RESIZE_MIN, half * 2.0)

    def paint(self, painter, option, widget=None):
        s   = self.post_size
        col = _ink(self.isSelected(), '#5a3a10')
        pen = QPen(col, 1.5)
        pen.setCosmetic(True)
        fill = (SEL_COLOR if self.isSelected()
                else (QColor(220, 220, 220, 180) if PRINT_MODE
                      else QColor(180, 130, 60, 200)))
        painter.setPen(pen)
        painter.setBrush(QBrush(fill))
        painter.drawRect(QRectF(-s / 2, -s / 2, s, s))
        # Diagonal cross (standard architectural post symbol)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(QLineF(-s / 2, -s / 2,  s / 2,  s / 2))
        painter.drawLine(QLineF( s / 2, -s / 2, -s / 2,  s / 2))
        _lbl(painter, f'{s}"', 0, s / 2 + 10)
        self._paint_handles(painter)

    def to_dict(self) -> dict:
        p = self.pos()
        return {
            'type': self.item_type,
            'id':   self.item_id,
            'x':    p.x(), 'y': p.y(),
            'size': self.post_size,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'PostItem':
        item = cls(d.get('size', 3.5))
        item.item_id = d['id']
        item.setPos(d['x'], d['y'])
        return item

    def info_str(self) -> str:
        return f"Post\n  {self.post_size:.2f}\" sq"


# ── Joist fill (floor/ceiling framing pattern) ────────────────────────────────

class JoistFillItem(_ResizeHandlesMixin, _SelectableMixin, QGraphicsItem):
    item_type = 'joist_fill'

    def __init__(self, w: float = 120, h: float = 96,
                 spacing: float = 16, direction: str = 'h'):
        QGraphicsItem.__init__(self)
        self._setup_base()
        self._resize_setup()
        self.w         = float(w)          # region width  (always >= 0)
        self.h         = float(h)          # region height (always >= 0)
        self.spacing   = float(spacing)    # centre-to-centre, inches
        self.direction = direction         # 'h' = horiz joists, 'v' = vert
        self.label     = ''               # user-set section name
        self.blocking_rows = 0            # mid-span rows already drawn
        self.beam_size = ''               # set when an intermediate beam is drawn

    def boundingRect(self) -> QRectF:
        m = max(4, self._handle_pad())
        return QRectF(-m, -m, self.w + m * 2, self.h + m * 2)

    def _handle_points(self):
        return [
            QPointF(0, 0),
            QPointF(self.w, 0),
            QPointF(self.w, self.h),
            QPointF(0, self.h),
        ]

    def _geom_state(self) -> dict:
        p = self.pos()
        return {'x': p.x(), 'y': p.y(), 'w': float(self.w), 'h': float(self.h)}

    def _apply_geom(self, state: dict):
        self.prepareGeometryChange()
        self.w = max(_RESIZE_MIN, float(state['w']))
        self.h = max(_RESIZE_MIN, float(state['h']))
        self.setPos(state['x'], state['y'])
        self.update()

    def _resize_from_handle(self, idx: int, local_pos: QPointF):
        p = self.pos()
        x0, y0 = p.x(), p.y()
        x1, y1 = p.x() + self.w, p.y() + self.h
        spt = self.mapToScene(local_pos)
        if idx == 1:
            x0, y0 = spt.x(), spt.y()
        elif idx == 2:
            x1, y0 = spt.x(), spt.y()
        elif idx == 3:
            x1, y1 = spt.x(), spt.y()
        else:
            x0, y1 = spt.x(), spt.y()
        nx, ny = min(x0, x1), min(y0, y1)
        self.w = max(abs(x1 - x0), _RESIZE_MIN)
        self.h = max(abs(y1 - y0), _RESIZE_MIN)
        self.setPos(nx, ny)

    def paint(self, painter, option, widget=None):
        if self.w < 1 or self.h < 1:
            return
        col = _ink(self.isSelected())

        # Dashed bounding rectangle
        pen = QPen(col, 1)
        pen.setCosmetic(True)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(QBrush(QColor(0, 0, 0, 12) if PRINT_MODE
                                else QColor(40, 60, 95, 30)))
        painter.drawRect(QRectF(0, 0, self.w, self.h))

        # Joist lines
        jpen = QPen(col, 1)
        jpen.setCosmetic(True)
        painter.setPen(jpen)
        sp = max(self.spacing, 1)
        if self.direction == 'h':
            y = sp
            while y < self.h:
                painter.drawLine(QLineF(0, y, self.w, y))
                y += sp
        else:
            x = sp
            while x < self.w:
                painter.drawLine(QLineF(x, 0, x, self.h))
                x += sp

        # Label
        sp_str  = f'{sp:.4g}"'
        dir_str = 'Horiz' if self.direction == 'h' else 'Vert'
        label   = f'{sp_str} o.c.  {dir_str}'
        lpen = QPen(col, 0)
        painter.setPen(lpen)
        font = QFont('Arial')
        font.setPixelSize(8)
        painter.setFont(font)
        painter.drawText(QPointF(4, 10), label)

        # User section label (if set)
        if getattr(self, 'label', ''):
            font2 = QFont('Arial'); font2.setPixelSize(11); font2.setBold(True)
            painter.setFont(font2)
            painter.drawText(
                QRectF(4, 16, self.w - 8, self.h - 20),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                self.label)
        self._paint_handles(painter)

    def to_dict(self) -> dict:
        p = self.pos()
        return {
            'type':      self.item_type,
            'id':        self.item_id,
            'x':         p.x(), 'y': p.y(),
            'w':         self.w, 'h': self.h,
            'spacing':   self.spacing,
            'direction': self.direction,
            'label':     getattr(self, 'label', ''),
            'blocking_rows': int(getattr(self, 'blocking_rows', 0) or 0),
            'beam_size': str(getattr(self, 'beam_size', '') or ''),
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'JoistFillItem':
        item = cls(d['w'], d['h'], d.get('spacing', 16), d.get('direction', 'h'))
        item.item_id = d['id']
        item.label   = d.get('label', '')
        item.blocking_rows = int(d.get('blocking_rows', 0) or 0)
        item.beam_size = str(d.get('beam_size', '') or '')
        item.setPos(d['x'], d['y'])
        return item

    def info_str(self) -> str:
        sp     = self.spacing
        label  = f'{sp:.4g}"'
        dir_l  = 'Horiz' if self.direction == 'h' else 'Vert'
        region = f"{_ft(self.w/12)} × {_ft(self.h/12)}"
        return f"Joist Fill\n  {label} o.c.  {dir_l}\n  Region: {region}"


# ── Shape (rectangle / ellipse) ───────────────────────────────────────────────

class ShapeItem(_SelectableMixin, QGraphicsItem):
    item_type = 'shape'

    def __init__(self, w: float = 0, h: float = 0,
                 shape_type: str = 'rect',
                 fill: str = '#2a3f5f', border: str = '#e0e8f0'):
        QGraphicsItem.__init__(self)
        self._setup_base()
        self.w          = float(w)
        self.h          = float(h)
        self.shape_type = shape_type   # 'rect' or 'ellipse'
        self.fill       = fill
        self.border     = border

    def boundingRect(self) -> QRectF:
        m = 4
        return QRectF(-m, -m, self.w + m * 2, self.h + m * 2)

    def paint(self, painter, option, widget=None):
        if self.w < 1 or self.h < 1:
            return
        b_col = _ink(self.isSelected(), self.border)
        pen   = QPen(b_col, 1.5)
        pen.setCosmetic(True)
        painter.setPen(pen)
        f_col = QColor('#f4f4f4') if PRINT_MODE else QColor(self.fill)
        f_col.setAlpha(40 if PRINT_MODE else 180)
        painter.setBrush(QBrush(f_col))
        r = QRectF(0, 0, self.w, self.h)
        if self.shape_type == 'ellipse':
            painter.drawEllipse(r)
        else:
            painter.drawRect(r)
        _lbl(painter, f'{_ft(self.w / 12)} \u00d7 {_ft(self.h / 12)}',
             self.w / 2, self.h / 2)

    def to_dict(self) -> dict:
        p = self.pos()
        return {
            'type':       self.item_type,
            'id':         self.item_id,
            'x':          p.x(), 'y': p.y(),
            'w':          self.w, 'h': self.h,
            'shape_type': self.shape_type,
            'fill':       self.fill,
            'border':     self.border,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'ShapeItem':
        item = cls(d['w'], d['h'],
                   shape_type=d.get('shape_type', 'rect'),
                    fill=d.get('fill', '#2a3f5f'),
                    border=d.get('border', '#e0e8f0'))
        item.item_id = d['id']
        item.setPos(d['x'], d['y'])
        return item

    def info_str(self) -> str:
        t = 'Rectangle' if self.shape_type == 'rect' else 'Ellipse'
        return f"{t}\n  {_ft(self.w / 12)} × {_ft(self.h / 12)}"


# ── Line-resize undo command ─────────────────────────────────────────────────

class _LineResizeCmd(QUndoCommand):
    def __init__(self, item, old_ln: QLineF, new_ln: QLineF, parent=None):
        super().__init__('Resize line', parent)
        self._item = item
        self._old  = old_ln
        self._new  = new_ln
        # A wall resize moves its hosted doors/windows; undo puts them back.
        states = getattr(item, 'hosted_states', None)
        self._hosted = states() if callable(states) else []

    def undo(self):
        self._item.setLine(self._old)
        for state in self._hosted:
            state[0].restore_host_state(state)

    def redo(self): self._item.setLine(self._new)


# ── Decorative Line ───────────────────────────────────────────────────────────

class LineItem(_SelectableMixin, QGraphicsLineItem):
    item_type = 'line'

    def __init__(self, x1: float = 0, y1: float = 0,
                 x2: float = 0, y2: float = 0,
                 color: str = '#e0e8f0', style: str = 'solid'):
        QGraphicsLineItem.__init__(self, x1, y1, x2, y2)
        self._setup_base()
        self.line_color   = color
        self.line_style   = style   # 'solid', 'dash', 'dot'
        self._drag_handle = 0       # 0=none, 1=p1, 2=p2
        self._line_before = None    # QLineF snapshot before drag
        self._apply_pen()

    def _apply_pen(self):
        _styles = {
            'solid': Qt.PenStyle.SolidLine,
            'dash':  Qt.PenStyle.DashLine,
            'dot':   Qt.PenStyle.DotLine,
        }
        pen = QPen(QColor(self.line_color), 1.5)
        pen.setCosmetic(True)
        pen.setStyle(_styles.get(self.line_style, Qt.PenStyle.SolidLine))
        self.setPen(pen)

    def boundingRect(self) -> QRectF:
        """Expand base rect to include the label above and endpoint handles."""
        return super().boundingRect().adjusted(-10, -30, 10, 10)

    def _handle_r(self) -> float:
        """Endpoint handle radius in local (scene) units ≈ 7 screen px."""
        if self.scene() and self.scene().views():
            m11 = max(0.01, self.scene().views()[0].transform().m11())
        else:
            m11 = 2.0
        return 7.0 / m11

    def shape(self) -> QPainterPath:
        path = super().shape()
        ln   = self.line()
        path.addEllipse(ln.p1(), 8.0, 8.0)   # fixed hit radius, no view query
        path.addEllipse(ln.p2(), 8.0, 8.0)
        return path

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            r  = self._handle_r() * 1.8   # slightly forgiving
            ln = self.line()
            ep = event.pos()
            d1 = (ep - ln.p1()).manhattanLength()
            d2 = (ep - ln.p2()).manhattanLength()
            if d1 <= r and d1 <= d2:
                self._drag_handle = 1
                self._line_before = QLineF(ln)
                event.accept()
                return
            if d2 <= r:
                self._drag_handle = 2
                self._line_before = QLineF(ln)
                event.accept()
                return
        self._drag_handle = 0
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_handle:
            ln  = self.line()
            pt  = event.pos()
            # snap dragged point to grid if canvas snap is on
            if self.scene() and self.scene().views():
                view = self.scene().views()[0]
                if getattr(view, '_snap_enabled', False):
                    # 1-inch snap for line endpoints (allows fractional measurements)
                    spt = self.mapToScene(pt)
                    spt = QPointF(round(spt.x()), round(spt.y()))
                    pt  = self.mapFromScene(spt)
            if self._drag_handle == 1:
                self.setLine(QLineF(pt, ln.p2()))
            else:
                self.setLine(QLineF(ln.p1(), pt))
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag_handle and event.button() == Qt.MouseButton.LeftButton:
            old_ln = self._line_before
            new_ln = self.line()
            if old_ln and old_ln != new_ln:
                if self.scene() and self.scene().views():
                    view = self.scene().views()[0]
                    if hasattr(view, '_undo_stack'):
                        view._undo_stack.push(
                            _LineResizeCmd(self, old_ln, new_ln))
            self._drag_handle = 0
            self._line_before = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paint(self, painter, option, widget=None):
        if PRINT_MODE:
            old = self.pen()
            p = QPen(_ink(self.isSelected(), self.line_color), old.widthF())
            p.setCosmetic(True)
            p.setStyle(old.style())
            painter.setPen(p)
            painter.drawLine(self.line())
        else:
            super().paint(painter, option, widget)
        ln = self.line()
        L  = ln.length()
        if L > 0.1:
            _lbl(painter, _ft(L / 12),
                 (ln.x1() + ln.x2()) / 2,
                 (ln.y1() + ln.y2()) / 2 - 6)
        if self.isSelected():
            r  = self._handle_r()
            hp = QPen(QColor('#ff6600'), 1.5)
            hp.setCosmetic(True)
            painter.save()
            painter.setPen(hp)
            painter.setBrush(QBrush(QColor('#ff9933')))
            painter.drawEllipse(ln.p1(), r, r)
            painter.drawEllipse(ln.p2(), r, r)
            painter.restore()

    def to_dict(self) -> dict:
        ln = self.line()
        p  = self.pos()
        return {
            'type':       self.item_type,
            'id':         self.item_id,
            'x1':         p.x() + ln.x1(), 'y1': p.y() + ln.y1(),
            'x2':         p.x() + ln.x2(), 'y2': p.y() + ln.y2(),
            'line_color': self.line_color,
            'line_style': self.line_style,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'LineItem':
        item = cls(d['x1'], d['y1'], d['x2'], d['y2'],
                    color=d.get('line_color', '#e0e8f0'),
                   style=d.get('line_style', 'solid'))
        item.item_id = d['id']
        return item

    def info_str(self) -> str:
        ln = self.line()
        p  = self.pos()
        L  = QLineF(p.x() + ln.x1(), p.y() + ln.y1(),
                    p.x() + ln.x2(), p.y() + ln.y2()).length()
        return f"Line ({self.line_style})\n  {_ft(L / 12)} long"


# ── Text label ────────────────────────────────────────────────────────────────

class TextItem(_SelectableMixin, QGraphicsItem):
    item_type = 'text'

    def __init__(self, text: str = 'Text', font_size: int = 12,
                 color: str = '#e8edf3'):
        QGraphicsItem.__init__(self)
        self._setup_base()
        self.text      = text
        self.font_size = int(font_size)
        self.color     = color

    def _font(self) -> QFont:
        f = QFont('Arial')
        f.setPointSize(self.font_size)
        return f

    def boundingRect(self) -> QRectF:
        fm = QFontMetricsF(self._font())
        return QRectF(0, 0, fm.horizontalAdvance(self.text) + 10, fm.height() + 8)

    def paint(self, painter, option, widget=None):
        col = _ink(self.isSelected(), self.color)
        if self.isSelected():
            painter.fillRect(self.boundingRect(), QColor(255, 200, 80, 55))
        painter.setFont(self._font())
        painter.setPen(QPen(col, 0))
        fm = QFontMetricsF(self._font())
        painter.drawText(QPointF(4, fm.ascent() + 4), self.text)

    def to_dict(self) -> dict:
        p = self.pos()
        return {
            'type':      self.item_type,
            'id':        self.item_id,
            'x':         p.x(), 'y': p.y(),
            'text':      self.text,
            'font_size': self.font_size,
            'color':     self.color,
        }

    @classmethod
    def from_dict(cls, d: dict) -> 'TextItem':
        item = cls(d.get('text', 'Text'), d.get('font_size', 12),
                   d.get('color', '#e8edf3'))
        item.item_id = d['id']
        item.setPos(d['x'], d['y'])
        return item

    def info_str(self) -> str:
        preview = self.text[:20] + ('…' if len(self.text) > 20 else '')
        return f"Text  {self.font_size}pt\n  \"{preview}\""


# ── Helpers ───────────────────────────────────────────────────────────────────


class GroupItem(QGraphicsItemGroup):
    """Container that groups multiple CAD items into a single movable unit."""
    item_type = 'group'

    def __init__(self):
        super().__init__()
        self.item_id    = str(uuid.uuid4())
        self._layer_idx = 0
        self._locked    = False
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable,    True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)

    def to_dict(self) -> dict:
        children = []
        for child in self.childItems():
            if hasattr(child, 'to_dict'):
                d = child.to_dict()
                d['layer_idx'] = getattr(child, '_layer_idx', 0)
                children.append(d)
        # Child types this build does not know ride through unchanged (CQ-07).
        children.extend(copy.deepcopy(getattr(self, '_unknown_children', None) or []))
        return {
            'type':      self.item_type,
            'id':        self.item_id,
            'x':         self.pos().x(),
            'y':         self.pos().y(),
            'layer_idx': self._layer_idx,
            'children':  children,
        }

    @staticmethod
    def from_dict(d: dict) -> 'GroupItem':
        g = GroupItem()
        g.item_id    = d.get('id', str(uuid.uuid4()))
        g._layer_idx = d.get('layer_idx', 0)
        g.setPos(d.get('x', 0), d.get('y', 0))
        return g

    def info_str(self) -> str:
        n = sum(1 for c in self.childItems() if hasattr(c, 'to_dict'))
        return f'Group ({n} item{"s" if n != 1 else ""})'


# ── Helpers ───────────────────────────────────────────────────────────────────

def opening_width_in(item) -> float:
    """Width in inches of a door, cased opening or window item (0 when unknown)."""
    import math as _m
    for attr in ('door_width', 'width_in'):
        v = getattr(item, attr, None)
        if v:
            try:
                return float(v)
            except (TypeError, ValueError):
                pass
    try:
        return float(_m.hypot(float(item.dx), float(item.dy)))
    except (AttributeError, TypeError, ValueError):
        return 0.0


def opening_run_in(item, scene_items):
    """Inches of wall an opening can use: its host wall's length, else the Room-tool room
    edge it sits on. None off a wall. One rule for typing a width (Properties) and for the
    Door / Window tools' first placement (H-plan walk bug 2).

    Duplex walk bug 3: the wall is the room edge the opening sits on. Joining collinear
    edges made a U-plan wing's 22 ft side one 34 ft run with the rear unit's."""
    import math as _m
    wall = item.host_wall() if getattr(item, 'wall_id', None) and hasattr(item, 'host_wall') else None
    if wall is not None:
        try:
            return float(wall.host_geom().length)
        except (AttributeError, TypeError, ValueError):
            return None
    w = opening_width_in(item)
    if w <= 1e-6:
        return None
    if hasattr(item, 'dx') and not hasattr(item, 'door_width') and not hasattr(item, 'width_in'):
        a = item.mapToScene(0.0, 0.0)
        b = item.mapToScene(float(item.dx), float(item.dy))
    else:
        a = item.mapToScene(0.0, 0.0)
        b = item.mapToScene(w, 0.0)
    ln = _m.hypot(b.x() - a.x(), b.y() - a.y())
    if ln < 1e-6:
        return None
    ux, uy = (b.x() - a.x()) / ln, (b.y() - a.y()) / ln
    st = parse_story(getattr(item, 'story', 1), 1)
    spans = []
    for r in scene_items:
        if not isinstance(r, RoomItem) or getattr(r, 'kind', None) in ('Deck', 'Porch', 'Patio'):
            continue
        if r is item or getattr(r, '_plan_ghost', False):
            continue
        if parse_story(getattr(r, 'story', 1), 1) != st:
            continue
        rc = r.rect()
        pts = [r.mapToScene(rc.topLeft()), r.mapToScene(rc.topRight()),
               r.mapToScene(rc.bottomRight()), r.mapToScene(rc.bottomLeft())]
        for i in range(4):
            p, q = pts[i], pts[(i + 1) % 4]
            ex, ey = q.x() - p.x(), q.y() - p.y()
            el = _m.hypot(ex, ey)
            if el < 6.0 or abs(abs((ex * ux + ey * uy) / el) - 1.0) > 1e-3:
                continue
            if abs((p.x() - a.x()) * uy - (p.y() - a.y()) * ux) > 4.0:      # off the line
                continue
            t0 = (p.x() - a.x()) * ux + (p.y() - a.y()) * uy
            t1 = (q.x() - a.x()) * ux + (q.y() - a.y()) * uy
            spans.append((min(t0, t1), max(t0, t1)))
    if not spans:
        return None
    on = [s1 - s0 for s0, s1 in spans if s0 - 1.0 <= 0.0 <= s1 + 1.0]
    return max(on) if on else None


def opening_kind_name(item) -> str:
    n = type(item).__name__
    return 'Window' if 'Window' in n else ('Opening' if 'Cased' in n else 'Door')


def opening_fit_text(kind, width_in, run_in) -> str:
    """'Door width 16'-0" does not fit its 5'-0" wall' (the shared wall-fit message)."""
    return (f'{kind} width {_ft(float(width_in) / 12.0)} does not fit its '
            f'{_ft(float(run_in) / 12.0)} wall')


def _ft(feet: float) -> str:
    """Format to nearest 1/8": e.g. 12' 6 1/4"  |  6 3/8"  |  22'"""
    total_in_f = abs(feet) * 12
    sign       = '-' if feet < 0 else ''

    eighths  = round(total_in_f * 8)   # total measurement in 1/8-inch units
    whole_in = eighths // 8            # whole inches
    rem8     = eighths % 8             # fractional part (0-7 eighths)

    ft   = whole_in // 12
    inch = whole_in % 12

    # Build reduced fraction string  e.g. rem8=2 → "1/4"
    if rem8:
        g    = math.gcd(rem8, 8)
        frac = f'{rem8 // g}/{8 // g}'
    else:
        frac = ''

    if ft == 0:
        if inch == 0:
            return f'{sign}{frac}"' if frac else '0"'
        if frac:
            return f'{sign}{inch} {frac}"'
        return f'{sign}{inch}"'
    else:
        if inch == 0 and not frac:
            return f"{sign}{ft}'"
        if inch == 0:
            return f"{sign}{ft}' 0 {frac}\""
        if not frac:
            return f"{sign}{ft}' {inch}\""
        return f"{sign}{ft}' {inch} {frac}\""


# ── _lbl helpers (font created once; metrics always from painter for correct scale) ──
_LBL_FONT: 'QFont | None' = None
_LBL_BG    = QColor(20, 28, 42, 210)
_LBL_PEN   = QPen(QColor('#ffffff'), 0)


# Hide compact plan labels below this many device pixels per scene inch.
# Default canvas zoom is 2 px/in; print / PDF / PNG paper mode always keeps labels.
LBL_MIN_LOD = 1.0


def _paint_lod(painter) -> float:
    """Device pixels per scene unit, from the painter's world transform."""
    return float(QStyleOptionGraphicsItem.levelOfDetailFromTransform(
        painter.worldTransform()))


def _lbl_visible(painter) -> bool:
    """True when a plan label should be drawn at the current view scale."""
    return PRINT_MODE or _paint_lod(painter) >= LBL_MIN_LOD


# CP-UI-038: on the screen, a plan label that would land on one already
# drawn this frame is skipped, so junction labels stay readable.  The canvas
# starts each frame with lbl_frame_reset(painter); print, PDF and PNG output
# (another painter, or PRINT_MODE) keep every label.
_LBL_FRAME: dict = {'painter': None, 'rects': []}


def lbl_frame_reset(painter=None) -> None:
    import shiboken6
    _LBL_FRAME['painter'] = (shiboken6.getCppPointer(painter)[0]
                             if painter is not None else None)
    _LBL_FRAME['rects'] = []


def _lbl_collides(painter, rect: QRectF) -> bool:
    if PRINT_MODE or _LBL_FRAME['painter'] is None:
        return False
    import shiboken6
    if shiboken6.getCppPointer(painter)[0] != _LBL_FRAME['painter']:
        return False
    dev = painter.worldTransform().mapRect(rect).adjusted(-1, -1, 1, 1)
    if any(dev.intersects(r) for r in _LBL_FRAME['rects']):
        return True
    _LBL_FRAME['rects'].append(dev)
    return False


def _lbl(painter, text: str, cx: float, cy: float) -> None:
    """Draw a compact dimension tag centred at (cx, cy) in scene coords.
    Uses painter.fontMetrics() so sizes are always in the current scene-unit space.
    Hidden when the view is zoomed out below LBL_MIN_LOD, except in print mode.
    The opening or room symbol is drawn by the item and stays visible."""
    if not _lbl_visible(painter):
        return
    global _LBL_FONT
    if _LBL_FONT is None:
        _LBL_FONT = QFont('Arial')
        _LBL_FONT.setPixelSize(9)
    painter.save()
    painter.setFont(_LBL_FONT)
    fm = painter.fontMetrics()          # scene-coordinate metrics (zoom-aware)
    tw = fm.horizontalAdvance(text)
    th = fm.height()
    if _lbl_collides(painter, QRectF(cx - tw / 2 - 2, cy - th, tw + 4, th + 2)):
        painter.restore()
        return
    t = painter.worldTransform()
    if t.m11() < -1e-6 or (abs(t.m11()) <= 1e-6 and t.m12() < 0):
        # Cape Cod walk bug 15: an item turned past 90 deg (a door at 180) would draw its
        # tags upside down. Turn the tag half a turn about its own centre.
        mx, my = cx, cy - th / 2.0 + 1.0
        painter.translate(mx, my)
        painter.rotate(180.0)
        painter.translate(-mx, -my)
    painter.fillRect(QRectF(cx - tw / 2 - 2, cy - th, tw + 4, th + 2), _LBL_BG)
    painter.setPen(_LBL_PEN)
    painter.drawText(QPointF(cx - tw / 2, cy), text)
    painter.restore()
