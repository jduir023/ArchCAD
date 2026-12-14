"""
DennCad — Ruler widgets (HRuler + VRuler)

Placed in a QGridLayout around the CADCanvas.
Scene unit = 1 inch.  Rulers display real-world feet.
"""

import math
import re

from PySide6.QtWidgets import QWidget
from PySide6.QtCore    import QPointF
from PySide6.QtGui     import QPainter, QPen, QColor, QFont

RULER_W = 20   # ruler strip width / height in pixels

# "Nice" real-foot intervals for tick labels
_NICE_FT = [1, 2, 5, 10, 25, 50, 100, 200, 500]


def _nice_step(px_per_ft: float) -> float:
    """Return the smallest 'nice' step that puts major ticks ≥ 40 px apart."""
    for s in _NICE_FT:
        if px_per_ft * s >= 40:
            return float(s)
    return float(_NICE_FT[-1])


class HRuler(QWidget):
    """Horizontal ruler that mirrors the canvas viewport's X axis."""

    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setFixedHeight(RULER_W)
        self._view = view
        view.viewport_changed.connect(self.update)

    def paintEvent(self, event):
        v    = self._view
        vp   = v.viewport()
        vpw  = vp.width()
        vph  = vp.height()

        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#0a0a0a'))

        # Bottom border
        painter.setPen(QPen(QColor('#2a2a2a'), 1))
        painter.drawLine(0, RULER_W - 1, self.width(), RULER_W - 1)

        # Visible scene range
        scene_l = v.mapToScene(0,   0).x()
        scene_r = v.mapToScene(vpw, 0).x()
        if scene_r <= scene_l:
            return

        px_per_scene_in = vpw / (scene_r - scene_l)
        px_per_ft       = px_per_scene_in * 12   # 12 scene inches = 1 real foot

        step = _nice_step(px_per_ft)
        half = step / 2

        font = QFont('Segoe UI', 7)
        painter.setFont(font)

        # Major ticks + labels
        start = math.floor(scene_l / 12 / step) * step
        ft    = start
        while ft * 12 <= scene_r + step * 12:
            px = int(v.mapFromScene(QPointF(ft * 12, 0)).x())
            if -2 <= px <= self.width() + 2:
                painter.setPen(QPen(QColor('#555555'), 1))
                painter.drawLine(px, RULER_W // 2, px, RULER_W)
                painter.setPen(QPen(QColor('#aaaaaa'), 1))
                painter.drawText(px + 2, RULER_W - 4, f"{int(ft)}'")
            ft += step

        # Minor ticks (half step)
        ft = math.floor(scene_l / 12 / half) * half
        painter.setPen(QPen(QColor('#333333'), 1))
        while ft * 12 <= scene_r + half * 12:
            px = int(v.mapFromScene(QPointF(ft * 12, 0)).x())
            if 0 <= px <= self.width():
                painter.drawLine(px, RULER_W * 3 // 4, px, RULER_W)
            ft += half


class VRuler(QWidget):
    """Vertical ruler that mirrors the canvas viewport's Y axis."""

    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.setFixedWidth(RULER_W)
        self._view = view
        view.viewport_changed.connect(self.update)

    def paintEvent(self, event):
        v    = self._view
        vp   = v.viewport()
        vpw  = vp.width()
        vph  = vp.height()

        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#0a0a0a'))

        # Right border
        painter.setPen(QPen(QColor('#2a2a2a'), 1))
        painter.drawLine(RULER_W - 1, 0, RULER_W - 1, self.height())

        scene_t = v.mapToScene(0, 0).y()
        scene_b = v.mapToScene(0, vph).y()
        if scene_b <= scene_t:
            return

        px_per_scene_in = vph / (scene_b - scene_t)
        px_per_ft       = px_per_scene_in * 12

        step = _nice_step(px_per_ft)
        half = step / 2

        font = QFont('Segoe UI', 7)
        painter.setFont(font)

        # Major ticks + labels
        start = math.floor(scene_t / 12 / step) * step
        ft    = start
        while ft * 12 <= scene_b + step * 12:
            py = int(v.mapFromScene(QPointF(0, ft * 12)).y())
            if -2 <= py <= self.height() + 2:
                painter.setPen(QPen(QColor('#555555'), 1))
                painter.drawLine(RULER_W // 2, py, RULER_W, py)
                painter.save()
                painter.setPen(QPen(QColor('#aaaaaa'), 1))
                painter.translate(RULER_W - 4, py - 2)
                painter.rotate(-90)
                painter.drawText(0, 0, f"{int(ft)}'")
                painter.restore()
            ft += step

        # Minor ticks
        ft = math.floor(scene_t / 12 / half) * half
        painter.setPen(QPen(QColor('#333333'), 1))
        while ft * 12 <= scene_b + half * 12:
            py = int(v.mapFromScene(QPointF(0, ft * 12)).y())
            if 0 <= py <= self.height():
                painter.drawLine(RULER_W * 3 // 4, py, RULER_W, py)
            ft += half


# ── Builder length text (CP-UI-007, CP-UI-060) ─────────────────────────────
# Folded here from lengths.py so the packaging allow-lists already ship it.
# Scene unit = 1 inch; these helpers parse and flag typed feet-and-inches.

_NUM = r'(?:\d+(?:\.\d+)?|\.\d+)'
_NUM_RE = re.compile(r'^(' + _NUM + r')$')
_FRAC_RE = re.compile(r'^(?:(' + _NUM + r')\s+)?(\d+)\s*/\s*(\d+)$')
_BARE2_RE = re.compile(r'^(\d+)\s+(' + _NUM + r')(?:\s+(\d+)\s*/\s*(\d+))?$')


def _normalise(text) -> str:
    s = str(text or '').strip().lower()
    for a, b in (('\u2032', "'"), ('\u2019', "'"), ('\u2018', "'"), ('`', "'"),
                 ('\u2033', '"'), ('\u201c', '"'), ('\u201d', '"'), ("''", '"'),
                 ('\u2013', '-'), ('\u2014', '-'), ('\u00bd', ' 1/2'),
                 ('\u00bc', ' 1/4'), ('\u00be', ' 3/4')):
        s = s.replace(a, b)
    s = re.sub(r'(?<=[\d.\s])(?:feet|foot|ft)\b\.?', "'", s)
    s = re.sub(r'(?<=[\d.\s])(?:inches|inch|in)\b\.?', '"', s)
    s = re.sub(r'\s+', ' ', s).strip()
    # 12'-6"  ->  12' 6"   (plan hyphen between feet and inches)
    s = re.sub(r"'\s*-\s*", "' ", s)
    return s


def _inches_part(s: str):
    """'6', '6 1/2', '1/2', '6.25', '' -> inches, or None."""
    s = s.strip()
    if not s:
        return 0.0
    m = _NUM_RE.match(s)
    if m:
        return float(m.group(1))
    m = _FRAC_RE.match(s)
    if m:
        den = float(m.group(3))
        if den == 0:
            return None
        whole = float(m.group(1)) if m.group(1) else 0.0
        return whole + float(m.group(2)) / den
    return None


def parse_length_in(text, allow_zero: bool = False):
    """Inches for builder length text, or None.  Zero is None unless allow_zero."""
    s = _normalise(text)
    if not s:
        return None
    if "'" in s:
        ft_txt, _, rest = s.partition("'")
        if "'" in rest or not _NUM_RE.match(ft_txt.strip()):
            return None
        rest = rest.strip()
        if rest.endswith('"'):
            rest = rest[:-1]
        if '"' in rest:
            return None
        inch = _inches_part(rest)
        if inch is None:
            return None
        total = float(ft_txt.strip()) * 12.0 + inch
    elif '"' in s:
        if not s.endswith('"'):
            return None
        body = s[:-1].strip()
        if not body or '"' in body:
            return None
        total = _inches_part(body)
        if total is None:
            return None
    else:
        total = _inches_part(s)
        if total is None:
            m = _BARE2_RE.match(s)
            if not m:
                return None
            total = float(m.group(1)) * 12.0 + float(m.group(2))
            if m.group(3):
                den = float(m.group(4))
                if den == 0:
                    return None
                total += float(m.group(3)) / den
    if not math.isfinite(total) or total < 0:
        return None
    if total == 0 and not allow_zero:
        return None
    return float(total)


def fmt_ft_in(inches: float) -> str:
    """The one plan format, 12' 6 1/4" (nearest 1/8"), from items._ft."""
    from items import _ft
    return _ft(float(inches) / 12.0)


_BAD_STYLE = 'border: 1px solid #d04040; background: #2a1414;'


def mark_length_field(widget, ok: bool, text: str = '', reason: str = '') -> None:
    """Red border and a tooltip on a rejected length; put them back when fixed."""
    if widget is None:
        return
    if widget.property('_cp_tip') is None:
        widget.setProperty('_cp_tip', widget.toolTip() or '')
    if ok:
        if widget.property('_cp_bad'):
            widget.setStyleSheet('')
            widget.setToolTip(widget.property('_cp_tip') or '')
            widget.setProperty('_cp_bad', False)
        return
    widget.setProperty('_cp_bad', True)
    widget.setStyleSheet(_BAD_STYLE)
    if reason:
        widget.setToolTip(f'{reason}\nThe old value was kept.')
        return
    widget.setToolTip(
        f'Could not read "{text}" as a length, so the old value was kept.\n'
        "Type feet and inches like 12'-6\", 12' 6 1/2\", 12 6, 6 in, or 72 (inches).")
