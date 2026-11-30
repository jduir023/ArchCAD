"""
DennCad — Catalog render engine
Parametric draw functions shared by the large fixture/symbol catalog.

Every renderer has the signature  fn(painter, w, h, sel, **kwargs)  and draws
inside the rectangle (0, 0, w, h) in scene inches.  The catalog builder binds
the kwargs with functools.partial so the stored draw_fn matches the
FixtureItem contract  draw_fn(painter, w, h, sel).
"""
from __future__ import annotations

import math

from PySide6.QtCore import Qt, QRectF, QPointF, QLineF
from PySide6.QtGui  import QPen, QBrush, QColor, QPainterPath, QPolygonF, QFont

import items as _items

# ── Palette (kept in sync with fixtures.py) ───────────────────────────────────
SEL_COLOR = QColor('#ff6600')
_FG    = QColor('#c8d8f0')
_FG2   = QColor('#7a9abf')
_FILL  = QColor(38,  52,  80, 220)
_FILL2 = QColor(22,  34,  58, 240)
_FILL3 = QColor(60,  85, 130, 180)
_ELEC  = QColor('#e8c840')
_HVAC  = QColor('#50c8e8')
_PLUM  = QColor('#5090e0')
_STRUC = QColor('#b87050')
_GREEN = QColor('#6fae6f')
_SITE  = QColor('#8fb56f')


# ── Pen / brush / text helpers ────────────────────────────────────────────────
def _P(sel, w=1.5, c=None):
    col = SEL_COLOR if sel else (QColor('#111111') if _items.PRINT_MODE else (c or _FG))
    pen = QPen(col, w); pen.setCosmetic(True); return pen

def _P2(sel, w=0.9, c=None):
    col = SEL_COLOR if sel else (QColor('#333333') if _items.PRINT_MODE else (c or _FG2))
    pen = QPen(col, w); pen.setCosmetic(True); return pen

def _B(c=None):
    if _items.PRINT_MODE:
        f = QColor(c) if c is not None else QColor(230, 230, 230)
        f.setAlpha(50); return QBrush(f)
    return QBrush(c if isinstance(c, QColor) else (QColor(c) if c else _FILL))

def _txt(p, s, cx, cy, sel, sz=7, c=None):
    if not s:
        return
    p.save()
    f = QFont('Arial'); f.setPixelSize(max(1, int(sz))); p.setFont(f)
    p.setPen(_P2(sel, 0.8, c))
    p.drawText(QRectF(cx - 200, cy - sz, 400, sz * 2 + 2),
               Qt.AlignmentFlag.AlignCenter, s)
    p.restore()

def _fs(w, h, frac=0.22, lo=4, hi=13):
    return max(lo, min(hi, min(w, h) * frac))


# ── Generic renderers ─────────────────────────────────────────────────────────
def _r_box(p, w, h, sel, tag='', fill=None, rnd=0.0, dashed=False, lw=1.5):
    pen = _P(sel, lw)
    if dashed:
        pen.setStyle(Qt.PenStyle.DashLine)
    p.setPen(pen); p.setBrush(_B(fill))
    r = QRectF(0.5, 0.5, max(1, w - 1), max(1, h - 1))
    if rnd:
        p.drawRoundedRect(r, rnd, rnd)
    else:
        p.drawRect(r)
    if tag:
        _txt(p, tag, w / 2, h / 2, sel, _fs(w, h))

def _r_appliance(p, w, h, sel, tag='', fill=None):
    _r_box(p, w, h, sel, fill=fill)
    m = min(w, h) * 0.12
    p.setPen(_P2(sel, 0.8))
    p.drawLine(QLineF(m, m, m * 2, m))
    p.drawLine(QLineF(m, m, m, m * 2))
    if tag:
        _txt(p, tag, w / 2, h * 0.55, sel, _fs(w, h, 0.20))

