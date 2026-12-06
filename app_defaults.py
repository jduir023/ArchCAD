"""DennCad local defaults.

Prices, the labor rate, and the code numbers live in a JSON file under
%LOCALAPPDATA%\\DennCad so a buyer can change them without writing to
Program Files. A missing file means the same Kentucky / IRC numbers the
estimator already uses.

Set DENNCAD_DEFAULTS to a full path to read and write a different file.
Tests use that. The material and code reports do not read this file
themselves. The window applies prices after a calculation.
"""
from __future__ import annotations

import json
import math
import os
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

DISCLAIMER = (
    'These estimates and code tables are guides only. '
    'Check them against the local building code before you order or build.'
)

CODE_KEYS = (
    'ground_snow_psf',
    'frost_depth_in',
    'floor_live_psf',
    'deck_live_psf',
    'dead_load_psf',
    'soil_bearing_psf',
)

# The span tables in code_tables.py were published for these loads.
# Changing a saved number does not rewrite those tables.
TABLE_SNOW_PSF = 20
TABLE_FLOOR_LIVE_PSF = 40
TABLE_DECK_LIVE_PSF = 40
TABLE_DEAD_PSF = 10


def defaults_path() -> Path:
    override = os.environ.get('DENNCAD_DEFAULTS', '').strip()
    if override:
        return Path(override)
    base = os.environ.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
    return Path(base) / 'DennCad' / 'defaults.json'


def builtin_defaults() -> dict:
    from code_tables import KY_DEFAULTS
    return {
        'code': {key: int(KY_DEFAULTS[key]) for key in CODE_KEYS},
        'labor_rate': 0.0,
        'prices': [],
    }


def _as_int(value, fallback: int) -> int:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return fallback


# Money and hours typed by a person: "6.25", "$6.25", "1,250.00", " $ 12 ".
# Commas must be thousands groups (1,250 or 12,500.5); "1,25" is rejected
# rather than read as 125 or 1.25. Blank means 0 (no price).
_PLAIN_NUM_RE = re.compile(r'^(?:\d+(?:\.\d*)?|\.\d+)$')
_GROUPED_NUM_RE = re.compile(r'^\d{1,3}(?:,\d{3})+(?:\.\d*)?$')


def parse_number(value, *, money: bool = True) -> float:
    """A non-negative number from a cell or a saved value.

    Accepts $ (money only), thousands commas and spaces. Raises ValueError
    with a short builder-readable reason for anything else, so a typo shows
    as an error instead of silently saving 0 (CP-UI-004).
    """
    if value is None:
        return 0.0
    if isinstance(value, bool):
        raise ValueError('not a number')
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        text = str(value).strip().replace('\u00a0', '').replace(' ', '')
        if not text:
            return 0.0
        if text.startswith('-'):
            raise ValueError('cannot be negative')
        if money and text.startswith('$'):
            text = text[1:]
        elif money and text.endswith('$'):
            text = text[:-1]
        if _GROUPED_NUM_RE.match(text):
            text = text.replace(',', '')
        elif not _PLAIN_NUM_RE.match(text):
            if ',' in text:
                raise ValueError('use commas only between thousands, e.g. 1,250.00')
            raise ValueError('not a number')
        number = float(text)
    if not math.isfinite(number):
        raise ValueError('not a number')
    if number < 0:
        raise ValueError('cannot be negative')
    return number


def parse_money(value) -> float:
    """parse_number for a dollar amount ("$6.25", "1,250.00")."""
    return parse_number(value, money=True)


def _as_float(value, fallback: float) -> float:
    """Lenient reader for values already saved in defaults.json."""
    try:
        return parse_number(value)
    except (TypeError, ValueError):
        return fallback


HOURS_PER = ('line', 'unit')


def _hours_per(value) -> str:
    text = str(value or '').strip().lower()
    return 'unit' if text in ('unit', 'each', 'per unit') else 'line'


