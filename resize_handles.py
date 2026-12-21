"""UX2-2: one click-and-drag resize system for every placeable item, in 2D and 3D.

Items that already carry their own handles (posts, joist fills, dimensions, lines: items.py
_ResizeHandlesMixin / LineItem) keep them.  Everything else gets handles from one adapter per
geometry family instead of per-item special cases:

- rect:   rooms (decks, porches), roof pieces, fixtures / furniture / catalog items / vegetation,
          shapes.  8 handles (corners + edge midpoints) on the item's local rectangle; the opposite
          corner / edge stays put in the plan, rotation is respected.
- width:  doors and windows hosted on a wall.  2 handles at the jambs; the opening stays hosted
          and the wall-hosting rules clamp it.
- line:   walls.  2 handles at the ends (length along the wall), never below edit3d.MIN_WALL_IN.

Each gesture is one undo step (ResizeCmd).  Sizes snap like the canvas and respect each family's
min / max.  The 3D editor uses the same adapters (resize_from_plan_delta) on the picked item.
"""
from __future__ import annotations

import math

import qt_compat  # noqa: F401
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QUndoCommand, QPen, QBrush, QColor

import crash_log as _crash_log

MIN_IN = {'room': 12.0, 'roof': 12.0, 'fixture': 2.0, 'shape': 1.0, 'door': 18.0, 'window': 12.0,
          'wall': 12.0}
MAX_IN = {'room': 2400.0, 'roof': 2400.0, 'fixture': 1200.0, 'shape': 2400.0, 'door': 288.0,
          'window': 192.0, 'wall': 6000.0}


def _snap(v, canvas, fine=False):
    import edit3d
    return edit3d.snap_dist(v, canvas, fine=fine) if canvas is not None else float(v)


class ResizeCmd(QUndoCommand):
    def __init__(self, adapter, old, new, label='Resize'):
        super().__init__(label)
        self.a, self.old, self.new = adapter, old, new
        self._first = True

    def redo(self):
        if self._first:
            self._first = False
            return
        self.a.apply(self.new)

    def undo(self):
        self.a.apply(self.old)


class _Adapter:
    family = 'rect'

    def __init__(self, item, kind):
        self.item = item
        self.kind = kind

    @property
    def lo(self):
        return MIN_IN.get(self.kind, 1.0)

    @property
    def hi(self):
        return MAX_IN.get(self.kind, 2400.0)


