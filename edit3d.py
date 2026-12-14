"""3D drag-edit (P6): walls and hosted openings, shared with the 2D stack.

A 3D gesture ends in one QUndoCommand on canvas._undo_stack, using the
same _MoveCmd / _PropCmd classes as a 2D edit. The drawing is the only
model. No new saved fields. A click or a cancelled drag pushes nothing.
"""
from __future__ import annotations

import crash_log as _crash_log  # CQ-08: logged, not silent
import math

import qt_compat  # noqa: F401  PySide6 shims (CQ); load before any item code
from PySide6.QtCore import QPointF

JOIN_EPS_IN = 0.5
MOVE_EPS_IN = 0.01
MIN_WALL_IN = 12.0      # UX2-3 wall guard: no 3D drag / resize leaves a wall shorter than this


def snap_dist(dist, canvas, fine=False):
    """Snap a 1-D distance. Fine (Shift) is 1 in; snap off is 1/16 in."""
    if fine:
        step = 1.0
    elif getattr(canvas, '_snap_enabled', True):
        step = float(getattr(canvas, '_snap', 12) or 12)
    else:
        step = 1.0 / 16.0
    if step <= 0:
        step = 1.0 / 16.0
    return round(float(dist) / step) * step


def _is_top_level(item):
    """True if the scene item has no parent item.

    Uses topLevelItem(), not parentItem(): under PySide6 6.11 a raw
    parentItem() call that returns None hands the C++ item to Python, so
    the scene item is destroyed when the last Python reference drops.
    qt_compat (imported above) patches parentItem() too; this stays so the
    walk is safe even if edit3d is imported before qt_compat is installed.
    """
    return item.topLevelItem() is item


def scene_line(wall):
    return tuple(float(v) for v in wall.scene_line())


def set_scene_line(wall, x1, y1, x2, y2):
    p = wall.pos()
    wall.setLine(x1 - p.x(), y1 - p.y(), x2 - p.x(), y2 - p.y())


def wall_endpoints(wall):
    x1, y1, x2, y2 = scene_line(wall)
    return (x1, y1), (x2, y2)


def _near(a, b, eps=JOIN_EPS_IN):
    return math.hypot(a[0] - b[0], a[1] - b[1]) <= eps


def wall_normal(wall):
    x1, y1, x2, y2 = scene_line(wall)
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy) or 1.0
    return (-dy / length, dx / length)


def perpendicular_delta(wall, plan_dx, plan_dy, canvas, fine=False):
    """Project a plan delta onto the wall's normal and snap it."""
    nx, ny = wall_normal(wall)
    dist = float(plan_dx) * nx + float(plan_dy) * ny
    dist = snap_dist(dist, canvas, fine=fine)
    return nx * dist, ny * dist, dist


def connected_wall_moves(wall, mx, my, walls, eps=JOIN_EPS_IN):
    """Translate this wall; connected endpoints of other walls follow.

    Returns {wall: (old_line, new_line)} including the moved wall.
    """
    if abs(mx) + abs(my) < MOVE_EPS_IN:
        return {}
    old = scene_line(wall)
    p1, p2 = (old[0], old[1]), (old[2], old[3])
    n1, n2 = (p1[0] + mx, p1[1] + my), (p2[0] + mx, p2[1] + my)
    story = getattr(wall, 'story', 1)
    out = {wall: (old, (n1[0], n1[1], n2[0], n2[1]))}
    for other in walls:
        if other is wall:
            continue
        if getattr(other, 'story', 1) != story:
            continue
        o1, o2 = wall_endpoints(other)
        q1, q2 = o1, o2
        if _near(o1, p1, eps):
            q1 = n1
        elif _near(o1, p2, eps):
            q1 = n2
        if _near(o2, p1, eps):
            q2 = n1
        elif _near(o2, p2, eps):
            q2 = n2
        if q1 != o1 or q2 != o2:
            out[other] = (scene_line(other), (q1[0], q1[1], q2[0], q2[1]))
    out.update(room_edge_moves(wall, old, mx, my, eps))
    return out


def _is_room(item):
    return getattr(item, 'item_type', None) == 'room'


def room_rect(room):
    """(x, y, w, h) of a room in scene inches."""
    p, r = room.pos(), room.rect()
    return (p.x() + r.x(), p.y() + r.y(), r.width(), r.height())


def set_room_rect(room, x, y, w, h):
    room.setPos(x, y)
    room.setRect(0.0, 0.0, max(1.0, w), max(1.0, h))


def room_edge_moves(wall, old_line, mx, my, eps=JOIN_EPS_IN):
    """UX1 (owner: 'dragged the structure longer and the front wall disappeared'): a room whose
    edge lies on the moved wall follows it, so the floor, the room's roof footprint and the takeoff
    areas match the new walls instead of staying at the old size.  Axis-aligned rooms only.
    Returns {room: (old_rect, new_rect)}."""
    sc = wall.scene() if hasattr(wall, 'scene') else None
    if sc is None:
        return {}
    x1, y1, x2, y2 = old_line
    tol = max(eps, 0.5 * float(getattr(wall, 'thickness', 0) or 0), 4.0)
    story = getattr(wall, 'story', 1)
    out = {}
    for it in sc.items():
        if not _is_room(it) or not _is_top_level(it) or getattr(it, 'story', 1) != story:
            continue
        rx, ry, rw, rh = room_rect(it)
        nx0, ny0, nx1, ny1 = rx, ry, rx + rw, ry + rh
        if abs(x1 - x2) < 1e-6 and abs(mx) > MOVE_EPS_IN:          # vertical wall: x edge
            lo, hi = min(y1, y2), max(y1, y2)
            if ry + rh < lo - tol or ry > hi + tol:
                continue
            if abs(rx - x1) <= tol:
                nx0 = rx + mx
            elif abs(rx + rw - x1) <= tol:
                nx1 = rx + rw + mx
        elif abs(y1 - y2) < 1e-6 and abs(my) > MOVE_EPS_IN:        # horizontal wall: y edge
            lo, hi = min(x1, x2), max(x1, x2)
            if rx + rw < lo - tol or rx > hi + tol:
                continue
            if abs(ry - y1) <= tol:
                ny0 = ry + my
            elif abs(ry + rh - y1) <= tol:
                ny1 = ry + rh + my
        new = (min(nx0, nx1), min(ny0, ny1), abs(nx1 - nx0), abs(ny1 - ny0))
        if new != (rx, ry, rw, rh) and new[2] >= 12.0 and new[3] >= 12.0:
            out[it] = ((rx, ry, rw, rh), new)
    return out


