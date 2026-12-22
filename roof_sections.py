"""Modular Roof Sections tool: presets, 2D snapping, 2D plan graphics,
3D Furnished geometry for all 8 architectural roof section shapes,
multi-section joint closure, and 3D framing members.

Kept in its own module so items.py, canvas.py, mainwindow.py, and viewer3d.py
stay clean and maintainable.
"""
from __future__ import annotations

import math
from typing import Iterable, Optional

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen, QPolygonF

# ── 8 Preset Roof Section Shapes ──────────────────────────────────────────────

ROOF_SECTION_PRESETS: tuple[dict, ...] = (
    {
        'key': 'gable',
        'label': 'Gable',
        'short': 'Gable',
        'default_pitch': 6.0,
        'tooltip': 'Gable roof section with center ridge (press R to flip E-W / N-S).',
    },
    {
        'key': 'hip',
        'label': 'Hip',
        'short': 'Hip',
        'default_pitch': 6.0,
        'tooltip': 'Hip roof section with center ridge and 4 hip slopes.',
    },
    {
        'key': 'shed',
        'label': 'Shed',
        'short': 'Shed',
        'default_pitch': 4.0,
        'tooltip': 'Single-slope shed roof section (press R to rotate slope 4 ways).',
    },
    {
        'key': 'valley_triangle',
        'label': 'Valley Triangle',
        'short': 'Valley \u25b3',
        'default_pitch': 6.0,
        'tooltip': 'Triangular valley/tie-in fill section for wing intersections (press R to rotate 4 ways).',
    },
    {
        'key': 'gambrel',
        'label': 'Gambrel',
        'short': 'Gambrel',
        'default_pitch': 6.0,
        'tooltip': 'Barn-style dual-slope gambrel gable section (press R to flip ridge).',
    },
    {
        'key': 'mansard',
        'label': 'Mansard',
        'short': 'Mansard',
        'default_pitch': 6.0,
        'tooltip': 'Dual-slope 4-sided mansard hip roof section.',
    },
    {
        'key': 'dutch_gable',
        'label': 'Dutch Gable',
        'short': 'Dutch Gable',
        'default_pitch': 6.0,
        'tooltip': 'Hipped lower perimeter with an upper gablet (press R to flip ridge).',
    },
    {
        'key': 'flat',
        'label': 'Flat',
        'short': 'Flat',
        'default_pitch': 0.5,
        'tooltip': 'Flat / low-slope roof section with perimeter parapet/fascia.',
    },
)

ROOF_SECTION_KEYS: tuple[str, ...] = tuple(p['key'] for p in ROOF_SECTION_PRESETS)
_PRESET_MAP: dict[str, dict] = {p['key']: p for p in ROOF_SECTION_PRESETS}


def preset_by_key(key: str) -> dict:
    return _PRESET_MAP.get(str(key or '').strip().lower(), ROOF_SECTION_PRESETS[0])


def section_display_name(style: str) -> str:
    k = str(style or '').strip().lower()
    if k in _PRESET_MAP:
        return _PRESET_MAP[k]['label']
    return k.replace('_', ' ').title() if k else 'Gable'


# ── Optional 2D Roof Section Snapping ─────────────────────────────────────────

DEFAULT_ROOF_SNAP_TOL_IN = 9.0


def collect_snap_targets(scene, exclude=None) -> tuple[list[float], list[float]]:
    """Collect candidate X and Y snap coordinates from rooms, walls, neighboring
    roof sections (edges + ridges), and the overall building bounding box."""
    xs: list[float] = []
    ys: list[float] = []
    if scene is None:
        return xs, ys

    bx0 = by0 = None
    bx1 = by1 = None

    for it in scene.items():
        if it is exclude:
            continue
        t = getattr(it, 'item_type', None)
        if t == 'room':
            p = it.pos()
            r = it.rect()
            x0, y0 = p.x() + r.left(), p.y() + r.top()
            x1, y1 = p.x() + r.right(), p.y() + r.bottom()
            xs.extend((x0, x1))
            ys.extend((y0, y1))
            bx0 = x0 if bx0 is None else min(bx0, x0)
            by0 = y0 if by0 is None else min(by0, y0)
            bx1 = x1 if bx1 is None else max(bx1, x1)
            by1 = y1 if by1 is None else max(by1, y1)
        elif t == 'wall':
            ln = it.line()
            p = it.pos()
            x0, y0 = p.x() + ln.x1(), p.y() + ln.y1()
            x1, y1 = p.x() + ln.x2(), p.y() + ln.y2()
            xs.extend((x0, x1))
            ys.extend((y0, y1))
        elif t == 'roof':
            p = it.pos()
            r = it.rect()
            x0, y0 = p.x() + r.left(), p.y() + r.top()
            x1, y1 = p.x() + r.right(), p.y() + r.bottom()
            xs.extend((x0, x1, (x0 + x1) * 0.5))
            ys.extend((y0, y1, (y0 + y1) * 0.5))

    if bx0 is not None:
        xs.extend((bx0, bx1, (bx0 + bx1) * 0.5))
        ys.extend((by0, by1, (by0 + by1) * 0.5))

    return xs, ys


def _snap_1d(val: float, targets: Iterable[float], tol: float) -> tuple[float, bool]:
    best_v = val
    best_d = tol + 1e-6
    snapped = False
    for t in targets:
        d = abs(val - t)
        if d <= best_d:
            best_d = d
            best_v = t
            snapped = True
    return best_v, snapped


def snap_roof_point(pt: QPointF, scene, exclude=None,
                    tol_in: float = DEFAULT_ROOF_SNAP_TOL_IN,
                    grid_step: Optional[float] = None) -> QPointF:
    """Snap a single 2D point to nearby walls, room edges, and neighboring roof
    edges/ridges. Falls back to grid_step only when provided and no structural
    snap target is within tol_in."""
    xs, ys = collect_snap_targets(scene, exclude=exclude)
    sx, hit_x = _snap_1d(pt.x(), xs, tol_in)
    sy, hit_y = _snap_1d(pt.y(), ys, tol_in)
    if not hit_x and grid_step and grid_step > 0:
        sx = round(pt.x() / grid_step) * grid_step
    if not hit_y and grid_step and grid_step > 0:
        sy = round(pt.y() / grid_step) * grid_step
    return QPointF(sx, sy)


def snap_roof_rect(x0: float, y0: float, x1: float, y1: float, scene,
                   exclude=None, tol_in: float = DEFAULT_ROOF_SNAP_TOL_IN,
                   grid_step: Optional[float] = None) -> tuple[float, float, float, float]:
    """Snap all four edges of a roof rectangle (plus ridge centerline) to nearby
    walls, room edges, and neighboring roof edges/ridges."""
    xs, ys = collect_snap_targets(scene, exclude=exclude)
    nx0, hx0 = _snap_1d(x0, xs, tol_in)
    nx1, hx1 = _snap_1d(x1, xs, tol_in)
    ny0, hy0 = _snap_1d(y0, ys, tol_in)
    ny1, hy1 = _snap_1d(y1, ys, tol_in)
    if grid_step and grid_step > 0:
        if not hx0:
            nx0 = round(x0 / grid_step) * grid_step
        if not hx1:
            nx1 = round(x1 / grid_step) * grid_step
        if not hy0:
            ny0 = round(y0 / grid_step) * grid_step
        if not hy1:
            ny1 = round(y1 / grid_step) * grid_step
    return nx0, ny0, nx1, ny1