def _r_cabinet(p, w, h, sel, tag='', doors=2, drawers=0, dashed=False):
    _r_box(p, w, h, sel, fill=_FILL2, dashed=dashed)
    p.setPen(_P2(sel, 0.8))
    if drawers:
        for i in range(1, drawers):
            y = h * i / drawers
            p.drawLine(QLineF(1, y, w - 1, y))
    elif doors == 2:
        p.drawLine(QLineF(1, 1, w / 2, h * 0.5))
        p.drawLine(QLineF(w - 1, 1, w / 2, h * 0.5))
    elif doors == 1:
        p.drawLine(QLineF(1, 1, w - 1, h * 0.5))
    if tag:
        _txt(p, tag, w / 2, h * 0.72, sel, _fs(w, h, 0.18))

def _r_corner_cab(p, w, h, sel, tag=''):
    p.setPen(_P(sel)); p.setBrush(_B(_FILL2))
    path = QPainterPath()
    path.moveTo(1, 1); path.lineTo(w - 1, 1); path.lineTo(w - 1, h * 0.5)
    path.lineTo(w * 0.5, h - 1); path.lineTo(1, h - 1); path.closeSubpath()
    p.drawPath(path)
    if tag:
        _txt(p, tag, w * 0.42, h * 0.42, sel, _fs(w, h, 0.16))

def _r_circle(p, w, h, sel, tag='', fill=None, lw=1.5):
    p.setPen(_P(sel, lw)); p.setBrush(_B(fill))
    d = min(w, h)
    p.drawEllipse(QRectF((w - d) / 2 + 0.5, (h - d) / 2 + 0.5, d - 1, d - 1))
    if tag:
        _txt(p, tag, w / 2, h / 2, sel, _fs(w, h, 0.30))