def rooms_follow_moved_walls(moved):
    """BUG-6f760a3-1: a plain 2D drag of a wall (the canvas moves the items itself and pushes one
    _MoveCmd) must carry the rooms whose edge lies on it, like the 3D wall move and the structure resize
    do.  moved is the canvas list [(item, old_pos, new_pos)] after the drag has been applied.
    Rooms that were dragged themselves (a rubber-band selection) are left alone; a room that has
    edges on several dragged walls follows all of them.  Returns {room: (old_rect, new_rect)}."""
    moved_ids = {id(it) for it, _o, _n in moved}
    acc = {}
    for it, old, new in moved:
        if getattr(it, 'item_type', None) != 'wall' or not hasattr(it, 'line'):
            continue
        dx, dy = new.x() - old.x(), new.y() - old.y()
        x1, y1, x2, y2 = scene_line(it)
        old_line = (x1 - dx, y1 - dy, x2 - dx, y2 - dy)
        for room, (orect, nrect) in room_edge_moves(it, old_line, dx, dy).items():
            if id(room) in moved_ids:
                continue
            cur = acc.setdefault(room, [orect, list(_rect_edges(orect))])
            o_e, n_e = _rect_edges(orect), _rect_edges(nrect)
            for k in range(4):
                if abs(n_e[k] - o_e[k]) > 1e-9:
                    cur[1][k] = n_e[k]
    out = {}
    for room, (orect, e) in acc.items():
        new = (min(e[0], e[2]), min(e[1], e[3]), abs(e[2] - e[0]), abs(e[3] - e[1]))
        if new != orect and new[2] >= 12.0 and new[3] >= 12.0:
            out[room] = (orect, new)
    return out


def _rect_edges(r):
    x, y, w, h = r
    return (x, y, x + w, y + h)


def _line_len(line):
    return math.hypot(line[2] - line[0], line[3] - line[1])


def guard_delta(wall, mx, my, walls, min_len=MIN_WALL_IN):
    """UX2-3 wall guard: scale a wall move back so no wall it drags (the wall itself and every
    connected wall) ends shorter than min_len or flips through zero; walls and their ids are never
    removed.  Returns the (mx, my) to use (possibly (0, 0))."""
    def ok(t):
        mv = connected_wall_moves(wall, mx * t, my * t, walls)
        for w, (old, new) in mv.items():
            if _is_room(w):
                continue
            ln_new = _line_len(new)
            if ln_new < min(min_len, _line_len(old)) - 1e-6:
                return False
            ox, oy = old[2] - old[0], old[3] - old[1]
            nx, ny = new[2] - new[0], new[3] - new[1]
            if ox * nx + oy * ny <= 0.0:          # flipped through zero length
                return False
        return True
    if abs(mx) + abs(my) < MOVE_EPS_IN or ok(1.0):
        return mx, my
    lo, hi = 0.0, 1.0
    for _ in range(30):
        mid = (lo + hi) / 2.0
        if ok(mid):
            lo = mid
        else:
            hi = mid
    return mx * lo, my * lo


def apply_wall_lines(moves):
    for wall, (_old, new) in moves.items():
        if _is_room(wall):
            set_room_rect(wall, *new)
        else:
            set_scene_line(wall, *new)


def revert_wall_lines(moves):
    for wall, (old, _new) in moves.items():
        if _is_room(wall):
            set_room_rect(wall, *old)
        else:
            set_scene_line(wall, *old)


def hosted_on_walls(walls):
    """Doors / windows hosted on (or remembering) any of these walls."""
    walls = list(walls)
    if not walls:
        return []
    sc = walls[0].scene()
    if sc is None:
        return []
    ids = {getattr(w, 'item_id', None) for w in walls}
    ids.discard(None)
    out = []
    for it in sc.items():
        if not hasattr(it, 'host_state') or not hasattr(it, 'apply_host_pose'):
            continue
        if not _is_top_level(it):
            continue
        last = getattr(it, '_host_last', None)
        if getattr(it, 'wall_id', None) in ids or (last and last[0] in ids):
            out.append(it)
    return out


def scene_opening_states(scene):
    """host_state() of every top-level door / window in the scene."""
    if scene is None:
        return []
    return [it.host_state() for it in scene.items()
            if hasattr(it, 'host_state') and hasattr(it, 'apply_host_pose')
            and _is_top_level(it)]


def _restore_hosted(states):
    for st in states:
        st[0].restore_host_state(st)


def refresh_open_3d(canvas):
    """Re-pose the open 3D model after a 3D edit's undo / redo.

    The 2D undo stack (Ctrl+Z in the plan, Edit menu) does not know about
    the 3D window, so a wall move's command refreshes it itself.
    """
    try:
        win = canvas.window()
    except Exception:
        _crash_log.note_swallowed('edit3d.refresh_open_3d')
        return
    refresh = getattr(win, '_refresh_3d_from_plan', None)
    if refresh is None:
        return
    try:
        refresh(throttle=False)
    except Exception:
        _crash_log.note_swallowed('edit3d.refresh_open_3d')
        pass


def commit_wall_move(canvas, wall, plan_dx, plan_dy, walls, fine=False):
    """Apply a perpendicular wall move and push one _PropCmd, or None.

    Undo puts every hosted door and window on the moved walls back to its
    exact press state (offset, scene pos, rotation, clamp memory), and
    redo to its exact moved state, then refreshes an open 3D window so its
    openings follow the walls.
    """
    from canvas import _PropCmd
    mx, my, _dist = perpendicular_delta(wall, plan_dx, plan_dy, canvas, fine=fine)
    mx, my = guard_delta(wall, mx, my, walls)
    moves = connected_wall_moves(wall, mx, my, walls)
    if not moves:
        return None
    hosted = hosted_on_walls([w for w in moves if not _is_room(w)])
    before = [op.host_state() for op in hosted]
    apply_wall_lines(moves)
    after = [op.host_state() for op in hosted]

    # _PropCmd skips the first redo (push), so _a runs only on a real redo.
    def _a(m=dict(moves), hs=after):
        apply_wall_lines(m)
        _restore_hosted(hs)
        refresh_open_3d(canvas)

    def _r(m=dict(moves), hs=before):
        revert_wall_lines(m)
        _restore_hosted(hs)
        refresh_open_3d(canvas)

    cmd = _PropCmd('Move wall', _a, _r)
    canvas._undo_stack.push(cmd)
    return cmd


