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
import os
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


def _as_float(value, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    if number < 0:
        return fallback
    return number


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
    return (
        'Span tables stay the published IRC numbers '
        f'(2021 IRC R802.4.1(1), 20 psf roof live load, {grade}). '
        'Check this load against the local code.'
    )


def apply_prices(report, defaults: dict | None = None) -> None:
    """Attach a unit price and labor hours to matching lines.

    The first row whose text is contained in the description wins.
    A unit on the row limits the match. Hours are for that line, not
    multiplied by the quantity. An empty price list changes nothing
    except storing a zero labor rate on the report.
    """
    data = defaults if defaults is not None else load_defaults()
    rows = data.get('prices') or []
    rate = _as_float(data.get('labor_rate'), 0.0)
    report.labor_rate = rate
    for line in report.lines:
        line.unit_price = 0.0
        line.labor_hours = 0.0
        desc = line.description.casefold()
        for row in rows:
            match = str(row.get('match') or '').strip()
            if not match or match.casefold() not in desc:
                continue
            unit = str(row.get('unit') or '').strip()
            if unit and unit.casefold() != str(line.unit).casefold():
                continue
            line.unit_price = _as_float(row.get('price'), 0.0)
            line.labor_hours = _as_float(row.get('labor_hours'), 0.0)
            break