# ── 2D Architectural Roof-Plan Graphics ───────────────────────────────────────

def valley_triangle_polygon(r: QRectF, slope_dir: int = 0) -> QPolygonF:
    """Right triangle inside rect r for a Valley Triangle roof section.
    slope_dir (0..3) picks which corner holds the 90-degree apex:
      0 = NW (top-left), 1 = NE (top-right), 2 = SE (bottom-right), 3 = SW (bottom-left).
    """
    x0, y0, x1, y1 = r.left(), r.top(), r.right(), r.bottom()
    d = int(slope_dir or 0) % 4
    if d == 0:
        return QPolygonF([QPointF(x0, y0), QPointF(x1, y0), QPointF(x0, y1)])
    if d == 1:
        return QPolygonF([QPointF(x1, y0), QPointF(x1, y1), QPointF(x0, y0)])
    if d == 2:
        return QPolygonF([QPointF(x1, y1), QPointF(x0, y1), QPointF(x1, y0)])
    return QPolygonF([QPointF(x0, y1), QPointF(x0, y0), QPointF(x1, y1)])


def _draw_slope_arrow(painter, p_from: QPointF, p_to: QPointF, head_len: float = 8.0):
    dx = p_to.x() - p_from.x()
    dy = p_to.y() - p_from.y()
    L = math.hypot(dx, dy)
    if L < 4.0:
        return
    ux, uy = dx / L, dy / L
    hl = min(head_len, L * 0.42)
    px, py = -uy, ux
    painter.drawLine(QLineF(p_from, p_to))
    h1 = QPointF(p_to.x() - ux * hl + px * hl * 0.48,
                 p_to.y() - uy * hl + py * hl * 0.48)
    h2 = QPointF(p_to.x() - ux * hl - px * hl * 0.48,
                 p_to.y() - uy * hl - py * hl * 0.48)
    painter.drawLine(QLineF(p_to, h1))
    painter.drawLine(QLineF(p_to, h2))


def paint_roof_section_2d(item, painter, r: QRectF, print_mode: bool = False):
    """Draw architectural 2D roof-plan lines, arrows, and shape cues for all 8
    preset roof section types."""
    style = item.effective_style()
    if getattr(item, 'dormer', False):
        style = 'shed' if str(getattr(item, 'roof_style', '') or '') == 'shed' else 'gable'

    x0, y0, x1, y1 = r.left(), r.top(), r.right(), r.bottom()
    w, h = x1 - x0, y1 - y0
    if w < 2.0 or h < 2.0:
        return

    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
    sdir = int(getattr(item, 'slope_dir', 0) or 0) % 4
    along_x = (getattr(item, 'ridge', 'y') == 'x')

    painter.save()
    main_color = QColor('#5a3a14') if print_mode else QColor('#f0b050')
    arrow_color = QColor('#7a5020') if print_mode else QColor('#ffd27d')
    pen = QPen(main_color, 1.8)
    pen.setCosmetic(True)
    arrow_pen = QPen(arrow_color, 1.1)
    arrow_pen.setCosmetic(True)
    painter.setPen(pen)

    if style == 'gable':
        if along_x:
            painter.drawLine(QLineF(x0, cy, x1, cy))
            painter.setPen(arrow_pen)
            if h >= 18:
                _draw_slope_arrow(painter, QPointF(cx, cy - h * 0.12), QPointF(cx, y0 + h * 0.12))
                _draw_slope_arrow(painter, QPointF(cx, cy + h * 0.12), QPointF(cx, y1 - h * 0.12))
        else:
            painter.drawLine(QLineF(cx, y0, cx, y1))
            painter.setPen(arrow_pen)
            if w >= 18:
                _draw_slope_arrow(painter, QPointF(cx - w * 0.12, cy), QPointF(x0 + w * 0.12, cy))
                _draw_slope_arrow(painter, QPointF(cx + w * 0.12, cy), QPointF(x1 - w * 0.12, cy))

    elif style == 'hip':
        if w >= h:
            a = h * 0.5
            p0, p1 = QPointF(x0 + a, cy), QPointF(x1 - a, cy)
            near0 = (QPointF(x0, y0), QPointF(x0, y1))
            near1 = (QPointF(x1, y0), QPointF(x1, y1))
        else:
            a = w * 0.5
            p0, p1 = QPointF(cx, y0 + a), QPointF(cx, y1 - a)
            near0 = (QPointF(x0, y0), QPointF(x1, y0))
            near1 = (QPointF(x0, y1), QPointF(x1, y1))
        painter.drawLine(QLineF(p0, p1))
        for c in near0:
            painter.drawLine(QLineF(c, p0))
        for c in near1:
            painter.drawLine(QLineF(c, p1))

    elif style == 'shed':
        # 4-way slope direction:
        # 0 = slopes down to S (high wall N/top), 1 = down to W (high wall E/right),
        # 2 = down to N (high wall S/bottom),     3 = down to E (high wall W/left)
        hi_pen = QPen(main_color, 3.0)
        hi_pen.setCosmetic(True)
        painter.setPen(hi_pen)
        if sdir == 0:
            painter.drawLine(QLineF(x0, y0, x1, y0))
            a0, a1 = QPointF(cx, y0 + h * 0.2), QPointF(cx, y1 - h * 0.2)
        elif sdir == 1:
            painter.drawLine(QLineF(x1, y0, x1, y1))
            a0, a1 = QPointF(x1 - w * 0.2, cy), QPointF(x0 + w * 0.2, cy)
        elif sdir == 2:
            painter.drawLine(QLineF(x0, y1, x1, y1))
            a0, a1 = QPointF(cx, y1 - h * 0.2), QPointF(cx, y0 + h * 0.2)
        else:
            painter.drawLine(QLineF(x0, y0, x0, y1))
            a0, a1 = QPointF(x0 + w * 0.2, cy), QPointF(x1 - w * 0.2, cy)
        painter.setPen(arrow_pen)
        _draw_slope_arrow(painter, a0, a1)

    elif style == 'valley_triangle':
        poly = valley_triangle_polygon(r, sdir)
        painter.drawPolygon(poly)
        # Draw valley diagonal bold + arrow pointing from hypotenuse toward apex/eave
        p_apex, p_b, p_c = poly[0], poly[1], poly[2]
        vpen = QPen(main_color, 2.4)
        vpen.setCosmetic(True)
        painter.setPen(vpen)
        painter.drawLine(QLineF(p_b, p_c))
        mid = QPointF((p_b.x() + p_c.x()) * 0.5, (p_b.y() + p_c.y()) * 0.5)
        painter.setPen(arrow_pen)
        _draw_slope_arrow(
            painter,
            QPointF(mid.x() * 0.65 + p_apex.x() * 0.35, mid.y() * 0.65 + p_apex.y() * 0.35),
            QPointF(mid.x() * 0.25 + p_apex.x() * 0.75, mid.y() * 0.25 + p_apex.y() * 0.75),
        )

    elif style == 'gambrel':
        k = min(w, h) * 0.22
        if along_x:
            for yy in (y0 + k, cy, y1 - k):
                painter.drawLine(QLineF(x0, yy, x1, yy))
        else:
            for xx in (x0 + k, cx, x1 - k):
                painter.drawLine(QLineF(xx, y0, xx, y1))

    elif style == 'mansard':
        k = min(w, h) * 0.22
        painter.drawRect(QRectF(x0 + k, y0 + k, w - 2 * k, h - 2 * k))
        for a, b in ((QPointF(x0, y0), QPointF(x0 + k, y0 + k)),
                     (QPointF(x1, y0), QPointF(x1 - k, y0 + k)),
                     (QPointF(x0, y1), QPointF(x0 + k, y1 - k)),
                     (QPointF(x1, y1), QPointF(x1 - k, y1 - k))):
            painter.drawLine(QLineF(a, b))

    elif style == 'dutch_gable':
        # Lower hipped perimeter + upper gablet rectangle + upper ridge
        kx = w * 0.20
        ky = h * 0.20
        if along_x:
            # ridge along X, hipped on W & E ends
            g0, g1 = x0 + kx, x1 - kx
            painter.drawLine(QLineF(g0, cy, g1, cy))
            painter.drawLine(QLineF(g0, y0 + ky * 0.5, g0, y1 - ky * 0.5))
            painter.drawLine(QLineF(g1, y0 + ky * 0.5, g1, y1 - ky * 0.5))
            for c, g in ((QPointF(x0, y0), QPointF(g0, y0 + ky * 0.5)),
                         (QPointF(x0, y1), QPointF(g0, y1 - ky * 0.5)),
                         (QPointF(x1, y0), QPointF(g1, y0 + ky * 0.5)),
                         (QPointF(x1, y1), QPointF(g1, y1 - ky * 0.5))):
                painter.drawLine(QLineF(c, g))
        else:
            g0, g1 = y0 + ky, y1 - ky
            painter.drawLine(QLineF(cx, g0, cx, g1))
            painter.drawLine(QLineF(x0 + kx * 0.5, g0, x1 - kx * 0.5, g0))
            painter.drawLine(QLineF(x0 + kx * 0.5, g1, x1 - kx * 0.5, g1))
            for c, g in ((QPointF(x0, y0), QPointF(x0 + kx * 0.5, g0)),
                         (QPointF(x1, y0), QPointF(x1 - kx * 0.5, g0)),
                         (QPointF(x0, y1), QPointF(x0 + kx * 0.5, g1)),
                         (QPointF(x1, y1), QPointF(x1 - kx * 0.5, g1))):
                painter.drawLine(QLineF(c, g))

    elif style == 'flat':
        inset = min(w, h) * 0.08
        fpen = QPen(main_color, 1.2, Qt.PenStyle.DotLine)
        fpen.setCosmetic(True)
        painter.setPen(fpen)
        painter.drawRect(QRectF(x0 + inset, y0 + inset, w - 2 * inset, h - 2 * inset))
        painter.drawLine(QLineF(x0 + inset, y0 + inset, x1 - inset, y1 - inset))
        painter.drawLine(QLineF(x1 - inset, y0 + inset, x0 + inset, y1 - inset))

    painter.restore()


