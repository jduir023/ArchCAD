"""
code_tables.py - 2024 IRC structural lookup tables and helpers.

Code basis: the national model code, 2024 IRC (owner 2026-12-06; edition
and section names live in irc2024_tables). Where a table here was
transcribed from an earlier printing, the 2024 table number is the one used
in every cite; GC confirms the cell values against the 2024 print.
Regional load defaults (central Kentucky, Louisville / Lexington area):
  Ground snow load : 20 psf
  Frost depth      : 24 in default and floor (irc2024_tables.DEFAULT_FROST_DEPTH_IN,
                     owner 2026-12-06; confirm local, may require deeper, R403.1.4.1)
  Wind speed       : 90 mph, Exposure B
  Seismic category : A / B
"""
from __future__ import annotations

from irc2024_tables import DEFAULT_FROST_DEPTH_IN, FOOTING_MIN_DEPTH_IN

# ── Regional defaults ─────────────────────────────────────────────────────────

KY_DEFAULTS: dict = {
    "ground_snow_psf":  20,
    "frost_depth_in":   DEFAULT_FROST_DEPTH_IN,   # B3 GC 14:53: 24 in floor (was 12 at 14:27)
    "floor_live_psf":   40,   # living areas, IRC R502.3.2
    "deck_live_psf":    40,   # IRC R507
    "dead_load_psf":    10,
    "soil_bearing_psf": 1500, # conservative default (lb/ft2)
}

# ── Lumber species ───────────────────────────────────────────────────────────
# The project setting ky['lumber_species'] is one of SP, DF-L, HF, SPF.
# Every span table below is keyed by species. A species that is missing or
# not recognised reads the most conservative column (smallest span per cell).

LUMBER_SPECIES: tuple = ('SP', 'DF-L', 'HF', 'SPF')
LUMBER_SPECIES_NAMES: dict = {
    'SP': 'Southern pine',
    'DF-L': 'Douglas fir-larch',
    'HF': 'Hem-fir',
    'SPF': 'Spruce-pine-fir',
}
_SPECIES_ALIASES: dict = {
    'sp': 'SP', 'syp': 'SP', 'southern pine': 'SP', 'southern yellow pine': 'SP',
    'df-l': 'DF-L', 'dfl': 'DF-L', 'df': 'DF-L', 'douglas fir': 'DF-L',
    'douglas fir-larch': 'DF-L', 'douglas fir larch': 'DF-L',
    'hf': 'HF', 'hem-fir': 'HF', 'hem fir': 'HF', 'hemfir': 'HF',
    'spf': 'SPF', 'spruce-pine-fir': 'SPF', 'spruce pine fir': 'SPF',
}


def normalize_species(value) -> str | None:
    """'SP' | 'DF-L' | 'HF' | 'SPF', or None when missing or not recognised."""
    if value is None:
        return None
    text = ' '.join(str(value).replace('_', ' ').strip().lower().split())
    if not text:
        return None
    return _SPECIES_ALIASES.get(text) or _SPECIES_ALIASES.get(text.replace(' ', '-'))