def preview_wall_move(wall, plan_dx, plan_dy, walls, canvas, fine=False, previous=None):
    """Temporarily apply a wall move for a live preview. Returns the moves dict."""
    if previous:
        revert_wall_lines(previous)
    mx, my, _d = perpendicular_delta(wall, plan_dx, plan_dy, canvas, fine=fine)
    mx, my = guard_delta(wall, mx, my, walls)
    moves = connected_wall_moves(wall, mx, my, walls)
    if moves:
        apply_wall_lines(moves)
    return moves


def opening_slide_offset(opening, wall, plan_x, plan_y):
    from wall_hosting import offset_from_origin, clamp_offset
    geom = wall.host_geom()
    width = opening._host_width()
    raw = offset_from_origin(geom, plan_x, plan_y, width,
                             bool(getattr(opening, '_host_flip', False)))
    return clamp_offset(geom, width, raw)


def try_slide_opening(opening, wall, new_offset):
    """Return the clamped offset, or raise wall_hosting.OpeningError."""
    from wall_hosting import slide_opening, OpeningError
    others = [op._host_obj() for op in wall.hosted_openings() if op is not opening]
    moved = slide_opening(opening._host_obj(), wall.host_geom(),
                          float(new_offset), others)
    return float(moved.offset_in)


def commit_opening_slide(canvas, opening, new_offset):
    """Apply a host-offset slide and push _PropCmd, or None if unchanged/invalid."""
    from canvas import _PropCmd
    from wall_hosting import OpeningError
    wall = opening.host_wall()
    if wall is None:
        return None
    before = opening.host_state()
    old = float(opening.offset_in)
    try:
        off = try_slide_opening(opening, wall, new_offset)
    except OpeningError:
        opening.restore_host_state(before)
        return None
    if abs(off - old) < MOVE_EPS_IN:
        opening.restore_host_state(before)
        return None

    def _a(it=opening, o=off):
        it.offset_in = o
        it._host_pref = None
        it.apply_host_pose()

    def _r(it=opening, hs=before):
        it.restore_host_state(hs)

    _a()
    cmd = _PropCmd('Slide opening', _a, _r)
    canvas._undo_stack.push(cmd)
    return cmd


def preview_opening_slide(opening, wall, plan_x, plan_y, before):
    """Live preview of a slide. Returns True if the offset is valid."""
    from wall_hosting import OpeningError
    opening.restore_host_state(before)
    try:
        off = try_slide_opening(opening, wall, opening_slide_offset(
            opening, wall, plan_x, plan_y))
    except OpeningError:
        return False
    opening.offset_in = off
    opening._host_pref = None
    opening.apply_host_pose()
    return True


def from_quick(p):
    import quick_frame as _qf
    return _qf.from_quick(p)


def plan_point_on_z(view, sx, sy, z):
    """Intersect the camera ray at widget (sx, sy) with the plane Z = z.

    Returns (x, y) in plan inches, or None.
    """
    import numpy as np
    try:
        from scene3d import camera_params
    except ImportError:  # pragma: no cover - older trees
        from viewer3d_quick import camera_params
    ray_at = getattr(view, 'ray_at', None)
    if callable(ray_at):
        # DennGL: the renderer's own ray (Quick Y-up frame, as camera_params).
        r = ray_at(sx, sy)
        if r is None:
            return None
        origin = np.asarray(from_quick(r[0]), float)
        direction = np.asarray(from_quick(r[1]), float)
        dn = float(np.linalg.norm(direction)) or 1.0
        return _ray_hit_z(origin, direction / dn, z)
    q = getattr(view, '_quick', None) or view
    w, h = max(1, int(q.width())), max(1, int(q.height()))
    cam = getattr(view, '_cam', None)
    if cam is None:
        return None
    cp = camera_params(cam, w, h)
    # cq-walk9: build the ray in the (right-handed) world frame, then map it back;
    # a cross product in the left-handed plan frame points screen-left.
    eye = np.asarray(cp['eye'], float)
    fw = np.asarray(cp['target'], float) - eye
    fw = fw / (float(np.linalg.norm(fw)) or 1.0)
    rt = np.cross(fw, np.asarray(cp['up'], float))
    rt = rt / (float(np.linalg.norm(rt)) or 1.0)
    uu = np.cross(rt, fw)
    if cp.get('ortho'):
        # Ortho: a ray parallel to fw through the pixel.
        px = (sx - w / 2.0) / max(1e-6, float(cp.get('mag', 1.0)))
        py = (h / 2.0 - sy) / max(1e-6, float(cp.get('mag', 1.0)))
        origin = eye + rt * px + uu * py
        direction = fw
    else:
        ph = (h / 2.0) / math.tan(math.radians(max(1.0, float(cp['fov']))) / 2.0)
        direction = fw * ph + rt * (sx - w / 2.0) + uu * (h / 2.0 - sy)
        direction = direction / (float(np.linalg.norm(direction)) or 1.0)
        origin = eye
    origin = np.asarray(from_quick(origin), float)
    direction = np.asarray(from_quick(direction), float)
    return _ray_hit_z(origin, direction, z)


def screen_point(view, x, y, z):
    """UX2-1: plan point (x, y, z inches) -> widget (sx, sy), or None behind the camera.  The exact
    inverse of plan_point_on_z / DennGL ray_at (same camera_params basis)."""
    import numpy as np
    try:
        from scene3d import camera_params
    except ImportError:  # pragma: no cover
        from viewer3d_quick import camera_params
    cam = getattr(view, '_cam', None)
    if cam is None:
        return None
    wh = getattr(view, '_wh', None)
    if callable(wh):
        w, h = wh()
    else:
        q = getattr(view, '_quick', None) or view
        w, h = max(1, int(q.width())), max(1, int(q.height()))
    cp = camera_params(cam, w, h)
    eye = np.asarray(cp['eye'], float)
    fw = np.asarray(cp['target'], float) - eye
    fw /= (np.linalg.norm(fw) or 1.0)
    rt = np.cross(fw, np.asarray(cp['up'], float))
    rt /= (np.linalg.norm(rt) or 1.0)
    uu = np.cross(rt, fw)
    import quick_frame as _qf
    v = np.array(_qf.to_quick((x, y, z))) - eye          # plan -> world (quick_frame)
    if cp.get('ortho'):
        mag = max(1e-6, float(cp.get('mag', 1.0)))
        return (w / 2.0 + mag * float(v @ rt), h / 2.0 - mag * float(v @ uu))
    d = float(v @ fw)
    if d <= 1e-3:
        return None
    ph = (h / 2.0) / math.tan(math.radians(max(1.0, float(cp['fov']))) / 2.0)
    return (w / 2.0 + ph * float(v @ rt) / d, h / 2.0 - ph * float(v @ uu) / d)