# ── 3D Face Helpers ───────────────────────────────────────────────────────────

def _add_face(faces: list[dict], pts, mat: str, lift: int, **extra):
    """Append a non-degenerate polygon face dict in DennCad's viewer3d format."""
    if len(pts) < 3:
        return
    f = {
        'v': [(float(p[0]), float(p[1]), float(p[2])) for p in pts],
        'm': mat,
        'lift': int(lift),
    }
    if extra:
        f.update(extra)
    faces.append(f)


def _add_beam(faces: list[dict], p0, p1, width_in: float = 1.5, depth_in: float = 7.25,
              mat: str = 'roof_frame', lift: int = 1):
    """Emit a 3D lumber beam box between p0 and p1 for 3D Framing mode."""
    x0, y0, z0 = float(p0[0]), float(p0[1]), float(p0[2])
    x1, y1, z1 = float(p1[0]), float(p1[1]), float(p1[2])
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    L = math.sqrt(dx * dx + dy * dy + dz * dz)
    if L < 1.0:
        return
    # Horizontal perpendicular for width
    hlen = math.hypot(dx, dy)
    if hlen > 1e-4:
        wx, wy = -dy / hlen * (width_in * 0.5), dx / hlen * (width_in * 0.5)
    else:
        wx, wy = width_in * 0.5, 0.0
    dz_d = depth_in

    a0 = (x0 - wx, y0 - wy, z0)
    b0 = (x0 + wx, y0 + wy, z0)
    c0 = (x0 + wx, y0 + wy, z0 - dz_d)
    d0 = (x0 - wx, y0 - wy, z0 - dz_d)

    a1 = (x1 - wx, y1 - wy, z1)
    b1 = (x1 + wx, y1 + wy, z1)
    c1 = (x1 + wx, y1 + wy, z1 - dz_d)
    d1 = (x1 - wx, y1 - wy, z1 - dz_d)

    _add_face(faces, [a0, b0, b1, a1], mat, lift, cat='framing')
    _add_face(faces, [d0, d1, c1, c0], mat, lift, cat='framing')
    _add_face(faces, [a0, a1, d1, d0], mat, lift, cat='framing')
    _add_face(faces, [b0, c0, c1, b1], mat, lift, cat='framing')
    _add_face(faces, [a0, d0, c0, b0], mat, lift, cat='framing')
    _add_face(faces, [a1, b1, c1, d1], mat, lift, cat='framing')


# ── 3D Furnished Builders for New/Extended Roof Section Shapes ────────────────