def ft_in_to_ft(text: str) -> float:
    """'9-11' (ft-in) -> feet rounded DOWN to 0.01 ft: 9.91."""
    ft, inch = str(text).split('-')
    total_in = int(ft) * 12 + int(inch)
    return (total_in * 100 // 12) / 100.0


def ft_in_to_in(text: str) -> float:
    """'3-4' (ft-in) -> inches: 40."""
    ft, inch = str(text).split('-')
    return float(int(ft) * 12 + int(inch))


def _build_span_table(rows: dict, keys: tuple) -> dict:
    """{size: (ft-in, ...)} + spacing keys -> {size: {spacing: feet}}."""
    return {size: {k: ft_in_to_ft(v) for k, v in zip(keys, vals)}
            for size, vals in rows.items()}


def conservative_span_table(by_species: dict) -> dict:
    """Smallest span per size and spacing across every species in the table."""
    out: dict = {}
    for tab in by_species.values():
        for size, cols in tab.items():
            dst = out.setdefault(size, {})
            for k, v in cols.items():
                dst[k] = min(v, dst.get(k, v))
    return out


def span_table_for(by_species: dict, species) -> dict:
    """The table for one species, or the most conservative one when the
    species is missing or not recognised."""
    sp = normalize_species(species)
    if sp is not None and sp in by_species:
        return by_species[sp]
    return conservative_span_table(by_species)


# ── Deck joist spans - IRC Table R507.6 (2021) ───────────────────────────────
# 40 psf live load row, No. 2 grade, wet service, L/360 at the main span,
# no cantilever. Southern pine has its own row; Douglas fir-larch, Hem-fir and
# Spruce-pine-fir share one row. Spacing 12, 16, 24 in. o.c. (ft-in below,
# stored as feet rounded down to 0.01).
# {joist_size: {spacing_in: max_span_ft_decimal}}

_DECK_JOIST_FTIN_SP = {
    "2x6":  ('9-11', '9-0',  '7-7'),
    "2x8":  ('13-1', '11-10', '9-8'),
    "2x10": ('16-2', '14-0', '11-5'),
    "2x12": ('18-0', '16-6', '13-6'),
}
_DECK_JOIST_FTIN_DFHFSPF = {
    "2x6":  ('9-6',  '8-4',  '6-10'),
    "2x8":  ('12-6', '11-1', '9-1'),
    "2x10": ('15-8', '13-7', '11-1'),
    "2x12": ('18-0', '15-9', '12-10'),
}
_DECK_KEYS = (12, 16, 24)

DECK_JOIST_SPANS_BY_SPECIES: dict = {
    'SP':   _build_span_table(_DECK_JOIST_FTIN_SP, _DECK_KEYS),
    'DF-L': _build_span_table(_DECK_JOIST_FTIN_DFHFSPF, _DECK_KEYS),
    'HF':   _build_span_table(_DECK_JOIST_FTIN_DFHFSPF, _DECK_KEYS),
    'SPF':  _build_span_table(_DECK_JOIST_FTIN_DFHFSPF, _DECK_KEYS),
}
# LEGACY Southern pine table the takeoff (MaterialEstimator) sizes deck joists
# from; kept unchanged so takeoff lines do not move. It was rounded to 0.1 ft
# and a few cells are up to 0.04 ft above the exact ft-in value (2x6 @ 24 in.
# 7.6 vs 7-7; 2x8 @ 12 in. 13.1 vs 13-1; 2x10 @ 12 in. 16.2 vs 16-2). The Code
# Check reads DECK_JOIST_SPANS_BY_SPECIES instead.
DECK_JOIST_SPANS: dict[str, dict[int, float]] = {
    "2x6":  {12: 9.9,  16: 9.0,  24: 7.6},
    "2x8":  {12: 13.1, 16: 11.8, 24: 9.7},
    "2x10": {12: 16.2, 16: 14.0, 24: 11.4},
    "2x12": {12: 18.0, 16: 16.5, 24: 13.5},
}

# ── Deck joist cantilevers - IRC Table R507.6 (2021), 40 psf live load ────────
# Maximum cantilever (inches) by joist back span (4, 6, 8, 10, 12, 14, 16, 18 ft).
# None is NP (not permitted). No. 2 grade, wet service, L/delta = 180 at the
# cantilever with a 220 lb point load at the end (footnotes a, b, d). Southern
# pine has its own row; Douglas fir-larch, Hem-fir and Spruce-pine-fir share
# one row (footnote e, incising factor included). Interpolation is allowed;
# extrapolation is not (footnote g, item 7). AWC DCA6 is not used: this IRC
# table already covers SP, DF-L, HF and SPF at 40 psf LL.
# Source: 2021 IRC Table R507.6 (UpCodes, Virginia Residential Code 2021 ch. 5).

DECK_JOIST_CANTILEVER_BACKSPANS_FT: tuple = (4, 6, 8, 10, 12, 14, 16, 18)
_DECK_CANT_FTIN = {
    'SP': {
        "2x6":  ('1-0', '1-6', '1-5', None, None, None, None, None),
        "2x8":  ('1-0', '1-6', '2-0', '2-6', '2-3', None, None, None),
        "2x10": ('1-0', '1-6', '2-0', '2-6', '3-0', '3-4', '3-4', None),
        "2x12": ('1-0', '1-6', '2-0', '2-6', '3-0', '3-6', '4-0', '4-1'),
    },
    'DF-L': {
        "2x6":  ('1-0', '1-6', '1-4', None, None, None, None, None),
        "2x8":  ('1-0', '1-6', '2-0', '2-3', '2-0', None, None, None),
        "2x10": ('1-0', '1-6', '2-0', '2-6', '3-0', '3-3', None, None),
        "2x12": ('1-0', '1-6', '2-0', '2-6', '3-0', '3-6', '3-11', '3-11'),
    },
}
_DECK_CANT_FTIN['HF'] = _DECK_CANT_FTIN['SPF'] = _DECK_CANT_FTIN['DF-L']


def _build_cantilever_table(rows: dict) -> dict:
    out: dict = {}
    for size, vals in rows.items():
        out[size] = {
            k: (None if v is None else ft_in_to_in(v))
            for k, v in zip(DECK_JOIST_CANTILEVER_BACKSPANS_FT, vals)
        }
    return out


DECK_JOIST_CANTILEVER_BY_SPECIES: dict = {
    sp: _build_cantilever_table(rows) for sp, rows in _DECK_CANT_FTIN.items()
}


def conservative_cantilever_table(by_species: dict) -> dict:
    """Smallest permitted cantilever per size and back span; NP if any is NP."""
    out: dict = {}
    for tab in by_species.values():
        for size, cols in tab.items():
            dst = out.setdefault(size, {})
            for k, v in cols.items():
                if k not in dst:
                    dst[k] = v
                elif v is None or dst[k] is None:
                    dst[k] = None
                else:
                    dst[k] = min(v, dst[k])
    return out


def cantilever_table_for(species) -> dict:
    """Table R507.6 40 psf cantilevers for one species, or the conservative one."""
    sp = normalize_species(species)
    if sp is not None and sp in DECK_JOIST_CANTILEVER_BY_SPECIES:
        return DECK_JOIST_CANTILEVER_BY_SPECIES[sp]
    return conservative_cantilever_table(DECK_JOIST_CANTILEVER_BY_SPECIES)


def _cantilever_at(cols: dict, backspan_ft: float) -> float | None:
    """Inches at this back span, interpolated; None if NP or past the table."""
    if backspan_ft <= 0:
        return None
    for k, v in cols.items():
        if abs(float(k) - backspan_ft) < 1e-9:
            return v
    numeric = sorted((float(k), v) for k, v in cols.items() if v is not None)
    if not numeric:
        return None
    keys = [k for k, _ in numeric]
    if backspan_ft < keys[0] - 1e-9 or backspan_ft > keys[-1] + 1e-9:
        return None
    lo = max(k for k in keys if k <= backspan_ft + 1e-9)
    hi = min(k for k in keys if k >= backspan_ft - 1e-9)
    for k, v in cols.items():
        if lo < float(k) < hi and v is None:
            return None
    by = dict(numeric)
    if abs(hi - lo) < 1e-12:
        return by[lo]
    t = (backspan_ft - lo) / (hi - lo)
    return by[lo] + t * (by[hi] - by[lo])


def max_deck_cantilever_in(joist_size: str, backspan_ft: float,
                           species=None) -> float | None:
    """Max deck-joist cantilever in inches from Table R507.6 (40 psf LL).

    species is SP, DF-L, HF or SPF; None (or anything not recognised) reads
    the most conservative column. Returns None when the table says NP or the
    back span is outside the tabulated range (no extrapolation)."""
    book = cantilever_table_for(species)
    cols = book.get(joist_size)
    if not cols:
        return None
    return _cantilever_at(cols, backspan_ft)


# LEGACY single cap the takeoff (MaterialEstimator._add_cantilever) uses,
# Southern Pine, inches. Kept unchanged so takeoff lines and pinned digests
# do not move. It is not the full R507.6 back-span table (2x6 and 2x8 are
# below the row maximum; 2x12 is 4-0 not 4-1; it does not tighten short
# back spans). The Code Check reads DECK_JOIST_CANTILEVER_BY_SPECIES instead.
DECK_JOIST_CANTILEVER: dict[str, float] = {
    "2x6":  12.0,
    "2x8":  24.0,
    "2x10": 40.0,
    "2x12": 48.0,
}

# ── Floor joist spans - IRC Table R502.3.1(2) (2021) ─────────────────────────
# Residential living areas, 40 psf live load, 10 psf dead load, L/360,
# No. 2 grade. Keys 12, 16, 19 (= 19.2), 24 in. o.c. By species (ft-in below).

_FLOOR_KEYS = (12, 16, 19, 24)
_FLOOR_JOIST_FTIN = {
    'DF-L': {
        "2x6":  ('10-9', '9-9', '9-2', '8-3'),
        "2x8":  ('14-2', '12-9', '11-8', '10-5'),
        "2x10": ('18-0', '15-7', '14-3', '12-9'),
        "2x12": ('20-11', '18-1', '16-6', '14-9'),
    },
    'HF': {
        "2x6":  ('10-0', '9-1', '8-7', '7-11'),
        "2x8":  ('13-2', '12-0', '11-3', '10-2'),
        "2x10": ('16-10', '15-2', '13-10', '12-5'),
        "2x12": ('20-4', '17-7', '16-1', '14-4'),
    },
    'SP': {
        "2x6":  ('10-3', '9-4', '8-6', '7-7'),
        "2x8":  ('13-6', '11-10', '10-10', '9-8'),
        "2x10": ('16-2', '14-0', '12-10', '11-5'),
        "2x12": ('19-1', '16-6', '15-1', '13-6'),
    },
    'SPF': {
        "2x6":  ('10-3', '9-4', '8-9', '8-1'),
        "2x8":  ('13-6', '12-3', '11-6', '10-3'),
        "2x10": ('17-3', '15-5', '14-1', '12-7'),
        "2x12": ('20-7', '17-10', '16-3', '14-7'),
    },
}
FLOOR_JOIST_SPANS_BY_SPECIES: dict = {
    sp: _build_span_table(rows, _FLOOR_KEYS) for sp, rows in _FLOOR_JOIST_FTIN.items()
}

# LEGACY floor table, kept unchanged because the takeoff and the dock presets
# size floor joists from it (min_floor_joist with no species). Its values do
# NOT match any No. 2 column of Table R502.3.1(2): they equal the Douglas
# fir-larch Select Structural column (2x6 @ 12 in. = 11-4, 2x8 15-0, 2x10
# 19-1, 2x12 23-3). The Code Check uses FLOOR_JOIST_SPANS_BY_SPECIES instead.

FLOOR_JOIST_SPANS: dict[str, dict[int, float]] = {
    "2x6":  {12: 11.4, 16: 10.4, 19: 9.9,  24: 9.0},
    "2x8":  {12: 15.0, 16: 13.7, 19: 12.9, 24: 11.8},
    "2x10": {12: 19.2, 16: 17.5, 19: 16.5, 24: 15.1},
    "2x12": {12: 23.3, 16: 21.2, 19: 20.0, 24: 18.4},
}

# ── Deck beam spans - IRC Table R507.5(1)  ───────────────────────────────────
# Southern Pine #2, 40 psf LL, Dead = 10 psf
# {beam_spec: {joist_span_ft(nominal): max_beam_span_ft}}
# beam_spec examples: "1-2x8", "2-2x10", "3-2x12"
# joist_span keys are the effective deck joist span (use nearest >= key)

DECK_BEAM_SPANS: dict[str, dict[int, float]] = {
    "1-2x6":  {6: 5.6,  8: 4.9,  10: 4.4, 12: 4.0, 14: 3.7, 16: 3.4},
    "1-2x8":  {6: 7.2,  8: 6.2,  10: 5.6, 12: 5.1, 14: 4.7, 16: 4.4},
    "1-2x10": {6: 8.8,  8: 7.6,  10: 6.9, 12: 6.3, 14: 5.8, 16: 5.4},
    "1-2x12": {6: 10.2, 8: 8.9,  10: 7.9, 12: 7.3, 14: 6.8, 16: 6.3},
    "2-2x8":  {6: 11.4, 8: 10.0, 10: 9.1, 12: 8.4, 14: 7.7, 16: 7.2},
    "2-2x10": {6: 14.3, 8: 12.4, 10: 11.1,12: 10.2,14: 9.5, 16: 8.9},
    "2-2x12": {6: 16.8, 8: 14.6, 10: 13.1,12: 12.0,14: 11.2,16: 10.4},
    "3-2x8":  {6: 14.2, 8: 12.5, 10: 11.4,12: 10.5,14: 9.7, 16: 9.1},
    "3-2x10": {6: 18.1, 8: 15.7, 10: 14.2,12: 13.0,14: 12.1,16: 11.3},
    "3-2x12": {6: 21.2, 8: 18.4, 10: 16.6,12: 15.2,14: 14.1,16: 13.2},
}

# ── Rafter spans - 2021 IRC Table R802.4.1(1) ────────────────────────────────
# Southern Pine #2, roof live load 20 psf, dead load 10 psf, ceiling NOT
# attached to rafters, L/delta = 180. Horizontal projection, decimal feet
# converted from the tabulated feet-inches and rounded down to 0.01 ft.
# There is no 20 psf ground-snow rafter table in the 2021 IRC; snow tables
# start at 30 psf (Table R802.4.1(3)). Kentucky's 20 psf ground snow is
# therefore read from this roof-live-load table.
# Key 19 is the 19.2" o.c. column. 2x12 at 12" o.c. is Note b (span exceeds
# 26 ft); stored as 26.0 so a run past 26 ft is 2x12+.
# {rafter_size: {spacing_in: max_rafter_span_ft_horizontal}}

_RAFTER_FTIN = {
    # (2x4, 2x6, 2x8, 2x10, 2x12) at 12, 16, 19.2, 24 in. o.c.; Note b -> 26-0
    'SP': {
        12: ('10-4', '15-7', '19-8', '23-5', '26-0'),
        16: ('9-0',  '13-6', '17-1', '20-3', '23-10'),
        19: ('8-2',  '12-3', '15-7', '18-6', '21-9'),
        24: ('7-4',  '11-0', '13-11', '16-6', '19-6'),
    },
    'DF-L': {
        12: ('10-10', '16-10', '21-4', '26-0', '26-0'),
        16: ('9-10', '14-7', '18-5', '22-6', '26-0'),
        19: ('9-1',  '13-3', '16-10', '20-7', '23-10'),
        24: ('8-2',  '11-11', '15-1', '18-5', '21-4'),
    },
    'HF': {
        12: ('10-1', '15-11', '20-8', '25-3', '26-0'),
        16: ('9-2',  '14-2', '17-11', '21-11', '25-5'),
        19: ('8-8',  '12-11', '16-4', '20-0', '23-2'),
        24: ('7-11', '11-7', '14-8', '17-10', '20-9'),
    },
    'SPF': {
        12: ('10-4', '16-3', '21-0', '25-8', '26-0'),
        16: ('9-5',  '14-4', '18-2', '22-3', '25-9'),
        19: ('8-10', '13-1', '16-7', '20-3', '23-6'),
        24: ('8-0',  '11-9', '14-10', '18-2', '21-0'),
    },
}


def _build_rafter_tables() -> dict:
    sizes = ("2x4", "2x6", "2x8", "2x10", "2x12")
    out: dict = {}
    for sp, by_spacing in _RAFTER_FTIN.items():
        tab: dict = {s: {} for s in sizes}
        for spacing, vals in by_spacing.items():
            for size, v in zip(sizes, vals):
                tab[size][spacing] = ft_in_to_ft(v)
        out[sp] = tab
    return out


# Table R802.4.1(1), No. 2 grade, 10 psf dead load, 20 psf roof live load,
# ceiling not attached, L/180.
RAFTER_SPANS_BY_SPECIES: dict = _build_rafter_tables()
# The takeoff sizes rafters for Southern pine.
RAFTER_SPANS: dict[str, dict[int, float]] = RAFTER_SPANS_BY_SPECIES['SP']

# ── Footing sizes - IRC Table R507.3.1  ──────────────────────────────────────
# 1500 psf soil bearing, 40 psf live + snow load
# Minimum ROUND footing diameter in inches by tributary area (ft2)
# (tributary area = supported deck area per post)

FOOTING_DIA_BY_TRIB: list[tuple[float, int]] = [
    (20,  8),
    (40,  12),
    (60,  14),
    (80,  16),
    (100, 18),
    (120, 20),
    (140, 22),
    (160, 24),
    (180, 26),
    (200, 28),
]

# ── Post max heights - IRC Table R507.4  ─────────────────────────────────────
# Measured from underside of beam to top of footing

POST_MAX_HEIGHTS: dict[str, float] = {
    "4x4": 8.0,
    "4x6": 8.0,
    "6x6": 14.0,
    "8x8": 14.0,
}

# ── Header sizes - IRC R602.7 (load-bearing, 1-story)  ───────────────────────
# {max_opening_width_in: header_size}
HEADER_SIZES: list[tuple[int, str]] = [
    (48,  "2x6"),
    (72,  "2x8"),
    (96,  "2x10"),
    (144, "2x12"),
]

# ── Lumber actual dimensions (nominal → actual in inches)  ───────────────────
NOMINAL_TO_ACTUAL: dict[str, tuple[float, float]] = {
    "2x4":  (1.5, 3.5),
    "2x6":  (1.5, 5.5),
    "2x8":  (1.5, 7.25),
    "2x10": (1.5, 9.25),
    "2x12": (1.5, 11.25),
    "4x4":  (3.5, 3.5),
    "4x6":  (3.5, 5.5),
    "6x6":  (5.5, 5.5),
    "8x8":  (7.5, 7.5),
}


# ── Lookup helpers ─────────────────────────────────────────────────────────────

def _nearest_spacing(table: dict[int, float], spacing_in: float) -> int:
    """Smallest tabulated spacing that is still at least the actual spacing.

    A wider column allows a shorter span, so this is the safe side of the
    table. Exact matches stay on their own column. If the actual spacing is
    wider than every column, the widest column is returned and the caller
    treats the span as past the table.
    """
    wider = [k for k in table if k + 1e-6 >= spacing_in]
    if wider:
        return min(wider)
    return max(table, default=0)


def _spacing_covered(table: dict[int, float], spacing_in: float) -> int | None:
    """Column to read, or None when the spacing is wider than the table."""
    if not table or spacing_in > max(table) + 1e-6:
        return None
    return _nearest_spacing(table, spacing_in)


def _min_size(book: dict, sizes: tuple, span_ft: float, spacing_in: float) -> str:
    for size in sizes:
        table = book[size]
        key = _spacing_covered(table, spacing_in)
        if key is None:
            return "2x12+"
        if table[key] >= span_ft:
            return size
    return "2x12+"  # exceeds tables: engineer required


def min_deck_joist(span_ft: float, spacing_in: float, species='legacy') -> str:
    """Smallest deck joist size for span/spacing.

    species='legacy' (the default) reads DECK_JOIST_SPANS, the Southern pine
    table the takeoff and presets were built on. Any other value reads Table
    R507.6 for that species: SP, DF-L, HF or SPF (None, or anything not
    recognised, reads the most conservative column).
    Returns '2x12+' if the span or spacing is past the table."""
    if isinstance(species, str) and species == 'legacy':
        book = DECK_JOIST_SPANS
    else:
        book = span_table_for(DECK_JOIST_SPANS_BY_SPECIES, species)
    return _min_size(book, ("2x6", "2x8", "2x10", "2x12"), span_ft, spacing_in)


def min_floor_joist(span_ft: float, spacing_in: float, species='legacy') -> str:
    """Smallest floor joist size for span/spacing.

    species='legacy' (the default) reads FLOOR_JOIST_SPANS, the table the
    takeoff and presets were built on. Any other value reads Table
    R502.3.1(2) No. 2 for that species (None = most conservative)."""
    if isinstance(species, str) and species == 'legacy':
        book = FLOOR_JOIST_SPANS
    else:
        book = span_table_for(FLOOR_JOIST_SPANS_BY_SPECIES, species)
    return _min_size(book, ("2x6", "2x8", "2x10", "2x12"), span_ft, spacing_in)


def min_deck_beam(joist_span_ft: float, beam_span_ft: float) -> str:
    """Return smallest IRC-compliant deck beam spec for given joist/beam spans."""
    # Round joist span up to nearest table key
    joist_keys = (6, 8, 10, 12, 14, 16)
    eff_joist = next((k for k in joist_keys if k >= joist_span_ft), 16)

    for spec in (
        "1-2x6", "1-2x8", "1-2x10", "1-2x12",
        "2-2x8", "2-2x10", "2-2x12",
        "3-2x8", "3-2x10", "3-2x12",
    ):
        row = DECK_BEAM_SPANS[spec]
        if eff_joist in row and row[eff_joist] >= beam_span_ft:
            return spec
    return "3-2x12+"


# -- IRC 2021 Table R507.5(1): deck beam spans, 40 psf live load (r11) ---------
# 2021 R507.5 sends wood deck beams to Tables R507.5(1) through R507.5(4).
# This is the 40 psf live-load table, R507.5(1). Tables R507.5(2)/(3)/(4) are
# the 50/60/70 psf ground-snow tables and are not stored here.
#
# Source: 2021 IRC chapter 5, Table R507.5(1), as published at
#   https://up.codes/viewer/virginia/irc-2021/chapter/5/floors
# (read 2026-11-28; every value below was parsed from that text, 36 rows x 7
# joist-span columns) and cross-read against joistspan.com/deck-beams
# (2021 IRC Table R507.5(1)): 252 cells, no differences. Nothing was left
# out of the 40 psf table.
#
# Layout: each row is (plies, size) -> max beam span in inches at effective
# joist spans 6, 8, 10, 12, 14, 16 and 18 ft. Three species groups: Southern
# pine; Douglas fir-larch / hem-fir / spruce-pine-fir (one shared row, table
# note g, incising factor included); and Redwood / Western cedars / Ponderosa
# pine / Red pine (table note h, incising factor not included). No. 2 grade,
# wet service factor included, dead load 10 psf, L/delta = 360 at the main
# span. Table note 1: interpolation is permitted, extrapolation is not.
#
# DECK_BEAM_SPANS / min_deck_beam above are a separate, legacy table used by
# the takeoff. They do not match Table R507.5(1) (see tests/test_cp_r11.py)
# and are left unchanged.
DECK_BEAM_R507_5_JOIST_FT = (6, 8, 10, 12, 14, 16, 18)
DECK_BEAM_R507_5_SPANS_IN = {
    'SP': {
        (1, '2x6'): (55, 48, 43, 39, 36, 34, 32),  # 4-7 4-0 3-7 3-3 3-0 2-10 2-8
        (1, '2x8'): (71, 61, 55, 50, 46, 43, 41),  # 5-11 5-1 4-7 4-2 3-10 3-7 3-5
        (1, '2x10'): (84, 72, 65, 59, 55, 51, 48),  # 7-0 6-0 5-5 4-11 4-7 4-3 4-0
        (1, '2x12'): (99, 85, 76, 70, 65, 60, 57),  # 8-3 7-1 6-4 5-10 5-5 5-0 4-9
        (2, '2x6'): (83, 71, 64, 58, 54, 51, 48),  # 6-11 5-11 5-4 4-10 4-6 4-3 4-0
        (2, '2x8'): (105, 91, 81, 74, 69, 64, 60),  # 8-9 7-7 6-9 6-2 5-9 5-4 5-0
        (2, '2x10'): (124, 108, 96, 88, 81, 76, 72),  # 10-4 9-0 8-0 7-4 6-9 6-4 6-0
        (2, '2x12'): (146, 127, 113, 103, 96, 89, 84),  # 12-2 10-7 9-5 8-7 8-0 7-5 7-0
        (3, '2x6'): (102, 89, 80, 73, 68, 63, 59),  # 8-6 7-5 6-8 6-1 5-8 5-3 4-11
        (3, '2x8'): (131, 114, 102, 93, 86, 80, 76),  # 10-11 9-6 8-6 7-9 7-2 6-8 6-4
        (3, '2x10'): (156, 134, 120, 110, 102, 95, 90),  # 13-0 11-2 10-0 9-2 8-6 7-11 7-6
        (3, '2x12'): (183, 159, 142, 129, 120, 112, 106),  # 15-3 13-3 11-10 10-9 10-0 9-4 8-10
    },
    'DF-L/HF/SPF': {
        (1, '2x6'): (49, 42, 36, 32, 29, 27, 25),  # 4-1 3-6 3-0 2-8 2-5 2-3 2-1
        (1, '2x8'): (66, 56, 48, 42, 38, 35, 33),  # 5-6 4-8 4-0 3-6 3-2 2-11 2-9
        (1, '2x10'): (80, 70, 61, 54, 49, 45, 42),  # 6-8 5-10 5-1 4-6 4-1 3-9 3-6
        # DF-L/HF/SPF 1-2x12 at 16 and 18 ft: 3-9 and 3-6, the same as 1-2x10 and
        # below its own 5-0 at 14 ft. UNVERIFIED against the ICC print (the free
        # view at codes.iccsafe.org returned 403 to this tool) and against AWC
        # DCA6. Every web copy checked prints it this way (UpCodes state adoptions,
        # joistspan.com, advantagelumber.com, tradesmanmath.com, testtalkhq.com),
        # so it may be a quirk of the published table or a shared extraction. Kept
        # as printed: it is the lower value, so it errs conservative.
        (1, '2x12'): (93, 81, 72, 66, 60, 45, 42),  # 7-9 6-9 6-0 5-6 5-0 3-9 3-6
        (2, '2x6'): (73, 63, 57, 52, 47, 43, 39),  # 6-1 5-3 4-9 4-4 3-11 3-7 3-3
        (2, '2x8'): (98, 85, 76, 69, 62, 56, 52),  # 8-2 7-1 6-4 5-9 5-2 4-8 4-4
        (2, '2x10'): (120, 103, 93, 84, 78, 72, 66),  # 10-0 8-7 7-9 7-0 6-6 6-0 5-6
        (2, '2x12'): (139, 120, 107, 98, 91, 85, 80),  # 11-7 10-0 8-11 8-2 7-7 7-1 6-8
        (3, '2x6'): (92, 80, 72, 66, 61, 57, 54),  # 7-8 6-8 6-0 5-6 5-1 4-9 4-6
        (3, '2x8'): (123, 106, 95, 87, 80, 75, 71),  # 10-3 8-10 7-11 7-3 6-8 6-3 5-11
        (3, '2x10'): (150, 130, 116, 106, 98, 92, 86),  # 12-6 10-10 9-8 8-10 8-2 7-8 7-2
        (3, '2x12'): (174, 151, 135, 123, 114, 107, 101),  # 14-6 12-7 11-3 10-3 9-6 8-11 8-5
    },
    'RW': {
        (1, '2x6'): (50, 43, 37, 33, 30, 27, 26),  # 4-2 3-7 3-1 2-9 2-6 2-3 2-2
        (1, '2x8'): (64, 55, 49, 43, 39, 36, 34),  # 5-4 4-7 4-1 3-7 3-3 3-0 2-10
        (1, '2x10'): (78, 67, 60, 55, 50, 46, 43),  # 6-6 5-7 5-0 4-7 4-2 3-10 3-7
        (1, '2x12'): (90, 78, 70, 64, 59, 55, 52),  # 7-6 6-6 5-10 5-4 4-11 4-7 4-4
        (2, '2x6'): (74, 64, 58, 53, 48, 44, 40),  # 6-2 5-4 4-10 4-5 4-0 3-8 3-4
        (2, '2x8'): (94, 82, 73, 67, 62, 58, 53),  # 7-10 6-10 6-1 5-7 5-2 4-10 4-5
        (2, '2x10'): (115, 100, 89, 81, 75, 70, 66),  # 9-7 8-4 7-5 6-9 6-3 5-10 5-6
        (2, '2x12'): (133, 116, 103, 94, 87, 82, 77),  # 11-1 9-8 8-7 7-10 7-3 6-10 6-5
        (3, '2x6'): (92, 81, 72, 66, 61, 57, 54),  # 7-8 6-9 6-0 5-6 5-1 4-9 4-6
        (3, '2x8'): (118, 102, 91, 83, 77, 72, 68),  # 9-10 8-6 7-7 6-11 6-5 6-0 5-8
        (3, '2x10'): (144, 125, 112, 102, 94, 88, 83),  # 12-0 10-5 9-4 8-6 7-10 7-4 6-11
        (3, '2x12'): (167, 145, 129, 118, 109, 102, 97),  # 13-11 12-1 10-9 9-10 9-1 8-6 8-1
    },
}

# Redwood-group aliases are local to this table; normalize_species still
# returns only SP, DF-L, HF or SPF.
_DECK_BEAM_RW_ALIASES = {
    'redwood', 'rw',
    'western cedar', 'western cedars', 'western red cedar', 'western red cedars',
    'wrc', 'cedar', 'wr-c', 'wrc cedar',
    'ponderosa', 'ponderosa pine', 'pp',
    'red pine', 'rp',
}


def _deck_beam_species_group(species) -> str | None:
    """Table R507.5 species group, or None when the species is unknown."""
    sp = normalize_species(species)
    if sp == 'SP':
        return 'SP'
    if sp in ('DF-L', 'HF', 'SPF'):
        return 'DF-L/HF/SPF'
    if species is None:
        return None
    text = ' '.join(str(species).replace('_', ' ').strip().lower().split())
    if text in _DECK_BEAM_RW_ALIASES or text.replace(' ', '-') in _DECK_BEAM_RW_ALIASES:
        return 'RW'
    return None


def max_deck_beam_span_ft(size, plies, joist_span_ft, species=None,
                          round=None) -> float | None:
    """2024 IRC Table R507.5(1): maximum deck beam span in feet, or None.

    40 psf live load, No. 2 grade, wet service. Example, two 2x10s of
    Southern pine at a 16 ft effective joist span (table value 6-4):

        >>> max_deck_beam_span_ft('2x10', 2, 16, 'SP') == 6 + 4 / 12
        True

    size            '2x6' ... '2x12' (the lumber). '2-2x10' is also accepted.
    plies           1, 2 or 3.
    joist_span_ft   effective deck joist span, 6 to 18 ft. Interpolated
                    linearly between the tabulated 6/8/10/12/14/16/18 ft
                    columns (Table R507.5(1) note 1). Outside 6-18, or a
                    non-number, returns None (no extrapolation).
    species         SP, DF-L, HF or SPF (same aliases as normalize_species).
                    DF-L, HF and SPF share one table row. Redwood, Western
                    red cedar, Ponderosa pine and Red pine read the third
                    group. None, or anything not recognised, reads the most
                    conservative value (the shortest span of the three
                    groups at each column, then interpolated).

    round           None (default): interpolate as above; the return values
                    are exactly as before r12. 'up': do not interpolate; read
                    the first tabulated column that is >= the joist span
                    (6, 8, ... 18 ft; a span under 6 ft reads the 6 ft
                    column). This rounds the joist-span INPUT up, which
                    gives an equal or shorter beam span, so it is the
                    conservative direction. It does not round the returned
                    beam span. Any other value raises ValueError.

    None also means the size or ply count is not in the table.

    The takeoff calls max_deck_beam_span_2024 (B3), which reads this table
    and clamps a joist span under 6 ft to the 6 ft column.
    """
    import math
    if round not in (None, 'up'):
        raise ValueError("round must be None or 'up'")
    try:
        plies_i = int(plies)
        j = float(joist_span_ft)
        sz = str(size).strip().lower()
        if '-' in sz:                      # accept '2-2x10' as well
            left, right = sz.split('-', 1)
            sz = right
            if left.isdigit() and int(left) != plies_i:
                # Conflicting ply count in the size string: not a table row.
                return None
        rows = DECK_BEAM_R507_5_SPANS_IN
        group = _deck_beam_species_group(species)
        key = (plies_i, sz)
        xs = DECK_BEAM_R507_5_JOIST_FT
        if group is None:
            # Most conservative: shortest span of every group, per column.
            if not all(key in tab for tab in rows.values()):
                return None
            spans = tuple(min(tab[key][i] for tab in rows.values())
                          for i in range(len(xs)))
        else:
            spans = rows[group].get(key)
    except (TypeError, ValueError):
        return None
    if spans is None or not math.isfinite(j):
        return None
    if round == 'up':
        for i, x in enumerate(xs):
            if j <= x + 1e-9:
                return spans[i] / 12.0
        return None
    if j < xs[0] - 1e-9 or j > xs[-1] + 1e-9:
        return None
    for i, x in enumerate(xs):
        if abs(j - x) <= 1e-9:
            return spans[i] / 12.0
        if j < x:
            lo, hi = xs[i - 1], x
            s0, s1 = spans[i - 1], spans[i]
            return (s0 + (s1 - s0) * (j - lo) / (hi - lo)) / 12.0
    return spans[-1] / 12.0


# -- IRC 2015 Table R507.6: deck beam spans, the edition Kentucky enforces (r12) -
# Kentucky enforces the 2015 IRC through the Kentucky Residential Code (815 KAR
# 7:125; KRC 2018, 3rd edition, Aug 2024, which amends the 2015 IRC). The only
# deck amendment in the KRC is R507.2.2 (ledger connections); it leaves the
# beam and joist span tables alone. In the 2015 IRC the numbering is the
# reverse of 2021: Table R507.5 is DECK JOISTS and Table R507.6 "Deck beam span
# lengths" is the BEAM table (R507.8 is the post table).
#
# Source: 2015 IRC chapter 5, Table R507.6, as published at
#   https://up.codes/viewer/virginia/irc-2015/chapter/5/floors
# (read 2026-11-28; 20 printed rows x 7 columns = 140 cells parsed from that
# text) and cross-read cell by cell against the ICC training slides "2015 IRC
# Residential Deck Construction" (caak.org, (c) ICC), Table R507.6: 140 cells,
# no differences. Two further text copies (a municipal code handout and a
# lumber-industry PDF of Section R507) show the same rows.
#
# Columns: "DECK JOIST SPAN LESS THAN OR EQUAL TO" 6, 8, 10, 12, 14, 16, 18 ft.
# This is a step table: a joist span between two columns reads the NEXT longer
# column. The table has no interpolation note (2021 R507.5(1) does), so none
# is applied to 2015. The 2015 column is the actual joist span; 2021 uses an
# effective joist span (actual x Table R507.5(5) factor).
#
# Species groups as printed: Southern pine (incising factor included), and ONE
# group "Douglas fir-larch, hem-fir, spruce-pine-fir, redwood, western cedars,
# ponderosa pine, red pine" (note e: incising factor included for DF-L/HF/SPF;
# note f: northern species, incising factor not included, for ponderosa and
# red pine). Sizes as printed: 2-, 3-ply 2x6..2x12 for Southern pine; for the
# second group 3x6..3x12 solid (same values as two 2x), 4x6..4x12 solid and
# 3-ply 2x. No 1-ply 2x rows exist in 2015. Notes: 40 psf live, 10 psf dead,
# L/360 main span, beams carrying joists from one side only, No. 2 grade, wet
# service factor, beam depth >= joist depth for a flush beam.
#
# Keys are (plies, size) -> max beam span in inches. Solid timbers are (1,
# '4x6') etc. and the printed "3 x 6 or 2-2 x 6" rows appear under both keys.
DECK_BEAM_R507_6_JOIST_FT = (6, 8, 10, 12, 14, 16, 18)
DECK_BEAM_R507_6_SPANS_IN = {
    'SP': {
        (2, '2x6'): (83, 71, 64, 58, 54, 51, 48),  # 6-11 5-11 5-4 4-10 4-6 4-3 4-0
        (2, '2x8'): (105, 91, 81, 74, 69, 64, 60),  # 8-9 7-7 6-9 6-2 5-9 5-4 5-0
        (2, '2x10'): (124, 108, 96, 88, 81, 76, 72),  # 10-4 9-0 8-0 7-4 6-9 6-4 6-0
        (2, '2x12'): (146, 127, 113, 103, 96, 90, 84),  # 12-2 10-7 9-5 8-7 8-0 7-6 7-0
        (3, '2x6'): (98, 89, 80, 73, 68, 63, 60),  # 8-2 7-5 6-8 6-1 5-8 5-3 5-0
        (3, '2x8'): (130, 114, 102, 93, 86, 80, 76),  # 10-10 9-6 8-6 7-9 7-2 6-8 6-4
        (3, '2x10'): (156, 135, 120, 110, 102, 95, 90),  # 13-0 11-3 10-0 9-2 8-6 7-11 7-6
        (3, '2x12'): (183, 159, 142, 129, 120, 112, 106),  # 15-3 13-3 11-10 10-9 10-0 9-4 8-10
    },
    'DF-L/HF/SPF/RW': {
        (1, '3x6'): (65, 56, 50, 46, 42, 37, 33),  # 5-5 4-8 4-2 3-10 3-6 3-1 2-9
        (2, '2x6'): (65, 56, 50, 46, 42, 37, 33),  # 5-5 4-8 4-2 3-10 3-6 3-1 2-9
        (1, '3x8'): (82, 71, 64, 58, 54, 49, 44),  # 6-10 5-11 5-4 4-10 4-6 4-1 3-8
        (2, '2x8'): (82, 71, 64, 58, 54, 49, 44),  # 6-10 5-11 5-4 4-10 4-6 4-1 3-8
        (1, '3x10'): (100, 87, 78, 71, 66, 61, 56),  # 8-4 7-3 6-6 5-11 5-6 5-1 4-8
        (2, '2x10'): (100, 87, 78, 71, 66, 61, 56),  # 8-4 7-3 6-6 5-11 5-6 5-1 4-8
        (1, '3x12'): (116, 101, 90, 82, 76, 71, 67),  # 9-8 8-5 7-6 6-10 6-4 5-11 5-7
        (2, '2x12'): (116, 101, 90, 82, 76, 71, 67),  # 9-8 8-5 7-6 6-10 6-4 5-11 5-7
        (1, '4x6'): (77, 66, 59, 54, 50, 47, 44),  # 6-5 5-6 4-11 4-6 4-2 3-11 3-8
        (1, '4x8'): (101, 87, 78, 71, 66, 62, 58),  # 8-5 7-3 6-6 5-11 5-6 5-2 4-10
        (1, '4x10'): (119, 103, 92, 84, 78, 73, 68),  # 9-11 8-7 7-8 7-0 6-6 6-1 5-8
        (1, '4x12'): (137, 119, 106, 97, 90, 84, 79),  # 11-5 9-11 8-10 8-1 7-6 7-0 6-7
        (3, '2x6'): (88, 80, 72, 66, 61, 57, 54),  # 7-4 6-8 6-0 5-6 5-1 4-9 4-6
        (3, '2x8'): (116, 102, 91, 83, 77, 72, 68),  # 9-8 8-6 7-7 6-11 6-5 6-0 5-8
        (3, '2x10'): (144, 125, 112, 102, 94, 88, 83),  # 12-0 10-5 9-4 8-6 7-10 7-4 6-11
        (3, '2x12'): (167, 145, 129, 118, 109, 102, 97),  # 13-11 12-1 10-9 9-10 9-1 8-6 8-1
    },
}

# 2015 group for each species. SP is its own group; every other recognised
# species (DF-L, HF, SPF, redwood, western cedars, ponderosa, red pine) reads
# the one shared printed group.
_DECK_BEAM_2015_GROUP = {'SP': 'SP', 'DF-L/HF/SPF': 'DF-L/HF/SPF/RW',
                         'RW': 'DF-L/HF/SPF/RW'}


def _deck_beam_key(size, plies):
    """(plies, size) table key from size text and plies, or None."""
    try:
        plies_i = int(plies)
        sz = str(size).strip().lower()
        if '-' in sz:                      # accept '2-2x10' as well
            left, right = sz.split('-', 1)
            sz = right
            if left.isdigit() and int(left) != plies_i:
                return None
    except (TypeError, ValueError):
        return None
    return (plies_i, sz)


def _deck_beam_column_up(j):
    """First tabulated column >= j (6 for anything <= 6), or None above 18."""
    xs = DECK_BEAM_R507_6_JOIST_FT
    for i, x in enumerate(xs):
        if j <= x + 1e-9:
            return i
    return None


def max_deck_beam_span_2015_ft(size, plies, joist_span_ft, species=None,
                               round=None) -> float | None:
    """Legacy older-edition beam table (r12), not used by the takeoff since
    B3 (national code, 2024 IRC). Deck beam span in feet, or None.

    Step table: the joist span reads the first column that is >= the span
    (6, 8, 10, 12, 14, 16, 18 ft; 6 for anything shorter), no interpolation.
    Over 18 ft, a non-number, or a size/ply count that is not printed returns
    None. species: SP reads Southern pine; DF-L, HF, SPF, redwood, western
    cedars, ponderosa and red pine read the shared second group; None or an
    unrecognised species reads the shorter of the two groups per column.
    round is accepted for symmetry with max_deck_beam_span_ft; 'up' changes
    nothing here because the table already reads the next column up.
    """
    import math
    if round not in (None, 'up'):
        raise ValueError("round must be None or 'up'")
    key = _deck_beam_key(size, plies)
    if key is None:
        return None
    try:
        j = float(joist_span_ft)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(j):
        return None
    col = _deck_beam_column_up(j)
    if col is None:
        return None
    group = _deck_beam_species_group(species)
    tabs = DECK_BEAM_R507_6_SPANS_IN
    if group is None:
        if not all(key in tab for tab in tabs.values()):
            return None
        return min(tab[key][col] for tab in tabs.values()) / 12.0
    spans = tabs[_DECK_BEAM_2015_GROUP[group]].get(key)
    if spans is None:
        return None
    return spans[col] / 12.0


# -- 2024 IRC Table R507.5(1): ten joist-span & cantilever columns (B3, GC 10:27)
# 2024 heads each column with (joist span ft, joist cantilever ft) pairs that
# share one beam span. The seven columns transcribed above
# (DECK_BEAM_R507_5_SPANS_IN, labelled 6...18) are 2024 columns c2, c4, c5,
# c7, c8, c9, c10 (GC 252/252). c1, c3 and c6 are not transcribed yet,
# except the DF-L/HF/SPF c6 cells GC read from the 2024 print. A missing cell
# reads the next column to the right, which is always a shorter beam span
# (the conservative side). Footnote a: interpolation only at zero
# cantilever; the takeoff never interpolates (joist span rounds up to the
# next tabulated span, cantilever to the next tabulated cantilever).
DECK_BEAM_2024_COLUMNS = (
    ((6, 0.0),),
    ((6, 1.5), (8, 0.0)),
    ((8, 1.0), (10, 0.0)),
    ((8, 2.0), (10, 1.0), (12, 0.0)),
    ((10, 2.5), (12, 1.0), (14, 0.0)),
    ((12, 2.0), (14, 1.0), (16, 0.0)),
    ((12, 3.0), (14, 2.0), (16, 1.0), (18, 0.0)),
    ((14, 3.5), (16, 2.5), (18, 1.5)),
    ((18, 3.0),),
    ((18, 4.5),),
)
_DECK_BEAM_2024_KNOWN_COLS = (1, 3, 4, 6, 7, 8, 9)   # where the 7 transcribed columns sit
# 2024 c6 (12&2 / 14&1 / 16&0) cells read by GC (GC-check-B3, 2026-12-06).
DECK_BEAM_2024_C6_CELLS_IN = {
    'DF-L/HF/SPF': {(2, '2x8'): 72, (2, '2x10'): 88, (3, '2x8'): 91, (1, '2x12'): 69},
}


# 2024 IRC Table R507.5(1) MAXIMUM DECK BEAM SPAN, 40 PSF LIVE LOAD: all 360
# cells (in), 3 species groups x 12 beams x 10 joist-span & cantilever columns
# (c1..c10 = DECK_BEAM_2024_COLUMNS). Source: GC, fixes/GC-R507.5-1-2024-cells.csv
# (ICC IRC2024P1, B3 GC 11:32). Printed as is; see DECK_BEAM_2024_BOOK_CHECK.
DECK_BEAM_2024_CELLS_IN = {
    'SP': {
        (1, '2x6'): (58, 55, 51, 48, 43, 41, 39, 36, 34, 32),  # 4-10 4-7 4-3 4-0 3-7 3-5 3-3 3-0 2-10 2-8
        (1, '2x8'): (76, 71, 66, 61, 55, 52, 50, 46, 43, 41),  # 6-4 5-11 5-6 5-1 4-7 4-4 4-2 3-10 3-7 3-5
        (1, '2x10'): (90, 84, 78, 72, 65, 62, 59, 55, 51, 48),  # 7-6 7-0 6-6 6-0 5-5 5-2 4-11 4-7 4-3 4-0
        (1, '2x12'): (104, 99, 92, 85, 76, 73, 70, 65, 60, 57),  # 8-8 8-3 7-8 7-1 6-4 6-1 5-10 5-5 5-0 4-9
        (2, '2x6'): (88, 83, 77, 71, 64, 61, 58, 54, 51, 48),  # 7-4 6-11 6-5 5-11 5-4 5-1 4-10 4-6 4-3 4-0
        (2, '2x8'): (112, 105, 98, 91, 81, 77, 74, 69, 64, 60),  # 9-4 8-9 8-2 7-7 6-9 6-5 6-2 5-9 5-4 5-0
        (2, '2x10'): (132, 124, 116, 108, 96, 92, 88, 81, 76, 72),  # 11-0 10-4 9-8 9-0 8-0 7-8 7-4 6-9 6-4 6-0
        (2, '2x12'): (156, 146, 136, 127, 113, 108, 103, 96, 89, 84),  # 13-0 12-2 11-4 10-7 9-5 9-0 8-7 8-0 7-5 7-0
        (3, '2x6'): (108, 102, 95, 89, 80, 76, 73, 68, 63, 59),  # 9-0 8-6 7-11 7-5 6-8 6-4 6-1 5-8 5-3 4-11
        (3, '2x8'): (139, 131, 123, 114, 102, 97, 93, 86, 80, 76),  # 11-7 10-11 10-3 9-6 8-6 8-1 7-9 7-2 6-8 6-4
        (3, '2x10'): (167, 156, 145, 134, 120, 115, 110, 102, 95, 90),  # 13-11 13-0 12-1 11-2 10-0 9-7 9-2 8-6 7-11 7-6
        (3, '2x12'): (195, 183, 171, 159, 142, 135, 129, 120, 112, 106),  # 16-3 15-3 14-3 13-3 11-10 11-3 10-9 10-0 9-4 8-10
    },
    'DF-L/HF/SPF': {
        (1, '2x6'): (53, 49, 45, 42, 36, 34, 32, 29, 27, 25),  # 4-5 4-1 3-9 3-6 3-0 2-10 2-8 2-5 2-3 2-1
        (1, '2x8'): (71, 66, 61, 56, 48, 45, 42, 38, 35, 33),  # 5-11 5-6 5-1 4-8 4-0 3-9 3-6 3-2 2-11 2-9
        (1, '2x10'): (85, 80, 75, 70, 61, 57, 54, 49, 45, 42),  # 7-1 6-8 6-3 5-10 5-1 4-9 4-6 4-1 3-9 3-6
        (1, '2x12'): (99, 93, 87, 81, 72, 69, 66, 60, 45, 42),  # 8-3 7-9 7-3 6-9 6-0 5-9 5-6 5-0 3-9 3-6
        (2, '2x6'): (78, 73, 68, 63, 57, 54, 52, 47, 43, 39),  # 6-6 6-1 5-8 5-3 4-9 4-6 4-4 3-11 3-7 3-3
        (2, '2x8'): (104, 98, 91, 85, 76, 72, 69, 62, 56, 52),  # 8-8 8-2 7-7 7-1 6-4 6-0 5-9 5-2 4-8 4-4
        (2, '2x10'): (128, 120, 111, 103, 93, 88, 84, 78, 72, 66),  # 10-8 10-0 9-3 8-7 7-9 7-4 7-0 6-6 6-0 5-6
        (2, '2x12'): (148, 139, 129, 120, 107, 102, 98, 91, 85, 80),  # 12-4 11-7 10-9 10-0 8-11 8-6 8-2 7-7 7-1 6-8
        (3, '2x6'): (98, 92, 86, 80, 72, 69, 66, 61, 57, 54),  # 8-2 7-8 7-2 6-8 6-0 5-9 5-6 5-1 4-9 4-6
        (3, '2x8'): (131, 123, 114, 106, 95, 91, 87, 80, 75, 71),  # 10-11 10-3 9-6 8-10 7-11 7-7 7-3 6-8 6-3 5-11
        (3, '2x10'): (160, 150, 140, 130, 116, 111, 106, 98, 92, 86),  # 13-4 12-6 11-8 10-10 9-8 9-3 8-10 8-2 7-8 7-2
        (3, '2x12'): (186, 174, 162, 151, 135, 129, 123, 114, 107, 101),  # 15-6 14-6 13-6 12-7 11-3 10-9 10-3 9-6 8-11 8-5
    },
    'RW': {
        (1, '2x6'): (53, 50, 46, 43, 37, 35, 33, 30, 27, 26),  # 4-5 4-2 3-10 3-7 3-1 2-11 2-9 2-6 2-3 2-2
        (1, '2x8'): (68, 64, 59, 55, 49, 46, 43, 39, 36, 34),  # 5-8 5-4 4-11 4-7 4-1 3-10 3-7 3-3 3-0 2-10
        (1, '2x10'): (83, 78, 72, 67, 60, 57, 55, 50, 46, 43),  # 6-11 6-6 6-0 5-7 5-0 4-9 4-7 4-2 3-10 3-7
        (1, '2x12'): (96, 90, 84, 78, 70, 67, 64, 59, 55, 52),  # 8-0 7-6 7-0 6-6 5-10 5-7 5-4 4-11 4-7 4-4
        (2, '2x6'): (79, 74, 69, 64, 58, 55, 53, 48, 44, 40),  # 6-7 6-2 5-9 5-4 4-10 4-7 4-5 4-0 3-8 3-4
        (2, '2x8'): (100, 94, 88, 82, 73, 70, 67, 62, 58, 53),  # 8-4 7-10 7-4 6-10 6-1 5-10 5-7 5-2 4-10 4-5
        (2, '2x10'): (146, 115, 107, 100, 89, 85, 81, 75, 70, 66),  # 12-2 9-7 8-11 8-4 7-5 7-1 6-9 6-3 5-10 5-6
        (2, '2x12'): (141, 133, 124, 116, 103, 98, 94, 87, 82, 77),  # 11-9 11-1 10-4 9-8 8-7 8-2 7-10 7-3 6-10 6-5
        (3, '2x6'): (97, 92, 86, 81, 72, 69, 66, 61, 57, 54),  # 8-1 7-8 7-2 6-9 6-0 5-9 5-6 5-1 4-9 4-6
        (3, '2x8'): (126, 118, 110, 102, 91, 87, 83, 77, 72, 68),  # 10-6 9-10 9-2 8-6 7-7 7-3 6-11 6-5 6-0 5-8
        (3, '2x10'): (153, 144, 134, 125, 112, 107, 102, 94, 88, 83),  # 12-9 12-0 11-2 10-5 9-4 8-11 8-6 7-10 7-4 6-11
        (3, '2x12'): (178, 167, 156, 145, 129, 123, 118, 109, 102, 97),  # 14-10 13-11 13-0 12-1 10-9 10-3 9-10 9-1 8-6 8-1
    },
}
# Two printed cells GC flagged for a book check (B3 GC 11:32). Used as
# printed; the reader takes min(beam, next-deeper beam of the same plies) in
# a column, so neither can make a smaller beam span farther than a bigger one.
DECK_BEAM_2024_BOOK_CHECK = (
    ('RW', (2, '2x10'), 0, "Redwood 2-2x10 c1 (6&0) 12-2 is above 2-2x12 c1 11-9"),
    ('DF-L/HF/SPF', (1, '2x10'), 8, "DF-L 1-2x10 equals 1-2x12 at c9 (3-9)"),
    ('DF-L/HF/SPF', (1, '2x10'), 9, "DF-L 1-2x10 equals 1-2x12 at c10 (3-6)"),
)
_DECK_BEAM_SIZES = ('2x6', '2x8', '2x10', '2x12')


def deck_beam_2024_column(joist_span_ft, cantilever_ft=0.0):
    """0-based 2024 Table R507.5(1) column for a joist span and cantilever.

    The joist span rounds up to the next tabulated span (6 ... 18 ft; under 6
    reads 6) and the cantilever to the smallest tabulated cantilever at or
    above it for that span. None past 18 ft or past the span's largest
    cantilever (supplier/PE).
    """
    import math
    try:
        j = float(joist_span_ft)
        c = max(0.0, float(cantilever_ft or 0.0))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(j) and math.isfinite(c)) or j > 18 + 1e-9:
        return None
    jr = 6 if j <= 6 else int(math.ceil(j / 2.0 - 1e-9)) * 2
    best = None
    for i, col in enumerate(DECK_BEAM_2024_COLUMNS):
        for jj, cc in col:
            if jj == jr and cc + 1e-9 >= c and (best is None or cc < best[1]):
                best = (i, cc)
    return None if best is None else best[0]