class RectAdapter(_Adapter):
    """Local rectangle (0, 0, w, h) items."""

    def wh(self):
        it = self.item
        if self.kind in ('room', 'roof'):
            r = it.rect()
            return r.width(), r.height()
        if self.kind == 'fixture':
            return float(it._w), float(it._h)
        return float(it.w), float(it.h)

    def _set_wh(self, w, h):
        it = self.item
        it.prepareGeometryChange()
        if self.kind in ('room', 'roof'):
            r = it.rect()
            if abs(r.x()) > 1e-9 or abs(r.y()) > 1e-9:
                it.setPos(it.mapToScene(r.topLeft()))
            it.setRect(0.0, 0.0, w, h)
        elif self.kind == 'fixture':
            it._w, it._h = float(w), float(h)
            it._update_transform_origin()
        else:
            it.w, it.h = float(w), float(h)
        it.update()

    def state(self):
        w, h = self.wh()
        p = self.item.pos()
        return (p.x(), p.y(), w, h)

    def apply(self, st):
        x, y, w, h = st
        self._set_wh(w, h)
        self.item.setPos(x, y)

    def handles(self):
        w, h = self.wh()
        pts = [(0, 0), (w / 2, 0), (w, 0), (w, h / 2), (w, h), (w / 2, h), (0, h), (0, h / 2)]
        return [QPointF(*p) for p in pts]

    def resize(self, idx, local_pt, canvas=None, fine=False):
        """Handle idx (0..7, clockwise from top-left) to local point; opposite side fixed."""
        w, h = self.wh()
        x0, y0, x1, y1 = 0.0, 0.0, w, h
        fx = {0: 0, 6: 0, 7: 0, 2: 1, 3: 1, 4: 1}.get(idx)      # 0 = left edge moves, 1 = right
        fy = {0: 0, 1: 0, 2: 0, 4: 1, 5: 1, 6: 1}.get(idx)
        if self.kind == 'roof' and canvas is not None:
            if getattr(canvas, 'roof_snap_enabled', True) and not fine:
                from roof_sections import snap_roof_point
                sc_pt = self.item.mapToScene(local_pt)
                sn_sc = snap_roof_point(
                    sc_pt, canvas.scene(), exclude=self.item,
                    grid_step=(getattr(canvas, '_snap', None)
                               if getattr(canvas, '_snap_on', True) else None))
                local_pt = self.item.mapFromScene(sn_sc)
            # Either roof-snapped to exact target or snap OFF (free resize): do not re-grid-snap
            if fx == 0:
                x0 = x1 - _clamp(x1 - local_pt.x(), self.lo, self.hi)
            elif fx == 1:
                x1 = x0 + _clamp(local_pt.x() - x0, self.lo, self.hi)
            if fy == 0:
                y0 = y1 - _clamp(y1 - local_pt.y(), self.lo, self.hi)
            elif fy == 1:
                y1 = y0 + _clamp(local_pt.y() - y0, self.lo, self.hi)
            self.set_local_rect(x0, y0, x1, y1)
            return
        if fx == 0:
            x0 = x1 - _clamp(_snap(x1 - local_pt.x(), canvas, fine), self.lo, self.hi)
        elif fx == 1:
            x1 = x0 + _clamp(_snap(local_pt.x() - x0, canvas, fine), self.lo, self.hi)
        if fy == 0:
            y0 = y1 - _clamp(_snap(y1 - local_pt.y(), canvas, fine), self.lo, self.hi)
        elif fy == 1:
            y1 = y0 + _clamp(_snap(local_pt.y() - y0, canvas, fine), self.lo, self.hi)
        self.set_local_rect(x0, y0, x1, y1)

    def set_local_rect(self, x0, y0, x1, y1):
        """New local rect; the point that did not move stays at the same plan spot."""
        it = self.item
        w, h = self.wh()
        ax = 0.0 if abs(x0) < 1e-9 else w           # anchor: the side that stayed
        ay = 0.0 if abs(y0) < 1e-9 else h
        anchor_scene = it.mapToScene(QPointF(ax, ay))
        nw, nh = x1 - x0, y1 - y0
        self._set_wh(nw, nh)
        nax = 0.0 if ax == 0.0 else nw
        nay = 0.0 if ay == 0.0 else nh
        cur = it.mapToScene(QPointF(nax, nay))
        it.setPos(it.pos() + (anchor_scene - cur))


class WidthAdapter(_Adapter):
    """Hosted doors / windows: width along the wall."""
    family = 'width'

    def width(self):
        return float(self.item._host_width())

    def state(self):
        return self.item.host_state()

    def apply(self, st):
        self.item.restore_host_state(st)

    def _set_width(self, w):
        it = self.item
        if self.kind == 'door':
            it.prepareGeometryChange()
            it.door_width = float(w)
        else:
            ang = math.atan2(it.dy, it.dx)
            it.prepareGeometryChange()
            it.dx, it.dy = math.cos(ang) * w, math.sin(ang) * w
        if hasattr(it, 'apply_host_pose') and it.host_wall() is not None:
            it._host_pref = None
            it.apply_host_pose()
        it.update()

    def handles(self):
        w = self.width()
        return [QPointF(0, 0), QPointF(w, 0)] if self.kind == 'door' else [QPointF(0, 0), QPointF(self.item.dx, self.item.dy)]

    def resize(self, idx, local_pt, canvas=None, fine=False):
        w = self.width()
        if self.kind == 'door':
            along = local_pt.x()
        else:
            L = math.hypot(self.item.dx, self.item.dy) or 1.0
            along = (local_pt.x() * self.item.dx + local_pt.y() * self.item.dy) / L
        new = along if idx == 1 else w - along
        self.set_width(_clamp(_snap(new, canvas, fine), self.lo, self.hi))

    def set_width(self, w):
        before = self.state()
        try:
            self._set_width(w)
        except Exception:
            self.apply(before)