def ghost_boxes_for_wall_moves(moves, z0=0.0, z1=96.0):
    """Plan boxes [(x1, y1, x2, y2, z0, z1)] of the walls a drag moves (rooms skipped)."""
    out = []
    for w, (_old, new) in (moves or {}).items():
        if _is_room(w):
            continue
        out.append((new[0], new[1], new[2], new[3], z0, z1))
    return out


def ghost_box_for_opening(opening, wall, z0=0.0, z1=80.0):
    """Plan box of a hosted opening at its current (preview) offset."""
    try:
        x1, y1, x2, y2 = scene_line(wall)
        L = math.hypot(x2 - x1, y2 - y1) or 1.0
        ux, uy = (x2 - x1) / L, (y2 - y1) / L
        off = float(getattr(opening, 'offset_in', 0.0) or 0.0)
        wd = float(opening._host_width())
        return (x1 + ux * off, y1 + uy * off, x1 + ux * (off + wd), y1 + uy * (off + wd), z0, z1)
    except Exception:
        _crash_log.note_swallowed('edit3d.ghost_box_for_opening')
        return None


class DragGhost:
    """UX2-1: cheap 3D drag preview, an outline of only the dragged piece painted over the view
    (a transparent child widget; no scene rebuild, no GPU upload)."""

    def __init__(self, view):
        from PySide6.QtWidgets import QWidget
        from PySide6.QtCore import Qt
        host = getattr(view, '_canvas', None) or view
        self.view = view
        self.boxes = []
        outer = self

        class _W(QWidget):
            def paintEvent(self, _e):
                outer._paint(self)

        self.w = _W(host)
        self.w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.w.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.w.hide()

    def segments(self):
        """Screen segments [((x, y), (x, y))] of every ghost box's 12 edges."""
        segs = []
        for (x1, y1, x2, y2, z0, z1) in self.boxes:
            nx, ny = -(y2 - y1), (x2 - x1)
            L = math.hypot(nx, ny) or 1.0
            t = 3.0
            nx, ny = nx / L * t, ny / L * t
            base = [(x1 - nx, y1 - ny), (x2 - nx, y2 - ny), (x2 + nx, y2 + ny), (x1 + nx, y1 + ny)]
            lo = [screen_point(self.view, px, py, z0) for px, py in base]
            hi = [screen_point(self.view, px, py, z1) for px, py in base]
            for ring in (lo, hi):
                for i in range(4):
                    a, b = ring[i], ring[(i + 1) % 4]
                    if a is not None and b is not None:
                        segs.append((a, b))
            for a, b in zip(lo, hi):
                if a is not None and b is not None:
                    segs.append((a, b))
        return segs

    def _paint(self, w):
        from PySide6.QtGui import QPainter, QPen, QColor
        from PySide6.QtCore import QPointF
        p = QPainter(w)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(QPen(QColor(255, 170, 0, 230), 2.0))
            for a, b in self.segments():
                p.drawLine(QPointF(*a), QPointF(*b))
        finally:
            p.end()

    def show(self, boxes):
        self.boxes = [b for b in boxes if b is not None]
        host = self.w.parentWidget()
        if host is not None:
            self.w.setGeometry(0, 0, host.width(), host.height())
        self.w.show()
        self.w.raise_()
        self.w.update()

    def hide(self):
        self.boxes = []
        self.w.hide()


MARKER_HIT_PX = 14.0
HANDLE_HIT_PX = 10.0        # a press this close to a drawn room handle grabs it


def structure_marker_points(host, z=48.0, story=1):
    """UX2 edge markers: [(axis, plan (x, y, z))] at the middle of the structure's far length edge (x1)
    and far width edge (y1).  Dragging one resizes the structure through resize_structure."""
    ext = structure_extent(host._canvas, story)
    if ext is None:
        return []
    x0, y0, x1, y1 = ext
    return [('x', (x1, (y0 + y1) / 2.0, z)), ('y', ((x0 + x1) / 2.0, y1, z))]


def selected_room_handle_hits(host, view):
    """[(room, handle index, (screen x, y), (plan x, y))] for the handles of the selected room(s) that
    are in front of the camera (Edit in 3D on).  A room resizes only after it is selected."""
    if host is None or not edit_enabled(host):
        return []
    import resize_handles
    out = []
    for it in host._canvas.scene().selectedItems():
        if _is_room(it):
            a = resize_handles.adapter_for(it)
            if a is None:
                continue
            for i, hp in enumerate(a.handles()):
                sp = it.mapToScene(hp)
                p = screen_point(view, sp.x(), sp.y(), 0.0)
                if p is not None:
                    out.append((it, i, p, (sp.x(), sp.y())))
    return out