def _r_device(p, w, h, sel, tag='', c=None):
    col = c or _ELEC
    p.setPen(_P(sel, 1.3, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    d = min(w, h)
    p.drawEllipse(QRectF((w - d) / 2 + 0.5, (h - d) / 2 + 0.5, d - 1, d - 1))
    if tag:
        _txt(p, tag, w / 2, h / 2, sel, _fs(w, h, 0.40), col)

def _r_outlet(p, w, h, sel, tag=''):
    """Receptacle: half circle on a base line with two prongs + optional tag."""
    col = _ELEC
    p.setPen(_P(sel, 1.3, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    d = min(w, h) * 0.9
    cx, cy = w / 2, h / 2
    p.drawEllipse(QRectF(cx - d / 2, cy - d / 2, d, d))
    p.drawLine(QLineF(cx - d * 0.18, cy - d * 0.2, cx - d * 0.18, cy + d * 0.2))
    p.drawLine(QLineF(cx + d * 0.18, cy - d * 0.2, cx + d * 0.18, cy + d * 0.2))
    if tag:
        _txt(p, tag, cx, cy + d * 0.62, sel, _fs(w, h, 0.34), col)

def _r_switch(p, w, h, sel, tag='S'):
    col = _ELEC
    p.setPen(_P(sel, 1.4, col))
    p.drawLine(QLineF(w * 0.5, h * 0.85, w * 0.5, h * 0.35))
    p.drawLine(QLineF(w * 0.5, h * 0.35, w * 0.72, h * 0.15))
    if tag and tag != 'S':
        _txt(p, tag, w * 0.5, h * 0.9, sel, _fs(w, h, 0.34), col)

def _r_light(p, w, h, sel, tag=''):
    col = _ELEC
    p.setPen(_P(sel, 1.3, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    d = min(w, h) * 0.86
    cx, cy = w / 2, h / 2
    p.drawEllipse(QRectF(cx - d / 2, cy - d / 2, d, d))
    r = d / 2
    p.drawLine(QLineF(cx - r, cy, cx + r, cy))
    p.drawLine(QLineF(cx, cy - r, cx, cy + r))
    if tag:
        _txt(p, tag, cx, cy + d * 0.66, sel, _fs(w, h, 0.32), col)

def _r_recessed(p, w, h, sel, tag=''):
    col = _ELEC
    p.setPen(_P(sel, 1.2, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    d = min(w, h) * 0.86
    cx, cy = w / 2, h / 2
    p.drawEllipse(QRectF(cx - d / 2, cy - d / 2, d, d))
    p.setBrush(_B(col))
    p.drawEllipse(QRectF(cx - d * 0.12, cy - d * 0.12, d * 0.24, d * 0.24))
    if tag:
        _txt(p, tag, cx, cy + d * 0.66, sel, _fs(w, h, 0.3), col)

def _r_fluor(p, w, h, sel, tag=''):
    col = _ELEC
    p.setPen(_P(sel, 1.2, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
    p.drawLine(QLineF(2, h / 2, w - 2, h / 2))
    if tag:
        _txt(p, tag, w / 2, h * 0.5, sel, _fs(w, h, 0.3), col)

def _r_diffuser_sq(p, w, h, sel, tag=''):
    col = _HVAC
    p.setPen(_P(sel, 1.2, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
    p.drawRect(QRectF(w * 0.28, h * 0.28, w * 0.44, h * 0.44))
    p.drawLine(QLineF(0.5, 0.5, w * 0.28, h * 0.28))
    p.drawLine(QLineF(w - 0.5, 0.5, w * 0.72, h * 0.28))
    p.drawLine(QLineF(0.5, h - 0.5, w * 0.28, h * 0.72))
    p.drawLine(QLineF(w - 0.5, h - 0.5, w * 0.72, h * 0.72))
    if tag:
        _txt(p, tag, w / 2, h / 2, sel, _fs(w, h, 0.24), col)

def _r_diffuser_rnd(p, w, h, sel, tag=''):
    col = _HVAC
    p.setPen(_P(sel, 1.2, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    cx, cy = w / 2, h / 2
    for fr in (1.0, 0.66, 0.33):
        d = min(w, h) * fr
        p.drawEllipse(QRectF(cx - d / 2, cy - d / 2, d, d))
    if tag:
        _txt(p, tag, cx, cy + min(w, h) * 0.6, sel, _fs(w, h, 0.26), col)

def _r_register(p, w, h, sel, tag=''):
    col = _HVAC
    p.setPen(_P(sel, 1.2, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
    n = max(3, int(h / 4))
    for i in range(1, n):
        y = h * i / n
        p.drawLine(QLineF(1, y, w - 1, y))
    if tag:
        _txt(p, tag, w / 2, h + _fs(w, h) * 0.2, sel, _fs(w, h, 0.24), col)

def _r_toilet(p, w, h, sel, tag=''):
    col = _PLUM
    p.setPen(_P2(sel, 1.0, col)); p.setBrush(_B(_FILL2))
    p.drawRect(QRectF(w * 0.18, 0.5, w * 0.64, h * 0.30))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(w * 0.14, h * 0.28, w * 0.72, h * 0.68))
    if tag:
        _txt(p, tag, w / 2, h + 2, sel, _fs(w, h, 0.2), col)

def _r_tub(p, w, h, sel, tag='', oval=False):
    col = _PLUM
    p.setPen(_P(sel, 1.2, col)); p.setBrush(_B(_FILL2))
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 3, 3)
    p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(_P2(sel, 0.9, col))
    if oval:
        p.drawEllipse(QRectF(w * 0.12, h * 0.10, w * 0.76, h * 0.80))
    else:
        p.drawRoundedRect(QRectF(w * 0.10, h * 0.12, w * 0.80, h * 0.76), 3, 3)
    p.drawEllipse(QRectF(w * 0.5 - 1.5, h * 0.86 - 1.5, 3, 3))
    if tag:
        _txt(p, tag, w / 2, h / 2, sel, _fs(w, h, 0.16), col)

def _r_shower(p, w, h, sel, tag=''):
    col = _PLUM
    p.setPen(_P(sel, 1.2, col)); p.setBrush(_B(_FILL2))
    p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
    p.setPen(_P2(sel, 0.9, col))
    p.drawLine(QLineF(1, 1, w - 1, h - 1))
    p.drawLine(QLineF(w - 1, 1, 1, h - 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(w * 0.5 - 2, h * 0.5 - 2, 4, 4))
    if tag:
        _txt(p, tag, w / 2, h + 2, sel, _fs(w, h, 0.2), col)

def _r_sink(p, w, h, sel, tag='', bowls=1):
    col = _PLUM
    p.setPen(_P(sel, 1.2, col)); p.setBrush(_B(_FILL2))
    p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
    p.setPen(_P2(sel, 0.9, col)); p.setBrush(_B(_FILL3))
    if bowls == 2:
        p.drawRoundedRect(QRectF(w * 0.08, h * 0.18, w * 0.40, h * 0.64), 3, 3)
        p.drawRoundedRect(QRectF(w * 0.52, h * 0.18, w * 0.40, h * 0.64), 3, 3)
    else:
        p.drawRoundedRect(QRectF(w * 0.15, h * 0.18, w * 0.70, h * 0.64), 3, 3)
    if tag:
        _txt(p, tag, w / 2, h + 2, sel, _fs(w, h, 0.18), col)

def _r_valve(p, w, h, sel, tag=''):
    col = _PLUM
    p.setPen(_P(sel, 1.3, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    cx, cy = w / 2, h / 2
    s = min(w, h) * 0.42
    poly = QPolygonF([QPointF(cx - s, cy - s), QPointF(cx, cy),
                      QPointF(cx - s, cy + s)])
    p.drawPolygon(poly)
    poly2 = QPolygonF([QPointF(cx + s, cy - s), QPointF(cx, cy),
                       QPointF(cx + s, cy + s)])
    p.drawPolygon(poly2)
    if tag:
        _txt(p, tag, cx, cy + s + 3, sel, _fs(w, h, 0.3), col)

def _r_tree(p, w, h, sel, tag=''):
    col = _GREEN
    p.setPen(_P(sel, 1.2, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    cx, cy = w / 2, h / 2
    d = min(w, h)
    p.drawEllipse(QRectF(cx - d / 2 + 0.5, cy - d / 2 + 0.5, d - 1, d - 1))
    p.setPen(_P2(sel, 0.7, col))
    for a in range(0, 360, 45):
        rad = math.radians(a)
        p.drawLine(QLineF(cx, cy, cx + math.cos(rad) * d * 0.45,
                          cy + math.sin(rad) * d * 0.45))
    if tag:
        _txt(p, tag, cx, cy, sel, _fs(w, h, 0.18), col)

def _r_shrub(p, w, h, sel, tag=''):
    col = _SITE
    p.setPen(_P(sel, 1.1, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    n = 9
    path = QPainterPath()
    cx, cy = w / 2, h / 2
    rad = min(w, h) / 2 - 1
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        rr = rad * (0.82 if i % 2 else 1.0)
        pt = QPointF(cx + math.cos(a) * rr, cy + math.sin(a) * rr)
        path.lineTo(pt) if i else path.moveTo(pt)
    p.drawPath(path)
    if tag:
        _txt(p, tag, cx, cy, sel, _fs(w, h, 0.16), col)

def _r_plant(p, w, h, sel, tag=''):
    col = _SITE
    p.setPen(_P(sel, 1.0, col)); p.setBrush(Qt.BrushStyle.NoBrush)
    cx, cy = w / 2, h / 2
    for a in range(0, 360, 60):
        rad = math.radians(a)
        p.drawEllipse(QRectF(cx + math.cos(rad) * w * 0.2 - w * 0.16,
                             cy + math.sin(rad) * h * 0.2 - h * 0.16,
                             w * 0.32, h * 0.32))
    if tag:
        _txt(p, tag, cx, cy + h * 0.5, sel, _fs(w, h, 0.2), col)

def _r_car(p, w, h, sel, tag=''):
    p.setPen(_P(sel, 1.3)); p.setBrush(_B(_FILL2))
    p.drawRoundedRect(QRectF(w * 0.05, h * 0.05, w * 0.9, h * 0.9), min(w, h) * 0.12, min(w, h) * 0.12)
    p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(_P2(sel, 0.8))
    p.drawRoundedRect(QRectF(w * 0.2, h * 0.28, w * 0.6, h * 0.30), 3, 3)
    p.drawLine(QLineF(w * 0.2, h * 0.6, w * 0.8, h * 0.6))
    if tag:
        _txt(p, tag, w / 2, h * 0.82, sel, _fs(w, h, 0.16))

def _r_door(p, w, h, sel, tag='', leaf=1):
    p.setPen(_P(sel, 1.3)); p.setBrush(Qt.BrushStyle.NoBrush)
    if leaf == 2:
        hw = w / 2
        p.drawLine(QLineF(0, h, 0, h - hw))
        _arc(p, 0, h, hw, 90, -90)
        p.drawLine(QLineF(w, h, w, h - hw))
        _arc(p, w, h, hw, 180, 90)
    else:
        p.drawLine(QLineF(0, h, 0, h - min(w, h) * 0.95))
        _arc(p, 0, h, min(w, h) * 0.95, 90, -90)
    if tag:
        _txt(p, tag, w / 2, h * 0.5, sel, _fs(w, h, 0.16))

def _r_cased_opening(p, w, h, sel, tag=''):
    """Catalog tile: a wall break with jamb ticks, no swing."""
    p.setPen(_P(sel, 1.3)); p.setBrush(Qt.BrushStyle.NoBrush)
    mid = h * 0.5
    # Wall stubs on either side of the opening.
    y0, y1 = mid - min(h, 8) * 0.35, mid + min(h, 8) * 0.35
    p.drawLine(QLineF(0, mid, w * 0.12, mid))
    p.drawLine(QLineF(w * 0.88, mid, w, mid))
    p.drawLine(QLineF(w * 0.12, y0, w * 0.12, y1))
    p.drawLine(QLineF(w * 0.88, y0, w * 0.88, y1))
    # Dashed header
    pen = _P(sel, 1.0)
    pen.setStyle(Qt.PenStyle.DashLine)
    p.setPen(pen)
    p.drawLine(QLineF(w * 0.12, mid, w * 0.88, mid))
    p.setPen(_P(sel, 1.3))
    _txt(p, tag or 'CO', w / 2, h * 0.82, sel, _fs(w, h, 0.22))

def _r_bifold(p, w, h, sel, tag=''):
    p.setPen(_P(sel, 1.2))
    p.drawLine(QLineF(0, h * 0.5, w * 0.25, 0))
    p.drawLine(QLineF(w * 0.25, 0, w * 0.5, h * 0.5))
    p.drawLine(QLineF(w * 0.5, h * 0.5, w * 0.75, 0))
    p.drawLine(QLineF(w * 0.75, 0, w, h * 0.5))
    if tag:
        _txt(p, tag, w / 2, h * 0.8, sel, _fs(w, h, 0.18))

def _r_window(p, w, h, sel, tag=''):
    p.setPen(_P(sel, 1.2))
    p.drawRect(QRectF(0.5, h * 0.5 - 2, w - 1, 4))
    p.drawLine(QLineF(0.5, h * 0.5, w - 0.5, h * 0.5))
    if tag:
        _txt(p, tag, w / 2, h * 0.5 + 8, sel, _fs(w, h, 0.3))

def _r_sofa(p, w, h, sel, tag='', seats=3):
    p.setPen(_P(sel, 1.2)); p.setBrush(_B(_FILL2))
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 4, 4)
    p.setBrush(_B(_FILL3))
    p.drawRoundedRect(QRectF(1, 1, w - 2, h * 0.3), 3, 3)
    seats = max(1, seats)
    for i in range(seats):
        x = 2 + (w - 4) * i / seats
        p.drawRoundedRect(QRectF(x, h * 0.34, (w - 4) / seats - 2, h * 0.6), 3, 3)
    if tag:
        _txt(p, tag, w / 2, h + 2, sel, _fs(w, h, 0.16))

def _r_chair(p, w, h, sel, tag=''):
    p.setPen(_P(sel, 1.1)); p.setBrush(_B(_FILL2))
    p.drawRoundedRect(QRectF(w * 0.1, h * 0.1, w * 0.8, h * 0.8), 3, 3)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(w * 0.16, h * 0.1, w * 0.68, h * 0.24), 2, 2)
    if tag:
        _txt(p, tag, w / 2, h + 2, sel, _fs(w, h, 0.2))

def _r_table(p, w, h, sel, tag='', round_=False, chairs=0):
    p.setPen(_P(sel, 1.2)); p.setBrush(_B(_FILL2))
    if round_:
        d = min(w, h)
        p.drawEllipse(QRectF((w - d) / 2, (h - d) / 2, d, d))
    else:
        p.drawRoundedRect(QRectF(w * 0.14, h * 0.14, w * 0.72, h * 0.72), 3, 3)
    if tag:
        _txt(p, tag, w / 2, h / 2, sel, _fs(w, h, 0.16))

def _r_bed(p, w, h, sel, tag='', pillows=2):
    p.setPen(_P(sel, 1.2)); p.setBrush(_B(_FILL2))
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 3, 3)
    p.setBrush(_B(_FILL3))
    if pillows == 1:
        p.drawRoundedRect(QRectF(w * 0.2, h * 0.05, w * 0.6, h * 0.16), 2, 2)
    else:
        p.drawRoundedRect(QRectF(w * 0.06, h * 0.05, w * 0.42, h * 0.16), 2, 2)
        p.drawRoundedRect(QRectF(w * 0.52, h * 0.05, w * 0.42, h * 0.16), 2, 2)
    p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(_P2(sel, 0.8))
    p.drawLine(QLineF(w * 0.5, h * 0.28, w * 0.5, h - 2))
    if tag:
        _txt(p, tag, w / 2, h * 0.62, sel, _fs(w, h, 0.14))

def _r_desk(p, w, h, sel, tag='', shape='straight'):
    p.setPen(_P(sel, 1.2)); p.setBrush(_B(_FILL2))
    if shape == 'l':
        path = QPainterPath()
        path.moveTo(0.5, 0.5); path.lineTo(w - 1, 0.5)
        path.lineTo(w - 1, h * 0.5); path.lineTo(w * 0.45, h * 0.5)
        path.lineTo(w * 0.45, h - 1); path.lineTo(0.5, h - 1); path.closeSubpath()
        p.drawPath(path)
    else:
        p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
    if tag:
        _txt(p, tag, w * 0.4, h * 0.3, sel, _fs(w, h, 0.16))

def _r_column(p, w, h, sel, tag='', shape='square'):
    p.setPen(_P(sel, 1.4, _STRUC)); p.setBrush(_B(_STRUC))
    d = min(w, h)
    cx, cy = w / 2, h / 2
    if shape == 'round':
        p.drawEllipse(QRectF(cx - d / 2, cy - d / 2, d, d))
    elif shape == 'steel':
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(QLineF(cx - d / 2, cy - d / 2, cx + d / 2, cy - d / 2))
        p.drawLine(QLineF(cx - d / 2, cy + d / 2, cx + d / 2, cy + d / 2))
        p.drawLine(QLineF(cx, cy - d / 2, cx, cy + d / 2))
    else:
        p.drawRect(QRectF(cx - d / 2, cy - d / 2, d, d))
    if tag:
        _txt(p, tag, cx, cy + d * 0.6, sel, _fs(w, h, 0.3), _STRUC)

def _r_beam(p, w, h, sel, tag=''):
    p.setPen(_P(sel, 1.3, _STRUC)); p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
    pen = _P2(sel, 0.8, _STRUC); pen.setStyle(Qt.PenStyle.DashLine)
    p.setPen(pen)
    p.drawLine(QLineF(1, h / 2, w - 1, h / 2))
    if tag:
        _txt(p, tag, w / 2, h / 2, sel, _fs(w, h, 0.3), _STRUC)

def _r_north(p, w, h, sel, tag='N'):
    p.setPen(_P(sel, 1.4)); p.setBrush(_B(_FG))
    cx = w / 2
    poly = QPolygonF([QPointF(cx, h * 0.06), QPointF(cx + w * 0.16, h * 0.62),
                      QPointF(cx, h * 0.5), QPointF(cx - w * 0.16, h * 0.62)])
    p.drawPolygon(poly)
    p.setBrush(Qt.BrushStyle.NoBrush)
    _txt(p, tag or 'N', cx, h * 0.85, sel, _fs(w, h, 0.3))

def _r_bubble(p, w, h, sel, tag=''):
    _r_circle(p, w, h, sel, tag=tag)

def _r_hex(p, w, h, sel, tag=''):
    p.setPen(_P(sel, 1.3)); p.setBrush(Qt.BrushStyle.NoBrush)
    cx, cy = w / 2, h / 2
    r = min(w, h) / 2 - 1
    poly = QPolygonF([QPointF(cx + r * math.cos(math.radians(a)),
                              cy + r * math.sin(math.radians(a)))
                      for a in range(0, 360, 60)])
    p.drawPolygon(poly)
    if tag:
        _txt(p, tag, cx, cy, sel, _fs(w, h, 0.34))

def _r_diamond(p, w, h, sel, tag=''):
    p.setPen(_P(sel, 1.3)); p.setBrush(Qt.BrushStyle.NoBrush)
    cx, cy = w / 2, h / 2
    poly = QPolygonF([QPointF(cx, 1), QPointF(w - 1, cy),
                      QPointF(cx, h - 1), QPointF(1, cy)])
    p.drawPolygon(poly)
    if tag:
        _txt(p, tag, cx, cy, sel, _fs(w, h, 0.3))

def _r_arrow(p, w, h, sel, tag=''):
    p.setPen(_P(sel, 1.4)); p.setBrush(_B(_FG))
    p.drawLine(QLineF(w * 0.1, h / 2, w * 0.8, h / 2))
    poly = QPolygonF([QPointF(w * 0.8, h * 0.3), QPointF(w - 1, h / 2),
                      QPointF(w * 0.8, h * 0.7)])
    p.drawPolygon(poly)
    if tag:
        _txt(p, tag, w / 2, h * 0.16, sel, _fs(w, h, 0.3))

def _r_stairs(p, w, h, sel, tag='', shape='straight'):
    p.setPen(_P2(sel, 0.9)); p.setBrush(Qt.BrushStyle.NoBrush)
    n = max(4, int(h / 6))
    if shape == 'spiral':
        cx, cy = w / 2, h / 2
        d = min(w, h) - 2
        p.drawEllipse(QRectF(cx - d / 2, cy - d / 2, d, d))
        for a in range(0, 360, 30):
            rad = math.radians(a)
            p.drawLine(QLineF(cx, cy, cx + math.cos(rad) * d / 2,
                              cy + math.sin(rad) * d / 2))
    else:
        for i in range(1, n):
            y = h * i / n
            p.drawLine(QLineF(0.5, y, w - 0.5, y))
        p.setPen(_P(sel, 1.2))
        p.drawLine(QLineF(w / 2, h - 2, w / 2, 2))
        poly = QPolygonF([QPointF(w * 0.4, h * 0.12), QPointF(w / 2, 1),
                          QPointF(w * 0.6, h * 0.12)])
        p.drawPolygon(poly)
    if tag:
        _txt(p, tag, w / 2, h + 2, sel, _fs(w, h, 0.16))

def _r_accessory(p, w, h, sel, tag=''):
    p.setPen(_P(sel, 1.2)); p.setBrush(_B(_FILL2))
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 2, 2)
    if tag:
        _txt(p, tag, w / 2, h / 2, sel, _fs(w, h, 0.3))


# ── Parametric floor-plan / layout renderer ───────────────────────────────────
def _lo_wall(p, sel, x1, y1, x2, y2, thick=2.4):
    pen = QPen(SEL_COLOR if sel else _FG, thick); pen.setCosmetic(True)
    p.setPen(pen); p.drawLine(QLineF(x1, y1, x2, y2))

def _lo_iwall(p, sel, x1, y1, x2, y2):
    pen = QPen(SEL_COLOR if sel else _FG2, 1.6); pen.setCosmetic(True)
    p.setPen(pen); p.drawLine(QLineF(x1, y1, x2, y2))

def _lo_lbl(p, sel, s, cx, cy, sz):
    f = QFont('Arial'); f.setPixelSize(max(1, int(sz))); p.setFont(f)
    p.setPen(QPen(SEL_COLOR if sel else _FG2, 0.8))
    p.drawText(QRectF(cx - 200, cy - sz, 400, sz * 2), Qt.AlignmentFlag.AlignCenter, s)

def _r_layout(p, w, h, sel, tag='', scheme=None, title=''):
    """Draw a partitioned floor-plan preset.

    scheme = list of horizontal bands, each  (band_weight, [(label, cell_weight), ...]).
    The footprint is divided top→bottom by band weights, then each band is
    divided left→right by its cell weights, with a label centered in each cell.
    """
    p.save()
    # outer shell
    pen = QPen(SEL_COLOR if sel else _FG, 2.6); pen.setCosmetic(True)
    p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
    sz = _fs(w, h, 0.05, 5, 11)

    if scheme:
        tot = sum(b[0] for b in scheme) or 1
        y = 0.0
        for bi, (bw_, cells) in enumerate(scheme):
            bh = h * bw_ / tot
            if bi:
                _lo_iwall(p, sel, 0, y, w, y)
            ctot = sum(c[1] for c in cells) or 1
            x = 0.0
            for ci, (clabel, cwt) in enumerate(cells):
                cw = w * cwt / ctot
                if ci:
                    _lo_iwall(p, sel, x, y, x, y + bh)
                if clabel:
                    _lo_lbl(p, sel, clabel, x + cw / 2, y + bh / 2, sz)
                x += cw
            y += bh
    # entry door bottom-center + two windows top
    pen2 = QPen(SEL_COLOR if sel else _FG2, 1.2); pen2.setCosmetic(True)
    p.setPen(pen2); p.setBrush(Qt.BrushStyle.NoBrush)
    dw = min(w * 0.14, h * 0.14)
    _arc(p, w * 0.5, h, dw, 90, 90)
    p.drawLine(QLineF(w * 0.5, h, w * 0.5 + dw, h))
    if title:
        _lo_lbl(p, sel, title, w / 2, h - sz, sz)
    p.restore()


# ── small arc helper ──────────────────────────────────────────────────────────
def _arc(p, cx, cy, r, start_deg, sweep_deg):
    rect = QRectF(cx - r, cy - r, r * 2, r * 2)
    path = QPainterPath()
    path.arcMoveTo(rect, start_deg)
    path.arcTo(rect, start_deg, sweep_deg)
    p.drawPath(path)


# ── Renderer registry ─────────────────────────────────────────────────────────
_RENDERERS = {
    'box': _r_box, 'appliance': _r_appliance, 'cabinet': _r_cabinet,
    'corner_cab': _r_corner_cab, 'circle': _r_circle, 'device': _r_device,
    'outlet': _r_outlet, 'switch': _r_switch, 'light': _r_light,
    'recessed': _r_recessed, 'fluor': _r_fluor, 'diffuser_sq': _r_diffuser_sq,
    'diffuser_rnd': _r_diffuser_rnd, 'register': _r_register, 'toilet': _r_toilet,
    'tub': _r_tub, 'shower': _r_shower, 'sink': _r_sink, 'valve': _r_valve,
    'tree': _r_tree, 'shrub': _r_shrub, 'plant': _r_plant, 'car': _r_car,
    'door': _r_door, 'cased_opening': _r_cased_opening, 'bifold': _r_bifold, 'window': _r_window, 'sofa': _r_sofa,
    'chair': _r_chair, 'table': _r_table, 'bed': _r_bed, 'desk': _r_desk,
    'column': _r_column, 'beam': _r_beam, 'north': _r_north, 'bubble': _r_bubble,
    'hex': _r_hex, 'diamond': _r_diamond, 'arrow': _r_arrow, 'stairs': _r_stairs,
    'accessory': _r_accessory, 'layout': _r_layout,
}


def renderer_for(kind: str):
    """Return the renderer callable for a catalog kind (defaults to box)."""
    return _RENDERERS.get(kind, _r_box)