def deck_beam_2024_cells(group, key):
    """Ten 2024 cells (in) for one species group and (plies, size).

    B3 GC 11:32: all 360 cells are in DECK_BEAM_2024_CELLS_IN. The older
    7-column + c6 assembly below is kept only as a guard (None = missing)."""
    full = DECK_BEAM_2024_CELLS_IN.get(group, {}).get(key)
    if full is not None:
        return tuple(full)
    row = DECK_BEAM_R507_5_SPANS_IN.get(group, {}).get(key)
    if row is None:
        return None
    cells = [None] * len(DECK_BEAM_2024_COLUMNS)
    for i, v in zip(_DECK_BEAM_2024_KNOWN_COLS, row):
        cells[i] = v
    c6 = DECK_BEAM_2024_C6_CELLS_IN.get(group, {}).get(key)
    if c6 is not None:
        cells[5] = c6
    return tuple(cells)


def _deck_beam_2024_read(cells, col):
    # Guard only (GC 11:32): with all 360 cells loaded the cell at ``col`` is
    # always present; a missing one would read the next column right.
    for k in range(col, len(cells)):
        if cells[k] is not None:
            return cells[k]
    return None


def max_deck_beam_span_2024(size, plies, joist_span_ft, species=None,
                            round=None, cantilever_ft=0.0):
    """2024 IRC Table R507.5(1) deck beam span: (span_ft, '2024') or (None, None).

    B3 (owner 7:22 "National building code always"; GC 10:27): reads the
    2024 column for (joist span, joist cantilever), default no cantilever.
    DF-L 16 ft joists, no cantilever: 2-2x8 is 6-0. ``round`` is kept for
    callers; the read is always the conservative column (no interpolation).
    """
    try:
        plies_i = int(plies)
        sz = str(size).strip().lower()
        if '-' in sz:
            left, right = sz.split('-', 1)
            sz = right
            if left.isdigit() and int(left) != plies_i:
                return None, None
    except (TypeError, ValueError):
        return None, None
    col = deck_beam_2024_column(joist_span_ft, cantilever_ft)
    if col is None:
        return None, None
    key = (plies_i, sz)
    group = _deck_beam_species_group(species)
    groups = list(DECK_BEAM_R507_5_SPANS_IN) if group is None else [group]
    vals = []
    for g in groups:
        cells = deck_beam_2024_cells(g, key)
        if cells is None:
            return None, None
        v = _deck_beam_2024_read(cells, col)
        if v is None:
            return None, None
        # B3 GC 11:32: never more than the next-deeper beam of the same
        # plies in this column (covers DECK_BEAM_2024_BOOK_CHECK cells).
        if sz in _DECK_BEAM_SIZES and sz != _DECK_BEAM_SIZES[-1]:
            nxt = deck_beam_2024_cells(
                g, (plies_i, _DECK_BEAM_SIZES[_DECK_BEAM_SIZES.index(sz) + 1]))
            vn = _deck_beam_2024_read(nxt, col) if nxt is not None else None
            if vn is not None:
                v = min(v, vn)
        vals.append(v)
    return min(vals) / 12.0, '2024'