class EdgeMarkers:
    """Visible edge-handle markers on the structure while Edit in 3D is on: a transparent overlay (no
    GPU work) repainted only when the camera, the plan or the selection changed (150 ms poll)."""

    def __init__(self, view, ctl):
        from PySide6.QtWidgets import QWidget
        from PySide6.QtCore import Qt, QTimer
        host = getattr(view, '_canvas', None) or view
        self.view, self.ctl = view, ctl
        self._sig = None
        outer = self

        class _W(QWidget):
            def paintEvent(self, _e):
                outer._paint(self)

        self.w = _W(host)
        self.w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.w.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.w.hide()
        self.timer = QTimer(self.w)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self._tick)

    def screen_markers(self):
        """[(axis, (sx, sy))] for the markers that are in front of the camera."""
        return self.ctl.marker_screen_points()

    def selected_handle_hits(self):
        return selected_room_handle_hits(self.ctl.host, self.view)

    def selected_handles(self):
        """Screen points of the handles of the selected room (resizes after it is selected)."""
        return [h[2] for h in self.selected_handle_hits()]

    def _signature(self):
        host = self.ctl.host
        cam = getattr(self.view, '_cam', None) or {}
        cs = tuple(sorted((k, round(float(v), 3)) for k, v in cam.items()
                          if isinstance(v, (int, float))))
        try:
            cs += tuple(round(float(x), 2) for x in np_flat(cam.get('center')))
        except Exception:
            __import__('crash_log').note_swallowed('edit3d.EdgeMarkers._signature')
        idx = host._canvas._undo_stack.index() if host is not None else -1
        sel = tuple(id(i) for i in host._canvas.scene().selectedItems()) if host is not None else ()
        return (cs, idx, sel, bool(host is not None and edit_enabled(host)), self.w.size().width())

    def _tick(self):
        try:
            host = self.ctl.host
            if host is None or not edit_enabled(host):
                self.hide()
                return
            sig = self._signature()
            if sig != self._sig:
                self._sig = sig
                self.w.update()
        except RuntimeError:
            self.timer.stop()

    def sync(self):
        host = self.ctl.host
        if host is not None and edit_enabled(host):
            parent = self.w.parentWidget()
            if parent is not None:
                self.w.setGeometry(0, 0, parent.width(), parent.height())
            self.w.show()
            self.w.raise_()
            self.w.update()
            self.timer.start()
        else:
            self.hide()

    def hide(self):
        self.timer.stop()
        self.w.hide()

    def _paint(self, w):
        from PySide6.QtGui import QPainter, QPen, QColor, QBrush
        from PySide6.QtCore import QPointF, QRectF
        p = QPainter(w)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            for sx, sy in self.selected_handles():
                p.setPen(QPen(QColor(255, 255, 255, 230), 1.0))
                p.setBrush(QBrush(QColor(40, 140, 255, 230)))
                p.drawRect(QRectF(sx - 4, sy - 4, 8, 8))
            for axis, (sx, sy) in self.screen_markers():
                p.setPen(QPen(QColor(255, 255, 255, 240), 1.5))
                p.setBrush(QBrush(QColor(255, 150, 0, 240)))
                p.drawEllipse(QPointF(sx, sy), 8.0, 8.0)
                p.setPen(QPen(QColor(30, 30, 30, 255), 1.5))
                p.drawText(QRectF(sx - 8, sy - 8, 16, 16), 0x84, 'L' if axis == 'x' else 'W')
        finally:
            p.end()


def np_flat(v):
    import numpy as np
    return np.asarray(v, float).ravel().tolist() if v is not None else []


def structure_marker_ghost(host, axis, new_len_in, z1):
    """Outline boxes of the structure's footprint with one far edge moved (marker drag preview)."""
    x0, y0, x1, y1 = structure_extent(host._canvas)
    if axis == 'x':
        x1 = x0 + new_len_in
    else:
        y1 = y0 + new_len_in
    ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [(ring[i][0], ring[i][1], ring[(i + 1) % 4][0], ring[(i + 1) % 4][1], 0.0, z1)
            for i in range(4)]


def _ray_hit_z(origin, direction, z):
    """origin + t * direction with z-component = z, t > 0 -> (x, y) or None."""
    dz = float(direction[2])
    if abs(dz) < 1e-9:
        return None
    t = (float(z) - float(origin[2])) / dz
    if t <= 0:
        return None
    hit = origin + t * direction
    return (float(hit[0]), float(hit[1]))


def edit_enabled(host):
    """Edit in 3D switch (session only, default OFF, never saved in a drawing)."""
    return bool(getattr(host, '_edit3d_on', False))


def edit_kinds(host):
    """What a 3D drag may move: 'wall' and/or 'opening' (right-click menu choice)."""
    k = getattr(host, '_edit3d_kinds', None)
    return set(k) if k is not None else {'wall', 'opening', 'resize'}


def editable_kind(item):
    """'wall' or 'opening' if this item can be 3D-dragged in v1, else None."""
    if item is None:
        return None
    name = type(item).__name__
    if name == 'WallItem':
        return 'wall'
    if name in ('DoorItem', 'WindowItem') and getattr(item, 'wall_id', None):
        return 'opening'
    import resize_handles
    if resize_handles.adapter_for(item) is not None:
        return 'resize'                    # UX2-2: rooms / decks, roofs, fixtures, furniture, plants
    return None


def ghost_boxes_for_adapter(a, z0=0.0, z1=36.0):
    """Outline boxes of an item's current plan footprint (resize preview)."""
    try:
        pts = [a.item.mapToScene(p) for p in a.handles()]
    except Exception:
        __import__('crash_log').note_swallowed('edit3d.ghost_boxes_for_adapter')
        return []
    if a.family == 'rect':
        ring = [pts[0], pts[2], pts[4], pts[6]]
        return [(ring[i].x(), ring[i].y(), ring[(i + 1) % 4].x(), ring[(i + 1) % 4].y(), z0, z1)
                for i in range(4)]
    return [(pts[0].x(), pts[0].y(), pts[-1].x(), pts[-1].y(), z0, z1)]