def build_shed_4way_faces(minx: float, miny: float, maxx: float, maxy: float,
                          plate_z: float, pitch: float, eave: float, lift: int,
                          slope_dir: int = 0,
                          eave_hi: float | None = None,
                          eave_side_lo: float | None = None,
                          eave_side_hi: float | None = None) -> list[dict]:
    """Single-slope shed roof rising in any of 4 directions:
      0 = low S (maxy), high N (miny)
      1 = low W (minx), high E (maxx)
      2 = low N (miny), high S (maxy)
      3 = low E (maxx), high W (minx)
    Includes roof plane, fascia, soffit, high wall, and both rake side triangles.
    When eave_hi=0.0 (high edge abuts an adjacent roof section), the roof stops
    flush at the high wall with no overhang poking into the host roof.
    """
    faces: list[dict] = []
    s = max(0.01, float(pitch)) / 12.0
    e = max(0.0, float(eave))
    eh = e if eave_hi is None else max(0.0, float(eave_hi))
    es_lo = e if eave_side_lo is None else max(0.0, float(eave_side_lo))
    es_hi = e if eave_side_hi is None else max(0.0, float(eave_side_hi))
    h = float(plate_z)
    d = int(slope_dir or 0) % 4
    fh = 7.5

    if d == 0:
        # Low at maxy (South), high at miny (North); side_lo = West (minx), side_hi = East (maxx)
        rise = (maxy - miny) * s
        ze, zh = h - e * s, h + rise
        zt = zh + eh * s
        y_lo, y_hi = maxy + e, miny - eh
        x_lo, x_hi = minx - es_lo, maxx + es_hi
        _add_face(faces, [(x_lo, y_lo, ze), (x_hi, y_lo, ze),
                          (x_hi, y_hi, zt), (x_lo, y_hi, zt)], 'roof', lift)
        _add_face(faces, [(x_lo, y_lo, ze - fh), (x_hi, y_lo, ze - fh),
                          (x_hi, y_lo, ze), (x_lo, y_lo, ze)], 'fascia', lift)
        if eh > 0.5:
            _add_face(faces, [(x_lo, y_hi, zt - fh), (x_hi, y_hi, zt - fh),
                              (x_hi, y_hi, zt), (x_lo, y_hi, zt)], 'fascia', lift, part='shed_high_fascia')
        _add_face(faces, [(x_lo, y_lo, ze - fh), (x_lo, y_hi, zt - fh),
                          (x_lo, y_hi, zt), (x_lo, y_lo, ze)], 'fascia', lift, part='rake_fascia')
        _add_face(faces, [(x_hi, y_lo, ze - fh), (x_hi, y_lo, ze),
                          (x_hi, y_hi, zt), (x_hi, y_hi, zt - fh)], 'fascia', lift, part='rake_fascia')
        if e > 0.5:
            _add_face(faces, [(x_lo, maxy, ze - fh), (x_hi, maxy, ze - fh),
                              (x_hi, y_lo, ze - fh), (x_lo, y_lo, ze - fh)],
                      'soffit', lift, part='eave_soffit')
        _add_face(faces, [(minx, miny, h), (maxx, miny, h), (maxx, miny, zh), (minx, miny, zh)],
                  'gable', lift)
        _add_face(faces, [(minx, maxy, h), (minx, miny, h), (minx, miny, zh)], 'gable', lift)
        _add_face(faces, [(maxx, maxy, h), (maxx, miny, zh), (maxx, miny, h)], 'gable', lift)

    elif d == 1:
        # Low at minx (West), high at maxx (East); side_lo = North (miny), side_hi = South (maxy)
        rise = (maxx - minx) * s
        ze, zh = h - e * s, h + rise
        zt = zh + eh * s
        x_lo, x_hi = minx - e, maxx + eh
        y_lo, y_hi = miny - es_lo, maxy + es_hi
        _add_face(faces, [(x_lo, y_lo, ze), (x_hi, y_lo, zt),
                          (x_hi, y_hi, zt), (x_lo, y_hi, ze)], 'roof', lift)
        _add_face(faces, [(x_lo, y_lo, ze - fh), (x_lo, y_hi, ze - fh),
                          (x_lo, y_hi, ze), (x_lo, y_lo, ze)], 'fascia', lift)
        if eh > 0.5:
            _add_face(faces, [(x_hi, y_lo, zt - fh), (x_hi, y_hi, zt - fh),
                              (x_hi, y_hi, zt), (x_hi, y_lo, zt)], 'fascia', lift, part='shed_high_fascia')
        _add_face(faces, [(x_lo, y_lo, ze - fh), (x_lo, y_lo, ze),
                          (x_hi, y_lo, zt), (x_hi, y_lo, zt - fh)], 'fascia', lift, part='rake_fascia')
        _add_face(faces, [(x_lo, y_hi, ze - fh), (x_hi, y_hi, zt - fh),
                          (x_hi, y_hi, zt), (x_lo, y_hi, ze)], 'fascia', lift, part='rake_fascia')
        if e > 0.5:
            _add_face(faces, [(x_lo, y_lo, ze - fh), (minx, y_lo, ze - fh),
                              (minx, y_hi, ze - fh), (x_lo, y_hi, ze - fh)],
                      'soffit', lift, part='eave_soffit')
        _add_face(faces, [(maxx, miny, h), (maxx, maxy, h), (maxx, maxy, zh), (maxx, miny, zh)],
                  'gable', lift)
        _add_face(faces, [(minx, miny, h), (maxx, miny, h), (maxx, miny, zh)], 'gable', lift)
        _add_face(faces, [(minx, maxy, h), (maxx, maxy, zh), (maxx, maxy, h)], 'gable', lift)

    elif d == 2:
        # Low at miny (North), high at maxy (South); side_lo = West (minx), side_hi = East (maxx)
        rise = (maxy - miny) * s
        ze, zh = h - e * s, h + rise
        zt = zh + eh * s
        y_lo, y_hi = miny - e, maxy + eh
        x_lo, x_hi = minx - es_lo, maxx + es_hi
        _add_face(faces, [(x_lo, y_lo, ze), (x_hi, y_lo, ze),
                          (x_hi, y_hi, zt), (x_lo, y_hi, zt)], 'roof', lift)
        _add_face(faces, [(x_lo, y_lo, ze - fh), (x_hi, y_lo, ze - fh),
                          (x_hi, y_lo, ze), (x_lo, y_lo, ze)], 'fascia', lift)
        if eh > 0.5:
            _add_face(faces, [(x_lo, y_hi, zt - fh), (x_hi, y_hi, zt - fh),
                              (x_hi, y_hi, zt), (x_lo, y_hi, zt)], 'fascia', lift, part='shed_high_fascia')
        _add_face(faces, [(x_lo, y_lo, ze - fh), (x_lo, y_lo, ze),
                          (x_lo, y_hi, zt), (x_lo, y_hi, zt - fh)], 'fascia', lift, part='rake_fascia')
        _add_face(faces, [(x_hi, y_lo, ze - fh), (x_hi, y_hi, zt - fh),
                          (x_hi, y_hi, zt), (x_hi, y_lo, ze)], 'fascia', lift, part='rake_fascia')
        if e > 0.5:
            _add_face(faces, [(x_lo, y_lo, ze - fh), (x_hi, y_lo, ze - fh),
                              (x_hi, miny, ze - fh), (x_lo, miny, ze - fh)],
                      'soffit', lift, part='eave_soffit')
        _add_face(faces, [(minx, maxy, h), (minx, maxy, zh), (maxx, maxy, zh), (maxx, maxy, h)],
                  'gable', lift)
        _add_face(faces, [(minx, miny, h), (minx, maxy, zh), (minx, maxy, h)], 'gable', lift)
        _add_face(faces, [(maxx, miny, h), (maxx, maxy, h), (maxx, maxy, zh)], 'gable', lift)

    else:
        # Low at maxx (East), high at minx (West); side_lo = North (miny), side_hi = South (maxy)
        rise = (maxx - minx) * s
        ze, zh = h - e * s, h + rise
        zt = zh + eh * s
        x_lo, x_hi = maxx + e, minx - eh
        y_lo, y_hi = miny - es_lo, maxy + es_hi
        _add_face(faces, [(x_lo, y_lo, ze), (x_hi, y_lo, zt),
                          (x_hi, y_hi, zt), (x_lo, y_hi, ze)], 'roof', lift)
        _add_face(faces, [(x_lo, y_lo, ze - fh), (x_lo, y_hi, ze - fh),
                          (x_lo, y_hi, ze), (x_lo, y_lo, ze)], 'fascia', lift)
        if eh > 0.5:
            _add_face(faces, [(x_hi, y_lo, zt - fh), (x_hi, y_hi, zt - fh),
                              (x_hi, y_hi, zt), (x_hi, y_lo, zt)], 'fascia', lift, part='shed_high_fascia')
        _add_face(faces, [(x_lo, y_lo, ze - fh), (x_hi, y_lo, zt - fh),
                          (x_hi, y_lo, zt), (x_lo, y_lo, ze)], 'fascia', lift, part='rake_fascia')
        _add_face(faces, [(x_lo, y_hi, ze - fh), (x_lo, y_hi, ze),
                          (x_hi, y_hi, zt), (x_hi, y_hi, zt - fh)], 'fascia', lift, part='rake_fascia')
        if e > 0.5:
            _add_face(faces, [(maxx, y_lo, ze - fh), (x_lo, y_lo, ze - fh),
                              (x_lo, y_hi, ze - fh), (maxx, y_hi, ze - fh)],
                      'soffit', lift, part='eave_soffit')
        _add_face(faces, [(minx, miny, h), (minx, miny, zh), (minx, maxy, zh), (minx, maxy, h)],
                  'gable', lift)
        _add_face(faces, [(maxx, miny, h), (minx, miny, zh), (minx, miny, h)], 'gable', lift)
        _add_face(faces, [(maxx, maxy, h), (minx, maxy, h), (minx, maxy, zh)], 'gable', lift)

    return faces