def max_deck_beam_span_governing(size, plies, joist_span_ft, species=None,
                                 round=None):
    """Legacy lesser-of helper (r12), not used by the takeoff since B3;
    the takeoff calls max_deck_beam_span_2024. (span_ft, edition).

    Edition is '2015' when the 2015 value is the smaller, '2021' when the 2021
    value is the smaller, 'both' when they are equal. Returns (None, None) when
    neither table has the cell. Where only one table has the size (2021 has the
    1-ply 2x rows, 2015 has solid 3x/4x timbers) that table's value is
    returned with its edition. Each table is read by its own rules: 2021
    interpolates between columns (R507.5(1) note 1); 2015 reads the next
    longer column. A joist span under 6 ft has no 2021 reading (no
    extrapolation), so it reads the 2015 '<= 6 ft' column alone.

    The 2021 side is entered with the effective joist span (R507.5(5)); the
    2015 side with the actual joist span. This function applies the same
    number to both, per cell. round='up' reads the 2021 table at the next
    tabulated column instead of interpolating (see max_deck_beam_span_ft).
    max_deck_beam_span_ft itself is unchanged and stays 2021-only.
    """
    v21 = max_deck_beam_span_ft(size, plies, joist_span_ft, species, round=round)
    v15 = max_deck_beam_span_2015_ft(size, plies, joist_span_ft, species)
    if v21 is None and v15 is None:
        return None, None
    if v15 is None:
        return v21, '2021'
    if v21 is None:
        return v15, '2015'
    if abs(v15 - v21) <= 1e-9:
        return v21, 'both'
    return (v15, '2015') if v15 < v21 else (v21, '2021')


