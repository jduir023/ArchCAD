"""Feet-and-inch text for builders (CP-UI-007, CP-UI-060).

parse_length_in() reads what a builder types into a length box:

    12'-6"   12' 6"   12'6   12' 6   12 6   12ft 6in   12 ft 6 in
    6in   6 in   6"   6 1/2"   3/4"   12'-6 1/2"   10' 6''   12.5'   72

and returns inches, or None when the text is not a length.  A bare number
is inches; two bare numbers ("12 6") are feet then inches.  The hyphen
between feet and inches (12'-6") is the usual plan notation, not a minus.
"""
from __future__ import annotations

import math
import re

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


def mark_length_field(widget, ok: bool, text: str = '') -> None:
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
    widget.setToolTip(
        f'Could not read "{text}" as a length, so the old value was kept.\n'
        "Type feet and inches like 12'-6\", 12' 6 1/2\", 12 6, 6 in, or 72 (inches).")