def build_valley_triangle_faces(minx: float, miny: float, maxx: float, maxy: float,
                                plate_z: float, pitch: float, eave: float, lift: int,
                                slope_dir: int = 0) -> list[dict]:
    """Triangular valley/tie-in roof fill section for L/T intersections.
    Right triangle with 90-deg eave apex at corner slope_dir (0=NW, 1=NE, 2=SE, 3=SW).
    Slopes up from the eave apex to the diagonal ridge/valley hypotenuse at height
    plate_z + perpendicular_run * pitch/12.
    """
    faces: list[dict] = []
    s = max(0.01, float(pitch)) / 12.0
    e = max(0.0, float(eave))
    h = float(plate_z)
    d = int(slope_dir or 0) % 4
    W = maxx - minx
    D = maxy - miny
    if W < 1.0 or D < 1.0:
        return faces

    # Perpendicular distance from right-angle apex to hypotenuse
    hyp = math.hypot(W, D)
    run = (W * D) / max(hyp, 1e-6)
    z_top = h + run * s
    ze = h - e * s
    fh = 7.5

    if d == 0:
        apex = (minx, miny)
        b, c = (maxx, miny), (minx, maxy)
        apex_e = (minx - e, miny - e)
    elif d == 1:
        apex = (maxx, miny)
        b, c = (maxx, maxy), (minx, miny)
        apex_e = (maxx + e, miny - e)
    elif d == 2:
        apex = (maxx, maxy)
        b, c = (minx, maxy), (maxx, miny)
        apex_e = (maxx + e, maxy + e)
    else:
        apex = (minx, maxy)
        b, c = (minx, miny), (maxx, maxy)
        apex_e = (minx - e, maxy + e)

    # Sloped triangular roof plane
    _add_face(faces, [(apex_e[0], apex_e[1], ze), (b[0], b[1], z_top), (c[0], c[1], z_top)],
              'roof', lift, part='valley_triangle')
    # Valley / diagonal cap along hypotenuse
    _add_face(faces, [(b[0], b[1], z_top + 1.0), (c[0], c[1], z_top + 1.0),
                      (c[0], c[1], z_top - 1.5), (b[0], b[1], z_top - 1.5)],
              'ridge', lift, part='valley_cap')
    # Fascia along both legs from apex_e to b and c
    _add_face(faces, [(apex_e[0], apex_e[1], ze - fh), (b[0], b[1], z_top - fh),
                      (b[0], b[1], z_top), (apex_e[0], apex_e[1], ze)], 'fascia', lift)
    _add_face(faces, [(apex_e[0], apex_e[1], ze - fh), (c[0], c[1], z_top - fh),
                      (c[0], c[1], z_top), (apex_e[0], apex_e[1], ze)], 'fascia', lift)
    # Cheek / closure walls along legs down to plate_z so there are no open gaps
    _add_face(faces, [(apex[0], apex[1], h), (b[0], b[1], h), (b[0], b[1], z_top)],
              'gable', lift, part='valley_cheek')
    _add_face(faces, [(apex[0], apex[1], h), (c[0], c[1], z_top), (c[0], c[1], h)],
              'gable', lift, part='valley_cheek')
    return faces