def price_row_errors(rows) -> list[str]:
    """One plain sentence per bad price row (1-based row numbers).

    A row with a price or hours but no match text is an error, not a row
    to drop silently (CP-UI-037). A fully blank row is ignored.
    """
    errors: list[str] = []
    if not isinstance(rows, list):
        return errors
    for n, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            continue
        match = str(row.get('match') or '').strip()
        unit = str(row.get('unit') or '').strip()
        price_txt = row.get('price')
        hours_txt = row.get('labor_hours')
        blank = (not match and not unit
                 and str(price_txt if price_txt is not None else '').strip() in ('', '0', '0.0', '0.00')
                 and str(hours_txt if hours_txt is not None else '').strip() in ('', '0', '0.0', '0.00'))
        if blank:
            continue
        if not match:
            errors.append(f'Row {n}: "Description contains" is empty, so the row would price nothing.')
        elif match.lstrip('=').rstrip('*').strip() == '':
            errors.append(f'Row {n}: "{match}" has no words to match.')
        try:
            parse_money(price_txt)
        except ValueError as exc:
            errors.append(f'Row {n}: unit price "{price_txt}" - {exc}.')
        try:
            parse_number(hours_txt, money=False)
        except ValueError as exc:
            errors.append(f'Row {n}: hours "{hours_txt}" - {exc}.')
    return errors


def _clean_prices(rows) -> list[dict]:
    cleaned = []
    if not isinstance(rows, list):
        return cleaned
    for row in rows:
        if not isinstance(row, dict):
            continue
        match = str(row.get('match') or '').strip()
        if not match:
            continue
        cleaned.append({
            'match': match,
            'unit': str(row.get('unit') or '').strip(),
            'price': _as_float(row.get('price'), 0.0),
            'labor_hours': _as_float(row.get('labor_hours'), 0.0),
            'hours_per': _hours_per(row.get('hours_per')),
        })
    return cleaned