def min_rafter(span_ft: float, spacing_in: float, species='SP') -> str:
    """Smallest IRC R802.4.1(1) rafter size for horizontal span/spacing.

    species is SP, DF-L, HF or SPF; None reads the most conservative column."""
    book = span_table_for(RAFTER_SPANS_BY_SPECIES, species)
    return _min_size(book, ("2x4", "2x6", "2x8", "2x10", "2x12"), span_ft, spacing_in)


def min_footing_dia(trib_area_ft2: float) -> int:
    """Return minimum round footing diameter (inches) for given tributary area."""
    for area, dia in FOOTING_DIA_BY_TRIB:
        if trib_area_ft2 <= area:
            return dia
    return FOOTING_DIA_BY_TRIB[-1][1]  # max table value


# IRC R502.3.3 limits a floor cantilever to the nominal depth, not the dressed size.
_NOMINAL_DEPTH_IN: dict[str, float] = {
    "2x4": 4.0, "2x6": 6.0, "2x8": 8.0, "2x10": 10.0, "2x12": 12.0,
}


def joist_deeper_than_2x12(joist_size: str) -> bool:
    """True when nominal depth exceeds 2x12 (IRC R502.7.1 requires bridging).

    Tabulated 2x4?2x12 sizes are not deeper. Unknown sizes return False so
    the checker WARNs (best practice) instead of claiming a code ERROR.
    """
    text = str(joist_size or "").strip()
    if text in _NOMINAL_DEPTH_IN:
        return _NOMINAL_DEPTH_IN[text] > 12.0
    low = text.lower()
    if "x" in low:
        try:
            return float(low.split("x", 1)[1].strip()) > 12.0
        except ValueError:
            return False
    return False


def max_cantilever(joist_size: str) -> float:
    """IRC R502.3.3: a floor cantilever shall not exceed the joist's nominal depth.

    A 2x10 is 10 inches here. The dressed depth (9.25) is the lumber size,
    not the limit the section states. Deck joists use Table R507.6 instead;
    that check lives in the code checker.
    """
    if joist_size in _NOMINAL_DEPTH_IN:
        return _NOMINAL_DEPTH_IN[joist_size]
    text = str(joist_size)
    if "x" in text:
        try:
            return float(text.split("x", 1)[1])
        except ValueError:
            pass
    return 10.0


def blocking_rows_required(span_in: float) -> int:
    """Return the number of mid-span blocking rows (practice / owner default).
    This is NOT a code requirement (GC-A42): 2024 IRC R502.7 only requires
    lateral restraint at the joist ends, and R502.7.1 bridging applies to
    joists deeper than 2x12 only. Owner/practice default: 1 mid-span row
    if span > 8 ft; 2 rows if span > 16 ft."""
    span_ft = span_in / 12.0
    if span_ft <= 8.0:
        return 0
    if span_ft <= 16.0:
        return 1
    return 2


def header_size(opening_width_in: float) -> str:
    """Return IRC R602.7 header size for a load-bearing opening."""
    for max_w, size in HEADER_SIZES:
        if opening_width_in <= max_w:
            return size
    return "engineered"  # > 12 ft - requires engineering


def max_rafter_overhang(rafter_size: str, pitch: int) -> float:
    """IRC R802.7.1.1: cantilevered rafter notch limit 24 in max overhang.
    Returns max allowed overhang in inches."""
    return 24.0   # IRC absolute max for code-compliant notched overhang
    # Note: unnotched overhang can exceed 24" with engineer approval.
    # App allows 12-96" range; values > 24" flagged as "verify with engineer".


def rafter_length(half_span_ft: float, pitch: int, overhang_in: float) -> float:
    """Calculate sloped rafter length in feet.
    half_span_ft : horizontal run from plate to ridge
    pitch        : rise-per-12 (e.g. 4 for 4:12)
    overhang_in  : horizontal overhang beyond outer wall (inches)
    Returns actual sloped rafter length in feet."""
    import math
    slope_factor = math.sqrt(1 + (pitch / 12.0) ** 2)
    run_ft = half_span_ft + overhang_in / 12.0
    return run_ft * slope_factor


def footing_depth_required(frost_depth_in: int = DEFAULT_FROST_DEPTH_IN) -> int:
    """2024 IRC R507.3.2 / R403.1.4.1: footings extend below the frost line,
    and at least DEFAULT_FROST_DEPTH_IN (24 in floor, owner 2026-12-06).
    The IRC R403.1.4 12 in minimum stays in FOOTING_MIN_DEPTH_IN. Returns inches."""
    try:
        f = int(round(float(frost_depth_in)))
    except (TypeError, ValueError):
        f = int(DEFAULT_FROST_DEPTH_IN)
    return max(f, int(DEFAULT_FROST_DEPTH_IN))


# ══════════════════════════════════════════════════════════════════════════════
# IRC 2021 life-safety and framing limits used by code_checks_irc.py
# ══════════════════════════════════════════════════════════════════════════════
# Each value is the number the section states. The section is kept beside it
# so every Code Check row can cite where its limit comes from.

# ── R311.7 Stairways ─────────────────────────────────────────────────────────
STAIR_MIN_WIDTH_IN: float = 36.0        # R311.7.1 width (clear, above the handrail)
DRYWALL_PER_SIDE_IN: float = 0.5        # 1/2" drywall each side of a stair wall
# Drawn width is to the framing, so clear width = drawn - 2 x drywall.
STAIR_MIN_DRAWN_WIDTH_IN: float = STAIR_MIN_WIDTH_IN + 2 * DRYWALL_PER_SIDE_IN   # 37"
STAIR_MIN_HEADROOM_IN: float = 80.0     # R311.7.2 headroom, 6'-8"
STAIR_MAX_FLIGHT_RISE_IN: float = 151.0 # R311.7.3 vertical rise of one flight, 12'-7"
STAIR_MAX_RISER_IN: float = 7.75        # R311.7.5.1 riser height
STAIR_MIN_TREAD_IN: float = 10.0        # R311.7.5.2 tread depth
SPIRAL_MIN_WIDTH_IN: float = 26.0       # R311.7.10.1 spiral stair clear width
HANDRAIL_MIN_RISERS: int = 4            # R311.7.8 handrail where 4 or more risers
HANDRAIL_HEIGHT_IN: tuple[float, float] = (34.0, 38.0)   # R311.7.8.1

# Catalog fixture ids that are stairs, and the plan shape the checker can read.
# 'straight'  one flight; the long side of the symbol is the run
# 'turn'      L / U / switchback with a landing; run not readable from the box
# 'winder'    winders; R311.7.5.2.1 tread rules, not readable from the box
# 'curved'    curved flight; not readable from the box
# 'spiral'    R311.7.10.1
# 'ships'     ships ladder, R311.7.12
STAIR_FIXTURE_KINDS: dict[str, str] = {
    'stairs_straight': 'straight',
    'st_straight':     'straight',
    'st_monumental':   'straight',
    'stairs_l':        'turn',
    'st_l':            'turn',
    'st_u':            'turn',
    'st_switchback':   'turn',
    'st_winder':       'winder',
    'st_curved':       'curved',
    'stairs_spiral':   'spiral',
    'st_spiral':       'spiral',
    'st_ships':        'ships',
}
HANDRAIL_FIXTURES: tuple[str, ...] = ('st_handrail',)
GUARD_FIXTURES: tuple[str, ...] = ('st_guardrail',)

# Floor framing depth added to the ceiling height for one story's rise (in).
# Joist depth + 3/4" subfloor. '' falls back to the joist size setting.
FLOOR_SYSTEM_DEPTH_IN: dict[str, float] = {
    '2x8':         7.25 + 0.75,
    '2x10':        9.25 + 0.75,
    '2x12':        11.25 + 0.75,
    'tji':         11.875 + 0.75,
    'floor_truss': 16.0 + 0.75,
}

# ── R312 Guards ──────────────────────────────────────────────────────────────
GUARD_REQUIRED_ABOVE_IN: float = 30.0   # R312.1.1 more than 30" above the surface below
GUARD_MIN_HEIGHT_IN: float = 36.0       # R312.1.2 guard height at open sides
GUARD_MAX_OPENING_IN: float = 4.0       # R312.1.3 a 4" sphere shall not pass
BALUSTER_WIDTH_IN: float = 1.5          # 2x2 spindle, the rail takeoff's baluster
RAIL_TOP_IN: float = 36.0               # top of the rail the estimator frames