def build_dutch_gable_faces(minx: float, miny: float, maxx: float, maxy: float,
                            plate_z: float, pitch: float, eave: float, lift: int,
                            ridge: str = 'y') -> list[dict]:
    """Dutch Gable roof: lower hipped perimeter rising to a break height, topped by
    an upper recessed gablet with triangular siding gablet end walls and ridge cap."""
    faces: list[dict] = []
    s = max(0.01, float(pitch)) / 12.0
    e = max(0.0, float(eave))
    h = float(plate_z)
    W = maxx - minx
    D = maxy - miny
    if W < 2.0 or D < 2.0:
        return faces

    along_x = (ridge == 'x')
    x0, y0, x1, y1 = minx - e, miny - e, maxx + e, maxy + e
    ze = h - e * s
    fh = 7.5

    if along_x:
        # Ridge runs along X; hipped ends on West (x0) and East (x1)
        cy = (y0 + y1) * 0.5
        half_span = (y1 - y0) * 0.5
        z_peak = ze + half_span * s
        inset = min(W * 0.22, half_span * 0.55)
        gx0, gx1 = minx + inset, maxx - inset
        if gx1 <= gx0 + 2.0:
            gx0 = gx1 = (minx + maxx) * 0.5
        z_break = ze + (gx0 - x0) * s
        z_break = min(z_break, z_peak - 6.0) if z_peak > ze + 12.0 else (ze + z_peak) * 0.5
        # Width of gablet at z_break
        run_up = max(0.0, (z_peak - z_break) / s)
        gy0, gy1 = cy - run_up, cy + run_up

        # Two main sloped sides (North and South) from eave up to ridge
        _add_face(faces, [(x0, y0, ze), (x1, y0, ze), (gx1, gy0, z_break), (gx0, gy0, z_break)],
                  'roof', lift)
        _add_face(faces, [(gx0, gy0, z_break), (gx1, gy0, z_break), (gx1, cy, z_peak), (gx0, cy, z_peak)],
                  'roof', lift)
        _add_face(faces, [(x0, y1, ze), (x1, y1, ze), (gx1, gy1, z_break), (gx0, gy1, z_break)],
                  'roof', lift)
        _add_face(faces, [(gx0, gy1, z_break), (gx1, gy1, z_break), (gx1, cy, z_peak), (gx0, cy, z_peak)],
                  'roof', lift)

        # Two lower hip end skirts (West and East)
        _add_face(faces, [(x0, y0, ze), (x0, y1, ze), (gx0, gy1, z_break), (gx0, gy0, z_break)],
                  'roof', lift)
        _add_face(faces, [(x1, y0, ze), (x1, y1, ze), (gx1, gy1, z_break), (gx1, gy0, z_break)],
                  'roof', lift)

        # Two upper gablet triangular siding walls
        _add_face(faces, [(gx0, gy0, z_break), (gx0, gy1, z_break), (gx0, cy, z_peak)],
                  'gable', lift, part='dutch_gablet')
        _add_face(faces, [(gx1, gy0, z_break), (gx1, cy, z_peak), (gx1, gy1, z_break)],
                  'gable', lift, part='dutch_gablet')

        # Upper ridge cap
        _add_face(faces, [(gx0, cy - 2.0, z_peak + 1.0), (gx1, cy - 2.0, z_peak + 1.0),
                          (gx1, cy + 2.0, z_peak + 1.0), (gx0, cy + 2.0, z_peak + 1.0)],
                  'ridge', lift)
    else:
        # Ridge runs along Y; hipped ends on North (y0) and South (y1)
        cx = (x0 + x1) * 0.5
        half_span = (x1 - x0) * 0.5
        z_peak = ze + half_span * s
        inset = min(D * 0.22, half_span * 0.55)
        gy0, gy1 = miny + inset, maxy - inset
        if gy1 <= gy0 + 2.0:
            gy0 = gy1 = (miny + maxy) * 0.5
        z_break = ze + (gy0 - y0) * s
        z_break = min(z_break, z_peak - 6.0) if z_peak > ze + 12.0 else (ze + z_peak) * 0.5
        run_up = max(0.0, (z_peak - z_break) / s)
        gx0, gx1 = cx - run_up, cx + run_up

        # Two main sloped sides (West and East)
        _add_face(faces, [(x0, y0, ze), (x0, y1, ze), (gx0, gy1, z_break), (gx0, gy0, z_break)],
                  'roof', lift)
        _add_face(faces, [(gx0, gy0, z_break), (gx0, gy1, z_break), (cx, gy1, z_peak), (cx, gy0, z_peak)],
                  'roof', lift)
        _add_face(faces, [(x1, y0, ze), (x1, y1, ze), (gx1, gy1, z_break), (gx1, gy0, z_break)],
                  'roof', lift)
        _add_face(faces, [(gx1, gy0, z_break), (gx1, gy1, z_break), (cx, gy1, z_peak), (cx, gy0, z_peak)],
                  'roof', lift)

        # Two lower hip end skirts (North and South)
        _add_face(faces, [(x0, y0, ze), (x1, y0, ze), (gx1, gy0, z_break), (gx0, gy0, z_break)],
                  'roof', lift)
        _add_face(faces, [(x0, y1, ze), (x1, y1, ze), (gx1, gy1, z_break), (gx0, gy1, z_break)],
                  'roof', lift)

        # Two upper gablet triangular siding walls
        _add_face(faces, [(gx0, gy0, z_break), (gx1, gy0, z_break), (cx, gy0, z_peak)],
                  'gable', lift, part='dutch_gablet')
        _add_face(faces, [(gx0, gy1, z_break), (cx, gy1, z_peak), (gx1, gy1, z_break)],
                  'gable', lift, part='dutch_gablet')

        # Upper ridge cap
        _add_face(faces, [(cx - 2.0, gy0, z_peak + 1.0), (cx + 2.0, gy0, z_peak + 1.0),
                          (cx + 2.0, gy1, z_peak + 1.0), (cx - 2.0, gy1, z_peak + 1.0)],
                  'ridge', lift)

    # Perimeter fascia + soffit
    for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)),
                 ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        _add_face(faces, [(a[0], a[1], ze - fh), (b[0], b[1], ze - fh),
                          (b[0], b[1], ze), (a[0], a[1], ze)], 'fascia', lift)
    if e > 0.5:
        _add_face(faces, [(x0, y0, ze - fh), (x1, y0, ze - fh),
                          (x1, miny, ze - fh), (x0, miny, ze - fh)], 'soffit', lift, part='eave_soffit')
        _add_face(faces, [(x0, maxy, ze - fh), (x1, maxy, ze - fh),
                          (x1, y1, ze - fh), (x0, y1, ze - fh)], 'soffit', lift, part='eave_soffit')
        _add_face(faces, [(x0, miny, ze - fh), (minx, miny, ze - fh),
                          (minx, maxy, ze - fh), (x0, maxy, ze - fh)], 'soffit', lift, part='eave_soffit')
        _add_face(faces, [(maxx, miny, ze - fh), (x1, miny, ze - fh),
                          (x1, maxy, ze - fh), (maxx, maxy, ze - fh)], 'soffit', lift, part='eave_soffit')
    return faces


# ── Multi-Section Joint Closure (Step Walls & Valley Ties) ────────────────────

def _piece_box(d: dict, wall_h: float, roof_pitch: float, eave_default: float):
    try:
        x = float(d.get('x', 0))
        y = float(d.get('y', 0))
        w = float(d.get('w', 0))
        h = float(d.get('h', 0))
    except (TypeError, ValueError):
        return None
    if w < 1.0 or h < 1.0:
        return None
    story = int(d.get('_story', 1) or 1)
    plate = d.get('plate_in')
    plate_z = float(plate) if plate not in (None, '', 0, 0.0) else (0.0 if story == 0 else max(1, story) * float(wall_h))
    pitch = d.get('pitch', d.get('roof_pitch', roof_pitch))
    try:
        pitch = float(pitch)
    except (TypeError, ValueError):
        pitch = float(roof_pitch or 6.0)
    ov = d.get('overhang_in')
    eave = float(ov) if ov not in (None, '', 0, 0.0) else float(eave_default)
    return {
        'x0': x, 'y0': y, 'x1': x + w, 'y1': y + h,
        'plate': plate_z, 'pitch': pitch, 'eave': eave, 'story': story,
        'style': str(d.get('roof_style') or '').strip().lower() or 'gable',
        'ridge': 'x' if d.get('ridge') == 'x' else 'y',
        'slope_dir': int(d.get('slope_dir', 0) or 0) % 4,
    }