def load_defaults(path: Path | None = None) -> dict:
    """Return saved defaults, or the built-in Kentucky numbers."""
    base = builtin_defaults()
    target = Path(path) if path else defaults_path()
    try:
        raw = json.loads(target.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return base
    if not isinstance(raw, dict):
        return base
    code_in = raw.get('code') if isinstance(raw.get('code'), dict) else {}
    for key in CODE_KEYS:
        base['code'][key] = _as_int(code_in.get(key), base['code'][key])
    base['labor_rate'] = _as_float(raw.get('labor_rate'), 0.0)
    base['prices'] = _clean_prices(raw.get('prices'))
    return base


def save_defaults(data: dict, path: Path | None = None) -> Path:
    target = Path(path) if path else defaults_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = load_defaults(target)
    if isinstance(data, dict):
        code_in = data.get('code') if isinstance(data.get('code'), dict) else {}
        for key in CODE_KEYS:
            if key in code_in:
                payload['code'][key] = _as_int(code_in.get(key), payload['code'][key])
        if 'labor_rate' in data:
            payload['labor_rate'] = _as_float(data.get('labor_rate'), 0.0)
        if 'prices' in data:
            errors = price_row_errors(data.get('prices'))
            if errors:
                # Never save a typo as $0 (CP-UI-004 / CP-UI-037).
                raise ValueError('\n'.join(errors))
            payload['prices'] = _clean_prices(data.get('prices'))
    target.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    return target


def span_table_note(ky: dict) -> str:
    """Warn when saved loads are not the loads the span tables were published for.

    The tables themselves stay as printed. This note is the only change.
    """
    if not ky:
        return ''

    def same(key: str, expected: int) -> bool:
        return abs(float(ky.get(key, expected)) - expected) < 0.01

    if (same('ground_snow_psf', TABLE_SNOW_PSF)
            and same('floor_live_psf', TABLE_FLOOR_LIVE_PSF)
            and same('deck_live_psf', TABLE_DECK_LIVE_PSF)
            and same('dead_load_psf', TABLE_DEAD_PSF)):
        return ''
    species = str(ky.get('lumber_species') or 'SP').strip() or 'SP'
    grade = f'{species} #2'
    from estimator import IRC_EDITION, RAFTER_CITE
    return (
        'Span tables stay the published IRC numbers '
        f'({IRC_EDITION} {RAFTER_CITE}, 20 psf roof live load, {grade}). '
        'Check this load against the local code.'
    )


def money_round(value) -> float:
    """Round to cents, half up (the way a supplier invoice rounds)."""
    return float(Decimal(str(float(value or 0))).quantize(Decimal('0.01'), ROUND_HALF_UP))


def _match_core(text: str) -> tuple[str, bool, bool]:
    """(words, exact, prefix) for a price row's match text."""
    t = str(text or '').strip()
    exact = t.startswith('=')
    if exact:
        t = t[1:].strip()
    prefix = (not exact) and t.endswith('*')
    if prefix:
        t = t.rstrip('*').strip()
    return t, exact, prefix


def match_pattern(text: str):
    """Compiled pattern for one price row, or None for an empty row.

    Whole words, not any text inside a description (CP-UI-005):
      'stud'  matches '2x4 stud x 8'' and 'studs', not 'studding'.
      '2x4'   matches '2x4 stud x 8'', not '2x6'; for every 2x size use '2x*'.
      '2x*'   a trailing * matches the start of a word: 2x4, 2x6, 2x10.
      '=text' the whole description, exactly (any case, spaces folded).
    """
    core, exact, prefix = _match_core(text)
    if not core:
        return None
    words = [re.escape(w) for w in core.split()]
    body = r'\s+'.join(words)
    if exact:
        return re.compile(r'^\s*' + body + r'\s*$', re.I)
    tail = ''
    if not prefix:
        if core[-1].isalpha():
            tail = r'(?:s|es)?'     # plural: shingle -> shingles
        tail += r'(?![A-Za-z0-9])'
    return re.compile(r'(?<![A-Za-z0-9])' + body + tail, re.I)


def match_rank(text: str) -> tuple:
    """Specificity of a row: an exact row first, then the longest words."""
    core, exact, prefix = _match_core(text)
    return (1 if exact else 0, 0 if prefix else 1, len(core))


def best_price_row(description: str, unit: str, rows) -> dict | None:
    """The price row for one material line, or None.

    The most specific matching row wins (exact, then whole word over
    prefix, then the longest text); equal rows keep list order. A unit on
    the row limits the match to lines in that unit.
    """
    best = None
    best_rank = None
    for row in rows or []:
        pat = match_pattern(str(row.get('match') or ''))
        if pat is None or not pat.search(str(description or '')):
            continue
        r_unit = str(row.get('unit') or '').strip()
        if r_unit and r_unit.casefold() != str(unit or '').casefold():
            continue
        rank = match_rank(str(row.get('match') or ''))
        if best is None or rank > best_rank:
            best, best_rank = row, rank
    return best


def count_matches(rows, lines) -> list[int]:
    """How many of these material lines each price row prices (CP-UI-018)."""
    counts = [0] * len(rows or [])
    index = {id(r): i for i, r in enumerate(rows or [])}
    for ln in lines or []:
        row = best_price_row(getattr(ln, 'description', ''), getattr(ln, 'unit', ''), rows)
        if row is not None:
            counts[index[id(row)]] += 1
    return counts


def apply_prices(report, defaults: dict | None = None) -> None:
    """Attach a unit price and labor hours to matching lines.

    Each line takes its most specific matching row (see best_price_row).
    A row's hours are for the whole line unless the row says per unit, in
    which case they are multiplied by the purchase quantity (CP-UI-036). A
    grouped door/window line (labor_per_unit) always takes its hours per
    unit: it stands for N units that were N lines before CP-UI-050.
    line.price_match keeps the row text so the list can show which row
    priced the line. An empty price list changes nothing except storing a
    zero labor rate on the report.
    """
    data = defaults if defaults is not None else load_defaults()
    rows = data.get('prices') or []
    rate = _as_float(data.get('labor_rate'), 0.0)
    report.labor_rate = rate
    for line in report.lines:
        line.unit_price = 0.0
        line.labor_hours = 0.0
        line.price_match = ''
        row = best_price_row(line.description, line.unit, rows)
        if row is None:
            continue
        line.unit_price = _as_float(row.get('price'), 0.0)
        hours = _as_float(row.get('labor_hours'), 0.0)
        if hours and (_hours_per(row.get('hours_per')) == 'unit'
                      or getattr(line, 'labor_per_unit', False)):
            qty_fn = getattr(line, 'purchase_qty', None)
            qty = qty_fn() if callable(qty_fn) else float(line.qty)
            hours = hours * qty
        line.labor_hours = hours
        line.price_match = str(row.get('match') or '').strip()