# ── R310 Emergency escape and rescue openings ────────────────────────────────
EGRESS_MIN_AREA_SF: float = 5.7         # R310.2.1 net clear opening
EGRESS_MIN_AREA_GRADE_SF: float = 5.0   # R310.2.1 exception, grade floor / below grade
EGRESS_MIN_HEIGHT_IN: float = 24.0      # R310.2.1 net clear height
EGRESS_MIN_WIDTH_IN: float = 20.0       # R310.2.1 net clear width
EGRESS_MAX_SILL_IN: float = 44.0        # R310.2.2 sill above the floor
GRADE_FLOOR_MAX_SILL_IN: float = 44.0   # R202 grade floor opening: sill <= 44" above/below grade
BASEMENT_STORY: int = 0                 # story 0 is the basement (below grade)
BASEMENT_EERO_EXEMPT_SF: float = 200.0  # R310.1 exception: mechanical-only basement <= 200 sf

# ── Egress rules added for every drawing (owner t883u, 2026-12-06, IRC 2024) ──
# Values as the owner gave them. The drawing has no sash type, sill or door
# stop, so the *_DEDUCT / HEAD / FRAME values turn a drawn size into the clear
# size the code limits; they are conservative app assumptions, not code values.
EGRESS_DOOR_MIN_CLEAR_W_IN: float = 32.0  # R311.2 egress door clear width
EGRESS_DOOR_MIN_CLEAR_H_IN: float = 78.0  # R311.2 egress door clear height
DOOR_CLEAR_W_DEDUCT_IN: float = 3.5       # leaf + stop at 90 deg: 36" door = 32-1/2" clear
DOOR_CLEAR_H_DEDUCT_IN: float = 2.0       # head stop + threshold: 80" door = 78" clear
EGRESS_DOOR_SIDE_HINGED_STYLES = ('entry', 'glass', 'storefront', 'interior')
HALLWAY_MIN_WIDTH_IN: float = 36.0        # R311.6 hallway width
EGRESS_WELL_MIN_AREA_SF: float = 9.0      # R310.4 area well floor area
EGRESS_WELL_MIN_PROJECTION_IN: float = 36.0  # R310.4 well projection
EGRESS_WELL_LADDER_DEPTH_IN: float = 44.0 # R310.4 ladder/steps when deeper
WINDOW_HEAD_HEIGHT_IN: float = 80.0       # drawn windows carry no sill: head at 6'-8"
DH_NET_FRAME_W_IN: float = 4.0            # double-hung net clear width = RO - 4"
DH_NET_FRAME_H_IN: float = 6.0            # double-hung net clear height = (RO - 6") / 2

# ── R403.1.6 Foundation anchorage ────────────────────────────────────────────
ANCHOR_BOLT_DIA_IN: float = 0.5         # 1/2" diameter
ANCHOR_BOLT_EMBED_IN: float = 7.0       # 7" into concrete or grouted masonry
ANCHOR_BOLT_MAX_SPACING_FT: float = 6.0 # 6 ft on center
ANCHOR_BOLT_END_MAX_IN: float = 12.0    # one within 12" of each plate end
ANCHOR_BOLT_MIN_PER_PLATE: int = 2      # at least two per plate section

# ── R602.3 Stud size, height and spacing - Table R602.3(5) ───────────────────
# Bearing walls. {stud: {floors_supported_above: max_spacing_in or None}}
# 0 = roof and ceiling only, 1 = one floor + roof/ceiling, 2 = two floors + roof.
# None means the table does not permit that stud for that load.
STUD_MAX_SPACING_BEARING: dict[str, dict[int, int | None]] = {
    '2x4': {0: 24, 1: 16, 2: None},
    '2x6': {0: 24, 1: 24, 2: 16},
}
# Table R602.3(5) laterally unsupported height. Taller bearing studs are
# allowed by R602.3.1 (Table R602.3(6)) or engineering, so the checker WARNs
# above this height instead of failing it.
STUD_MAX_HEIGHT_BEARING_FT: dict[str, float] = {   # laterally unsupported height
    '2x4': 10.0,
    '2x6': 10.0,
}

# ── R302.11 / R602.8 Fireblocking ────────────────────────────────────────────
# R302.11 item 1.1: fireblock stud walls vertically at ceiling and floor levels.
# R302.11 item 1.2: fireblocks placed horizontally at intervals <= 10 ft, so a
# stud cavity taller than 10 ft needs an intermediate horizontal fireblock row.
FIREBLOCK_MAX_HORIZONTAL_FT: float = 10.0

# ── R802.11 Roof tie-down ────────────────────────────────────────────────────
# R802.11.1: where Table R802.11 uplift does not exceed 200 lb, rafters or
# trusses at 24" o.c. or less may be toe-nailed per Table R602.3(1).
UPLIFT_TOENAIL_MAX_LB: float = 200.0

# Table R802.11 - rafter or truss uplift connection forces from wind (ASD),
# pounds per connection. Source: 2021 International Residential Code, Table
# R802.11 (UpCodes, up.codes/s/roof-tie-uplift-resistance; cross-checked against
# the ICC 2021 IRC Essentials slide and two published readings of the table).
# Each row is a roof span; the 10 values are, for 110, 115, 120, 130 and 140 mph
# ultimate design wind speed, (roof pitch < 5:12, roof pitch >= 5:12).
# Footnotes: a) max 33 ft mean roof height; Exposure D reads the Exposure C block
# at the next higher tabulated speed; b) includes 15 psf roof + ceiling dead load;
# c) overhang limited to 24 in; d) x0.75 permitted away from building corners
# (NOT taken here); e) x0.70 permitted on 5:12+ hips (NOT taken); f) wall
# connections; g) linear interpolation between tabulated spans and wind speeds
# is permitted; h) 12 in o.c. values may be read as plf.
UPLIFT_TABLE_SOURCE: str = "2024 IRC Table R802.11"
UPLIFT_WIND_SPEEDS_MPH: tuple = (110, 115, 120, 130, 140)
UPLIFT_SPANS_FT: tuple = (12, 18, 24, 28, 32, 36, 42, 48)
UPLIFT_SPACINGS_IN: tuple = (12, 16, 24)
UPLIFT_MAX_OVERHANG_IN: float = 24.0
UPLIFT_MAX_MEAN_ROOF_HT_FT: float = 33.0
UPLIFT_PITCH_SPLIT: int = 5          # columns are < 5:12 and >= 5:12
# No design wind speed or exposure is stored in the project. When the ky dict
# has no 'wind_speed_mph' (ultimate design wind speed) or 'wind_exposure'
# ('B'/'C'/'D'), the check uses these and says they were assumed.
UPLIFT_DEFAULT_WIND_MPH: float = 115.0
UPLIFT_DEFAULT_EXPOSURE: str = 'B'

# {exposure: {spacing_in: {span_ft: (110<5, 110>=5, 115<5, 115>=5, ... 140>=5)}}}
UPLIFT_TABLE: dict = {
    'B': {
        12: {
            12: (48, 43, 59, 53, 70, 64, 95, 88, 122, 113),
            18: (59, 52, 74, 66, 89, 81, 122, 112, 157, 146),
            24: (71, 62, 89, 79, 108, 98, 149, 137, 192, 178),
            28: (79, 69, 99, 88, 121, 109, 167, 153, 216, 200),
            32: (86, 75, 109, 97, 134, 120, 185, 170, 240, 222),
            36: (94, 82, 120, 106, 146, 132, 203, 186, 264, 244),
            42: (106, 92, 135, 120, 166, 149, 230, 211, 300, 278),
            48: (118, 102, 151, 134, 185, 166, 258, 236, 336, 311),
        },
        16: {
            12: (64, 57, 78, 70, 93, 85, 126, 117, 162, 150),
            18: (78, 69, 98, 88, 118, 108, 162, 149, 209, 194),
            24: (94, 82, 118, 105, 144, 130, 198, 182, 255, 237),
            28: (105, 92, 132, 117, 161, 145, 222, 203, 287, 266),
            32: (114, 100, 145, 129, 178, 160, 246, 226, 319, 295),
            36: (125, 109, 160, 141, 194, 176, 270, 247, 351, 325),
            42: (141, 122, 180, 160, 221, 198, 306, 281, 399, 370),
            48: (157, 136, 201, 178, 246, 221, 343, 314, 447, 414),
        },
        24: {
            12: (96, 86, 118, 106, 140, 128, 190, 176, 244, 226),
            18: (118, 104, 148, 132, 178, 162, 244, 224, 314, 292),
            24: (142, 124, 178, 158, 216, 196, 298, 274, 384, 356),
            28: (158, 138, 198, 176, 242, 218, 334, 306, 432, 400),
            32: (172, 150, 218, 194, 268, 240, 370, 340, 480, 444),
            36: (188, 164, 240, 212, 292, 264, 406, 372, 528, 488),
            42: (212, 184, 270, 240, 332, 298, 460, 422, 600, 556),
            48: (236, 204, 302, 268, 370, 332, 516, 472, 672, 622),
        },
    },
    'C': {
        12: {
            12: (95, 88, 110, 102, 126, 118, 161, 151, 198, 186),
            18: (121, 111, 141, 131, 163, 151, 208, 195, 257, 242),
            24: (148, 136, 173, 160, 200, 185, 256, 239, 317, 298),
            28: (166, 152, 195, 179, 225, 208, 289, 269, 358, 335),
            32: (184, 168, 216, 199, 249, 231, 321, 299, 398, 373),
            36: (202, 185, 237, 219, 274, 254, 353, 329, 438, 411),
            42: (229, 210, 269, 248, 312, 289, 402, 375, 499, 468),
            48: (256, 234, 302, 278, 349, 323, 450, 420, 560, 524),
        },
        16: {
            12: (126, 117, 146, 136, 168, 157, 214, 201, 263, 247),
            18: (161, 148, 188, 174, 217, 201, 277, 259, 342, 322),
            24: (197, 181, 230, 213, 266, 246, 340, 318, 422, 396),
            28: (221, 202, 259, 238, 299, 277, 384, 358, 476, 446),
            32: (245, 223, 287, 265, 331, 307, 427, 398, 529, 496),
            36: (269, 246, 315, 291, 364, 338, 469, 438, 583, 547),
            42: (305, 279, 358, 330, 415, 384, 535, 499, 664, 622),
            48: (340, 311, 402, 370, 464, 430, 599, 559, 745, 697),
        },
        24: {
            12: (190, 176, 220, 204, 252, 236, 322, 302, 396, 372),
            18: (242, 222, 282, 262, 326, 302, 416, 390, 514, 484),
            24: (296, 272, 346, 320, 400, 370, 512, 478, 634, 596),
            28: (332, 304, 390, 358, 450, 416, 578, 538, 716, 670),
            32: (368, 336, 432, 398, 498, 462, 642, 598, 796, 746),
            36: (404, 370, 474, 438, 548, 508, 706, 658, 876, 822),
            42: (458, 420, 538, 496, 624, 578, 804, 750, 998, 936),
            48: (512, 468, 604, 556, 698, 646, 900, 840, 1120, 1048),
        },
    },
}


# Connector allowable uplift. Capacity is only taken from a product the takeoff
# names, and only for the nails the takeoff orders. Anything else is "unknown".
# Simpson Strong-Tie Wood Construction Connectors C-C-2021 (p.277, updated
# 07/01/22), H/TSP table, load duration 160 (wind/seismic, no further increase).
# H2.5A with 0.131" x 1-1/2" nails: DF/SP 625 lb, SPF/HF 540 lb, Southern pine
# 635 lb (note 7). H2.5A on a 2x4 truss bottom chord, five 0.131" x 1-1/2" nails
# in the double top plate + three in the lowest flange holes: 260 lb DF/SP/SPF
# (note 14). The 700/615 lb figures need 0.131" x 2-1/2" nails. The 535 lb figure
# seen in the 2017-18 catalog is that catalog's SPF/HF value and is superseded.
TIE_UPLIFT_CAPACITY_LB: dict = {
    'h2.5a': {
        'model': 'H2.5A',
        'maker': 'Simpson Strong-Tie',
        'source': 'Simpson Strong-Tie C-C-2021 p.277 (updated 07/01/22), allowable uplift at 160%',
        'truss_2x4_chord': 260,            # note 14
        'rafter_1_5in_nails': {'DF/SP': 625, 'SPF/HF': 540, 'Southern pine': 635},
        'nail': '0.131" x 1-1/2"',
    },
}


def stair_risers(total_rise_in: float) -> int:
    """Fewest risers that keep each one at or under R311.7.5.1."""
    import math
    if total_rise_in <= 0:
        return 0
    return max(1, math.ceil(total_rise_in / STAIR_MAX_RISER_IN - 1e-9))


def stair_min_run_in(total_rise_in: float) -> float:
    """Shortest straight run (in) for this rise: (risers - 1) treads at 10"."""
    n = stair_risers(total_rise_in)
    return max(0, n - 1) * STAIR_MIN_TREAD_IN


def anchor_bolts_for_plate(length_ft: float) -> int:
    """R403.1.6 count on one plate: ends within 12", 6 ft max between, min 2.

    The end bolts may sit up to 12" in from each end, so only the length
    between them, L - 2 ft, has to be split into 6 ft gaps. A 6 or 8 ft plate
    needs 2 bolts, a 14 ft plate 3, a 28 ft plate 6.
    """
    import math
    if length_ft <= 0:
        return 0
    between_ft = max(0.0, length_ft - 2 * ANCHOR_BOLT_END_MAX_IN / 12.0)
    gaps = math.ceil(between_ft / ANCHOR_BOLT_MAX_SPACING_FT - 1e-9)
    return max(ANCHOR_BOLT_MIN_PER_PLATE, gaps + 1)


def stud_max_spacing(stud_size: str, floors_above: int) -> int | None:
    """Table R602.3(5) bearing-wall spacing, or None when not permitted."""
    row = STUD_MAX_SPACING_BEARING.get(str(stud_size))
    if row is None:
        return None
    return row.get(max(0, min(int(floors_above), 2)))