def close_roof_section_joints(faces: list[dict], pieces: list[dict],
                              wall_h: float, roof_pitch: float,
                              eave_default: float) -> list[dict]:
    """Close step walls and add valley flashing strips where adjacent manual roof
    sections meet at different heights, pitches, or L/T wing intersections."""
    if not pieces or len(pieces) < 2:
        return faces

    specs = [s for s in (_piece_box(d, wall_h, roof_pitch, eave_default) for d in pieces) if s]
    if len(specs) < 2:
        return faces

    out = list(faces)
    tol = 6.0

    for i in range(len(specs)):
        for j in range(i + 1, len(specs)):
            a, b = specs[i], specs[j]
            # Check vertical shared edge (a.x1 == b.x0 or b.x1 == a.x0) with Y overlap
            y_lo = max(a['y0'], b['y0'])
            y_hi = min(a['y1'], b['y1'])
            if y_hi - y_lo > 2.0:
                shared_x = None
                if abs(a['x1'] - b['x0']) <= tol:
                    shared_x = (a['x1'] + b['x0']) * 0.5
                elif abs(b['x1'] - a['x0']) <= tol:
                    shared_x = (b['x1'] + a['x0']) * 0.5
                if shared_x is not None:
                    z_lo = min(a['plate'], b['plate'])
                    z_hi = max(a['plate'], b['plate'])
                    lift = max(a['story'], b['story']) + 1
                    if z_hi - z_lo > 2.0:
                        # Step wall infill closing vertical gap between plates
                        _add_face(out, [
                            (shared_x, y_lo, z_lo), (shared_x, y_hi, z_lo),
                            (shared_x, y_hi, z_hi), (shared_x, y_lo, z_hi),
                        ], 'gable', lift, part='step_wall')
                    _skip_vt = (
                        abs(a['plate'] - b['plate']) <= 2.0 and (
                            (a['style'] == 'gable' and b['style'] == 'gable' and a['ridge'] != b['ridge'])
                            or (a['style'] == 'shed' and a['slope_dir'] in (1, 3))
                            or (b['style'] == 'shed' and b['slope_dir'] in (1, 3))
                        )
                    )
                    if not _skip_vt:
                        _add_face(out, [
                            (shared_x - 2.0, y_lo, z_lo + 1.0), (shared_x + 2.0, y_lo, z_lo + 1.0),
                            (shared_x + 2.0, y_hi, z_lo + 1.0), (shared_x - 2.0, y_hi, z_lo + 1.0),
                        ], 'ridge', lift, part='valley_tie')

            # Check horizontal shared edge (a.y1 == b.y0 or b.y1 == a.y0) with X overlap
            x_lo = max(a['x0'], b['x0'])
            x_hi = min(a['x1'], b['x1'])
            if x_hi - x_lo > 2.0:
                shared_y = None
                if abs(a['y1'] - b['y0']) <= tol:
                    shared_y = (a['y1'] + b['y0']) * 0.5
                elif abs(b['y1'] - a['y0']) <= tol:
                    shared_y = (b['y1'] + a['y0']) * 0.5
                if shared_y is not None:
                    z_lo = min(a['plate'], b['plate'])
                    z_hi = max(a['plate'], b['plate'])
                    lift = max(a['story'], b['story']) + 1
                    if z_hi - z_lo > 2.0:
                        _add_face(out, [
                            (x_lo, shared_y, z_lo), (x_hi, shared_y, z_lo),
                            (x_hi, shared_y, z_hi), (x_lo, shared_y, z_hi),
                        ], 'gable', lift, part='step_wall')
                    _skip_vt = (
                        abs(a['plate'] - b['plate']) <= 2.0 and (
                            (a['style'] == 'gable' and b['style'] == 'gable' and a['ridge'] != b['ridge'])
                            or (a['style'] == 'shed' and a['slope_dir'] in (0, 2))
                            or (b['style'] == 'shed' and b['slope_dir'] in (0, 2))
                        )
                    )
                    if not _skip_vt:
                        _add_face(out, [
                            (x_lo, shared_y - 2.0, z_lo + 1.0), (x_hi, shared_y - 2.0, z_lo + 1.0),
                            (x_hi, shared_y + 2.0, z_lo + 1.0), (x_lo, shared_y + 2.0, z_lo + 1.0),
                        ], 'ridge', lift, part='valley_tie')

    return out


# ── 3D Framing Members for Extended Roof Sections & Joints ────────────────────

SHED_RAFTER_DEPTH_IN = 7.25   # _add_beam depth of the section shed rafters


def _add_shed_stud(faces, axis, a_c, s_c, z_base, z_top_fn, lift):
    """Vertical 2x4 stud (1.5 in wide along the wall, 3.5 in deep through it)
    centred at plan (a_c across the wall, s_c along it) from z_base up to the
    rafter underside; the top is cut to the underside slope. axis 'x': wall runs
    along x; axis 'y': wall runs along y."""
    sw, dw = 0.75, 1.75
    s0, s1 = s_c - sw, s_c + sw
    z0, z1 = z_top_fn(s0), z_top_fn(s1)
    if min(z0, z1) - z_base < 3.0:
        return False
    a0, a1 = a_c - dw, a_c + dw
    if axis == 'x':
        P = lambda a, s, z: (s, a, z)
    else:
        P = lambda a, s, z: (a, s, z)
    bot = [P(a0, s0, z_base), P(a1, s0, z_base), P(a1, s1, z_base), P(a0, s1, z_base)]
    top = [P(a0, s0, z0), P(a1, s0, z0), P(a1, s1, z1), P(a0, s1, z1)]
    _add_face(faces, top, 'roof_frame', lift, cat='framing', part='gable_stud', shed_stud=True)
    _add_face(faces, list(reversed(bot)), 'roof_frame', lift, cat='framing', part='gable_stud', shed_stud=True)
    for i in range(4):
        j = (i + 1) % 4
        _add_face(faces, [bot[i], bot[j], top[j], top[i]], 'roof_frame', lift,
                  cat='framing', part='gable_stud', shed_stud=True)
    return True


def _stations(lo, hi, spacing):
    cs = [lo + 3.5, hi - 3.5]
    k = 1
    while lo + k * spacing < hi - 3.5 - 4.0:
        v = lo + k * spacing
        if v > cs[0] + 4.0:
            cs.insert(len(cs) - 1, v)
        k += 1
    return sorted(cs)


def _add_shed_wall_studs(faces, x0, y0, x1, y1, plate, s, sdir, lift, spacing=16.0):
    """Batch 55 (Walk #57 bug 1): a 4-way shed roof section's high-edge clerestory
    wall and its two rake (side) walls are framed with 2x4 studs from the top
    plate up to the underside of the shed rafters, for every slope_dir (0..3).
    Framing stage only showed the wall studs stopping at the plate, leaving the
    clerestory and rake triangles open under the rafters (Furnished closes them
    with the shed's 'gable' wall faces)."""
    spacing = float(spacing or 16.0)
    rd = SHED_RAFTER_DEPTH_IN

    def zt_x(x):
        if sdir == 1:
            return plate + (x - x0) * s - rd
        return plate + (x1 - x) * s - rd

    def zt_y(y):
        if sdir == 2:
            return plate + (y - y0) * s - rd
        return plate + (y1 - y) * s - rd

    if sdir in (1, 3):
        # Slope runs along x. High wall at maxx (1) or minx (3); rakes at y0 / y1.
        a_hi = x1 if sdir == 1 else x0
        for c in _stations(y0, y1, spacing):
            _add_shed_stud(faces, 'y', a_hi, c, plate, lambda _s, z=zt_x(a_hi): z, lift)
        for a_r in (y0, y1):
            for c in _stations(x0, x1, spacing):
                if abs(c - a_hi) < 5.0:
                    continue          # corner stud belongs to the high wall
                _add_shed_stud(faces, 'x', a_r, c, plate, zt_x, lift)
    else:
        # Slope runs along y. High wall at miny (0) or maxy (2); rakes at x0 / x1.
        a_hi = y0 if sdir == 0 else y1
        for c in _stations(x0, x1, spacing):
            _add_shed_stud(faces, 'x', a_hi, c, plate, lambda _s, z=zt_y(a_hi): z, lift)
        for a_r in (x0, x1):
            for c in _stations(y0, y1, spacing):
                if abs(c - a_hi) < 5.0:
                    continue
                _add_shed_stud(faces, 'y', a_r, c, plate, zt_y, lift)