class LineAdapter(_Adapter):
    """Walls: drag an end along the wall (length).

    cq-walk9 (owner pt942u item 5): the corner stays joined. A wall joined at
    the dragged end at an angle moves with that end (its other joined walls
    and room edges follow, as in a 3D wall move); a collinear joined wall's end
    follows. state() / apply() cover every wall and room the drag can touch,
    so one undo puts the whole corner back.
    """
    family = 'line'

    def _scene_items(self):
        sc = self.item.scene()
        if sc is None:
            return [self.item], []
        walls, rooms = [], []
        for it in sc.items():
            t = getattr(it, 'item_type', None)
            if t == 'wall':
                walls.append(it)
            elif t == 'room':
                rooms.append(it)
        if self.item not in walls:
            walls.append(self.item)
        return walls, rooms

    def state(self):
        import edit3d
        walls, rooms = self._scene_items()
        return (tuple((w, edit3d.scene_line(w)) for w in walls),
                tuple((r, tuple(edit3d.room_rect(r))) for r in rooms))

    def apply(self, st):
        import edit3d
        if (isinstance(st, tuple) and len(st) == 4
                and all(isinstance(v, (int, float)) for v in st)):
            edit3d.set_scene_line(self.item, *st)           # an old single-line state
            return
        walls, rooms = st
        for w, ln in walls:
            edit3d.set_scene_line(w, *ln)
        for r, rect in rooms:
            edit3d.set_room_rect(r, *rect)

    def handles(self):
        ln = self.item.line()
        return [ln.p1(), ln.p2()]

    def resize(self, idx, local_pt, canvas=None, fine=False):
        import edit3d
        x1, y1, x2, y2 = edit3d.scene_line(self.item)
        L = math.hypot(x2 - x1, y2 - y1) or 1.0
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        sp = self.item.mapToScene(local_pt)
        if idx == 1:
            new = _clamp(_snap((sp.x() - x1) * ux + (sp.y() - y1) * uy, canvas, fine), self.lo, self.hi)
            old_end, new_end = (x2, y2), (x1 + ux * new, y1 + uy * new)
            new_line = (x1, y1, new_end[0], new_end[1])
        else:
            new = _clamp(_snap((x2 - sp.x()) * ux + (y2 - sp.y()) * uy, canvas, fine), self.lo, self.hi)
            old_end, new_end = (x1, y1), (x2 - ux * new, y2 - uy * new)
            new_line = (new_end[0], new_end[1], x2, y2)
        mx, my = new_end[0] - old_end[0], new_end[1] - old_end[1]
        walls, _rooms = self._scene_items()
        story = getattr(self.item, 'story', 1)
        joined_cross, joined_line = [], []
        for w in walls:
            if w is self.item or getattr(w, 'story', 1) != story:
                continue
            p, q = edit3d.wall_endpoints(w)
            if not (edit3d._near(p, old_end) or edit3d._near(q, old_end)):
                continue
            wx, wy = q[0] - p[0], q[1] - p[1]
            wl = math.hypot(wx, wy) or 1.0
            if abs((wx * uy - wy * ux) / wl) < 0.05:
                joined_line.append(w)
            else:
                joined_cross.append(w)
        if joined_cross and math.hypot(mx, my) >= edit3d.MOVE_EPS_IN:
            moves = edit3d.connected_wall_moves(joined_cross[0], mx, my, walls)
            edit3d.apply_wall_lines(moves)
        edit3d.set_scene_line(self.item, *new_line)
        for w in joined_line:
            p, q = edit3d.wall_endpoints(w)
            if edit3d._near(p, old_end):
                edit3d.set_scene_line(w, new_end[0], new_end[1], q[0], q[1])
            else:
                edit3d.set_scene_line(w, p[0], p[1], new_end[0], new_end[1])