# ── IRC 2021 Table R507.3.1 deck footing size (Wren int-r1 L) ───────────────
# Minimum round footing diameter (inches) by tributary area (ft2 of deck
# supported by the post, footnote e), design load and soil bearing.
# Load is the greater of live load or ground snow (footnote b).
# Source: 2021 IRC Table R507.3.1, as reprinted in the City of Venus TX 2021
# IRC deck guide and the Town of Topsham ME deck permit handout; cross-checked
# against calculatingconcrete.com. Interpolation is permitted; extrapolation
# is not. Above 160 ft2 or 70 psf the table stops: engineer the footing.
# The older FOOTING_DIA_BY_TRIB / min_footing_dia above stays for the start
# card default (mainwindow) and smoke s18; it is NOT the IRC table.
DECK_FOOTING_TRIB_FT2 = (5, 20, 40, 60, 80, 100, 120, 140, 160)
DECK_FOOTING_DIA_IN: dict = {
    # (load psf, soil psf): diameters for DECK_FOOTING_TRIB_FT2
    (40, 1500): (8, 12, 16, 19, 22, 25, 27, 29, 31),
    (40, 2000): (8, 9, 14, 17, 19, 21, 23, 25, 27),
    (40, 3000): (8, 8, 12, 14, 16, 17, 19, 21, 22),
    (50, 1500): (8, 13, 17, 21, 24, 27, 30, 32, 34),
    (50, 2000): (8, 11, 15, 18, 21, 23, 26, 28, 30),
    (50, 3000): (8, 9, 13, 15, 17, 19, 21, 23, 24),
    (60, 1500): (8, 14, 19, 23, 26, 29, 32, 35, 37),
    (60, 2000): (8, 12, 16, 20, 23, 25, 28, 30, 32),
    (60, 3000): (8, 10, 14, 16, 19, 21, 23, 24, 26),
    (70, 1500): (8, 14, 20, 24, 28, 31, 34, 37, 40),
    (70, 2000): (8, 13, 17, 21, 24, 27, 30, 32, 34),
    (70, 3000): (8, 10, 14, 17, 20, 22, 24, 26, 28),
}
DECK_FOOTING_LOADS_PSF = (40, 50, 60, 70)
DECK_FOOTING_SOILS_PSF = (1500, 2000, 3000)
DECK_FOOTING_MAX_TRIB_FT2 = DECK_FOOTING_TRIB_FT2[-1]


def deck_footing_load_block(live_psf: float, snow_psf: float):
    """Table load column: the greater of live or snow, rounded up. None past 70."""
    load = max(float(live_psf or 0), float(snow_psf or 0))
    for blk in DECK_FOOTING_LOADS_PSF:
        if load <= blk:
            return blk
    return None


def deck_footing_soil_block(soil_psf: float):
    """Largest tabulated soil class not above the actual. None below 1500."""
    best = None
    for s in DECK_FOOTING_SOILS_PSF:
        if float(soil_psf or 0) >= s:
            best = s
    return best


def deck_footing_dia_in(trib_ft2: float, load_psf: float = 40,
                        soil_psf: float = 1500):
    """Min round footing diameter (in) from 2024 IRC Table R507.3.1.

    Interpolates between area rows; returns None when the area, load or soil
    is outside the table (do not extrapolate).
    """
    load = deck_footing_load_block(load_psf, 0)
    soil = deck_footing_soil_block(soil_psf)
    if load is None or soil is None:
        return None
    t = float(trib_ft2 or 0)
    if t > DECK_FOOTING_MAX_TRIB_FT2:
        return None
    row = DECK_FOOTING_DIA_IN[(load, soil)]
    areas = DECK_FOOTING_TRIB_FT2
    if t <= areas[0]:
        return float(row[0])
    for i in range(1, len(areas)):
        if t <= areas[i]:
            a0, a1 = areas[i - 1], areas[i]
            d0, d1 = row[i - 1], row[i]
            return d0 + (d1 - d0) * (t - a0) / (a1 - a0)
    return float(row[-1])


def deck_footing_order_dia_in(trib_ft2, min_dia_in=12, load_psf=40,
                              soil_psf=1500):
    """Even-inch tube the takeoff and Code Check share (Table R507.3.1).

    The interpolated table diameter, rounded up to the next even inch, not
    smaller than min_dia_in (the job's footing_dia_in floor). None when the
    area, load or soil is outside the table (do not extrapolate).
    """
    import math
    d = deck_footing_dia_in(trib_ft2, load_psf, soil_psf)
    if d is None:
        return None
    even = 2 * int(math.ceil(round(d / 2.0, 6)))
    return int(max(float(min_dia_in or 0), float(even)))


# -- IRC 2024 R502.5 floor girders: Table R602.7(2) (r9) ----------------------
# 2024 R502.5 "Allowable Girder and Header Spans" sends dimension-lumber
# girders to Tables R602.7(1), R602.7(2) and R602.7(3). The old R502.5(1) and
# R502.5(2) girder tables were in the 2015 and earlier editions. An interior
# floor girder (crawl space or basement beam under the joists) is the
# "girders and headers ... interior bearing walls" case, Table R602.7(2).
# R602.7(1) is for exterior bearing walls (roof snow columns); R602.7(3) is
# for open porches.
#
# Source: 2024 IRC chapter 6, Table R602.7(2), as published at
#   https://up.codes/viewer/virginia/irc-2021/chapter/6/wall-construction
# (read 2026-11-28; every value below was parsed from that text, 22 rows x 3
# widths) and cross-read against joistspan.com/headers (2024 IRC R602.7(2))
# and the LADBS bulletin P/BC 2023-004 Table 10 (one floor only). Values are
# maximum clear spans in inches (ft-in x 12 + in), No. 2 grade Douglas
# fir-larch, hem-fir, southern pine and spruce-pine-fir (all four species of
# the table; so species does not change the value). Table notes: spans may be
# interpolated for widths between those shown; the top of the girder is
# laterally braced by perpendicular framing (joists lapped over it) - else
# multiply 2x8/2x10/2x12 spans by 0.70 or design the girder.
#
# "Building width" is 12, 24 or 36 ft. LADBS Table 10 pairs the three widths
# with 6, 12 and 18 ft of tributary floor width carried by the girder, so a
# girder with a tributary width T is read at a building width of 2 x T.
GIRDER_R602_7_2_WIDTHS_FT = (12, 24, 36)
GIRDER_R602_7_2_SPANS_IN = {
    # floors supported -> {(plies, size): (span at 12 ft, 24 ft, 36 ft wide)}
    1: {   # One floor only
        (2, '2x4'): (49, 34, 28),     # 4-1 / 2-10 / 2-4
        (2, '2x6'): (73, 52, 42),     # 6-1 / 4-4 / 3-6
        (2, '2x8'): (93, 65, 53),     # 7-9 / 5-5 / 4-5
        (2, '2x10'): (110, 78, 63),   # 9-2 / 6-6 / 5-3
        (2, '2x12'): (129, 91, 75),   # 10-9 / 7-7 / 6-3
        (3, '2x8'): (116, 82, 67),    # 9-8 / 6-10 / 5-7
        (3, '2x10'): (137, 97, 79),   # 11-5 / 8-1 / 6-7
        (3, '2x12'): (162, 114, 93),  # 13-6 / 9-6 / 7-9
        (4, '2x8'): (134, 95, 77),    # 11-2 / 7-11 / 6-5
        (4, '2x10'): (159, 112, 92),  # 13-3 / 9-4 / 7-8
        (4, '2x12'): (187, 132, 108),  # 15-7 / 11-0 / 9-0
    },
    2: {   # Two floors
        (2, '2x4'): (31, 23, 19),     # 2-7 / 1-11 / 1-7
        (2, '2x6'): (47, 35, 29),     # 3-11 / 2-11 / 2-5
        (2, '2x8'): (60, 44, 37),     # 5-0 / 3-8 / 3-1
        (2, '2x10'): (71, 52, 43),    # 5-11 / 4-4 / 3-7
        (2, '2x12'): (83, 62, 51),    # 6-11 / 5-2 / 4-3
        (3, '2x8'): (75, 55, 46),     # 6-3 / 4-7 / 3-10
        (3, '2x10'): (89, 66, 54),    # 7-5 / 5-6 / 4-6
        (3, '2x12'): (104, 77, 64),   # 8-8 / 6-5 / 5-4
        (4, '2x8'): (86, 64, 53),     # 7-2 / 5-4 / 4-5
        (4, '2x10'): (102, 76, 63),   # 8-6 / 6-4 / 5-3
        (4, '2x12'): (121, 89, 74),   # 10-1 / 7-5 / 6-2
    },
}