def build_section_framing(faces: list[dict], pieces: list[dict],
                          wall_h: float, roof_pitch: float,
                          eave_default: float, spacing_in: float = 24.0,
                          shed_wall_studs: bool = True):
    """Add explicit 3D framing members (rafters, ridge boards, hip/valley rafters,
    and sub-fascia) for valley_triangle, dutch_gable, and 4-way shed roof sections,
    plus valley/step framing at multi-section joints."""
    for d in pieces or ():
        spec = _piece_box(d, wall_h, roof_pitch, eave_default)
        if not spec:
            continue
        st = spec['style']
        x0, y0, x1, y1 = spec['x0'], spec['y0'], spec['x1'], spec['y1']
        plate = spec['plate']
        s = max(0.01, spec['pitch']) / 12.0
        lift = spec['story'] + 1
        sdir = spec['slope_dir']
        W, D = x1 - x0, y1 - y0

        if st == 'valley_triangle':
            hyp = math.hypot(W, D)
            run = (W * D) / max(hyp, 1e-6)
            z_top = plate + run * s
            if sdir == 0:
                apex, b, c = (x0, y0), (x1, y0), (x0, y1)
            elif sdir == 1:
                apex, b, c = (x1, y0), (x1, y1), (x0, y0)
            elif sdir == 2:
                apex, b, c = (x1, y1), (x0, y1), (x1, y0)
            else:
                apex, b, c = (x0, y1), (x0, y0), (x1, y1)
            # Valley/hypotenuse beam + two leg rafters + jack rafters
            _add_beam(faces, (b[0], b[1], z_top), (c[0], c[1], z_top), 1.75, 9.25, 'roof_frame', lift)
            _add_beam(faces, (apex[0], apex[1], plate), (b[0], b[1], z_top), 1.5, 7.25, 'roof_frame', lift)
            _add_beam(faces, (apex[0], apex[1], plate), (c[0], c[1], z_top), 1.5, 7.25, 'roof_frame', lift)
            n_jacks = max(2, int(hyp // spacing_in))
            for k in range(1, n_jacks):
                t = k / float(n_jacks)
                hx = b[0] + (c[0] - b[0]) * t
                hy = b[1] + (c[1] - b[1]) * t
                _add_beam(faces, (apex[0], apex[1], plate), (hx, hy, z_top), 1.5, 5.5, 'roof_frame', lift)

        elif st == 'dutch_gable':
            along_x = (spec['ridge'] == 'x')
            if along_x:
                cy = (y0 + y1) * 0.5
                half = D * 0.5
                z_peak = plate + half * s
                inset = min(W * 0.22, half * 0.55)
                gx0, gx1 = x0 + inset, x1 - inset
                z_brk = min(plate + inset * s, z_peak - 6.0) if z_peak > plate + 12.0 else (plate + z_peak) * 0.5
                # Upper ridge board
                _add_beam(faces, (gx0, cy, z_peak), (gx1, cy, z_peak), 1.5, 9.25, 'roof_frame', lift)
                # 4 corner hip rafters
                for cx_e, gx in ((x0, gx0), (x1, gx1)):
                    _add_beam(faces, (cx_e, y0, plate), (gx, cy, z_peak), 1.75, 9.25, 'roof_frame', lift)
                    _add_beam(faces, (cx_e, y1, plate), (gx, cy, z_peak), 1.75, 9.25, 'roof_frame', lift)
                # Common rafters along the gablet
                x = gx0
                while x <= gx1 + 0.5:
                    _add_beam(faces, (x, y0, plate), (x, cy, z_peak), 1.5, 7.25, 'roof_frame', lift)
                    _add_beam(faces, (x, y1, plate), (x, cy, z_peak), 1.5, 7.25, 'roof_frame', lift)
                    x += spacing_in
            else:
                cx = (x0 + x1) * 0.5
                half = W * 0.5
                z_peak = plate + half * s
                inset = min(D * 0.22, half * 0.55)
                gy0, gy1 = y0 + inset, y1 - inset
                _add_beam(faces, (cx, gy0, z_peak), (cx, gy1, z_peak), 1.5, 9.25, 'roof_frame', lift)
                for cy_e, gy in ((y0, gy0), (y1, gy1)):
                    _add_beam(faces, (x0, cy_e, plate), (cx, gy, z_peak), 1.75, 9.25, 'roof_frame', lift)
                    _add_beam(faces, (x1, cy_e, plate), (cx, gy, z_peak), 1.75, 9.25, 'roof_frame', lift)
                y = gy0
                while y <= gy1 + 0.5:
                    _add_beam(faces, (x0, y, plate), (cx, y, z_peak), 1.5, 7.25, 'roof_frame', lift)
                    _add_beam(faces, (x1, y, plate), (cx, y, z_peak), 1.5, 7.25, 'roof_frame', lift)
                    y += spacing_in

        elif st == 'shed':
            # Common rafters running upslope according to slope_dir
            if sdir in (0, 2):
                rise = D * s
                z_n = plate + rise if sdir == 0 else plate
                z_s = plate if sdir == 0 else plate + rise
                x = x0
                while x <= x1 + 0.5:
                    _add_beam(faces, (x, y0, z_n), (x, y1, z_s), 1.5, 7.25, 'roof_frame', lift)
                    x += spacing_in
                # Sub-fascia / ledger beams
                _add_beam(faces, (x0, y0, z_n), (x1, y0, z_n), 1.5, 7.25, 'roof_frame', lift)
                _add_beam(faces, (x0, y1, z_s), (x1, y1, z_s), 1.5, 7.25, 'roof_frame', lift)
            else:
                rise = W * s
                z_e = plate + rise if sdir == 1 else plate
                z_w = plate if sdir == 1 else plate + rise
                y = y0
                while y <= y1 + 0.5:
                    _add_beam(faces, (x0, y, z_w), (x1, y, z_e), 1.5, 7.25, 'roof_frame', lift)
                    y += spacing_in
                _add_beam(faces, (x0, y0, z_w), (x0, y1, z_w), 1.5, 7.25, 'roof_frame', lift)
                _add_beam(faces, (x1, y0, z_e), (x1, y1, z_e), 1.5, 7.25, 'roof_frame', lift)

            # Batch 55: clerestory (high-edge) and rake wall studs up to the rafters.
            if shed_wall_studs:
                _add_shed_wall_studs(faces, x0, y0, x1, y1, plate, s, sdir, lift)