class Drag3DController:
    """Left-press on a wall or opening, then drag, edits; else the view orbits.

    Preview mutates the 2D items. A command is pushed only on release when
    the snapped delta is at least MOVE_EPS_IN. Esc restores the press state
    and does not tuck the 3D window.
    """

    def __init__(self, view):
        self.view = view
        self.host = None
        self._st = None

    def bind_host(self, host):
        self.host = host
        self.view._edit_host = host

    def is_editing(self):
        return bool(self._st and self._st.get('editing'))

    def markers(self):
        m = getattr(self, '_markers', None)
        if m is None:
            try:
                m = self._markers = EdgeMarkers(self.view, self)
            except Exception:
                __import__('crash_log').note_swallowed('edit3d.Drag3DController.markers')
                return None
        return m

    def sync_markers(self):
        """Show / hide the edge markers to match Edit in 3D (called when the switch changes)."""
        m = self.markers()
        if m is not None:
            m.sync()

    def marker_screen_points(self):
        """[(axis, (sx, sy))] of the structure edge markers in front of the camera (Edit in 3D on)."""
        if self.host is None or not edit_enabled(self.host) or 'resize' not in edit_kinds(self.host):
            return []
        out = []
        for axis, (x, y, z) in structure_marker_points(self.host, self._wall_h() / 2.0):
            p = screen_point(self.view, x, y, z)
            if p is not None:
                out.append((axis, p))
        return out

    def room_handle_at(self, x, y):
        """BUG-6f760a3-2: (room, handle index, plan point) of a selected room's drawn handle within
        HANDLE_HIT_PX of widget point (x, y), else None.  The handles sit on the floor at the room's
        edge, where a 3D pick returns the wall / foundation / ground, not the room."""
        if self.host is None or not edit_enabled(self.host) or 'resize' not in edit_kinds(self.host):
            return None
        best = None
        for room, idx, (sx, sy), plan in selected_room_handle_hits(self.host, self.view):
            d = math.hypot(sx - x, sy - y)
            if d <= HANDLE_HIT_PX and (best is None or d < best[0]):
                best = (d, room, idx, plan)
        return best[1:] if best else None

    def marker_at(self, x, y):
        """The structure edge marker within MARKER_HIT_PX of widget point (x, y), else None."""
        best = None
        for axis, (sx, sy) in self.marker_screen_points():
            d = math.hypot(sx - x, sy - y)
            if d <= MARKER_HIT_PX and (best is None or d < best[0]):
                best = (d, axis)
        return best[1] if best else None

    def on_press(self, e):
        self._st = None
        if self.host is None:
            return False
        from PySide6.QtCore import Qt
        if e.button() != Qt.MouseButton.LeftButton:
            return False
        if getattr(self.view, '_walk', False):
            return False
        if not edit_enabled(self.host):
            return False                  # Edit in 3D is OFF: no gesture can ever edit
        pos = e.position()
        pick = getattr(self.view, 'pick_at', None)
        if pick is None:
            return False
        hh = self.room_handle_at(pos.x(), pos.y())
        if hh is not None:
            # A drag that starts on a drawn handle of the selected room resizes that room (one
            # ResizeCmd, outline ghost); start_plan is the handle itself so the nearest-handle pick
            # in resize_from_plan_delta is exactly this one.
            import resize_handles
            room, _idx, hplan = hh
            self._st = {'item': room, 'kind': 'resize', 'press': (float(pos.x()), float(pos.y())),
                        'z': 0.0, 'editing': False, 'preview': None, 'before': None,
                        'rstate': resize_handles.adapter_for(room).state(), 'hosted_press': None,
                        'start_plan': (float(hplan[0]), float(hplan[1])), 'fine': False}
            return True
        axis = self.marker_at(pos.x(), pos.y()) if 'resize' in edit_kinds(self.host) else None
        if axis is not None:
            ext = structure_extent(self.host._canvas)
            if ext is not None:
                self._st = {'item': None, 'kind': 'structure', 'axis': axis,
                            'press': (float(pos.x()), float(pos.y())),
                            'z': self._wall_h() / 2.0, 'editing': False, 'preview': None,
                            'before': None, 'rstate': None, 'hosted_press': None,
                            'start_plan': plan_point_on_z(self.view, float(pos.x()), float(pos.y()),
                                                          self._wall_h() / 2.0),
                            'fine': False,
                            'len0': (ext[2] - ext[0]) if axis == 'x' else (ext[3] - ext[1])}
                return True
        res = pick(pos.x(), pos.y(), emit=False)
        item = self.host._3d_item_for_pick(res)
        kind = editable_kind(item)
        if kind == 'resize' and _is_room(item) and not item.isSelected():
            # A plain drag on the floor orbits; the room is selected by a click and only then resizes
            self._st = {'item': item, 'kind': 'room_select', 'press': (float(pos.x()), float(pos.y())),
                        'editing': False}
            return False
        # UX2-2: Ctrl-drag resizes a wall (length) or an opening (width) instead of moving it
        try:
            ctrl = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        except Exception:
            __import__('crash_log').note_swallowed('edit3d.Drag3DController.on_press')
            ctrl = False
        if ctrl and kind in ('wall', 'opening'):
            import resize_handles
            if resize_handles.adapter_for(item) is not None:
                kind = 'resize'
        if kind is None or kind not in edit_kinds(self.host):
            return False
        z = 48.0
        if res and res.get('pos') is not None:
            try:
                z = float(res['pos'][2])
            except (TypeError, ValueError, IndexError):
                z = 48.0
        self._st = {
            'item': item,
            'kind': kind,
            'press': (float(pos.x()), float(pos.y())),
            'z': z,
            'editing': False,
            'preview': None,
            'before': item.host_state() if kind == 'opening' else None,
            'rstate': (__import__('resize_handles').adapter_for(item).state()
                       if kind == 'resize' else None),
            # A wall preview re-seats openings on the moved and the
            # connected walls (setLine -> sync_hosted_openings). Keep their
            # press poses so commit / Esc can put them back exactly.
            'hosted_press': (scene_opening_states(item.scene())
                             if kind == 'wall' else None),
            'start_plan': None,
            'fine': False,
        }
        return True

    def _plan(self, e, st):
        pos = e.position()
        return plan_point_on_z(self.view, float(pos.x()), float(pos.y()), st['z'])

    def _walls(self):
        from items import WallItem
        sc = self.host._canvas.scene()
        return [it for it in sc.items() if isinstance(it, WallItem)]

    def _fine(self, e):
        from PySide6.QtCore import Qt
        return bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier) or bool(
            getattr(self.host, '_edit3d_fine', False))

    def on_move(self, e):
        st = self._st
        if not st:
            return False
        if st.get('kind') == 'room_select':
            return False                          # the view orbits
        pos = e.position()
        moved = math.hypot(pos.x() - st['press'][0], pos.y() - st['press'][1])
        if not st['editing']:
            if moved < 4.0:
                return True
            plan0 = self._plan(e, st)
            if plan0 is None:
                # Cannot start an edit without a plan hit; let orbit take over.
                self._st = None
                return False
            st['editing'] = True
            if st.get('start_plan') is None:
                st['start_plan'] = plan0           # a marker press already fixed its own start
            st['fine'] = self._fine(e)
            if st['kind'] == 'opening':
                st['before'] = st['item'].host_state()
        st['fine'] = self._fine(e)
        self._preview(e, st)
        return True

    def _ghost(self):
        g = getattr(self, '_ghost_w', None)
        if g is None:
            try:
                g = self._ghost_w = DragGhost(self.view)
            except Exception:
                _crash_log.note_swallowed('edit3d.Drag3DController._ghost')
                return None
        return g

    def _wall_h(self):
        try:
            return float(self.host._est_ceil_ht.value()) * 12.0
        except Exception:
            __import__('crash_log').note_swallowed('edit3d.Drag3DController._wall_h')
            return 96.0

    def _hide_ghost(self):
        g = getattr(self, '_ghost_w', None)
        if g is not None:
            try:
                g.hide()
            except RuntimeError:
                pass

    def _structure_len(self, e, st):
        plan = self._plan(e, st)
        if plan is None or st.get('start_plan') is None:
            return None
        i = 0 if st['axis'] == 'x' else 1
        d = snap_dist(plan[i] - st['start_plan'][i], self.host._canvas, st['fine'])
        return max(24.0, st['len0'] + d)

    def _preview(self, e, st):
        plan = self._plan(e, st)
        if plan is None or st.get('start_plan') is None:
            return
        canvas = self.host._canvas
        if st['kind'] == 'structure':
            n = self._structure_len(e, st)
            st['ghost_n'] = st.get('ghost_n', 0) + 1
            g = self._ghost()
            if g is not None and n is not None:
                g.show(structure_marker_ghost(self.host, st['axis'], n, self._wall_h()))
            return
        if st['kind'] == 'resize':
            import resize_handles
            a = resize_handles.adapter_for(st['item'])
            a.apply(st['rstate'])
            resize_handles.resize_from_plan_delta(st['item'], st['start_plan'], plan, canvas, st['fine'])
            st['ghost_n'] = st.get('ghost_n', 0) + 1
            g = self._ghost()
            if g is not None:
                g.show(ghost_boxes_for_adapter(a))
            return
        if st['kind'] == 'wall':
            dx = plan[0] - st['start_plan'][0]
            dy = plan[1] - st['start_plan'][1]
            st['preview'] = preview_wall_move(
                st['item'], dx, dy, self._walls(), canvas,
                fine=st['fine'], previous=st.get('preview'))
            boxes = ghost_boxes_for_wall_moves({st['item']: st['preview'][st['item']]}
                                               if st['preview'] and st['item'] in st['preview'] else {},
                                               0.0, self._wall_h())
        else:
            wall = st['item'].host_wall()
            if wall is None:
                return
            preview_opening_slide(st['item'], wall, plan[0], plan[1], st['before'])
            boxes = [ghost_box_for_opening(st['item'], wall)]
        # UX2-1: the 2D plan updates live (cheap); 3D shows only an outline of the dragged piece.
        # No 3D rebuild per drag tick: release writes the plan, Save / Refresh 3D rebuilds.
        st['ghost_n'] = st.get('ghost_n', 0) + 1
        g = self._ghost()
        if g is not None:
            g.show(boxes)

    def on_release(self, e):
        st, self._st = self._st, None
        self._hide_ghost()
        if st and st.get('kind') == 'room_select':
            pos = e.position()
            if math.hypot(pos.x() - st['press'][0], pos.y() - st['press'][1]) < 4.0:
                sc = st['item'].scene()
                if sc is not None:
                    sc.clearSelection()
                    st['item'].setSelected(True)       # click selects; the next drag resizes it
            return False
        if not st or not st.get('editing'):
            return False
        self._commit(e, st)
        return True

    def _commit(self, e, st):
        canvas = self.host._canvas
        if st['kind'] == 'structure':
            n = self._structure_len(e, st)
            if n is not None:
                resize_structure(canvas, new_length=n if st['axis'] == 'x' else None,
                                 new_width=n if st['axis'] == 'y' else None)
            return
        if st['kind'] == 'resize':
            import resize_handles
            a = resize_handles.adapter_for(st['item'])
            a.apply(st['rstate'])
            plan = self._plan(e, st) or st.get('start_plan')
            resize_handles.resize_from_plan_delta(st['item'], st['start_plan'], plan, canvas,
                                                  self._fine(e) or st['fine'])
            new = a.state()
            if new != st['rstate']:
                canvas._undo_stack.push(resize_handles.ResizeCmd(a, st['rstate'], new))
            refresh = getattr(self.host, '_refresh_3d_from_plan', None)
            if refresh is not None:
                refresh(throttle=False)
            return
        # Revert the preview, then push one command that re-applies it
        # (so _PropCmd's first redo is a no-op on already-applied state...
        # no: we revert first, then commit applies and pushes).
        if st['kind'] == 'wall':
            if st.get('preview'):
                revert_wall_lines(st['preview'])
                st['preview'] = None
            # Back to the exact press state (openings included) so the
            # command's undo snapshot is the stored poses, not re-seated ones.
            _restore_hosted(st.get('hosted_press') or ())
            plan = self._plan(e, st) or st.get('start_plan')
            start = st.get('start_plan')
            if plan is not None and start is not None:
                commit_wall_move(
                    canvas, st['item'],
                    plan[0] - start[0], plan[1] - start[1],
                    self._walls(), fine=self._fine(e) or st['fine'])
        else:
            st['item'].restore_host_state(st['before'])
            plan = self._plan(e, st)
            wall = st['item'].host_wall()
            if plan is not None and wall is not None:
                off = opening_slide_offset(st['item'], wall, plan[0], plan[1])
                commit_opening_slide(canvas, st['item'], off)
        refresh = getattr(self.host, '_refresh_3d_from_plan', None)
        if refresh is not None:
            refresh(throttle=False)

    def cancel(self):
        """Esc during a drag: restore press state, no command. True if eaten."""
        st, self._st = self._st, None
        self._hide_ghost()
        if not st:
            return False
        if st.get('editing'):
            if st['kind'] == 'wall' and st.get('preview'):
                revert_wall_lines(st['preview'])
                _restore_hosted(st.get('hosted_press') or ())
            elif st['kind'] == 'opening' and st.get('before') is not None:
                st['item'].restore_host_state(st['before'])
            elif st['kind'] == 'resize' and st.get('rstate') is not None:
                __import__('resize_handles').adapter_for(st['item']).apply(st['rstate'])
            refresh = getattr(self.host, '_refresh_3d_from_plan', None)
            if refresh is not None:
                refresh(throttle=False)
        # Eat Esc whenever a drag is armed, even before the 4 px deadzone,
        # so a pending edit does not tuck the 3D window.
        return True