def girder_table_width_ft(left_ft: float, right_ft: float | None = None) -> float:
    """Table R602.7(2) building width W_eq for an interior floor girder: the joist
    span on its left plus the joist span on its right (L_left + L_right), not
    2 x one bay. right_ft None: equal bays each side."""
    try:
        lf = float(left_ft or 0.0)
        rt = lf if right_ft is None else float(right_ft or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return lf + rt


def max_girder_span_in(plies: int, size: str, width_ft: float,
                       floors: int = 1) -> float | None:
    """Table R602.7(2) maximum girder span in inches, or None.

    None when the plies/size/floors are not in the table or the building
    width is outside 12-36 ft (the table allows interpolation between its
    widths, not extrapolation). width_ft is the table "building width"; for
    a floor girder pass 2 x its tributary width.
    """
    import math
    try:
        w = float(width_ft)
        key = (int(plies), str(size).strip().lower())
        row = GIRDER_R602_7_2_SPANS_IN.get(int(floors), {}).get(key)
    except (TypeError, ValueError):
        return None
    if row is None or not math.isfinite(w):
        return None
    xs = GIRDER_R602_7_2_WIDTHS_FT
    if w < xs[0] - 1e-9 or w > xs[-1] + 1e-9:
        return None
    for i in range(len(xs) - 1):
        if w <= xs[i + 1] + 1e-9:
            f = (w - xs[i]) / float(xs[i + 1] - xs[i])
            return row[i] + (row[i + 1] - row[i]) * f
    return float(row[-1])


# -- IRC 2021 Table R602.7(1): headers and girders, EXTERIOR bearing walls ----
# (r10) Source: 2021 IRC chapter 6, Table R602.7(1) "Girder spans and header
# spans for exterior bearing walls (maximum spans for Douglas fir-larch,
# hem-fir, southern pine and spruce-pine-fir and required number of jack
# studs)", as published at
#   https://up.codes/viewer/virginia/irc-2021/chapter/6/wall-construction
# (read 2026-11-28). All 75 rows x 9 columns x (span, NJ) below were parsed
# from that text and compared cell by cell with a second, independent
# transcription (joistspan.com/headers, "2021 IRC R602.7(1)"): 675 span cells
# and 675 NJ cells, no differences. Nothing was left out of the table.
#
# Layout: each cell is (maximum span in inches, NJ). Cells run snow-major:
# ground snow 30 psf at building widths 12/24/36 ft, then 50 psf, then 70 psf.
# NJ is the number of jack studs at each end (1 means an approved framing
# anchor may replace the jack stud, table note d).
# Table notes: No. 2 grade; building width is measured perpendicular to the
# ridge and may be interpolated between the widths shown; use the 30 psf
# column where ground snow is under 30 psf and roof live load is 20 psf or
# less; spans assume the top of the header is laterally braced (otherwise
# multiply 2x8/2x10/2x12 spans by 0.70 or design the header).
# The table has five supporting conditions; there is no three-floor row.
HEADER_R602_7_1_SNOW_PSF = (30, 50, 70)
HEADER_R602_7_1_WIDTHS_FT = (12, 24, 36)
HEADER_R602_7_1_SUPPORTING = (
    'roof_ceiling',                    # Roof and ceiling
    'roof_ceiling_1_center_floor',     # Roof, ceiling and one center-bearing floor
    'roof_ceiling_1_clear_floor',      # Roof, ceiling and one clear-span floor
    'roof_ceiling_2_center_floors',    # Roof, ceiling and two center-bearing floors
    'roof_ceiling_2_clear_floors',     # Roof, ceiling and two clear-span floors
)
HEADER_R602_7_1 = {
    'roof_ceiling': {
        (1, '2x6'): ((48, 1), (37, 2), (31, 2), (41, 1), (32, 2), (27, 2), (36, 2), (28, 2), (24, 2)),
        (1, '2x8'): ((61, 2), (47, 2), (39, 2), (52, 2), (40, 2), (34, 2), (46, 2), (36, 2), (30, 3)),
        (1, '2x10'): ((72, 2), (56, 2), (47, 2), (62, 2), (48, 2), (40, 3), (55, 2), (42, 3), (36, 3)),
        (1, '2x12'): ((85, 2), (65, 2), (55, 3), (73, 2), (56, 3), (47, 3), (65, 2), (50, 3), (42, 3)),
        (2, '2x4'): ((48, 1), (37, 1), (31, 1), (41, 1), (31, 1), (26, 1), (36, 1), (28, 1), (24, 1)),
        (2, '2x6'): ((72, 1), (55, 1), (46, 1), (61, 1), (47, 1), (39, 2), (54, 1), (42, 2), (35, 2)),
        (2, '2x8'): ((91, 1), (69, 1), (58, 2), (77, 1), (60, 2), (50, 2), (69, 1), (53, 2), (45, 2)),
        (2, '2x10'): ((108, 1), (82, 2), (69, 2), (92, 2), (71, 2), (59, 2), (81, 2), (63, 2), (53, 2)),
        (2, '2x12'): ((127, 2), (97, 2), (82, 2), (108, 2), (83, 2), (70, 2), (96, 2), (74, 2), (62, 3)),
        (3, '2x8'): ((113, 1), (87, 1), (73, 1), (97, 1), (75, 1), (63, 2), (86, 1), (66, 2), (56, 2)),
        (3, '2x10'): ((135, 1), (103, 1), (87, 2), (115, 1), (88, 2), (74, 2), (102, 1), (79, 2), (66, 2)),
        (3, '2x12'): ((158, 1), (121, 2), (102, 2), (135, 2), (104, 2), (88, 2), (120, 2), (93, 2), (78, 2)),
        (4, '2x8'): ((131, 1), (100, 1), (84, 1), (112, 1), (86, 1), (72, 1), (99, 1), (76, 1), (64, 2)),
        (4, '2x10'): ((155, 1), (119, 1), (100, 1), (133, 1), (102, 1), (86, 2), (118, 1), (91, 2), (76, 2)),
        (4, '2x12'): ((183, 1), (140, 1), (118, 2), (156, 1), (120, 2), (101, 2), (139, 1), (107, 2), (90, 2)),
    },
    'roof_ceiling_1_center_floor': {
        (1, '2x6'): ((39, 1), (31, 2), (26, 2), (36, 2), (28, 2), (24, 2), (33, 2), (26, 2), (22, 2)),
        (1, '2x8'): ((49, 2), (39, 2), (33, 2), (45, 2), (36, 2), (30, 3), (42, 2), (33, 2), (28, 3)),
        (1, '2x10'): ((59, 2), (46, 2), (39, 3), (54, 2), (42, 3), (36, 3), (49, 2), (39, 3), (33, 3)),
        (1, '2x12'): ((69, 2), (54, 3), (46, 3), (63, 2), (50, 3), (42, 3), (58, 3), (46, 3), (39, 4)),
        (2, '2x4'): ((39, 1), (30, 1), (26, 1), (36, 1), (28, 1), (24, 1), (32, 1), (26, 1), (22, 1)),
        (2, '2x6'): ((58, 1), (45, 1), (39, 2), (53, 1), (42, 2), (36, 2), (49, 1), (39, 2), (33, 2)),
        (2, '2x8'): ((73, 1), (58, 2), (49, 2), (67, 2), (53, 2), (45, 2), (62, 2), (49, 2), (42, 2)),
        (2, '2x10'): ((87, 2), (68, 2), (58, 2), (80, 2), (63, 2), (53, 2), (73, 2), (58, 2), (49, 2)),
        (2, '2x12'): ((102, 2), (80, 2), (68, 2), (94, 2), (74, 2), (63, 3), (86, 2), (68, 2), (58, 3)),
        (3, '2x8'): ((92, 1), (72, 1), (61, 2), (84, 1), (66, 2), (56, 2), (77, 1), (61, 2), (52, 2)),
        (3, '2x10'): ((109, 1), (86, 2), (73, 2), (100, 1), (79, 2), (67, 2), (92, 2), (73, 2), (62, 2)),
        (3, '2x12'): ((128, 2), (101, 2), (86, 2), (118, 2), (92, 2), (79, 2), (108, 2), (85, 2), (73, 2)),
        (4, '2x8'): ((106, 1), (83, 1), (71, 1), (97, 1), (76, 1), (65, 2), (89, 1), (71, 1), (60, 2)),
        (4, '2x10'): ((126, 1), (99, 2), (84, 2), (116, 1), (91, 2), (77, 2), (106, 1), (84, 2), (72, 2)),
        (4, '2x12'): ((148, 1), (116, 2), (99, 2), (136, 2), (107, 2), (91, 2), (124, 2), (99, 2), (84, 2)),
    },
    'roof_ceiling_1_clear_floor': {
        (1, '2x6'): ((35, 2), (27, 2), (23, 2), (33, 2), (25, 2), (21, 2), (31, 2), (24, 2), (20, 2)),
        (1, '2x8'): ((45, 2), (34, 2), (29, 3), (42, 2), (32, 2), (27, 3), (39, 2), (30, 3), (26, 3)),
        (1, '2x10'): ((53, 2), (41, 3), (34, 3), (50, 2), (38, 3), (32, 3), (47, 2), (36, 3), (30, 3)),
        (1, '2x12'): ((62, 2), (48, 3), (40, 3), (58, 3), (45, 3), (38, 4), (55, 3), (42, 3), (36, 4)),
        (2, '2x4'): ((35, 1), (27, 1), (22, 1), (33, 1), (25, 1), (21, 1), (31, 1), (24, 1), (20, 1)),
        (2, '2x6'): ((52, 1), (40, 2), (34, 2), (49, 1), (38, 2), (32, 2), (46, 1), (36, 2), (30, 2)),
        (2, '2x8'): ((66, 2), (51, 2), (43, 2), (62, 2), (48, 2), (40, 2), (58, 2), (45, 2), (38, 2)),
        (2, '2x10'): ((79, 2), (60, 2), (50, 2), (73, 2), (57, 2), (48, 2), (69, 2), (53, 2), (45, 3)),
        (2, '2x12'): ((93, 2), (71, 2), (59, 3), (86, 2), (67, 2), (56, 3), (81, 2), (63, 3), (53, 3)),
        (3, '2x8'): ((83, 1), (63, 2), (53, 2), (77, 1), (60, 2), (50, 2), (73, 1), (56, 2), (48, 2)),
        (3, '2x10'): ((99, 2), (75, 2), (63, 2), (92, 2), (71, 2), (60, 2), (87, 2), (67, 2), (56, 2)),
        (3, '2x12'): ((116, 2), (89, 2), (74, 2), (108, 2), (84, 2), (70, 2), (102, 2), (79, 2), (66, 3)),
        (4, '2x8'): ((96, 1), (73, 1), (61, 2), (89, 1), (69, 2), (58, 2), (84, 1), (65, 2), (55, 2)),
        (4, '2x10'): ((114, 1), (87, 2), (73, 2), (106, 1), (82, 2), (69, 2), (100, 1), (77, 2), (65, 2)),
        (4, '2x12'): ((134, 2), (102, 2), (86, 2), (125, 2), (96, 2), (81, 2), (118, 2), (91, 2), (77, 2)),
    },
    'roof_ceiling_2_center_floors': {
        (1, '2x6'): ((32, 2), (25, 2), (22, 2), (31, 2), (24, 2), (21, 2), (29, 2), (23, 2), (20, 2)),
        (1, '2x8'): ((41, 2), (32, 2), (28, 3), (39, 2), (31, 2), (26, 3), (37, 2), (29, 3), (25, 3)),
        (1, '2x10'): ((48, 2), (38, 3), (33, 3), (46, 2), (37, 3), (31, 3), (44, 2), (35, 3), (29, 3)),
        (1, '2x12'): ((57, 3), (45, 3), (38, 4), (54, 3), (43, 3), (37, 4), (51, 3), (41, 3), (35, 4)),
        (2, '2x4'): ((32, 1), (25, 1), (21, 1), (30, 1), (24, 1), (20, 1), (29, 1), (23, 1), (19, 1)),
        (2, '2x6'): ((48, 1), (38, 2), (32, 2), (45, 1), (36, 2), (31, 2), (43, 1), (34, 2), (29, 2)),
        (2, '2x8'): ((60, 2), (48, 2), (41, 2), (58, 2), (46, 2), (39, 2), (55, 2), (43, 2), (37, 2)),
        (2, '2x10'): ((72, 2), (57, 2), (48, 2), (68, 2), (54, 2), (46, 3), (65, 2), (51, 2), (44, 3)),
        (2, '2x12'): ((84, 2), (67, 2), (57, 3), (80, 2), (64, 3), (54, 3), (76, 2), (60, 3), (51, 3)),
        (3, '2x8'): ((76, 1), (60, 2), (51, 2), (72, 1), (57, 2), (49, 2), (68, 2), (54, 2), (46, 2)),
        (3, '2x10'): ((90, 2), (71, 2), (61, 2), (85, 2), (68, 2), (58, 2), (81, 2), (64, 2), (55, 2)),
        (3, '2x12'): ((106, 2), (84, 2), (71, 2), (101, 2), (80, 2), (68, 3), (96, 2), (76, 2), (64, 3)),
        (4, '2x8'): ((87, 1), (69, 1), (59, 2), (83, 1), (66, 2), (56, 2), (79, 1), (62, 2), (53, 2)),
        (4, '2x10'): ((104, 1), (82, 2), (70, 2), (99, 2), (78, 2), (67, 2), (94, 2), (74, 2), (63, 2)),
        (4, '2x12'): ((122, 2), (97, 2), (82, 2), (116, 2), (92, 2), (79, 2), (110, 2), (87, 2), (74, 2)),
    },
    'roof_ceiling_2_clear_floors': {
        (1, '2x6'): ((27, 2), (21, 2), (17, 2), (27, 2), (21, 2), (17, 3), (26, 2), (20, 2), (17, 3)),
        (1, '2x8'): ((34, 2), (26, 3), (22, 3), (34, 2), (26, 3), (22, 3), (33, 2), (25, 3), (22, 3)),
        (1, '2x10'): ((40, 2), (31, 3), (26, 3), (40, 3), (31, 3), (26, 4), (39, 3), (30, 3), (26, 4)),
        (1, '2x12'): ((48, 3), (36, 3), (31, 4), (48, 3), (36, 4), (31, 4), (46, 3), (36, 4), (30, 4)),
        (2, '2x4'): ((27, 1), (20, 1), (16, 1), (27, 1), (20, 1), (16, 1), (26, 1), (20, 1), (16, 2)),
        (2, '2x6'): ((40, 1), (30, 2), (26, 2), (40, 2), (30, 2), (26, 2), (39, 2), (30, 2), (25, 2)),
        (2, '2x8'): ((51, 2), (39, 2), (32, 2), (51, 2), (39, 2), (32, 2), (49, 2), (38, 2), (32, 3)),
        (2, '2x10'): ((60, 2), (46, 2), (38, 3), (60, 2), (46, 2), (38, 3), (58, 2), (45, 3), (38, 3)),
        (2, '2x12'): ((71, 2), (54, 3), (45, 3), (71, 2), (54, 3), (45, 3), (68, 2), (53, 3), (45, 3)),
        (3, '2x8'): ((63, 1), (48, 2), (41, 2), (63, 2), (48, 2), (41, 2), (61, 2), (47, 2), (40, 2)),
        (3, '2x10'): ((75, 2), (57, 2), (48, 2), (75, 2), (57, 2), (48, 2), (73, 2), (56, 2), (48, 3)),
        (3, '2x12'): ((89, 2), (68, 2), (57, 3), (89, 2), (68, 2), (57, 3), (86, 2), (66, 3), (56, 3)),
        (4, '2x8'): ((73, 1), (56, 2), (47, 2), (73, 1), (56, 2), (47, 2), (71, 1), (55, 2), (46, 2)),
        (4, '2x10'): ((87, 2), (66, 2), (56, 2), (87, 2), (66, 2), (56, 2), (84, 2), (65, 2), (55, 2)),
        (4, '2x12'): ((102, 2), (78, 2), (66, 2), (102, 2), (78, 2), (66, 2), (99, 2), (76, 2), (64, 3)),
    },
}


def header_span_r602_7_1(size: str, plies: int, building_width_ft: float,
                         ground_snow_psf: float = 30.0,
                         supporting: str = 'roof_ceiling'):
    """2024 IRC Table R602.7(1): (max span in inches, NJ) or None.

    Headers and girders in an EXTERIOR bearing wall, No. 2 grade DF-L, HF, SP
    or SPF (one value for all four). Example, two 2x8s under roof and ceiling,
    24 ft wide building, 30 psf ground snow (table value 5-9, one jack stud):

        >>> header_span_r602_7_1('2x8', 2, 24, 30)
        (69.0, 1)

    size             '2x4' ... '2x12' (the lumber), plies is 1 to 4.
    building_width_ft  12 to 36. Interpolated linearly between 12/24/36 (table
                     note allows it); NJ is the larger of the two neighbours.
                     Outside 12-36 returns None (no extrapolation).
    ground_snow_psf  rounded UP to the 30/50/70 column (30 or less reads the
                     30 psf column, per the table note); over 70 returns None.
    supporting       one of HEADER_R602_7_1_SUPPORTING, default 'roof_ceiling'.

    None means "not in the table" for any size/plies/supporting combination
    the table does not list (for example 1-ply 2x4 or 4-ply 2x6), or for a
    value that is not a number.
    """
    import math
    try:
        plies_i = int(plies)
        w = float(building_width_ft)
        snow = float(ground_snow_psf)
        sz = str(size).strip().lower()
        if '-' in sz:                      # accept '2-2x8' as well
            sz = sz.split('-', 1)[1]
        rows = HEADER_R602_7_1.get(str(supporting))
    except (TypeError, ValueError):
        return None
    if rows is None or not (math.isfinite(w) and math.isfinite(snow)):
        return None
    row = rows.get((plies_i, sz))
    if row is None or snow < 0:
        return None
    col = next((i for i, s in enumerate(HEADER_R602_7_1_SNOW_PSF) if snow <= s), None)
    if col is None:
        return None
    xs = HEADER_R602_7_1_WIDTHS_FT
    if w < xs[0] - 1e-9 or w > xs[-1] + 1e-9:
        return None
    cells = row[col * 3: col * 3 + 3]
    for i in range(len(xs) - 1):
        if w <= xs[i + 1] + 1e-9:
            f = (w - xs[i]) / float(xs[i + 1] - xs[i])
            (s0, n0), (s1, n1) = cells[i], cells[i + 1]
            if f <= 1e-9:
                return float(s0), int(n0)
            if f >= 1 - 1e-9:
                return float(s1), int(n1)
            return s0 + (s1 - s0) * f, max(int(n0), int(n1))
    return float(cells[-1][0]), int(cells[-1][1])


# ── OWNER5 (GC-17 P0-H6): crawl space ventilation, 2024 IRC R408.2 ───────────
# 1 sq ft of net free vent area per 150 sq ft of crawl, or per 1,500 sq ft
# with a Class I vapor retarder ground cover (exception), and one vent within
# 3 ft of each corner. The vent's own net free area is the product label's;
# CRAWL_VENT_NET_SF_EACH is the app's assumed 8x16 vent (check the label).
CRAWL_VENT_SF_PER_NET_SF = 150.0
CRAWL_VENT_SF_PER_NET_SF_COVERED = 1500.0
CRAWL_VENT_CORNER_FT = 3.0
CRAWL_VENT_NET_SF_EACH = 0.33
CRAWL_GROUND_COVER_UP_WALL_FT = 0.5     # turned up the foundation wall
CRAWL_GROUND_COVER_ROLL_SF = 1000.0     # 6-mil poly roll

# ── OWNER5 (GC-17 P0-H7): insulation R-values, PROVISIONAL ────────────────────
# GC-17 values for climate zone 4A. HOLD: to be checked against the 2024 IRC
# Table N1102.1.3 before they are final; the takeoff reads them from here.
INSUL_PROVISIONAL = True
INSUL_CLIMATE_ZONE = '4A'
INSUL_WALL_2X6_R = 21         # 2x6 cavity batt (the R-20 wall row)
INSUL_CEILING_R = 60          # ceiling / attic minimum
INSUL_FLOOR_R = 19            # floor over a vented crawl or piers
INSUL_PROVISIONAL_NOTE = ('provisional R-value, to be checked against 2024 IRC '
                          'Table N1102.1.3')