def _clamp(v, lo, hi):
    return min(max(float(v), lo), hi)


def adapter_for(item):
    """The resize adapter for a placed item, or None (none needed / own handles already)."""
    if item is None:
        return None
    t = getattr(item, 'item_type', None)
    if hasattr(item, '_handle_points') or t == 'line':
        return None                              # posts, joist fills, dimensions, lines: own handles
    if getattr(item, '_locked', False):
        return None
    if t in ('room', 'roof', 'fixture', 'shape'):
        return RectAdapter(item, t)
    if t in ('door', 'window'):
        return WidthAdapter(item, t)
    if t == 'wall':
        return LineAdapter(item, t)
    if t in ('deck', 'stairs', 'slab') and hasattr(item, 'rect'):
        return RectAdapter(item, 'room')
    return None


class CanvasHandles:
    """2D: handles on the single selected item, painted in the view's foreground; the canvas
    forwards mouse press / move / release here first (no extra scene item, so saving and the 3D
    item walks never see it)."""

    def __init__(self, canvas):
        self.canvas = canvas
        self.drag = None

    def _target(self):
        try:
            sel = self.canvas.scene().selectedItems()
        except RuntimeError:
            return None
        if len(sel) != 1:
            return None
        return adapter_for(sel[0])

    def _radius_scene(self):
        m11 = max(0.01, self.canvas.transform().m11())
        return 6.0 / m11

    def handle_scene_points(self, a=None):
        a = a or self._target()
        if a is None:
            return []
        return [a.item.mapToScene(p) for p in a.handles()]

    def paint(self, painter):
        a = self._target()
        if a is None:
            return
        r = self._radius_scene()
        painter.save()
        pen = QPen(QColor('#1f6fd1'), 1.2)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(QBrush(QColor('#ffffff')))
        for p in self.handle_scene_points(a):
            painter.drawRect(QRectF(p.x() - r, p.y() - r, 2 * r, 2 * r))
        painter.restore()

    def hit(self, scene_pt):
        a = self._target()
        if a is None:
            return None, -1
        r = self._radius_scene() * 1.6
        for i, p in enumerate(self.handle_scene_points(a)):
            if abs(p.x() - scene_pt.x()) <= r and abs(p.y() - scene_pt.y()) <= r:
                return a, i
        return None, -1

    def press(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        sp = self.canvas.mapToScene(event.position().toPoint())
        a, i = self.hit(sp)
        if a is None:
            return False
        self.drag = (a, i, a.state())
        event.accept()
        return True

    def move(self, event):
        if not self.drag:
            return False
        a, i, _old = self.drag
        sp = self.canvas.mapToScene(event.position().toPoint())
        fine = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        try:
            a.resize(i, a.item.mapFromScene(sp), self.canvas, fine)
        except Exception:
            _crash_log.note_swallowed('resize_handles.CanvasHandles.move')
        self.canvas.viewport().update()
        event.accept()
        return True

    def release(self, event):
        if not self.drag:
            return False
        a, _i, old = self.drag
        self.drag = None
        new = a.state()
        if new != old:
            self.canvas._undo_stack.push(ResizeCmd(a, old, new))
        self.canvas.viewport().update()
        event.accept()
        return True


def resize_from_plan_delta(item, grab_plan, plan_now, canvas=None, fine=False):
    """3D: resize the picked item by moving the handle nearest the grab point to plan_now.
    Returns (adapter, handle index) or (None, -1)."""
    a = adapter_for(item)
    if a is None:
        return None, -1
    pts = [a.item.mapToScene(p) for p in a.handles()]
    best = min(range(len(pts)), key=lambda k: (pts[k].x() - grab_plan[0]) ** 2 + (pts[k].y() - grab_plan[1]) ** 2)
    a.resize(best, a.item.mapFromScene(QPointF(float(plan_now[0]), float(plan_now[1]))), canvas, fine)
    return a, best