# -- UX1: whole-structure resize (length / width), the 3D edit "Structure" controls --------------

def structure_walls(canvas, story=1):
    from items import WallItem
    sc = canvas.scene()
    return [it for it in sc.items() if isinstance(it, WallItem) and getattr(it, 'story', 1) == story]


def structure_extent(canvas, story=1):
    """(x0, y0, x1, y1) of the drawn walls on one storey, or None."""
    ws = structure_walls(canvas, story)
    if not ws:
        return None
    xs = [v for w in ws for v in scene_line(w)[0::2]]
    ys = [v for w in ws for v in scene_line(w)[1::2]]
    return (min(xs), min(ys), max(xs), max(ys))


def resize_structure(canvas, new_length=None, new_width=None, story=1, eps=1.0):
    """Stretch the drawn structure to a new overall length (plan x) and / or width (plan y): every
    wall on the far edge moves out (or in) together, connected walls and rooms follow, hosted openings
    stay on their walls.  One undo command per axis.  Returns the commands pushed."""
    ext = structure_extent(canvas, story)
    if ext is None:
        return []
    cmds = []
    for axis, want in (('x', new_length), ('y', new_width)):
        if want is None:
            continue
        x0, y0, x1, y1 = structure_extent(canvas, story)
        cur = (x1 - x0) if axis == 'x' else (y1 - y0)
        d = float(want) - cur
        if abs(d) < MOVE_EPS_IN or float(want) < 24.0:
            continue                       # wall guard: never collapse the structure
        edge = x1 if axis == 'x' else y1
        walls = structure_walls(canvas, story)
        far = []
        for w in walls:
            a, b, c, e = scene_line(w)
            if axis == 'x' and abs(a - c) < eps and abs(a - edge) < eps:
                far.append(w)
            if axis == 'y' and abs(b - e) < eps and abs(b - edge) < eps:
                far.append(w)
        if not far:
            continue
        canvas._undo_stack.beginMacro('Resize structure')
        try:
            for w in far:
                mx, my = (d, 0.0) if axis == 'x' else (0.0, d)
                nx, ny = wall_normal(w)
                # commit_wall_move projects on the wall normal and snaps: pass the exact delta with
                # fine snapping so a typed size lands to the inch.
                c = commit_wall_move(canvas, w, mx, my, structure_walls(canvas, story), fine=True)
                if c is not None:
                    cmds.append(c)
        finally:
            canvas._undo_stack.endMacro()
    return cmds


def set_wall_height(host, height_ft):
    """UX2-3 taller / lower: the structure's wall height (ft) on the estimator's own control (the
    plan's source for 3D wall height), as one undo step.  Pole barns use the column height."""
    from canvas import _PropCmd
    spin = None
    try:
        from mainwindow import _PROJECT_TYPE_KEY
        bkey = _PROJECT_TYPE_KEY.get(host._est_bldg_type.currentText(), 'building')
    except Exception:
        __import__('crash_log').note_swallowed('edit3d.set_wall_height')
        bkey = 'building'
    spin = getattr(host, '_est_pb_col_ht' if bkey == 'pole_barn' else '_est_ceil_ht', None)
    if spin is None:
        return None
    lo, hi = float(spin.minimum()), float(spin.maximum())
    new = min(max(float(height_ft), lo), hi)
    old = float(spin.value())
    if abs(new - old) < 1e-6:
        return None

    def _a(v=new):
        spin.setValue(v)

    def _r(v=old):
        spin.setValue(v)
    _a()
    cmd = _PropCmd('Wall height', _a, _r)
    host._canvas._undo_stack.push(cmd)
    return cmd


def _rooms_extent(canvas, story=1):
    """(x0, y0, x1, y1) of the house rooms on one storey, or None. A drawing of rooms
    only has no walls to measure, so the dimensions panel reads the rooms instead."""
    from items import RoomItem, parse_story
    xs0, ys0, xs1, ys1 = [], [], [], []
    for it in canvas.scene().items():
        if not isinstance(it, RoomItem) or getattr(it, 'kind', None) not in (None, '', 'Room'):
            continue
        if parse_story(getattr(it, 'story', 1), 1) != story:
            continue
        r = it.mapRectToScene(it.rect())
        xs0.append(r.left()); ys0.append(r.top()); xs1.append(r.right()); ys1.append(r.bottom())
    if not xs0:
        return None
    return (min(xs0), min(ys0), max(xs1), max(ys1))


def structure_dims_ft(host, story=1):
    """(length, width, wall height) in ft of the drawn structure, or None."""
    ext = structure_extent(host._canvas, story)
    if ext is None:
        ext = _rooms_extent(host._canvas, story)      # rooms-only drawing: show its real size
    if ext is None:
        return None
    try:
        from mainwindow import _PROJECT_TYPE_KEY
        bkey = _PROJECT_TYPE_KEY.get(host._est_bldg_type.currentText(), 'building')
        spin = host._est_pb_col_ht if bkey == 'pole_barn' else host._est_ceil_ht
        h = float(spin.value())
    except Exception:
        __import__('crash_log').note_swallowed('edit3d.structure_dims_ft')
        h = 8.0
    return ((ext[2] - ext[0]) / 12.0, (ext[3] - ext[1]) / 12.0, h)


def apply_structure_dims(host, length_ft=None, width_ft=None, height_ft=None, story=1):
    """Typed dimensions panel: one undo step per changed value."""
    cmds = []
    cur = structure_dims_ft(host, story)
    if cur is None:
        return cmds
    if length_ft is not None and abs(length_ft - cur[0]) > 1e-3:
        cmds += resize_structure(host._canvas, new_length=float(length_ft) * 12.0, story=story)
    if width_ft is not None and abs(width_ft - cur[1]) > 1e-3:
        cmds += resize_structure(host._canvas, new_width=float(width_ft) * 12.0, story=story)
    if height_ft is not None and abs(height_ft - cur[2]) > 1e-3:
        c = set_wall_height(host, height_ft)
        if c is not None:
            cmds.append(c)
    return cmds
