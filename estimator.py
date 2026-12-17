"""
DennCad — Material Estimator
Calculates a full bill-of-materials from the canvas scene items.

Units throughout: inches (scene units).  Feet conversions are done only at
output time.  All public inputs in EstimatorSettings use feet or inches as
noted in the field docstring.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from dataclasses import dataclass, field, replace
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional

import irc2024_tables as _T  # B3: one code-edition module (2024 IRC)
from takeoff_rules import station_count as _tr_station_count  # B3 (GC B4-7)
from takeoff_rules import STOCK_LENGTHS_FT  # B3 GC 11:32: 8/10/12/14/16 ft
from takeoff_rules import ceil_qty  # B3 GC 15:30: ceil(round(x, 6))
from takeoff_rules import label_is_deck as _tr_label_is_deck  # one deck-name rule
# Code cites in one block, read from the code-edition module (B2's
# cq-fix-b2 2edc24d block has the same names; on merge keep these).
IRC_EDITION = _T.IRC_EDITION                    # '2024 IRC'
CEILING_JOIST_CITE = _T.CEILING_JOIST_SECTION   # 'R802.5'
RAFTER_CITE = _T.RAFTER_SECTION                 # 'R802.4'
from roof_hardware_data import (
    BRACE_STOCK_FT, RIDGE_2X8_DEPTH_IN, RIDGE_TYPE_LVL,
    gable_roof_geometry, hardware_run_length_in, plumb_cut_depth_in,
    ridge_needs_engineered, ridge_type_for_stick, roof_hardware_points,
    truss_stations_in, station_count,
)

# ── Stock lumber lengths available for purchase ───────────────────────────────

_ALL_STOCK_FT = [8, 10, 12, 14, 16, 18, 20]

# Code-edition cites for the roof warnings and notes come from irc2024_tables
# (imported at the top of this file; this batch's own block was swapped out).


# ── Lumber schedule helper ────────────────────────────────────────────────────

class LumberSchedule:
    """Groups a list of required raw lengths into purchasable stock lengths."""

    def __init__(self, stock_lengths_ft: list[int] | None = None):
        self._stock = sorted(stock_lengths_ft or list(STOCK_LENGTHS_FT))

    def round_up(self, raw_ft: float) -> int:
        """Return the smallest available stock length >= raw_ft.

        A member longer than every stock length is returned as the next even
        foot (a special-order / spliced length) rather than clamped down — so
        long members are never silently under-counted.
        """
        for s in self._stock:
            if s >= raw_ft:
                return s
        return int(ceil_qty(raw_ft / 2.0) * 2)

    def fill_run(self, length_ft: float) -> dict[int, int]:
        """Break one CONTINUOUS run (plate, band, ledger, ridge…) into stock
        pieces, greedy largest-first.  Returns {stock_length: count}.

        The off-cuts are the inherent waste, so callers must NOT add a separate
        waste factor on top of this result.
        """
        counts: dict[int, int] = {}
        if length_ft <= 0:
            return counts
        stock_desc = sorted(self._stock, reverse=True)
        smallest   = stock_desc[-1]
        remaining  = float(length_ft)
        guard = 0
        while remaining > 0.05 and guard < 100000:
            guard += 1
            piece = next((s for s in stock_desc if s <= remaining + 1e-6), smallest)
            counts[piece] = counts.get(piece, 0) + 1
            remaining -= piece
        return counts

    def fill_run_best(self, length_ft: float) -> dict[int, int]:
        """Cover one continuous run with stock lengths, minimizing total
        purchased LF and then board count.

        Example with 8/10/12/16 stock: greedy fill_run on a 30 ft run buys 16+12+8 (36 ft).
        This packs to a minimum cover (30 ft exactly, e.g. 10+10+10 or
        12+10+8; 16+16 = 32 ft is better than greedy but not minimum LF).
        Off-cuts are the waste; callers must not add a separate waste
        factor. B3 GC 12:00: every continuous run in the estimator uses this
        (plates, bands/rims, girders, deck runs, fascia/barge, braces), so
        adding a stock length can never raise the feet bought on a run.
        fill_run (greedy) is kept for callers outside the takeoff.
        """
        counts: dict[int, int] = {}
        if length_ft <= 0:
            return counts
        stock = [int(s) for s in self._stock if int(s) > 0]
        if not stock:
            return self.fill_run(length_ft)
        stock = sorted(set(stock))
        need = int(ceil_qty(length_ft - 1e-9))
        if need <= 0:
            return counts
        max_s = max(stock)
        limit = need + max_s
        inf = 10 ** 9
        # dp[t] = (boards, -longest, prev_t, piece) for exact total t.
        # Secondary key -longest prefers leftover mixes that use longer
        # boards when LF and board count tie (12+10+8 over 10+10+10).
        best = [(inf, 0, -1, 0)] * (limit + 1)
        best[0] = (0, 0, -1, 0)
        for t in range(limit + 1):
            boards, longest, _, _ = best[t]
            if boards >= inf:
                continue
            for piece in stock:
                nt = t + piece
                if nt > limit:
                    continue
                cand = (boards + 1, -max(longest, piece), t, piece)
                if cand[:2] < best[nt][:2]:
                    best[nt] = cand
        chosen = None
        for t in range(need, limit + 1):
            boards, longest, _, _ = best[t]
            if boards >= inf:
                continue
            key = (t, boards, longest)
            if chosen is None or key < chosen[0]:
                chosen = (key, t)
        if chosen is None:
            return self.fill_run(length_ft)
        t = chosen[1]
        while t > 0:
            _boards, _longest, prev, piece = best[t]
            if piece <= 0 or prev < 0:
                break
            counts[piece] = counts.get(piece, 0) + 1
            t = prev
        return counts or self.fill_run(length_ft)

    def summarize(self, raw_lengths_ft: list[float]) -> dict[int, int]:
        """
        Given a list of required piece lengths (ft), return a dict mapping
        stock length → number of pieces needed.  Use for DISCRETE members
        (studs, joists, rafters); use fill_run() for continuous runs.
        """
        counts: dict[int, int] = {}
        for raw in raw_lengths_ft:
            stock = self.round_up(raw)
            counts[stock] = counts.get(stock, 0) + 1
        return counts

    def total_linear_ft(self, summary: dict[int, int]) -> float:
        return sum(length * count for length, count in summary.items())


# ── Data classes ──────────────────────────────────────────────────────────────

@dataclass
class ReportLine:
    category: str
    description: str
    qty: float
    unit: str          # 'pcs', 'lf', 'sqft', 'bags', 'gal', 'rolls', 'each'
    notes: str = ''
    unit_price: float = 0.0
    labor_hours: float = 0.0
    # Material list fields (owner's format). Filled by MaterialReport.add;
    # see list_fields() / render_material_list().
    section: str = ''
    subsection: str = ''
    section_note: str = ''
    list_qty: float = 0.0
    size: str = ''
    length_ft: float = 0.0
    length_in: float = 0.0
    use_note: str = ''
    profile: str = ''
    key: str = ''
    display: str = ''
    display_fmt: str = field(default='', repr=False, compare=False)
    # House list: material label line printed above this line (owner style).
    list_label: str = field(default='', repr=False, compare=False)
    list_count: bool = field(default=True, repr=False, compare=False)
    list_overrides: dict = field(default_factory=dict, repr=False, compare=False)
    # Price row text that priced this line (app_defaults.apply_prices).
    price_match: str = field(default='', repr=False, compare=False)
    # A grouped line (one line for N identical doors/windows): a price row's
    # labor hours are per unit, as when each unit was its own line (GC F7).
    labor_per_unit: bool = field(default=False, repr=False, compare=False)

    def refresh_list_fields(self, style: str = 'house') -> None:
        vals = list_fields(self.category, self.description, self.qty,
                           self.unit, self.notes, style, self.list_overrides)
        for k, v in vals.items():
            setattr(self, k, v)

    def purchase_qty(self) -> float:
        """The quantity shown in the Qty column, and the one that is priced.

        Counted units round up to whole pieces (lbs too: nails and screws
        are bought by the whole pound or 1 lb box, CP-UI-053); cubic yards
        round up to 0.1; other measured units show one decimal. Extension and per-unit labor use this same
        number, so Qty x Unit price = Extension (CP-UI-006).
        """
        q = float(self.qty or 0)
        if self.unit in _QTY_COUNT_UNITS:
            return float(math.ceil(round(q, 6)))
        if self.unit == 'cu yd':
            return round_cuyd_up(q)
        return float(f'{q:.1f}')

    def qty_str(self) -> str:
        q = self.purchase_qty()
        if self.unit in _QTY_COUNT_UNITS:
            return str(int(q))
        return f'{q:.1f}'

    def price_cents(self) -> float:
        """Unit price rounded to cents, as displayed."""
        return _cents(getattr(self, 'unit_price', 0) or 0)

    def extension(self) -> float:
        """Displayed qty x displayed unit price, rounded to cents."""
        price = self.price_cents()
        if not price:
            return 0.0
        return _cents(Decimal(repr(self.purchase_qty())) * Decimal(repr(price)))

    def hours_shown(self) -> float:
        return _cents(getattr(self, 'labor_hours', 0) or 0)

    def labor_cost(self, rate: float) -> float:
        """Displayed hours x labor rate, rounded to cents."""
        hours = self.hours_shown()
        if not hours or not rate:
            return 0.0
        return _cents(Decimal(repr(hours)) * Decimal(repr(_cents(rate))))


# Units whose Qty is a whole purchase count (ReportLine.qty_str).
_QTY_COUNT_UNITS = ('pcs', 'bags', 'rolls', 'each', 'sheets', 'set',
                    'tube', 'box', 'boxes', 'pairs', 'bundles', 'squares',
                    'section', 'ref', 'note', 'allowance', 'tubes', 'lb', 'lbs')


def _cents(value) -> float:
    """Round to cents, half up (as an invoice does)."""
    if not isinstance(value, Decimal):
        value = Decimal(repr(float(value or 0)))
    return float(value.quantize(Decimal('0.01'), ROUND_HALF_UP))


def money_str(value) -> str:
    return f'${_cents(value):,.2f}'


# House / garage / shed reports reuse the deck-era category keys. The keys
# stay (checks, filters and tests read them); only the printed name changes
# with the project type (CP-UI-049).
_ENCLOSED_CATEGORY_LABELS = {
    'Substructure': 'Floor Framing',
    'Decking / Subfloor': 'Subfloor',
    'Wall / Rail Framing': 'Wall Framing',
}
_DECK_ONLY_TYPES = ('deck', 'pole_barn')


# ── Material list format (owner template, Nov 27 2026) ────────────────────────
# Every ReportLine also carries list fields in the owner's own layout. The
# description, qty, unit and notes are untouched (checker substrings, CSV).

POLE_BARN_SECTIONS = [
    'Posts', 'Skirt', 'Girts', 'Bands', 'Purlins', 'Bracing', 'Trusses',
    'Concrete', 'Metal', 'Drip edge', 'Ridge cap', 'Fascia', 'Rake',
    'Corners', 'Base trim', 'Wainscot trim', 'Jmold', 'OH door trim', 'Soffit', 'Closures',
    'Screws', 'Butyl', 'Sealant', 'Carriage bolts', 'Hurricane ties', 'Nails',
    'Doors', 'Windows', 'Hardware', 'Other',
]
HOUSE_SECTIONS = [
    'Footings', 'Foundation', 'Sill', 'Floor', 'Walls', 'Roof', 'Sheathing',
    'Roofing', 'Siding/trim', 'Gutters & soffit', 'Doors/windows', 'Fasteners',
    'Deck',
    # Inside, after the shell is dried in:
    'Stairs', 'Plumbing', 'Electrical', 'HVAC', 'Insulation', 'Drywall',
    'Paint', 'Flooring', 'Interior trim', 'Cabinets & fixtures', 'Site',
    'Other',
]
# Owner-supplied furniture stays in the report (FF&E) but not on the list.
HOUSE_LIST_DROP = ('Furnishings',)
METAL_SUBSECTIONS = ['Walls', 'Roof']
SECTION_NOTES = {
    'Bands': 'trusses sit on these. Full run interior and exterior.',
}
LIST_FIELDS = ('section', 'subsection', 'section_note', 'list_qty', 'size',
               'length_ft', 'length_in', 'use_note', 'profile', 'key',
               'display')
_PB_TRIM = ('Drip edge', 'Ridge cap', 'Fascia', 'Rake', 'Base trim', 'Wainscot trim',
            'Jmold', 'OH door trim', 'Soffit')
_PB_SECTION_WORDS = {
    'Posts': ('columns?', 'posts?'), 'Skirt': ('skirt', 'boards?'),
    'Girts': ('girts?',), 'Bands': ('bands?', 'boards?'),
    'Purlins': ('purlins?',), 'Bracing': ('braces?', 'bracing'),
    'Doors': ('doors?',), 'Windows': ('windows?',),
}
_LIST_SKIP_UNITS = ('note', 'ref')
_COUNT_UNITS = {'pcs', 'bags', 'rolls', 'each', 'sheets', 'set', 'tube', 'box',
                'boxes', 'pairs', 'bundles', 'squares', 'section', 'ref',
                'note', 'allowance', 'tubes'}
_FASTENER_RE = re.compile(
    r'\b(nails?|screws?|spikes?|hurricane|truss clip|hangers?|connectors?|'
    r'lag|bolts?|staples?|ties?)\b', re.I)


def _is_count(unit: str) -> bool:
    u = (unit or '').strip().lower()
    return u.split(' ')[0] in _COUNT_UNITS if u else True


def round_cuyd_up(q: float) -> float:
    """Cubic yards as bought: round UP to 0.1, never short of the need (GC F1).

    One helper for the estimate table, the CSV, the plain view, and the
    owner's count list.
    """
    return round(math.ceil(round(float(q) * 10.0, 6)) / 10.0, 1)


def _num(q: float, count: bool, unit: str = '') -> str:
    if (unit or '').strip().lower() == 'cu yd':
        q = round_cuyd_up(q)
        count = False
    if count:
        return str(int(ceil_qty(round(float(q), 6))))
    s = f'{float(q):.1f}'
    return s[:-2] if s.endswith('.0') else s


# Cased opening (CQ r5 item 11): an interior wall opening with no door,
# hosted on a wall like a door. Field names in ONE place; CQ confirms the
# final names when the item lands in the canvas.
CASED_OPENING_KEYS = {
    'type': 'cased_opening',        # item 'type'
    'width': 'width_in',            # opening width, inches
    'wall': 'wall_thickness_in',    # wall thickness, inches (jamb width)
    'height': 'height_in',          # optional; default CASED_OPENING_HEIGHT_IN
}
CASED_OPENING_HEIGHT_IN = 80.0
CASED_OPENING_WIDTH_IN = 36.0


def _cased_wh(d: dict) -> tuple[float, float, float]:
    """(width_in, height_in, wall_thickness_in) of a cased opening dict."""
    k = CASED_OPENING_KEYS
    w = float(d.get(k['width']) or CASED_OPENING_WIDTH_IN)
    h = float(d.get(k['height']) or CASED_OPENING_HEIGHT_IN)
    t = float(d.get(k['wall']) or 4.5)
    return w, h, t


SUPPLY_REGISTER_RULE = ('1 per room, +1 per full 200 sqft over 200; kitchen +1; '
                        'every room, bath and kitchen at least 1')
READY_MIX_MIN_CUYD = 1.0    # auto concrete: job total at/over this comes by truck

_SINGULAR_UNITS = {
    'sets': 'set', 'tubes': 'tube', 'sections': 'section', 'boxes': 'box',
    'rolls': 'roll', 'bags': 'bag', 'sheets': 'sheet', 'pairs': 'pair',
    'bundles': 'bundle', 'squares': 'square', 'buckets': 'bucket',
    'kits': 'kit', 'cans': 'can', 'pails': 'pail', 'packs': 'pack',
    'coils': 'coil', 'spools': 'spool', 'lengths': 'length', 'pieces': 'piece',
    'tubs': 'tub', 'cartons': 'carton', 'gallons': 'gallon', 'lbs': 'lb'}
_SINGULAR_RX = re.compile(r'^1 (' + '|'.join(_SINGULAR_UNITS) + r')\b')


_FRAC_LEAD = re.compile(
    r'^\{q\}-((?:\d+-)?\d+/\d+"(?:\s*x\s*\d+(?:[.-]\d+)?(?:/\d+)?")?)\s*(.*)$')
# Owner (Nov 28, 12:23 AM): keep his 'count-size' style and put the
# material on a label line above it, as his template does ('Carriage bolts'
# over '53-1/2"x10" with nut and washer'). Item text after the size drops
# the noun the label already names. First match wins; anything else with a
# fractional size is labelled with its own words.
_FRAC_LABELS = (
    (r'j-bolt anchor', 'Anchor bolts', 'J-bolt with nut and washer'),
    (r'anchor bolt', 'Anchor bolts', 'with nut and washer'),
    (r'plywood header spacer', 'Header spacer', 'plywood'),
    (r'plywood gusset plates?', 'Gusset plates', 'plywood'),
    (r'guard post carriage bolts?', 'Carriage bolts', 'guard post'),
    (r'carriage bolts?', 'Carriage bolts', 'with nut and washer'),
    (r'ledger lag screws?(.*)', 'Lag screws', r'ledger\1'),
    (r'ledger lag bolts?(.*)', 'Lag bolts', r'ledger\1'),
    (r'p-trap assembly', 'P-trap', 'assembly'),
    (r'angle stop valves?', 'Angle stops', ''),
    (r'ball valves?', 'Ball valve', ''),
    (r'flex water connectors?', 'Water heater connectors', 'flex'),
    (r'braided supply lines?', 'Supply lines', 'braided'),
    (r'toilet supply lines?', 'Supply lines', 'toilet'),
)


_LVL_LEAD = re.compile(
    r"""^\{q\}-(1-3/4"x(?:\d+-\d+/\d+|\d+/\d+|\d+)"x\d+(?:\.\d+)?')\s*(.*)$"""
)


def _frac_label(fmt: str) -> tuple[str, str]:
    """(display_fmt, label) for a house list line whose count runs into a
    fractional size: the owner's '38-1/2"x10" with nut and washer' under an
    'Anchor bolts' label line. Other lines come back unchanged, label ''."""
    m = _LVL_LEAD.match(fmt)
    if m:
        size, rest = m.group(1), m.group(2).strip()
        rest = re.sub(r'(?i)\blvl\b|\bheaders?\b', '', rest).strip()
        rest = re.sub(r'\s+', ' ', rest).strip()
        return '{q}-' + size + (f' {rest}' if rest else ''), 'LVL header'
    m = _FRAC_LEAD.match(fmt)
    if not m:
        return fmt, ''
    size = re.sub(r'\s*x\s*', 'x', m.group(1))
    rest = m.group(2).strip()
    label = ''
    for rx, lab, rpl in _FRAC_LABELS:
        k = re.fullmatch(rx, rest, re.I)
        if k:
            label, rest = lab, k.expand(rpl).strip()
            break
    if not label:
        label = (rest[:1].upper() + rest[1:]) if rest else 'Item'
    return '{q}-' + size + (f' {rest}' if rest else ''), label


def _qfill(fmt: str, q: float, count: bool, style: str = 'house',
           unit: str = '') -> str:
    """A display format with its quantity filled in; on a house list a
    quantity of 1 takes the singular unit ('1 set', not '1 sets')."""
    out = fmt.replace('{q}', _num(q, count, unit))
    if style != 'pole_barn':
        out = _SINGULAR_RX.sub(lambda m: '1 ' + _SINGULAR_UNITS[m.group(1)], out)
    return out


def _ft_str(ft: float) -> str:
    """10.5 → 10'6\"   12 → 12'."""
    inches = int(round(float(ft) * 12))
    f, i = divmod(inches, 12)
    return f"{f}'" + (f'{i}"' if i else '')


def _opening_str(w_in: float, h_in: float) -> str:
    """Door/window size the way the owner writes it: 3x3, 3-0x6-8."""
    def part(v):
        f, i = divmod(int(round(v)), 12)
        return f, i
    (wf, wi), (hf, hi) = part(w_in), part(h_in)
    if wi == 0 and hi == 0:
        return f'{wf}x{hf}'
    return f'{wf}-{wi}x{hf}-{hi}'


def _slug(*parts) -> str:
    s = '|'.join(str(p) for p in parts).lower()
    return re.sub(r'[^a-z0-9|/."\'@-]+', '-', s).strip('-')


def list_section(category: str, description: str, style: str):
    """(section, subsection) for one line in the given list style."""
    c, d = category or '', (description or '').lower()
    if style == 'pole_barn':
        if 'hurricane' in d or re.search(r'truss[- ]to[- ]', d) or 'h2.5' in d:
            return 'Hurricane ties', ''
        if 'carriage bolt' in d:
            return 'Carriage bolts', ''
        if re.search(r'\bnails?\b|\bspikes?\b', d):
            return 'Nails', ''
        rules = (('screw', 'Screws'),
                 ('butyl', 'Butyl'), ('sealant', 'Sealant'), ('caulk', 'Sealant'),
                 ('closure', 'Closures'), ('soffit', 'Soffit'),
                 ('overhead door trim', 'OH door trim'),
                 ('oh door trim', 'OH door trim'), ('j-mold', 'Jmold'),
                 ('jmold', 'Jmold'), ('j-channel', 'Jmold'),
                 ('wainscot trim', 'Wainscot trim'),
                 ('base trim', 'Base trim'), ('corner', 'Corners'),
                 ('rake', 'Rake'), ('fascia', 'Fascia'),
                 ('ridge cap', 'Ridge cap'), ('drip edge', 'Drip edge'))
        for word, sec in rules:
            if word in d:
                return sec, ''
        if 'panel' in d and ('metal' in d or 'Cladding' in c):
            return 'Metal', ('Roof' if 'roof' in d else 'Walls')
        if d.startswith('metal roofing ('):      # roof sheets, count @ length
            return 'Metal', 'Roof'
        if 'bracket' in d or 'lag bolt' in d:
            return 'Hardware', ''
        if 'door' in d:
            return 'Doors', ''
        if 'window' in d:
            return 'Windows', ''
        # Gravel and crushed stone are not concrete (GC item 27): Other.
        if 'gravel' in d or 'crushed stone' in d:
            return 'Other', ''
        for words, sec in ((('concrete', 'bag', 'ready-mix'), 'Concrete'),
                           (('truss',), 'Trusses'),
                           (('brac', 'knee'), 'Bracing'),
                           (('purlin', 'ridge board'), 'Purlins'),
                           (('band', 'header', 'carrier'), 'Bands'),
                           (('girt', 'nailer'), 'Girts'),
                           (('skirt', 'splash'), 'Skirt'),
                           (('column', 'post', 'uplift'), 'Posts')):
            if any(w in d for w in words):
                return sec, ''
        if 'Girt' in c:
            return 'Girts', ''
        if 'Hardware' in c:
            return 'Hardware', ''
        return 'Other', ''

    structural = ('Substructure', 'Decking / Subfloor', 'Wall / Rail Framing',
                  'Structural Hardware', 'Roof Framing', 'Exterior Finish',
                  'Roofing Materials', 'Concrete & Footings')
    if c == 'Deck':
        return 'Deck', ''
    if c == 'Allowances':
        for words, sec in ((('garage slab',), 'Foundation'),
                           (('overhead', 'lockset'), 'Doors/windows'),
                           (('flashing',), 'Roofing'),
                           (('gutter', 'downspout', 'fascia', 'soffit'),
                            'Gutters & soffit'),
                           (('cabinet', 'countertop', 'vanity'),
                            'Cabinets & fixtures')):
            if any(w in d for w in words):
                return sec, ''
        return 'Other', ''
    if 'snap tie' in d or 'form tie' in d:
        return 'Foundation', ''
    if (re.search(r'\bpaint|\bprimer\b|\bstain\b', d) and 'brush' not in d
            and c in ('Finish & Paint', 'Drywall & Finishing', 'Drywall',
                      'Interior Trim', 'Exterior Finish')):
        return 'Paint', ''
    if ('anchor' in d and '1/2"' in d and 'post base' not in d
            and 'wet concrete' not in d):
        return 'Sill', ''
    if any(w in d for w in ('mudsill', 'sill plate', 'sill seal', 'sill gasket')):
        return 'Sill', ''
    if c == 'Concrete & Footings':
        if any(w in d for w in ('footing', 'ftg', 'pier', 'sonotube', 'tube form')):
            return 'Footings', ''
        if _FASTENER_RE.search(d):
            return 'Fasteners', ''
        return 'Foundation', ''
    if c.startswith('Stairs'):
        return 'Stairs', ''
    if c in structural and _FASTENER_RE.search(d):
        return 'Fasteners', ''
    if c == 'Finish & Paint':
        # Exterior paint and caulk go with the siding; the rest is the
        # interior finish (drywall, mud, tape, primer, wall paint).
        return ('Siding/trim', '') if 'exterior' in d else ('Drywall', '')
    if c in ('Wall / Rail Framing', 'Roof Framing', 'Exterior Finish') and (
            'sheathing' in d or 'osb' in d or 'housewrap' in d or 'tyvek' in d
            or 'seam tape' in d):
        return 'Sheathing', ''
    table = (('Substructure', 'Floor'), ('Decking / Subfloor', 'Floor'),
             ('Wall / Rail Framing', 'Walls'), ('Structural Hardware', 'Fasteners'),
             ('Roof Framing', 'Roof'), ('Roofing Materials', 'Roofing'),
             ('Exterior Finish', 'Siding/trim'), ('Finish & Paint', 'Siding/trim'),
             ('Doors & Windows', 'Doors/windows'), ('Doors', 'Doors/windows'),
             ('Windows', 'Doors/windows'), ('Insulation', 'Insulation'),
             ('Drywall', 'Drywall'), ('Drywall & Finishing', 'Drywall'),
             ('Flooring', 'Flooring'),
             ('Interior Trim', 'Interior trim'))
    for cat, sec in table:
        if c == cat:
            return sec, ''
    for pre, sec in (('Plumbing', 'Plumbing'), ('Electrical', 'Electrical'),
                     ('Low Voltage', 'Electrical'), ('Fire & Life', 'Electrical'),
                     ('Security', 'Electrical'), ('HVAC', 'HVAC'),
                     ('Kitchen', 'Cabinets & fixtures'),
                     ('Laundry', 'Cabinets & fixtures'),
                     ('Bath', 'Cabinets & fixtures'),
                     ('Masonry', 'Cabinets & fixtures'),
                     ('Furniture', 'Furnishings'), ('Furnishings', 'Furnishings'),
                     ('Recreation', 'Furnishings'), ('Commercial', 'Furnishings'),
                     ('Site', 'Site'), ('Vehicles', 'Furnishings')):
        if c.startswith(pre):
            return sec, ''
    # Pergola / carport / gazebo / porch: 'Carport – Roof Framing' etc.
    tail = c.split('–')[-1].lower()
    if _FASTENER_RE.search(d) or 'hardware' in tail:
        return 'Fasteners', ''
    for word, sec in (('footing', 'Footings'), ('slab', 'Foundation'),
                      ('roofing', 'Roofing'), ('roof', 'Roof'),
                      ('floor', 'Floor'), ('deck', 'Floor'), ('rail', 'Walls'),
                      ('beam', 'Roof'), ('finish', 'Siding/trim')):
        if word in tail:
            return sec, ''
    return 'Other', ''


def _clean_use(text: str) -> str:
    t = re.sub(r'\([^)]*\)', ' ', text)
    t = re.sub(r'\bpressure[- ]treated\b|\bPT\b', 'treated', t)
    t = re.sub(r'\b(lumber|stock)\b', ' ', t, flags=re.I)
    t = t.replace('×', ' ').replace(' x ', ' ')
    return re.sub(r'\s+', ' ', t).strip(' -—,:').lower()


def list_fields(category: str, description: str, qty: float, unit: str,
                notes: str = '', style: str = 'house',
                overrides: dict | None = None) -> dict:
    """Structured list fields plus the display string for one line."""
    ov = dict(overrides or {})
    desc = description or ''
    sec, sub = list_section(category, desc, style)
    if style != 'pole_barn' and category == 'Deck':
        desc = re.sub(r'^[^:"]{1,30}:\s*', '', desc)   # 'Rear Deck: ' (section says it)
    d = desc.lower()
    sec = ov.get('section', sec)
    sub = ov.get('subsection', sub)
    count = _is_count(unit)
    lq = float(qty)
    size = ''
    length_ft = 0.0
    length_in = 0.0
    use = ''
    profile = ''
    parens = re.findall(r'\(([^)]*)\)', desc)

    # Length: "× 28'", "pcs @ 8'", "(10 ft section)", "10'6\"", "12ft"
    m = (re.search(r"[×x]\s*(\d+(?:\.\d+)?)'(?!\d)", desc)
         or re.search(r"@\s*(\d+(?:\.\d+)?)'", unit or ''))
    if m:
        length_ft = float(m.group(1))
    else:
        m = re.search(r"(\d+)'(\d+)\"", desc)
        if m:
            length_ft = int(m.group(1)) + int(m.group(2)) / 12.0
        else:
            m = re.search(r'(\d+(?:\.\d+)?)\s*(?:ft|foot)\b', desc)
            if m:
                length_ft = float(m.group(1))
    for p in parens:
        if any(w in p.lower() for w in ('face', 'lip', 'profile', 'rib', 'gauge')):
            profile = p.strip()

    def finish(display_fmt: str) -> dict:
        if style != 'pole_barn' and 'display' not in ov:
            display_fmt = _house_words(display_fmt, sec)
        label = ''
        if style != 'pole_barn':
            display_fmt, label = _frac_label(display_fmt)
        disp = _qfill(display_fmt, lq, count, style, unit)
        key = _slug(sec, sub, label + ' ' + display_fmt.replace('{q}', '#'))
        out = dict(section=sec, subsection=sub,
                   section_note=SECTION_NOTES.get(sec, '') if style == 'pole_barn' else '',
                   list_qty=lq, size=size, length_ft=length_ft,
                   length_in=length_in, use_note=use, profile=profile,
                   key=key, display=disp, display_fmt=display_fmt,
                   list_label=label, list_count=count)
        for k in LIST_FIELDS:
            if k in ov and k not in ('section', 'subsection'):
                out[k] = ov[k]
        if 'display' in ov and '{q}' in str(ov['display']):
            ovd = str(ov['display'])
            if style != 'pole_barn':
                ovd, out['list_label'] = _frac_label(ovd)
            out['display'] = _qfill(ovd, lq, count, style, unit)
        if 'section_note' in ov:
            out['section_note'] = ov['section_note']
        return out

    if style != 'pole_barn' and 'display' not in ov and str(unit).strip().lower() == 'bd ft':
        # Board feet, unit first: '773 bd ft 2x4 truss top chord'.
        bsz = re.search(r'\((\d+x\d+)\)', desc)
        name = re.sub(r'\([^)]*\)', ' ', desc)
        name = re.sub(r'(?i)—\s*board feet|\blumber\b', ' ', name).replace('-', ' ')
        name = re.sub(r'\s+', ' ', name).strip(' ,—').lower()
        ov['display'] = '{q} bd ft ' + (f'{bsz.group(1)} ' if bsz else '') + name
    if 'display' in ov:
        return finish(ov['display'].replace('{q}', '{q}'))

    pb = style == 'pole_barn'
    is_fast = bool(_FASTENER_RE.search(d))
    if 'hip jack' in d:
        m = re.search(r"(\d+)' span", d)
        pitch = re.search(r'(\d+/12)', d)
        if m:
            length_ft = float(m.group(1))
        use = 'hip jack/step-down sets'
        lead = ' '.join(x for x in ((m.group(1) + "'") if m else '',
                                    pitch.group(1) if pitch else '') if x)
        return finish('{q}-' + (lead + ' ' if lead else '') + use)
    # Trusses: "5-30' 4/12", "2-end wall trusses"
    if ('truss' in d and not is_fast and 'bracket' not in d
            and (sec in ('Trusses', 'Roof') or 'Roof' in category)):
        m = re.search(r"span\s*(\d+)'", d) or re.search(r"(\d+)'\s*[a-z -]*truss", d)
        span = m.group(1) if m else ''
        pitch = re.search(r'(\d+/12)', d)
        if span:
            length_ft = float(span)
        if 'girder' in d:
            use = 'hip girder trusses'
            lead = ' '.join(x for x in (f"{span}'" if span else '',
                                        pitch.group(1) if pitch and span else '') if x)
            return finish('{q}-' + (lead + ' ' if lead else '') + use)
        if 'gable' in d or 'end wall' in d or 'end-wall' in d:
            use = 'end wall trusses'
            lead = ' '.join(x for x in (f"{span}'" if span else '',
                                        pitch.group(1) if pitch and span else '') if x)
            return finish('{q}-' + (lead + ' ' if lead else '') + use)
        use = 'hip' if 'hip' in d else ''
        body = ' '.join(x for x in (f"{span}'" if span else '',
                                    pitch.group(1) if pitch else '', use) if x)
        return finish('{q}-' + (body or _clean_use(desc)))

    if sec == 'Metal':
        m = (re.search(r'(\d+(?:\.\d+)?)"', desc.split('×')[-1])
             or re.search(r"(\d+(?:\.\d+)?)' tall", desc))
        if m:
            length_in = float(m.group(1)) * (12 if "'" in m.group(0) else 1)
            n = int(length_in) if float(length_in).is_integer() else length_in
            return finish('{q}@' + f'{n}"')

    if pb and sec == 'Corners':
        m = re.search(r'(\d+(?:\.\d+)?)"', desc)
        size = (m.group(1) + '"') if m else ''
        bits = ['{q}-' + (size + ' ' if size else '') + 'corner']
        if length_ft:
            bits.append(_ft_str(length_ft))
        return finish(' '.join(bits))

    if pb and sec in _PB_TRIM and length_ft:
        rest = _clean_use(re.sub(r"\d+'\d+\"|\d+(?:\.\d+)?\s*(?:ft|foot)\b", ' ', desc))
        for w in (sec.lower(), 'trim', 'panel', 'section', 'length', 'metal', 'piece'):
            rest = re.sub(rf'\b{re.escape(w)}\b', ' ', rest)
        use = re.sub(r'\s+', ' ', rest).strip()
        if sec == 'Soffit':
            n = int(length_ft) if float(length_ft).is_integer() else length_ft
            return finish('{q}@' + f'{n}ft' + (f' {use}' if use else ''))
        return finish('{q}@' + _ft_str(length_ft) + (f'  {profile}' if profile else ''))

    if pb and sec == 'Closures':
        return finish('{q}')

    if pb and sec == 'Screws':
        m = re.search(r'(\d+)-ct', d)
        if m and not (unit or '').startswith('each'):
            lq = float(qty) * int(m.group(1))
            count = True
        w = re.search(r'\b(roof|wall|lap|trim|stitch)\b', d)
        use = w.group(1) if w else 'screws'
        return finish('{q}-' + use)

    if pb and sec == 'Butyl':
        n = int(length_ft) if float(length_ft).is_integer() else length_ft
        return finish('{q}-' + (f'{n}ft rolls' if length_ft else 'rolls'))

    if pb and sec == 'Sealant':
        return finish('{q} tubes')

    if not pb and 'snap tie' in d:
        wall = re.search(r'(\d+)"\s*wall', d)
        return finish('{q} snap ties' + (f' {wall.group(1)}" wall' if wall else ''))

    if (not pb and re.search(r'\b(nails?|screws?|sinkers?)\b', d)
            and not re.search(r'\blag\b|\bbolts?\b|wire nut|connectors?', d)):
        lbs, size, use = _house_fastener_lbs(desc, float(qty), unit)
        if lbs is not None:
            lq, count = lbs, True
            return finish('{q}lb ' + ' '.join(x for x in (size, use) if x))

    if re.search(r'\bnails?\b|\bspikes?\b', d):
        m = re.search(r'(\d+(?:\.\d+)?)\s*lb\b', d)
        lbs = None
        if (unit or '').lower().startswith('lb'):
            lbs = float(qty)
        elif m and (unit or '').lower() in ('box', 'boxes'):
            lbs = float(qty) * float(m.group(1))
        sz = re.search(r'\b(\d+d)\b', d) or re.search(r'(\d+(?:-\d+/\d+)?(?:/\d+)?)"', desc)
        size = sz.group(1) + ('' if sz.group(1).endswith('d') else '"') if sz else ''
        hdg = 'HDG' if any(w in d for w in ('hot-dip', 'hdg', 'galvanized')) else ''
        if lbs is not None:
            lq, count = lbs, False
            if not hdg:
                rest = _clean_use(re.sub(r'\b\d+d\b|\d[\d\-/]*"', ' ', desc))
                rest = re.sub(r'\b(nails?|box|\d+ lb)\b', ' ', rest)
                use = re.sub(r'\s+', ' ', rest).strip()
            else:
                use = hdg
            return finish('{q}lb ' + ' '.join(x for x in (size, use) if x))
        use = _clean_use(desc)
        return finish('{q}-' + use)

    if 'carriage bolt' in d or (pb and sec in ('Hurricane ties', 'Carriage bolts')):
        m = re.search(r'(\d+(?:/\d+)?)"\s*[×x]\s*(\d+(?:/\d+)?)"', desc)
        if m:
            size = f'{m.group(1)}"x{m.group(2)}"'
        if sec == 'Hurricane ties':
            m2 = re.search(r'(\w+)[- ]to[- ](\w+)', d)
            use = f'{m2.group(1)} to {m2.group(2)}' if m2 else _clean_use(desc)
            return finish('{q}-' + use)
        rest = desc
        if m:
            rest = rest.replace(m.group(0), ' ')
        rest = re.sub(r'(?i)carriage bolts?', ' ', rest)
        use = re.sub(r'\s+', ' ', rest).strip(' ,-')
        if not pb:
            use = (use + ' ' if use else '') + 'carriage bolts'
        return finish('{q}-' + ' '.join(x for x in (size, use) if x))

    # Doors and windows: "2-14x14 overhead", "1-3-0x6-8 prehung steel", "6-3x3"
    lumber_len = bool(length_ft and re.search(r"[×x]\s*\d+(?:\.\d+)?'(?!\d)", desc))
    if sec in ('Doors', 'Windows', 'Doors/windows') and not lumber_len:
        m = re.search(r'(\d+(?:\.\d+)?)"\s*[×x]\s*(\d+(?:\.\d+)?)"', desc)
        mf = re.search(r"\b(\d+)\s*[×x]\s*(\d+)\b(?!\")", desc)
        if m:
            size = _opening_str(float(m.group(1)), float(m.group(2)))
            rest = desc.replace(m.group(0), ' ')
        elif mf and 'door' in d or mf and 'window' in d:
            size = f'{mf.group(1)}x{mf.group(2)}'
            rest = desc.replace(mf.group(0), ' ')
        else:
            rest = None
        if rest is not None:
            rest = _clean_use(rest)
            rest = re.sub(r'\b(unit|window|pre-hung door|door)\b', lambda k: {
                'pre-hung door': 'prehung', 'unit': ''}.get(k.group(0), ''), rest)
            use = re.sub(r'\s+', ' ', rest).strip()
            if sec == 'Doors/windows' and not pb:
                use = (use + ' ' if use else '') + ('door' if 'door' in d else 'window')
            return finish('{q}-' + size + (f' {use}' if use else ''))

    # LVL headers (qb-r13): the generic NxM lumber regex would read
    # "1-3/4x9-1/4" as "4x9" and print "4-4x9x8 1-3/ -1/4 lvl header".
    # Owner format is a label line "LVL header" and then
    # '4-1-3/4"x9-1/4"x8''.
    if re.search(r'\blvl\b', d) and length_ft and count:
        lm = re.search(r'(1-3/4)\s*[x×]\s*(\d+-\d+/\d+|\d+/\d+|\d+)', desc)
        if lm:
            n = int(length_ft) if float(length_ft).is_integer() else length_ft
            return finish('{q}-' + f'{lm.group(1)}"x{lm.group(2)}"x{n}\''
                          + ' LVL header')

    # Lumber: "22-6x6x22 treated"
    m = re.search(r'\b(\d+)\s*[x×]\s*(\d+)\b(?![\"\'])', desc)
    if not pb and re.search(r'foam|panel\)|sheet\)', d):
        m = None
    if m and length_ft and count:
        size = f'{m.group(1)}x{m.group(2)}'
        rest = desc.replace(m.group(0), ' ', 1)
        rest = re.sub(r"[×x]\s*\d+(?:\.\d+)?'", ' ', rest)
        rest = re.sub(r'\(\s*\d+(?:\.\d+)?\s*(?:ft|foot)[^)]*\)', ' ', rest)
        use = _clean_use(rest)
        if pb:
            # The section already names the piece (Posts, Girts, Bands...).
            for w in _PB_SECTION_WORDS.get(sec, ()):
                use = re.sub(rf'\b{w}\b', ' ', use)
            use = re.sub(r'\s+', ' ', use).strip()
        if 'treated' in use.split():
            use = ' '.join(['treated'] + [w for w in use.split() if w != 'treated'])
        n = int(length_ft) if float(length_ft).is_integer() else length_ft
        return finish('{q}-' + f'{size}x{n}' + (f' {use}' if use else ''))

    # Pieces sold by length (trim, drip edge, J-channel): "17@16' baseboard"
    if count and length_ft and parens and any(
            re.search(r'\d+\s*(?:ft|foot)\b', p) for p in parens):
        prof = [x.strip() for p in parens for x in p.split(',')
                if x.strip() and not re.search(r'\d+\s*(?:ft|foot)\b', x)]
        profile = profile or ', '.join(prof)
        use = _clean_use(desc)
        return finish('{q}@' + _ft_str(length_ft) + (f' {use}' if use else '')
                      + (f'  {profile}' if profile else ''))

    if count:
        u = (unit or '').strip().lower()
        if pb or u in ('', 'each', 'pcs', 'pc'):
            return finish('{q}-' + desc)
        return finish('{q} ' + _plural_unit(u) + ' ' + desc)
    return finish('{q} ' + (unit or '') + ' ' + desc)


def _plural_unit(u: str) -> str:
    u = {'box': 'boxes', 'tube': 'tubes', 'set': 'sets', 'pair': 'pairs',
         'roll': 'rolls', 'bag': 'bags', 'sheet': 'sheets', 'bundle': 'bundles',
         'square': 'squares', 'section': 'sections'}.get(u, u)
    return u


# Pieces per pound, for nails and screws counted one by one.
_PER_LB = (('16d', 49), ('sinker', 49), ('10d', 47), ('8d', 85), ('6d', 180),
           ('subfloor screw', 120), ('drywall screw', 180),
           ('2-1/2" deck screw', 90), ('deck screw', 70), ('stair screw', 40),
           ('framing screw', 49), ('hanger nail', 110), ('screw', 100),
           ('nail', 100))


def _house_fastener_lbs(desc: str, qty: float, unit: str):
    """(lbs, size, use) for a nail/screw line, or (None, '', '')."""
    d = desc.lower()
    d = re.sub(r'^[^:]*:\s*', '', d) if ':' in d else d
    u = (unit or '').strip().lower()
    box = re.search(r'\((\d+(?:\.\d+)?)\s*lb box\)', d)
    if u.startswith('lb'):
        lbs = qty
    elif box and u in ('each', 'box', 'boxes', 'pcs'):
        lbs = qty * float(box.group(1))
    elif u in ('box', 'boxes'):
        lbs = qty   # 1 lb boxes
    elif u in ('each', 'pcs', ''):
        key = d.split(' / ')[-1] if ' / ' in d else d
        per = next(n for w, n in _PER_LB if w in key)
        lbs = ceil_qty(qty / per)
    else:
        return None, '', ''
    lbs = max(1, ceil_qty(round(lbs, 6)))
    key = d.split(' / ')[-1] if ' / ' in d else d
    sz = re.search(r'\b(\d+d)\b', key) or re.search(r'(\d+(?:-\d+/\d+)?)"', key)
    size = (sz.group(1) + ('' if sz.group(1).endswith('d') else '"')) if sz else ''
    rest = re.sub(r'\([^)]*\)', ' ', key)
    rest = re.sub(r'\b\d+d\b|\d[\d\-/]*"', ' ', rest)
    hdg = any(w in rest for w in ('hot-dip', 'hdg', 'galvanized'))
    rest = re.sub(r'\b(hot-dip|hdg|galvanized|coarse-thread|coarse|exterior|'
                  r'structural|second floor)\b', ' ', rest)
    use = re.sub(r'\s+', ' ', rest).strip(' -,')
    if hdg:
        use = 'HDG' + ('' if use in ('nails', 'nail') else f' {use}')
    return lbs, size, use


_PAREN_KEEP = (
    (re.compile(r'\((\d+(?:\.\d+)?)\s*oz tube\)'), r'\1oz'),
    (re.compile(r'\((\d+)\s*ft roll\)'), r"\1' roll"),
    (re.compile(r'\((\d+)\s*sqft roll\)'), r'\1sf roll'),
    (re.compile(r'\((\d+)\s*(?:ft|foot) (?:length|section)\)'), r"\1'"),
    (re.compile(r'\(box ≈ (\d+) sqft\)'), r'\1sf box'),
    (re.compile(r'\((\d)\s*[x×]\s*(\d)(?: ft)? (?:sheet|panel)\)'), r'\1x\2'),
    (re.compile(r'\(Simpson ([A-Z0-9.]+)[^)]*\)'), r'\1'),
    (re.compile(r'\((\d+(?:\.\d+)?\s*gal) (?:bucket|tank)\)'), r'\1'),
    (re.compile(r'\((\d+(?:\.\d+)?\s*ton\b[^)]*)\)'), r'\1'),
    (re.compile(r'\((\d+(?:\.\d+)?"[^)]*?)\)'), r'\1'),
    (re.compile(r'\((\d+(?:/\d+)?" [A-Z]+)\)'), r'\1'),
    (re.compile(r'\((R-\d+)\)'), r'\1'),
    (re.compile(r'\((ready-mix|self-mix)\)'), r'\1'),
    (re.compile(r'\((\d+[x×]\d+)\)'), r'\1'),
)
_TRADE = {w.lower(): w for w in (
    'PVC', 'ABS', 'DWV', 'PEX', 'CPVC', 'SDR-35', 'NM-B', 'OSB', 'LVP', 'HVAC',
    'K-style', 'F-channel', 'Z-flashing', 'J-channel', 'H-clips', 'T-molding',
    'Tyvek', 'AdvanTech')}
_TRADE_RX = re.compile(r'(?i)(?<![\w-])(?:' + '|'.join(
    re.escape(w) for w in sorted(_TRADE, key=len, reverse=True)) + r')(?![\w-])')
_KEEP_CASE = re.compile(r'^(?:[A-Z0-9][A-Z0-9&/.\-]*|R-\d+|[A-Z][a-z]?\d.*|[A-Z]-\w+)$')


def _house_words(fmt: str, sec: str) -> str:
    """Owner-style wording for a house list line: no estimator notes in
    parentheses, sizes kept, allowance marked at the end, lower case except
    sizes and trade names (PEX, OSB, NM-B, LVP...)."""
    m = re.match(r'^(\{q\}(?:lb |-|@| [a-z. ]+? |))(.*)$', fmt, re.S)
    lead, body = (m.group(1), m.group(2)) if m else ('', fmt)
    allowance = bool(re.search(r'(?i)\ballowance\s*—\s*', body))
    body = re.sub(r'(?i)\ballowance\s*—\s*', '', body)
    for rx, rpl in _PAREN_KEEP:
        body = rx.sub(rpl, body)
    body = re.sub(r'\s*\([^)]*\)', '', body)          # estimator notes
    body = body.replace(' — ', ' ').replace('—', ' ').replace('×', 'x')
    body = body.replace('–', '-')          # drawn symbols: 'stair - straight'
    body = re.sub(r'(?i)\bsimpson\s+', '', body)
    um = re.match(r'^\{q\} ([a-z]+) $', lead)
    if um and um.group(1) not in ('cu', 'sq', 'lf', 'gal', 'sqft', 'allowance'):
        # '20 pairs door hinge pair' → '20 pairs door hinge'
        u = um.group(1)
        sing = u[:-2] if u.endswith('xes') else u.rstrip('s')
        body = re.sub(rf'(?i)\s*\b{sing}(?:s|es)?\b', '', body, count=1) or body
    words = []
    for w in body.split():
        core = w.strip(',;:')
        if _KEEP_CASE.match(core) or not core[:1].isalpha():
            words.append(w)
        else:
            words.append(w.lower() if core[:1].isupper() and core[1:] == core[1:].lower()
                         else w)
    body = ' '.join(words).strip(' ,-')
    body = _TRADE_RX.sub(lambda k: _TRADE[k.group(0).lower()], body)
    if allowance:
        body += ' allowance'
    return lead + body


# (word, slot): the first word found in the description sets the slot.
_HOUSE_RANK = {
    'Floor': (('blocking at cantilever', 1), ('blocking at girder', 1),
              ('blocking over', 1), ('blocking', 5),
              ('bridging', 5), ('adhesive', 8), ('subfloor', 7), ('screw', 9),
              ('rim', 3), ('band', 3), ('joist', 2), ('post', 6),
              ('cantilever', 0), ('girder', 0), ('beam', 0)),
    'Roof': (('top-chord', 0.1),
             # Laterals/braces must not use the 'bottom-chord lumber' or
             # 'gable-end truss' slots (those are earlier in the section).
             ('bottom-chord lateral', 10), ('gable brace', 10),
             ('diagonal truss', 10),
             ('bottom-chord', 0.2), ('web lumber', 0.3),
             ('adhesive', 0.5), ('gusset', 0.4),
             ('hip rafter', 4.3), ('jack rafter', 4.6), ('girder', 2), ('jack', 3),
             ('step-down', 3), ('gable', 1),
             ('end wall', 1), ('truss clip', 12), ('bracing', 10),
             ('brace', 10), ('truss', 0), ('rafter', 4), ('ridge', 5),
             ('valley', 6), ('ceiling joist', 7), ('outrigger', 8),
             ('collar', 9), ('clip', 12), ('ladder', 11)),
    'Walls': (('bottom plate', 0), ('sole plate', 0), ('top plate', 1),
              ('cap plate', 2), ('plate', 2), ('cripple', 5), ('king', 4),
              ('rough sill', 6), ('spacer', 8), ('header', 7), ('stud', 3),
              ('blocking', 9)),
    'Deck': (('flashing', 1), ('lag', 2), ('ledger', 0), ('hanger nail', 13),
             ('nail', 13), ('hanger', 11), ('tie', 12), ('rim', 4),
             ('joist', 3), ('post base', 9), ('post-to-beam', 10),
             ('rail cap', 16), ('guard post', 14), ('guard rail', 15),
             ('baluster', 17), ('carriage', 18), ('2-1/2"', 19),
             ('beam', 5), ('tube', 7), ('concrete', 8), ('post', 6),
             ('board', 20), ('screw', 21)),
    'Foundation': (('garage', 9), ('release', 6), ('form', 4), ('snap tie', 5),
                   ('release', 6), ('damp', 7), ('drain', 8), ('rebar', 3),
                   ('mesh', 2), ('gravel', 2), ('vapor', 2), ('concrete', 0),
                   ('slab', 0)),
}


_HOUSE_RANK.update({
    'Footings': (('concrete', 0), ('rebar', 1), ('tube', 2), ('form', 2),
                 ('gravel', 3)),
    'Sill': (('anchor', 0), ('mudsill', 1), ('sill plate', 1), ('gasket', 2),
             ('sill seal', 2), ('termite', 3)),
    'Sheathing': (('roof sheathing', 2), ('h-clip', 3), ('wall sheathing', 0),
                  ('sheathing', 1), ('house wrap', 4), ('housewrap', 4),
                  ('wrap', 4), ('tape', 5), ('cap', 6)),
    'Roofing': (('drip edge', 0), ('ice', 1), ('underlayment', 2),
                ('felt', 2), ('starter', 3), ('ridge cap', 5), ('hip', 5),
                ('shingle', 4), ('metal roof', 4), ('panel', 4), ('ridge vent', 6),
                ('vent', 6), ('step', 7), ('kick', 8), ('flashing', 9),
                ('boot', 10), ('nail', 11), ('sealant', 12), ('cement', 12)),
    'Siding/trim': (('starter', 0), ('j-channel', 2), ('corner', 3),
                    ('siding', 1), ('soffit', 4), ('trim', 5), ('caulk', 6),
                    ('paint', 7)),
    'Gutters & soffit': (('sub-fascia', 0), ('fascia', 1), ('f-channel', 2),
                         ('soffit', 3), ('hanger', 5), ('end cap', 6),
                         ('outlet', 6), ('downspout', 7), ('elbow', 8),
                         ('gutter', 4)),
    'Doors/windows': (('overhead', 1), ('garage door', 1), ('opener', 2),
                      ('lockset', 4), ('deadbolt', 4), ('lever', 5),
                      ('passage', 5), ('privacy', 5), ('knob', 5), ('hinge', 6),
                      ('stop', 7), ('threshold', 8), ('window lock', 12),
                      ('window', 10), ('door', 0)),
    'Fasteners': (('roof sheathing', 6), ('roofing', 7), ('10d', 0),
                  ('subfloor', 1), ('16d', 2), ('sinker', 2), ('framing', 2),
                  ('8d', 3), ('sheathing', 3), ('hurricane', 4),
                  ('truss clip', 4), ('teco', 5), ('connector', 5),
                  ('joist hanger', 5), ('hanger', 5), ('screw', 8), ('nail', 9)),
    'Stairs': (('stringer', 0), ('tread', 1), ('riser', 2), ('handrail', 3),
               ('bracket', 4), ('baluster', 5), ('newel', 6), ('screw', 7),
               ('adhesive', 8), ('stair', 9)),
    'Plumbing': (('sewer', 0), ('cleanout', 1), ('drain pipe', 2), ('dwv', 3),
                 ('vent pipe', 4), ('boot', 5), ('fitting', 6),
                 ('main shutoff', 7), ('pex', 8), ('crimp', 9),
                 ('t&p', 12), ('water heater', 11), ('expansion', 13),
                 ('flex water', 13), ('tub', 20), ('shower', 20),
                 ('toilet', 21), ('wax', 22), ('closet', 23),
                 ('lavatory', 24), ('vanity', 24), ('kitchen sink', 25),
                 ('sink', 25), ('faucet', 26), ('basket', 27),
                 ('angle stop', 28), ('supply line', 29), ('p-trap', 30),
                 ('trap', 30), ('putty', 31), ('caulk', 32), ('valve', 10),
                 ('vent', 4), ('shutoff', 7)),
    'Electrical': (('smoke', 10), ('alarm', 10), ('wire connector', 13),
                   ('wire nut', 13), ('circuit', 1), ('panel', 0), ('breaker', 1),
                   ('nm-b', 2), ('wire', 2), ('cable', 2), ('staple', 3),
                   ('cover plate', 7), ('box', 4),
                   ('receptacle', 5), ('outlet', 5), ('gfci', 5), ('switch', 6),
                   ('dimmer', 6), ('plate', 7),
                   ('light', 8), ('fixture', 8), ('fan', 9), ('smoke', 10),
                   ('alarm', 10), ('data', 11), ('camera', 12), ('connector', 13),
                   ('wire nut', 13)),
    'HVAC': (('hvac unit', 0), ('furnace', 0), ('disconnect', 1), ('plenum', 2),
             ('air handler', 2), ('insulation wrap', 5), ('wrap', 5),
             ('takeoff', 4), ('collar', 4), ('boot', 4), ('flexible duct', 3),
             ('flex', 3), ('duct', 3), ('supply register', 6), ('register', 6),
             ('return', 7), ('grille', 7), ('thermostat', 8), ('exhaust', 9),
             ('range hood', 9)),
    'Insulation': (('rim', 0), ('foam', 0), ('attic', 4), ('blow', 4),
                   ('ceiling', 4), ('wall', 1), ('batt', 1), ('vapor', 2),
                   ('baffle', 3)),
    'Drywall': (('ceiling', 1), ('screw', 2), ('tape', 3), ('compound', 4),
                ('mud', 4), ('bead', 5), ('walls', 0)),
    'Paint': (('exterior primer', 0), ('exterior', 1), ('drywall primer', 2),
              ('primer', 2), ('ceiling', 4), ('trim', 5), ('wall', 3),
              ('paint', 3), ('caulk', 6), ('roller', 7), ('tape', 8)),
    'Flooring': (('underlayment', 0), ('pad', 0), ('transition', 2),
                 ('threshold', 2), ('flooring', 1), ('tile', 1), ('carpet', 1),
                 ('grout', 3), ('thinset', 3)),
    'Interior trim': (('door casing', 0), ('casing', 1), ('jamb', 1),
                      ('threshold', 2), ('stool', 3), ('apron', 3), ('base shoe', 5),
                      ('baseboard', 4), ('base', 4), ('nail', 6), ('caulk', 7)),
    'Cabinets & fixtures': (('base cabinet', 0), ('kitchen base', 0),
                            ('wall cabinet', 1), ('countertop', 2),
                            ('vanity', 3), ('range', 5), ('refrigerator', 5),
                            ('dishwasher', 5), ('washer', 6), ('dryer', 6),
                            ('towel', 7), ('mirror', 7), ('fireplace', 8),
                            ('chimney', 8), ('hearth', 8), ('mantel', 8)),
})


def _natural(text: str) -> tuple:
    """Sort key with numbers in number order: '2-0x6-8' before '16-0x7'.
    A leading '{q}' quantity is ignored."""
    t = str(text or '').replace('{q}', '').lower()
    return tuple((0, float(p), '') if re.fullmatch(r'\d+(?:\.\d+)?', p) else (1, 0.0, p)
                 for p in re.split(r'(\d+(?:\.\d+)?)', t) if p)


def _house_rank(sec: str, ln) -> tuple:
    words = _HOUSE_RANK.get(sec)
    d = ln.description.lower()
    if not words:
        return (1 if d.startswith('second floor') else 0, 50, 0.0)
    upper = 1 if d.startswith('second floor') else 0
    rank = next((r for w, r in words if w in d), 50)
    length = float(ln.length_ft or 0)
    return (upper, rank, -length if sec == 'Roof' else length)


def _one_opening_style(lines) -> None:
    """Door/window sizes in one style: when any opening is not whole feet,
    every opening is written feet-inches (3-0x6-8)."""
    rx = re.compile(r'^(\{q\}-)(\d+)x(\d+)(?= )')
    if not any(re.match(r'^\{q\}-\d+-\d+x\d+-\d+', l.display_fmt) for l in lines):
        return
    for l in lines:
        m = rx.match(l.display_fmt)
        if m:
            l.display_fmt = rx.sub(lambda k: f'{k.group(1)}{k.group(2)}-0x{k.group(3)}-0',
                                   l.display_fmt)
            l.display = _qfill(l.display_fmt, l.list_qty, l.list_count,
                                   unit=l.unit)


def _scene_key(d) -> tuple:
    """A fixed order for scene items (Wren r7): by type, then by everything
    the item holds, so the report reads the same whatever order the scene
    lists them in (the drawn-symbol block included)."""
    try:
        blob = json.dumps(d, sort_keys=True, default=str)
    except (TypeError, ValueError):
        blob = repr(sorted((str(k), repr(v)) for k, v in dict(d).items()))
    return (str(d.get('type', '') or ''), blob)


_DASHES = str.maketrans({'\u2013': '-', '\u2014': '-'})


def _hyphens(text) -> str:
    """Plain hyphens in every estimator output (Wren r7): en and em dashes
    become '-' in the list, the report text and the CSV. The report lines
    themselves keep their names, so category keys and checks still match."""
    return str(text).translate(_DASHES)


def render_material_list(report) -> str:
    """The full plain-text list in the owner's layout: a header line per
    section (with its note in parentheses), its lines, a blank line between
    sections; Metal carries Walls / Roof sub-headers."""
    out: list[str] = []
    for sec, note, lines in report.list_sections():
        if out:
            out.append('')
        out.append(f'{sec} ({note})' if note else sec)
        if sec == 'Metal':
            subs = [s for s in METAL_SUBSECTIONS if any(l.subsection == s for l in lines)]
            subs += [s for s in dict.fromkeys(l.subsection for l in lines) if s not in subs]
            for s in subs:
                out.append('')
                if s:
                    out.append(s)
                out.extend(l.display for l in lines if l.subsection == s)
        elif any(l.subsection for l in lines):
            # House: same layout as Metal's Walls / Roof. A blank line and a
            # plain sub-header per group (Girder, then Joists and subfloor);
            # the girder's size and splices are in the section note above.
            subs = list(dict.fromkeys(l.subsection for l in lines))
            for s in subs:
                out.append('')
                out.append(s or _HOUSE_REST.get(sec, 'Other'))
                out.extend(_labelled(l for l in lines if l.subsection == s))
        else:
            out.extend(_labelled(lines))
    out.extend(_owner_note_lines(report, bool(out)))
    out.extend(_warning_lines(report, bool(out)))
    # Notes are already ASCII; fold any leftover multiplication sign
    # so the whole owner list is plain ASCII.
    return _hyphens('\n'.join(out) + '\n').replace('\u00d7', 'x')


WARNINGS_HEADER = 'Drawing warnings (check the plan; not materials)'
NOTES_HEADER = 'Code and engineering notes'
# The owner's material list is count-and-size lines only (his 11/27 format): no
# prices, extensions or totals here. Pricing lives in the estimate table, the
# plain-text view and the CSV (GC F9).


def _total_rows(report, tot) -> list[str]:
    rate = float(getattr(report, 'labor_rate', 0) or 0)
    rows = [f'Material total  {money_str(tot["material"])}']
    if tot['hours']:
        rows.append(f'Labor  {tot["hours"]:.2f} hr at {money_str(rate)}/hr'
                    f'  {money_str(tot["labor"])}')
    rows.append(f'Grand total  {money_str(tot["grand"])}')
    return rows

_ROOM_PREFIX_RE = re.compile(r'^[^:"]{1,30}:\s*')
_STOCK_LEN_RE = re.compile(
    r'(?:\s*[x×]\s*\d+(?:\.\d+)?\'|\s*\(\d+(?:\.\d+)?\s*ft[^)]*\))\s*$',
    re.I,
)


# Owner-list Notes: an explicit, named classifier. A MaterialReport note
# is shown only when one of these rules matches. Routine quantity,
# allowance, waste and install notes stay on the line and in the CSV.
_CODE_CITE_RE = re.compile(
    r'(?i)\b(?:IRC|KRC|IBC|NEC|AWC|DCA|BCSI)\b'
    r'|\bTable\s+R\d'
    r'|\bR\d{3}(?:\.\d+)*(?:\([^)]+\))?'
)
_PE_SUPPLIER_RE = re.compile(
    r'(?i)(?:supplier/PE|\bPE\b|per\s+the\s+LVL'
    r'|LVL\s+maker|footing design \(supplier(?:/PE)?\)'
    r'|building department or a PE)'
)
_PER_SUPPLIER_RE = re.compile(r'(?i)per\s+supplier')
_PER_SUPPLIER_CONTEXT_RE = re.compile(
    r'(?i)\b(?:PE|engineer(?:ing)?|sizing|size|design|verify)\b'
)
_SNOW_PSF_RE = re.compile(
    r'(?i)(?:\bsnow\b[^\n]{0,120}\bpsf\b|\bpsf\b[^\n]{0,120}\bsnow\b)'
)
_FROST_EMBED_LOAD_RE = re.compile(
    r'(?i)\b(?:frost|embedment|embed|bearing|wind|uplift)\b'
)
_SPAN_OVER_18_RE = re.compile(
    r'(?i)(?:(?:joist\s+)?span\b[^\n.]{0,80}(?:over|past)\s+18\s*ft'
    r'|past\s+(?:the\s+)?(?:longest\s+)?(?:dimensional\s+)?header'
    r'|is\s+past\s+IRC|past\s+the\s+table)'
)
_KY_FOOTING_RE = re.compile(
    r'(?i)(?:2015\s+IRC\s*\(\s*KY\s*\)|no\s+deck\s+footing\s+table)'
)
_MIDDLE_BEAM_RE = re.compile(
    r'(?i)(?:middle\s+beam|carries joists from both sides)'
)
_HEADER_LVL_RE = re.compile(
    r'(?i)(?:\bLVL\b|dimensional\s+header'
    r'|\d[\d./]*"\s+opening\s*(?:→|->)'
    r'|header\s+in\s+a\s+\d+x\d+\s+wall)'
)
# Simpson H-series hurricane ties (H1, H2.5A, H10, ...). A bare
# H-number is not enough: it must sit as its own token (not glued to
# letters or hyphens, e.g. SKU-H1-BOX), must not be a height or other
# dimension (H10" , H10 in, H10 x 12), and the note or item name must
# also carry tie context (tie, hurricane, uplift, rafter, truss, joist
# or beam). The phrase 'hurricane tie' still counts on its own.
# HDU holdowns (H then a letter) and plywood H-clips (no digit) stay off.
_INCH_MARKS = '"' + "'" + "\u2032\u2033\u201d\u2019\u00b4"
_H_SERIES_RE = re.compile(
    r'(?ix)'
    r'(?<![\w-])'          # not glued to a letter, digit, or hyphen
    r'H\d+(?:\.\d+)?A?'
    r'(?![\w-])'           # or glued afterward (SKU-H1-BOX)
    r'(?![' + re.escape(_INCH_MARKS) + r'])'
    r'(?!\s*(?:'
    r'[' + re.escape(_INCH_MARKS) + r']'
    r'|in(?:ch(?:es)?)?\b|mm\b|cm\b|ft\b'
    r'|[x\u00d7]\s*\d'
    r'))'
)
_HURRICANE_TIE_PHRASE_RE = re.compile(r'(?i)\bhurricane\s+ties?\b')
_TIE_CONTEXT_RE = re.compile(
    r'(?i)\b(?:ties?|hurricane|uplift|rafters?|truss(?:es)?|joists?|beams?)\b'
)


def _hurricane_tie_rule(text) -> bool:
    """KEEP a Simpson H-series or 'hurricane tie' note with tie context."""
    raw = str(text or '')
    if _HURRICANE_TIE_PHRASE_RE.search(raw):
        return True
    if not _H_SERIES_RE.search(raw):
        return False
    return bool(_TIE_CONTEXT_RE.search(raw))


def _per_supplier_with_context(text) -> bool:
    """'per supplier' counts only with PE, engineer, sizing, size, design or verify.

    A bare 'Profile per supplier.' (trim) is routine and returns False.
    """
    if not _PER_SUPPLIER_RE.search(text):
        return False
    return bool(_PER_SUPPLIER_CONTEXT_RE.search(text))


CODE_ENGINEERING_NOTE_RULES = (
    ('code_citation', _CODE_CITE_RE),
    ('pe_or_supplier', _PE_SUPPLIER_RE),
    ('per_supplier', _per_supplier_with_context),
    ('snow_psf', _SNOW_PSF_RE),
    ('frost_embed_bearing_wind_uplift', _FROST_EMBED_LOAD_RE),
    ('span_over_18_ft', _SPAN_OVER_18_RE),
    ('ky_footing', _KY_FOOTING_RE),
    ('middle_beam', _MIDDLE_BEAM_RE),
    ('header_or_lvl', _HEADER_LVL_RE),
    ('hurricane_tie', _hurricane_tie_rule),
)


def _rule_matches(rule, text) -> bool:
    if callable(rule):
        return bool(rule(text))
    return bool(rule.search(text))


def _note_and_item_text(text, item=None) -> str:
    """Note text plus optional item/description, where connector names live."""
    raw = str(text or '').strip()
    extra = str(item or '').strip()
    if extra and raw:
        return extra + ' ' + raw
    return extra or raw


def is_code_or_engineering_note(text, item=None) -> bool:
    """True when a MaterialReport note belongs on the owner list.

    Matches code/safety citations (IRC, KRC, NEC, AWC, DCA, BCSI, Table Rnnn,
    any R### section such as R507, R602.7, R802.11), PE notes, 'per supplier'
    only when paired with PE/engineer/sizing/size/design/verify, any snow
    mention with psf, frost/embed/bearing/wind/uplift, a span over 18 ft or
    past the table, the KY footing note, a middle-beam note, header-table
    / LVL notes, or an uplift-connector note named by type (Simpson H-series
    hurricane ties such as H1, H2.5A, H10, or the phrase 'hurricane tie').
    An H-series token is ignored if it is a height or other dimension, or is
    glued to letters or hyphens, and it needs tie context (tie, hurricane,
    uplift, rafter, truss, joist or beam) in the note or item name. The
    H-series / 'hurricane tie' rule also looks at the item description,
    which is where those names usually appear. Other rules see only the note
    text, so a routine note on a header item is not kept just because the
    description says 'header'. Routine allowance, quantity and bare
    'Profile per supplier.' notes return False. The note text on the report
    line is not changed.
    """
    raw = str(text or '').strip()
    if not raw:
        return False
    for name, rule in CODE_ENGINEERING_NOTE_RULES:
        blob = _note_and_item_text(text, item) if name == 'hurricane_tie' else raw
        if _rule_matches(rule, blob):
            return True
    return False


def code_engineering_note_reasons(text, item=None) -> list[str]:
    """Rule names that matched; empty when the note stays off the owner list."""
    raw = str(text or '').strip()
    if not raw:
        return []
    reasons = []
    for name, rule in CODE_ENGINEERING_NOTE_RULES:
        blob = _note_and_item_text(text, item) if name == 'hurricane_tie' else raw
        if _rule_matches(rule, blob):
            reasons.append(name)
    return reasons


# Multi-character typography in notes -> plain ASCII for the owner list.
_OWNER_ASCII_REPLACEMENTS = (
    ('\u00d7', 'x'),     # multiplication sign
    ('\u2715', 'x'),
    ('\u00f7', '/'),     # division sign
    ('\u2192', '->'),    # right arrow
    ('\u21b3', '->'),
    ('\u2248', '~'),
    ('\u2264', '<='),
    ('\u2265', '>='),
    ('\u00b7', ' - '),   # middle dot
    ('\u2013', '-'),
    ('\u2014', '-'),
    ('\u2018', "'"),
    ('\u2019', "'"),
    ('\u201c', '"'),
    ('\u201d', '"'),
    ('\u00a0', ' '),
    ('\u2026', '...'),
    ('\u00b0', ' deg'),
)


def ascii_owner_text(text) -> str:
    """Plain ASCII for owner-list rendering. Item lines are not passed here."""
    import unicodedata
    out = str(text or '')
    for src, dst in _OWNER_ASCII_REPLACEMENTS:
        out = out.replace(src, dst)
    out = unicodedata.normalize('NFKD', out)
    out = ''.join(ch if ord(ch) < 128 else '?' for ch in out)
    return re.sub(r' {2,}', ' ', out)


def _owner_note_item(ln, sec: str) -> str:
    """Item wording for a Notes prefix: label, else description without a
    room prefix such as 'Rear Deck: ' (the section already says that)."""
    lab = str(getattr(ln, 'list_label', '') or '').strip()
    if not lab:
        lab = _ROOM_PREFIX_RE.sub('', str(getattr(ln, 'description', '') or '')).strip()
    return lab.replace('×', 'x').replace('—', '-').replace('–', '-')


def _owner_note_key(sec: str, item: str, note: str) -> tuple:
    core = _STOCK_LEN_RE.sub('', item)
    core = re.sub(r'\s+', ' ', core).strip().lower()
    return (sec or '', core, note)


def _list_item_build_order(report) -> dict:
    """(section, key) -> (section index, item index) in list_sections order."""
    order: dict = {}
    if not hasattr(report, 'list_sections'):
        return order
    for sec_i, (sec, _note, lines) in enumerate(report.list_sections()):
        for item_i, ln in enumerate(lines):
            order[(sec, getattr(ln, 'key', '') or '')] = (sec_i, item_i)
    return order


def _owner_note_lines(report, gap: bool = True) -> list[str]:
    """Code and engineering notes after the build-order sections.

    One plain ASCII line per qualifying MaterialReport note, prefixed by
    the item or section when the report has that, and deduplicated.
    Order follows the owner-list section/item build order; unattached
    notes come last. No natural sort. Rendering only: quantities, item
    lines and MaterialReport.notes (and the detailed CSV) are unchanged.
    """
    # Walk report.lines, not list_sections(): same-key item lines are
    # summed on the list (one qty line) but each line can carry its own
    # code or PE note (e.g. each door header size).
    style = report.style() if hasattr(report, 'style') else ''
    drop = HOUSE_LIST_DROP if style != 'pole_barn' else ()
    item_order = _list_item_build_order(report)
    unattached = (10 ** 9, 10 ** 9)
    candidates: list[tuple] = []
    for orig_i, ln in enumerate(getattr(report, 'lines', []) or []):
        if style:
            ln.refresh_list_fields(style)
        if str(getattr(ln, 'unit', '') or '').lower() in _LIST_SKIP_UNITS:
            continue
        if 'total deck area' in str(getattr(ln, 'description', '') or '').lower():
            continue
        sec = str(getattr(ln, 'section', '') or '')
        if style != 'pole_barn' and sec in drop:
            continue
        note = str(getattr(ln, 'notes', '') or '').strip()
        item = _owner_note_item(ln, sec)
        if not note or not is_code_or_engineering_note(note, item):
            continue
        dkey = _owner_note_key(sec, item, note)
        if sec and item and item.lower() != str(sec).lower():
            text = f'{sec} - {item}: {note}'
        elif sec:
            text = f'{sec}: {note}'
        elif item:
            text = f'{item}: {note}'
        else:
            text = note
        text = ascii_owner_text(text)
        pos = item_order.get((sec, getattr(ln, 'key', '') or ''))
        if pos is None:
            # No list item/section to hang this on: after attached notes.
            order = unattached + (text,)
        else:
            # Same-item notes (several door headers on one list line) are
            # ordered by their wording, not scene or entry order.
            order = (pos[0], pos[1], text)
        candidates.append((order, text, dkey))
    candidates.sort(key=lambda row: row[0])
    rows: list[str] = []
    seen: set[tuple] = set()
    for _order, text, dkey in candidates:
        if dkey in seen:
            continue
        seen.add(dkey)
        rows.append(text)
    if not rows:
        return []
    return ([''] if gap else []) + [NOTES_HEADER] + rows


def _warning_lines(report, gap: bool = True) -> list[str]:
    """report.warnings as a list block (GC N1): a header and one plain
    sentence per line. Nothing when the drawing raised no warnings."""
    msgs = [str(m) for m in (getattr(report, 'warnings', None) or [])]
    if not msgs:
        return []
    return ([''] if gap else []) + [WARNINGS_HEADER] + msgs


_HOUSE_REST = {'Floor': 'Joists and subfloor'}


def _labelled(lines) -> list[str]:
    """Display lines under their material label (owner style: 'Anchor bolts'
    above the size lines). A label that covers more than one length is
    printed once, then every length under it."""
    out: list[str] = []
    prev = None
    for l in lines:
        lab = getattr(l, 'list_label', '') or ''
        if lab and lab != prev:
            out.append(lab)
        out.append(l.display)
        prev = lab
    return out


from code_tables import anchor_bolts_for_plate  # single copy; see code_tables


@dataclass
class MaterialReport:
    lines: list[ReportLine] = field(default_factory=list)
    list_style: str = ''   # 'pole_barn' or 'house'; '' = from the categories
    # Drawing problems found during the take-off (duplicate walls, wall
    # ends that miss the wall they face, overruns).
    # Plain sentences; not material lines.
    warnings: list[str] = field(default_factory=list)
    # Per-cut records the nested board lines were built from (port1g): one
    # ReportLine per opening header or rough sill, with the per-opening
    # description and note. Not material lines; for tests and the notes.
    cut_lines: list[ReportLine] = field(default_factory=list, repr=False,
                                        compare=False)
    # settings.building_type of the run ('building', 'deck', 'pole_barn' ...).
    building_type: str = field(default='', repr=False, compare=False)

    def category_label(self, category: str) -> str:
        """Printed category name for this project type (CP-UI-049)."""
        btype = str(getattr(self, 'building_type', '') or '')
        if btype and btype not in _DECK_ONLY_TYPES:
            return _ENCLOSED_CATEGORY_LABELS.get(category, category)
        return category

    def line_label(self, ln) -> str:
        """Printed description: 'Total deck area' reads 'Total floor area'
        on a house (CP-UI-049). ln.description itself is unchanged."""
        desc = ln.description
        if (self.category_label(ln.category) != ln.category
                and desc.lower().startswith('total deck area')):
            return 'Total floor area' + desc[len('total deck area'):]
        return desc

    def money_totals(self) -> dict:
        """Extensions and labor from the displayed numbers (CP-UI-006/010).

        Every total is the sum of the displayed, cent-rounded line amounts,
        so the printed lines always add up to the printed totals.
        """
        rate = float(getattr(self, 'labor_rate', 0) or 0)
        lines = [ln for ln in self.lines
                 if (getattr(ln, 'unit_price', 0) or 0) > 0
                 or (getattr(ln, 'labor_hours', 0) or 0) > 0]
        cats: dict[str, list[float]] = {}
        material = Decimal('0')
        labor = Decimal('0')
        hours = Decimal('0')
        for ln in lines:
            ext = Decimal(repr(ln.extension()))
            lab = Decimal(repr(ln.labor_cost(rate)))
            material += ext
            labor += lab
            hours += Decimal(repr(ln.hours_shown()))
            c = cats.setdefault(ln.category, [Decimal('0'), Decimal('0')])
            c[0] += ext
            c[1] += lab
        return {
            'priced': bool(lines),
            'lines': lines,
            'categories': [(k, float(v[0]), float(v[1])) for k, v in cats.items()],
            'material': float(material),
            'labor': float(labor),
            'hours': float(hours),
            'grand': float(material + labor),
        }

    def add(self, category: str, description: str, qty: float,
            unit: str, notes: str = '', **list_overrides):
        """list_overrides: any of LIST_FIELDS, to set a list field directly."""
        bad = set(list_overrides) - set(LIST_FIELDS)
        if bad:
            raise TypeError(f'unknown list field(s): {sorted(bad)}')
        if qty > 0:
            ln = ReportLine(category, description, qty, unit, notes)
            ln.list_overrides = dict(list_overrides)
            ln.refresh_list_fields(self._style_for(category))
            self.lines.append(ln)

    def _style_for(self, category: str) -> str:
        if self.list_style:
            return self.list_style
        return 'pole_barn' if str(category).startswith('Pole Barn') else 'house'

    def style(self) -> str:
        if self.list_style:
            return self.list_style
        return ('pole_barn' if any(str(ln.category).startswith('Pole Barn')
                                   for ln in self.lines) else 'house')

    def list_sections(self) -> list[tuple[str, str, list[ReportLine]]]:
        """(section, section_note, lines) in build order for this report's
        style. Lines with the same key are summed into one list line."""
        style = self.style()
        order = POLE_BARN_SECTIONS if style == 'pole_barn' else HOUSE_SECTIONS
        groups: dict[str, list[ReportLine]] = {}
        for ln in self.lines:
            ln.refresh_list_fields(style)
            if (str(ln.unit).lower() in _LIST_SKIP_UNITS
                    or 'total deck area' in ln.description.lower()):
                continue   # informational lines, not something to order
            if style != 'pole_barn' and ln.section in HOUSE_LIST_DROP:
                continue   # owner-supplied furniture: in the report, not the list
            bucket = groups.setdefault(ln.section, [])
            same = next((o for o in bucket if o.key == ln.key), None)
            if same is None:
                bucket.append(replace(ln))
            else:
                same.list_qty = same.list_qty + ln.list_qty
                same.display = _qfill(same.display_fmt, same.list_qty,
                                      same.list_count, style, same.unit)
        if style != 'pole_barn':
            for sec, bucket in groups.items():
                if sec == 'Doors/windows':
                    _one_opening_style(bucket)
                # Fixed build order, never scene order: rank word, then
                # length, then the line's own words (natural number order).
                bucket.sort(key=lambda o: (_house_rank(sec, o), _natural(o.display_fmt),
                                           o.unit, o.description))
                if sec == 'Floor':
                    girders = [o.subsection for o in bucket if o.subsection]
                    if girders:
                        first = next((g for g in girders
                                      if not g.lower().startswith('second')), girders[0])
                        for o in bucket:
                            if (not o.subsection and 'under the cantilever' in (o.notes or '')
                                    and re.search(r'\bpost\b', o.description.lower())):
                                o.subsection = first
                        g_order = list(dict.fromkeys(o.subsection for o in bucket
                                                     if o.subsection))
                        bucket.sort(key=lambda o: (
                            g_order.index(o.subsection) if o.subsection else len(g_order),
                            _house_rank(sec, o), _natural(o.display_fmt),
                            o.unit, o.description))
        for bucket in groups.values():
            for o in bucket:
                # Copies (replace above), so the report lines keep their names.
                o.display = _hyphens(o.display)
                o.list_label = _hyphens(getattr(o, 'list_label', '') or '')
                o.subsection = _hyphens(o.subsection or '')
                o.section_note = _hyphens(o.section_note or '')
        names = [s for s in order if s in groups]
        names += [s for s in groups if s not in names]
        if style == 'pole_barn':
            return [(s, groups[s][0].section_note if groups[s] else
                     _hyphens(SECTION_NOTES.get(s, '')), groups[s]) for s in names]
        return [(s, '; '.join(dict.fromkeys(o.section_note for o in groups[s]
                                            if o.section_note)), groups[s])
                for s in names]

    def render_list(self) -> str:
        return render_material_list(self)

    def categories(self) -> list[str]:
        seen: list[str] = []
        for ln in self.lines:
            if ln.category not in seen:
                seen.append(ln.category)
        return seen

    def filtered(self, category: str | None = None) -> list[ReportLine]:
        if not category or category == 'All':
            return list(self.lines)
        return [ln for ln in self.lines if ln.category == category]

    def to_csv(self) -> str:
        """Detailed list for a spreadsheet: the header row first, one row
        per line, then (when priced) a subtotal per category and the
        Material, Labor and Grand total rows, then warnings and the note
        (CP-UI-010 / CP-UI-044)."""
        from app_defaults import DISCLAIMER
        tot = self.money_totals()
        priced = tot['priced']
        rate = float(getattr(self, 'labor_rate', 0) or 0)
        buf = io.StringIO()
        w = csv.writer(buf)
        header = ['Category', 'Description', 'Qty', 'Unit', 'Notes']
        if priced:
            header += ['Unit price', 'Extension', 'Labor hours', 'Labor $', 'Price row']
        w.writerow(header)
        for ln in self.lines:
            row = [self.category_label(ln.category), self.line_label(ln),
                   ln.qty_str(), ln.unit, ln.notes]
            if priced:
                price = ln.price_cents()
                ext = ln.extension()
                hours = ln.hours_shown()
                labor = ln.labor_cost(rate)
                row += [
                    f'{price:.2f}' if price else '',
                    f'{ext:.2f}' if price else '',
                    f'{hours:.2f}' if hours else '',
                    f'{labor:.2f}' if labor else '',
                    getattr(ln, 'price_match', '') or '',
                ]
            w.writerow(row)
        if priced:
            def total_row(label, desc, ext, labor):
                r = [''] * len(header)
                r[0], r[1] = label, desc
                r[6] = f'{ext:.2f}'
                r[8] = f'{labor:.2f}' if labor else ''
                return r
            w.writerow([''] * len(header))
            for cat, ext, labor in tot['categories']:
                w.writerow(total_row('Subtotal', self.category_label(cat), ext, labor))
            w.writerow(total_row('Total', 'Material', tot['material'], 0))
            if tot['labor']:
                lab = [''] * len(header)
                lab[0], lab[1] = 'Total', f'Labor ({tot["hours"]:.2f} hr at ${rate:.2f}/hr)'
                lab[8] = f'{tot["labor"]:.2f}'
                w.writerow(lab)
            grand = [''] * len(header)
            grand[0], grand[1], grand[6] = 'Total', 'Grand total', f'{tot["grand"]:.2f}'
            w.writerow(grand)
        for msg in self.warnings:
            warn = [''] * len(header)
            warn[0] = 'Warning'
            warn[1] = str(msg)
            w.writerow(warn)
        note = [''] * len(header)
        note[0] = 'Note'
        note[1] = DISCLAIMER
        w.writerow(note)
        return _hyphens(buf.getvalue())

    def to_plain_text(self) -> str:
        from app_defaults import DISCLAIMER
        lines = ['DennCad - Material Estimate', DISCLAIMER, '=' * 48]
        cur_cat = ''
        tot = self.money_totals()
        for ln in self.lines:
            if ln.category != cur_cat:
                cur_cat = ln.category
                label = self.category_label(cur_cat)
                lines.append(f'\n{label}')
                lines.append('-' * len(label))
            extra = ''
            price = ln.price_cents()
            hours = ln.hours_shown()
            if price or hours:
                bits = []
                if price:
                    bits.append(f'x ${price:,.2f} = ${ln.extension():,.2f}')
                if hours:
                    bits.append(f'{hours:.2f} hr')
                extra = '   ' + '  '.join(bits)
            lines.append(f'  {self.line_label(ln):<36}  {ln.qty_str():>6} {ln.unit}{extra}')
            if ln.notes:
                lines.append(f'    ↳ {ln.notes}')
        if tot['priced']:
            lines.append('')
            lines.extend(_total_rows(self, tot))
        if self.warnings:
            lines.append('')
            lines.append(WARNINGS_HEADER)
            lines.append('-' * len(WARNINGS_HEADER))
            lines.extend(f'  {m}' for m in self.warnings)
        return _hyphens('\n'.join(lines))


def describe_footprint(rooms: list[dict], kind: str = 'house') -> str:
    """The building's real footprint for the list header, not the box
    around everything drawn: e.g. '28x40 two-story house + 24x24 garage'.

    Heated 1st-floor rooms are the house and garages are added after it;
    porches and decks are left out. A footprint that is not one rectangle
    reads as its area and outline, e.g. '1,560 sf house (40x52 outline)'.
    Returns '' when no enclosed room is drawn."""
    est = MaterialEstimator()
    kind = (kind or 'building').strip()
    classify = any(w in kind.lower() for w in ('house', 'cabin', 'tiny', 'building'))
    rects = [r for r in rooms or [] if r.get('type', 'room') == 'room'
             and float(r.get('w', 0) or 0) > 0 and float(r.get('h', 0) or 0) > 0]
    model = est._building_model(rects, [], classify, 1)
    house = model['ground_cond']
    garages = [r for r in model['ground_enc']
               if est._room_kind(r, classify) == 'garage']

    def dim(n: float) -> str:
        return str(int(round(n))) if abs(n - round(n)) < 0.05 else f'{n:.1f}'

    def piece(group, name):
        if not group:
            return ''
        area, _p, _e = est._rect_union(group)
        x0 = min(est._box(r)[0] for r in group)
        y0 = min(est._box(r)[1] for r in group)
        x1 = max(est._box(r)[2] for r in group)
        y1 = max(est._box(r)[3] for r in group)
        w, l = (x1 - x0) / 12.0, (y1 - y0) / 12.0
        if abs(area - w * l) < 1.0:
            return f'{dim(w)}x{dim(l)} {name}'
        return f'{area:,.0f} sf {name} ({dim(w)}x{dim(l)} outline)'

    parts = [piece(house, kind)]
    if garages and classify:
        parts.append(piece(garages, 'garage'))
    return ' + '.join(p for p in parts if p)


def describe_estimate(width_ft: float, length_ft: float, kind: str,
                      window_count: int = 0, door_count: int = 0,
                      rooms: list | None = None,
                      finishes: list | None = None,
                      footprint: str | None = None) -> str:
    """One line naming what the materials list is for.

    Example: 30x40 garage - 8 windows - 2 doors and a bathroom -
    exterior siding and roof metal

    footprint: the real footprint text (describe_footprint); when given it
    replaces 'WxL kind', which is only the box around what is drawn.
    """
    def dim(n: float) -> str:
        n = float(n)
        if abs(n - round(n)) < 0.05:
            return str(int(round(n)))
        text = f'{n:.1f}'.rstrip('0').rstrip('.')
        return text or '0'

    def counted(n: int, singular: str) -> str:
        n = int(n)
        if n == 1:
            return f'1 {singular}'
        return f'{n} {singular}s'

    kind = (kind or 'building').strip()
    skip = {
        'main', 'building', 'section', 'room', 'garage', 'house', 'shed',
        'deck', 'porch', 'barn', 'cabin', 'workshop', 'sunroom', 'lean-to',
        'lean to', 'carport', 'pergola', 'gazebo', kind.lower(),
    }
    groups: list[list] = []
    index: dict[str, int] = {}
    for raw in rooms or []:
        name = str(raw).strip()
        if not name:
            continue
        base = name.lower()
        while base and base[-1].isdigit():
            base = base[:-1].rstrip()
        if not base or base in skip:
            continue
        if base not in index:
            index[base] = len(groups)
            groups.append([base, 0])
        groups[index[base]][1] += 1
    # Fixed order, never the drawing's (CQ r6): rooms inside first, then
    # porches and decks; ties by name.
    _ROOM_ORDER = ('bedroom', 'bath', 'kitchen', 'living', 'dining', 'family',
                   'office', 'den', 'laundry', 'utility', 'mud', 'closet',
                   'hall', 'foyer', 'loft', 'bonus', 'sunroom', 'porch',
                   'deck', 'patio')

    def _rank(base):
        return next((i for i, w in enumerate(_ROOM_ORDER) if w in base),
                    len(_ROOM_ORDER) - 3.5)
    groups.sort(key=lambda g: (_rank(g[0]), g[0]))
    room_bits = []
    for base, n in groups:
        if n == 1:
            article = 'an' if base[:1] in 'aeiou' else 'a'
            room_bits.append(f'{article} {base}')
        else:
            word = base if base.endswith('s') else base + 's'
            room_bits.append(f'{n} {word}')
    if len(room_bits) > 2:
        room_txt = ', '.join(room_bits[:-1]) + ', and ' + room_bits[-1]
    elif len(room_bits) == 2:
        room_txt = f'{room_bits[0]} and {room_bits[1]}'
    else:
        room_txt = room_bits[0] if room_bits else ''

    parts = [footprint.strip() if footprint and footprint.strip()
             else f'{dim(width_ft)}x{dim(length_ft)} {kind}']
    if window_count:
        parts.append(counted(window_count, 'window'))
    door_bits = []
    if door_count:
        door_bits.append(counted(door_count, 'door'))
    if room_txt:
        door_bits.append(room_txt)
    if door_bits:
        parts.append(' and '.join(door_bits))
    fins = [f for f in (finishes or []) if f]
    if len(fins) > 2:
        parts.append(', '.join(fins[:-1]) + ', and ' + fins[-1])
    elif len(fins) == 2:
        parts.append(f'{fins[0]} and {fins[1]}')
    elif fins:
        parts.append(fins[0])
    return ' - '.join(parts)


# ── Settings ──────────────────────────────────────────────────────────────────

# Old .acad files never stored roof_framing. Before qb-roof the Roof page
# and EstimatorSettings both defaulted to stick-built rafters, and the
# estimator fell back to 'stick'. A missing field maps to stick so those
# files calculate as they did at d7bd24f (except the intended truss-bracing
# swap when the file actually records trusses).
ROOF_FRAMING_WHEN_MISSING = 'stick'
# New drawings, the Roof page, and a newly saved .acad default to trusses.
# GC-check-B4 B4-2 / B4-6 (IRC 2024 R403.1): a house or garage needs a perimeter
# foundation; posts are for decks, porches, pergolas and pole barns.
# Owner 2026-12-06 10:25 ("block or pad, u choose"): NEW houses start on a block
# crawl, Footer & CMU at the 30 in crawl default. Old files and settings with no
# saved foundation keep the pre-B4b value (FOUNDATION_WHEN_MISSING), so their
# takeoffs do not move; a saved value always wins.
HOUSE_DEFAULT_FOUNDATION = 'footer_block'
FOUNDATION_WHEN_MISSING = 'posts'
FOUNDATION_LABELS = {'posts': 'Posts (4x4)', 'footer_block': 'Footer & CMU Block',
                     'slab': 'Concrete Pad (Slab)', 'concrete_wall': 'Poured Concrete Wall'}

ROOF_FRAMING_NEW_DEFAULT = 'truss'


def normalize_roof_framing(value, *, missing=ROOF_FRAMING_WHEN_MISSING) -> str:
    """Return 'stick' or 'truss'. None or a blank value uses *missing*."""
    if value is None:
        return missing
    text = str(value).strip().lower()
    if not text:
        return missing
    if text in ('truss', 'trusses'):
        return 'truss'
    if text in ('stick', 'stick-built', 'stick built', 'rafter', 'rafters',
                'stick-built (rafters)'):
        return 'stick'
    return missing


def _estimator_blob(data) -> dict:
    """Return the estimator object from a .acad JSON or a bare blob."""
    if not isinstance(data, dict):
        return {}
    est = data.get('estimator')
    if isinstance(est, dict):
        return est
    # Bare estimator blob (no drawing payload).
    if 'items' not in data and 'layers' not in data:
        return data
    return {}


def roof_framing_from_acad(data) -> str:
    """Stick or truss from a .acad JSON (or its estimator blob).

    A missing roof_framing field is stick: that is what old files
    effectively used at d7bd24f.
    """
    est = _estimator_blob(data)
    if 'roof_framing' not in est:
        return ROOF_FRAMING_WHEN_MISSING
    return normalize_roof_framing(est.get('roof_framing'))


def put_roof_framing(data: dict, roof_framing: str) -> dict:
    """Return a copy of *data* with estimator.roof_framing set.

    Used when saving a drawing. Pass ROOF_FRAMING_NEW_DEFAULT for a
    new file that has not been edited.
    """
    out = dict(data or {})
    est = dict(out.get('estimator') or {})
    est['roof_framing'] = normalize_roof_framing(
        roof_framing, missing=ROOF_FRAMING_NEW_DEFAULT)
    out['estimator'] = est
    return out


# Stick-built Gable/Hip is its own setting. Old files never stored it.
# At d7bd24f the EstimatorSettings.truss_type default was fink, so a
# typical stick job was a gable unless the leftover Hip *truss* control
# leaked in. A missing field maps to gable so those files stay
# byte-identical; the truss hip setting no longer leaks into stick mode.
STICK_ROOF_STYLE_WHEN_MISSING = 'gable'
STICK_ROOF_STYLE_NEW_DEFAULT = 'gable'
# Each ceiling-joist line is two boards lapped over the center bearing.
# A board must reach this far past mid-span; stock is STOCK_LENGTHS_FT.
CEILING_JOIST_LAP_PAST_CENTER_FT = 0.25  # 3 in, 2024 IRC R802.5.2.1 minimum
CEILING_JOIST_MAX_STOCK_FT = max(STOCK_LENGTHS_FT)  # 16 ft (GC 11:32)

# LVL ridge / beam lengths a supplier carries (STOCK-style even lengths up
# to 24 ft; the app had no LVL list). A longer ridge is several pieces
# spliced only over a post or bearing wall (GC-check-INTEG roof-on #3).
LVL_STOCK_LENGTHS_FT = (8, 10, 12, 14, 16, 18, 20, 22, 24)

# Frame each drawn roof piece on its own when two or more are drawn over one
# roof mass (GC-check-INTEG roof-on #2). False = the plan-box gable.
ROOF_FRAME_PER_DRAWN_PIECE = True


LVL_SPLICE_WARNING = ('LVL splice needs post/bearing under it - locate and size '
                      'by LVL supplier or licensed PE.')


def lvl_splice_plan(ridge_ft: float, supports_ft=()) -> tuple[list, list]:
    """Supplier LVL pieces for one ridge run with the joints at real supports.

    supports_ft: positions (ft from the ridge start) of posts / bearing walls
    under the ridge line. Joints go on a support wherever one is in reach
    (<= 24 ft from the last joint); where none is, the joint is 24 ft on and
    is returned as unsupported (the caller warns per joint). Order of
    preference: fewest unsupported joints, fewest pieces, fewest feet bought.
    Returns ([stock_len_ft, ...], [(joint_ft, supported), ...]).
    """
    L = float(ridge_ft or 0.0)
    if L <= 0:
        return [], []
    top = float(LVL_STOCK_LENGTHS_FT[-1])
    sup = sorted({round(float(x), 3) for x in (supports_ft or ())
                  if 0.5 < float(x) < L - 0.5})

    def stock(seg):
        return next(int(v) for v in LVL_STOCK_LENGTHS_FT if v + 1e-6 >= seg)

    memo = {}

    def best(pos):
        key = round(pos, 3)
        if key in memo:
            return memo[key]
        if L - pos <= top + 1e-6:
            st = stock(L - pos)
            res = (0, 1, st, (st,), ())
        else:
            res = None
            cands = [(x, True) for x in sup if pos + 1e-6 < x <= pos + top + 1e-6]
            cands.append((pos + top, False))
            for x, ok in cands:
                u, n, buy, pcs, joints = best(x)
                st = stock(x - pos)
                cand = (u + (0 if ok else 1), n + 1, buy + st,
                        (st,) + pcs, ((round(x, 2), ok),) + joints)
                if res is None or cand[:3] < res[:3]:
                    res = cand
        memo[key] = res
        return res

    r = best(0.0)
    return list(r[3]), list(r[4])


def _dedupe_ft(xs, gap=1.0):
    """Collapse support positions closer than gap ft (a wall under the
    ridge is sampled every 6 in.) to their first point."""
    out = []
    for x in sorted(xs or ()):
        if not out or x - out[-1] > gap:
            out.append(x)
    return out


def lvl_ridge_pieces(ridge_ft: float) -> tuple[int, int]:
    """(count, length_ft) of supplier LVL pieces for one ridge run.

    Fewest pieces (ceil(ridge / 24)), each the shortest stock length that
    covers an equal share, so every splice can land on a post or bearing.
    """
    ridge_ft = float(ridge_ft or 0.0)
    if ridge_ft <= 0:
        return 0, 0
    top = LVL_STOCK_LENGTHS_FT[-1]
    n = max(1, int(math.ceil(ridge_ft / top - 1e-9)))
    share = ridge_ft / n
    length = next(L for L in LVL_STOCK_LENGTHS_FT if L + 1e-9 >= share)
    return n, length


def normalize_stick_roof_style(value, *, missing=STICK_ROOF_STYLE_WHEN_MISSING) -> str:
    """Return 'gable' or 'hip'. None or a blank value uses *missing*."""
    if value is None:
        return missing
    text = str(value).strip().lower()
    if not text:
        return missing
    if text in ('hip', 'hips'):
        return 'hip'
    if text in ('gable', 'gables'):
        return 'gable'
    return missing


def stick_roof_style_from_acad(data) -> str:
    """Gable or hip from a .acad JSON (or its estimator blob).

    A missing stick_roof_style field is gable: that is what old stick
    files effectively used at d7bd24f (truss_type defaulted to fink).
    """
    est = _estimator_blob(data)
    if 'stick_roof_style' not in est:
        return STICK_ROOF_STYLE_WHEN_MISSING
    return normalize_stick_roof_style(est.get('stick_roof_style'))


def put_stick_roof_style(data: dict, style: str) -> dict:
    """Return a copy of *data* with estimator.stick_roof_style set."""
    out = dict(data or {})
    est = dict(out.get('estimator') or {})
    est['stick_roof_style'] = normalize_stick_roof_style(
        style, missing=STICK_ROOF_STYLE_NEW_DEFAULT)
    out['estimator'] = est
    return out



def rafter_overhang_from_acad(data) -> float:
    """Eave overhang in feet from a .acad JSON (or its estimator blob).

    A missing (or unreadable) rafter_overhang_ft field is
    RAFTER_OVERHANG_LEGACY_FT (2 ft): old files opened with the Roof
    page's legacy 24 in eave, and owner rule keeps old files unchanged.
    Only newly created roofs get RAFTER_OVERHANG_DEFAULT_FT (1.5 ft),
    written explicitly so it is saved with the new file.
    """
    est = _estimator_blob(data)
    if 'rafter_overhang_ft' not in est:
        return float(RAFTER_OVERHANG_LEGACY_FT)
    try:
        v = float(est.get('rafter_overhang_ft'))
    except (TypeError, ValueError):
        return float(RAFTER_OVERHANG_LEGACY_FT)
    if v < 0:
        return float(RAFTER_OVERHANG_LEGACY_FT)
    return v


def put_rafter_overhang(data: dict, feet) -> dict:
    """Return a copy of *data* with estimator.rafter_overhang_ft set."""
    out = dict(data or {})
    est = dict(out.get('estimator') or {})
    try:
        v = float(feet)
    except (TypeError, ValueError):
        v = float(RAFTER_OVERHANG_DEFAULT_FT)
    est['rafter_overhang_ft'] = v
    out['estimator'] = est
    return out


def ceiling_joist_single_stock_ft(span_ft: float, stocks=None) -> int | None:
    '''Shortest job-stock board (8/10/12/14/16 ft) that spans wall to wall in
    one piece, or None when the span needs two lapped boards (> longest
    stock) (owner 5:05 PM: no lap, no lap warning when one board fits).'''
    span = float(span_ft or 0.0)
    if span <= 0:
        return None
    for stock in sorted(int(x) for x in (stocks or STOCK_LENGTHS_FT)):
        if stock + 1e-9 >= span:
            return stock
    return None


def ceiling_joist_stock_ft(span_ft: float, stocks=None) -> int | None:
    """Shortest STOCK_LENGTHS_FT board that reaches past mid-span with the lap.

    Returns None when half-span plus lap exceeds the longest stock (16 ft;
    do not invent a size).
    """
    need = float(span_ft or 0.0) / 2.0 + CEILING_JOIST_LAP_PAST_CENTER_FT
    if need <= 0:
        return None
    for stock in sorted(int(x) for x in (stocks or STOCK_LENGTHS_FT)):
        if stock + 1e-9 >= need:
            return stock
    return None





# Roof-page presets are 1 / 2 / 3 ft plus a manual eave input. The class
# and test default is 1.5 ft, which is none of those, so it is kept behind
# this named constant so takeoffs do not change. Report it for the owner.
RAFTER_OVERHANG_DEFAULT_FT = 1.5
RAFTER_OVERHANG_PRESET_FT = (1.0, 2.0, 3.0)
# Roof-page soffit widget opens here (inches). 18 in is the 1.5 ft
# estimator default; it is not a 1/2/3 ft preset, so the combo shows
# Custom and the spinbox shows 18.
RAFTER_OVERHANG_UI_INIT_IN = 18
# Old files with no saved rafter_overhang_ft keep the legacy Roof-page
# eave (the spinbox used to open at 24 in). Owner rule: new roofs 1.5 ft,
# old files unchanged.
RAFTER_OVERHANG_LEGACY_FT = 2.0
RAFTER_OVERHANG_LEGACY_IN = 24

# No dedicated OSB rim-board stock list lives in the repo. Kept at the old
# 8/10/12/16 (GC 11:32: an engineered rim-board product list, not 2x lumber;
# whether 14 ft OSB rim is stocked is an owner call). Used only to nest 1-3/4"
# OSB band boards on a TJI or floor-truss floor.
OSB_RIM_STOCK_FT = (8, 10, 12, 16)

# No I-joist or floor-truss span table is in the repo, so the takeoff
# does not list a depth or series (note: "size by manufacturer/PE").
# Squash-block yield only: each block is cut to the joist depth from
# stock 2x6. These inches match the joist portion already used in
# FLOOR_SYSTEM_DEPTH_IN (stair rise) and are not a listed joist size.
SQUASH_BLOCK_STOCK_FT = STOCK_LENGTHS_FT  # 2x6 lumber: job stock (B3 GC 11:32; was the OSB rim list)
SQUASH_BLOCK_CUT_IN = {'tji': 11.875, 'floor_truss': 16.0}


def pack_cut_blocks(n_blocks: int, cut_in: float,
                    stock_ft: tuple[int, ...] = SQUASH_BLOCK_STOCK_FT
                    ) -> dict[int, int]:
    """Nest n short cuts of cut_in inches into stock boards.

    Minimizes purchased LF, then board count. A board of L ft yields
    floor(L * 12 / cut_in) blocks. Used for 2x6 squash (smash) blocks.
    """
    n = int(n_blocks)
    cut = float(cut_in)
    if n <= 0 or cut <= 0:
        return {}
    stock = sorted({int(s) for s in (stock_ft or ()) if int(s) > 0})
    yields: list[tuple[int, int]] = []
    for s in stock:
        y = int((s * 12.0) // cut)
        if y > 0:
            yields.append((s, y))
    if not yields:
        return {max(stock) if stock else 8: n}
    inf = 10 ** 9
    max_y = max(y for _s, y in yields)
    limit = n + max_y
    best = [(inf, inf, -1, 0)] * (limit + 1)
    best[0] = (0, 0, -1, 0)
    for k in range(limit + 1):
        lf, boards, _prev, _piece = best[k]
        if lf >= inf:
            continue
        for s, y in yields:
            nk = k + y
            if nk > limit:
                continue
            cand = (lf + s, boards + 1, k, s)
            if cand[:2] < best[nk][:2]:
                best[nk] = cand
    chosen = None
    for k in range(n, limit + 1):
        lf, boards, _prev, _piece = best[k]
        if lf >= inf:
            continue
        key = (lf, boards, k)
        if chosen is None or key < chosen[0]:
            chosen = (key, k)
    if chosen is None:
        s0, y0 = yields[0]
        return {s0: int(ceil_qty(n / y0))}
    counts: dict[int, int] = {}
    k = chosen[1]
    while k > 0:
        _lf, _boards, prev, piece = best[k]
        if piece <= 0 or prev < 0:
            break
        counts[piece] = counts.get(piece, 0) + 1
        k = prev
    return counts


# Stick rafters size up to 2x8 when Table R802.4.1(1) requires it. Larger
# tabulated sizes are not listed (no invented 2x10 / 2x12 takeoff).
STICK_RAFTER_MAX_LISTED = '2x8'
CEILING_JOIST_CENTER_BEARING_NOTE = (
    'Ceiling joists need a center bearing wall or beam to lap on.')
CEILING_JOIST_LAP_NEEDS_BEARING = (
    'lap needs bearing wall or beam - add or have PE size.')
# Cite for a ridge that carries the roof when the ceiling joists are not ties
# (owner 5:05 PM): R802.3 ridge beam, R802.5.2.2 as given by the owner.
CEILING_JOIST_RIDGE_CITE = 'R802.3 / R802.5.2.2'
# Mid-span lap line: a wall or beam within this of center counts as bearing.
CEILING_JOIST_BEARING_TOL_IN = 18.0  # 1.5 ft


def room_ceiling_type(item) -> str:
    """'flat' or 'cathedral' from a room dict. Missing field is flat."""
    if not isinstance(item, dict):
        return 'flat'
    if 'ceiling_type' not in item:
        return 'flat'
    text = str(item.get('ceiling_type') or '').strip().lower()
    if not text:
        return 'flat'
    if text in ('cathedral', 'vaulted', 'vault'):
        return 'cathedral'
    if text in ('flat', 'level', 'standard'):
        return 'flat'
    return 'flat'


def write_ceiling_type(data: dict, value: str) -> dict:
    """Set ceiling_type only when it is the non-default (cathedral).

    Absent means flat, so old files stay unchanged and a flat value is
    not written.
    """
    out = dict(data or {})
    if room_ceiling_type({'ceiling_type': value}) == 'cathedral':
        out['ceiling_type'] = 'cathedral'
    else:
        out.pop('ceiling_type', None)
    return out


def stick_listed_rafter_size(size_req: str) -> str:
    """2x6, or 2x8 when the span table requires 2x8 or more. Never 2x10+."""
    req = str(size_req or '').strip().lower()
    if req in ('2x4', '2x6', ''):
        return '2x6'
    return STICK_RAFTER_MAX_LISTED


def _room_is_open_ceiling(item) -> bool:
    """Deck / porch / balcony labels do not get ceiling joists."""
    label = str((item or {}).get('label', '') or '')
    low = label.lower()
    return any(w in low for w in (
        'deck', 'porch', 'balcony', 'patio', 'carport', 'breezeway'))


def ceiling_joists_have_center_bearing(
        rooms, items, settings, *, span_is_x: bool = True,
        drawn_only: bool = False) -> bool:
    """True when a center bearing wall or Cantilever/beam sits under the lap.

    Ceiling joists are two boards lapped at mid-span (2024 IRC R802.5.2.1). A bearing
    is a wall near that mid-line (not an explicit non-bearing exterior
    wall) or a joist-fill beam, or the house-floor Cantilever the
    takeoff would place (crawl / foundation wall, one center beam up to
    40 ft, when substructure is included).
    """
    rooms = [r for r in (rooms or [])
             if isinstance(r, dict) and r.get('type', 'room') == 'room'
             and not _room_is_open_ceiling(r)
             and room_ceiling_type(r) != 'cathedral']
    if not rooms:
        return True
    items = [d for d in (items or []) if isinstance(d, dict)]

    def _xyxy(d):
        if 'x1' in d or 'y1' in d:
            x1 = float(d.get('x1', d.get('x', 0)) or 0)
            y1 = float(d.get('y1', d.get('y', 0)) or 0)
            x2 = float(d.get('x2', x1) or x1)
            y2 = float(d.get('y2', y1) or y1)
            return x1, y1, x2, y2
        x = float(d.get('x', 0) or 0)
        y = float(d.get('y', 0) or 0)
        w = float(d.get('w', 0) or 0)
        h = float(d.get('h', 0) or 0)
        return x, y, x + w, y + h

    def _room_box(r):
        x = float(r.get('x', 0) or 0)
        y = float(r.get('y', 0) or 0)
        return x, y, x + float(r.get('w', 0) or 0), y + float(r.get('h', 0) or 0)

    tol = CEILING_JOIST_BEARING_TOL_IN

    def _covers(room, mid):
        rx0, ry0, rx1, ry1 = _room_box(room)
        # Walls near mid-span, running along the eave (the non-span axis).
        for w in items:
            if w.get('type') != 'wall':
                continue
            if w.get('bearing') is False:
                continue
            wtype = str(w.get('wall_type') or '').lower()
            if wtype == 'exterior' and w.get('bearing') is not True:
                continue
            x1, y1, x2, y2 = _xyxy(w)
            if span_is_x:
                dist = min(abs(x1 - mid), abs(x2 - mid),
                           abs(((x1 + x2) / 2.0) - mid))
                # Also if the segment crosses mid.
                if (x1 - mid) * (x2 - mid) <= 0:
                    dist = min(dist, 0.0)
                overlap = max(0.0, min(max(y1, y2), ry1) - max(min(y1, y2), ry0))
            else:
                dist = min(abs(y1 - mid), abs(y2 - mid),
                           abs(((y1 + y2) / 2.0) - mid))
                if (y1 - mid) * (y2 - mid) <= 0:
                    dist = min(dist, 0.0)
                overlap = max(0.0, min(max(x1, x2), rx1) - max(min(x1, x2), rx0))
            if dist <= tol + 1e-6 and overlap >= 24.0:
                return True
        # Joist-fill with a beam size whose box covers the mid-line.
        for jf in items:
            if jf.get('type') != 'joist_fill':
                continue
            if not str(jf.get('beam_size') or '').strip():
                continue
            x0, y0, x1, y1 = _xyxy(jf)
            if span_is_x:
                if x0 - tol <= mid <= x1 + tol:
                    overlap = max(0.0, min(y1, ry1) - max(y0, ry0))
                    if overlap >= 24.0:
                        return True
            else:
                if y0 - tol <= mid <= y1 + tol:
                    overlap = max(0.0, min(x1, rx1) - max(x0, rx0))
                    if overlap >= 24.0:
                        return True
        return False

    # House-floor Cantilever: one center beam, crawl / foundation wall,
    # span over 8 ft and not past 40 ft, when substructure is included.
    # drawn_only (piece-mode laps): only a drawn wall or beam counts
    # (GC-check-INTEG-27c34f1 #2).
    fdn = str(getattr(settings, 'foundation_type', '') or '')
    auto = (not drawn_only
            and bool(getattr(settings, 'include_substructure', False))
            and fdn in ('footer_block', 'concrete_wall')
            and str(getattr(settings, 'building_type', 'building') or 'building')
            not in ('deck', 'porch', 'pergola', 'gazebo', 'carport'))
    if auto:
        xs = [r['x'] for r in rooms] + [r['x'] + r['w'] for r in rooms]
        span_in = (max(xs) - min(xs)) if span_is_x else 0.0
        if not span_is_x:
            ys = [r['y'] for r in rooms] + [r['y'] + r['h'] for r in rooms]
            span_in = max(ys) - min(ys)
        span_ft = span_in / 12.0
        if 8.0 < span_ft <= 40.0 + 1e-6:
            return True

    for room in rooms:
        x0, y0, x1, y1 = _room_box(room)
        mid = (x0 + x1) / 2.0 if span_is_x else (y0 + y1) / 2.0
        if not _covers(room, mid):
            return False
    return True




def room_ceiling_combo_state(item) -> tuple[bool, str]:
    """(visible, 'flat'|'cathedral') for the Properties Ceiling combo.

    Visible only for a room item. Absent or unknown ceiling_type means
    'flat'. Does not write the field.
    """
    if item is None:
        return False, 'flat'
    if isinstance(item, dict):
        typ = str(item.get('type') or 'room')
        val = room_ceiling_type(item)
    else:
        typ = str(getattr(item, 'type', None) or type(item).__name__)
        raw = {'type': 'room',
               'ceiling_type': getattr(item, 'ceiling_type', None)}
        val = room_ceiling_type(raw)
    name = typ.lower().replace('_', '').replace('-', '')
    if name in ('room', 'roomitem'):
        return True, val if val in ('flat', 'cathedral') else 'flat'
    return False, 'flat'


@dataclass
class EstimatorSettings:
    # Post / substructure
    post_spacing_x_ft: float  = 8.0    # ft
    post_spacing_y_ft: float  = 8.0    # ft
    post_height_ft:    float  = 3.0    # ft (above grade)
    joist_size:        str    = '2x10'
    beam_size:         str    = '3x10'
    # Floor joist spans (IRC R502.3.1(2), No. 2): SP, DF-L, HF or SPF.
    lumber_species:    str    = 'SP'
    # When True, pick a 1- or 2-ply beam with more posts if the table
    # allows; 3-ply is used only when no 2-ply fits. Default False
    # keeps fewest posts first (a 3-ply can win). CQ adds the Settings
    # checkbox; this is the estimator param only.
    prefer_2ply_beams: bool   = False

    # Decking
    decking_type:      str    = 'deck_board'   # 'deck_board' | 'plywood'
    deck_board_width:  float  = 5.5            # actual inches (5/4×6 default)
    # Composite decking and the deck cover (owner t815u). The defaults keep
    # every old take-off identical (wood boards, no cover).
    deck_material:     str    = 'wood'      # 'wood' | 'composite'
    deck_comp_style:   str    = 'grooved'   # 'grooved' (hidden clips) | 'solid' (face screws)
    deck_comp_color:   str    = ''          # maker colour name
    deck_cover:        str    = 'none'      # 'none' | 'awning' | 'pergola'
    deck_cover_roofing: str   = 'metal'     # 'metal' | 'shingles' | 'polycarbonate'
    deck_cover_pitch:  float  = 2.0         # awning pitch, in/12
    waste_pct:         float  = 10.0           # % overage

    # Wall / rail framing
    # 'walls' | 'rails' (4" balusters) | 'rails_4' | 'rails_55'
    surface_mode:      str    = 'walls'
    rail_cap_size:     str    = '2x6'     # flat cap on the 36" rail: '2x6' | '2x8'
    stud_spacing:      int    = 16        # inches o.c. (16 or 24)
    stud_size:         str    = '2x4'     # '2x4' | '2x6'
    plate_count:       int    = 2         # 1 or 2 top plates
    ceiling_ht_ft:     float  = 8.0       # ft

    # Roof
    roof_pitch:        int    = 4         # in/12
    rafter_spacing:    int    = 16        # inches o.c.
    rafter_overhang_ft: float = RAFTER_OVERHANG_DEFAULT_FT  # ft; not 1/2/3 (see constant)
    # Class default stays 'stick' so a missing .acad field (and any
    # EstimatorSettings() call that omits the key) matches d7bd24f.
    # New drawings and the Roof page use ROOF_FRAMING_NEW_DEFAULT ('truss').
    roof_framing:      str    = 'stick'   # 'stick' (rafters) | 'truss'
    truss_type:        str    = 'fink'    # fink|king_post|queen|howe|double_fink|scissor|attic|mono|gambrel|hip
    truss_spacing_in:  float  = 24.0      # o.c. (engineered trusses)
    truss_chord:       str    = ''        # '' = auto (2x4 ≤32' span, else 2x6)
    # Drywall thickness override (inches; 0 = the rule). Rule (owner, Nov 28):
    # walls 1/2"; a ceiling framed at 24" o.c. 5/8", at 16" o.c. 1/2".
    drywall_wall_in:   float  = 0.0
    drywall_ceiling_in: float = 0.0
    # Stick-built cathedral / vaulted: no ceiling joists or rafter ties.
    # The ridge is an engineered LVL; size by the supplier or a PE.
    cathedral_ceiling:  bool   = False
    # Stick-built plan shape. Independent of truss_type so a leftover Hip
    # truss setting cannot turn a gable stick roof into a hip. Default
    # gable matches old files at d7bd24f (truss_type defaulted to fink).
    stick_roof_style:   str    = 'gable'  # 'gable' | 'hip'

    # Concrete / footings
    footing_dia_in:    int    = 12        # inches (tube form)
    footing_depth_in:  int    = 42        # inches
    # How concrete is bought: 'auto' (one rule for every pour: job total
    # 1 cu yd and up by ready-mix truck, below that 80 lb bags), 'ready_mix',
    # or 'bags'. One or the other is
    # listed, never both.
    concrete_supply:   str    = 'auto'
    # 'bought' trusses come plated from the truss plant: no chord/web lumber,
    # gussets or gusset glue. 'site_built' lists those.
    truss_source:      str    = 'bought'

    # Toggles
    include_substructure: bool = True
    include_decking:     bool = True
    include_walls:       bool = True
    include_hardware:    bool = True
    include_concrete:    bool = True
    include_roof:        bool = False
    include_finish:      bool = False
    include_electrical:  bool = False
    include_drywall:     bool = True
    include_insulation:  bool = True
    include_flooring:    bool = True
    include_doors_windows: bool = True
    include_siding:      bool = True
    include_roofing:     bool = False
    # Roof vents and ice & water shield inside the roofing takeoff. Their
    # rules wait on Batch 3 (GC-A05 vent net-free-area, GC-A09 ice barrier)
    # and the owner's call, so the app turns them on only where they were on
    # before B2 (garage, shed, presets that ask for roofing). Default True
    # keeps every direct caller of the estimator unchanged.
    include_roof_extras: bool = True
    include_trim:        bool = False
    include_plumbing:    bool = False
    include_hvac:        bool = False
    include_fixtures:    bool = True     # take off drawn fixtures (plumbing/elec/HVAC/etc.)
    # Selection-only: count the drawn items and do not invent the rest
    # of the building from the dimension rows.
    drawn_only:          bool = False

    # Type selectors
    flooring_type:       str  = 'lvp'       # 'lvp' | 'tile' | 'carpet' | 'hardwood'
    siding_type:         str  = 'vinyl'     # family: vinyl|hardie|wood|masonry|stucco
    siding_profile:      str  = ''          # SIDING_CHOICES id; '' keeps the family default
    roofing_type:        str  = 'shingles'  # 'shingles' | 'metal'
    ceiling_insul_r:     int  = 38          # attic / roof-joist R (30/38/49)
    # '' keeps the older band/rim joist takeoff (decks and existing tests).
    # '2x10' | 'tji' | 'floor_truss' is the house floor, crawlspace or upper story.
    floor_system:        str  = ''
    wall_insul:          str  = 'R-13'      # exterior-wall batts: 'R-13' | 'R-15'
    attic_insul:         str  = 'batt'      # 'batt' | 'blow_cellulose' | 'blow_fiberglass'

    # Building sections — used when no items are drawn.
    # Each entry: {'label': str, 'width_ft': float, 'length_ft': float}
    # Falls back to building_width_ft / building_length_ft when list is empty.
    building_sections:   list  = field(default_factory=list)
    building_width_ft:   float = 20.0   # legacy / single-section fallback
    building_length_ft:  float = 30.0   # legacy / single-section fallback
    door_count:          int   = 2    # default doors synthesized when none drawn
    window_count:        int   = 4    # default windows synthesized when none drawn
    # Explicit opening schedule (real sizes) used when none are drawn.
    # Each entry: {'width_in': float, 'height_in': float, 'qty': int}
    door_specs:          list  = field(default_factory=list)
    window_specs:        list  = field(default_factory=list)

    # Foundation
    foundation_type:     str   = FOUNDATION_WHEN_MISSING   # 'posts'|'footer_block'|'slab'|'concrete_wall'
    post_size:           str   = '4x4'     # '4x4' | '6x6'
    crawl_space_ht_in:   float = 30.0      # crawl space height for footer_block (in)

    # Building type — drives which calculations run.
    # 'building' | 'deck' | 'pole_barn' | 'garage' | 'shed' | 'pergola'
    # | 'carport' | 'gazebo' | 'porch' | 'lean_to'
    building_type:       str   = 'building'
    num_stories:         int   = 1           # story multiplier for walls/finishes
    # Ground snow load (psf) for the exterior header table, IRC R602.7(1).
    # 0 = not set: the table's 30 psf column (it is also the floor for any
    # lower load, per the table's own note).
    ground_snow_psf:     float = 0.0

    # Open-structure specifics (pergola / carport / gazebo / porch / lean-to)
    os_post_size:        str   = '6x6'       # post timber size
    os_post_spacing_ft:  float = 8.0         # post spacing along the beam line (ft)
    os_post_height_ft:   float = 8.0         # finished post height above grade (ft)
    os_beam_size:        str   = '2x10'      # carrier beam ply size (doubled)
    os_rafter_size:      str   = '2x8'       # rafter / shade-slat member size
    os_rafter_spacing_in: float = 16.0       # rafter / slat spacing o.c. (in)
    os_slat_spacing_in:  float = 6.0         # pergola top shade-slat gap spacing (in)
    os_roof_type:        str   = 'open'      # 'open'|'metal'|'shingles'|'polycarbonate'

    # Pole Barn specific (used when building_type == 'pole_barn')
    pb_col_size:         str   = '6x6'       # column timber size
    pb_col_spacing_ft:   float = 10.0        # column spacing along walls (ft)
    pb_col_embed_ft:     float = 4.0         # embed depth below grade (ft); at least DEFAULT_FROST_DEPTH_IN
    pb_col_height_ft:    float = 12.0        # column height above grade (ft)
    pb_girt_spacing_in:  float = 36.0        # horizontal girt o.c. (in), 3 ft
    pb_truss_spacing_ft: float = 4.0         # roof truss spacing (ft)
    pb_purlin_spacing_in: float = 24.0       # roof purlin o.c. (in)
    pb_roof_cladding:    str   = 'metal'     # 'metal' | 'shingles' (legacy; see roof_material)
    pb_wall_cladding:    str   = 'metal'     # 'metal' | 'board_batten' | 'lp_smartside'
    pb_skirt_type:       str   = 'pt_skirt'  # 'pt_skirt' | 'grade_beam' | 'none'
    pb_floor_type:       str   = 'gravel'    # 'concrete' | 'gravel' | 'none'
    # Sizes the supplier or PE sets (GC audit 2026-11-28). Empty = the line
    # is counted and says "size per supplier/PE".
    pb_band_size:        str   = ''          # truss carrier (band), e.g. '2x12'
    pb_hole_dia_in:      float = 0.0         # post hole diameter (in)
    pb_bags_per_hole:    float = 0.0         # 80 lb bags per hole (footing design)
    # Painted-metal colors for the 3D view, and for takeoff line names when
    # pole-barn wainscot is on. Missing on old .acad files yields these defaults.
    pb_roof_color:       str   = '#535654'   # Charcoal
    pb_wall_color:       str   = '#c5bda0'   # Light Stone
    pb_trim_color:       str   = '#292d2d'   # Black
    # Optional metal wainscot. Missing keys on old .acad files leave this off
    # so existing drawings open unchanged and the takeoff stays identical.
    # When on, takeoff splits wall sheets at the break and lists wainscot
    # panels plus transition/Z (chair rail) trim (owner t792u/t793u/t794u).
    pb_wainscot:            bool  = False
    pb_wainscot_height_ft:  float = 3.0      # clamped 3-6 ft
    pb_wainscot_color:      str   = '#535654'  # Charcoal; separate from wall
    # B3 GC 12:00: 'Attached or heated' pole barn (R905.1.2 exception does
    # not apply). Off by default; saved in the file only when on.
    pb_attached_or_heated:  bool  = False
    # OWNER6 (GC item 7): an attached garage is not a detached accessory
    # structure, so the R905.1.2 ice-barrier exception does not apply.
    attached_structure:     bool  = False

    # Per-structure wainscot for houses, sheds and other non-pole buildings
    # (owner t795u). Off by default: old .acad files and every takeoff stay
    # byte-identical. Material ids and color names are wainscot_catalog's;
    # pole barns keep the metal pb_wainscot path above.
    wainscot_on:            bool  = False
    wainscot_height_ft:     float = 3.0      # clamped 3-6 ft
    wainscot_material:      str   = 'stone_veneer'
    wainscot_color:         str   = ''       # '' = the material's first color

    # Roof and wall material, one choice for EVERY project type (owner call
    # via CQ, GC F6). '' = not chosen: derive the old default for the type
    # (see roof_material_of / wall_material_of), so a file or caller that never
    # set it takes off exactly as before. Metal roof, trim, closure and wall
    # lines come only from the chosen material, never from the building type.
    roof_material:       str   = ''          # '' | 'shingles' | 'metal'
    wall_material:       str   = ''          # '' | 'siding' | 'metal'

    # Stock lengths
    stock_lengths_ft:  list[int] = field(default_factory=lambda: list(STOCK_LENGTHS_FT))  # GC 11:32: 8/10/12/14/16


ROOF_MATERIALS = ('shingles', 'metal')
WALL_MATERIALS = ('siding', 'metal')


def roof_material_of(settings) -> str:
    """'metal' or 'shingles' for this project. An explicit roof_material wins;
    otherwise the type's own choice (takeoff_rules.roof_material, B3: a barn
    follows its roof cladding, a carport / gazebo its roof type), then
    roofing_type."""
    from takeoff_rules import roof_material
    return roof_material(settings)


def wall_material_of(settings) -> str:
    """'metal' or 'siding'. Explicit wall_material wins; otherwise a barn is
    metal unless its wall cladding says otherwise, and every other type is
    siding (old default)."""
    m = str(getattr(settings, 'wall_material', '') or '').strip().lower()
    if m in WALL_MATERIALS:
        return m
    if getattr(settings, 'building_type', 'building') == 'pole_barn':
        return ('metal' if str(getattr(settings, 'pb_wall_cladding', 'metal')
                               ).lower() == 'metal' else 'siding')
    return 'siding'


def pb_wall_cladding_of(settings) -> str:
    """Pole-barn wall cladding: 'metal', or the chosen non-metal one."""
    if wall_material_of(settings) == 'metal':
        return 'metal'
    c = str(getattr(settings, 'pb_wall_cladding', '') or '')
    return c if c in ('board_batten', 'lp_smartside') else 'board_batten'


# ── Header size by span ───────────────────────────────────────────────────────

def _header_size(opening_in: float) -> str:
    """Return nominal header lumber size for a given rough opening width."""
    ft = opening_in / 12
    if ft <= 4:  return '2x6'
    if ft <= 6:  return '2x8'
    if ft <= 8:  return '2x10'
    return '2x12'


def _header_spec(opening_in: float) -> tuple[str, int, str]:
    """Return (member, piece_count, note) for a rough-opening header.
    Dimensional lumber to 8 ft; engineered LVL for wider (garage) openings."""
    ft = opening_in / 12
    if ft <= 4:  return ('2x6',  2, 'doubled 2x6')
    if ft <= 6:  return ('2x8',  2, 'doubled 2x8')
    if ft <= 8:  return ('2x10', 2, 'doubled 2x10')
    if ft <= 10: return ('1-3/4x9-1/4 LVL',  2, '(2)-ply LVL')
    if ft <= 12: return ('1-3/4x11-7/8 LVL', 2, '(2)-ply LVL')
    if ft <= 16: return ('1-3/4x14 LVL',     3, '(3)-ply LVL')
    return ('1-3/4x16 LVL', 3, '(3)-ply LVL — verify w/ engineer')


_KING_WIND_MPH = 140.0      # at or past this the narrow openings get 2 kings a side


def _opening_trimmers(opening_in: float, wind_mph=None) -> tuple[int, int]:
    """Return (king, jack) counts for one opening, both ends together.

    Each end, at 16 in o.c.: up to 5'-0" gets 1 jack and 1 king (2 kings a
    side only at 140 mph and up, GC-check-MERGE-ALLACC 2.4), up to 8'-0" gets
    2 jacks and 2 kings. Wider openings add another jack at each end, and a
    third king past 12 ft. The header bears on the jacks. Kings run the full
    stud height.
    """
    ft = opening_in / 12.0
    if ft <= 3.5:
        return 2, 2
    if ft <= 5.0:
        high_wind = wind_mph is not None and float(wind_mph) >= _KING_WIND_MPH
        return (4 if high_wind else 2), 2
    if ft <= 8.0:
        return 4, 4
    if ft <= 12.0:
        return 4, 6
    return 6, 6


# ── Exterior bearing-wall headers: IRC 2024 Table R602.7(1) (qb-r12) ──────────
#
# "Girder spans and header spans for exterior bearing walls" (No. 2 Douglas
# fir-larch, hem-fir, Southern pine, spruce-pine-fir). The table lives in
# code_tables.py (HEADER_R602_7_1, header_span_r602_7_1); this file imports
# it and holds no table values.
#   - Building width is the roof span, perpendicular to the ridge. Table
#     footnote 3 (IRC 2024 Table R602.7(1)): "Building width is measured
#     perpendicular to the ridge. For widths between those shown, spans are
#     permitted to be interpolated." Widths between 12 / 24 / 36 ft are
#     interpolated; under 12 ft uses the 12 ft column; past 36 ft the table
#     has no value and the header is an LVL.
#   - Ground snow 30 psf unless the job sets one; under 30 uses the 30 psf
#     column and a load between two columns steps UP to the next column.
#     Past 70 psf the table has no value.
#   - Load row: "roof_ceiling" for a wall under the roof, "..._1_clear_floor"
#     with one floor above, "..._2_clear_floors" with two. The clear-span
#     rows are the conservative ones (center-bearing rows allow more span).
#   - The spans assume the header top is laterally braced (table note).
_R602_7_1_ORDER = ((2, '2x6'), (2, '2x8'), (2, '2x10'), (2, '2x12'), (3, '2x12'))
_R602_7_1_LOAD_ROW = {0: 'roof_ceiling', 1: 'roof_ceiling_1_clear_floor',
                      2: 'roof_ceiling_2_clear_floors'}
_R602_7_1_LOAD_NAME = {
    'roof_ceiling': 'roof and ceiling',
    'roof_ceiling_1_clear_floor': 'roof, ceiling and one clear-span floor',
    'roof_ceiling_2_clear_floors': 'roof, ceiling and two clear-span floors',
}


def _lvl_header_spec(opening_in: float, why: str, nj=None
                     ) -> tuple[str, int, str, int | None]:
    """Engineered LVL for a rough opening the dimensional rows of
    R602.7(1) do not cover. The LVL depth ladder is the estimator's own
    (not from R602.7); the LVL maker's span table or a PE sets the size.
    nj is the table jack count (per end) of the last dimensional row
    walked, or None when the table has no value at this width / snow /
    load row."""
    ft = opening_in / 12
    if ft <= 10:
        mem, plies = '1-3/4x9-1/4 LVL', 2
    elif ft <= 12:
        mem, plies = '1-3/4x11-7/8 LVL', 2
    elif ft <= 16:
        mem, plies = '1-3/4x14 LVL', 3
    else:
        mem, plies = '1-3/4x16 LVL', 3
    return (mem, plies,
            f'({plies})-ply LVL; {why}; size per LVL maker span table or PE',
            nj)


def _jacks_both_ends(opening_in: float, nj_per_end=None,
                     wind_mph=None) -> tuple[int, int]:
    """(king, jack) both ends: kings from the r10 RO row; jacks per side
    are max(the table NJ, the r10 RO row) (qb-r12)."""
    king, jack = _opening_trimmers(opening_in, wind_mph)
    if nj_per_end is not None:
        jack = max(int(nj_per_end), jack // 2) * 2
    return king, jack


# Interior bearing-wall headers: IRC 2024 Table R602.7(2), via
# code_tables.max_girder_span_in (no copy of the table). "One floor only"
# and "Two floors" rows; widths 12 / 24 / 36 ft, interpolated; under 12 ft
# uses the 12 ft column; over 36 ft is an LVL. Used for cased openings in
# interior bearing walls (qb-r13). A top-floor interior bearing wall
# (floors_above 0) uses the one-floor row, labelled preliminary.
_R602_7_2_ORDER = (
    (2, '2x4'), (2, '2x6'), (2, '2x8'), (2, '2x10'), (2, '2x12'),
    (3, '2x8'), (3, '2x10'), (3, '2x12'),
    (4, '2x8'), (4, '2x10'), (4, '2x12'),
)
_PRELIMINARY_PE = 'preliminary, verify with the building department or a PE'


def _interior_header_spec(opening_in: float, width_ft: float, floors: int,
                          allow_3ply: bool) -> tuple[str, int, str, None]:
    """(member, piece_count, note, NJ=None) for a header in an interior
    bearing wall, looked up in 2024 IRC Table R602.7(2)."""
    from code_tables import max_girder_span_in
    width = max(12.0, float(width_ft))
    floors_n = 1 if int(floors) <= 1 else 2
    why_floors = 'one floor' if floors_n == 1 else 'two floors'
    if int(floors) >= 3 or width > 36.0 + 1e-9:
        why = (f'{int(floors)} floors is past {_T.cite("headers_int")}'
               if int(floors) >= 3
               else f'{width:g} ft wide is past {_T.cite("headers_int")} (36 ft)')
        mem, plies, note, nj = _lvl_header_spec(opening_in, why)
        return mem, plies, f'{note}; {_PRELIMINARY_PE}', None
    for plies, size in _R602_7_2_ORDER:
        if plies >= 3 and not allow_3ply:
            continue
        span = max_girder_span_in(plies, size, width, floors_n)
        if span is None:
            continue
        if opening_in <= span + 1e-9:
            word = {2: 'doubled', 3: 'tripled', 4: 'quadrupled'}[plies]
            ft, inches = divmod(int(span), 12)
            span_txt = "%d'-%d\"" % (ft, inches)
            return (size, plies,
                    f'{word} {size} ({_T.cite("headers_int")}: {width:g} ft wide, '
                    f'{why_floors}, spans {span_txt}; {_PRELIMINARY_PE})',
                    None)
    mem, plies, note, nj = _lvl_header_spec(
        opening_in,
        f'{opening_in:g}" RO is past the longest dimensional header in '
        f'{_T.cite("headers_int")} ({width:g} ft wide, {why_floors})')
    return mem, plies, f'{note}; {_PRELIMINARY_PE}', None


def _exterior_header_spec(opening_in: float, width_ft: float, snow_psf: float,
                          floors_above: int, allow_3ply: bool
                          ) -> tuple[str, int, str, int | None]:
    """(member, piece_count, note, NJ per end or None) for a header in an
    exterior bearing wall.

    opening_in is the rough opening. The smallest dimensional header of
    IRC R602.7(1) whose span covers it is used: 2-2x6, 2-2x8, 2-2x10,
    2-2x12, then 3-2x12 (not in a 2x4 wall). Past that, or where the table
    has no value (over 36 ft wide, over 70 psf, three floors up), an LVL.
    The 4th value is the table NJ (jacks per end) for the row used, or the
    largest NJ walked when the opening goes to an LVL past those rows,
    or None when the table has no value."""
    from code_tables import header_span_r602_7_1
    row = _R602_7_1_LOAD_ROW.get(int(floors_above))
    snow = float(snow_psf)
    width = max(12.0, float(width_ft))
    if snow > 70:
        return _lvl_header_spec(
            opening_in, f'ground snow {snow:g} psf is past the '
                        f'{_T.cite("headers_ext")} (70 psf)')
    if row is None:
        return _lvl_header_spec(
            opening_in, f'{int(floors_above)} floors above is past the '
                        f'{_T.cite("headers_ext")} (two floors)')
    if width > 36.0 + 1e-9:
        return _lvl_header_spec(
            opening_in, f'{width:g} ft wide is past {_T.cite("headers_ext")} (36 ft)')
    snow_col = 30 if snow <= 30 else 50 if snow <= 50 else 70
    last_nj = None
    for plies, size in _R602_7_1_ORDER:
        if plies == 3 and not allow_3ply:
            continue
        cell = header_span_r602_7_1(size, plies, width, snow, row)
        if cell is None:
            continue
        span, nj = cell
        last_nj = nj if last_nj is None else max(last_nj, nj)
        if opening_in <= span + 1e-9:
            word = 'doubled' if plies == 2 else 'tripled'
            return (size, plies,
                    f'{word} {size} ({_T.cite("headers_ext")}: {snow_col} psf, '
                    f'{width:g} ft wide, {_R602_7_1_LOAD_NAME[row]}, '
                    f"spans {int(span) // 12}'-{int(span) % 12}\", "
                    f"{nj} jack{'' if nj == 1 else 's'} a side)",
                    nj)
    return _lvl_header_spec(
        opening_in, f'{opening_in:g}" RO is past the longest dimensional '
                    f'header in {_T.cite("headers_ext")} ({snow_col} psf, {width:g} ft wide, '
                    f'{_R602_7_1_LOAD_NAME[row]})', last_nj)


# Estimator siding list. ``viewer`` is the 3D paint profile. Names describe
# the profile. Tooltips may name the Royal / CertainTeed shape they follow.
SIDING_CHOICES = (
    {'id': 'vinyl_lap4', 'family': 'vinyl', 'viewer': 'lap4',
     'label': 'Vinyl — Clapboard 4"',
     'tip': 'Double-4 lap, about a 4 in exposure. Royal / CertainTeed MainStreet style.'},
    {'id': 'vinyl_mono4', 'family': 'vinyl', 'viewer': 'mono4',
     'label': 'Vinyl — Deep lap 4"',
     'tip': 'Monogram-style 4 in lap with a deeper shadow line.'},
    {'id': 'vinyl_lap5', 'family': 'vinyl', 'viewer': 'lap5',
     'label': 'Vinyl — Clapboard 5"',
     'tip': 'Double-5 lap. Wider 5 in exposure.'},
    {'id': 'vinyl_dutch', 'family': 'vinyl', 'viewer': 'dutch',
     'label': 'Vinyl — Dutch lap',
     'tip': 'Dutch lap, about 4-1/2 in. Beveled top and a cove shadow.'},
    {'id': 'vinyl_triple3', 'family': 'vinyl', 'viewer': 'triple3',
     'label': 'Vinyl — Triple 3"',
     'tip': 'Triple-3 lap. Narrow 3 in exposure.'},
    {'id': 'vinyl_lap8', 'family': 'vinyl', 'viewer': 'lap8',
     'label': 'Vinyl — Single 8"',
     'tip': 'Single 8 in lap. Wide boards.'},
    {'id': 'vinyl_batten', 'family': 'vinyl', 'viewer': 'batten',
     'label': 'Vinyl — Board and batten',
     'tip': 'Vertical board and batten. Raised strip about every 12 in.'},
    {'id': 'vinyl_channel', 'family': 'vinyl', 'viewer': 'channel',
     'label': 'Vinyl — Vertical channel',
     'tip': 'Vertical groove, about a 7 in reveal.'},
    {'id': 'vinyl_beaded', 'family': 'vinyl', 'viewer': 'beaded',
     'label': 'Vinyl — Beaded',
     'tip': 'Beaded seam lap. A small bead at the joint.'},
    {'id': 'vinyl_insulated', 'family': 'vinyl', 'viewer': 'insulated',
     'label': 'Vinyl — Insulated lap',
     'tip': 'Foam-backed lap. Same exposure, a deeper shadow.'},
    {'id': 'vinyl_shake', 'family': 'vinyl', 'viewer': 'shake',
     'label': 'Vinyl — Cedar shake',
     'tip': 'Straight cedar-shake profile. Staggered joints, about 7 in courses.'},
    {'id': 'vinyl_scallop', 'family': 'vinyl', 'viewer': 'scallop',
     'label': 'Vinyl — Scallop',
     'tip': 'Fish-scale scallop. Round bottom edge.'},
    {'id': 'vinyl_halfround', 'family': 'vinyl', 'viewer': 'halfround',
     'label': 'Vinyl — Half-round',
     'tip': 'Half-round shingle. Deeper arch than scallop.'},
    {'id': 'hardie_lap', 'family': 'hardie', 'viewer': 'lap5',
     'label': 'Fiber cement lap',
     'tip': 'Fiber-cement lap siding, about a 5 in exposure.'},
    {'id': 'hardie_batten', 'family': 'hardie', 'viewer': 'batten',
     'label': 'Fiber cement board and batten',
     'tip': 'Fiber-cement board and batten.'},
    {'id': 'wood_lap', 'family': 'wood', 'viewer': 'lap8',
     'label': 'Wood lap',
     'tip': 'Wood lap siding. Wide boards.'},
    {'id': 'wood_batten', 'family': 'wood', 'viewer': 'batten',
     'label': 'Wood board and batten',
     'tip': 'Wood board and batten.'},
    # Cape Cod walk bug 8: real cedar shake (wood shingles). The 3D / Building
    # "Cedar shake" saves as this, not as the vinyl cedar-shake profile.
    {'id': 'wood_shake', 'family': 'wood', 'viewer': 'shake',
     'label': 'Wood — Cedar shake',
     'tip': 'Cedar shingle siding (shakes). Staggered butts, about 7 in courses.'},
    {'id': 'brick', 'family': 'masonry', 'viewer': 'brick',
     'label': 'Brick',
     'tip': 'Brick veneer, running bond.'},
    {'id': 'stone', 'family': 'masonry', 'viewer': 'stone',
     'label': 'Cut stone',
     'tip': 'Cut stone veneer.'},
    {'id': 'stucco', 'family': 'stucco', 'viewer': 'stucco',
     'label': 'Smooth stucco',
     'tip': 'Smooth stucco field.'},
)
SIDING_BY_ID = {c['id']: c for c in SIDING_CHOICES}


def siding_choice(settings) -> dict:
    """Profile for a settings object. A plain ``vinyl`` key stays clapboard."""
    prof = str(getattr(settings, 'siding_profile', '') or '')
    if prof in SIDING_BY_ID:
        return SIDING_BY_ID[prof]
    fam = str(getattr(settings, 'siding_type', 'vinyl') or 'vinyl')
    fallback = {
        'hardie': 'hardie_lap', 'wood': 'wood_lap', 'masonry': 'brick',
        'brick': 'brick', 'stone': 'stone', 'stucco': 'stucco',
    }.get(fam, 'vinyl_lap4')
    return SIDING_BY_ID[fallback]


# ══════════════════════════════════════════════════════════════════════════════
# Fixture → material takeoff registry
# ══════════════════════════════════════════════════════════════════════════════
# Every fixture the user can drop on the canvas maps to the real construction
# materials + rough-in it requires — "down to the last screw."  Each entry is a
# list of (category, description, qty_per_fixture, unit, note) tuples.  Counts
# are aggregated across identical lines in MaterialEstimator._calc_fixtures().

_FX_PLUMB  = 'Plumbing Fixtures & Rough-In'
_FX_ELEC   = 'Electrical Devices & Rough-In'
_FX_HVAC   = 'HVAC Equipment & Distribution'
_FX_APPL   = 'Appliances'
_FX_CAB    = 'Cabinets & Millwork'
_FX_STAIR  = 'Stairs & Railings'
_FX_MASON  = 'Masonry & Fireplace'
_FX_STEEL  = 'Structural Steel & Columns'
_FX_FURN   = 'Furnishings (FF&E — owner supplied)'
_FX_LAYOUT = 'Layout Templates (reference only)'
_FX_INSUL  = 'Insulation'

# Shared plumbing supply rough-in for a lavatory/sink drop (hot + cold)
_SINK_SUPPLY = [
    (_FX_PLUMB, '1/2" angle stop valve',            2, 'each', 'Hot + cold shutoff'),
    (_FX_PLUMB, '3/8" braided supply line',         2, 'each', 'Faucet connections'),
    (_FX_PLUMB, '1-1/2" P-trap assembly',           1, 'each', 'Sink drain trap'),
    (_FX_PLUMB, 'Plumber\'s putty / silicone',      1, 'tube', 'Set fixture / strainer'),
]

FIXTURE_MATERIALS: dict[str, list[tuple]] = {
    # ── KITCHEN ──────────────────────────────────────────────────────────────
    'sink_single': [
        (_FX_PLUMB, 'Kitchen sink (single bowl)',   1, 'each', ''),
        (_FX_PLUMB, 'Kitchen faucet',               1, 'each', ''),
        (_FX_PLUMB, 'Basket strainer / drain',      1, 'each', ''),
        *_SINK_SUPPLY,
    ],
    'sink_double': [
        (_FX_PLUMB, 'Kitchen sink (double bowl)',   1, 'each', ''),
        (_FX_PLUMB, 'Kitchen faucet',               1, 'each', ''),
        (_FX_PLUMB, 'Basket strainer / drain',      2, 'each', 'One per bowl'),
        (_FX_PLUMB, 'Double-bowl continuous waste kit', 1, 'each', ''),
        (_FX_PLUMB, '1/2" angle stop valve',        2, 'each', 'Hot + cold'),
        (_FX_PLUMB, '3/8" braided supply line',     2, 'each', ''),
        (_FX_PLUMB, '1-1/2" P-trap assembly',       1, 'each', ''),
        (_FX_PLUMB, 'Plumber\'s putty / silicone',  1, 'tube', ''),
    ],
    'sink_farmhouse': [
        (_FX_PLUMB, 'Farmhouse apron sink',         1, 'each', ''),
        (_FX_PLUMB, 'Kitchen faucet',               1, 'each', ''),
        (_FX_PLUMB, 'Basket strainer / drain',      1, 'each', ''),
        (_FX_CAB,   'Sink base support cleat (2x4)', 1, 'each', 'Farmhouse sink cradle'),
        *_SINK_SUPPLY,
    ],
    'fridge_std': [
        (_FX_APPL,  'Refrigerator',                 1, 'each', 'Owner-selected model'),
        (_FX_PLUMB, '1/4" ice-maker supply line',   1, 'each', '25 ft poly/copper w/ stop'),
        (_FX_ELEC,  'Dedicated 15A/20A receptacle', 1, 'each', 'Behind fridge'),
    ],
    'fridge_sbs': [
        (_FX_APPL,  'Refrigerator (side-by-side)',  1, 'each', 'Owner-selected model'),
        (_FX_PLUMB, '1/4" ice-maker supply line',   1, 'each', '25 ft poly/copper w/ stop'),
        (_FX_ELEC,  'Dedicated 15A/20A receptacle', 1, 'each', 'Behind fridge'),
    ],
    'range_4b': [
        (_FX_APPL,  'Range / stove (30")',          1, 'each', ''),
        (_FX_ELEC,  '40A 240V range circuit + receptacle', 1, 'each', 'Electric — or gas flex + shutoff'),
    ],
    'range_6b': [
        (_FX_APPL,  'Range / stove (36" 6-burner)', 1, 'each', ''),
        (_FX_ELEC,  '50A 240V range circuit + receptacle', 1, 'each', 'Electric — or gas flex + shutoff'),
    ],
    'dishwasher': [
        (_FX_APPL,  'Dishwasher',                   1, 'each', ''),
        (_FX_PLUMB, 'Dishwasher supply + drain hose kit', 1, 'each', 'w/ high loop / air gap'),
        (_FX_PLUMB, '3/8" dishwasher stop valve',   1, 'each', ''),
        (_FX_ELEC,  'Dedicated 15A dishwasher circuit', 1, 'each', ''),
    ],
    'microwave': [
        (_FX_APPL,  'Microwave (OTR / built-in)',   1, 'each', ''),
        (_FX_ELEC,  'Dedicated 20A microwave circuit', 1, 'each', ''),
        (_FX_HVAC,  'OTR microwave vent duct + wall cap', 1, 'each', 'If externally vented'),
    ],
    'oven_wall': [
        (_FX_APPL,  'Wall oven',                     1, 'each', ''),
        (_FX_ELEC,  '40A 240V oven circuit',        1, 'each', ''),
        (_FX_CAB,   'Oven cabinet support framing',  1, 'each', ''),
    ],
    'cooktop_4': [
        (_FX_APPL,  'Cooktop (4-burner)',           1, 'each', ''),
        (_FX_ELEC,  '40A 240V cooktop circuit + receptacle', 1, 'each', 'Electric — or gas flex + shutoff'),
    ],
    'hood_vent': [
        (_FX_APPL,  'Range hood / vent',            1, 'each', ''),
        (_FX_HVAC,  '6" rigid duct + roof/wall cap', 1, 'each', 'Exhaust to exterior'),
        (_FX_HVAC,  'Backdraft damper',             1, 'each', ''),
        (_FX_ELEC,  'Hood receptacle / circuit',    1, 'each', ''),
    ],
    # ── BATHROOM ─────────────────────────────────────────────────────────────
    'toilet': [
        (_FX_PLUMB, 'Toilet (bowl + tank)',         1, 'each', ''),
        (_FX_PLUMB, 'Toilet seat',                  1, 'each', ''),
        (_FX_PLUMB, 'Wax ring (w/ horn)',           1, 'each', ''),
        (_FX_PLUMB, 'Closet bolt set + caps',       1, 'set',  ''),
        (_FX_PLUMB, '3" PVC closet flange',         1, 'each', ''),
        (_FX_PLUMB, '1/2" angle stop valve',        1, 'each', ''),
        (_FX_PLUMB, '3/8" toilet supply line',      1, 'each', ''),
        (_FX_PLUMB, 'Silicone caulk (base)',        1, 'tube', ''),
    ],
    'toilet_tankless': [
        (_FX_PLUMB, 'Tankless / wall-hung toilet',  1, 'each', ''),
        (_FX_PLUMB, 'Carrier or flange kit',        1, 'each', ''),
        (_FX_PLUMB, '1/2" angle stop valve',        1, 'each', ''),
        (_FX_PLUMB, 'Supply line',                  1, 'each', ''),
        (_FX_PLUMB, 'Silicone caulk (base)',        1, 'tube', ''),
    ],
    'vanity_single': [
        (_FX_CAB,   'Vanity cabinet (single)',      1, 'each', ''),
        (_FX_CAB,   'Vanity top + backsplash',      1, 'each', ''),
        (_FX_PLUMB, 'Lavatory faucet',              1, 'each', ''),
        (_FX_PLUMB, 'Pop-up drain assembly',        1, 'each', ''),
        *_SINK_SUPPLY,
    ],
    'vanity_double': [
        (_FX_CAB,   'Vanity cabinet (double, 48"+)', 1, 'each', ''),
        (_FX_CAB,   'Vanity top + backsplash',      1, 'each', ''),
        (_FX_PLUMB, 'Lavatory faucet',              2, 'each', ''),
        (_FX_PLUMB, 'Pop-up drain assembly',        2, 'each', ''),
        (_FX_PLUMB, '1/2" angle stop valve',        4, 'each', ''),
        (_FX_PLUMB, '3/8" braided supply line',     4, 'each', ''),
        (_FX_PLUMB, '1-1/2" P-trap assembly',       2, 'each', ''),
        (_FX_PLUMB, 'Plumber\'s putty / silicone',  1, 'tube', ''),
    ],
    'bathtub': [
        (_FX_PLUMB, 'Bathtub (60")',                1, 'each', ''),
        (_FX_PLUMB, 'Tub/shower valve + trim',      1, 'each', 'Pressure-balanced'),
        (_FX_PLUMB, 'Tub spout + shower head',      1, 'each', ''),
        (_FX_PLUMB, 'Tub waste + overflow drain kit', 1, 'each', ''),
        (_FX_PLUMB, 'Tub/shower surround / backer', 1, 'each', 'Cement board + surround'),
    ],
    'bathtub_corner': [
        (_FX_PLUMB, 'Corner soaking tub',           1, 'each', ''),
        (_FX_PLUMB, 'Tub filler valve + trim',      1, 'each', ''),
        (_FX_PLUMB, 'Tub waste + overflow drain kit', 1, 'each', ''),
        (_FX_ELEC,  'GFCI + pump circuit (if jetted)', 1, 'each', ''),
    ],
    'shower_stall': [
        (_FX_PLUMB, 'Shower base / pan',            1, 'each', ''),
        (_FX_PLUMB, 'Shower valve + trim',          1, 'each', 'Pressure-balanced'),
        (_FX_PLUMB, 'Shower head + arm',            1, 'each', ''),
        (_FX_PLUMB, '2" shower drain + trap',       1, 'each', ''),
        (_FX_PLUMB, 'Cement board + waterproofing', 1, 'each', 'Walls / pan liner'),
    ],
    'shower_corner': [
        (_FX_PLUMB, 'Corner shower base / pan',     1, 'each', ''),
        (_FX_PLUMB, 'Shower valve + trim',          1, 'each', ''),
        (_FX_PLUMB, 'Shower head + arm',            1, 'each', ''),
        (_FX_PLUMB, '2" shower drain + trap',       1, 'each', ''),
        (_FX_PLUMB, 'Neo-angle glass door',         1, 'each', ''),
        (_FX_PLUMB, 'Cement board + waterproofing', 1, 'each', ''),
    ],
    'bidet': [
        (_FX_PLUMB, 'Bidet fixture',                1, 'each', ''),
        (_FX_PLUMB, 'Bidet faucet / valve',         1, 'each', ''),
        (_FX_PLUMB, '1/2" angle stop valve',        2, 'each', ''),
        (_FX_PLUMB, 'Supply line',                  2, 'each', ''),
        (_FX_PLUMB, '1-1/4" P-trap assembly',       1, 'each', ''),
    ],
    # ── STAIRS ───────────────────────────────────────────────────────────────
    'stairs_straight': [
        (_FX_STAIR, '2x12 stair stringer',          3, 'each', 'Cut 14 risers @ 7-3/4"'),
        (_FX_STAIR, 'Stair tread (bullnose)',      14, 'each', '~14 treads per story'),
        (_FX_STAIR, 'Riser board (1x8)',           14, 'each', ''),
        (_FX_STAIR, 'Handrail (12  ft)',            1, 'each', 'Graspable, 34-38" ht'),
        (_FX_STAIR, 'Handrail bracket',             3, 'each', ''),
        (_FX_STAIR, 'Baluster (4" max spacing)',   28, 'each', ''),
        (_FX_STAIR, 'Newel post',                   2, 'each', ''),
        (_FX_STAIR, '3" structural stair screws',   1, 'box',  '~1 lb box'),
        (_FX_STAIR, 'Construction adhesive',        2, 'tube', 'Glue treads to stringers'),
    ],
    'stairs_l': [
        (_FX_STAIR, '2x12 stair stringer',          6, 'each', 'Two flights at landing'),
        (_FX_STAIR, 'Stair tread (bullnose)',      14, 'each', ''),
        (_FX_STAIR, 'Riser board (1x8)',           14, 'each', ''),
        (_FX_STAIR, 'Landing framing (2x8 + ply)',  1, 'each', ''),
        (_FX_STAIR, 'Handrail (12 ft)',             2, 'each', ''),
        (_FX_STAIR, 'Baluster (4" max spacing)',   30, 'each', ''),
        (_FX_STAIR, 'Newel post',                   3, 'each', ''),
        (_FX_STAIR, '3" structural stair screws',   1, 'box',  ''),
        (_FX_STAIR, 'Construction adhesive',        3, 'tube', ''),
    ],
    'stairs_spiral': [
        (_FX_STAIR, 'Spiral staircase kit',         1, 'each', 'Prefab — verify code egress'),
        (_FX_STAIR, 'Anchor bolt / lag set',        1, 'set',  'Center column + landing'),
    ],
    # ── ELECTRICAL ───────────────────────────────────────────────────────────
    'outlet_duplex': [
        (_FX_ELEC,  'Single-gang device box',       1, 'each', ''),
        (_FX_ELEC,  '15A duplex receptacle',        1, 'each', ''),
        (_FX_ELEC,  'Receptacle cover plate',       1, 'each', ''),
        (_FX_ELEC,  'Wire connectors (wire nuts)',  3, 'each', ''),
        (_FX_ELEC,  '14/2 NM-B wire',              12, 'lf',   'Home-run allowance'),
    ],
    'outlet_gfci': [
        (_FX_ELEC,  'Single-gang device box',       1, 'each', ''),
        (_FX_ELEC,  '20A GFCI receptacle',          1, 'each', 'Wet/kitchen/bath location'),
        (_FX_ELEC,  'Weatherproof / cover plate',   1, 'each', ''),
        (_FX_ELEC,  'Wire connectors (wire nuts)',  3, 'each', ''),
        (_FX_ELEC,  '12/2 NM-B wire',              12, 'lf',   'Home-run allowance'),
    ],
    'outlet_220': [
        (_FX_ELEC,  '2-gang / 4" device box',       1, 'each', ''),
        (_FX_ELEC,  '240V receptacle (NEMA 6-50/14-50)', 1, 'each', ''),
        (_FX_ELEC,  'Cover plate',                  1, 'each', ''),
        (_FX_ELEC,  '6/3 or 8/3 NM-B wire',        15, 'lf',   'Sized per load'),
        (_FX_ELEC,  '2-pole 240V breaker',          1, 'each', ''),
    ],
    'switch_single': [
        (_FX_ELEC,  'Single-gang device box',       1, 'each', ''),
        (_FX_ELEC,  'Single-pole switch',           1, 'each', ''),
        (_FX_ELEC,  'Switch cover plate',           1, 'each', ''),
        (_FX_ELEC,  'Wire connectors (wire nuts)',  2, 'each', ''),
    ],
    'switch_3way': [
        (_FX_ELEC,  'Single-gang device box',       1, 'each', ''),
        (_FX_ELEC,  '3-way switch',                 1, 'each', 'Install in pairs'),
        (_FX_ELEC,  'Switch cover plate',           1, 'each', ''),
        (_FX_ELEC,  '14/3 NM-B traveler wire',     14, 'lf',   'Between 3-way pair'),
        (_FX_ELEC,  'Wire connectors (wire nuts)',  3, 'each', ''),
    ],
    'switch_dimmer': [
        (_FX_ELEC,  'Single-gang device box',       1, 'each', ''),
        (_FX_ELEC,  'Dimmer switch',                1, 'each', ''),
        (_FX_ELEC,  'Switch cover plate',           1, 'each', ''),
        (_FX_ELEC,  'Wire connectors (wire nuts)',  2, 'each', ''),
    ],
    'panel_electric': [
        (_FX_ELEC,  'Load center / panel (200A)',   1, 'each', 'Main breaker panel'),
        (_FX_ELEC,  'Main breaker',                 1, 'each', ''),
        (_FX_ELEC,  'Branch breaker (assorted)',   20, 'each', 'Fill allowance'),
        (_FX_ELEC,  'Grounding rod (8 ft) + clamp', 2, 'each', 'Two rods per NEC 250.53'),
        (_FX_ELEC,  '#6 bare copper ground wire',  25, 'lf',   'Grounding electrode conductor'),
        (_FX_ELEC,  'Panel ground/neutral bar kit', 1, 'each', ''),
    ],
    'light_ceiling': [
        (_FX_ELEC,  'Ceiling light fixture',        1, 'each', ''),
        (_FX_ELEC,  'Ceiling fixture box',          1, 'each', ''),
        (_FX_ELEC,  'Wire connectors (wire nuts)',  3, 'each', ''),
        (_FX_ELEC,  '14/2 NM-B wire',              10, 'lf',   ''),
    ],
    'light_recessed': [
        (_FX_ELEC,  'Recessed can + LED trim',      1, 'each', 'IC-rated / airtight'),
        (_FX_ELEC,  'Wire connectors (wire nuts)',  2, 'each', ''),
        (_FX_ELEC,  '14/2 NM-B wire',               8, 'lf',   ''),
    ],
    'ceiling_fan_elec': [
        (_FX_ELEC,  'Ceiling fan',                  1, 'each', ''),
        (_FX_ELEC,  'Fan-rated box + brace',        1, 'each', 'Listed for fan support'),
        (_FX_ELEC,  'Wire connectors (wire nuts)',  4, 'each', ''),
        (_FX_ELEC,  '14/3 NM-B wire',              12, 'lf',   'Separate fan/light switching'),
    ],
    'light_sconce': [
        (_FX_ELEC,  'Wall sconce fixture',          1, 'each', ''),
        (_FX_ELEC,  'Single-gang fixture box',      1, 'each', ''),
        (_FX_ELEC,  'Wire connectors (wire nuts)',  2, 'each', ''),
    ],
    'light_track': [
        (_FX_ELEC,  'Track lighting kit (4 ft)',    1, 'each', ''),
        (_FX_ELEC,  'Track head',                   4, 'each', ''),
        (_FX_ELEC,  'Fixture box + feed',           1, 'each', ''),
    ],
    'smoke_detector': [
        (_FX_ELEC,  'Smoke alarm (interconnected)', 1, 'each', 'Hardwired w/ battery backup'),
        (_FX_ELEC,  '14/3 NM-B interconnect wire', 14, 'lf',   'Ties alarms together'),
    ],
    'co_detector': [
        (_FX_ELEC,  'CO alarm (interconnected)',    1, 'each', 'Hardwired w/ battery backup'),
    ],
    'thermostat': [
        (_FX_HVAC,  'Programmable thermostat',      1, 'each', ''),
        (_FX_HVAC,  '18/5 thermostat wire',        30, 'lf',   'To air handler / furnace'),
    ],
    # ── HVAC ─────────────────────────────────────────────────────────────────
    'supply_register': [
        (_FX_HVAC,  'Supply register / grille',     1, 'each', ''),
        (_FX_HVAC,  'Duct boot / take-off',         1, 'each', ''),
        (_FX_HVAC,  '6" insulated flex duct',      10, 'lf',   'Branch run allowance'),
    ],
    'return_grille': [
        (_FX_HVAC,  'Return air grille',            1, 'each', ''),
        (_FX_HVAC,  'Return filter frame',          1, 'each', ''),
        (_FX_HVAC,  '8" insulated flex/return duct', 8, 'lf',  ''),
    ],
    'ceiling_diffuser': [
        (_FX_HVAC,  'Ceiling diffuser',             1, 'each', ''),
        (_FX_HVAC,  'Diffuser boot',                1, 'each', ''),
        (_FX_HVAC,  '6" insulated flex duct',      10, 'lf',   ''),
    ],
    'furnace': [
        (_FX_HVAC,  'Furnace (gas/electric)',       1, 'each', 'Size per Manual J'),
        (_FX_HVAC,  'Supply/return plenum',         1, 'each', ''),
        (_FX_HVAC,  'Flue / B-vent pipe kit',       1, 'each', 'Gas venting'),
        (_FX_HVAC,  'Gas flex connector + shutoff', 1, 'each', ''),
        (_FX_HVAC,  'Condensate line + trap',       1, 'each', 'High-efficiency'),
        (_FX_HVAC,  'Furnace filter (rack)',        1, 'each', ''),
        (_FX_ELEC,  'Furnace disconnect + circuit', 1, 'each', ''),
    ],
    'air_handler': [
        (_FX_HVAC,  'Air handler (AHU)',            1, 'each', ''),
        (_FX_HVAC,  'Supply/return plenum',         1, 'each', ''),
        (_FX_HVAC,  'Condensate pump + line',       1, 'each', ''),
        (_FX_ELEC,  'AHU disconnect + circuit',     1, 'each', ''),
    ],
    'ac_condenser': [
        (_FX_HVAC,  'AC condenser (outdoor unit)',  1, 'each', 'Size per Manual J'),
        (_FX_HVAC,  'Refrigerant line set',         1, 'each', 'Sized to tonnage'),
        (_FX_HVAC,  'Condenser pad',                1, 'each', 'Composite / concrete'),
        (_FX_ELEC,  'AC disconnect + whip',         1, 'each', ''),
        (_FX_ELEC,  '240V condenser circuit',       1, 'each', ''),
    ],
    'heat_pump': [
        (_FX_HVAC,  'Heat pump (outdoor unit)',     1, 'each', ''),
        (_FX_HVAC,  'Refrigerant line set',         1, 'each', ''),
        (_FX_HVAC,  'Equipment pad',                1, 'each', ''),
        (_FX_ELEC,  'Disconnect + whip',            1, 'each', ''),
        (_FX_ELEC,  '240V heat pump circuit',       1, 'each', ''),
    ],
    'hrv_erv': [
        (_FX_HVAC,  'HRV / ERV unit',               1, 'each', 'Balanced ventilation'),
        (_FX_HVAC,  'Insulated duct + fittings',    1, 'set',  ''),
        (_FX_HVAC,  'HRV/ERV wall control',         1, 'each', ''),
    ],
    'baseboard_heater': [
        (_FX_HVAC,  'Electric baseboard heater',    1, 'each', ''),
        (_FX_ELEC,  '240V baseboard circuit',       1, 'each', ''),
        (_FX_ELEC,  'Line-voltage thermostat',      1, 'each', ''),
    ],
    'exhaust_fan_hvac': [
        (_FX_HVAC,  'Bath exhaust fan',             1, 'each', 'Vent to exterior'),
        (_FX_HVAC,  '4" duct + roof/wall cap',      1, 'each', ''),
        (_FX_HVAC,  'Backdraft damper',             1, 'each', ''),
        (_FX_ELEC,  'Fan circuit + switch/timer',   1, 'each', ''),
    ],
    # ── PLUMBING EQUIPMENT ───────────────────────────────────────────────────
    'water_heater_tank': [
        (_FX_PLUMB, 'Water heater (40-50 gal tank)', 1, 'each', ''),
        (_FX_PLUMB, 'T&P relief valve',             1, 'each', 'Temperature/pressure'),
        (_FX_PLUMB, 'T&P discharge pipe (3/4" CPVC)', 1, 'each', 'To within 6" of floor'),
        (_FX_PLUMB, 'Water heater drain pan',       1, 'each', ''),
        (_FX_PLUMB, '3/4" flex water connector',    2, 'each', 'Hot + cold'),
        (_FX_PLUMB, '3/4" ball valve (cold inlet)', 1, 'each', ''),
        (_FX_PLUMB, 'Thermal expansion tank',       1, 'each', 'Closed system'),
    ],
    'water_heater_tl': [
        (_FX_PLUMB, 'Tankless water heater',        1, 'each', ''),
        (_FX_PLUMB, 'Isolation / service valve kit', 1, 'each', 'Flush valves'),
        (_FX_PLUMB, 'Stainless vent kit',           1, 'each', 'Gas unit'),
        (_FX_PLUMB, 'Gas flex connector + shutoff', 1, 'each', 'Gas unit'),
        (_FX_ELEC,  'Dedicated circuit',            1, 'each', 'Electric unit / controls'),
    ],
    'cleanout': [
        (_FX_PLUMB, 'Cleanout fitting + plug',      1, 'each', ''),
        (_FX_PLUMB, 'Cleanout access cover',        1, 'each', ''),
    ],
    'floor_drain': [
        (_FX_PLUMB, 'Floor drain + strainer',       1, 'each', ''),
        (_FX_PLUMB, 'Trap primer',                  1, 'each', 'Keeps trap seal'),
    ],
    'valve_ball':  [(_FX_PLUMB, 'Ball valve',  1, 'each', 'Full-port shutoff')],
    'valve_gate':  [(_FX_PLUMB, 'Gate valve',  1, 'each', '')],
    'valve_check': [(_FX_PLUMB, 'Check valve', 1, 'each', 'Backflow prevention')],
    'hose_bib': [
        (_FX_PLUMB, 'Frost-free hose bib / sillcock', 1, 'each', ''),
        (_FX_PLUMB, 'Vacuum breaker',               1, 'each', 'Anti-siphon'),
    ],
    'water_meter': [
        (_FX_PLUMB, 'Water meter + setter',         1, 'each', 'Usually utility-supplied'),
        (_FX_PLUMB, 'Main shutoff valve',           1, 'each', ''),
    ],
    'sump_pump': [
        (_FX_PLUMB, 'Sump pump',                    1, 'each', ''),
        (_FX_PLUMB, 'Sump basin + lid',             1, 'each', ''),
        (_FX_PLUMB, 'Check valve (discharge)',      1, 'each', ''),
        (_FX_PLUMB, '1-1/2" discharge pipe',       10, 'lf',   ''),
        (_FX_ELEC,  'Dedicated GFCI circuit',       1, 'each', ''),
    ],
    'p_trap': [(_FX_PLUMB, 'P-trap assembly', 1, 'each', '')],
    # ── INSULATION (placed sections — informational) ─────────────────────────
    'insul_batt_24':  [(_FX_INSUL, 'R-13 batt (2x4 bay, placed)', 1, 'section', '24" wide stud bay')],
    'insul_batt_26':  [(_FX_INSUL, 'R-19/R-21 batt (2x6 bay, placed)', 1, 'section', '24" wide stud bay')],
    'insul_rigid_2':  [(_FX_INSUL, '2" rigid foam board (placed)', 1, 'section', 'R-10 continuous')],
    'insul_rigid_4':  [(_FX_INSUL, '4" rigid foam board (placed)', 1, 'section', 'R-20 continuous')],
    'insul_spray':    [(_FX_INSUL, 'Spray foam zone (placed)', 1, 'section', 'By contractor set')],
    'insul_blown':    [(_FX_INSUL, 'Blown-in zone (placed)', 1, 'section', 'Attic / cavity')],
    # ── STRUCTURAL ───────────────────────────────────────────────────────────
    'fireplace': [
        (_FX_MASON, 'Fireplace / firebox unit',     1, 'each', 'Prefab zero-clearance or masonry'),
        (_FX_MASON, 'Chimney / flue pipe kit',      1, 'each', 'Class-A or masonry flue'),
        (_FX_MASON, 'Hearth + surround materials',  1, 'each', 'Noncombustible'),
        (_FX_MASON, 'Mantel',                       1, 'each', ''),
        (_FX_MASON, 'Framing / chase lumber',       1, 'set',  '2x4 chase framing'),
    ],
    'fireplace_corner': [
        (_FX_MASON, 'Corner fireplace / firebox',   1, 'each', ''),
        (_FX_MASON, 'Chimney / flue pipe kit',      1, 'each', ''),
        (_FX_MASON, 'Hearth + surround materials',  1, 'each', ''),
        (_FX_MASON, 'Framing / chase lumber',       1, 'set',  ''),
    ],
    'column_steel': [
        (_FX_STEEL, 'Steel column (lally / W-shape)', 1, 'each', ''),
        (_FX_STEEL, 'Steel base plate',             1, 'each', ''),
        (_FX_STEEL, 'Steel cap plate',              1, 'each', ''),
        (_FX_STEEL, 'Anchor bolt set',              1, 'set',  '4 bolts / column'),
    ],
    'column_wood': [
        (_FX_STEEL, 'Wood post / column (6x6)',     1, 'each', ''),
        (_FX_STEEL, 'Simpson post base',            1, 'each', ''),
        (_FX_STEEL, 'Simpson post cap',             1, 'each', ''),
        (_FX_STEEL, 'Structural connector screws',  1, 'set',  ''),
    ],
    'beam_steel': [
        (_FX_STEEL, 'Steel beam (W-shape)',         1, 'each', 'Size per engineer'),
        (_FX_STEEL, 'Bearing plate',                2, 'each', 'Each end'),
        (_FX_STEEL, 'Anchor / connection bolts',    1, 'set',  ''),
    ],
}

# Furniture / decor fixtures — FF&E, owner supplied.  Listed 1 each so nothing
# is silently dropped, but flagged as not part of the construction BOM.
_FURNITURE_KEYS = {
    'bed_twin': 'Bed (Twin)', 'bed_full': 'Bed (Full)', 'bed_queen': 'Bed (Queen)',
    'bed_king': 'Bed (King)', 'nightstand': 'Nightstand', 'dresser': 'Dresser',
    'wardrobe': 'Wardrobe', 'sofa_2seat': 'Sofa (2-seat)', 'sofa_3seat': 'Sofa (3-seat)',
    'armchair': 'Armchair', 'coffee_table': 'Coffee table',
    'coffee_table_rnd': 'Coffee table (round)', 'tv_unit': 'TV / media unit',
    'dining_table_4': 'Dining table (4)', 'dining_table_6': 'Dining table (6)',
    'dining_chair': 'Dining chair', 'bookcase': 'Bookcase',
}
for _k, _lbl in _FURNITURE_KEYS.items():
    FIXTURE_MATERIALS[_k] = [(_FX_FURN, _lbl, 1, 'each', 'Owner-supplied furnishing')]

# Floor-plan / bedroom-layout templates — reference footprints only.  Their
# area is taken off via room/section geometry, so they add no direct materials.
_LAYOUT_KEYS = {
    'fp_bed_twin', 'fp_bed_standard', 'fp_bed_large', 'fp_bed_master',
    'fp_bed_master_en', 'fp_bed_kids', 'fp_home_2br_800', 'fp_home_2br_1000',
    'fp_home_3br_1200', 'fp_home_3br_1400', 'fp_home_4br_1800', 'fp_home_4br_2000',
}
for _k in _LAYOUT_KEYS:
    FIXTURE_MATERIALS[_k] = [
        (_FX_LAYOUT, 'Layout template placed', 1, 'ref',
         'Draw rooms/walls over it to take off framing & finishes')
    ]


# ── Main estimator ────────────────────────────────────────────────────────────


def collar_tie_oc_in(rafter_spacing_in) -> float:
    """Largest multiple of the rafter spacing that is at most 48 in."""
    r = float(rafter_spacing_in or 24.0)
    if r <= 0:
        r = 24.0
    return max(r, math.floor(48.0 / r) * r)


def collar_tie_count_and_oc(eave_ft, rafter_spacing_in) -> tuple[int, float]:
    """Interior collar-tie count along a gable ridge, and the o.c. used."""
    r = float(rafter_spacing_in or 24.0)
    if r <= 0:
        r = 24.0
    oc = collar_tie_oc_in(r)
    n_rafters = _tr_station_count(float(eave_ft) * 12.0, r)  # B3: ceil(L/s)+1 (2024 IRC R802.4)
    step = max(1, int(round(oc / r)))
    n = len([i for i in range(1, n_rafters - 1) if i % step == 0])
    return n, oc


class MaterialEstimator:
    """
    Reads serialised canvas item dicts (same format as to_dict()) and
    an EstimatorSettings instance, returns a MaterialReport.
    """

    CAT_SUB    = 'Substructure'
    CAT_DECK   = 'Decking / Subfloor'
    CAT_WALL   = 'Wall / Rail Framing'
    CAT_CONC   = 'Concrete & Footings'
    CAT_HW     = 'Structural Hardware'
    CAT_ROOF   = 'Roof Framing'
    CAT_FIN    = 'Finish & Paint'
    CAT_ELEC   = 'Electrical (Rough)'
    CAT_DW     = 'Drywall & Finishing'
    CAT_INSUL  = 'Insulation'
    CAT_FLOOR  = 'Flooring'
    CAT_DWIN   = 'Doors & Windows'
    CAT_EXT    = 'Exterior Finish'
    CAT_ROOFING = 'Roofing Materials'
    CAT_TRIM   = 'Interior Trim'
    CAT_PLUMB  = 'Plumbing (Rough)'
    CAT_HVAC   = 'HVAC (Rough)'
    CAT_DECKS  = 'Deck'
    CAT_ALLOW  = 'Allowances'

    @staticmethod
    def _sections_from_drawn(rooms, joistfills, walls, posts, scene_items) -> list[dict]:
        """Footprints in the selection. Dimension rows are not consulted."""

        def one(w_in, h_in, label, idx):
            w_ft = float(w_in or 0) / 12.0
            h_ft = float(h_in or 0) / 12.0
            if w_ft <= 0.05 or h_ft <= 0.05:
                return None
            return {
                'label': label or f'Selection {idx + 1}',
                'width_ft': w_ft,
                'length_ft': h_ft,
            }

        sections = []
        for i, room in enumerate(rooms):
            sec = one(room.get('w', 0), room.get('h', 0),
                      str(room.get('label') or ''), i)
            if sec:
                sections.append(sec)
        if sections:
            return sections
        for i, jf in enumerate(joistfills):
            sec = one(jf.get('w', 0), jf.get('h', 0),
                      str(jf.get('label') or ''), i)
            if sec:
                sections.append(sec)
        if sections:
            return sections
        for i, shape in enumerate(
                d for d in scene_items if d.get('type') == 'shape'):
            sec = one(shape.get('w', 0), shape.get('h', 0), '', i)
            if sec:
                sections.append(sec)
        if sections:
            return sections

        def span(items, keys_x, keys_y):
            xs, ys = [], []
            for item in items:
                xs.extend(float(item.get(k, 0) or 0) for k in keys_x)
                ys.extend(float(item.get(k, 0) or 0) for k in keys_y)
            if not xs or not ys:
                return None
            return one(max(xs) - min(xs), max(ys) - min(ys), 'Selection', 0)

        boxed = span(walls, ('x1', 'x2'), ('y1', 'y2'))
        if boxed:
            return [boxed]
        if len(posts) >= 2:
            boxed = span(posts, ('x',), ('y',))
            if boxed:
                return [boxed]
        return []

    @staticmethod
    def _anchor_bolt_count(w_ft: float, l_ft: float, max_piece_ft: float = 16.0) -> int:
        """Sill bolts on a rectangle (GC-A20): each wall line is bought as
        sill pieces no longer than the longest stock, and every piece gets
        its own end bolts (2024 IRC R403.1.6; takeoff_rules.anchor_bolts_for_run)."""
        from takeoff_rules import anchor_bolts_for_run
        if w_ft <= 0 or l_ft <= 0:
            return 0
        return (anchor_bolts_for_run(w_ft, max_piece_ft) * 2
                + anchor_bolts_for_run(l_ft, max_piece_ft) * 2)

    def _slab_door_split_bolts(self, rooms, settings, default: int) -> int:
        """On a slab the bottom plate is the sill and stops at each exterior
        door, so the door splits that wall line into two plate pieces, each
        with its own end bolts (GC P1-S6, 2024 IRC R403.1.6). No door on the
        outline: the count is unchanged."""
        doors = list(getattr(self, '_scene_doors', None) or [])
        if not doors or not rooms:
            return default
        from takeoff_rules import anchor_bolts_for_run
        _a, _p, edges = self._rect_union(rooms)
        top = max(settings.stock_lengths_ft or [16])
        spans_on: dict = {}
        hit = False
        for k, ((ax, ay), (bx, by)) in enumerate(edges):
            horiz = abs(ay - by) < 0.5
            lo, hi = (min(ax, bx), max(ax, bx)) if horiz else (min(ay, by), max(ay, by))
            for d in doors:
                try:
                    x, y = float(d.get('x', 0)), float(d.get('y', 0))
                    wd = float(d.get('width', 0) or 0)
                    rot = float(d.get('rotation', 0) or 0) % 360
                except (TypeError, ValueError):
                    continue
                if wd <= 0:
                    continue
                along_x = rot in (0.0, 180.0)
                if along_x != horiz:
                    continue
                if horiz and abs(y - ay) > 6.0 or (not horiz) and abs(x - ax) > 6.0:
                    continue
                p = x if horiz else y
                s0, s1 = ((p, p + wd) if rot in (0.0, 90.0) else (p - wd, p))
                if s1 <= lo + 1e-6 or s0 >= hi - 1e-6:
                    continue
                spans_on.setdefault(k, []).append((max(lo, s0), min(hi, s1)))
                hit = True
        if not hit:
            return default
        total = 0
        for k, ((ax, ay), (bx, by)) in enumerate(edges):
            horiz = abs(ay - by) < 0.5
            lo, hi = (min(ax, bx), max(ax, bx)) if horiz else (min(ay, by), max(ay, by))
            cur = lo
            for s0, s1 in sorted(spans_on.get(k, [])):
                if s0 - cur > 1e-6:
                    total += anchor_bolts_for_run((s0 - cur) / 12.0, top)
                cur = max(cur, s1)
            if hi - cur > 1e-6:
                total += anchor_bolts_for_run((hi - cur) / 12.0, top)
        return total

    def run(self, scene_items: list[dict],
            settings: EstimatorSettings) -> MaterialReport:
        # Deck feature (GC deck ruling): Deck / Porch / Patio Kind rooms are not house rooms.
        # The house takeoff never sees them (no subfloor, footings, drywall, siding, and no
        # legacy label-based deck lines for a room labelled "deck"); their lines come from
        # takeoff_rules.add_estimator_lines. Files without a saved Kind pass through untouched.
        import takeoff_rules as _dk
        report = self._run(_dk.house_items(scene_items), settings)
        # Deck feature: rooms with a saved Kind Deck / Porch / Patio get their
        # lines from deck_design (the same framing the 3D view draws).
        try:
            import takeoff_rules as _dd
            if _dd.has_kind_deck(scene_items):
                _dd.add_estimator_lines(self, report, scene_items, settings)
        except Exception:
            import logging
            logging.getLogger(__name__).exception('deck kind lines failed')
        # B4g: a roof plane under 4:12 (shingles) or 3:12 (lapped metal).
        if not bool(getattr(settings, 'drawn_only', False)):
            try:
                for w in self.low_slope_warnings(scene_items, settings):
                    if w not in report.warnings:
                        report.warnings.append(w)
            except Exception:       # a warning must never break the takeoff
                import logging
                logging.getLogger(__name__).exception('low-slope warnings failed')
        # B3 GC 14:53: 24 in frost floor; confirm-local warning until a
        # frost depth is set. A saved value under 24 but > 0 is used as 24
        # with a raise note. settings.frost_depth_set comes from the project
        # file (frost_depth_in saved); missing = not set. B3 GC 14:27: the
        # saved value must be a number > 0 and <= 120 in.
        import takeoff_rules as _tr
        job_frost = getattr(settings, 'frost_depth_in', None)
        job_set = (bool(getattr(settings, 'frost_depth_set', False))
                   and _tr.frost_depth_is_set(job_frost))
        w = _tr.frost_confirm_job_warning(
            [ln.description for ln in report.lines], job_set)
        if w and w not in report.warnings:
            report.warnings.append(w)
        if job_set:
            raised = _tr.frost_raised_note(job_frost)
            if raised and raised not in report.warnings:
                report.warnings.append(raised)
        return report

    def _run(self, scene_items: list[dict],
             settings: EstimatorSettings) -> MaterialReport:
        from door_styles import with_door_context
        # UX1-fix: unstyled doors infer overhead from their host wall and the building type.
        scene_items = with_door_context(list(scene_items or []),
                                        getattr(settings, 'building_type', None))
        report  = MaterialReport()
        report.list_style = ('pole_barn' if settings.building_type == 'pole_barn'
                             else 'house')
        report.building_type = str(settings.building_type or '')
        # First-floor crawl girder posts, footed in _calc_concrete (CQ r9).
        self._girder_footing_posts = 0
        self._crawl_pad = None
        self._crawl_posts = None
        self._ceiling_beam_posts = 0
        self._crawl_pads_ok = False
        self._crawl_lines = []
        self._ceiling_beam_post_pts = []
        self._upper_girder_posts = 0
        self._house_cant_plies = 0      # GC-A31: widest house cantilever
        # Typed / drawn decks as sized for the takeoff, read by Code Check.
        self.deck_plans = []
        self._knee_eave_bands = []
        # Freestanding deck posts under the beam lines only (qb-gc3 fix 9);
        # set by _calc_substructure, read by _count_posts.
        self._deck_beam_post_total = None
        self._gable_sqft = 0.0          # OWNER5: set below for enclosed types
        # Scene order never changes the report (Wren r7): same dicts, fixed order.
        scene_items = sorted(scene_items or [], key=_scene_key)
        self._scene_doors = [d for d in scene_items if isinstance(d, dict)
                             and d.get('type') == 'door']
        self._scene_windows = [d for d in scene_items if isinstance(d, dict)
                               and d.get('type') == 'window']
        self._piece_eave_runs = []
        self._run_items = scene_items
        sched   = LumberSchedule(settings.stock_lengths_ft)
        btype   = settings.building_type
        is_deck = btype == 'deck'
        is_slab = settings.foundation_type == 'slab'

        # Per-trade switches.  Deck type drops interior/finish trades so they
        # cannot leak into a deck estimate even if a checkbox is still on.
        want_sub     = settings.include_substructure and not is_slab
        want_decking = settings.include_decking and not is_slab
        want_walls   = settings.include_walls
        want_conc    = settings.include_concrete
        want_hw      = settings.include_hardware
        want_roof    = settings.include_roof
        want_fin     = settings.include_finish
        want_elec    = settings.include_electrical and not is_deck
        want_dw      = settings.include_drywall and not is_deck
        want_insul   = settings.include_insulation and not is_deck
        want_floor   = settings.include_flooring and not is_deck
        want_dwin    = settings.include_doors_windows
        want_siding  = settings.include_siding and not is_deck
        want_roofing = settings.include_roofing
        want_trim    = settings.include_trim and not is_deck
        want_plumb   = settings.include_plumbing and not is_deck
        want_hvac    = settings.include_hvac and not is_deck

        # Partition items by type
        joistfills   = [d for d in scene_items if d.get('type') == 'joist_fill']
        posts_placed = [d for d in scene_items if d.get('type') == 'post']
        walls        = [d for d in scene_items if d.get('type') == 'wall']
        # A wall drawn twice is one wall for every trade (GC item 3 / N2):
        # plates, sheathing, drywall, insulation, paint, siding and studs.
        walls, dup_msgs = self._dedupe_walls(walls)
        for msg in dup_msgs:
            if msg not in report.warnings:
                report.warnings.append(msg)
        doors        = [d for d in scene_items if d.get('type') == 'door']
        windows      = [d for d in scene_items if d.get('type') == 'window']
        rooms        = [d for d in scene_items if d.get('type') == 'room']
        fixtures     = [d for d in scene_items if d.get('type') == 'fixture']
        # Cased openings are framed and trimmed but are not doors: never in
        # the door schedule, lockset count or door totals.
        cased        = [d for d in scene_items
                        if d.get('type') == CASED_OPENING_KEYS['type']]

        # OWNER5 (GC-17 P0-D1/P0-D2): a Deck project with the host house drawn
        # is an attached deck (deck only). Straight stairs and guard symbols
        # drawn at a deck the takeoff frames are that deck's stair and guard.
        self._deck_fx = {}
        self._deck_fx_rooms = []
        attached = None
        if not getattr(settings, 'drawn_only', False):
            if btype == 'deck':
                attached = self._attached_deck_plan(rooms, walls, settings)
            if btype == 'building' or attached:
                self._deck_fx_rooms = self._deck_rooms_of(rooms)
                fixtures = self._split_deck_fixtures(self._deck_fx_rooms, fixtures)

        # Fixtures are real materials for EVERY structure type — take them off
        # first so a drawn toilet, outlet, furnace, etc. is never dropped.
        if settings.include_fixtures and fixtures:
            self._calc_fixtures(report, fixtures, settings)

        # Selection only prices the selected footprint. The dimension rows
        # stay on the panel and are not the building.
        drawn_only = bool(getattr(settings, 'drawn_only', False))
        if drawn_only:
            sections = self._sections_from_drawn(
                rooms, joistfills, walls, posts_placed, scene_items)
        else:
            sections = settings.building_sections or [
                {'label': 'Main', 'width_ft': settings.building_width_ft,
                 'length_ft': settings.building_length_ft}
            ]

        # A selected door or post on a gazebo, barn, or porch is not the
        # whole structure. Those types otherwise read the dimension rows.
        if drawn_only and not sections and btype in (
                'pole_barn', 'pergola', 'carport', 'gazebo', 'porch', 'lean_to'):
            return report

        # ── Pole barn: separate calculation path (still honors trade flags) ──
        if btype == 'pole_barn':
            # Rooms drawn inside one barn (open bay, shop, office, bath) are
            # one shell, counted once from its outline (Wren int-r8 D5).
            sections = self._pb_outline_sections(sections, rooms)
            self._calc_pole_barn(report, sched, sections, settings,
                                 doors, windows, walls, rooms=rooms)
            return report

        # ── Open-air / accessory structures: dedicated calculation paths ─────
        if btype == 'pergola':
            self._calc_pergola(report, sched, sections, settings)
            return report
        if btype == 'carport':
            self._calc_carport(report, sched, sections, settings)
            return report
        if btype == 'gazebo':
            self._calc_gazebo(report, sched, sections, settings)
            return report
        if btype in ('porch', 'lean_to'):
            self._calc_porch(report, sched, sections, settings, roofed=True)
            return report
        if btype == 'shed':
            # A shed is a small building — fall through the building path but
            # with shed-appropriate defaults already applied by the caller.
            pass
        if attached:
            self._calc_attached_deck(report, sched, attached, joistfills,
                                     posts_placed, settings)
            return report

        # A house reads its rooms by name: a garage is enclosed but not
        # conditioned, a porch or deck is an open accessory. Other project
        # types are one structure, so every room counts.
        classify = btype == 'building'
        n_stories = self._stories_count(settings)

        # Synthesize missing geometry only for trades that need it.
        # A selection-only run counts what is selected and stops there.
        if not drawn_only and not rooms:
            if walls:
                rooms.extend(self._rooms_from_walls_and_sections(
                    walls, sections, classify, n_stories, report.warnings))
            if not rooms:
                rooms.extend(self._rooms_from_sections(sections, classify, n_stories))

        model = self._building_model(rooms, walls, classify, n_stories)
        ground_cond = model['ground_cond']
        foot_rooms  = model['foot_rooms']
        finish_rooms = model['finish_rooms']
        upper_set   = model['upper_set']

        walls_layered = False
        walls_derived = False
        floating: list = []      # exterior walls off every room edge (siding)
        need_walls = (want_walls or want_siding or want_dw or want_insul
                      or want_fin or want_elec or want_roof)
        enclosed_type = btype in ('building', 'garage', 'shed')
        if not drawn_only and not walls and need_walls:
            if enclosed_type:
                walls.extend(self._walls_from_rooms(model))
            else:
                walls.extend(self._walls_for_model(model))
            walls_layered = True
        elif (not drawn_only and walls and need_walls and enclosed_type
              and any(not r.get('_synth') for r in rooms)):
            # Drawing path: the rooms give the whole shell and the shared
            # partitions; drawn wall stubs alone are partial geometry.
            partial_thick: set = set()
            merged = self._walls_with_rooms(
                walls, model, self._wall_height_in({}, settings), partial_thick,
                settings.stud_size)
            if merged is not None:
                floating = self._floating_exterior_walls(walls, model)
                if partial_thick:
                    msg = (f'{len(partial_thick)} wall(s) with a thickness '
                           f'cover only part of a room edge and are framed at '
                           f'that thickness for their own length only; the '
                           f'rest of that edge uses the Walls setting. '
                           f'Confirm by hand.')
                    if msg not in report.warnings:
                        report.warnings.append(msg)
                dropped = self._unframed_thick_walls(walls, merged,
                                                     settings.stud_size)
                if dropped:
                    msg = (f'{dropped} wall(s) with a thickness sit outside '
                           f'the framed outline and were not framed at that '
                           f'thickness. Confirm by hand.')
                    if msg not in report.warnings:
                        report.warnings.append(msg)
                walls = merged
                walls_derived = True
        walls, _fl = self._stamp_wall_material(walls, settings, floating)
        if _fl is not None:
            floating = _fl
        # Openings off every wall (drawn or from the rooms), or overlapping
        # on one wall: warned and not framed (CQ r10, GC item 11). They stay
        # in the drawing. Framing (kings, jacks, header, cripples) is skipped;
        # the unit, hardware and casing are still listed (qb-r13).
        had_doors, had_windows = bool(doors), bool(windows)
        unframed: set = set()
        if walls and not drawn_only:
            for msg in self._opening_warnings(doors + windows, walls,
                                              skip=unframed):
                if msg not in report.warnings:
                    report.warnings.append(msg)
        # Floor framing: drawn joist fills under the house stay; a joist fill
        # inside a porch or deck is that deck's framing, not house subfloor.
        # A conditioned 1st-floor room with no joist fill under it gets one.
        deck_jf: list[dict] = []
        if not drawn_only and (
                want_sub or want_decking or (want_hw and not is_slab)):
            if classify:
                open_rooms = model['open_rooms']
                deck_jf = [jf for jf in joistfills
                           if self._center_inside(jf, open_rooms)]
                deck_ids = {id(jf) for jf in deck_jf}
                house_jf = [jf for jf in joistfills if id(jf) not in deck_ids]
                # Rooms with no drawn joist fill share ONE floor when they
                # fill their bounding rectangle (owner, Nov 29: joists span
                # the shortest width of the structure and the cantilever runs
                # the other way, one beam down the middle). A footprint that
                # is not a filled rectangle keeps one floor per room.
                bare = [r for r in ground_cond
                        if not any(self._rects_overlap(r, jf)
                                   for jf in house_jf)]
                for reg in self._regions_for_rooms(bare):
                    # OWNER6: '_auto' marks a floor the app laid out from the
                    # rooms (not a drawn joist fill); only those join into
                    # whole-house girder lines. Drawn fills stay as drawn.
                    house_jf.append(dict(reg, type='joist_fill',
                                         direction='h', _auto=True))
                joistfills = house_jf + deck_jf
            elif not joistfills:
                y_offset = 0.0
                for sec in sections:
                    w_in = sec['width_ft']  * 12
                    l_in = sec['length_ft'] * 12
                    joistfills.append({
                        'type': 'joist_fill', 'x': 0, 'y': y_offset,
                        'w': w_in, 'h': l_in,
                        'spacing': 16, 'direction': 'h',
                    })
                    y_offset += l_in
        deck_ids = {id(jf) for jf in deck_jf}
        house_jf = [jf for jf in joistfills if id(jf) not in deck_ids]
        # Phantom openings only when the door/window trade is on (so they
        # cannot inflate stud counts when that trade is isolated off).
        if not drawn_only and not had_doors and want_dwin:
            if settings.door_specs:
                doors = [self._unplaced_opening('door', s)
                         for s in settings.door_specs
                         for _ in range(int(s.get('qty', 1)))]
            else:
                doors = [self._unplaced_opening('door', {})
                         for _ in range(settings.door_count)]
        if not drawn_only and not had_windows and want_dwin:
            if settings.window_specs:
                windows = [self._unplaced_opening('window', s)
                           for s in settings.window_specs
                           for _ in range(int(s.get('qty', 1)))]
            else:
                windows = [self._unplaced_opening('window', {})
                           for _ in range(settings.window_count)]

        # Framing skips unframed openings; units use the full lists (qb-r13).
        # Bound here so schedule-synthesized openings are included.
        framed_doors = [d for d in doors if id(d) not in unframed]
        framed_windows = [d for d in windows if id(d) not in unframed]

        # Per-floor take-off.
        # Per-floor take-off. When the upper floor is drawn (rooms or walls
        # tagged with a story) the drawing already holds every floor, so
        # nothing is copied. Only an undrawn upper floor repeats the 1st
        # floor's walls and openings. Foundation and roof are counted once.
        if model['explicit_upper'] or walls_layered:
            walls_m, doors_m, windows_m = walls, doors, windows
            framed_doors_m, framed_windows_m = framed_doors, framed_windows
            cased_m = cased
        else:
            walls_m   = walls   * n_stories
            doors_m   = doors   * n_stories
            windows_m = windows * n_stories
            framed_doors_m   = framed_doors   * n_stories
            framed_windows_m = framed_windows * n_stories
            cased_m   = cased   * n_stories
        if walls_derived:
            walls_m = walls   # already one set of walls per floor

        # Drawn posts at a deck drawn with the house are that deck's posts
        # (its own line and footings), not the house's (CQ r9, Wren house).
        house_posts = posts_placed
        deck_posts: dict = {}
        # A typed or drawn deck is counted on a slab too (GC B4g ruling): the
        # slab turns off the house floor, not the deck (deck_has_band).
        deck_sub = settings.include_substructure
        deck_boards = settings.include_decking
        if classify and not drawn_only and deck_sub:
            for room in model['open_rooms']:
                if not (_tr_label_is_deck(room.get('label', ''))
                        or self._has_word(room.get('label', ''), ('balcony',))):
                    continue
                mine = [p for p in house_posts if self._post_at_room(p, room)]
                if mine:
                    deck_posts[id(room)] = mine
                    house_posts = [p for p in house_posts
                                   if not any(p is m for m in mine)]
        self._floor_int_walls = [w for w in walls
                                 if str(w.get('wall_type') or '') == 'interior']
        self._pad_walls = [w for w in walls if self._wall_story(w) <= 1]
        self._pad_roofs = [d for d in scene_items if d.get('type') == 'roof']
        if want_sub:
            # A house floor is the house joists only; a deck is its own
            # section below (ledger, joists, beam, posts, footings, guard).
            self._calc_substructure(report, sched,
                                    house_jf if classify else joistfills,
                                    house_posts, settings)
        if want_decking:
            self._calc_decking(report, sched, house_jf, settings)
            if not classify:
                for room in model['open_rooms']:
                    mine = [jf for jf in deck_jf if self._center_inside(jf, [room])]
                    deck_jf = [jf for jf in deck_jf if not any(jf is m for m in mine)]
                    if mine:
                        label = str(room.get('label') or 'Deck').strip()
                        self._calc_decking(
                            report, sched, mine,
                            replace(settings, decking_type='deck_board'),
                            prefix=f'{label}: ')
        if classify and not drawn_only and (deck_sub or deck_boards):
            for room in model['open_rooms']:
                if not self._is_deck_like(room):
                    continue
                mine = [jf for jf in deck_jf if self._center_inside(jf, [room])]
                self._calc_house_deck(
                    report, sched, room, mine,
                    model['ground_enc'] if self.deck_has_band(settings) else [],
                    settings, framing=deck_sub, boards=deck_boards,
                    drawn_posts=deck_posts.get(id(room), []))
        # Upper floors get their own joists, rim, and Advantech even on a slab.
        # The first floor stays empty when the foundation is a slab. Each
        # upper floor is the rooms drawn on it, else the 1st-floor house.
        enclosed = btype in ('building', 'garage', 'shed')
        if enclosed and upper_set and (
                settings.include_substructure or settings.include_decking):
            system = self._floor_system_key(settings) or '2x10'
            for story in upper_set:
                src_rooms = model['upper_rooms'].get(story) or ground_cond
                regions = self._regions_for_rooms(src_rooms)
                if not regions:
                    regions = self._floor_regions(joistfills, rooms, settings)
                prefix = self._floor_prefix(story)
                if settings.include_substructure and regions:
                    self._emit_floor_package(
                        report, sched, regions, settings, system=system,
                        prefix=prefix, force_cant=True, with_posts=False)
                if settings.include_decking and regions:
                    self._calc_decking(
                        report, sched, regions, settings,
                        prefix=prefix, force_advantech=True)
            self._add_upper_girder_posts(report, sched, settings)
        # OWNER5: gable-end triangles of the drawn gable roof pieces (wall
        # sheathing, siding, housewrap; studs under a stick roof).
        self._gable_sqft, _gable_ends = (
            self._gable_end_area(scene_items, foot_rooms, settings)
            if enclosed and not drawn_only else (0.0, 0))
        self._knee_eave_bands = (
            self._raised_eave_bands(scene_items, settings) if enclosed else [])
        if want_walls:
            band_sf = 0.0
            if enclosed and not drawn_only:
                band_sf = float(self._shell_outline(model, settings)[2])
            # Roof footprints for the exterior header table (R602.7(1)):
            # drawn rooms only. Walls with no rooms use their own outline.
            self._rw_boxes = []
            self._rw_roofs = [d for d in scene_items
                              if d.get('type') == 'roof']
            if any(not r.get('_synth') for r in foot_rooms):
                _ms = self._roof_masses(foot_rooms, classify)
                if not _ms:
                    _bx = [self._box(r) for r in foot_rooms]
                    _ms = [{'x': min(b[0] for b in _bx), 'y': min(b[1] for b in _bx),
                            'w': max(b[2] for b in _bx) - min(b[0] for b in _bx),
                            'h': max(b[3] for b in _bx) - min(b[1] for b in _bx)}]
                self._rw_boxes = [(m['x'], m['y'], m['x'] + m['w'], m['y'] + m['h'])
                                  for m in _ms]
            self._calc_walls(report, sched, walls_m, framed_doors_m, framed_windows_m,
                             settings, band_sqft=band_sf, cased=cased_m)
            self._tall_wall_checks(report, sched, walls_m, settings)
            if (self._gable_sqft > 0 and want_roof
                    and normalize_roof_framing(getattr(settings, 'roof_framing', None)) == 'stick'):
                # Stick roof: the gable-end walls are framed with studs at the
                # stud spacing (trusses bring gable-end trusses instead).
                ss = float(settings.stud_spacing or 16)
                g_lf = self._gable_sqft * 12.0 / ss
                g_stock = 8 if 8 in sched._stock else min(sched._stock)
                report.add(self.CAT_WALL, f"2x4 gable-end stud × {g_stock}'",
                           math.ceil(g_lf * (1 + settings.waste_pct / 100.0) / g_stock),
                           'pcs',
                           f'{_gable_ends} gable end(s), {self._gable_sqft:.0f} sqft: '
                           f'about {g_lf:.0f} lf of studs at {ss:g}" o.c. '
                           f'(+{settings.waste_pct:.0f}% waste), cut to the rake')
        floor_jf = house_jf if classify else joistfills
        if want_conc:
            post_count = (self._count_posts(floor_jf, house_posts, settings)
                          if settings.foundation_type == 'posts' else 0)
            self._calc_concrete(report, post_count, foot_rooms, settings)
            self._crawl_vents_r408(report, foot_rooms, settings)
            if is_slab and want_walls and enclosed:
                # OWNER5 (GC-17 P1-S2): on a slab the PT bottom plate is the
                # sill (R317.1.2); no second 2x6 mudsill under it.
                report.lines[:] = [ln for ln in report.lines
                                   if not ln.description.startswith('PT 2×6 mudsill (')]
        if want_hw:
            post_count = (self._count_posts(floor_jf, house_posts, settings)
                          if settings.foundation_type == 'posts' else 0)
            # A house floor on a foundation wall or slab bears on the sill:
            # no joist hangers or joist ties. A deck's hardware is in its
            # own section; a pier (posts) house keeps the beam hardware.
            hw_jf = (floor_jf if (not classify or settings.foundation_type == 'posts')
                     else [])
            self._calc_hardware(report, hw_jf, post_count, settings)
        if want_roof:
            masses = self._roof_masses(foot_rooms, classify)
            roof_items = [d for d in scene_items if d.get('type') == 'roof']
            if len(masses) <= 1:
                self._frame_roof_mass(report, sched, foot_rooms, settings,
                                      roof_items, scene_items)
            else:
                # House and garage are framed as their own roofs, each over
                # its own span, not one truss across the box around both.
                # A mass that sees two or more drawn roof pieces is framed
                # with every other mass that sees the same pieces, once; the
                # loop framed kyles' pieces once per mass (x2) and dropped
                # their warnings (GC-check-INTEG-f101ca4 #1, #3).
                keys = []
                for mass in masses:
                    keys.append(frozenset(
                        id(p[0]) for p in
                        self._drawn_roof_pieces([mass], roof_items)))
                done = set()
                for i, mass in enumerate(masses):
                    part = MaterialReport()
                    if len(keys[i]) >= 2:
                        if keys[i] <= done:
                            continue
                        group = [m for m, k in zip(masses, keys)
                                 if k and k <= keys[i]]
                        self._frame_roof_mass(part, sched, group, settings,
                                              roof_items, scene_items)
                        done |= keys[i]
                        self._merge_lines(report, part)
                        for w in part.warnings:
                            if w not in report.warnings:
                                report.warnings.append(w)
                        continue
                    if keys[i] and keys[i] <= done:
                        continue
                    self._frame_roof_mass(part, sched, [mass], settings,
                                          roof_items, scene_items)
                    self._merge_lines(report, part)
        self._emit_crawl_posts(report, settings)
        if want_fin:
            self._calc_finish(report, finish_rooms, walls_m, settings)
        if want_elec:
            self._calc_electrical_stub(report, finish_rooms, walls_m, doors_m, settings)
        if want_dw:
            self._calc_drywall(report, finish_rooms, walls_m, doors_m, windows_m, settings,
                               cased=cased_m)
        if want_insul:
            # Wall batts scale per floor; attic/ceiling insulation stays single.
            self._calc_insulation(report, ground_cond or finish_rooms, walls_m, settings)
        if want_floor:
            self._calc_flooring(report, finish_rooms, settings)
        if want_dwin:
            self._calc_doors_windows(report, doors_m, windows_m, settings)
        if want_siding:
            shell = (self._shell_outline(model, settings)
                     if enclosed and not drawn_only else None)
            self._calc_siding(report, foot_rooms, walls_m, doors_m, windows_m,
                              settings, shell=shell, floating=floating)
            self._calc_wall_finish(
                report, walls_m, settings, rooms=foot_rooms,
                roofs=[d for d in scene_items if d.get('type') == 'roof'])
        if want_roofing:
            _roofs = [d for d in scene_items if d.get('type') == 'roof']
            self._enclosed_attic = self._has_ceiling_listed(report)
            self._calc_roofing(report, foot_rooms, settings, roofs=_roofs,
                               piece_mode=self._roof_piece_mode(
                                   foot_rooms, classify, _roofs))
        if want_trim:
            self._calc_interior_trim(
                report, finish_rooms, doors_m, windows_m, settings, cased=cased_m,
                walls=walls_m,
                garage=any(self._room_kind(r, True) == 'garage'
                           for r in model.get('ground_enc') or []))
        if want_plumb:
            self._calc_plumbing_stub(report, finish_rooms, settings,
                                     fixtures=fixtures)
        if want_hvac:
            self._calc_hvac_stub(report, finish_rooms, settings)
        if classify and not drawn_only:
            self._calc_house_allowances(
                report, model, foot_rooms, walls_m, doors_m, windows_m, settings,
                n_stories, fixtures if settings.include_fixtures else [],
                conc=want_conc, dwin=want_dwin, roofing=want_roofing,
                trim=want_trim,
                roofs=[d for d in scene_items if d.get('type') == 'roof'])
        if (btype in ('shed', 'garage') and want_roof and not drawn_only
                and normalize_roof_framing(getattr(settings, 'roof_framing', None)) != 'stick'):
            self._add_truss_fascia(report, scene_items, sched, settings)
        self._one_concrete_supply(report, settings)
        bedrooms = sum(1 for r in finish_rooms
                       if self._has_word(r.get('label', ''), self._BEDROOM_WORDS))
        levels = len({max(0, self._story_of(r)) for r in finish_rooms}) or n_stories
        self._dedupe_drawn(report, bedrooms if classify else 0,
                           levels if (classify and want_elec) else 0)
        return report

    _BEDROOM_WORDS = ('bed', 'bdrm', 'bedroom', 'nursery', 'sleep', 'guest')

    @staticmethod
    def _one_concrete_supply(report: MaterialReport, settings: EstimatorSettings):
        """Ready-mix OR bags for the whole job, never both. On 'auto' the
        one rule is the job total (every pour together, one truck): from
        READY_MIX_MIN_CUYD (1.0 cu yd) up every pour is ready-mix, below it
        every pour is 80 lb bags. Each pour already follows the same 1.0 cu yd
        rule on its own, so only bagged pours ever need moving to the truck."""
        mode = str(getattr(settings, 'concrete_supply', 'auto') or 'auto').lower()
        if mode != 'auto':
            return
        total = 0.0
        for ln in report.lines:
            d = ln.description.lower()
            m = re.search(r'\(([\d.]+) cu yd, 0\.60 cu ft per bag\)', ln.notes or '')
            if ln.unit == 'cu yd' and 'ready-mix' in d:
                total += float(ln.qty)
            elif ln.unit == 'bags' and '80 lb' in d and 'concrete' in d and m:
                total += float(m.group(1))
        if total < READY_MIX_MIN_CUYD:
            return
        # By truck, the girder post 'bags per hole' line has nothing to say.
        report.lines[:] = [ln for ln in report.lines
                           if not (ln.unit == 'bags'
                                   and ln.description.startswith('80lb bags per ')
                                   and ('cantilever post hole' in ln.description
                                        or 'girder post hole' in ln.description))]
        for ln in report.lines:
            d = ln.description
            m = re.search(r'\(([\d.]+) cu yd, 0\.60 cu ft per bag\)', ln.notes or '')
            if ln.unit == 'bags' and '80 lb' in d and 'concrete' in d.lower() and m:
                base = re.sub(r',?\s*80 lb concrete bags|,?\s*80 lb bags', '', d).strip()
                ln.description = (f'{base} (ready-mix)' if 'concrete' in base.lower()
                                  else f'{base} concrete (ready-mix)')
                ln.qty = round(float(m.group(1)), 2)
                ln.unit = 'cu yd'
                ln.notes = ln.notes.replace(m.group(0), '').rstrip() + \
                    (f'  Job total {total:.2f} cu yd is over {READY_MIX_MIN_CUYD:g} '
                     f'cu yd: every pour by ready-mix truck (one supply per job).')
                ln.refresh_list_fields(report._style_for(ln.category))

    def _dedupe_drawn(self, report: MaterialReport, bedrooms: int, levels: int):
        """One line per thing. A catalog symbol with no rough-in bill (note
        'Drawn item') is dropped when the same item is already listed by a
        drawn fixture's bill or by the door/window schedule; an allowance is
        cut by what the drawn fixtures already take off. Smoke alarms are the
        IRC R314 count (each bedroom, plus one per level) when that is more
        than what is drawn."""
        lines = report.lines

        def desc(ln):
            return str(ln.description).lower()

        def drawn(ln):
            return str(ln.notes) == 'Drawn item'

        def allow(ln):
            return desc(ln).startswith('allowance')

        def total(pred):
            return sum(float(ln.qty) for ln in lines if pred(ln))

        def cut(pred, amount):
            for ln in lines:
                if amount <= 0:
                    return
                if pred(ln):
                    take = min(float(ln.qty), amount)
                    ln.qty = float(ln.qty) - take
                    amount -= take

        cut(lambda l: drawn(l) and 'toilet' in desc(l),
            total(lambda l: desc(l).startswith('toilet (bowl')))
        cut(lambda l: drawn(l) and 'receptacle' in desc(l),
            total(lambda l: not drawn(l) and 'duplex receptacle' in desc(l)))
        cut(lambda l: drawn(l) and 'supply register' in desc(l),
            total(lambda l: not drawn(l) and not allow(l)
                  and 'supply register' in desc(l)))
        cut(lambda l: allow(l) and 'supply register' in desc(l),
            total(lambda l: not allow(l) and 'supply register' in desc(l)))
        cut(lambda l: drawn(l) and str(l.category) == 'Doors',
            total(lambda l: 'pre-hung door unit' in desc(l)))
        cut(lambda l: drawn(l) and str(l.category) == 'Windows',
            total(lambda l: 'window unit' in desc(l)))
        cut(lambda l: allow(l) and 'thermostat' in desc(l),
            total(lambda l: not allow(l) and 'thermostat' in desc(l)))
        cut(lambda l: allow(l) and 'p-trap' in desc(l),
            total(lambda l: not allow(l) and ('p-trap' in desc(l)
                                              or 'drain + trap' in desc(l))))
        cut(lambda l: allow(l) and 'angle stop' in desc(l),
            total(lambda l: not allow(l) and 'angle stop' in desc(l)))
        cut(lambda l: allow(l) and 'outlet box' in desc(l),
            total(lambda l: 'single-gang device box' in desc(l)))
        # A fixture bill's few feet of home-run cable is inside the wire roll.
        for gauge in ('14/2', '12/2'):
            if any(allow(l) and gauge in desc(l) for l in lines):
                cut(lambda l, g=gauge: not allow(l) and desc(l).startswith(f'{g} nm-b'),
                    total(lambda l, g=gauge: not allow(l)
                          and desc(l).startswith(f'{g} nm-b')))
        if levels > 0:
            drawn_alarms = total(lambda l: drawn(l) and 'smoke' in desc(l))
            need = int(bedrooms) + int(levels)
            cut(lambda l: drawn(l) and 'smoke' in desc(l), drawn_alarms)
            report.add(self.CAT_ELEC, 'Smoke alarm, hardwired + interconnected',
                       max(need, int(drawn_alarms)), 'each',
                       f'IRC R314.3: {bedrooms} sleeping rooms + {levels} '
                       f'{"level" if levels == 1 else "levels"} (outside sleeping '
                       f'areas, every story)')
        report.lines = [ln for ln in lines if float(ln.qty) > 1e-9]

    def _calc_house_allowances(self, report: MaterialReport, model: dict,
                               foot_rooms: list[dict], walls: list[dict],
                               doors: list[dict], windows: list[dict],
                               settings: EstimatorSettings, n_stories: int,
                               fixtures: list[dict], *, conc: bool, dwin: bool,
                               roofing: bool, trim: bool, roofs=None):
        """Ground-up items the drawing does not carry, as allowance lines:
        quantities and units only, no prices, each marked 'Allowance'."""
        A = self.CAT_ALLOW

        def add(desc, qty, unit, notes=''):
            report.add(A, f'Allowance — {desc}', qty, unit, notes)

        ftypes = [str(f.get('fixture_type', '')).lower() for f in fixtures or []]
        cond = model.get('ground_cond') or []
        cond_sf = self._floor_area(model.get('finish_rooms') or cond)
        baths = sum(1 for r in model.get('finish_rooms') or []
                    if self._has_word(r.get('label', ''), self._BATH_WORDS))
        if not baths:
            baths = max(1, sum(1 for t in ftypes if 'toilet' in t or t.startswith('p_wc')))

        # Kitchen cabinets, countertop, bath vanity.
        if trim and cond_sf > 0:
            drawn_base_lf = 0.0
            for ln in report.lines:
                m = re.search(r'base cabinet\s*(\d+)"', str(ln.description).lower())
                if m and str(ln.notes) == 'Drawn item':
                    drawn_base_lf += float(m.group(1)) / 12.0 * float(ln.qty)
            base_lf = min(30, max(10, round(cond_sf / 70.0)))
            add('Kitchen base cabinets (lf)', max(0, ceil_qty(base_lf - drawn_base_lf)),
                'lf', f'1 lf per 70 sqft of house, 10-30 lf ({cond_sf:.0f} sqft)'
                + (f'; less {drawn_base_lf:.1f} lf drawn' if drawn_base_lf else ''))
            add('Kitchen wall cabinets (lf)', ceil_qty(base_lf * 0.8), 'lf',
                '80% of the base run')
            add('Countertop (sqft)', ceil_qty(base_lf * 25 / 12.0), 'sqft',
                f'{base_lf} lf × 25" deep')
            vanities = sum(1 for t in ftypes if t.startswith('vanity'))
            add('Bath vanity 36" with top', max(0, baths - vanities), 'each',
                f'{baths} bath')

        # Garage slab and overhead door.
        garages = [r for r in model.get('ground_enc') or []
                   if self._room_kind(r, True) == 'garage']
        for g in garages:
            gw, gl = self._ft(float(g.get('w', 0))), self._ft(float(g.get('h', 0)))
            area = gw * gl
            if area <= 0:
                continue
            if conc:
                self._add_concrete(
                    report, 'Allowance — Garage slab 4" concrete (ready-mix)',
                    area * 4 / 12.0, settings, f'{gw:.0f}x{gl:.0f} garage, 4" slab',
                    bag_desc='Allowance — Garage slab 4" concrete, 80 lb bags',
                    category=A)
                add('Garage slab gravel base 4" (cu yd)',
                    round(area * 4 / 12.0 / 27, 1), 'cu yd', f'{area:.0f} sqft')
                add('Garage slab 6x6 W1.4 wire mesh (100 sqft roll)',
                    ceil_qty(area / 100), 'rolls', f'{area:.0f} sqft')
            if dwin and not self._garage_has_drawn_overhead(g, doors):
                wide = max(gw, gl) >= 20
                size = '16x7' if wide else '9x7'
                report.add(A, f'Allowance — {size} overhead door with track', 1, 'each',
                           f'{gw:.0f}x{gl:.0f} garage',
                           display=f'{{q}}-{size} overhead door with track allowance')

        # Gutters, fascia, soffit, flashing from the roof masses.
        masses = self._roof_masses(foot_rooms, True) or (
            [{'x': min(self._box(r)[0] for r in foot_rooms),
              'y': min(self._box(r)[1] for r in foot_rooms),
              'w': max(self._box(r)[2] for r in foot_rooms) - min(self._box(r)[0] for r in foot_rooms),
              'h': max(self._box(r)[3] for r in foot_rooms) - min(self._box(r)[1] for r in foot_rooms)}]
            if foot_rooms else [])
        if roofing and masses:
            ov = float(settings.rafter_overhang_ft or 0)
            # One hip rule and one eave length with the roofing (GC item 15).
            hip_edges = self._hip_roof_edges(foot_rooms, settings, roofs)
            hip = hip_edges is not None
            slope = math.sqrt(1 + (float(settings.roof_pitch or 0) / 12.0) ** 2)
            eave_lf = rake_lf = 0.0
            spouts = spout_pcs = 0
            for i, m in enumerate(masses):
                w, l = self._ft(m['w']), self._ft(m['h'])
                if hip:
                    e, rk = 2 * (w + 2 * ov) + 2 * (l + 2 * ov), 0.0
                else:
                    e, rk = 2 * (l + 2 * ov), 4 * (w / 2 + ov) * slope
                eave_lf += e
                rake_lf += rk
                stories = n_stories if (i == 0 or len(masses) == 1) else 1
                n = max(2, ceil_qty(e / 40.0)) if not hip else max(4, ceil_qty(e / 40.0))
                if len(masses) > 1 and i > 0:
                    n = max(2, ceil_qty(e / 40.0))
                spouts += n
                spout_pcs += n * ceil_qty((stories * (settings.ceiling_ht_ft + 1) + 1) / 10.0)
            if hip:
                eave_lf = hip_edges['eave_lf']   # the roof outline, not each box
            add('5" K-style gutter (10 ft)', ceil_qty(eave_lf / 10), 'pcs',
                f'{eave_lf:.0f} lf of eaves')
            add('Gutter hanger', ceil_qty(eave_lf / 2), 'each', 'Every 24"')
            runs_e = list(getattr(self, '_piece_eave_runs', None) or [])
            if runs_e and not hip:
                # GC P2-H9: one downspout per eave run (1 per 40 lf).
                per = ceil_qty((n_stories * (settings.ceiling_ht_ft + 1) + 1) / 10.0)
                spouts = sum(max(1, ceil_qty(r / 40.0 - 1e-9)) for r in runs_e)
                spout_pcs = spouts * per
            add('2x3 downspout (10 ft)', spout_pcs, 'pcs',
                f'{spouts} downspouts, 1 per 40 lf of gutter'
                + (f', at least 1 on each of the {len(runs_e)} eave runs'
                   if runs_e and not hip else ''))
            fascia = eave_lf + rake_lf
            # Stick-built roof framing already lists subfascia and fascia.
            stick_roof = (str(getattr(settings, 'roof_framing', 'stick')) == 'stick'
                          and bool(getattr(settings, 'include_roof', False)))
            if not stick_roof:
                add('2x6 sub-fascia (16 ft)', ceil_qty(fascia / 16), 'pcs',
                    f'{fascia:.0f} lf eaves + rakes')
                add('Aluminum fascia cover 6" (12 ft)', ceil_qty(fascia / 12), 'pcs',
                    f'{fascia:.0f} lf')
            soffit_sf = fascia * ov
            add('Vented vinyl soffit panel 12" wide (12 ft length)', ceil_qty(soffit_sf / 12), 'pcs',
                f'{soffit_sf:.0f} sqft, {ov:.1f} ft overhang')
            add('Soffit F-channel (12 ft)', ceil_qty(fascia / 12), 'pcs',
                'Along the wall line')
            # Roof-to-wall where a lower roof (garage) meets the house wall.
            shared = 0.0
            if len(masses) > 1 and n_stories > 1:
                a, b = self._box(masses[0]), self._box(masses[1])
                if abs(a[2] - b[0]) < 1 or abs(b[2] - a[0]) < 1:
                    shared += max(0.0, min(a[3], b[3]) - max(a[1], b[1])) / 12.0
                if abs(a[3] - b[1]) < 1 or abs(b[3] - a[1]) < 1:
                    shared += max(0.0, min(a[2], b[2]) - max(a[0], b[0])) / 12.0
            if shared > 0:
                add('Step / apron flashing at roof-to-wall (10 ft)',
                    ceil_qty(shared / 10), 'pcs', f'{shared:.0f} lf where the garage roof meets the house')
                add('Kick-out flashing', 2, 'each', 'Each end of the roof-to-wall line')
            ext_w = self._exterior_walls(walls) if walls else []
            ext_doors = [d for d in (doors or [])
                         if ext_w and self._opening_host(d, ext_w, tol=8.0) is not None]
            heads = sum(self._opening_wh(wn)[0] + 4 for wn in list(windows or []) + ext_doors)
            if heads:
                # GC P1-H14: every exterior head (doors too), + waste.
                add('Window head flashing / drip cap (10 ft)',
                    ceil_qty(heads / 12 * (1 + settings.waste_pct / 100.0) / 10 - 1e-9),
                    'pcs', f'{len(windows)} windows + {len(ext_doors)} exterior doors, '
                    f'{heads / 12:.0f} lf + {settings.waste_pct:.0f}% waste')

        # Exterior locksets: doors on an outside wall (or the garage wall).
        if dwin and doors:
            n_ext = sum(f for f, d in zip(
                self._exterior_door_flags(doors, walls, bool(garages)), doors)
                if self._door_hardware(d) and not self._door_sliding(d))
            add('Exterior entry lockset + deadbolt', n_ext, 'each',
                f'{n_ext} exterior doors (IRC R311.2 egress door included)')
            for ln in report.lines:
                if ln.description == 'Door lever/knob set':
                    ln.qty = int(max(0, int(round(float(ln.qty))) - int(n_ext)))
                    ln.notes = 'Interior doors (passage / privacy)'

    # ── helpers ───────────────────────────────────────────────────────────────

    def _garage_has_drawn_overhead(self, room: dict, doors) -> bool:
        """True when a drawn overhead door (door_style) sits on this garage
        room's outline: the drawn unit replaces the garage-door allowance."""
        if not any(self._door_style(d) == 'overhead' for d in doors or []):
            return False
        x0, y0, x1, y1 = self._box(room)
        for d in doors:
            if self._door_style(d) != 'overhead':
                continue
            px, py = float(d.get('x', 0) or 0), float(d.get('y', 0) or 0)
            if not (x0 - 18 <= px <= x1 + 18 and y0 - 18 <= py <= y1 + 18):
                continue
            edge = min(abs(px - x0), abs(px - x1), abs(py - y0), abs(py - y1))
            if edge <= 18.0:
                return True
        return False

    def _partition_lf_in_rooms(self, rooms: list[dict], walls) -> float:
        """Length (ft) of partitions standing inside these rooms, each wall
        once, clipped to the room it stands in. Walls on a room's edge and
        exterior walls are left out: the room perimeters carry those."""
        walls = list(walls or [])
        if not walls or not rooms:
            return 0.0
        ext = {id(w) for w in self._exterior_walls(walls)}
        seen: set = set()
        total = 0.0
        for w in walls:
            if id(w) in seen or id(w) in ext:
                continue
            seen.add(id(w))
            (ax, ay), (bx, by) = self._wall_pts(w)
            if math.hypot(bx - ax, by - ay) < 1:
                continue
            mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
            st = self._story_of(w)
            for r in rooms:
                if self._story_of(r) != st:
                    continue
                x0, y0, x1, y1 = self._box(r)
                if not (x0 + 2 < mx < x1 - 2 and y0 + 2 < my < y1 - 2):
                    continue
                # Clip the wall to the room box.
                cx0, cx1 = max(min(ax, bx), x0), min(max(ax, bx), x1)
                cy0, cy1 = max(min(ay, by), y0), min(max(ay, by), y1)
                total += math.hypot(max(0.0, cx1 - cx0), max(0.0, cy1 - cy0)) / 12.0
                break
        return total

    def _exterior_door_flags(self, doors: list[dict], walls: list[dict],
                             garage: bool = False) -> list[bool]:
        """One flag per door: True when it is an exterior door (on an
        outside wall or the house-to-garage wall). Doors never placed on the
        plan: the 2 widest (3 with a garage) are exterior. At least one door
        is always exterior. The lockset, threshold, casing and base rule."""
        if not doors:
            return []
        kinds = ('ext', 'ext_unc', 'sep')
        ext_walls = [w for w in walls if w.get('_wkind') in kinds] \
            if any('_wkind' in w for w in walls) else self._exterior_walls(walls)
        placed = any(float(d.get('x', 0) or 0) or float(d.get('y', 0) or 0) for d in doors)
        if placed and ext_walls:
            flags = [self._opening_is_exterior(d, ext_walls) for d in doors]
        else:
            # Not placed: the widest doors are the exterior ones, so the
            # answer does not depend on the order they were entered in.
            n = min(len(doors), 2 + (1 if garage else 0))
            rank = sorted(range(len(doors)), key=lambda i: (
                -float(doors[i].get('width', 36) or 36),
                -float(doors[i].get('height', 80) or 80)))
            widest = set(rank[:n])
            flags = [i in widest for i in range(len(doors))]
        if not any(flags):
            flags[0] = True
        return flags

    @staticmethod
    def _waste(qty: float, pct: float) -> float:
        return qty * (1 + pct / 100)

    @staticmethod
    def _waste_pcs(net: float, pct: float) -> int:
        """Order count: the net count plus the waste, rounded up."""
        return int(ceil_qty(net * (1 + pct / 100) - 1e-9))

    @staticmethod
    def _rounded_waste_note(stem: str, net: float, pct: float, qty: int) -> str:
        """If waste rounds a small count up, show the net so the ordered
        qty is not read as a miscount (GC int8 N5 / qb-r13)."""
        if qty > net + 1e-9:
            if abs(net - round(net)) < 1e-6:
                net_txt = str(int(round(net)))
            else:
                net_txt = f'{net:.2f}'.rstrip('0').rstrip('.')
            return (f'{stem}, net {net_txt}, rounded up to {qty} '
                    f'with {pct:.0f}% waste')
        return f'{stem} + {pct:.0f}% waste'

    @staticmethod
    def _ft(inches: float) -> float:
        return inches / 12.0

    @staticmethod
    def ridge_along_y(w, h) -> bool:
        """Gable ridge direction for a w (X) x h (Y) box: the owner rule, rafters
        span the short side, ridge and eaves on the long side, gable ends on the
        short ends (GC-check-B4 B4-9). Square boxes keep the ridge along Y.
        The 3D roof asks this same function (framing_layout.ridge_along_y)."""
        return float(w) <= float(h)

    @staticmethod
    def _plan_span(rooms: list[dict], ridge: str | None = None) -> tuple[float, float]:
        """Return (span_ft, eave_ft) for a gable over these rooms.

        The rafters span the short side and the ridge and eaves run the long
        side (ridge_along_y; B4-9). Before B4b the X extent was always the span.
        A drawn roof piece's own ridge ('x' or 'y') wins over the owner rule.
        """
        if not rooms:
            return 0.0, 0.0       # walls but no rooms: max() of nothing raised
        xs = [r['x'] for r in rooms] + [r['x'] + r['w'] for r in rooms]
        ys = [r['y'] for r in rooms] + [r['y'] + r['h'] for r in rooms]
        w_ft, h_ft = (max(xs) - min(xs)) / 12.0, (max(ys) - min(ys)) / 12.0
        if ridge == 'y':
            return w_ft, h_ft
        if ridge == 'x':
            return h_ft, w_ft
        if MaterialEstimator.ridge_along_y(w_ft, h_ft):
            return w_ft, h_ft
        return h_ft, w_ft

    @staticmethod
    def _wall_len_ft(d: dict) -> float:
        x1 = d.get('x1', d.get('x', 0))
        y1 = d.get('y1', d.get('y', 0))
        x2 = d.get('x2', x1 + d.get('w', 0))
        y2 = d.get('y2', y1 + d.get('h', 0))
        return math.hypot(x2 - x1, y2 - y1) / 12.0

    # ── Building model: room kinds, stories, outlines ────────────────────────

    _OPEN_WORDS = ('porch', 'deck', 'patio', 'pergola', 'gazebo', 'balcony',
                   'veranda', 'terrace', 'carport', 'breezeway', 'stoop')
    _ROOM_WORDS = ('bed', 'bath', 'loft', 'bonus', 'office', 'den', 'study',
                   'closet', 'nursery', 'suite', 'playroom', 'laundry',
                   'hall', 'powder', 'wc', 'media', 'guest')
    _BATH_WORDS = ('bath', 'powder', 'restroom', 'lavatory', 'wc', 'toilet')

    @staticmethod
    def _stories_count(settings: EstimatorSettings) -> int:
        """Above-grade floors. A count, not a story index (basement is 0)."""
        try:
            n = int(getattr(settings, 'num_stories', 1))
        except (TypeError, ValueError):
            n = 1
        if n < 1:
            n = 1
        return n

    @staticmethod
    def _story_of(d: dict) -> int:
        """Story an item sits on. Missing is the 1st floor, 0 is a basement.

        A stored 0 is a real basement story, so it is never coerced to 1.
        """
        raw = d.get('_story')
        if raw is None or raw == '':
            raw = d.get('story')
        if raw is None or raw == '':
            return 1
        try:
            return int(raw)
        except (TypeError, ValueError):
            return 1

    @staticmethod
    def _has_word(label, words) -> bool:
        toks = re.findall(r'[a-z]+', str(label or '').lower())
        return any(t == w or (len(w) > 2 and t.startswith(w))
                   for t in toks for w in words)

    @classmethod
    def _room_kind(cls, d: dict, classify: bool) -> str:
        """'conditioned', 'garage' (enclosed, unheated) or 'open' (porch/deck)."""
        if not classify:
            return 'conditioned'
        kind = str(d.get('_kind') or d.get('kind') or '').strip().lower()
        if kind in ('conditioned', 'garage', 'open'):
            return kind
        label = d.get('label', '')
        if cls._has_word(label, cls._OPEN_WORDS) or _tr_label_is_deck(label):
            return 'open'
        if cls._has_word(label, ('garage',)):
            return 'garage'
        return 'conditioned'

    @staticmethod
    def _box(r: dict) -> tuple[float, float, float, float]:
        x = float(r.get('x', 0) or 0)
        y = float(r.get('y', 0) or 0)
        w = float(r.get('w', 0) or 0)
        h = float(r.get('h', 0) or 0)
        if w < 0:
            x, w = x + w, -w
        if h < 0:
            y, h = y + h, -h
        return x, y, x + w, y + h

    @classmethod
    def _rects_overlap(cls, a: dict, b: dict) -> bool:
        ax0, ay0, ax1, ay1 = cls._box(a)
        bx0, by0, bx1, by1 = cls._box(b)
        return min(ax1, bx1) - max(ax0, bx0) > 1 and min(ay1, by1) - max(ay0, by0) > 1

    @classmethod
    def _center_inside(cls, d: dict, rooms: list[dict]) -> bool:
        x0, y0, x1, y1 = cls._box(d)
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        for r in rooms:
            rx0, ry0, rx1, ry1 = cls._box(r)
            if rx0 <= cx <= rx1 and ry0 <= cy <= ry1:
                return True
        return False

    @classmethod
    def _rect_union(cls, rects: list[dict]):
        """Outline of axis-aligned room rectangles (scene inches).

        Returns (area_sqft, perimeter_ft, edges). Walls shared by touching
        rooms are inside the outline and drop out; a hall or court fully
        enclosed by rooms is filled. ``edges`` are the straight outline runs
        as ((x0, y0), (x1, y1)) in inches.
        """
        boxes = []
        for r in rects:
            x0, y0, x1, y1 = cls._box(r)
            if x1 - x0 > 0.5 and y1 - y0 > 0.5:
                boxes.append((round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)))
        if not boxes:
            return 0.0, 0.0, []
        xs = sorted({b[0] for b in boxes} | {b[2] for b in boxes})
        ys = sorted({b[1] for b in boxes} | {b[3] for b in boxes})
        xi = {v: i for i, v in enumerate(xs)}
        yi = {v: i for i, v in enumerate(ys)}
        nx, ny = len(xs) - 1, len(ys) - 1
        grid = [[False] * ny for _ in range(nx)]
        for x0, y0, x1, y1 in boxes:
            for i in range(xi[x0], xi[x1]):
                col = grid[i]
                for j in range(yi[y0], yi[y1]):
                    col[j] = True
        # Fill enclosed holes: empty cells the outside cannot reach.
        outside = [[False] * ny for _ in range(nx)]
        stack = [(i, j) for i in range(nx) for j in (0, ny - 1)]
        stack += [(i, j) for j in range(ny) for i in (0, nx - 1)]
        while stack:
            i, j = stack.pop()
            if not (0 <= i < nx and 0 <= j < ny) or grid[i][j] or outside[i][j]:
                continue
            outside[i][j] = True
            stack.extend(((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)))
        for i in range(nx):
            for j in range(ny):
                if not grid[i][j] and not outside[i][j]:
                    grid[i][j] = True

        def filled(i, j):
            return 0 <= i < nx and 0 <= j < ny and grid[i][j]

        area = 0.0
        for i in range(nx):
            for j in range(ny):
                if grid[i][j]:
                    area += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
        edges = []
        # Horizontal outline runs on each grid line y = ys[j].
        for j in range(ny + 1):
            run = None
            for i in range(nx):
                side = filled(i, j) if filled(i, j) != filled(i, j - 1) else None
                if side is not None and run and run[1] == side and run[2] == i - 1:
                    run[2] = i
                    continue
                if run:
                    edges.append(((xs[run[0]], ys[j]), (xs[run[2] + 1], ys[j])))
                run = [i, side, i] if side is not None else None
            if run:
                edges.append(((xs[run[0]], ys[j]), (xs[run[2] + 1], ys[j])))
        # Vertical outline runs on each grid line x = xs[i].
        for i in range(nx + 1):
            run = None
            for j in range(ny):
                side = filled(i, j) if filled(i, j) != filled(i - 1, j) else None
                if side is not None and run and run[1] == side and run[2] == j - 1:
                    run[2] = j
                    continue
                if run:
                    edges.append(((xs[i], ys[run[0]]), (xs[i], ys[run[2] + 1])))
                run = [j, side, j] if side is not None else None
            if run:
                edges.append(((xs[i], ys[run[0]]), (xs[i], ys[run[2] + 1])))
        perim_in = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in edges)
        return area / 144.0, perim_in / 12.0, edges

    def _floor_area(self, rooms: list[dict]) -> float:
        """Floor area in sqft. Rooms on one story are one outline, so a room
        drawn inside the house outline on the same floor is not counted twice."""
        groups: dict = {}
        for r in rooms:
            groups.setdefault(self._story_of(r), []).append(r)
        return sum(self._rect_union(g)[0] for g in groups.values())

    def _rooms_from_walls(self, walls: list) -> list[dict]:
        """One plan room from the wall bounding box when the file has walls
        but no rooms (kyles). The estimator and the app share this path so
        the joist count is the same (GC-check-INTEG-27c34f1 #4)."""
        boxes = []
        for w in walls or []:
            if not isinstance(w, dict):
                continue
            try:
                x1, y1 = float(w.get('x1', 0) or 0), float(w.get('y1', 0) or 0)
                x2, y2 = float(w.get('x2', 0) or 0), float(w.get('y2', 0) or 0)
            except (TypeError, ValueError):
                continue
            boxes.append((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))
        if not boxes:
            return []
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        w, h = x1 - x0, y1 - y0
        if w < 12.0 or h < 12.0:
            return []
        # Placed where the walls really stand (GC-check-INTEG-28a4434 A):
        # clipping to each roof piece then gives the true span and lines,
        # not the ones from a box moved to the origin.
        return [{'type': 'room', '_synth': True, '_from_walls': True,
                 'x': x0, 'y': y0, 'w': w, 'h': h, 'label': 'building'}]

    # A typed section that has nothing to attach to is said, never skipped.
    TYPED_SECTION_NO_ROOM = (
        '{name} typed in Sections is not drawn as a room - not counted')
    # A typed house-body row this close to the wall box (each side, inches)
    # is the box itself: nothing to warn about.
    _HOUSE_BODY_TOL_IN = 24.0
    _ATTACH_TOL_IN = 6.0

    @classmethod
    def _is_house_body(cls, d: dict, bw: float, bh: float) -> bool:
        """A typed row sized to the wall box (either way round)."""
        tol = cls._HOUSE_BODY_TOL_IN
        w, h = d['w'], d['h']
        return ((abs(w - bw) <= tol and abs(h - bh) <= tol)
                or (abs(w - bh) <= tol and abs(h - bw) <= tol))

    def _rooms_from_walls_and_sections(self, walls: list, sections: list,
                                       classify: bool, n_stories: int,
                                       warnings: list | None = None) -> list[dict]:
        """The wall box as the house (kyles), plus the typed open sections
        attached to it (GC-check-INTEG-9ccf620 follow-up, Rear Deck).

        0e4b883 replaced the entered-sections plan with the wall box, so a
        typed Rear Deck fell out of the takeoff and the 3D view. Now a typed
        deck is attached to the rear of the wall box (the y-max wall, the
        side a deck goes on in _rooms_from_sections), a porch to its front,
        as long as it is no wider than the box. Every other typed row (the
        enclosed Main, a Garage, an upper floor: the walls already are the
        building) and a deck wider than the box has no room to attach to:
        warnings gets one plain line per row, never a silent skip.
        Returns [] when the file has no usable wall box.
        """
        rooms = list(self._rooms_from_walls(walls))
        if not rooms:
            return []
        box = rooms[0]
        bx0, by0 = box['x'], box['y']
        bw, bh = box['w'], box['h']
        y_rear, y_front = by0 + bh, by0
        typed = []
        for sec in sections or []:
            if not isinstance(sec, dict):
                continue
            try:
                w_in = float(sec.get('width_ft', 0) or 0) * 12.0
                h_in = float(sec.get('length_ft', 0) or 0) * 12.0
            except (TypeError, ValueError):
                continue
            if w_in <= 0 or h_in <= 0:
                continue
            typed.append({'type': 'room', '_synth': True, '_typed_section': True,
                          'w': w_in, 'h': h_in,
                          'label': str(sec.get('label') or 'Section')})
        # One result whatever order the rows were typed in: porches, then
        # decks, then the rest; by name and size.
        def _rank(d):
            lab = d['label'].lower()
            k = self._room_kind(d, classify)
            return ((0 if 'porch' in lab else 1) if k == 'open' else 2,
                    lab, d['w'], d['h'])
        for d in sorted(typed, key=_rank):
            name = d['label']
            lab = name.lower()
            kind = self._room_kind(d, classify)
            fits = d['w'] <= bw + self._ATTACH_TOL_IN
            if kind == 'conditioned' and self._is_house_body(d, bw, bh):
                continue            # the wall box is this row (kyles Main)
            if kind != 'open' or not fits:
                if warnings is not None:
                    msg = self.TYPED_SECTION_NO_ROOM.format(name=name)
                    if msg not in warnings:
                        warnings.append(msg)
                continue
            if _tr_label_is_deck(lab):
                d['x'], d['y'] = bx0, y_rear
                y_rear += d['h']
            else:
                y_front -= d['h']
                d['x'], d['y'] = bx0, y_front
            rooms.append(d)
        return rooms

    def _rooms_from_sections(self, sections: list[dict], classify: bool,
                             n_stories: int) -> list[dict]:
        """Entered sizes as a plan.

        The enclosed 1st-floor rows sit end to end along the depth, so an
        attached garage shares one wall with the house. Rows on an upper
        story sit on that footprint. Porches and decks stand in front.
        A row may carry ``story`` (0 basement, 1, 2...) and ``kind``.
        """
        rows = []
        tagged = False
        for sec in sections:
            d = {'type': 'room', '_synth': True,
                 'w': float(sec.get('width_ft', 0) or 0) * 12,
                 'h': float(sec.get('length_ft', 0) or 0) * 12,
                 'label': sec.get('label', 'building')}
            raw = sec.get('story', sec.get('_story'))
            if raw is not None and raw != '':
                d['_story'] = self._story_of(sec)
                tagged = True
            if sec.get('kind'):
                d['_kind'] = sec.get('kind')
            rows.append(d)
        # One plan whatever order the rows were entered in (CQ r6): heated
        # rows first (largest first), then the other enclosed rows (garage),
        # then the open ones (porch before deck); ties by name and size.
        # The stacking below and the upstairs guess both walk this order.
        def _canon(d):
            k = self._room_kind(d, classify)
            lab = str(d.get('label', '') or '').lower()
            open_rank = (0 if 'porch' in lab else 1) if k == 'open' else 0
            return ({'conditioned': 0, 'open': 2}.get(k, 1), open_rank,
                    -d['w'] * d['h'], lab, d['w'], d['h'],
                    str(d.get('_story', '')), str(d.get('_kind', '')))
        rows.sort(key=_canon)
        # No story on any row of a multi-story house: a row named like a room
        # (bedroom, bath, loft...) that fits on the largest heated row is a
        # room upstairs, not more footprint.
        if classify and n_stories >= 2 and not tagged:
            cond = [d for d in rows if self._room_kind(d, True) == 'conditioned']
            if len(cond) >= 2:
                foot = max(cond, key=lambda d: d['w'] * d['h'])
                fa, fb = sorted((foot['w'], foot['h']))
                budget = foot['w'] * foot['h'] * (n_stories - 1)
                for d in cond:
                    if d is foot or not self._has_word(d['label'], self._ROOM_WORDS):
                        continue
                    a, b = sorted((d['w'], d['h']))
                    if a <= fa + 0.5 and b <= fb + 0.5 and d['w'] * d['h'] <= budget + 0.5:
                        d['_story'] = 2
                        budget -= d['w'] * d['h']
        y_by_story: dict = {}
        y_open = 0.0
        rear: list[dict] = []
        for d in rows:
            if self._room_kind(d, classify) == 'open':
                if _tr_label_is_deck(d.get('label', '')):
                    rear.append(d)
                    continue
                y_open -= d['h']
                d['x'], d['y'] = 0.0, y_open
                continue
            s = self._story_of(d)
            d['x'] = 0.0
            d['y'] = y_by_story.get(s, 0.0)
            y_by_story[s] = d['y'] + d['h']
        # A deck goes on the back of the house, on its ledger, as decks are
        # drawn (Wren r7); a porch stays in front. With nothing enclosed to
        # attach to, a deck stands in front like before.
        y_rear = y_by_story.get(1, max(y_by_story.values()) if y_by_story else None)
        for d in rear:
            if y_rear is None:
                y_open -= d['h']
                d['x'], d['y'] = 0.0, y_open
            else:
                d['x'], d['y'] = 0.0, y_rear
                y_rear += d['h']
        return rows

    def _building_model(self, rooms: list[dict], walls: list[dict],
                        classify: bool, n_stories: int) -> dict:
        """Which rooms are heated floor, footprint, and open accessory, per story."""
        ground_cond, ground_enc, basement, open_rooms = [], [], [], []
        upper_rooms: dict = {}
        for r in rooms:
            kind = self._room_kind(r, classify)
            story = self._story_of(r)
            if kind == 'open':
                open_rooms.append(r)
                continue
            if story <= 0:
                if kind == 'conditioned':
                    basement.append(r)
                continue
            if story == 1:
                ground_enc.append(r)
                if kind == 'conditioned':
                    ground_cond.append(r)
            elif kind == 'conditioned':
                upper_rooms.setdefault(story, []).append(r)
        if not (ground_cond or upper_rooms or basement):
            # Only a garage or a deck is drawn: that is the building.
            ground_cond = [r for r in rooms if self._story_of(r) == 1] or list(rooms)
            ground_enc = list(ground_cond)
            open_rooms = [r for r in open_rooms if r not in ground_cond]
        explicit_upper = bool(upper_rooms) or any(
            self._story_of(w) >= 2 for w in walls)
        upper_set = sorted(set(range(2, n_stories + 1)) | set(upper_rooms))
        finish_rooms = list(ground_cond) + list(basement)
        for story in upper_set:
            if upper_rooms.get(story):
                finish_rooms.extend(upper_rooms[story])
            else:
                finish_rooms.extend(dict(r, _story=story) for r in ground_cond)
        foot_rooms = ground_enc or ground_cond or [
            r for r in rooms if r not in open_rooms] or list(rooms)
        return {
            'ground_cond': ground_cond, 'ground_enc': ground_enc,
            'basement': basement, 'open_rooms': open_rooms,
            'upper_rooms': upper_rooms, 'upper_set': upper_set,
            'finish_rooms': finish_rooms, 'foot_rooms': foot_rooms,
            'explicit_upper': explicit_upper,
        }

    def _walls_for_model(self, model: dict) -> list[dict]:
        """Walls for entered sizes: a box per enclosed 1st-floor room, then
        the heated footprint again for each upper floor. Porches and decks
        get no walls."""
        out = []

        def box(r, story):
            x0, y0, x1, y1 = self._box(r)
            for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)),
                         ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
                w = {'type': 'wall', 'x1': a[0], 'y1': a[1], 'x2': b[0], 'y2': b[1]}
                if story != 1:
                    w['_story'] = story
                out.append(w)

        for r in model['foot_rooms']:
            box(r, 1)
        for story in model['upper_set']:
            for r in model['ground_cond']:
                box(r, story)
        return out

    # Wall kinds on walls built from rooms ('_wkind'):
    #   'ext'      exterior wall with heated space behind it
    #   'ext_unc'  exterior wall of the garage (unheated)
    #   'sep'      house-to-garage wall (heated on one side)
    #   'int'      interior partition, counted once
    _ENVELOPE_KINDS = ('ext', 'sep')
    # Entered sizes have no room positions, so a floor built from them has
    # no partitions to read. Interior walls are allowed at about 1 lf per
    # 10 sqft of heated floor (a common take-off allowance).
    _PARTITION_LF_PER_SF = 0.10
    _EXTERIOR_KINDS = ('ext', 'ext_unc')

    @staticmethod
    def _rect_edges(box) -> list:
        x0, y0, x1, y1 = box
        return [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)),
                ((x0, y1), (x1, y1)), ((x0, y0), (x0, y1))]

    @staticmethod
    def _wall_pieces(segs, xs, ys) -> set:
        """Axis-aligned segments cut at every grid line into unit pieces:
        ('h', y, xa, xb) and ('v', x, ya, yb), inches rounded to 0.01."""
        out = set()
        for (a, b) in segs:
            ax, ay = round(a[0], 2), round(a[1], 2)
            bx, by = round(b[0], 2), round(b[1], 2)
            if abs(ay - by) < 0.5 and abs(ax - bx) >= 0.5:
                lo, hi = sorted((ax, bx))
                cuts = [lo] + [x for x in xs if lo < x < hi] + [hi]
                for p, q in zip(cuts, cuts[1:]):
                    out.add(('h', ay, p, q))
            elif abs(ax - bx) < 0.5 and abs(ay - by) >= 0.5:
                lo, hi = sorted((ay, by))
                cuts = [lo] + [y for y in ys if lo < y < hi] + [hi]
                for p, q in zip(cuts, cuts[1:]):
                    out.add(('v', ax, p, q))
        return out

    @staticmethod
    def _merge_pieces(pieces) -> list:
        """Unit pieces back into straight runs ((x0, y0), (x1, y1))."""
        lines: dict = {}
        for o, c, p, q in pieces:
            lines.setdefault((o, c), []).append((p, q))
        runs = []
        for (o, c), spans in sorted(lines.items()):
            spans.sort()
            cur = list(spans[0])
            for p, q in spans[1:]:
                if p <= cur[1] + 0.01:
                    cur[1] = max(cur[1], q)
                else:
                    runs.append((o, c, cur[0], cur[1]))
                    cur = [p, q]
            runs.append((o, c, cur[0], cur[1]))
        return [(((p, c), (q, c)) if o == 'h' else ((c, p), (c, q)))
                for o, c, p, q in runs]

    def _walls_from_rooms(self, model: dict) -> list[dict]:
        """Every wall of the building from its rooms, once per floor.

        1st floor: the enclosed outline (house plus garage) is the
        exterior; the heated outline that is not exterior is the
        house-to-garage wall; every other room edge is a partition, shared
        edges counted once. Upper floors: the box around the rooms drawn on
        that floor (never more than the heated footprint, as the siding
        uses) is the exterior and their other edges are partitions. An
        upper floor not drawn repeats the heated 1st floor. Entered rows
        with no position give no partitions upstairs."""
        out: list[dict] = []

        def _room_h(r):
            try:
                h = float(r.get('height_in') or 0)
            except (TypeError, ValueError, AttributeError):
                return 0.0
            return h if h > 1.0 else 0.0

        def story_rooms(story):
            if story == 1:
                src = list(model['foot_rooms']) + list(model['ground_enc'])
            else:
                src = list(model['upper_rooms'].get(story) or ())
            return [r for r in src if _room_h(r)]

        def piece_h(piece, rooms):
            """Room wall height (owner walk Dec 16): the tallest room whose edge the
            piece lies on; 0 = the building ceiling."""
            o, c, p, q = piece
            m = (p + q) / 2.0
            best = 0.0
            for r in rooms:
                x0, y0, x1, y1 = self._box(r)
                if o == 'h':
                    on = (abs(c - y0) < 0.6 or abs(c - y1) < 0.6) and x0 - 0.6 <= m <= x1 + 0.6
                else:
                    on = (abs(c - x0) < 0.6 or abs(c - x1) < 0.6) and y0 - 0.6 <= m <= y1 + 0.6
                if on:
                    best = max(best, _room_h(r))
            return best

        def emit(pieces, story, kind):
            rooms_h = story_rooms(story)
            groups = {0.0: pieces}
            if rooms_h:
                groups = {}
                for pc in pieces:
                    groups.setdefault(piece_h(pc, rooms_h), set()).add(pc)
            for h_in, group in sorted(groups.items()):
                for a, b in self._merge_pieces(group):
                    w = {'type': 'wall', 'x1': a[0], 'y1': a[1],
                         'x2': b[0], 'y2': b[1], '_wkind': kind, '_derived': True}
                    if story != 1:
                        w['_story'] = story
                    if h_in:
                        w['height_in'] = h_in
                    out.append(w)

        def grid(boxes):
            xs = sorted({round(v, 2) for b in boxes for v in (b[0], b[2])})
            ys = sorted({round(v, 2) for b in boxes for v in (b[1], b[3])})
            return xs, ys

        def allowance(story, rooms):
            """Partition allowance for a floor of entered rows (no positions):
            12 ft pieces kept apart from the plan (their own stud count)."""
            if not rooms or not all(r.get('_synth') for r in rooms):
                return
            area = sum(self._floor_area([r]) for r in rooms)
            lf = round(area * self._PARTITION_LF_PER_SF)
            i = 0
            while lf > 0.5:
                piece = min(12.0, lf)
                y = 100000.0 + story * 10000.0 + i * 120.0
                w = {'type': 'wall', 'x1': -100000.0, 'y1': y,
                     'x2': -100000.0 + piece * 12.0, 'y2': y,
                     '_wkind': 'int', '_derived': True, '_allow': True}
                if story != 1:
                    w['_story'] = story
                out.append(w)
                lf -= piece
                i += 1

        foot = model['foot_rooms']
        heated = model['ground_cond']
        heat_edges = self._rect_union(heated)[2] if heated else []
        heat_perim = self._rect_union(heated)[1] if heated else 0.0
        if foot:
            boxes = [self._box(r) for r in foot]
            xs, ys = grid(boxes)
            fp = self._wall_pieces(self._rect_union(foot)[2], xs, ys)
            hp = self._wall_pieces(heat_edges, xs, ys)
            rp = set()
            for b in boxes:
                rp |= self._wall_pieces(self._rect_edges(b), xs, ys)
            emit(fp & hp, 1, 'ext')
            emit(fp - hp, 1, 'ext_unc')
            emit(hp - fp, 1, 'sep')
            emit(rp - fp - hp, 1, 'int')
            allowance(1, heated)
        for story in model['upper_set']:
            drawn = [r for r in model['upper_rooms'].get(story, [])
                     if not r.get('_synth')]
            src = drawn or heated
            if not src:
                continue
            boxes = [self._box(r) for r in src]
            ext_segs = heat_edges
            if drawn:
                bb = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                      max(b[2] for b in boxes), max(b[3] for b in boxes))
                bb_perim = 2 * ((bb[2] - bb[0]) + (bb[3] - bb[1])) / 12.0
                if bb_perim < heat_perim or not heat_perim:
                    ext_segs = self._rect_edges(bb)
                    boxes.append(bb)
            if not ext_segs:
                ext_segs = self._rect_union(src)[2]
            xs, ys = grid(boxes + [(a[0], a[1], b[0], b[1]) for a, b in ext_segs])
            ep = self._wall_pieces(ext_segs, xs, ys)
            rp = set()
            for b in [self._box(r) for r in src]:
                rp |= self._wall_pieces(self._rect_edges(b), xs, ys)
            emit(ep, story, 'ext')
            emit(rp - ep, story, 'int')
            allowance(story, model['upper_rooms'].get(story) or src)
        return out

    def _seg_covers(self, seg_w: dict, w: dict, tol: float = 6.0) -> bool:
        """True when wall w lies on the derived wall seg_w."""
        a, b = self._wall_pts(seg_w)
        p, q = self._wall_pts(w)
        return (self._dist_point_seg(p[0], p[1], a, b) <= tol
                and self._dist_point_seg(q[0], q[1], a, b) <= tol)

    def _walls_with_rooms(self, drawn: list[dict], model: dict,
                          ceiling_in: float | None = None,
                          partial: set | None = None,
                          stud_size: str | None = None):
        """Drawing path: the walls to take off when rooms are drawn.

        Drawn walls that already cover the room outline (90 % or more) are
        the walls, each tagged with its kind. Otherwise the walls come from
        the rooms and a drawn wall is added only when it is not already one
        of them and sits inside the building (a partition)."""
        derived = self._walls_from_rooms(model)
        ext = [d for d in derived if d['_wkind'] in self._EXTERIOR_KINDS]
        if not ext:
            return None
        total = covered = 0.0
        for d in ext:
            a, b = self._wall_pts(d)
            horiz = abs(a[1] - b[1]) < 0.5
            lo, hi = sorted((a[0], b[0])) if horiz else sorted((a[1], b[1]))
            line = a[1] if horiz else a[0]
            spans = []
            for w in drawn:
                p, q = self._wall_pts(w)
                if horiz and abs(p[1] - q[1]) < 0.5 and abs(p[1] - line) <= 6:
                    s, e = sorted((p[0], q[0]))
                elif not horiz and abs(p[0] - q[0]) < 0.5 and abs(p[0] - line) <= 6:
                    s, e = sorted((p[1], q[1]))
                else:
                    continue
                s, e = max(s, lo), min(e, hi)
                if e > s:
                    spans.append((s, e))
            spans.sort()
            run_end = lo
            for s, e in spans:
                if e > run_end:
                    covered += e - max(s, run_end)
                    run_end = e
            total += hi - lo
        if total > 0 and covered / total >= 0.9:
            tagged = []
            for w in drawn:
                hit = next((d for d in derived if self._seg_covers(d, w)), None)
                tagged.append(dict(w, _wkind=hit['_wkind'] if hit else 'int'))
            return tagged
        boxes = [self._box(r) for r in model['foot_rooms']]
        for rooms in model['upper_rooms'].values():
            boxes.extend(self._box(r) for r in rooms)
        out = list(derived)
        # A drawn wall that is the room's own wall keeps its port1 finish
        # keys on the rebuilt wall (qb-port1). Its height_in (qb-port1c) and
        # thickness_in (qb-port1d) apply only to the length it covers. None of
        # these keys on an old drawing.
        copy_keys = tuple(k for k in self._FINISH_KEYS if k != 'thickness_in')
        for w in drawn:
            if any(k in w for k in copy_keys):
                for i, d in enumerate(out):
                    if (not any(k in d for k in copy_keys if k in w)
                            and self._seg_covers(d, w)):
                        out[i] = dict(d, **{k: w[k] for k in copy_keys
                                            if k in w})
        out = self._apply_drawn_segments(out, drawn, ceiling_in,
                                         partial=partial, stud_size=stud_size)
        out = self._tag_wainscot_off(out, drawn)
        for w in drawn:
            if any(self._seg_covers(d, w) for d in derived):
                continue
            p, q = self._wall_pts(w)
            mx, my = (p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0
            if any(b[0] - 6 <= mx <= b[2] + 6 and b[1] - 6 <= my <= b[3] + 6
                   for b in boxes):
                out.append(dict(w, _wkind='int'))
        return out

    _JOIST_DEPTH_IN = {'2x6': 5.5, '2x8': 7.25, '2x10': 9.25, '2x12': 11.25}

    def _shell_outline(self, model: dict, settings: EstimatorSettings):
        """(shell_lf, outline walls, band_sqft) of the complete envelope.

        1st floor: the enclosed footprint (house plus garage). An upper
        floor drawn in place: the box around its rooms, never more than the
        heated footprint. An upper floor that is not drawn, or entered rows
        with no position: the heated footprint. Porches and decks are not
        shell. The band is the rim joist plus subfloor at every framed floor
        line, which the siding also covers (none under a slab 1st floor)."""
        _area, perim, edges = self._rect_union(model['foot_rooms'])
        total = perim
        segs = list(edges)
        out_c, in_c = self._union_corners(model['foot_rooms'])
        heated_c = (self._union_corners(model['ground_cond'])
                    if model['ground_cond'] else (0, 0))
        heated_perim, heated_edges = 0.0, []
        if model['ground_cond']:
            _a, heated_perim, heated_edges = self._rect_union(model['ground_cond'])
        depth_ft = (self._JOIST_DEPTH_IN.get(str(settings.joist_size), 9.25) + 0.75) / 12.0
        band_lf = heated_perim if settings.foundation_type != 'slab' else 0.0
        # GC P1-H8: the 1st-floor band also covers the 1-1/2" sill plate.
        sill_sf = band_lf * self._PLATE_IN / 12.0
        for story in model['upper_set']:
            up_perim, up_edges = heated_perim, heated_edges
            up_c = heated_c
            drawn = [r for r in model['upper_rooms'].get(story, [])
                     if not r.get('_synth')]
            if drawn:
                boxes = [self._box(r) for r in drawn]
                x0 = min(b[0] for b in boxes)
                y0 = min(b[1] for b in boxes)
                x1 = max(b[2] for b in boxes)
                y1 = max(b[3] for b in boxes)
                box_perim = 2 * ((x1 - x0) + (y1 - y0)) / 12.0
                if box_perim < heated_perim or not heated_perim:
                    up_perim = box_perim
                    up_edges = [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)),
                                ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
                    up_c = (4, 0)
            total += up_perim
            segs.extend(up_edges)
            band_lf += up_perim
            out_c += up_c[0]
            in_c += up_c[1]
        walls = [{'type': 'wall', 'x1': a[0], 'y1': a[1], 'x2': b[0], 'y2': b[1]}
                 for a, b in segs]
        # 4th item: (outside, inside) corners of the shell, every floor.
        return total, walls, band_lf * depth_ft + sill_sf, (out_c, in_c)

    @classmethod
    def _union_corners(cls, rects: list[dict]) -> tuple[int, int]:
        """(outside, inside) corners of the outline of room rectangles.

        A grid point with one of its four quarters inside the rooms is an
        outside corner; three quarters inside is an inside (re-entrant)
        corner; two quarters across a diagonal are two outside corners."""
        boxes = []
        for r in rects:
            x0, y0, x1, y1 = cls._box(r)
            if x1 - x0 > 0.5 and y1 - y0 > 0.5:
                boxes.append((x0, y0, x1, y1))
        if not boxes:
            return 0, 0
        xs = sorted({round(b[0], 2) for b in boxes} | {round(b[2], 2) for b in boxes})
        ys = sorted({round(b[1], 2) for b in boxes} | {round(b[3], 2) for b in boxes})

        def inside(px, py):
            return any(b[0] < px < b[2] and b[1] < py < b[3] for b in boxes)

        out_c = in_c = 0
        e = 0.25
        for x in xs:
            for y in ys:
                q = [inside(x - e, y - e), inside(x + e, y - e),
                     inside(x + e, y + e), inside(x - e, y + e)]
                k = sum(q)
                if k == 1:
                    out_c += 1
                elif k == 3:
                    in_c += 1
                elif k == 2 and q[0] == q[2]:
                    out_c += 2
        return out_c, in_c

    def _regions_for_rooms(self, rooms: list[dict]) -> list[dict]:
        """Floor framing rectangles: one box when the rooms fill it, else one per room."""
        boxes = [self._box(r) for r in rooms]
        boxes = [b for b in boxes if b[2] - b[0] > 1 and b[3] - b[1] > 1]
        if not boxes:
            return []
        x0 = min(b[0] for b in boxes)
        y0 = min(b[1] for b in boxes)
        x1 = max(b[2] for b in boxes)
        y1 = max(b[3] for b in boxes)
        union = self._rect_union(rooms)[0] * 144.0
        if union >= 0.98 * (x1 - x0) * (y1 - y0):
            return [{'x': x0, 'y': y0, 'w': x1 - x0, 'h': y1 - y0, 'spacing': 16}]
        return [{'x': b[0], 'y': b[1], 'w': b[2] - b[0], 'h': b[3] - b[1],
                 'spacing': 16} for b in boxes]

    def _roof_masses(self, foot_rooms: list[dict], classify: bool) -> list[dict]:
        """Roof framing rectangles. The heated house and the garage are each
        one roof when their rooms fill a rectangle; anything else keeps the
        single box over all of them (the older behaviour)."""
        if not classify or len(foot_rooms) < 2:
            return []
        groups: dict = {}
        for r in foot_rooms:
            groups.setdefault(self._room_kind(r, True), []).append(r)
        if len(groups) < 2:
            return []
        masses = []
        for kind in ('conditioned', 'garage'):
            rooms = groups.get(kind)
            if not rooms:
                continue
            boxes = [self._box(r) for r in rooms]
            x0 = min(b[0] for b in boxes)
            y0 = min(b[1] for b in boxes)
            x1 = max(b[2] for b in boxes)
            y1 = max(b[3] for b in boxes)
            area = self._rect_union(rooms)[0] * 144.0
            if area < 0.98 * (x1 - x0) * (y1 - y0):
                return []
            masses.append({'x': x0, 'y': y0, 'w': x1 - x0, 'h': y1 - y0})
        return masses

    def _drawn_roof_pieces(self, rooms: list[dict], roof_items) -> list:
        """(piece, box, room-dict for its box) for every drawn roof piece
        over these rooms; [] when ROOF_FRAME_PER_DRAWN_PIECE is off.
        Raw pieces (no clipping); _roof_piece_geoms clips them."""
        if not ROOF_FRAME_PER_DRAWN_PIECE or not rooms or not roof_items:
            return []
        boxes = [self._box(r) for r in rooms]
        mx0 = min(b[0] for b in boxes); my0 = min(b[1] for b in boxes)
        mx1 = max(b[2] for b in boxes); my1 = max(b[3] for b in boxes)
        pieces = []
        for rf in roof_items:
            if not isinstance(rf, dict):
                continue
            try:
                x0, y0, x1, y1 = self._box(rf)
            except Exception:
                continue
            if x1 - x0 <= 12 or y1 - y0 <= 12:
                continue
            if min(x1, mx1) - max(x0, mx0) <= 0 or min(y1, my1) - max(y0, my0) <= 0:
                continue
            box = {'type': 'room', 'x': x0, 'y': y0, 'w': x1 - x0, 'h': y1 - y0,
                   'label': rf.get('label') or 'roof piece'}
            pieces.append((rf, (x0, y0, x1, y1), box))
        return pieces

    _PIECE_TOL_IN = 3.0

    @staticmethod
    def _room_story(r) -> int:
        raw = r.get('_story', 1) if isinstance(r, dict) else 1
        try:
            return int(raw) if raw not in (None, '') else 1
        except (TypeError, ValueError):
            return 1

    def _piece_under_rooms(self, g: dict, rooms, scene_items) -> list:
        """Rooms whose ceiling is this clipped roof piece: centre inside the
        piece, the top story there (a room under another story's room is
        dropped: its ceiling is that floor), cut to the piece box. Rooms are
        drawn wall to wall, so the joists sit inside the bearing walls, never
        on the overhang; a piece with no room under it (a porch strip) has
        none and so no ties (owner 3:14 PM, Wren gate 10 #1)."""
        pool, seen = [], set()
        extra = [d for d in (scene_items or [])
                 if isinstance(d, dict) and d.get('type') == 'room']
        for r in list(rooms or []) + extra:
            if not isinstance(r, dict):
                continue
            try:
                b = self._box(r)
            except Exception:
                continue
            st = self._room_story(r)
            key = (round(b[0]), round(b[1]), round(b[2]), round(b[3]), st)
            if key in seen:
                continue
            seen.add(key)
            cx, cy = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
            if g['x0'] <= cx <= g['x1'] and g['y0'] <= cy <= g['y1']:
                pool.append((r, b, st))
        under = []
        for r, b, st in pool:
            area = max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))
            covered = False
            for _r2, b2, st2 in pool:
                if st2 <= st:
                    continue
                ox = min(b[2], b2[2]) - max(b[0], b2[0])
                oy = min(b[3], b2[3]) - max(b[1], b2[1])
                if ox > 0 and oy > 0 and ox * oy >= 0.5 * area:
                    covered = True
                    break
            if covered:
                continue
            cx0, cy0 = max(b[0], g['x0']), max(b[1], g['y0'])
            cx1, cy1 = min(b[2], g['x1']), min(b[3], g['y1'])
            if (cx0, cy0, cx1, cy1) != tuple(b) and not r.get('rotation'):
                r = dict(r, x=cx0, y=cy0, w=cx1 - cx0, h=cy1 - cy0)
            under.append(r)
        return under

    def _foot_rooms_for_items(self, items, settings) -> list:
        """The takeoff's foot rooms for these items (synthesized from the
        building sections when the file has no rooms, e.g. kyles)."""
        rooms = [d for d in (items or []) if isinstance(d, dict) and d.get('type') == 'room']
        walls = [d for d in (items or []) if isinstance(d, dict) and d.get('type') == 'wall']
        classify = str(getattr(settings, 'building_type', 'building')) == 'building'
        n_stories = self._stories_count(settings)
        if not rooms:
            sections = list(getattr(settings, 'building_sections', None) or []) or [
                {'label': 'Main',
                 'width_ft': getattr(settings, 'building_width_ft', 28) or 28,
                 'length_ft': getattr(settings, 'building_length_ft', 40) or 40}]
            if walls:
                rooms = list(self._rooms_from_walls_and_sections(
                    walls, sections, classify, n_stories))
            if not rooms:
                rooms = list(self._rooms_from_sections(sections, classify, n_stories))
        return (self._building_model(rooms, walls, classify, n_stories).get('foot_rooms')
                or rooms)

    # Types with no roof covering to check.
    _NO_ROOF_TYPES = ('deck', 'pergola')

    def roof_plane_pitches(self, items, settings) -> list:
        """(plane name, pitch in rise per 12) for every roof plane the takeoff
        roofs: each drawn gable piece (both faces keep the drawn pitch, even with
        the ridge off-centre: gable_roof_geometry), every hip
        piece at its own pitch, and one 'Roof' plane at the project pitch
        where no piece is drawn. Used by the takeoff warnings and the Code
        Check low-slope rows (B4g), so the two always agree."""
        btype = str(getattr(settings, 'building_type', 'building') or 'building')
        if btype in self._NO_ROOF_TYPES:
            return []
        planes: list = []
        if btype in ('building', 'garage', 'shed'):
            roofs = [d for d in (items or [])
                     if isinstance(d, dict) and d.get('type') == 'roof']
            rooms = self._foot_rooms_for_items(items, settings)
            if not rooms:
                return []
            for g in self._roof_piece_geoms(self._drawn_roof_pieces(rooms, roofs), []):
                rf = g['rf']
                sp = self._piece_settings(settings, rf)
                _area, geo, _sides = self._piece_slope_area(g, sp)
                lab = g['label']
                if geo is None:                      # hip: one pitch all round
                    planes.append((lab, float(sp.roof_pitch or 0)))
                else:
                    planes.append((lab, geo['pitch1']))
            if planes:
                return planes
        pitch = float(getattr(settings, 'roof_pitch', 0) or 0)
        if btype == 'gazebo':
            pitch = max(pitch, 6.0)
        return [('Roof', pitch)]

    def low_slope_warnings(self, items, settings) -> list:
        """Plain low-slope warnings, one per roof plane and rule, from the
        baked-in 2024 IRC tables (irc2024_tables.low_slope_message)."""
        if not bool(getattr(settings, 'include_roofing', True)):
            return []
        mat = roof_material_of(settings)
        out: list = []
        for plane, pitch in self.roof_plane_pitches(items, settings):
            msg = _T.low_slope_message(plane, mat, pitch)
            if msg and msg not in out:
                out.append(msg)
        return out

    def piece_ceiling_joist_lines(self, items, settings=None):
        """Ceiling joists of the per-drawn-piece roof, as the takeoff lists
        them, for the 3D view: per job {'box', 'along_y', 'offsets', 'lap',
        'rf'} (box = the room cut to its clipped piece, wall to wall).
        None when the roof is not framed per piece or is not stick framed
        (the 3D view keeps its own chords then)."""
        from roof_hardware_data import truss_stations_in
        s = settings or EstimatorSettings()
        if str(getattr(s, 'roof_framing', 'stick') or 'stick') != 'stick':
            return None
        roofs = [d for d in (items or []) if isinstance(d, dict) and d.get('type') == 'roof']
        rooms = self._foot_rooms_for_items(items, s)
        classify = str(getattr(s, 'building_type', 'building')) == 'building'
        if not self._roof_piece_mode(rooms, classify, roofs):
            return None
        out = []
        if bool(getattr(s, 'cathedral_ceiling', False)):
            return out
        r_sp = float(s.rafter_spacing or 16)
        lap = float(CEILING_JOIST_LAP_PAST_CENTER_FT) * 12.0
        for g in self._roof_piece_geoms(self._drawn_roof_pieces(rooms, roofs), []):
            rf = g['rf']
            under = self._piece_under_rooms(g, rooms, items)
            if not under:
                continue
            sp = self._piece_settings(s, rf)
            w, h = (g['x1'] - g['x0']) / 12.0, (g['y1'] - g['y0']) / 12.0
            if self._stick_roof_is_hip(sp, [rf]):
                along_y = w <= h
                span, length = min(w, h), max(w, h)
            else:
                rdg = str(rf.get('ridge') or '').lower()
                if rdg not in ('x', 'y'):
                    rdg = 'y' if self.ridge_along_y(w, h) else 'x'
                along_y = rdg != 'x'
                span, length = (h, w) if rdg == 'x' else (w, h)
            for _js, j_eave, r in self._ceiling_joist_jobs(
                    under, span, length, along_y, short_way=True):
                if r is None:
                    continue
                out.append({'box': tuple(float(v) for v in self._box(r)),
                            'along_y': bool(r.get('_joist_along_y', along_y)),
                            'offsets': truss_stations_in(j_eave * 12.0, r_sp),
                            'lap': lap, 'rf': rf,
                            'single': ceiling_joist_single_stock_ft(_js) is not None,
                            'plate_in': self._piece_plate_for(g, s)})
        return out

    def piece_roof_frame_layout(self, items, settings=None):
        """Stick framing of each clipped drawn roof piece, as the takeoff
        lists it (no waste boards), for the 3D view (owner 3:44 PM).

        None when the roof is not framed per piece or is not stick framed
        (the 3D view keeps its existing single-piece / plane path).
        Each entry is a dict: kind 'gable'|'hip', box, plate_in, pitch,
        ov_in, ext, ridge, ridge_at, label, rf, spacing, counts, plus
        stations / runs (gable) or hip_layout (hip) and a ridge_plan."""
        from roof_hardware_data import truss_stations_in
        s = settings or EstimatorSettings()
        if str(getattr(s, 'roof_framing', 'stick') or 'stick') != 'stick':
            return None
        roofs = [d for d in (items or []) if isinstance(d, dict) and d.get('type') == 'roof']
        rooms = self._foot_rooms_for_items(items, s)
        classify = str(getattr(s, 'building_type', 'building')) == 'building'
        if not self._roof_piece_mode(rooms, classify, roofs):
            return None
        out = []
        for g in self._roof_piece_geoms(self._drawn_roof_pieces(rooms, roofs), []):
            out.append(self._piece_frame_entry(g, s, items))
        return out

    def _piece_plate_in(self, rf, settings) -> float:
        plate = None
        try:
            if rf.get('plate_in') not in (None, ''):
                plate = float(rf.get('plate_in'))
        except (TypeError, ValueError):
            plate = None
        if plate is not None:
            return plate
        wall_h = float(getattr(settings, 'wall_height_in', 0) or 0)
        if wall_h <= 0:
            wall_h = float(getattr(settings, 'ceiling_ht_ft', 8) or 8) * 12.0
        st = self._room_story(rf) if isinstance(rf, dict) else 1
        return 0.0 if st == 0 else max(1, st) * wall_h

    def _piece_plate_for(self, g: dict, settings):
        '''Plate height (in) of a clipped piece: its own plate_in, else the
        plate of the touching piece (plate_guess), else the story default.'''
        rf = g['rf']
        plate = self._piece_plate_in(rf, settings)
        if rf.get('plate_in') in (None, '') and g.get('plate_guess') is not None:
            plate = float(g['plate_guess'])
        return plate

    def _piece_bearing(self, g: dict, has_walls: bool, scene_items) -> dict:
        """Which sides of a clipped piece bear on a drawn member (a wall
        along it, or posts carrying a beam along it). A piece with rooms
        under it bears on their plates on every side. A piece with none (the
        porch strip) bears only where a wall or a post line runs along the
        side (owner 4:20 PM, ties follow the bearing)."""
        if has_walls:
            return {sd: True for sd in ('x0', 'x1', 'y0', 'y1')}
        tol = 6.0
        out = {}
        for sd in ('x0', 'x1', 'y0', 'y1'):
            axis_x = sd[0] == 'x'              # a vertical side at x = c
            c = g[sd]
            lo, hi = (g['y0'], g['y1']) if axis_x else (g['x0'], g['x1'])
            need = 0.5 * (hi - lo)
            cov = 0.0
            posts = []
            for d in scene_items or []:
                if not isinstance(d, dict):
                    continue
                t = d.get('type')
                if t == 'wall':
                    if d.get('bearing') is False:
                        continue
                    try:
                        x1, y1 = float(d.get('x1')), float(d.get('y1'))
                        x2, y2 = float(d.get('x2')), float(d.get('y2'))
                    except (TypeError, ValueError):
                        continue
                    u1, v1, u2, v2 = (y1, x1, y2, x2) if axis_x else (x1, y1, x2, y2)
                    if abs(v1 - c) <= tol and abs(v2 - c) <= tol:
                        cov += max(0.0, min(hi, max(u1, u2)) - max(lo, min(u1, u2)))
                elif t == 'post':
                    try:
                        px, py = float(d.get('x')), float(d.get('y'))
                    except (TypeError, ValueError):
                        continue
                    u, v = (py, px) if axis_x else (px, py)
                    if abs(v - c) <= tol and lo - tol <= u <= hi + tol:
                        posts.append(u)
            if len(posts) >= 2:
                cov = max(cov, max(posts) - min(posts))
            out[sd] = cov >= need - 1e-6 and need > 0
        return out

    @staticmethod
    def _dist_point_to_seg(px, py, x1, y1, x2, y2) -> float:
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        if L2 < 1e-12:
            return math.hypot(px - x1, py - y1)
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
        return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

    def _point_on_bearing(self, x, y, scene_items, tol: float = 6.0) -> bool:
        """True when a wall, post or beam is drawn under (x, y) (plan inches).

        Used so an end truss that lands on a wing wall is clipped even when
        the rest of that eave has no plate (GC 11:30 PM CT Dec 6 2026).
        """
        for d in scene_items or []:
            if not isinstance(d, dict):
                continue
            t = d.get('type')
            if t == 'wall':
                if d.get('bearing') is False:
                    continue
                try:
                    x1, y1 = float(d.get('x1')), float(d.get('y1'))
                    x2, y2 = float(d.get('x2')), float(d.get('y2'))
                except (TypeError, ValueError):
                    continue
                if self._dist_point_to_seg(x, y, x1, y1, x2, y2) <= tol:
                    return True
            elif t == 'post':
                try:
                    px, py = float(d.get('x')), float(d.get('y'))
                except (TypeError, ValueError):
                    continue
                if math.hypot(px - x, py - y) <= tol:
                    return True
            elif t == 'beam':
                try:
                    x1, y1 = float(d.get('x1', d.get('x'))), float(d.get('y1', d.get('y')))
                    x2, y2 = float(d.get('x2', x1)), float(d.get('y2', y1))
                except (TypeError, ValueError):
                    continue
                if self._dist_point_to_seg(x, y, x1, y1, x2, y2) <= tol:
                    return True
        return False

    def _piece_tie_points(self, entry: dict) -> list:
        """Hurricane-tie points of a framed piece, one per rafter at its
        plate bearing: [(x, y, wall_at_x, sides)], the takeoff's own rafter
        stations. sides = the box sides the rafter bears on; a tie is counted
        only where one of them bears (entry['bearing']). The 3D view draws
        exactly these points."""
        x0, y0, x1, y1 = entry['box']
        bear = entry.get('bearing') or {sd: True for sd in ('x0', 'x1', 'y0', 'y1')}
        pts = []

        def add(x, y, wall_at_x, *sides):
            if any(bear.get(sd, True) for sd in sides):
                pts.append((x, y, wall_at_x, sides))

        if entry['kind'] == 'gable':
            if entry['ridge'] == 'x':
                for off in entry['stations']:
                    add(x0 + off, y0, False, 'y0')
                    add(x0 + off, y1, False, 'y1')
            else:
                for off in entry['stations']:
                    add(x0, y0 + off, True, 'x0')
                    add(x1, y0 + off, True, 'x1')
            return pts
        lay = entry['hip_layout']
        W, L, half = lay['W'], lay['L'], lay['W'] / 2.0
        along_y = (x1 - x0) <= (y1 - y0)
        a_sides = ('x0', 'x1') if along_y else ('y0', 'y1')
        b_sides = ('y0', 'y1') if along_y else ('x0', 'x1')

        def world(a, b):
            return (x0 + a, y0 + b) if along_y else (x0 + b, y0 + a)

        def aside(a):
            return a_sides[0] if a < 1.0 else a_sides[1]

        def bside(b):
            return b_sides[0] if b < 1.0 else b_sides[1]

        def on_a(a, b):                       # rafter bears on the a-side plate
            x, y = world(a, b)
            add(x, y, along_y, aside(a))

        def on_b(a, b):                       # rafter bears on the b-end plate
            x, y = world(a, b)
            add(x, y, not along_y, bside(b))

        for off in lay['commons']:
            b = half + off
            on_a(0.0, b)
            on_a(W, b)
        on_b(half, 0.0)
        on_b(half, L)
        if lay['kings'] == 4:
            on_a(0.0, L / 2.0)
            on_a(W, L / 2.0)
        for (ca, cb, sa, sb) in ((0.0, 0.0, 1, 1), (W, 0.0, -1, 1),
                                 (0.0, L, 1, -1), (W, L, -1, -1)):
            x, y = world(ca, cb)
            add(x, y, not along_y, aside(ca), bside(cb))      # hip, at the corner
            for jx in lay['jacks']:
                jx = min(jx, half)
                on_a(ca, cb + sb * jx)
                on_b(ca + sa * jx, cb)
        return pts

    def _piece_frame_entry(self, g: dict, settings, scene_items) -> dict:
        from roof_hardware_data import truss_stations_in
        rf = g['rf']
        sp = self._piece_settings(settings, rf)
        pitch = float(sp.roof_pitch or 0)
        ov = float(sp.rafter_overhang_ft or 0)
        r_sp = float(sp.rafter_spacing or 16)
        w, h = (g['x1'] - g['x0']) / 12.0, (g['y1'] - g['y0']) / 12.0
        hip = self._stick_roof_is_hip(sp, [rf])
        rdg = str(rf.get('ridge') or '').lower()
        if rdg not in ('x', 'y'):
            rdg = 'y' if (hip and w <= h) or (not hip and self.ridge_along_y(w, h)) else 'x'
        ridge_x = rdg == 'x'
        t = 0.5 if hip else self._piece_ridge_at(rf)
        plate = self._piece_plate_in(rf, settings)
        if rf.get('plate_in') in (None, '') and g.get('plate_guess') is not None:
            plate = float(g['plate_guess'])
        drawn = [d for d in (scene_items or [])
                 if isinstance(d, dict) and d.get('type') == 'room']
        under = self._piece_under_rooms(
            g, drawn or self._foot_rooms_for_items(scene_items, settings),
            scene_items)
        e = g['ext']
        entry = {
            'kind': 'hip' if hip else 'gable',
            'box': (float(g['x0']), float(g['y0']), float(g['x1']), float(g['y1'])),
            'plate_in': plate, 'pitch': pitch, 'ov_in': ov * 12.0,
            'ext': dict(e), 'ridge': rdg, 'ridge_at': t,
            'label': g['label'], 'rf': rf, 'spacing': r_sp,
            'has_walls': bool(under),
            'bearing': self._piece_bearing(g, bool(under), scene_items),
        }
        if hip:
            W, L = min(w, h), max(w, h)
            ridge_h = max(0.0, L - W)
            per_side = station_count(ridge_h * 12, r_sp) if ridge_h > 0 else 0   # ceil(L/s)+1 (B4-7)
            jacks = []
            i = 1
            while i * r_sp / 12.0 < (W / 2.0) - 1e-6:
                jacks.append(i * r_sp)
                i += 1
            lay = {'W': W * 12.0, 'L': L * 12.0, 'ridge': ridge_h * 12.0,
                   'commons': [j * r_sp for j in range(per_side)],
                   'kings': 2 if ridge_h > 0 else 4, 'hips': 4, 'jacks': jacks,
                   'spacing': r_sp}
            along_x = w >= h
            if along_x:
                line, a, b = (g['y0'] + g['y1']) / 2.0, g['x0'] + W * 6, g['x1'] - W * 6
            else:
                line, a, b = (g['x0'] + g['x1']) / 2.0, g['y0'] + W * 6, g['y1'] - W * 6
            sup = self._ridge_supports(scene_items, along_x, line, a, b)
            ridge_ft = max(0.0, L - W)
            pcs, _j = lvl_splice_plan(ridge_ft, sup) if ridge_ft else ([], [])
            n_com = len(lay['commons']) * 2 + int(lay['kings'])
            n_jack = len(lay['jacks']) * 8
            entry.update({
                'hip_layout': lay, 'along_x': along_x,
                'run_ft': W / 2.0, 'ridge_ft': ridge_ft, 'ridge_pcs': pcs,
                'supports': list(sup),
                'counts': {'rafter': n_com, 'hip_rafter': 4,
                           'jack_rafter': n_jack, 'ridge_beam': len(pcs)},
            })
            entry['tie_points'] = self._piece_tie_points(entry)
            return entry
        span, length = (h, w) if ridge_x else (w, h)
        run1, run2 = span * t, span * (1 - t)
        e1, e2 = (e['y0'], e['y1']) if ridge_x else (e['x0'], e['x1'])
        k1, k2 = (e['x0'], e['x1']) if ridge_x else (e['y0'], e['y1'])
        stations = truss_stations_in(length * 12.0, r_sp)
        ridge_ft = length + ov * (int(bool(k1)) + int(bool(k2)))
        if ridge_x:
            line = g['y0'] + t * (g['y1'] - g['y0'])
            a, b = g['x0'] - ov * 12 * int(bool(k1)), g['x1'] + ov * 12 * int(bool(k2))
        else:
            line = g['x0'] + t * (g['x1'] - g['x0'])
            a, b = g['y0'] - ov * 12 * int(bool(k1)), g['y1'] + ov * 12 * int(bool(k2))
        sup = self._ridge_supports(scene_items, ridge_x, line, a, b)
        pcs, _j = lvl_splice_plan(ridge_ft, sup) if ridge_ft else ([], [])
        n = len(stations)
        geo = gable_roof_geometry(span, t, pitch, ov * int(bool(e1)),
                                  ov * int(bool(e2)))
        entry.update({
            'rise_in': geo['rise'] * 12.0, 'pitch1': geo['pitch1'],
            'pitch2': geo['pitch2'],
            'eave_in1': geo['eave_rise1'] * 12.0,
            'eave_in2': geo['eave_rise2'] * 12.0,
            'stations': stations, 'run1_in': run1 * 12.0, 'run2_in': run2 * 12.0,
            'eave1': bool(e1), 'eave2': bool(e2), 'rake1': bool(k1), 'rake2': bool(k2),
            'ridge_ft': ridge_ft, 'ridge_pcs': pcs, 'supports': list(sup),
            'counts': {'rafter': 2 * n, 'hip_rafter': 0, 'jack_rafter': 0,
                       'ridge_beam': len(pcs)},
        })
        entry['tie_points'] = self._piece_tie_points(entry)
        return entry

    def _roof_piece_geoms(self, pieces: list, warnings: list) -> list:
        """Clip raw drawn roof pieces so nothing is framed or sheathed twice
        (GC-check-INTEG-f101ca4 #3).

        - A piece lying (>= 95 %) inside another is a nested roof: dropped.
        - A piece that overlaps another across its full width or depth is cut
          back to the other's edge.
        - Any other overlap stays and gets a warning.
        Then each side is exterior unless another piece abuts it along at
        least half its length; overhang only goes on exterior sides.
        Returns dicts: rf, x0, y0, x1, y1, label, ext {'x0','x1','y0','y1'}.
        """
        tol = self._PIECE_TOL_IN
        items = []
        for idx, (rf, (x0, y0, x1, y1), _box) in enumerate(pieces):
            lab = str(rf.get('label') or '') or (
                f'unlabelled {(x1 - x0) / 12:.0f}x{(y1 - y0) / 12:.0f} ft roof piece')
            items.append({'rf': rf, 'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1,
                          'label': lab, 'area': (x1 - x0) * (y1 - y0)})
        # Two pieces with one label (kyle2's two "Main roof" wings) get
        # "(1 of 2)" etc. in drawing order, so every warning names one piece.
        by_lab = {}
        for g in items:
            by_lab.setdefault(g['label'], []).append(g)
        for lab, gs in by_lab.items():
            if len(gs) > 1:
                gs.sort(key=lambda g: (g['x0'], g['y0']))
                for n, g in enumerate(gs, 1):
                    g['label'] = f'{lab} ({n} of {len(gs)})'
        items.sort(key=lambda g: -g['area'])
        kept = []
        for g in items:
            drop = False
            for k in kept:
                ox = min(g['x1'], k['x1']) - max(g['x0'], k['x0'])
                oy = min(g['y1'], k['y1']) - max(g['y0'], k['y0'])
                if ox <= tol or oy <= tol:
                    continue
                if ox * oy >= 0.95 * (g['x1'] - g['x0']) * (g['y1'] - g['y0']):
                    msg = (f'Roof piece "{g["label"]}" lies inside "{k["label"]}"; '
                           f'it is not framed or sheathed again (nested roof).')
                    if msg not in warnings:
                        warnings.append(msg)
                    drop = True
                    break
                full_y = g['y0'] >= k['y0'] - tol and g['y1'] <= k['y1'] + tol
                full_x = g['x0'] >= k['x0'] - tol and g['x1'] <= k['x1'] + tol
                if full_y and g['x0'] < k['x0'] < g['x1'] <= k['x1'] + tol:
                    g['x1'] = k['x0']
                elif full_y and k['x0'] - tol <= g['x0'] < k['x1'] < g['x1']:
                    g['x0'] = k['x1']
                elif full_x and g['y0'] < k['y0'] < g['y1'] <= k['y1'] + tol:
                    g['y1'] = k['y0']
                elif full_x and k['y0'] - tol <= g['y0'] < k['y1'] < g['y1']:
                    g['y0'] = k['y1']
                else:
                    msg = (f'Roof pieces "{g["label"]}" and "{k["label"]}" overlap; '
                           f'the overlap is framed twice. Check the drawing.')
                    if msg not in warnings:
                        warnings.append(msg)
            if not drop and g['x1'] - g['x0'] > 12 and g['y1'] - g['y0'] > 12:
                kept.append(g)
        def _share_z(rf):
            try:
                if rf.get('plate_in') not in (None, ''):
                    return float(rf.get('plate_in')), int(rf.get('_story') or 1)
            except (TypeError, ValueError):
                pass
            try:
                st = int(rf.get('_story') or 1)
            except (TypeError, ValueError):
                st = 1
            return None, st

        def _same_height(a, b, ztol=1.0):
            """Shared-edge test: both pieces meet at the same plate height
            (within an inch). An upper roof over a lower one keeps its
            overhang (GC-check-INTEG-27c34f1 #3)."""
            pa, sa = _share_z(a['rf']); pb, sb = _share_z(b['rf'])
            if pa is not None and pb is not None:
                return abs(pa - pb) <= ztol
            return sa == sb

        def _is_taller(a, b, ztol=1.0):
            """True when a sits above b. A lower piece that only abuts a
            taller roof in plan dies into the upper wall, so that lower
            edge is not an eave. The taller edge stays exterior."""
            pa, sa = _share_z(a['rf']); pb, sb = _share_z(b['rf'])
            if pa is not None and pb is not None:
                return pa > pb + ztol
            return sa > sb

        for g in kept:
            ext = {}
            for side in ('x0', 'x1', 'y0', 'y1'):
                axis_x = side[0] == 'x'
                c = g[side]
                lo, hi = (g['y0'], g['y1']) if axis_x else (g['x0'], g['x1'])
                opp = ('x1' if side == 'x0' else 'x0') if axis_x else \
                      ('y1' if side == 'y0' else 'y0')
                cov = 0.0
                for k in kept:
                    if k is g or abs(k[opp] - c) > tol:
                        continue
                    # Same-height: a shared roof edge. Taller neighbor:
                    # this lower edge dies into a wall (not an eave).
                    # A lower neighbor does not hide this taller eave.
                    if not _same_height(g, k) and not _is_taller(k, g):
                        continue
                    klo, khi = (k['y0'], k['y1']) if axis_x else (k['x0'], k['x1'])
                    cov += max(0.0, min(hi, khi) - max(lo, klo))
                    if min(hi, khi) - max(lo, klo) > 0:
                        g.setdefault('cov_iv', {}).setdefault(side, []).append(
                            (max(lo, klo), min(hi, khi)))
                ext[side] = cov < 0.5 * (hi - lo)
            g['ext'] = ext
        # A piece with no drawn plate (the porch strip) sits at the plate of
        # a same-story piece it touches, not the default wall height.
        for g in kept:
            rf = g['rf']
            if rf.get('plate_in') not in (None, ''):
                continue
            sg = _share_z(rf)[1]
            for k in kept:
                if k is g or k['rf'].get('plate_in') in (None, ''):
                    continue
                if _share_z(k['rf'])[1] != sg:
                    continue
                if (min(g['x1'], k['x1']) - max(g['x0'], k['x0']) >= -tol
                        and min(g['y1'], k['y1']) - max(g['y0'], k['y0']) >= -tol):
                    try:
                        g['plate_guess'] = float(k['rf'].get('plate_in'))
                    except (TypeError, ValueError):
                        pass
                    break
        return kept

    @staticmethod
    def _piece_settings(settings: EstimatorSettings, rf: dict) -> EstimatorSettings:
        """The piece's drawn pitch and overhang; the project values when the
        piece has none (GC #4). The project overhang already carries the
        legacy 24 in. for an old file with no saved overhang."""
        kw = {}
        try:
            p = float(rf.get('pitch'))
            if p > 0:
                kw['roof_pitch'] = p
        except (TypeError, ValueError):
            pass
        try:
            if rf.get('overhang_in') is not None:
                ov = float(rf.get('overhang_in'))
                if ov >= 0:
                    kw['rafter_overhang_ft'] = ov / 12.0
        except (TypeError, ValueError):
            pass
        return replace(settings, **kw) if kw else settings

    @staticmethod
    def _piece_ridge_at(rf: dict) -> float:
        raw = rf.get('ridge_at')
        try:
            t = 0.5 if raw in (None, '') else float(raw)
        except (TypeError, ValueError):
            t = 0.5
        return min(0.92, max(0.08, t))

    def _ridge_supports(self, scene_items, along_x: bool, line: float,
                        a: float, b: float) -> list:
        """Positions (ft from a) of posts and bearing walls under a ridge line
        running along X (along_x) at y = line from x = a to b (or along Y at
        x = line), plan inches. Walls crossing the line, walls lying under
        it (sampled every 6 in.), and posts within 6 in. of it."""
        out = []
        for d in scene_items or []:
            if not isinstance(d, dict):
                continue
            t = d.get('type')
            if t == 'wall':
                try:
                    x1, y1 = float(d.get('x1')), float(d.get('y1'))
                    x2, y2 = float(d.get('x2')), float(d.get('y2'))
                except (TypeError, ValueError):
                    continue
                u1, v1, u2, v2 = (x1, y1, x2, y2) if along_x else (y1, x1, y2, x2)
                if abs(v1 - line) <= 3 and abs(v2 - line) <= 3:
                    lo, hi = sorted((u1, u2))
                    u = lo
                    while u <= hi + 1e-6:
                        if a < u < b:
                            out.append((u - a) / 12.0)
                        u += 6.0
                elif (v1 - line) * (v2 - line) < 0:
                    u = u1 + (u2 - u1) * (line - v1) / (v2 - v1)
                    if a < u < b:
                        out.append((u - a) / 12.0)
            elif t == 'post':
                try:
                    px, py = float(d.get('x')), float(d.get('y'))
                except (TypeError, ValueError):
                    continue
                u, v = (px, py) if along_x else (py, px)
                if abs(v - line) <= 6 and a < u < b:
                    out.append((u - a) / 12.0)
        return sorted(out)

    def _add_lvl_spliced(self, report: MaterialReport, ridge_ft: float,
                         supports, label: str, why: list) -> None:
        """LVL ridge pieces with the joints on posts/bearing where they exist,
        else a warning per joint (GC-check-INTEG-f101ca4 #2)."""
        pcs, joints = lvl_splice_plan(ridge_ft, supports)
        on = [j for j, ok in joints if ok]
        off = [j for j, ok in joints if not ok]
        where = f' along the {label} ridge' if label else ''
        jtxt = ('; joints at ' + ', '.join(
            f'{j:.1f} ft' + (' (over post/bearing)' if ok else ' (no post/bearing)')
            for j, ok in joints)) if joints else ''
        note = (f'{ridge_ft:.0f} lf ridge{where}, engineered ridge beam (LVL), '
                f'{len(pcs)} supplier length(s) {"+".join(str(p) for p in pcs)} ft'
                f'{jtxt}; posts/bearing walls under the ridge line: '
                + (', '.join(f'{x:.1f} ft' for x in _dedupe_ft(supports)) or 'none drawn')
                + '; size by LVL supplier or licensed PE. ' + '; '.join(why))
        counts = {}
        for p in pcs:
            counts[p] = counts.get(p, 0) + 1
        for ln_ft, n in sorted(counts.items()):
            # Each piece's share leads its note, so a line merged over several
            # pieces reads e.g. "Upper roof: 1 x 8 ft; Main roof (1 of 2): 1 x 8 ft"
            # and the shares add up to the line qty (Wren gate 10, 4 pcs x 18').
            report.add(self.CAT_ROOF, f'engineered ridge beam (LVL) × {ln_ft}\'',
                       n, 'pcs', f'{label or "ridge"}: {n} x {ln_ft} ft of ' + note)
        for j in off:
            msg = f'LVL splice at {j:.1f} ft{where}: {LVL_SPLICE_WARNING}'
            if msg not in report.warnings:
                report.warnings.append(msg)

    def _piece_edges(self, g: dict, ov: float) -> dict:
        """Exterior edge runs (ft, with overhang at exterior corners) and the
        plan area with overhang on exterior sides only."""
        w = (g['x1'] - g['x0']) / 12.0
        h = (g['y1'] - g['y0']) / 12.0
        e = g['ext']
        def run(side):
            if side in ('y0', 'y1'):
                return w + ov * (e['x0'] + e['x1'])
            return h + ov * (e['y0'] + e['y1'])
        runs = {sd: run(sd) for sd in e if e[sd]}
        corners = sum(1 for a, b in (('x0', 'y0'), ('x0', 'y1'), ('x1', 'y0'), ('x1', 'y1'))
                      if e[a] and e[b])
        plan = (w * h + ov * sum((h if sd[0] == 'x' else w) for sd in e if e[sd])
                + ov * ov * corners)
        return {'w': w, 'h': h, 'runs': runs, 'plan': plan}

    def _eave_run_net(self, g: dict, side: str, run_ft: float, ov: float) -> float:
        """Eave run (ft) less the part another roof piece abuts; the overhang
        at an end that the abutting roof covers goes with it."""
        iv = sorted((g.get('cov_iv') or {}).get(side) or [])
        if not iv:
            return float(run_ft)
        axis_x = side[0] == 'x'
        lo, hi = (g['y0'], g['y1']) if axis_x else (g['x0'], g['x1'])
        tol = self._PIECE_TOL_IN
        merged = []
        for a, b in iv:
            if merged and a <= merged[-1][1] + tol:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        covered = sum(b - a for a, b in merged)
        net = run_ft - covered / 12.0
        e = g['ext']
        perp = ('y0', 'y1') if axis_x else ('x0', 'x1')
        for end_v, pside in ((lo, perp[0]), (hi, perp[1])):
            if e.get(pside) and any(a - tol <= end_v <= b + tol for a, b in merged):
                net -= ov
        return max(0.0, net)

    def _piece_slope_area(self, g: dict, sp, ed: dict | None = None):
        '''Sloped roof area of one clipped piece and its gable geometry.

        One geometry for the sheathing, the roofing and the framing
        (gable_roof_geometry): both slopes keep the drawn pitch (with the
        ridge off-centre the eave heights differ instead), each side its
        own plan area times its slope factor. Hip pieces keep one pitch. Returns
        (area_sqft, geo or None, sides) where sides lists
        (plan_sqft, slope_factor, across_ft, slope_len_in) per gable slope
        (the metal panel count across the eave and its cut length).'''
        ov = float(sp.rafter_overhang_ft or 0)
        pitch = float(sp.roof_pitch or 0)
        ed = ed or self._piece_edges(g, ov)
        rf = g['rf']
        slope_k = math.sqrt(1 + (pitch / 12.0) ** 2)
        if self._stick_roof_is_hip(sp, [rf]):
            return ed['plan'] * slope_k, None, []
        w, h = ed['w'], ed['h']
        rdg = str(rf.get('ridge') or '').lower()
        if rdg not in ('x', 'y'):
            rdg = 'y' if self.ridge_along_y(w, h) else 'x'
        ridge_x = rdg == 'x'
        span, length = (h, w) if ridge_x else (w, h)
        e = g['ext']
        e1, e2 = (e['y0'], e['y1']) if ridge_x else (e['x0'], e['x1'])
        k1, k2 = (e['x0'], e['x1']) if ridge_x else (e['y0'], e['y1'])
        t = self._piece_ridge_at(rf)
        geo = gable_roof_geometry(span, t, pitch, ov * int(bool(e1)), ov * int(bool(e2)))
        cross = length + ov * (int(bool(k1)) + int(bool(k2)))
        sides = []
        for run, fac, eave in ((geo['run1'], geo['fac1'], e1),
                               (geo['run2'], geo['fac2'], e2)):
            plan = (run + ov * int(bool(eave))) * cross
            sides.append((plan, fac, cross,
                          (run + ov * int(bool(eave))) * fac * 12.0))
        if geo['offset']:
            area = sum(pl * fc for pl, fc, _c, _s in sides)
        else:
            area = ed['plan'] * slope_k
        return area, geo, sides

    def _frame_roof_piece(self, report: MaterialReport, sched: LumberSchedule,
                          g: dict, settings: EstimatorSettings, under: list,
                          scene_items) -> float:
        """Frame one clipped drawn roof piece; return its sheathing area.

        Its own pitch, overhang (exterior sides only) and ridge position
        (ridge_at) (GC #3/#4). Gable: rafters on both sides at the drawn
        spacing, each side cut to its own run. Hip: the hip takeoff on the
        piece. A piece with no rooms under it has no ties: its ridge is an
        LVL (GC #5); a hip piece with ties warns the ridge must be
        structural unless the ceiling joists act as ties."""
        from code_tables import min_rafter, rafter_length
        rf = g['rf']
        sp = self._piece_settings(settings, rf)
        pitch = float(sp.roof_pitch or 0)
        ov = float(sp.rafter_overhang_ft or 0)
        r_sp = float(sp.rafter_spacing or 16)
        e = g['ext']
        ed = self._piece_edges(g, ov)
        w, h = ed['w'], ed['h']
        hip = self._stick_roof_is_hip(sp, [rf])
        rdg = str(rf.get('ridge') or '').lower()
        if rdg not in ('x', 'y'):
            rdg = 'y' if self.ridge_along_y(w, h) else 'x'
        ridge_x = rdg == 'x'
        span, length = (h, w) if ridge_x else (w, h)
        area, _geo_unused, _sides_unused = self._piece_slope_area(g, sp, ed)
        no_ties = not under
        global_cath = bool(getattr(sp, 'cathedral_ceiling', False))
        room_cath = any(room_ceiling_type(r) == 'cathedral' and not _room_is_open_ceiling(r)
                        for r in under if isinstance(r, dict))
        cathedral = global_cath or room_cath
        joist_cath = global_cath or no_ties
        lab = g['label']
        all_items = list(scene_items or [])
        t_drawn = self._piece_ridge_at(rf)
        t = 0.5 if hip else t_drawn
        if getattr(sp, 'roof_framing', 'stick') == 'truss':
            # Presets A and C honor the drawn ridge_at, including a hip
            # truss on a piece with an offset ridge (GC-check-INTEG-27c34f1 #5).
            # Clips only at a bearing that sits on a wall, a post line or a
            # room's plate; the others are warned like the stick ties.
            bear = self._piece_bearing(g, bool(under), scene_items)
            e_sides = ('y0', 'y1') if ridge_x else ('x0', 'x1')
            names = {'x0': 'west', 'x1': 'east', 'y0': 'north', 'y1': 'south'}
            n_bear = sum(1 for sd in e_sides if bear.get(sd))
            from roof_hardware_data import truss_stations_in
            sp_in = float(getattr(sp, 'truss_spacing_in', 24.0) or 24.0)
            stations = truss_stations_in(length * 12.0, sp_in)
            clips = 0
            bare_on = {sd: 0 for sd in e_sides}
            for off in stations:
                if ridge_x:
                    pts = (('y0', g['x0'] + off, g['y0']),
                           ('y1', g['x0'] + off, g['y1']))
                else:
                    pts = (('x0', g['x0'], g['y0'] + off),
                           ('x1', g['x1'], g['y0'] + off))
                for sd, px, py in pts:
                    if bear.get(sd) or self._point_on_bearing(px, py, scene_items):
                        clips += 1
                    else:
                        bare_on[sd] += 1
            self._calc_trusses(report, sched, span, length, sp, ridge_at=t_drawn,
                               clip_sides=n_bear, n_clips=clips)
            for sd in e_sides:
                if bare_on[sd] <= 0:
                    continue
                msg = (f'Roof piece "{lab}": the {names[sd]} edge has no drawn '
                       f'bearing wall or beam under its trusses, so no truss '
                       f'clips are counted there. Add a wall or porch beam, or '
                       f'have a PE size the support.')
                if msg not in report.warnings:
                    report.warnings.append(msg)
            return area
        species = getattr(sp, 'lumber_species', 'SP')
        if hip:
            W, L = min(w, h), max(w, h)
            r_run = W / 2.0
            size = min_rafter(r_run, r_sp, species)
            member = stick_listed_rafter_size(size)
            basis = f'drawn roof piece "{lab}", {W:.1f} ft span'
            n_raf = self._calc_hip_rafters(report, sched, w, h, r_run, basis,
                                           member, size, sp)
            along_x = w >= h
            if along_x:
                line, a, b = (g['y0'] + g['y1']) / 2.0, g['x0'] + W * 6, g['x1'] - W * 6
            else:
                line, a, b = (g['x0'] + g['x1']) / 2.0, g['y0'] + W * 6, g['y1'] - W * 6
            sup = self._ridge_supports(scene_items, along_x, line, a, b)
            self._stick_ridge_and_warnings(
                report, sched, max(0.0, L - W), r_run, sp, basis, r_sp,
                rafter_size=member, cathedral=cathedral, hip_lw=(L, W),
                splice_supports=sup, splice_label=f'"{lab}" hip',
                no_ties=no_ties)
            if not no_ties and not cathedral and L - W > 0:
                msg = (f'Hip roof piece "{lab}": the hip ridge must be a structural '
                       f'ridge beam unless the ceiling joists act as rafter ties '
                       f'(IRC R802.3, R802.3.1); confirm with the LVL supplier or a '
                       f'licensed PE.')
                if msg not in report.warnings:
                    report.warnings.append(msg)
            self._add_stick_ceiling_and_ties(
                report, sched, W, L, sp, joist_cath, rooms=under,
                scene_items=all_items, along_y=(w <= h), short_way=True,
                plate_in=self._piece_plate_for(g, settings), label=lab)
            runs = list(ed['runs'].values())
            ties = self._piece_tie_count(report, g, settings, under, scene_items,
                                         n_raf)
            self._piece_accessories(report, sched, runs, [], [], 0, n_raf, sp,
                                    'all exterior eaves (hip)', ties=ties)
            return area
        run1, run2 = span * t, span * (1 - t)
        e1, e2 = (e['y0'], e['y1']) if ridge_x else (e['x0'], e['x1'])
        k1, k2 = (e['x0'], e['x1']) if ridge_x else (e['y0'], e['y1'])
        r_run = max(run1, run2)
        size = min_rafter(r_run, r_sp, species)
        member = stick_listed_rafter_size(size)
        over_table = size not in ('2x4', '2x6', '2x8')
        # One geometry: both faces hold the drawn pitch, each face's eave
        # follows its own run (A, C and 3D read the same numbers).
        geo = gable_roof_geometry(span, t, pitch, ov * int(bool(e1)),
                                  ov * int(bool(e2)))
        s1, s2 = geo['len1'], geo['len2']
        n = station_count(length * 12, r_sp)
        basis = (f'drawn roof piece "{lab}", {span:.1f} ft span'
                 + (f', ridge at {t:.2f}' if abs(t - 0.5) > 1e-6 else ''))
        by_stock = {}
        for sl in (s1, s2):
            st = sched.round_up(sl)
            by_stock[st] = by_stock.get(st, 0) + n
        waste = float(getattr(sp, 'waste_pct', 10) or 0)
        for st, cnt in sorted(by_stock.items()):
            buy = ceil_qty(cnt * (1 + waste / 100.0) - 1e-9)
            note = (f'{cnt} rafters × {st} ft (+{waste:.0f}% waste = {buy}). IRC size '
                    f'for a {r_run:.1f} ft run '
                    f'({basis}) at {r_sp:g}" o.c. is {size}; listed as {member}.')
            if over_table:
                note += ' That run is past the rafter table. Have the rafters checked.'
            report.add(self.CAT_ROOF, f'{member} rafter × {st}\'', buy, 'pcs', note)
        ridge_ft = length + ov * (k1 + k2)
        ridge_ft += self._piece_valleys(report, sched, g, sp, scene_items, rdg,
                                        (k1, k2), (run1, run2), member, lab)
        if ridge_x:
            line = g['y0'] + t * (g['y1'] - g['y0'])
            a, b = g['x0'] - ov * 12 * k1, g['x1'] + ov * 12 * k2
        else:
            line = g['x0'] + t * (g['x1'] - g['x0'])
            a, b = g['y0'] - ov * 12 * k1, g['y1'] + ov * 12 * k2
        sup = self._ridge_supports(scene_items, ridge_x, line, a, b)
        sp_ridge = sp          # both faces hold the drawn pitch
        # Ceiling joists that run parallel to the ridge are not rafter ties:
        # the ridge has to be structural (LVL), not a board.
        ties_parallel = (not joist_cath) and self._ceiling_joists_parallel(
            under, span, length, not ridge_x, rdg, short_way=True)
        rtype = self._stick_ridge_and_warnings(
            report, sched, ridge_ft, r_run, sp_ridge, basis, r_sp, rafter_size=member,
            cathedral=cathedral, splice_supports=sup, splice_label=f'"{lab}"',
            no_ties=no_ties, ties_parallel=ties_parallel)
        self._add_stick_collar_ties(report, sched, span, length, sp,
                                    ridge_is_beam=(rtype == RIDGE_TYPE_LVL))
        self._add_stick_ceiling_and_ties(
            report, sched, span, length, sp, joist_cath, rooms=under,
            scene_items=all_items, along_y=not ridge_x, short_way=True,
            ridge_axis=rdg, plate_in=self._piece_plate_for(g, settings),
            label=lab)
        eaves = [ed['runs'][sd] for sd in ((('y0', 'y1') if ridge_x else ('x0', 'x1')))
                 if sd in ed['runs']]
        rakes, barges = [], []
        for ext_rake in (k1, k2):
            if ext_rake:
                rakes += [s1, s2]
                barges += [s1, s2]
        # GC P1-S7: lookouts at 24" along each exterior rake (incl. the
        # overhang), both rakes of a gable end.
        looks = (ceil_qty(s1 / 2.0 - 1e-9) + ceil_qty(s2 / 2.0 - 1e-9)) * (int(k1) + int(k2))
        # OWNER7 (GC-check-MERGE-ALLACC 2.4): the eave run for the downspouts is
        # net of the roof that abuts it (the ell covers x 0-20 of the main
        # south eave: 29 ft, not 50).
        for _sd in ((('y0', 'y1') if ridge_x else ('x0', 'x1'))):
            if _sd in ed['runs']:
                self._piece_eave_runs.append(self._eave_run_net(g, _sd, ed['runs'][_sd], ov))
        ties = self._piece_tie_count(report, g, settings, under, scene_items, 2 * n)
        self._piece_accessories(report, sched, eaves + rakes, barges, [], looks,
                                2 * n, sp, 'exterior eaves + rakes', ties=ties)
        return area

    def _piece_valleys(self, report, sched, g, sp, scene_items, rdg, k_ext,
                       runs, member, lab) -> float:
        """Overlay (California) valleys where this gable piece's ridge end
        meets a drawn roof piece whose ridge runs the other way (an ell on
        the main roof, GC-OWNER4 P0-H4). The main commons stay full length;
        on top of the main sheathing: 2 valley boards one size deeper than
        the deeper rafter, overlay jacks from the ell ridge to each valley at
        the rafter spacing, the ell ridge carried to where the valleys meet,
        valley lining 36 in wide, and W-valley metal by 10 ft piece. Returns
        the ridge extension (ft)."""
        if str(rdg) not in ('x', 'y'):
            return 0.0
        pitch = float(sp.roof_pitch or 0)
        if pitch <= 0:
            return 0.0
        r_sp = float(sp.rafter_spacing or 16)
        waste = float(getattr(sp, 'waste_pct', 10) or 0)
        ridge_x = rdg == 'x'
        lo, hi = (g['x0'], g['x1']) if ridge_x else (g['y0'], g['y1'])
        a0, a1 = (g['y0'], g['y1']) if ridge_x else (g['x0'], g['x1'])
        ext = 0.0
        tol = 2.0
        roofs = [d for d in (scene_items or []) if isinstance(d, dict)
                 and d.get('type') == 'roof' and d is not g.get('rf')]
        for k_flag, edge, out_dir in ((k_ext[0], lo, -1), (k_ext[1], hi, 1)):
            if k_flag:
                continue
            nb = None
            for rf in roofs:
                x0, y0, x1, y1 = self._box(rf)
                n_lo, n_hi = (x0, x1) if ridge_x else (y0, y1)
                n_a0, n_a1 = (y0, y1) if ridge_x else (x0, x1)
                far = n_hi if out_dir < 0 else n_lo
                if (abs(far - edge) <= tol or (n_lo + tol < edge < n_hi - tol)) and \
                        n_a0 - tol <= a0 and a1 <= n_a1 + tol:
                    nrdg = str(rf.get('ridge') or '').lower()
                    if nrdg in ('x', 'y') and nrdg != rdg:
                        nb = rf
                        break
            if nb is None:
                continue
            run = max(runs)
            slope = math.sqrt(1.0 + (pitch / 12.0) ** 2)
            v_len = run * math.sqrt(2.0 + (pitch / 12.0) ** 2)
            from code_tables import min_rafter
            nx0, ny0, nx1, ny1 = self._box(nb)
            n_span = ((nx1 - nx0) if str(nb.get('ridge')).lower() == 'y'
                      else (ny1 - ny0)) / 12.0
            n_member = stick_listed_rafter_size(
                min_rafter(n_span / 2.0, r_sp, getattr(sp, 'lumber_species', 'SP')))
            order = ['2x4', '2x6', '2x8', '2x10', '2x12']
            deep = max((m for m in (member, n_member) if m in order),
                       key=order.index, default='2x8')
            v_sz = order[min(len(order) - 1, order.index(deep) + 1)]
            v_stock = sched.round_up(v_len)
            report.add(self.CAT_ROOF, f'{v_sz} valley board × {v_stock}\'', 2, 'pcs',
                       f'Roof piece "{lab}" meets the main roof: 2 overlay (California) '
                       f'valleys, {run * math.sqrt(2):.1f} ft plan x valley slope = '
                       f'{v_len:.1f} ft each, laid on the main sheathing; one size '
                       f'deeper than the {deep} rafters (IRC R802.3). The main '
                       f'commons stay full length.')
            jack_runs = []
            i = 1
            while run - i * r_sp / 12.0 > 1e-6:
                jack_runs.append(run - i * r_sp / 12.0)
                i += 1
            if jack_runs:
                lens = [x * slope for x in jack_runs for _side in range(2)]
                nested = self._pair_cuts(lens, sched)
                n_j = len(lens)
                for st, cnt in sorted(nested.items()):
                    buy = cnt
                    report.add(self.CAT_ROOF, f'{member} valley jack × {st}\'', buy, 'pcs',
                               f'{n_j} overlay jacks ({len(jack_runs)} per valley) at '
                               f'{r_sp:g}" o.c. from the ridge to the valley board, runs '
                               f'{jack_runs[0]:.2f}-{jack_runs[-1]:.2f} ft, paired into stock')
            if getattr(sp, 'include_roofing', False):
                lin_sf = 2 * v_len * 3.0
                report.add(self.CAT_ROOFING, 'Ice & water shield, valley lining (225 sqft roll)',
                           max(1, ceil_qty(lin_sf * (1 + waste / 100.0) / 225 - 1e-9)),
                           'rolls',
                           f'2 valleys x {v_len:.1f} ft x 36 in wide = {lin_sf:.0f} sqft '
                           f'+{waste:.0f}% waste')
                report.add(self.CAT_ROOFING, 'W-valley flashing (10 ft piece)',
                           ceil_qty(2 * v_len * (1 + waste / 100.0) / 10.0 - 1e-9), 'each',
                           f'2 valleys x {v_len:.1f} ft +{waste:.0f}% waste, if the '
                           f'valley is open metal')
            ext += run
        return ext

    def _pair_cuts(self, lengths_ft, sched) -> dict:
        """Cut pieces paired into stock: longest first, each board takes the
        longest piece left that still fits (first fit decreasing)."""
        stock = sorted(getattr(sched, '_stock', None) or STOCK_LENGTHS_FT)
        boards = []      # [stock_len, remaining]
        for p in sorted(lengths_ft, reverse=True):
            for b in boards:
                if b[1] + 1e-9 >= p:
                    b[1] -= p
                    break
            else:
                st = next((s for s in stock if s + 1e-9 >= p), stock[-1])
                boards.append([st, st - p])
        # Shrink each board to the shortest stock that holds what it carries.
        out: dict = {}
        for st, rem in boards:
            used = st - rem
            st2 = next((s for s in stock if s + 1e-9 >= used), st)
            out[st2] = out.get(st2, 0) + 1
        return out

    def _piece_accessories(self, report, sched, sub_runs, barges, _unused,
                           looks, rafter_count, settings, cover, ties=None):
        """Fascia/subfascia on exterior runs only, barges and lookouts on
        exterior rakes only, one hurricane tie per rafter."""
        ov_ft = float(settings.rafter_overhang_ft or 0.0)

        def _nested(runs, desc, note):
            net = {}
            for run in runs:
                # B3 GC 12:00: the least-feet run, as the other roof trim lines.
                for stock, count in sched.fill_run_best(run).items():
                    net[stock] = net.get(stock, 0) + count
            for stock, count in sorted(net.items()):
                report.add(self.CAT_ROOF, f'{desc} × {stock}\'', count, 'pcs', note)
        if sub_runs:
            _nested(sub_runs, '2x6 subfascia (gutter board)',
                    f'{sum(sub_runs):.0f} lf {cover}; subfascia / gutter board')
            _nested(sub_runs, '1x6 fascia',
                    f'{sum(sub_runs):.0f} lf fascia over the subfascia')
        if barges:
            _nested(barges, '2x6 barge rafter', 'Two barge rafters on each exterior gable rake')
        if looks:
            look_len = sched.round_up(max(6.0, ov_ft + 3.0))
            report.add(self.CAT_ROOF, f'2x4 lookout × {look_len}\'', looks, 'pcs',
                       'Exterior gable overhangs @ 24" o.c.')
        n_tie = rafter_count if ties is None else int(ties)
        if n_tie:
            report.add(self.CAT_ROOF, 'Hurricane tie (Simpson H2.5A)',
                       n_tie, 'each',
                       '1 per rafter' if ties is None or n_tie == rafter_count
                       else f'1 per rafter that bears on a wall or beam ({n_tie} '
                            f'of {rafter_count}; none on an unsupported edge)')
            report.add(self.CAT_ROOF, 'Teco / connector nails 1-1/2" (per lb)',
                       max(1, math.ceil(n_tie * 8 / 100)), 'lbs',
                       '~8 nails per connector')

    def _piece_tie_count(self, report, g, settings, under, scene_items,
                         rafter_count):
        """Ties of one piece from the same points the 3D view draws, with a
        warning for each edge that has no bearing wall or beam (no ties are
        counted there). None = every side bears: one tie per rafter."""
        entry = self._piece_frame_entry(g, settings, scene_items)
        bear = entry['bearing']
        if all(bear.values()):
            return None
        names = {'x0': 'west', 'x1': 'east', 'y0': 'north', 'y1': 'south'}
        pts = entry.get('tie_points') or []
        # Edges the rafters bear on that carry no member.
        used = set()
        for _x, _y, _w, sides in self._piece_tie_points(
                dict(entry, bearing=None)):
            used.update(sides)
        # A rafter bears on the side its eave end meets; hips/corners count
        # on either adjacent side.
        gaps = [sd for sd in ('y0', 'y1', 'x0', 'x1')
                if sd in used and not bear.get(sd)]
        lab = g['label']
        for sd in gaps:
            msg = (f'Roof piece "{lab}": the {names[sd]} edge has no drawn bearing '
                   f'wall or beam under its rafters, so no hurricane ties are '
                   f'counted there. Add a wall or porch beam, or have a PE size '
                   f'the support.')
            if msg not in report.warnings:
                report.warnings.append(msg)
        return len(pts)

    def _frame_roof_mass(self, report: MaterialReport, sched: LumberSchedule,
                         rooms: list[dict], settings: EstimatorSettings,
                         roof_items: list[dict], scene_items) -> None:
        """Frame one roof mass. With two or more drawn roof pieces over it,
        each piece is framed on its own clipped box, its own ridge, pitch,
        overhang and ridge position at the drawn spacing (GC-check-INTEG
        roof-on #2, GC-check-INTEG-f101ca4 #1-#5). One piece or none keeps
        the plan-box path unchanged."""
        pieces = self._drawn_roof_pieces(rooms, roof_items)
        if len(pieces) < 2:
            self._calc_roof(report, sched, rooms, settings,
                            roofs=roof_items, scene_items=scene_items)
            return
        geoms = self._roof_piece_geoms(pieces, report.warnings)
        total_area = 0.0
        notes = []
        clip_n = bearing_n = 0
        for g in geoms:
            under = self._piece_under_rooms(g, rooms, scene_items)
            part = MaterialReport()
            a = self._frame_roof_piece(part, sched, g, settings, under, scene_items)
            total_area += a
            notes.append(f'{g["label"]} {a:.0f}')
            bearing_n += getattr(part, '_truss_bearings', 0)
            clip_n += sum(int(l.qty) for l in part.lines
                          if l.description.startswith('Hurricane tie / truss clip'))
            self._merge_lines(report, part)
            # GC-check-INTEG-f101ca4 #1: the piece's warnings come too.
            for wmsg in part.warnings:
                if wmsg not in report.warnings:
                    report.warnings.append(wmsg)
        # The merged clip line speaks for every piece: one "(N of M)" for the
        # whole roof, not the first piece's own fraction (Wren, b7d8849 #1).
        if bearing_n and clip_n < bearing_n:
            clip_ln = next((l for l in report.lines
                            if l.description.startswith('Hurricane tie / truss clip')
                            and int(l.qty) == clip_n), None)
            if clip_ln is not None:
                clip_ln.notes = (
                    f'1 per truss at each bearing that sits on a wall or beam '
                    f'({clip_n} of {bearing_n}; none at an unsupported bearing)')
        waste = settings.waste_pct
        sheets = math.ceil(self._waste(total_area, waste) / 32)
        report.add(self.CAT_ROOF, '7/16" OSB roof sheathing (4×8 sheet)',
                   sheets, 'sheets',
                   f'{total_area:.0f} sqft roof area (drawn pieces, shared edges and '
                   f'nested roofs once: ' + ', '.join(notes) + f' sqft) + {waste:.0f}% waste')
        report.add(self.CAT_ROOF, '8d ring-shank roof sheathing nails (per lb)',
                   max(1, math.ceil(sheets * 60 / 100)), 'lbs',
                   '~60 nails per 4×8 sheet')
        report.add(self.CAT_ROOF, 'Plywood H-clips (panel edge support)',
                   sheets * 2, 'each', '~2 clips per sheet')

    @staticmethod
    def _merge_lines(report: MaterialReport, part: MaterialReport) -> None:
        """Add part's lines; identical category/description/unit lines sum."""
        for ln in part.lines:
            same = next((o for o in report.lines
                         if o.category == ln.category
                         and o.description == ln.description
                         and o.unit == ln.unit), None)
            if same is None:
                report.add(ln.category, ln.description, ln.qty, ln.unit, ln.notes)
            else:
                same.qty = same.qty + ln.qty
                same.refresh_list_fields(report._style_for(same.category))
                if ln.notes and ln.notes != same.notes:
                    same.notes = f'{same.notes}; {ln.notes}' if same.notes else ln.notes

    @staticmethod
    def _floor_prefix(story: int) -> str:
        names = {2: 'Second', 3: 'Third', 4: 'Fourth'}
        if story in names:
            return f'{names[story]} floor '
        return f'Story {story} '

    @staticmethod
    def _joist_span_bay(jf: dict) -> tuple[float, float, float]:
        """Return (span_in, bay_in, spacing_in).

        Joists run the short plan dimension. Span is that joist length.
        Bay is the longer side, the axis the joists are spaced along.
        A square uses either side. The drawn direction does not change the takeoff.
        """
        spacing = float(jf.get('spacing', 16) or 16)
        w = float(jf['w'])
        h = float(jf['h'])
        if w <= h:
            return w, h, spacing
        return h, w, spacing

    @staticmethod
    def _split_beam(spec: str) -> tuple[int, str]:
        """'2-2x10' or '3-2x12+' → (plies, member)."""
        text = str(spec).rstrip('+').strip()
        if '-' in text:
            ply_s, member = text.split('-', 1)
            try:
                plies = int(ply_s)
            except ValueError:
                plies = 1
            return max(plies, 1), member.strip()
        return 1, text

    @staticmethod
    def _ft_in_hyphen(ft: float) -> str:
        """6.333... → 6'-4\"."""
        inches = int(round(float(ft) * 12))
        f, i = divmod(inches, 12)
        return "%d'-%d\"" % (f, i)

    @staticmethod
    def _max_beam_overhang_ft(adjacent_span_ft: float) -> float:
        """Beam cantilever, if used, is at most 1/4 of the adjacent span."""
        return max(0.0, float(adjacent_span_ft) / 4.0)

    @staticmethod
    def _deck_beam_joist_column(joist_span_ft):
        """Next tabulated joist-span column at or above the actual span.

        Reads DECK_BEAM_R507_5_JOIST_FT (do not hard-code the columns).
        Used for the note's column N. The span itself is looked up by
        max_deck_beam_span_2024(..., round='up'), which reads the next
        tabulated column of 2024 IRC Table R507.5(1). None if past the table.
        """
        from code_tables import DECK_BEAM_R507_5_JOIST_FT
        try:
            span = float(joist_span_ft)
        except (TypeError, ValueError):
            return None
        for col in DECK_BEAM_R507_5_JOIST_FT:
            if col + 1e-9 >= span:
                return col
        return None

    @staticmethod
    def _posts_per_beam(beam_len_ft, post_sp_ft) -> int:
        """At least 3 posts per beam, spaced no farther than the table."""
        if not post_sp_ft or float(post_sp_ft) <= 0:
            return 3
        return max(3, ceil_qty(float(beam_len_ft) / float(post_sp_ft)) + 1)

    # qb-gc3 owner (Nov 29 2026 8:27 PM CT): deck and porch beams get posts
    # no more than 8 ft apart, on every beam line (the one opposite the
    # ledger and a freestanding deck's back beam too), even where Table
    # R507.5 would let the posts spread farther.
    _DECK_POST_MAX_FT = 8.0
    _DECK_POST_CAP_NOTE = ' Posts no more than 8 ft apart (owner rule).'

    @classmethod
    def _deck_posts_per_beam(cls, beam_len_ft, post_sp_ft) -> int:
        """Posts per deck beam: the table spacing capped at 8 ft; a
        supplier/PE beam (no table spacing) also gets posts every 8 ft."""
        sp = cls._DECK_POST_MAX_FT
        if post_sp_ft and float(post_sp_ft) > 0:
            sp = min(float(post_sp_ft), sp)
        return cls._posts_per_beam(beam_len_ft, sp)

    @classmethod
    def _deck_post_capped(cls, beam_len_ft, post_sp_ft) -> bool:
        """True when the 8 ft cap adds posts over the table count."""
        return (cls._deck_posts_per_beam(beam_len_ft, post_sp_ft)
                > cls._posts_per_beam(beam_len_ft, post_sp_ft))

    def _deck_beam_from_table(self, joist_span_ft, beam_len_ft, species,
                              snow_psf=0.0, prefer_2ply=False,
                              cantilever_ft=0.0):
        """Size a dropped deck beam from 2024 IRC Table R507.5(1).

        Returns (spec, post_sp_ft, column, note, is_pe). Calls
        max_deck_beam_span_2024(..., round='up') with the actual joist
        span (no pre-rounding; under 6 ft reads the 6 ft column). B3
        (owner 7:22 / GC 9:26): national code only, the older-edition
        lesser-of is gone. Snow over 40 psf,
        or a span past the table, is a supplier/PE note.
        Picks the fewest posts (minimum 3), then 2-ply over 1-ply over
        3-ply (GC 11:15), then the smallest member.
        When prefer_2ply is true, 1- and 2-ply members are tried first
        (more posts if needed) and 3-ply is used only if no 2-ply fits.
        Beam overhangs, if used, stay ≤ 1/4 of the adjacent post span.
        """
        from code_tables import (max_deck_beam_span_2024,
                                 DECK_BEAM_R507_5_SPANS_IN)
        snow = float(snow_psf or 0)
        pe = 'Beam size and post spacing per supplier/PE.'
        if snow > 40 + 1e-9:
            return ('', None, None,
                    f'Ground snow load {snow:.0f} psf is over 40 psf; '
                    f'beam size and post spacing per supplier/PE.', True)
        col = self._deck_beam_joist_column(joist_span_ft)
        if col is None:
            try:
                shown = f'{float(joist_span_ft):.1f}'
            except (TypeError, ValueError):
                shown = str(joist_span_ft)
            return ('', None, None,
                    f'Joist span {shown} ft is past {_T.cite("deck_beam")} '
                    f'(18 ft); beam size and post spacing per supplier/PE.', True)
        keys = set()
        for tab in DECK_BEAM_R507_5_SPANS_IN.values():
            keys.update(tab)

        def _depth(sz):
            try:
                return int(str(sz).split('x', 1)[1])
            except (IndexError, ValueError):
                return 0

        best = None
        for plies, size in sorted(keys, key=lambda k: (k[0], _depth(k[1]))):
            post_sp, edition = max_deck_beam_span_2024(
                size, plies, joist_span_ft, species, round='up',
                cantilever_ft=cantilever_ft)
            if post_sp is None or post_sp <= 0:
                continue
            n = self._deck_posts_per_beam(beam_len_ft, post_sp)
            # End posts: no overhang. Spans are beam_len / (n-1).
            # If an overhang were used it would be capped at 1/4 of
            # that adjacent span (_max_beam_overhang_ft).
            if float(beam_len_ft) / max(n - 1, 1) > post_sp + 1e-9:
                continue
            # Default: fewest posts, then plies ranked 2 > 1 > 3 (GC 11:15:
            # at a post-count tie a 2-ply beam with a standard BCS cap beats
            # a single ply), then shallowest.
            # prefer_2ply: keep 1- and 2-ply ahead of any 3-ply.
            tier = 1 if (prefer_2ply and plies >= 3) else 0
            ply_rank = {2: 0, 1: 1}.get(plies, plies)
            cand = (tier, n, ply_rank, _depth(size), f'{plies}-{size}',
                    post_sp, edition)
            if best is None or cand < best:
                best = cand
        if best is None:
            return ('', None, col, pe, True)
        _tier, n, _ply_rank, _d, spec, post_sp, edition = best
        sp_txt = self._lumber_species_label(species)
        cant_txt = (f" + {float(cantilever_ft):g} ft joist cantilever"
                    if float(cantilever_ft or 0) > 1e-9 else "")
        note = (f"Max post spacing {self._ft_in_hyphen(post_sp)} per "
                f"{self._deck_beam_table_cite(edition)}, {sp_txt} No.2, "
                f"40 psf, joist span {int(col)} ft{cant_txt}")
        return (spec, post_sp, col, note, False)

    @staticmethod
    def _deck_beam_table_cite(edition) -> str:
        """Deck beam table cite: 2024 IRC Table R507.5(1) for every edition
        label (B3: national code only; the label is kept for callers)."""
        return _T.cite('deck_beam')

    @staticmethod
    def _lumber_species_label(species) -> str:
        from code_tables import normalize_species
        return normalize_species(species) or 'conservative'

    @staticmethod
    def _middle_beam_design_span_ft(span_ft, n_beams, cant_ft,
                                    last_bay_ft=8.0) -> float:
        """Joist span for a middle dropped beam: the sum of the two
        adjoining bays. The last bay is the 8 ft back span already used
        by _deck_cantilever when there is more than one beam."""
        if int(n_beams) < 2:
            return max(1.0, float(span_ft) - float(cant_ft))
        last_bay = float(last_bay_ft)
        remain = max(0.0, float(span_ft) - float(cant_ft) - last_bay)
        front_bay = remain / max(1, int(n_beams) - 1)
        if int(n_beams) >= 3:
            return max(1.0, max(front_bay + front_bay, front_bay + last_bay))
        return max(1.0, front_bay + last_bay)

    def _add_cantilever(self, report: MaterialReport, sched: LumberSchedule,
                        span_in: float, bay_in: float, spacing: float,
                        joist_size: str, settings: EstimatorSettings,
                        cat_lumber: str | None = None,
                        cat_hw: str | None = None,
                        where: str | None = None, force: bool = False,
                        prefix: str = '', post_sp_ft: float | None = None,
                        joist_check: bool = True, end_beam: bool = False,
                        sawn_blocking: bool = True, end_walls: bool = False):
        """Dropped-beam package when a deck, porch, or crawl-space span exceeds 8 ft.

        Joists stay the full short length. One beam line per 8 ft of span past
        the first (IRC practice: blocking, and a beam, once the span is over 8 ft).
        The joist tail past the beam is 1/4 of the backspan (span/5), capped by
        the IRC R507.6 cantilever table. Posts under the beam are the posts
        already listed for that row — this does not add a second post line.
        A lean-to is left off this package. It carries a light roof load.
        ``force`` is the second-floor path: the span rule still applies, and the
        foundation under the first floor does not cancel it.
        A house floor girder is sized by _house_girder (IRC R502.5, Table
        R602.7(2)) for the drawn post spacing ``post_sp_ft`` along it.
        """
        n_beams = self._floor_beam_lines(span_in, joist_size, spacing, settings,
                                         force)
        if n_beams <= 0:
            return 0
        is_deck = settings.building_type in ('deck', 'porch')
        house_floor = not is_deck
        span_ft = span_in / 12.0
        cant_in, table_max, back_ft = self._deck_cantilever(
            span_in, n_beams, joist_size, settings)
        if house_floor:
            # A house floor girder carries the joist bay on each side of it.
            design_span = max(1.0, span_ft / (n_beams + 1))
        elif n_beams == 1:
            design_span = max(1.0, (span_in - cant_in) / 12.0)
        else:
            # Middle beam: sum of the adjoining joist spans (not a flat 8.0).
            # That load is outside Table R507.5 (single span of joists).
            design_span = self._middle_beam_design_span_ft(
                span_ft, n_beams, cant_in / 12.0, back_ft)
        both_sides_note = ''
        if is_deck and n_beams >= 2:
            both_sides_note = (
                'beam carries joists from both sides: outside Table '
                'R507.5, supplier/PE to confirm')
        girder_extra = ''
        extra_posts = 0
        beam_note = ''
        is_pe = False
        self._girder_added_posts = 0
        if house_floor:
            # Size from the bays as the note prints them, so the Code Check
            # (which reads the note) reads the same table width.
            design_span = round(design_span, 1)
            drawn_sp = float(post_sp_ft or settings.post_spacing_x_ft or 8.0)
            spec, post_sp, table_w, girder_extra = self._house_girder(
                design_span, drawn_sp,
                bool(getattr(settings, 'prefer_2ply_beams', False)))
            for msg in (self._girder_warning(spec, post_sp, table_w, prefix),
                        self._joist_bay_warning(design_span, spacing, joist_size,
                                                settings, prefix)
                        if joist_check else ''):
                if msg and msg not in report.warnings:
                    report.warnings.append(msg)
            if post_sp < drawn_sp - 1e-9:
                extra_posts = n_beams * (
                    len(self._grid_positions(bay_in, post_sp * 12.0, True))
                    - len(self._grid_positions(bay_in, drawn_sp * 12.0)))
        else:
            snow = float(getattr(settings, 'ground_snow_psf', 0) or 0)
            species = self._lumber_species(settings)
            prefer_2ply = bool(getattr(settings, 'prefer_2ply_beams', False))
            # GC B3 (10:27): 2024 R507.5(1) columns are joist span AND
            # cantilever; a single beam line passes the joist tail past it.
            spec, post_sp, col, beam_note, is_pe = self._deck_beam_from_table(
                design_span, bay_in / 12.0, species, snow,
                prefer_2ply=prefer_2ply,
                cantilever_ft=(round(cant_in / 12.0, 2) if n_beams == 1 else 0.0))
            if is_pe:
                spec = spec or 'built-up'
            pe_warn = beam_note if is_pe else ''
            if both_sides_note:
                beam_note = ((beam_note + ' ') if beam_note else '') + both_sides_note
            for msg in (pe_warn, both_sides_note):
                if msg and msg not in report.warnings:
                    report.warnings.append(msg)
        plies, member = self._split_beam(spec)
        if house_floor:
            self._house_cant_plies = max(int(getattr(self, '_house_cant_plies', 0) or 0),
                                         int(plies or 0))
        # qb-gc3 fix 9: a freestanding deck has no ledger, so the joists'
        # back end bears on one more beam line of the same spec.
        n_cant = n_beams
        end_beam = bool(end_beam) and not house_floor
        if end_beam:
            n_beams = n_cant + 1
        counts: dict[int, int] = {}
        # B3 GC 11:15: once 14 ft is stock a spliced house cantilever
        # (girder) could put ply joints mid-bay (e.g. 14 + 14 + 12 on posts
        # every 8 ft). Cut the plies from stock that is a whole number of
        # post spacings so every joint lands on a post; fall back to all
        # stock if none.
        beam_sched = sched
        _stk = sorted(getattr(sched, '_stock', None) or STOCK_LENGTHS_FT)
        splice_on_posts = False
        _cover = None
        if house_floor and post_sp and bay_in / 12.0 > _stk[-1] + 1e-9:
            # OWNER7 (GC-check-MERGE-ALLACC): every ply joint lands on a post.
            # Least feet over the post positions (48 ft on 8 ft posts = 3 x 16',
            # 20 ft = 8' + 12' with the joint at the first post).
            _cover = self._beam_cover_on_posts(
                bay_in / 12.0, [p / 12.0 for p in
                                self._grid_positions(bay_in, post_sp * 12.0, True)], _stk)
            if _cover:
                splice_on_posts = True
        for _ in range(plies * n_beams):
            if _cover:
                for stock, cnt in _cover.items():
                    counts[stock] = counts.get(stock, 0) + cnt
                continue
            for stock, cnt in beam_sched.fill_run_best(bay_in / 12.0).items():  # B3 GC 12:00
                counts[stock] = counts.get(stock, 0) + cnt
        if where:
            place = where
        elif settings.building_type == 'porch':
            place = 'porch'
        elif is_deck:
            place = 'deck'
        else:
            place = 'crawl space'
        cap_note = ''
        if house_floor:
            n_posts = len(self._grid_positions(bay_in, post_sp * 12.0, True))
            if end_walls:
                # OWNER6: a whole-house girder line ends in the foundation
                # wall at both ends (beam pocket); posts are the interior ones.
                n_posts = max(0, n_posts - 2)
        else:
            n_posts = self._deck_posts_per_beam(bay_in / 12.0, post_sp)
            if self._deck_post_capped(bay_in / 12.0, post_sp):
                cap_note = self._DECK_POST_CAP_NOTE
        beam_word = 'beam' if n_cant == 1 else 'beams'
        cap_txt = (f'capped at {table_max:.0f}" for {joist_size} at a '
                   f'{back_ft:.1f} ft back span' if table_max is not None else
                   f'none allowed for {joist_size} at a {back_ft:.1f} ft back span')
        cant_note = (
            f'{place}: joist span {span_ft:.1f} ft is over 8 ft, so the joists '
            f'cantilever {cant_in:.0f}" past {n_cant} dropped {beam_word} '
            f'(IRC R507.6, 1/4 of the backspan, {cap_txt}). '
            f'Beam is {spec} sized for a {design_span:.1f} ft '
            f'joist span. '
            + ((beam_note + ' ') if beam_note else (
                f'posts about every {post_sp:.0f} ft ' if post_sp else ''))
            + f'({n_posts} posts under each beam).{cap_note} Bear the beam on the post row '
            f'already in this list.'
            + (f' Freestanding, no ledger: one more {spec} beam line at the back '
               f'end of the joists, {n_beams} beam lines in all; posts stand under '
               f'the beams only.' if end_beam else '')
        )
        girder_note = (
            f'{place}: joist span {span_ft:.1f} ft is over 8 ft, so {n_beams} '
            f'dropped {"cantilever" if n_beams == 1 else "cantilevers"} ({spec}) carry '
            f'the joists, {design_span:.1f} ft bays (IRC R502.5, Table '
            f'R602.7(2), one floor); '
            + ('joists lap over the cantilever. '
               if sawn_blocking else
               'continuous members bear on the Cantilever. ')
            + f'Posts about every {post_sp:g} ft '
            f'({n_posts} under each cantilever).{girder_extra}'
            + (' Ply joints land on the post grid (about every '
               f'{post_sp:g} ft, last bay may be shorter).' if splice_on_posts else '')
            + f' {self._GIRDER_PRELIM}') if house_floor else ''
        cat_l = cat_lumber or self.CAT_SUB
        cat_h = cat_hw or self.CAT_HW
        first = True
        # A house floor carries a cantilever (owner, via GC); a deck or porch
        # a cantilever beam. Line names and notes follow the Cantilever
        # section header. The Code Check reads cantilever or girder.
        beam_name = 'cantilever' if house_floor else 'cantilever beam'
        sub = ({'subsection': (f'{prefix}cantilever' if prefix else 'Cantilever').capitalize()}
               if house_floor else {})
        for stock_len, count in sorted(counts.items()):
            report.add(cat_l, f'{prefix}{plies}-ply {member} {beam_name} × {stock_len}\'',
                       count, 'pcs',
                       (girder_note if house_floor else cant_note) if first else (
                           f'{n_beams} {"cantilever" if house_floor else "beam"} '
                           f'{"line" if n_beams == 1 else "lines"}, '
                           f'{plies}-ply {member}'), **sub)
            first = False
        self._girder_added_posts = max(0, extra_posts)
        if spacing <= 0:
            spacing = 16.0
        num_interior = max(0, ceil_qty(bay_in / spacing) - 1)
        num_blocks = (num_interior + 1) * n_beams
        if sawn_blocking:
            block_len_ft = max(spacing - 1.5, 1.0) / 12.0
            # GC-A13: nest the cut blocks into stock (owner rule), + waste.
            from takeoff_rules import nest_cut_pieces, with_waste
            summary = nest_cut_pieces([block_len_ft] * num_blocks, sched._stock,
                                      settings.waste_pct)
            for stock_len, count in sorted(summary.items()):
                if house_floor:
                    report.add(
                        cat_l, f'{prefix}{joist_size} blocking at cantilever × {stock_len}\'',
                        count, 'pcs',
                        'Solid blocking at the cantilever so the joists cannot roll '
                        f'(IRC R502.7). {num_blocks} blocks nested into stock '
                        f'+{settings.waste_pct:.0f}% waste.', **sub)
                else:
                    report.add(
                        cat_l, f'{prefix}{joist_size} blocking over cantilever beam × {stock_len}\'',
                        count, 'pcs',
                        'Solid blocking at the beam so the joists cannot roll '
                        f'(IRC R507.6.2). {num_blocks} blocks nested into stock '
                        f'+{settings.waste_pct:.0f}% waste.')
        interfaces = max(plies - 1, 0)
        nails = interfaces * 2 * ceil_qty(bay_in / 16.0) * n_beams
        report.add(cat_h, f'10d hot-dip nails ({beam_name} plies)', nails, 'each',
                   'Two rows at 16 in o.c. along each edge between plies'
                   + (' (IRC R502.9).' if house_floor else ' (IRC R507.5).'))
        if not house_floor:
            # Deck/porch joists crossing a dropped beam get a tie (R507). A
            # house floor joist bears on its girder and is nailed down.
            report.add(cat_h, 'Hurricane tie at cantilever beam (Simpson H2.5A)',
                       (num_interior + 2) * n_beams, 'each',
                       'One tie where each joist crosses the beam.')
            self._last_deck_beam_plies = max(
                getattr(self, '_last_deck_beam_plies', 0),
                plies if (not is_pe and plies >= 3) else 0)
            if not is_pe and plies >= 3:
                n_caps = n_posts * n_beams
                report.add(cat_h, 'Simpson ABU66 post base', n_caps, 'each')
                report.add(cat_h,
                           'Simpson post-to-beam cap (3-ply on 6x6)',
                           n_caps, 'each',
                           '3-ply beam (4-1/2"): 6x6 post and cap, full '
                           'bearing for each ply (R507.5.1)')
        return n_beams * n_posts

    @staticmethod
    def _beam_cover_on_posts(length_ft: float, posts_ft: list, stocks) -> dict:
        """{stock ft: pieces} covering one beam ply of length_ft with every
        joint on a post (or the end): least bought feet, then fewest pieces.
        Each piece is the shortest stock that holds its span. {} when no cover
        exists (a bay wider than the longest stock)."""
        stocks = sorted({int(s) for s in stocks})
        pts = sorted({round(float(p), 4) for p in posts_ft} | {0.0, round(length_ft, 4)})
        best = {0: (0.0, 0, None)}
        for j in range(1, len(pts)):
            cand = None
            for i in range(j):
                if i not in best:
                    continue
                d = pts[j] - pts[i]
                s = next((s for s in stocks if s + 1e-6 >= d), None)
                if s is None:
                    continue
                key = (best[i][0] + s, best[i][1] + 1, i, s)
                if cand is None or key[:2] < cand[:2]:
                    cand = key
            if cand:
                best[j] = (cand[0], cand[1], (cand[2], cand[3]))
        last = len(pts) - 1
        if last not in best:
            return {}
        out: dict = {}
        j = last
        while j:
            i, s = best[j][2]
            out[s] = out.get(s, 0) + 1
            j = i
        return out

    # First-floor crawl girder posts awaiting footings; reset by run() and
    # read by _girder_post_footings (CQ r9).
    _girder_footing_posts = 0
    # Posts under upper-floor girders (CQ r10 f): counted in the crawl
    # girder post line, no footing of their own (they bear on the floor below).
    _upper_girder_posts = 0

    # House floor girders, smallest first (lumber cross-section), up to
    # 3-ply 2x12 (CQ r8 Wren E).
    _GIRDER_ORDER = ((2, '2x8'), (2, '2x10'), (3, '2x8'), (2, '2x12'),
                     (3, '2x10'), (3, '2x12'))

    # CQ r10 (GC int-r9): the girder size is a one-floor table read.
    _GIRDER_PRELIM = ('Sizing is preliminary, verify with the building department '
                      'or a PE for point loads, a 2nd floor bearing on it, or a '
                      'width over 36 ft.')

    # Owner 2026-12-06 7:22: national code (2024 IRC), not a state code.
    # Appended to deck/porch footing notes; the R507.3.1 / AWC DCA 6
    # diameters stay as they are (cells not yet re-read against 2024 by GC).
    # Deck footing concrete is ordered with 10% over (GC, Dec 6 2026).
    _DECK_FOOTING_WASTE = 0.10

    @classmethod
    def _is_deck_like(cls, room: dict) -> bool:
        """A deck or balcony row, or a porch typed in Sections (a typed porch
        is a framed, ledgered floor like a deck; a drawn porch room keeps its
        own handling)."""
        label = room.get('label', '')
        if _tr_label_is_deck(label) or cls._has_word(label, ('balcony',)):
            return True
        return bool(room.get('_typed_section')) and cls._has_word(label, ('porch',))

    @staticmethod
    def deck_post_tribs(span_ft: float, L_ft: float, per_beam: int,
                        beams: int) -> list:
        """Deck area each post carries (sq ft), the way Table R507.3.1
        (footnote e) reads it: a beam carries HALF the joist span (the other
        half goes to the ledger, or to the second beam of a free-standing
        deck), times the share of the beam the post holds (half a bay at an
        end post, a full bay at an inner post). GC 10:40 PM CT Dec 6 2026:
        the earlier full-span read doubled the area (AWC DCA 6 App. B:
        inner post = JL/2 x post spacing)."""
        per_beam = max(1, int(per_beam))
        half = span_ft / 2.0
        if per_beam == 1:
            one = [half * L_ft]
        else:
            bay = L_ft / (per_beam - 1)
            one = ([half * bay / 2.0] + [half * bay] * (per_beam - 2)
                   + [half * bay / 2.0])
        return one * max(1, int(beams))

    def _tribs_from_drawn_posts(self, span_ft, L_ft, beams, posts, beam_along,
                                order=None):
        """Tributary of each drawn post from its bay (R507.3.1 note e).

        Posts are clustered onto beam lines (the axis across the joist span).
        An end post carries half a bay times half the joist span; an inner
        post a full bay. GC 11:30 PM CT Dec 6 2026: do not reuse the table's
        3-post layout when fewer (or more) posts are drawn.
        """
        if not posts:
            return None
        half = float(span_ft) / 2.0
        along_x = (beam_along == 'x')
        # cluster by the coordinate across the beam (perpendicular to it)
        def _along(p):
            try:
                return float(p.get('x') if along_x else p.get('y'))
            except (TypeError, ValueError):
                return None
        def _across(p):
            try:
                return float(p.get('y') if along_x else p.get('x'))
            except (TypeError, ValueError):
                return None
        pts = []
        for p in posts:
            a, c = _along(p), _across(p)
            if a is None or c is None:
                return None
            pts.append((c, a))
        pts.sort()
        # group posts within 18" into beam lines
        lines = []
        for c, a in pts:
            if not lines or abs(c - lines[-1][0]) > 18.0:
                lines.append([c, [a]])
            else:
                lines[-1][1].append(a)
        tribs = []
        for _c, xs in lines:
            xs = sorted(xs)
            if len(xs) == 1:
                tribs.append(half * float(L_ft))
                continue
            bays = [(xs[i + 1] - xs[i]) / 12.0 for i in range(len(xs) - 1)]
            for i in range(len(xs)):
                if i == 0:
                    tribs.append(half * bays[0] / 2.0)
                elif i == len(xs) - 1:
                    tribs.append(half * bays[-1] / 2.0)
                else:
                    tribs.append(half * (bays[i - 1] + bays[i]) / 2.0)
        if len(tribs) != len(posts):
            return None
        if order is not None:
            # (x, y) of each trib, in the order the tribs come back
            order[:] = []
            for _c, xs in lines:
                for a in sorted(xs):
                    order.append((a, _c) if along_x else (_c, a))
        return tribs

    _KY_DECK_FOOTING_NOTE = (
        'Deck footings sized per 2024 IRC Table R507.3.1 / AWC DCA 6; '
        'confirm with the local building official.')

    # qb-gc3 owner default A (Nov 29 2026 7:24 PM CT, via GC): the house
    # cantilever is 3-ply 2x10 with posts every 8 ft. Smaller 2x8 / 2x10
    # members that span the drawn post spacing still win; past the table the
    # 3-ply 2x10 stays at the drawn spacing with a code warning (no upsizing,
    # no tightening).
    _GIRDER_OWNER_ORDER = ((2, '2x8'), (2, '2x10'), (3, '2x8'), (3, '2x10'))
    _GIRDER_OWNER_DEFAULT = (3, '2x10')
    _GIRDER_2PLY = ((2, '2x8'), (2, '2x10'), (2, '2x12'))

    def _house_girder(self, bay_ft: float, drawn_sp_ft: float,
                      prefer_2ply: bool = False, bay_right_ft: float | None = None):
        """(spec, post_sp_ft, table_width_ft, note) for a house floor girder.

        qb-gc3: owner default A. The smallest of 2-2x8, 2-2x10, 3-2x8 and
        3-2x10 that spans the drawn post spacing on Table R602.7(2); if none
        does, 3-2x10 at the drawn spacing, and the note (and the estimate's
        warnings, _girder_warning) say the spacing is past the table.
        ``prefer_2ply`` (fix 7): the 2-ply (2x8, 2x10 or 2x12) that needs the
        fewest posts; the posts tighten to its table maximum when the drawn
        spacing is past it. No 2-ply in the table (width over 36 ft): the
        default above.
        """
        from code_tables import max_girder_span_in, girder_table_width_ft
        # UX1-fix: R602.7(2) W_eq = L_left + L_right (equal bays: 2 x bay).
        table_w = girder_table_width_ft(bay_ft, bay_right_ft)
        read_w = max(table_w, 12.0)     # narrower than 12 ft: 12 ft (conservative)
        drawn_in = drawn_sp_ft * 12.0
        if prefer_2ply:
            best = None
            for plies, size in self._GIRDER_2PLY:
                mx = max_girder_span_in(plies, size, read_w, 1)
                if mx is None:
                    continue
                if drawn_in <= mx + 1e-6:
                    sp = drawn_sp_ft
                else:
                    sp = math.floor(int(math.floor(mx + 1e-6)) / 12.0 * 100.0) / 100.0
                if sp <= 0:
                    continue
                cand = (-sp, self._GIRDER_2PLY.index((plies, size)),
                        f'{plies}-{size}', sp, mx)
                if best is None or cand < best:
                    best = cand
            if best is not None:
                _k, _i, spec, sp, mx = best
                if sp < drawn_sp_ft - 1e-9:
                    inch = int(math.floor(mx + 1e-6))
                    return (spec, sp, table_w,
                            f' Prefer 2-ply: the posts are tightened from '
                            f'{drawn_sp_ft:g} ft to {sp:g} ft so a {spec} fits '
                            f'Table R602.7(2) at a {table_w:.1f} ft table width '
                            f'(max {inch // 12}\'-{inch % 12}"); every cantilever '
                            f'post gets a footing.')
                return spec, sp, table_w, ''
        for plies, size in self._GIRDER_OWNER_ORDER:
            mx = max_girder_span_in(plies, size, read_w, 1)
            if mx is not None and drawn_in <= mx + 1e-6:
                return f'{plies}-{size}', drawn_sp_ft, table_w, ''
        plies, size = self._GIRDER_OWNER_DEFAULT
        mx = max_girder_span_in(plies, size, read_w, 1)
        if mx is None:
            return (f'{plies}-{size}', drawn_sp_ft, table_w,
                    f' Over the 36 ft table width ({table_w:.1f} ft): no Table '
                    f'R602.7(2) value; engineer the cantilever.')
        inch = int(math.floor(mx + 1e-6))
        # UX2-4a (owner + GC 2, Dec 12 2026; table = IRC 2024 R602.7(2), GC confirmed): the
        # posts stay within the table for the beam used. Past it they tighten to the table
        # maximum, rounded DOWN (3-2x10 at a 32 ft table width: 7'-1", not 8 ft); Code Check
        # flags the drawn spacing as an error.
        sp = math.floor(inch / 12.0 * 100.0) / 100.0
        return (f'{plies}-{size}', sp, table_w,
                f' Posts tightened from {drawn_sp_ft:g} ft to {sp:g} ft: '
                f'{plies}-ply {size} max {inch // 12}\'-{inch % 12}" on Table '
                f'R602.7(2) at a {table_w:.1f} ft table width. Every cantilever '
                f'post gets a footing.')

    def _girder_warning(self, spec: str, post_sp: float, table_w: float,
                        prefix: str = '') -> str:
        """Estimate warning when a house cantilever's post spacing is past
        Table R602.7(2) (owner default A keeps it; it is not changed)."""
        from code_tables import max_girder_span_in
        plies, size = self._split_beam(spec)
        mx = max_girder_span_in(plies, size, max(table_w, 12.0), 1)
        if mx is None or post_sp * 12.0 <= mx + 1e-6:
            return ''
        inch = int(math.floor(mx + 1e-6))
        return (f'{prefix}Cantilever {plies}-ply {size} with posts every '
                f'{post_sp:g} ft is past IRC Table R602.7(2) (max {inch // 12}\'-'
                f'{inch % 12}" at a {table_w:.1f} ft table width). Owner default, '
                f'kept as drawn; verify with the building department or a PE. '
                f'These beams and their footing pads must be sized by a licensed '
                f'PE; the pad sizes listed are a preliminary estimate, not final.')

    def _joist_bay_warning(self, bay_ft: float, spacing: float, joist_size: str,
                           settings: EstimatorSettings, prefix: str = '') -> str:
        """Estimate warning when the joist bay on each side of the one center
        beam (owner default B) is past IRC Table R502.3.1(2) for the joist
        size, spacing and species."""
        order = ('2x6', '2x8', '2x10', '2x12')
        if str(joist_size) not in order:
            return ''
        species = self._lumber_species(settings)
        need = self._takeoff_floor_joist(float(bay_ft), float(spacing or 16), settings)
        if need in order and order.index(need) <= order.index(str(joist_size)):
            return ''
        sp_txt = self._lumber_species_label(species)
        lim = (f'the table wants {need}' if need in order
               else 'past every size in the table')
        return (f'{prefix}Floor joists: {bay_ft:.1f} ft bay each side of the center '
                f'beam is past IRC Table R502.3.1(2) for {joist_size} No. 2 '
                f'{sp_txt} at {float(spacing or 16):g}" o.c. ({lim}). Owner default '
                f'keeps one center beam; 2x12, 12" o.c. or another species fits.')

    def _deck_cantilever(self, span_in: float, n_beams: int, joist_size: str,
                         settings: EstimatorSettings):
        """(cantilever_in, allowed_in or None, back_span_ft) for deck joists.

        The tail is 1/4 of the back span (span/5), capped by 2024 IRC Table
        R507.6 for the lumber species at the joist's back span
        (code_tables.max_deck_cantilever_in; interpolated, no extrapolation).
        One beam: the back span is the span less the tail. More beams: the
        back span is the 8 ft bay to the last beam. NP or past the table
        allows no cantilever."""
        from code_tables import max_deck_cantilever_in
        species = self._lumber_species(settings)

        def back(c):
            return (span_in - c) / 12.0 if n_beams <= 1 else 8.0
        # The longest tail, from span/5 down in 1/4" steps, that the table
        # allows at the back span it leaves (the cap moves with the tail).
        steps = int(math.floor(span_in / 5.0 / 0.25 + 1e-9))
        cands = [span_in / 5.0] + [k * 0.25 for k in range(steps, -1, -1)]
        cant = 0.0
        for c in cands:
            lim = max_deck_cantilever_in(joist_size, back(c), species)
            if lim is not None and c <= lim + 1e-9:
                cant = c
                break
        back_ft = back(cant)
        allowed = max_deck_cantilever_in(joist_size, back_ft, species)
        return cant, allowed, back_ft

    def _floor_beam_lines(self, span_in: float, joist_size: str, spacing: float,
                          settings: EstimatorSettings, force: bool = False) -> int:
        """Dropped beam / girder lines under one joist bay (0 = none).

        Deck or porch: one per 8 ft of span past the first (deck practice).
        House crawl space: a span over 8 ft gets a girder, and as many as the
        IRC floor-joist span table (R502.3.1(2)) needs: 28 ft of 2x10 at 16"
        (17.5 ft max) is one girder, not three. An upper floor gets one only
        when the joist cannot span the bay on its own."""
        if span_in <= 96.01:
            return 0
        is_deck = settings.building_type in ('deck', 'porch')
        is_crawl = settings.foundation_type in ('footer_block', 'concrete_wall')
        if not force and not is_deck and not is_crawl:
            return 0
        span_ft = span_in / 12.0
        if is_deck:
            return max(1, ceil_qty(span_ft / 8.0) - 1)
        # qb-gc3 owner default B (Nov 29 2026 7:24 PM CT, via GC): "1 center
        # beam 40ft distance". A house floor up to 40 ft across gets ONE
        # center beam the long way and the joists lap over it; no second
        # beam is added, and when the bay is past the joist table for the
        # species _add_cantilever warns instead. Past 40 ft the owner gave no
        # rule, so the joist table count stands (as before).
        owner_one = span_ft <= self._OWNER_ONE_BEAM_MAX_FT + 1e-6
        if not force and owner_one:
            return 1
        # Upper floor: a beam only when the joist cannot span the bay on its
        # own, and then the one center beam (owner default B).
        depth = self._JOIST_DEPTH_IN
        size = joist_size if joist_size in depth else '2x10'
        sp_in = min(float(spacing or 16), 24.0)
        need = 0
        while need < 20:
            req = self._takeoff_floor_joist(span_ft / (need + 1), sp_in, settings)
            if req in depth and depth[req] <= depth[size]:
                break
            need += 1
        if force:
            return min(need, 1) if owner_one else need
        return max(1, need)

    _OWNER_ONE_BEAM_MAX_FT = 40.0

    @staticmethod
    def _lumber_species(settings: EstimatorSettings):
        """settings.lumber_species normalised: SP, DF-L, HF or SPF. Blank is
        'SP' (the default); a value not recognised is None, which reads the
        most conservative column."""
        from code_tables import normalize_species
        raw = getattr(settings, 'lumber_species', 'SP')
        if raw is None or not str(raw).strip():
            raw = 'SP'
        return normalize_species(raw)

    def _takeoff_floor_joist(self, span_ft: float, spacing_in: float,
                             settings: EstimatorSettings) -> str:
        """Smallest floor joist for a span in the takeoff: 2024 IRC Table
        R502.3.1(2), No. 2, for the lumber species (code_tables)."""
        from code_tables import min_floor_joist
        return min_floor_joist(span_ft, spacing_in, self._lumber_species(settings))

    @staticmethod
    def _opening_wh(d: dict, default_w: float = 36.0,
                    default_h: float = 36.0) -> tuple[float, float]:
        """Plan-view opening (width_in, height_in) for a door or window dict."""
        if d.get('type') == 'door' or ('width' in d and 'x2' not in d):
            w = float(d.get('width', d.get('door_width', default_w)))
            h = float(d.get('height', d.get('door_height', 80)))
            return w, h
        dx = abs(d.get('x2', d.get('x', 0) + d.get('w', 0))
                 - d.get('x1', d.get('x', 0)))
        dy = abs(d.get('y2', d.get('y', 0) + d.get('h', 0))
                 - d.get('y1', d.get('y', 0)))
        length = math.hypot(dx, dy)
        if length < 1:
            length = float(d.get('width', d.get('w', default_w)))
        height = float(d.get('height', 0) or 0)
        if height < 1:
            height = default_h
            # Legacy square synth (x2-x1 == y2-y1) stored width on both axes.
            if abs(dx - dy) < 0.5 and dx > 1:
                length = dx
        return length, height

    def _count_posts(self, joistfills: list[dict],
                     posts_placed: list[dict],
                     settings: EstimatorSettings) -> int:
        """Total post count: grid-derived + explicitly placed."""
        if getattr(self, '_deck_beam_post_total', None) is not None:
            return self._deck_beam_post_total
        grid_posts: set[tuple] = set()
        for jf in joistfills:
            grid_posts |= self._grid_post_points(jf, settings)
        return len(grid_posts) + len(posts_placed)

    def _post_at_room(self, post: dict, room: dict, tol: float = 24.0) -> bool:
        """A drawn post at or within ``tol`` inches of a room's outline."""
        try:
            px, py = float(post.get('x', 0)), float(post.get('y', 0))
        except (TypeError, ValueError):
            return False
        x0, y0, x1, y1 = self._box(room)
        return x0 - tol <= px <= x1 + tol and y0 - tol <= py <= y1 + tol

    def _grid_post_points(self, jf: dict, settings: EstimatorSettings) -> set:
        """The post grid of one floor region as plan points (to the inch).
        A point on the shared edge of two regions is one post (CQ r9): the
        post line and the footings count the same set."""
        sp_x = settings.post_spacing_x_ft * 12
        sp_y = settings.post_spacing_y_ft * 12
        xs = self._grid_positions(jf['w'], sp_x)
        ys = self._grid_positions(jf['h'], sp_y)
        ox, oy = jf.get('x', 0), jf.get('y', 0)
        return {(round(ox + x), round(oy + y)) for x in xs for y in ys}

    def _house_cant_post_sp(self, span_in, joist, spacing, settings, drawn_sp_ft):
        """Post spacing (ft) _add_cantilever uses for a house floor cantilever of this span: the drawn
        spacing, or the Table R602.7(2) maximum when the drawn one is past it (UX2-4a)."""
        try:
            n = self._floor_beam_lines(span_in, joist, spacing, settings, False)
            if n <= 0:
                return float(drawn_sp_ft)
            design = round(max(1.0, (span_in / 12.0) / (n + 1)), 1)
            return float(self._house_girder(
                design, float(drawn_sp_ft),
                bool(getattr(settings, 'prefer_2ply_beams', False)))[1])
        except Exception:
            _crash_log.note_swallowed('estimator.MaterialEstimator._house_cant_post_sp')
            return float(drawn_sp_ft)

    @staticmethod
    def _grid_positions(span: float, spacing: float, strict: bool = False) -> list[float]:
        """
        Grid lines at 0, spacing, 2×spacing … capped at span.
        The final value is always exactly span so corners are guaranteed.
        """
        if spacing <= 0:
            spacing = 96
        positions = [0.0]
        cur = spacing
        while cur < span - 0.1:
            positions.append(cur)
            cur += spacing
        if not positions or abs(positions[-1] - span) > 0.1:
            gap = span - positions[-1]
            # A leftover under 6 in is not another post. Stretch the last bay.
            if positions and 0 < gap < 6.0 and not strict:
                positions[-1] = span
            else:
                positions.append(span)
        return positions

    @staticmethod
    def _add_lumber_summary(report: MaterialReport, sched: LumberSchedule,
                            category: str, size: str,
                            lengths_ft: list[float], note: str = ''):
        summary = sched.summarize(lengths_ft)
        for stock_len, count in sorted(summary.items()):
            report.add(category, f'{size} × {stock_len}\' lumber',
                       count, 'pcs',
                       note or f'{count} pcs @ {stock_len} ft')

    # ── Phase 1.5 — Substructure ──────────────────────────────────────────────

    @staticmethod
    def _floor_system_key(settings: EstimatorSettings) -> str:
        """House floor choice. Empty keeps the deck-style band/rim takeoff."""
        raw = str(getattr(settings, 'floor_system', '') or '').strip().lower()
        raw = raw.replace('-', '').replace(' ', '_')
        if raw in ('2x10', '2x10_rim'):
            return '2x10'
        # qb-gc3 fix 1: 2x12 and 12" o.c. house floors. The spacing rides
        # in the floor_system value ('2x10_12', '2x12_12'), so no new saved
        # field; an old file's '2x10' reads as before.
        if raw in ('2x10_12', '2x10_12oc'):
            return '2x10'
        if raw in ('2x12', '2x12_rim', '2x12_12', '2x12_12oc'):
            return '2x12'
        if raw in ('tji', 'tgi', 'ijoist', 'i_joist'):
            return 'tji'
        if raw in ('floor_truss', 'engineered_truss'):
            return 'floor_truss'
        return ''

    @staticmethod
    def _floor_joist_oc(settings: EstimatorSettings) -> float | None:
        """12.0 for the 12" o.c. house floor choices ('2x10_12', '2x12_12'),
        else None (the drawn or default 16" o.c.)."""
        raw = str(getattr(settings, 'floor_system', '') or '').strip().lower()
        raw = raw.replace('-', '').replace(' ', '_')
        if raw in ('2x10_12', '2x10_12oc', '2x12_12', '2x12_12oc'):
            return 12.0
        return None

    def _floor_regions(self, joistfills: list[dict], rooms: list[dict],
                       settings: EstimatorSettings) -> list[dict]:
        """One rectangle per floor area. A drawn joist fill wins; else the footprint."""
        if joistfills:
            return joistfills
        if rooms:
            xs = [r['x'] for r in rooms] + [r['x'] + r['w'] for r in rooms]
            ys = [r['y'] for r in rooms] + [r['y'] + r['h'] for r in rooms]
            w = max(xs) - min(xs)
            h = max(ys) - min(ys)
            if w > 1 and h > 1:
                return [{'w': w, 'h': h, 'spacing': 16}]
        sections = settings.building_sections or [
            {'width_ft': settings.building_width_ft,
             'length_ft': settings.building_length_ft}
        ]
        out = []
        for sec in sections:
            out.append({
                'w': float(sec['width_ft']) * 12,
                'h': float(sec['length_ft']) * 12,
                'spacing': 16,
            })
        return out


    def _engineered_interior_bearings(
            self, jf: dict, span_in: float, bay_in: float,
            girders: int, settings: EstimatorSettings) -> int:
        """Interior bearing lines under a TJI / floor-truss floor.

        Each dropped Cantilever/beam line from _floor_beam_lines counts.
        If that is zero, a mid-span wall or a joist-fill with beam_size
        still counts as one interior line (18 in tol, 24 in overlap,
        same idea as ceiling_joists_have_center_bearing). The two sill
        plates are added by the caller.
        """
        if girders:
            return int(girders)
        items = [d for d in (getattr(self, '_run_items', None) or [])
                 if isinstance(d, dict)]
        if jf and jf not in items:
            items = [jf] + items
        w = float(jf.get('w', 0) or 0)
        h = float(jf.get('h', 0) or 0)
        x = float(jf.get('x', 0) or 0)
        y = float(jf.get('y', 0) or 0)
        if 'x' not in jf and 'y' not in jf:
            rooms = [r for r in items
                     if r.get('type', 'room') == 'room'
                     and float(r.get('w', 0) or 0) > 1
                     and float(r.get('h', 0) or 0) > 1]
            if rooms:
                x = min(float(r.get('x', 0) or 0) for r in rooms)
                y = min(float(r.get('y', 0) or 0) for r in rooms)
        span_is_x = w <= h
        mid = (x + w / 2.0) if span_is_x else (y + h / 2.0)
        x0, y0, x1, y1 = x, y, x + w, y + h
        tol = CEILING_JOIST_BEARING_TOL_IN

        def _xyxy(d):
            if 'x1' in d or 'y1' in d:
                a = float(d.get('x1', d.get('x', 0)) or 0)
                b = float(d.get('y1', d.get('y', 0)) or 0)
                c = float(d.get('x2', a) or a)
                e = float(d.get('y2', b) or b)
                return a, b, c, e
            a = float(d.get('x', 0) or 0)
            b = float(d.get('y', 0) or 0)
            return a, b, a + float(d.get('w', 0) or 0), b + float(d.get('h', 0) or 0)

        for wall in items:
            if wall.get('type') != 'wall':
                continue
            if wall.get('bearing') is False:
                continue
            wtype = str(wall.get('wall_type') or '').lower()
            if wtype == 'exterior' and wall.get('bearing') is not True:
                continue
            a, b, c, e = _xyxy(wall)
            if span_is_x:
                dist = min(abs(a - mid), abs(c - mid), abs(((a + c) / 2.0) - mid))
                if (a - mid) * (c - mid) <= 0:
                    dist = min(dist, 0.0)
                overlap = max(0.0, min(max(b, e), y1) - max(min(b, e), y0))
            else:
                dist = min(abs(b - mid), abs(e - mid), abs(((b + e) / 2.0) - mid))
                if (b - mid) * (e - mid) <= 0:
                    dist = min(dist, 0.0)
                overlap = max(0.0, min(max(a, c), x1) - max(min(a, c), x0))
            if dist <= tol + 1e-6 and overlap >= 24.0:
                return 1
        for fill in items:
            if fill.get('type') != 'joist_fill':
                continue
            if not str(fill.get('beam_size') or '').strip():
                continue
            a, b, c, e = _xyxy(fill)
            if span_is_x:
                if a - tol <= mid <= c + tol:
                    if max(0.0, min(e, y1) - max(b, y0)) >= 24.0:
                        return 1
            else:
                if b - tol <= mid <= e + tol:
                    if max(0.0, min(c, x1) - max(a, x0)) >= 24.0:
                        return 1
        return 0

    def _emit_floor_package(self, report: MaterialReport, sched: LumberSchedule,
                            joistfills: list[dict], settings: EstimatorSettings,
                            *, system: str, prefix: str = '',
                            force_cant: bool = False, with_posts: bool = False,
                            posts_placed: list | None = None):
        """2x10 with a 2x10 rim, or TJI / floor truss with a 1-3/4 in OSB rim.

        Joists still run the short side. The cantilever package uses the same
        8 ft rule. ``force_cant`` is the upper floor: a slab or post foundation
        under the first floor does not cancel it. Posts are the first floor only.
        """
        from code_tables import blocking_rows_required
        waste = settings.waste_pct
        posts_placed = posts_placed or []
        joist_lengths: list[float] = []
        band_lengths: list[float] = []
        block_lengths: list[float] = []
        total_posts = 0
        grid_pts: set = set()
        sp_x = settings.post_spacing_x_ft * 12
        sp_y = settings.post_spacing_y_ft * 12
        crawl = settings.foundation_type in ('footer_block', 'concrete_wall')
        max_stock = max(sched._stock) if getattr(sched, '_stock', None) else 16
        lumber = system in ('2x10', '2x12')
        squash_n = 0
        joist = '2x12' if system == '2x12' else '2x10'
        oc12 = self._floor_joist_oc(settings) if lumber else None
        if (with_posts and crawl and lumber and not force_cant and not prefix
                and len(joistfills) > 1
                and all(jf.get('_auto') for jf in joistfills)
                and self._whole_house_floor(report, sched, joistfills, settings,
                                            joist, float(oc12 or 16.0),
                                            posts_placed)):
            return
        for jf in joistfills:
            w, h = jf['w'], jf['h']
            span_in, bay_in, spacing = self._joist_span_bay(jf)
            if system == 'floor_truss':
                spacing = 24.0
            elif oc12:
                spacing = oc12
            num_interior = max(0, ceil_qty(bay_in / spacing) - 1)
            girders = self._floor_beam_lines(span_in, joist, spacing, settings,
                                             force_cant)
            span_ft = self._ft(span_in)
            # A joist longer than stock is two pieces lapped over a girder.
            pieces = 1
            if lumber and span_ft > max_stock:
                pieces = max(girders + 1,
                             ceil_qty(span_ft / max(1.0, max_stock - 0.5)))
            piece_ft = span_ft / pieces + (0.5 if pieces > 1 else 0.0)
            # Side rims (sawn lumber or 1-3/4" OSB band) are the end
            # members, same count as F03: ceil(bay/spacing) - 1.
            n_joists = num_interior
            for _ in range(n_joists * pieces):
                joist_lengths.append(piece_ft)
            band_lengths += [
                self._ft(bay_in), self._ft(bay_in),
                self._ft(span_in), self._ft(span_in),
            ]
            if lumber:
                # Mid-span rows per bay between girders (the girder row is
                # the cantilever-beam blocking line). Not used on a TJI
                # or floor-truss floor (OSB rim + 2x6 squash blocks).
                bays = girders + 1
                rows = blocking_rows_required(span_in / bays) * bays
                if rows > 0:
                    block_len_in = max(spacing - 1.5, 1.0)
                    for _ in range(rows * (num_interior + 1)):
                        block_lengths.append(self._ft(block_len_in))
            else:
                interior = self._engineered_interior_bearings(
                    jf, span_in, bay_in, girders, settings)
                squash_n += n_joists * (2 + interior)
            # The girder runs along the bay (the long side): the drawn post
            # spacing along it is the one on that axis.
            along_ft = (settings.post_spacing_y_ft if float(w) <= float(h)
                        else settings.post_spacing_x_ft)
            beam_posts = self._add_cantilever(
                report, sched, span_in, bay_in, spacing, joist, settings,
                where='second floor' if force_cant else None,
                force=force_cant, prefix=prefix, post_sp_ft=along_ft,
                joist_check=lumber, sawn_blocking=lumber) or 0
            if with_posts:
                if crawl:
                    # Crawl space: posts stand under the girders only; the
                    # foundation wall carries the perimeter. Each one gets a
                    # footing (_girder_post_footings), tightened ones included.
                    total_posts += beam_posts
                    self._girder_footing_posts += beam_posts
                else:
                    # Distinct grid points: a shared region edge is one post.
                    grid_pts |= self._grid_post_points(jf, settings)
                    # Posts added where a girder's posts were tightened.
                    total_posts += getattr(self, '_girder_added_posts', 0) if beam_posts else 0
            elif force_cant:
                # Every foundation: upper-floor cantilever posts are counted
                # (CQ r11). They get a cap and a base on the floor framing,
                # not a footing (_add_upper_girder_posts).
                self._upper_girder_posts += beam_posts
        if with_posts:
            total_posts += len(grid_pts) + len(posts_placed)

        if system == 'tji':
            jname = 'Engineered I-joist (TJI joist)'
            jnote = (
                'Size by manufacturer/PE. Running the short side at 16" o.c. '
                'Rim is 1-3/4" OSB band board. 2x6 squash (smash) blocks at '
                'each bearing, sitting on the sill plate.')
        elif system == 'floor_truss':
            jname = 'Open-web floor truss'
            jnote = (
                'Size by manufacturer/PE. Engineered floor truss at 24" o.c., '
                'running the short side. Rim is 1-3/4" OSB band board. '
                '2x6 squash (smash) blocks at each bearing, sitting on the '
                'sill plate.')
        elif system == '2x12' or oc12:
            jname = f'{joist} joist'
            jnote = (f'Running the short side'
                     + (' at 12" o.c.' if oc12 else '')
                     + f'. Rim is a matching {joist}.'
                     + (' Bay-length pieces lap over the cantilever.'
                        if any(self._ft(self._joist_span_bay(j)[0]) > max_stock
                               for j in joistfills) else ''))
        else:
            jname = '2x10 joist'
            jnote = 'Running the short side. Rim is a matching 2x10.'
        if joist_lengths:
            if lumber:
                for stock_len, count in sorted(sched.summarize(joist_lengths).items()):
                    adj = int(ceil_qty(count * (1 + waste / 100)))
                    report.add(self.CAT_SUB, f'{prefix}{jname} × {stock_len}\'',
                               adj, 'pcs', f'{jnote}  (+{waste:.0f}% waste)')
            else:
                # Manufacturer-ordered members: exact count, span in the
                # note, no invented stock length or depth.
                span_note = ''
                spans = sorted({round(self._ft(self._joist_span_bay(j)[0]), 1)
                                for j in joistfills})
                if len(spans) == 1:
                    span_note = f' {spans[0]:g} ft span.'
                report.add(self.CAT_SUB, f'{prefix}{jname}',
                           len(joist_lengths), 'pcs',
                           f'{len(joist_lengths)} pcs.{span_note} {jnote}')
        if band_lengths:
            band_counts: dict = {}
            if lumber:
                for run in band_lengths:
                    for stock, cnt in sched.fill_run_best(run * (1 + waste / 100)).items():  # B3 GC 12:00
                        band_counts[stock] = band_counts.get(stock, 0) + cnt
                rname = f'{joist} rim joist'
                rnote = f'{joist} rim joist on all four sides, matching the floor joists.'
                rim_extra = f' (+{waste:.0f}% waste)'
            else:
                rim_sched = LumberSchedule(list(OSB_RIM_STOCK_FT))
                for run in band_lengths:
                    for stock, cnt in rim_sched.fill_run_best(run).items():
                        band_counts[stock] = band_counts.get(stock, 0) + cnt
                rname = '1-3/4" OSB band board (OSB rim)'
                rnote = (
                    '1-3/4" OSB band board (rim) for the TJI or open-web '
                    'floor truss. Nested from stock '
                    + '/'.join(f'{s:g}' for s in OSB_RIM_STOCK_FT)
                    + ' ft (off-cuts are the waste).')
                rim_extra = ''
            for stock_len, count in sorted(band_counts.items()):
                report.add(self.CAT_SUB, f'{prefix}{rname} × {stock_len}\'',
                           count, 'pcs', rnote + rim_extra)
        if not lumber and squash_n:
            cut_in = SQUASH_BLOCK_CUT_IN.get(system) or SQUASH_BLOCK_CUT_IN['tji']
            packed = pack_cut_blocks(squash_n, cut_in, SQUASH_BLOCK_STOCK_FT)
            snote = (
                f'{squash_n} squash (smash) blocks at every joist bearing '
                f'(sill plates plus any center beam or wall), cut to joist '
                f'depth (size by manufacturer/PE) from stock 2x6. Yield is '
                f'a takeoff aid only, not a listed joist size.')
            for stock_len, count in sorted(packed.items()):
                report.add(self.CAT_SUB,
                           f'{prefix}2x6 squash block × {stock_len}\'',
                           count, 'pcs', snote)
        if block_lengths:
            bname = f'{joist} blocking' if lumber else 'TJI blocking'
            from takeoff_rules import nest_cut_pieces
            for stock_len, count in sorted(nest_cut_pieces(block_lengths, sched._stock,
                                                           waste).items()):
                adj = count
                report.add(self.CAT_SUB, f'{prefix}{bname} × {stock_len}\'',
                           adj, 'pcs', f'Mid-span blocking rows ({len(block_lengths)} '
                           f'blocks nested into stock, practice / owner default, '
                           f'not R502.7.1)')
        if with_posts and total_posts > 0:
            post_stock = sched.round_up(settings.post_height_ft + 0.5)
            report.add(self.CAT_SUB, f'PT {self._cant_post_size(settings)} post × {post_stock}\'',
                       total_posts, 'pcs',
                       f'{total_posts} posts × {post_stock} ft stock'
                       + ('  (under the cantilevers)' if crawl else ''))

    # ── OWNER6 (GC-check-OWNER5 #1): whole-house crawl floor ────────────────
    @classmethod
    def _floor_union_rects(cls, boxes_in):
        """Union of the floor regions as a cell grid, then rectangles taken
        largest first (the main body, then wings). Returns (rects, filled,
        xs, ys); rects are (x0, y0, x1, y1) in scene inches."""
        boxes = []
        for r in boxes_in:
            x0, y0, x1, y1 = cls._box(r)
            if x1 - x0 > 0.5 and y1 - y0 > 0.5:
                boxes.append((round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)))
        if not boxes:
            return [], None, [], []
        xs = sorted({b[0] for b in boxes} | {b[2] for b in boxes})
        ys = sorted({b[1] for b in boxes} | {b[3] for b in boxes})
        nx, ny = len(xs) - 1, len(ys) - 1
        filled = [[False] * ny for _ in range(nx)]
        for x0, y0, x1, y1 in boxes:
            for i in range(xs.index(x0), xs.index(x1)):
                for j in range(ys.index(y0), ys.index(y1)):
                    filled[i][j] = True
        # A hall or court enclosed by rooms is floor too (as _rect_union).
        outside = [[False] * ny for _ in range(nx)]
        stack = [(i, j) for i in range(nx) for j in (0, ny - 1)]
        stack += [(i, j) for j in range(ny) for i in (0, nx - 1)]
        while stack:
            i, j = stack.pop()
            if not (0 <= i < nx and 0 <= j < ny) or filled[i][j] or outside[i][j]:
                continue
            outside[i][j] = True
            stack.extend(((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)))
        for i in range(nx):
            for j in range(ny):
                if not outside[i][j]:
                    filled[i][j] = True
        used = [[False] * ny for _ in range(nx)]
        rects = []
        while True:
            best = None
            for i0 in range(nx):
                for j0 in range(ny):
                    if not filled[i0][j0] or used[i0][j0]:
                        continue
                    for i1 in range(i0, nx):
                        if not filled[i1][j0] or used[i1][j0]:
                            break
                        for j1 in range(j0, ny):
                            if not all(filled[i][j1] and not used[i][j1]
                                       for i in range(i0, i1 + 1)):
                                break
                            a = (xs[i1 + 1] - xs[i0]) * (ys[j1 + 1] - ys[j0])
                            if best is None or a > best[0] + 1e-6:
                                best = (a, i0, j0, i1, j1)
            if best is None:
                break
            _a, i0, j0, i1, j1 = best
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    used[i][j] = True
            rects.append((xs[i0], ys[j0], xs[i1 + 1], ys[j1 + 1]))
        return rects, filled, xs, ys

    def _whole_house_floor_geom(self, joistfills, settings, joist, spacing):
        """Plans and continuous Cantilever lines for the whole-house crawl
        floor (the same geometry the list uses). Returns (plans, lines) or
        None when the room-by-room path should run. lines are
        (length_in, span_eq, ori, c, a)."""
        rects, filled, xs, ys = self._floor_union_rects(joistfills)
        if not rects:
            return None
        nx, ny = len(xs) - 1, len(ys) - 1
        depth = self._JOIST_DEPTH_IN

        def fill(i, j):
            return 0 <= i < nx and 0 <= j < ny and filled[i][j]

        def spans(S_in):
            if S_in <= 96.01:
                return True
            req = self._takeoff_floor_joist(S_in / 12.0, spacing, settings)
            return req in depth and depth[req] <= depth.get(joist, 9.25)

        plans = []
        for k, (x0, y0, x1, y1) in enumerate(rects):
            w, h = x1 - x0, y1 - y0
            joists_y = w >= h            # joists run along y (span is h)
            S, L = (h, w) if joists_y else (w, h)
            if k == 0:
                n = self._floor_beam_lines(S, joist, spacing, settings)
                main_bay = S / (n + 1)
            else:
                # A wing whose span is no longer than the main body's joist
                # bay (the owner's accepted bay) or that the joist spans by
                # the table needs no center line of its own.
                n = (0 if spans(S) or S <= main_bay + 0.5
                     else self._floor_beam_lines(S, joist, spacing, settings))
            plans.append(dict(box=(x0, y0, x1, y1), joists_y=joists_y, S=S, L=L,
                              n=n, bay=S / (n + 1)))
        # Bearing edges with floor on the far side -> Cantilever lines.
        edge_runs: dict = {}
        for p in plans:
            x0, y0, x1, y1 = p['box']
            if p['joists_y']:
                for Y, far in ((y0, -1), (y1, 0)):
                    j = ys.index(Y)
                    for i in range(xs.index(x0), xs.index(x1)):
                        if fill(i, j + far if far else j):
                            if far == -1 and fill(i, j - 1) or far == 0 and fill(i, j):
                                edge_runs.setdefault(('h', Y), {}).setdefault(i, []).append(p['bay'])
            else:
                for X, far in ((x0, -1), (x1, 0)):
                    i = xs.index(X)
                    for j in range(ys.index(y0), ys.index(y1)):
                        if (far == -1 and fill(i - 1, j)) or (far == 0 and fill(i, j)):
                            edge_runs.setdefault(('v', X), {}).setdefault(j, []).append(p['bay'])
        lines = []      # (length_in, span_eq_in)
        for (ori, _c), cells in edge_runs.items():
            grid = xs if ori == 'h' else ys
            run = None
            for c in sorted(cells):
                if run and c == run[1] + 1:
                    run[1] = c
                    run[2] = max(run[2], sum(cells[c]))
                    continue
                if run:
                    lines.append((grid[run[1] + 1] - grid[run[0]], run[2],
                                  ori, _c, grid[run[0]]))
                run = [c, c, sum(cells[c])]
            if run:
                lines.append((grid[run[1] + 1] - grid[run[0]], run[2],
                              ori, _c, grid[run[0]]))
        if __import__('os').environ.get('DC_FLOOR_DEBUG'):
            print('WHOLE_FLOOR rects', rects, 'plans',
                  [(p['S'], p['L'], p['n'], p['joists_y']) for p in plans],
                  'edge lines', lines, flush=True)
        if not any(p['n'] for p in plans) and not lines:
            return None
        return plans, lines

    def crawl_cantilever_layout(self, joistfills, settings, joist, spacing,
                                extra_posts=()) -> dict | None:
        """Shared 3D / list members for the whole-house crawl: beam lines in
        plan inches and the interior post points (plus optional ceiling-beam
        bearing posts). Pads stay takeoff-only (below grade). None when the
        room-by-room path should run."""
        got = self._whole_house_floor_geom(joistfills, settings, joist, spacing)
        if not got:
            return None
        plans, raw = got
        post_sp = float(settings.post_spacing_x_ft or 8.0)
        members = []
        for p in plans:
            if not p['n']:
                continue
            x0, y0, x1, y1 = p['box']
            sp_p = self._house_cant_post_sp(p['S'], joist, spacing, settings, post_sp)
            for i in range(1, p['n'] + 1):
                off = p['S'] * i / (p['n'] + 1)
                members.append(
                    dict(ori='h', c=y0 + off, a=x0, length=p['L'], sp=sp_p) if p['joists_y'] else
                    dict(ori='v', c=x0 + off, a=y0, length=p['L'], sp=sp_p))
        for length_in, _span_eq, e_ori, e_c, e_a in raw:
            eq_e = min(max(_span_eq, 96.5), self._OWNER_ONE_BEAM_MAX_FT * 12.0)
            members.append(dict(ori=e_ori, c=e_c, a=e_a, length=length_in,
                                sp=self._house_cant_post_sp(eq_e, joist, spacing, settings, post_sp)))
        posts = []
        for ln in members:
            grid = self._grid_positions(ln['length'], ln.get('sp', post_sp) * 12.0, True)
            for g in grid[1:-1]:
                posts.append((ln['a'] + g, ln['c']) if ln['ori'] == 'h'
                             else (ln['c'], ln['a'] + g))
        posts.extend((float(x), float(y)) for x, y in (extra_posts or ()))
        uniq = []
        for px, py in posts:
            if not any((px - qx) ** 2 + (py - qy) ** 2 <= 36.0 for qx, qy in uniq):
                uniq.append((px, py))
        return dict(plans=plans, lines=members, posts=uniq,
                    post_sp=post_sp, joist=joist)

    def house_auto_joistfills(self, items, settings):
        """First-floor house joist regions exactly as calculate() builds them
        for the substructure (drawn fills plus _auto regions for bare rooms)."""
        rooms = [d for d in (items or []) if d.get('type') == 'room']
        walls = [d for d in (items or []) if d.get('type') == 'wall']
        fills = [d for d in (items or []) if d.get('type') == 'joist_fill']
        classify = str(getattr(settings, 'building_type', 'building')) == 'building'
        if not classify:
            return list(fills)
        model = self._building_model(rooms, walls, classify, self._stories_count(settings))
        open_rooms = model['open_rooms']
        deck_jf = [jf for jf in fills if self._center_inside(jf, open_rooms)]
        deck_ids = {id(jf) for jf in deck_jf}
        house_jf = [jf for jf in fills if id(jf) not in deck_ids]
        bare = [r for r in model['ground_cond']
                if not any(self._rects_overlap(r, jf) for jf in house_jf)]
        for reg in self._regions_for_rooms(bare):
            house_jf.append(dict(reg, type='joist_fill', direction='h', _auto=True))
        return house_jf

    def whole_house_crawl_members(self, items, settings, extra_posts=None) -> dict | None:
        """Cantilever lines and interior post points the list uses for a
        crawl house (OWNER4: two lines, eight posts including a dropped
        ceiling-beam bearing). None when the takeoff stays on the
        room-by-room path. Pads are not included."""
        system = self._floor_system_key(settings)
        lumber = system in ('2x10', '2x12')
        crawl = str(getattr(settings, 'foundation_type', '')) in (
            'footer_block', 'concrete_wall')
        if not (crawl and lumber):
            return None
        house_jf = self.house_auto_joistfills(items, settings)
        if not (len(house_jf) > 1 and all(jf.get('_auto') for jf in house_jf)):
            return None
        joist = '2x12' if system == '2x12' else '2x10'
        spacing = float(self._floor_joist_oc(settings) or 16.0)
        extra = list(extra_posts or ())
        extra.extend(self.ceiling_beam_inner_posts(items, settings))
        return self.crawl_cantilever_layout(
            house_jf, settings, joist, spacing, extra_posts=extra)

    def _whole_house_floor(self, report, sched, joistfills, settings, joist,
                           spacing, posts_placed) -> bool:
        """One crawl-space floor plan for the whole house (GC-check-OWNER5 #1).

        The floor regions are joined into rectangles (largest first). Joists
        run the short way of each rectangle. The main body takes the owner's
        one center Cantilever (girder) line; a wing gets one only when the
        joist cannot span it (2024 IRC Table R502.3.1(2)). Where a joist
        bearing edge has floor on both sides (no foundation wall, e.g. where
        an ell joins), that edge is a Cantilever line too. Each line is
        continuous across rooms and ends in the foundation walls (posts are
        the interior ones, at the post-spacing setting). Rim is the outline,
        nested by wall run, + waste. Blocking is at the Cantilever lines
        only: mid-span blocking is not required for 2x10/2x12 (R502.7.1).
        Returns False when the plan cannot be made (the room-by-room path
        then runs)."""
        got = self._whole_house_floor_geom(joistfills, settings, joist, spacing)
        if not got:
            return False
        plans, lines = got
        waste = settings.waste_pct
        stock = sorted(getattr(sched, '_stock', None) or STOCK_LENGTHS_FT)
        max_stock = stock[-1]
        depth = self._JOIST_DEPTH_IN

        total_posts = 0
        loads = []
        live = float(KY_DEFAULTS.get('floor_live_psf', 40)) + float(KY_DEFAULTS.get('dead_load_psf', 10))
        post_sp = float(settings.post_spacing_x_ft or 8.0)
        for p in plans:
            if p['n']:
                total_posts += self._add_cantilever(
                    report, sched, p['S'], p['L'], spacing, joist, settings,
                    post_sp_ft=post_sp, joist_check=True, sawn_blocking=True,
                    end_walls=True) or 0
                loads.append(p['bay'] / 12.0 * post_sp * live)
                x0, y0, x1, y1 = p['box']
                for i in range(1, p['n'] + 1):
                    off = p['S'] * i / (p['n'] + 1)
                    sp_p = self._house_cant_post_sp(p['S'], joist, spacing, settings, post_sp)
                    self._crawl_lines.append(
                        dict(ori='h', c=y0 + off, a=x0, length=p['L'],
                             floor_lb=loads[-1], sp=sp_p) if p['joists_y'] else
                        dict(ori='v', c=x0 + off, a=y0, length=p['L'],
                             floor_lb=loads[-1], sp=sp_p))
        for length_in, span_eq, e_ori, e_c, e_a in lines:
            # The edge line carries half a joist bay from each side: size it
            # as the center line of a floor that is both bays wide.
            eq = min(max(span_eq, 96.5), self._OWNER_ONE_BEAM_MAX_FT * 12.0)
            total_posts += self._add_cantilever(
                report, sched, eq, length_in, spacing, joist, settings,
                post_sp_ft=post_sp, joist_check=False, sawn_blocking=True,
                end_walls=True) or 0
            loads.append(span_eq / 2.0 / 12.0 * post_sp * live)
            self._crawl_lines.append(dict(ori=e_ori, c=e_c, a=e_a, length=length_in,
                                          floor_lb=loads[-1],
                                          sp=self._house_cant_post_sp(eq, joist, spacing,
                                                                      settings, post_sp)))

        joist_ft: list[float] = []
        iw = list(getattr(self, '_floor_int_walls', None) or [])
        doubled = 0
        for p in plans:
            x0, y0, x1, y1 = p['box']
            n_lines = max(0, ceil_qty(p['L'] / spacing) - 1)
            piece = self._ft(p['bay'])
            pieces = [piece] if piece <= max_stock else [piece / 2.0 + 0.5] * 2
            for _ in range(n_lines * (p['n'] + 1)):
                joist_ft.extend(pieces)
            # A partition parallel to the joists gets a doubled joist in
            # each bay it stands over.
            for w in iw:
                ax, ay, bx, by = (float(w.get('x1', 0)), float(w.get('y1', 0)),
                                  float(w.get('x2', 0)), float(w.get('y2', 0)))
                if p['joists_y'] and abs(ax - bx) < 1 and x0 + 2 < ax < x1 - 2:
                    a, b, s0 = min(ay, by), max(ay, by), y0
                elif not p['joists_y'] and abs(ay - by) < 1 and y0 + 2 < ay < y1 - 2:
                    a, b, s0 = min(ax, bx), max(ax, bx), x0
                else:
                    continue
                for k in range(p['n'] + 1):
                    lo, hi = s0 + k * p['bay'], s0 + (k + 1) * p['bay']
                    if min(b, hi) - max(a, lo) > 12.0:
                        joist_ft.extend(pieces)
                        doubled += 1
        jnote = ('Running the short side of each part of the house, joints '
                 'over the Cantilever lines. Rim is a matching ' + joist + '.'
                 + (f' Includes {doubled} doubled joists under partitions '
                    f'that run with the joists.' if doubled else ''))
        for stock_len, count in sorted(sched.summarize(joist_ft).items()):
            adj = int(ceil_qty(count * (1 + waste / 100)))
            report.add(self.CAT_SUB, f'{joist} joist × {stock_len}\'', adj, 'pcs',
                       f'{jnote}  (+{waste:.0f}% waste)')
        _area, perim_ft, edges = self._rect_union(joistfills)
        rim: dict = {}
        for (ax, ay), (bx, by) in edges:
            run_ft = math.hypot(bx - ax, by - ay) / 12.0
            for s, c in sched.fill_run_best(run_ft).items():
                rim[s] = rim.get(s, 0) + c
        extra = perim_ft * waste / 100.0
        if extra > 0.5:
            for s, c in sched.fill_run_best(extra).items():
                rim[s] = rim.get(s, 0) + c
        for stock_len, count in sorted(rim.items()):
            report.add(self.CAT_SUB, f'{joist} rim joist × {stock_len}\'', count, 'pcs',
                       f'{joist} rim on the {perim_ft:.0f} lf outline, nested by wall '
                       f'run (+{waste:.0f}% waste).')
        total_posts += len(posts_placed or [])
        self._girder_footing_posts += total_posts - len(posts_placed or [])
        if total_posts > 0:
            # Crawl post: grade to the bottom of the dropped line, plus 3 in
            # for the pad top and the cut (2 ft at a 30 in crawl, 2x10).
            crawl_in = float(getattr(settings, 'crawl_space_ht_in', 0) or 0)
            post_len = (max(1.0, math.ceil((crawl_in - depth.get(joist, 9.25) + 3.0)
                                           / 6.0 - 1e-9) / 2.0)
                        if crawl_in > 0 else float(settings.post_height_ft or 3.0) + 0.5)
            # Listed after the roof (_emit_crawl_posts): a dropped ceiling
            # beam that ends inside the house adds a post on the line below.
            self._crawl_posts = dict(n=total_posts, post_len=post_len,
                                     size=self._cant_post_size(settings),
                                     stock=stock)
        if loads:
            self._crawl_pad = dict(load_lb=max(loads), post_sp=post_sp,
                                   lines=list(self._crawl_lines),
                                   n_posts=total_posts - len(posts_placed or []))
        return True

    @staticmethod
    def _wall_story(w) -> int:
        try:
            return int(float(w.get('story') or 1))
        except (TypeError, ValueError):
            return 1

    def _girder_post_pads(self, report, settings, n: int) -> None:
        """Square pads under the crawl Cantilever posts, sized from the post
        load (floor live + dead from KY_DEFAULTS over the post's tributary
        area) on the presumptive soil bearing (KY_DEFAULTS). Preliminary:
        PE or supplier to confirm (point loads from a ceiling beam or a
        bearing wall above are not in this load)."""
        pad = self._crawl_pad
        soil = float(KY_DEFAULTS.get('soil_bearing_psf', 1500))
        post_w = 3.5 if self._cant_post_size(settings) == '4x4' else 5.5
        loads = self._crawl_post_loads(pad, n)
        groups: dict = {}
        for lb in loads:
            side = max(24, int(math.ceil(math.sqrt(lb / soil) * 12.0 / 2.0 - 1e-9)) * 2)
            # R403.1.1: the pad is at least as thick as it projects past the post.
            thick = max(self._CRAWL_PAD_THICK_IN,
                        int(math.ceil((side - post_w) / 2.0 - 1e-9)))
            g = groups.setdefault((side, thick), [0, 0.0])
            g[0] += 1
            g[1] = max(g[1], lb)
        raw = sum(c * (s / 12.0) ** 2 * t / 12.0 for (s, t), (c, _m) in groups.items())
        total = raw * (1 + settings.waste_pct / 100.0)
        cuyd = total / 27.0
        desc = ', '.join(f'{c} at {s}" x {s}" x {t}" (up to {m:.0f} lb, '
                         f'{m / soil:.2f} sf)'
                         for (s, t), (c, m) in sorted(groups.items()))
        note = (f'{n} pads sized by post load: {desc}. Load = floor '
                f'({pad["post_sp"]:g} ft post spacing, 50 psf) plus ceiling (20 psf) '
                f'and roof eave (30 psf) where a wall or eave stands over the post; '
                f'{soil:.0f} psf presumptive soil (2024 IRC R403.1.1, Table '
                f'R401.4.1(1)); pad thickness at least its projection past the post. '
                f'{raw:.1f} cu ft, +{settings.waste_pct:.0f}% waste. Preliminary: '
                f'the beams and pads must be sized by a licensed PE or the supplier.')
        if self._use_ready_mix(settings, cuyd, True):
            report.add(self.CAT_CONC, 'Cantilever post footing pad concrete (ready-mix)',
                       round(cuyd, 2), 'cu yd', note, section='Footings')
        else:
            bags = ceil_qty(total / 0.60 - 1e-9)
            report.add(self.CAT_CONC, 'Cantilever post footing pad 80 lb concrete bags',
                       bags, 'bags', f'{note} ({cuyd:.2f} cu yd, 0.60 cu ft per bag)',
                       section='Footings')
        base_model = ('Simpson ABA44' if self._cant_post_size(settings) == '4x4'
                      else 'Simpson CB66')
        self._add_or_sum_line(
            report, self.CAT_CONC, f'{base_model} cantilever post base', n, 'each',
            'Cast in the pad',
            lambda first: (f'{n} first-floor (cast in the pad) + {first} upper-floor '
                           f'cantilever posts'))
        self._add_or_sum_line(
            report, self.CAT_HW, self._cant_cap_desc(settings), n, 'each',
            'Cap at the cantilever (sized for its ply width)',
            lambda first: (f'{n} first-floor + {first} upper-floor cantilever posts, '
                           f'cap at the cantilever'))

    _CRAWL_PAD_THICK_IN = 10
    _PAD_CEILING_PSF = 20.0      # GC-check-MERGE-ALLACC 2.2 assumptions
    _PAD_ROOF_PSF = 30.0

    def _crawl_post_loads(self, pad, n: int) -> list:
        """Load (lb) on each of the n crawl posts: the floor each carries plus
        the ceiling (and the roof at an eave) of a wall standing right over it.
        Posts are placed on the planned lines at the post spacing, plus the
        ceiling-beam bearing posts. When the placed count is not n, every post
        takes the largest floor load."""
        lines = list(pad.get('lines') or ())
        post_sp = float(pad['post_sp'])
        pts = []        # (ori, perp, along, floor_lb)
        for ln in lines:
            for g in self._grid_positions(ln['length'], ln.get('sp', post_sp) * 12.0, True)[1:-1]:
                pts.append((ln['ori'], ln['c'], ln['a'] + g, ln['floor_lb']))
        for (px, py) in getattr(self, '_ceiling_beam_post_pts', None) or ():
            best = None
            for ln in lines:
                perp, along = (py, px) if ln['ori'] == 'h' else (px, py)
                d = abs(perp - ln['c'])
                if (d <= 12.0 and ln['a'] - 12.0 <= along <= ln['a'] + ln['length'] + 12.0
                        and (best is None or d < best[0])):
                    best = (d, ln['ori'], ln['c'], along, ln['floor_lb'])
            if best:
                pts.append(best[1:])
        if len(pts) != n or not lines:
            return [float(pad['load_lb'])] * n
        walls = list(getattr(self, '_pad_walls', None) or ())
        roofs = list(getattr(self, '_pad_roofs', None) or ())
        out = []
        for ori, c, along, floor_lb in pts:
            trib = floor_lb / (post_sp * 50.0)          # ft of floor each post carries
            under = None
            for w in walls:
                try:
                    x1, y1 = float(w.get('x1')), float(w.get('y1'))
                    x2, y2 = float(w.get('x2')), float(w.get('y2'))
                except (TypeError, ValueError):
                    continue
                p1, p2 = ((x1, y1), (x2, y2)) if ori == 'h' else ((y1, x1), (y2, x2))
                if abs(p1[1] - c) > 6.0 or abs(p2[1] - c) > 6.0:
                    continue
                lo, hi = sorted((p1[0], p2[0]))
                if lo + 12.0 < along < hi - 12.0:
                    under = w
                    break
            load = floor_lb
            if under is not None:
                eave_ft = 0.0
                for rf in roofs:
                    try:
                        rx, ry = float(rf.get('x')), float(rf.get('y'))
                        rw, rh = float(rf.get('w')), float(rf.get('h'))
                    except (TypeError, ValueError):
                        continue
                    ridge_x = str(rf.get('ridge') or '').lower() == 'x'
                    if ridge_x and ori == 'h':
                        edges, span, a0, a1 = (ry, ry + rh), rh, rx, rx + rw
                    elif not ridge_x and ori == 'v' and str(rf.get('ridge') or '').lower() == 'y':
                        edges, span, a0, a1 = (rx, rx + rw), rw, ry, ry + rh
                    else:
                        continue
                    if (any(abs(e - c) <= 6.0 for e in edges)
                            and a0 - 6.0 <= along <= a1 + 6.0):
                        eave_ft = max(eave_ft, span / 12.0 / 4.0)   # half the rafter run
                exterior = str(under.get('wall_type') or '').startswith('exterior')
                ceil_ft = trib / 2.0 if (exterior or eave_ft) else trib
                load += ceil_ft * post_sp * self._PAD_CEILING_PSF
                load += eave_ft * post_sp * self._PAD_ROOF_PSF
            out.append(load)
        return out

    def _emit_crawl_posts(self, report, settings) -> None:
        """Whole-house crawl posts and pads, after the roof so a dropped
        ceiling beam's interior bearing post is one of them (GC P0-H5)."""
        cp = getattr(self, '_crawl_posts', None)
        if not cp:
            return
        self._crawl_posts = None
        extra = int(getattr(self, '_ceiling_beam_posts', 0) or 0)
        n = cp['n'] + extra
        if int(getattr(self, '_upper_girder_posts', 0) or 0) > 0:
            msg = ('Upper-floor posts bear on the floor framing and their loads are '
                   'not in the crawl pad sizes (the posts may not sit over the crawl '
                   'posts). Those beams and pads must be sized by a licensed PE; the '
                   'pad sizes listed are a preliminary estimate, not final.')
            if msg not in report.warnings:
                report.warnings.append(msg)
        # OWNER6: short posts use the shared short-piece rule (shortest
        # stock that holds one post, k per stick): 9 x 2 ft = 3 x 8 ft.
        from takeoff_rules import nest_short_pieces
        why = (f' (includes {extra} under the dropped ceiling beam bearing)'
               if extra else '')
        # OWNER7 (GC 2.2): the cut pieces carry the job waste, 8 x 1.1 = 9.
        waste = float(getattr(settings, 'waste_pct', 0) or 0)
        n_cut = int(ceil_qty(n * (1 + waste / 100.0) - 1e-9))
        if n_cut > n:
            why += f' + {waste:.0f}% waste = {n_cut} cut pieces'
        for stock_len, count in sorted(nest_short_pieces(
                [cp['post_len']] * n_cut, cp['stock']).items()):
            note = (f"{n} posts about {cp['post_len']:g} ft long, cut from "
                    f'stock (under the cantilevers){why}')
            # One post line per stock: the upper-floor cantilever posts (added
            # before the roof) join this line, as on the per-room path.
            up_ln = next((ln for ln in report.lines
                          if ln.category == self.CAT_SUB
                          and ln.description == f"PT {cp['size']} cantilever post × {stock_len}'"
                          and 'upper floor' in (ln.notes or '')), None)
            if up_ln is not None:
                up = int(up_ln.qty)
                up_ln.qty = up + count
                up_ln.notes = (f'{up + count} pcs: {note}; + {up} upper-floor posts '
                               f'(bear on the cantilever or blocking below)')
                up_ln.refresh_list_fields(report._style_for(up_ln.category))
                continue
            report.add(self.CAT_SUB, f"PT {cp['size']} post × {stock_len}'", count, 'pcs',
                       note)
        pads = int(getattr(self, '_girder_footing_posts', 0) or 0) + extra
        if (pads > 0 and getattr(self, '_crawl_pad', None)
                and getattr(self, '_crawl_pads_ok', False)):
            self._girder_post_pads(report, settings, pads)

    def _ceiling_beam_plan(self, bad_ends, scene_items) -> list:
        """Geometry of dropped LVL ceiling beams (GC P0-H5): each record is
        {ori, c, lo, hi, a_end, b_end, ends, inner, length_ft}. Inner ends
        are the ones not on an exterior wall (a crawl post each, when a
        whole-house floor plan is in play)."""
        groups: dict = {}
        for rec in bad_ends or ():
            px, py, along_y, box = rec[0], rec[1], rec[2], rec[3]
            key = ('v', round(px)) if along_y else ('h', round(py))
            groups.setdefault(key, []).append((px, py, box))
        walls = [w for w in (scene_items or []) if isinstance(w, dict)
                 and w.get('type') == 'wall']

        def on_wall(px, py, exterior_only):
            for w in walls:
                if exterior_only and not str(w.get('wall_type') or '').startswith('exterior'):
                    continue
                try:
                    x1, y1 = float(w.get('x1')), float(w.get('y1'))
                    x2, y2 = float(w.get('x2')), float(w.get('y2'))
                except (TypeError, ValueError):
                    continue
                dx, dy = x2 - x1, y2 - y1
                L2 = dx * dx + dy * dy
                t = 0.0 if L2 <= 1e-9 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
                if math.hypot(px - (x1 + t * dx), py - (y1 + t * dy)) <= self.JOIST_END_TOL_IN:
                    return True
            return False

        out = []
        for (ori, c), ends in sorted(groups.items(), key=lambda kv: str(kv[0])):
            if len(ends) < 3:
                continue
            k = 0 if ori == 'h' else 1
            e_lo = min((x, y)[k] for x, y, _b in ends)
            e_hi = max((x, y)[k] for x, y, _b in ends)
            stops = {min(b[k] for _x, _y, b in ends), max(b[k + 2] for _x, _y, b in ends)}
            tol = self.JOIST_END_TOL_IN
            for w in walls:
                try:
                    x1, y1 = float(w.get('x1')), float(w.get('y1'))
                    x2, y2 = float(w.get('x2')), float(w.get('y2'))
                except (TypeError, ValueError):
                    continue
                p1, p2 = ((x1, y1), (x2, y2)) if k == 0 else ((y1, x1), (y2, x2))
                if abs(p1[1] - c) <= tol and abs(p2[1] - c) <= tol:
                    stops.update((p1[0], p2[0]))
                elif abs(p1[0] - p2[0]) <= 1.0 and min(p1[1], p2[1]) - tol <= c <= max(p1[1], p2[1]) + tol:
                    stops.add(p1[0])
            lo = max([s for s in stops if s <= e_lo + 1.0] or [e_lo])
            hi = min([s for s in stops if s >= e_hi - 1.0] or [e_hi])
            a_end, b_end = ((lo, c), (hi, c)) if ori == 'h' else ((c, lo), (c, hi))
            length_ft = int(math.ceil((hi - lo) / 12.0 - 1e-9))
            if length_ft <= 0:
                continue
            inner = [e for e in (a_end, b_end) if not on_wall(e[0], e[1], True)]
            out.append(dict(ori=ori, c=c, lo=lo, hi=hi, a_end=a_end, b_end=b_end,
                            ends=ends, inner=inner, length_ft=length_ft))
        return out

    def ceiling_beam_inner_posts(self, items, settings) -> list:
        """Crawl-post points under dropped LVL ceiling-beam inner bearings,
        using the same piece joist lines and end-support check as the list."""
        lines = self.piece_ceiling_joist_lines(items, settings) or []
        if not lines:
            return []
        from collections import defaultdict
        by = defaultdict(list)
        for ln in lines:
            by[ln.get('plate_in')].append(ln)
        bad = []
        for plate, group in by.items():
            chk = self.joist_end_support(group, items, plate, settings)
            bad.extend(chk.get('all_bad') or [])
        plan = self._ceiling_beam_plan(bad, items)
        return [e for rec in plan for e in rec['inner']]

    def _ceiling_beam_lines(self, report, bad_ends, scene_items, settings,
                            label: str = '') -> set:
        """Dropped LVL ceiling beam where ceiling-joist ends stop on one line
        with no wall under them (an open Living/Dining, GC P0-H5). Ends are
        grouped by their line; 3 or more on one line get a beam the full
        width of the rooms they come from. A beam end that is not on an
        exterior wall bears on a built-up post in the wall, carried down to
        the floor Cantilever line (one more crawl post). Returns the ends
        the beams carry. Size by the LVL supplier or a licensed PE."""
        carried = set()
        for rec in self._ceiling_beam_plan(bad_ends, scene_items):
            ends, inner, length_ft = rec['ends'], rec['inner'], rec['length_ft']
            post_txt = ''
            if inner and getattr(self, '_crawl_posts', None):
                self._ceiling_beam_posts += len(inner)
                self._ceiling_beam_post_pts.extend(inner)
                post_txt = (f' {len(inner)} end(s) inside the house bear on a '
                            f'built-up post in the wall, carried down to the floor '
                            f'Cantilever line by one more crawl post each.')
            elif inner:
                post_txt = (f' {len(inner)} end(s) inside the house bear on a '
                            f'built-up post in the wall, carried to the foundation.')
            where = f' on roof piece "{label}"' if label else ''
            report.add(self.CAT_ROOF, f"LVL dropped ceiling beam × {length_ft}'", 1, 'pcs',
                       f'{len(ends)} ceiling joist ends{where} stop on this line with '
                       f'no wall under them; they lap on top of a dropped beam so the '
                       f'joists stay continuous ({_T.cite("ceiling_joist_lap")}). '
                       f'Built-up studs at each wall bearing.{post_txt} '
                       f'Size by the LVL supplier or a licensed PE.')
            # OWNER6: the end is still flagged (a missing wall is not hidden);
            # the list carries it on the dropped beam until a wall is drawn.
            where = f' on roof piece "{label}"' if label else ''
            msg = (f'{len(ends)} ceiling joist ends{where} have no drawn wall or beam '
                   f'under it: a dropped LVL ceiling beam is listed to carry them. '
                   f'Draw the wall if one is meant; size the beam by the LVL '
                   f'supplier or a licensed PE.')
            if msg not in report.warnings:
                report.warnings.append(msg)
            for px, py, _b in ends:
                carried.add((round(px, 2), round(py, 2)))
        return carried

    def _calc_substructure(self, report: MaterialReport,
                           sched: LumberSchedule,
                           joistfills: list[dict],
                           posts_placed: list[dict],
                           settings: EstimatorSettings):

        system = self._floor_system_key(settings)
        enclosed = settings.building_type in ('building', 'garage', 'shed')
        if system and enclosed:
            self._emit_floor_package(
                report, sched, joistfills, settings, system=system,
                prefix='', force_cant=False, with_posts=True,
                posts_placed=posts_placed)
            return

        joist_size = settings.joist_size
        sp_x = settings.post_spacing_x_ft * 12
        sp_y = settings.post_spacing_y_ft * 12
        post_ht_ft = settings.post_height_ft

        all_joist_lengths: list[float] = []
        all_band_lengths:  list[float] = []
        all_block_lengths: list[float] = []
        total_post_count = 0
        deck_beam_posts = 0
        grid_pts: set = set()
        self._last_deck_beam_plies = 0
        crawl_house = (settings.building_type not in ('deck', 'porch')
                       and settings.foundation_type in ('footer_block', 'concrete_wall'))

        from code_tables import blocking_rows_required

        for jf in joistfills:
            w = jf['w']   # scene inches
            h = jf['h']
            joist_span_in, bay_in, spacing = self._joist_span_bay(jf)
            num_spaces   = bay_in / spacing
            num_interior = max(0, ceil_qty(num_spaces) - 1)
            # Band / rim: 2 along the bay (parallel to joists) + 2 headers
            band_len1_in = bay_in
            band_len2_in = joist_span_in

            # Interior joists
            for _ in range(num_interior):
                all_joist_lengths.append(self._ft(joist_span_in))

            # Band / rim boards: 2 parallel to joist run + 2 headers
            all_band_lengths.append(self._ft(band_len1_in))   # rim side 1
            all_band_lengths.append(self._ft(band_len1_in))   # rim side 2
            all_band_lengths.append(self._ft(band_len2_in))   # header end 1
            all_band_lengths.append(self._ft(band_len2_in))   # header end 2

            # Blocking rows per IRC practice; pieces fill every joist bay
            # including the gaps to the rim boards (interior + 1).
            rows = blocking_rows_required(joist_span_in)
            if rows > 0:
                num_blocks = num_interior + 1
                block_len_in = max(spacing - 1.5, 1.0)
                for _ in range(rows * num_blocks):
                    all_block_lengths.append(self._ft(block_len_in))

            # Deck or crawl space: a span over 8 ft also needs a dropped beam.
            free_deck = settings.building_type == 'deck' and not crawl_house
            beam_posts = self._add_cantilever(report, sched, joist_span_in, bay_in, spacing,
                                 joist_size, settings,
                                 post_sp_ft=(settings.post_spacing_y_ft
                                             if float(w) <= float(h)
                                             else settings.post_spacing_x_ft),
                                 end_beam=free_deck)
            if free_deck and beam_posts:
                # qb-gc3 fix 9: posts under the beam lines only, no grid.
                total_post_count += beam_posts
                deck_beam_posts += beam_posts
                continue

            if crawl_house:
                # Crawl space: the foundation wall carries the perimeter;
                # posts stand under the girders only (as the 2x10 floor
                # package does), each on a footing (CQ r9).
                total_post_count += beam_posts
                self._girder_footing_posts += beam_posts
                continue
            # Post grid for this fill region (distinct points: a shared
            # region edge is one post, as the footings count it), plus any
            # posts added where a house girder's posts were tightened.
            grid_pts |= self._grid_post_points(jf, settings)
            if beam_posts:
                total_post_count += getattr(self, '_girder_added_posts', 0)
        total_post_count += len(grid_pts)

        # Add explicitly placed PostItems
        total_post_count += len(posts_placed)
        if deck_beam_posts:
            self._deck_beam_post_total = total_post_count

        # Post lumber: height + 6 in min below grade (footing)
        post_len_ft = post_ht_ft + 0.5   # 6 in below grade
        post_size = settings.post_size   # '4x4' or '6x6'
        # 3-ply (or more) deck/porch beam: 6x6 so each ply has full
        # bearing (IRC R507.5.1). House girders keep settings.post_size.
        if (settings.building_type in ('deck', 'porch')
                and getattr(self, '_last_deck_beam_plies', 0) >= 3):
            post_size = '6x6'
        elif crawl_house:
            post_size = self._cant_post_size(settings)

        waste = settings.waste_pct

        if all_joist_lengths:
            summary = sched.summarize(all_joist_lengths)
            # Apply waste by inflating counts
            for stock_len, count in sorted(summary.items()):
                adj = int(ceil_qty(count * (1 + waste / 100)))
                report.add(self.CAT_SUB,
                            f'{joist_size} joist × {stock_len}\'',
                            adj, 'pcs',
                            f'{adj} pcs @ {stock_len} ft, running the short side'
                            f'  (+{waste:.0f}% waste)')

        if all_band_lengths:
            # Rim/band boards are CONTINUOUS runs — cut efficiently from stock.
            band_counts: dict = {}
            for run in all_band_lengths:
                for stock, cnt in sched.fill_run_best(run * (1 + waste / 100)).items():  # B3 GC 12:00
                    band_counts[stock] = band_counts.get(stock, 0) + cnt
            for stock_len, count in sorted(band_counts.items()):
                report.add(self.CAT_SUB,
                            f'{joist_size} band/rim board × {stock_len}\'',
                            count, 'pcs',
                            f'Perimeter + headers (+{waste:.0f}% waste)')

        if all_block_lengths:
            from takeoff_rules import nest_cut_pieces
            summary = nest_cut_pieces(all_block_lengths, sched._stock, waste)
            for stock_len, count in sorted(summary.items()):
                adj = count
                report.add(self.CAT_SUB,
                            f'{joist_size} blocking × {stock_len}\'',
                            adj, 'pcs', f'Mid-span blocking rows ({len(all_block_lengths)} '
                            f'blocks nested into stock, practice / owner default, '
                            f'not R502.7.1)')

        if total_post_count > 0:
            post_stock = sched.round_up(post_len_ft)
            report.add(self.CAT_SUB, f'{"PT " if crawl_house else ""}{post_size} post × {post_stock}\'',
                       total_post_count, 'pcs',
                       f'{total_post_count} posts × {post_stock} ft stock'
                       + ('  (under the cantilevers)' if crawl_house else ''))

    # ── Deck on a house (its own section) ────────────────────────────────────

    @staticmethod
    def _deck_board_stock(sched: LumberSchedule, run_ft: float) -> int:
        """The one deck-board length picker (Wren r7), for every deck path:
        the shortest stock that covers the board run, else the longest."""
        top = max(sched._stock)
        return sched.round_up(run_ft) if run_ft <= top else top

    @staticmethod
    def _deck_board_row(stocks_ft, run_in: float, sp_in: float,
                        banned: frozenset = frozenset()):
        """One row of deck boards over a run longer than any stock (CQ r7):
        [(stock_ft, cut_in), ...] whose butt joints all land on a joist
        (a multiple of the joist spacing from the start) and that wastes the
        least; then fewest pieces. ``banned`` joints are taken by the row
        beside it, so the two rows stagger. None if no row fits."""
        run = round(float(run_in), 1)
        sp = float(sp_in) if sp_in and sp_in > 0 else 16.0
        stocks = sorted({int(x) for x in stocks_ft}, reverse=True)
        memo: dict = {}

        def best(p: float):
            if p in memo:
                return memo[p]
            rem = round(run - p, 1)
            opts = []
            for S in stocks:
                L = S * 12.0
                if L >= rem - 1e-6:
                    opts.append(((round(L - rem, 1), 1), ((S, rem),)))
                    continue
                k = int(L // sp + 1e-9)
                for kk in range(k, 0, -1):
                    c = round(kk * sp, 1)
                    q = round(p + c, 1)
                    if q >= run - 1e-6 or q in banned:
                        continue
                    sub = best(q)
                    if sub is None:
                        continue
                    (w, n), seq = sub
                    opts.append(((round(w + L - c, 1), n + 1), ((S, c),) + seq))
            memo[p] = min(opts) if opts else None
            return memo[p]
        got = best(0.0)
        return list(got[1]) if got else None

    @classmethod
    def _deck_board_runs(cls, sched: LumberSchedule, run_in: float, sp_in: float,
                         rows: int) -> dict:
        """Board pieces for ``rows`` rows over one run. A run a stock length
        covers is one board per row. A longer run is cut into stock pieces
        that break over joists, rows alternating two layouts (A, B) so the
        butt joints stagger (CQ r7). Returns stock counts, the joint
        positions (inches from the start) and a plain note."""
        run_ft = run_in / 12.0
        if run_ft <= max(sched._stock) + 1e-6:
            b = cls._deck_board_stock(sched, run_ft)
            return {'counts': {b: rows}, 'joints': [], 'per_row_joints': 0.0, 'note': ''}
        a = cls._deck_board_row(sched._stock, run_in, sp_in) or []
        ja = [round(sum(c for _s, c in a[:i + 1]), 1) for i in range(len(a) - 1)]
        b = cls._deck_board_row(sched._stock, run_in, sp_in, frozenset(ja)) or a
        jb = [round(sum(c for _s, c in b[:i + 1]), 1) for i in range(len(b) - 1)]
        na, nb = (rows + 1) // 2, rows // 2
        counts: dict = {}
        for row, n in ((a, na), (b, nb)):
            for S, _c in row:
                counts[S] = counts.get(S, 0) + n
        lay = lambda r: '+'.join(f"{S}'" for S, _c in r)
        note = (f'{rows} rows over a {run_ft:.1f} ft run: rows alternate '
                f'{lay(a)} / {lay(b)}, butt joints on joists and staggered')
        per_row = (len(ja) * na + len(jb) * nb) / rows if rows else 0.0
        return {'counts': counts, 'joints': sorted(set(ja) | set(jb)),
                'per_row_joints': per_row, 'note': note}

    def _add_deck_stair_lines(self, report: MaterialReport, sched: LumberSchedule,
                              cat: str, pre: str, label: str, rise_in: float,
                              along_in: float, settings: EstimatorSettings) -> None:
        """Deck stair takeoff from takeoff_rules.deck_stair_plan (GC-A12).

        Rise is the deck height the estimate uses (post height); the 3D
        side deck reads grade from the foundation (CQ-05, Batch 4 picks the
        side). Stringers 2x12 PT at 18" o.c. max, treads = risers - 1,
        handrail at 4+ risers (2024 IRC R320), guards and closed risers over
        30" (R321.1, R318.7.5.1), bottom landing pad (R318.7.6)."""
        import takeoff_rules as _tr
        plan = _tr.deck_stair_plan(rise_in, along_in)
        if not plan:
            return
        ed = _tr.ED
        n, tr, w = plan['risers'], plan['treads'], plan['width_in']
        what = (f'{n} risers @ {plan["riser_in"]:.2f}" (max 7-3/4"), {tr} treads @ '
                f'{plan["tread_in"]:g}", {w:.0f}" wide')
        s_stock = sched.round_up(plan['stringer_len_in'] / 12.0)
        report.add(cat, f"{pre}PT 2x12 deck stair stringer × {s_stock}'",
                   plan['stringers'], 'pcs',
                   f"{plan['stringers']} stringers at 18\" o.c. max; {what} "
                   f'({ed} R318.7.5)')
        tread_boards = _tr.nest_cut_pieces([w / 12.0] * (2 * tr), sched._stock)
        for stock, cnt in sorted(tread_boards.items()):
            report.add(cat, f"{pre}Deck stair tread board (to match decking) × {stock}'",
                       cnt, 'pcs', f'2 boards per tread, {tr} treads × {w:.0f}" (nested)')
        if plan['closed_risers']:
            risers = _tr.nest_cut_pieces([w / 12.0] * n, sched._stock)
            for stock, cnt in sorted(risers.items()):
                report.add(cat, f"{pre}PT 1x8 deck stair riser board × {stock}'", cnt, 'pcs',
                           f'{n} closed risers: stair rise over 30", a 4" sphere must not '
                           f'pass the riser openings ({ed} R318.7.5.1)')
        rail_stock = sched.round_up(plan['stringer_len_in'] / 12.0)
        if plan['handrail']:
            report.add(cat, f"{pre}Graspable deck stair handrail × {rail_stock}'", 2, 'pcs',
                       f'Both sides, 34-38" above the tread nosings, graspable grip '
                       f'({ed} R320)')
            report.add(cat, f'{pre}Handrail bracket', 2 * 3, 'each', '3 per handrail')
        if plan['guard']:
            report.add(cat, f"{pre}PT 4x4 stair guard post × {sched.round_up(4.0)}'", 2, 'pcs',
                       f'Bottom posts, guards on both open sides over 30" ({ed} R321.1)')
            bal = 2 * int(ceil_qty(plan['run_in'] / 5.0 - 1e-9))
            report.add(cat, f"{pre}PT 2x2 stair baluster × 3'", bal, 'pcs',
                       f'5" o.c. along both sides, opening under 4-3/8" on the stair '
                       f'({ed} R321.1.3)')
        pad_cuft = (w + 12.0) * _tr.DECK_STAIR_LANDING_DEPTH_IN * 4.0 / 1728.0
        # One supply per job (ready-mix or bags, READY_MIX_MIN_CUYD rule).
        self._add_concrete(report, f'{pre}Deck stair landing pad concrete (ready-mix)',
                           pad_cuft, settings,
                           f'{w + 12:.0f}" × {_tr.DECK_STAIR_LANDING_DEPTH_IN:.0f}" × 4" pad '
                           f'at the bottom ({ed} R318.7.6)',
                           bag_desc=f'{pre}Deck stair landing pad 80 lb concrete bags',
                           category=cat)
        report.add(cat, f'{pre}Simpson LSC stair stringer connector (ZMAX)',
                   plan['stringers'], 'each', f'One per stringer at the rim ({ed} R507.2.3)')
        report.add(cat, f'{pre}3" stair screws (treads, risers)',
                   (2 * tr + (n if plan['closed_risers'] else 0)) * plan['stringers'] * 2,
                   'each', '2 per board per stringer')
    # ── OWNER5 (GC-17 P0-D1/P0-D2/P1-D1..D3): attached deck, deck stair ──────
    # App takeoff assumptions for a deck stair (not code values; the code
    # limits come from code_tables): stringers at most 18" apart, treads two
    # deck boards wide, a 36" deep landing pad 4" thick, 60 lb bags at 0.45
    # cu ft each, the cut allowance on a stringer, and the tread overhang.
    _DECK_STAIR_STRINGER_OC_IN = 18.0
    _DECK_STAIR_LANDING_DEPTH_IN = 36.0
    _DECK_STAIR_LANDING_THICK_IN = 4.0
    _DECK_STAIR_BAG_CUFT = 0.45
    _DECK_STAIR_STRINGER_CUT_IN = 10.0
    _DECK_STAIR_TREAD_OVERHANG_IN = 2.0
    _DECK_FX_TOL_IN = 6.0
    _DECK_BOARD_IN = 1.0             # deck board thickness on the joists

    @staticmethod
    def _deck_room_height_in(room: dict):
        """The deck room's entered 'Deck height' (in above grade), or None."""
        try:
            from code_checks_irc import entered_deck_height_in
            return entered_deck_height_in(room)
        except Exception:
            return None

    def _deck_rooms_of(self, rooms: list[dict]) -> list[dict]:
        return [r for r in rooms or []
                if _tr_label_is_deck(r.get('label', ''))
                or self._has_word(r.get('label', ''), ('balcony',))]

    def _attached_deck_plan(self, rooms: list[dict], walls: list[dict],
                            settings) -> dict | None:
        """Deck project with a host house drawn beside the deck: the deck
        rooms and the host rooms, else None (a freestanding deck)."""
        decks = self._deck_rooms_of(rooms)
        if not decks:
            return None
        model = self._building_model(list(rooms), list(walls), True,
                                     self._stories_count(settings))
        hosts = [r for r in model['ground_enc'] if r not in decks]
        if not hosts:
            return None
        return {'decks': [r for r in model['open_rooms'] if r in decks] or decks,
                'hosts': hosts}

    def _split_deck_fixtures(self, decks: list[dict], fixtures: list[dict]):
        """Straight stairs and guard symbols drawn at a deck room are that
        deck's stair and guard (taken off once, under the deck). Returns the
        fixtures left for the fixture takeoff."""
        from code_tables import STAIR_FIXTURE_KINDS, GUARD_FIXTURES
        self._deck_fx = {}
        if not decks:
            return fixtures
        tol = self._DECK_FX_TOL_IN
        left = []
        for fx in fixtures:
            ft = fx.get('fixture_type')
            kind = ('stair' if STAIR_FIXTURE_KINDS.get(ft) == 'straight'
                    else 'guard' if ft in GUARD_FIXTURES else None)
            hit = None
            if kind:
                fx0, fy0, fx1, fy1 = self._box(fx)
                for r in decks:
                    x0, y0, x1, y1 = self._box(r)
                    if not (fx0 > x1 + tol or fx1 < x0 - tol
                            or fy0 > y1 + tol or fy1 < y0 - tol):
                        hit = r
                        break
            if hit is None:
                left.append(fx)
            else:
                self._deck_fx.setdefault(id(hit), []).append((kind, fx))
        return left

    def _deck_stair_side(self, room: dict, fx: dict):
        """(side, start_in, width_in) of a stair on the deck room edge it
        touches. side is 'n', 's', 'w' or 'e'; start/width run along that edge."""
        x0, y0, x1, y1 = self._box(room)
        a0, b0, a1, b1 = self._box(fx)
        cx, cy = (a0 + a1) / 2.0, (b0 + b1) / 2.0
        d = {'n': abs(cy - y0), 's': abs(cy - y1), 'w': abs(cx - x0), 'e': abs(cx - x1)}
        side = min(d, key=d.get)
        if side in ('n', 's'):
            s, e = max(a0, x0), min(a1, x1)
            return side, s - x0, max(0.0, e - s)
        s, e = max(b0, y0), min(b1, y1)
        return side, s - y0, max(0.0, e - s)

    def _house_deck_geo(self, room: dict, house_rooms: list[dict],
                        fills: list[dict], settings, n_drawn: int = 0) -> dict:
        """Deck geometry the takeoff and Code Check share: ledger side, joist,
        beam, posts per beam, post height above grade and footing diameter."""
        from code_tables import min_deck_joist, deck_footing_order_dia_in
        rx0, ry0, rx1, ry1 = self._box(room)
        W, H = rx1 - rx0, ry1 - ry0
        tol = 24.0
        ledger_axis = None
        ledger_side = None
        for hr in house_rooms or []:
            hx0, hy0, hx1, hy1 = self._box(hr)
            ox = min(rx1, hx1) - max(rx0, hx0)
            oy = min(ry1, hy1) - max(ry0, hy0)
            if ox > 12 and (abs(ry0 - hy1) <= tol or abs(ry1 - hy0) <= tol):
                ledger_axis = 'x'
                ledger_side = 'n' if abs(ry0 - hy1) <= tol else 's'
                break
            if oy > 12 and (abs(rx0 - hx1) <= tol or abs(rx1 - hx0) <= tol):
                ledger_axis = 'y'
                ledger_side = 'w' if abs(rx0 - hx1) <= tol else 'e'
                break
        if ledger_axis == 'x':
            ledger_in, span_in = W, H
        elif ledger_axis == 'y':
            ledger_in, span_in = H, W
        else:
            ledger_in, span_in = max(W, H), min(W, H)
        L_ft, span_ft = ledger_in / 12.0, span_in / 12.0
        sp = float((fills[0].get('spacing') if fills else 16) or 16)
        joist = min_deck_joist(span_ft, sp).rstrip('+') or '2x12'
        beams = 1 if ledger_axis else 2
        snow = float(getattr(settings, 'ground_snow_psf', 0) or 0)
        spec, post_sp, _col, _note, is_pe = self._deck_beam_from_table(
            span_ft, L_ft, self._lumber_species(settings), snow,
            prefer_2ply=bool(getattr(settings, 'prefer_2ply_beams', False)))
        plies, member = (0, '2x12') if is_pe else self._split_beam(spec)
        per_beam = self._deck_posts_per_beam(L_ft, None if is_pe else post_sp)
        deck_h = self._deck_room_height_in(room)
        jd = self._JOIST_DEPTH_IN.get(joist, 9.25)
        bd = self._JOIST_DEPTH_IN.get(member, 11.25)
        if deck_h is not None:
            post_in = max(0.0, deck_h - self._DECK_BOARD_IN - jd - bd)
        else:
            post_in = float(settings.post_height_ft or 0) * 12.0
        trib = (span_ft / 2.0) * (L_ft / max(1, per_beam - 1))
        dia = (deck_footing_order_dia_in(trib, settings.footing_dia_in)
               or float(settings.footing_dia_in))
        return {'ledger_axis': ledger_axis, 'ledger_side': ledger_side,
                'W_ft': W / 12.0, 'H_ft': H / 12.0, 'ledger_in': ledger_in,
                'span_in': span_in, 'L_ft': L_ft, 'span_ft': span_ft, 'sp': sp,
                'joist': joist, 'beams': beams, 'plies': plies, 'member': member,
                'is_pe': is_pe, 'per_beam': per_beam, 'deck_h_in': deck_h,
                'joist_d': jd, 'beam_d': bd, 'post_in': post_in,
                'trib': trib, 'dia': dia}

    @staticmethod
    def _deck_open_sides(room: dict, ledger_axis, geo: dict) -> list:
        """[(side, length_ft)] of the deck's open (guarded) sides: every side
        but the ledger side. side is 'n', 's', 'w' or 'e'."""
        lens = {'n': geo['W_ft'], 's': geo['W_ft'], 'w': geo['H_ft'], 'e': geo['H_ft']}
        return [(k, v) for k, v in lens.items() if k != geo.get('ledger_side')]

    def _deck_post_facts(self, scene_items: list[dict], settings) -> dict:
        """Code Check (GC-17 P1-D3/P2-D2): id(post) -> the takeoff's size,
        height above grade and footing diameter for each drawn post at a deck
        room, so the rows read what the list buys, not the settings."""
        rooms = [d for d in scene_items if d.get('type') == 'room']
        posts = [d for d in scene_items if d.get('type') == 'post']
        decks = self._deck_rooms_of(rooms)
        if not decks or not posts:
            return {}
        walls = [d for d in scene_items if d.get('type') == 'wall']
        model = self._building_model(list(rooms), walls, True,
                                     self._stories_count(settings))
        hosts = [r for r in model['ground_enc'] if r not in decks]
        fills = [d for d in scene_items if d.get('type') == 'joist_fill']
        out = {}
        for room in decks:
            mine = [p for p in posts if self._post_at_room(p, room)]
            if not mine:
                continue
            g = self._house_deck_geo(room, hosts,
                                     [jf for jf in fills if self._center_inside(jf, [room])],
                                     settings, len(mine))
            # Tributary area per drawn post: half the joist span times half
            # the distance to each neighbour post (or to the deck end).
            along_x = g['ledger_axis'] == 'x' or (
                g['ledger_axis'] is None and g['W_ft'] >= g['H_ft'])
            x0, y0, x1, y1 = self._box(room)
            lo, hi = (x0, x1) if along_x else (y0, y1)
            key = (lambda p: float(p.get('x') or 0)) if along_x else (
                lambda p: float(p.get('y') or 0))
            order = sorted(mine, key=key)
            cross = (lambda p: float(p.get('y') or 0)) if along_x else (
                lambda p: float(p.get('x') or 0))
            # One beam line of posts only: a post grid keeps the drawn-post
            # tributary area the checker works out itself.
            one_row = (max(cross(p) for p in order) - min(cross(p) for p in order)) <= 12.0
            for i, p in enumerate(order):
                c = key(p)
                left = (c - key(order[i - 1])) / 2.0 if i > 0 else max(0.0, c - lo)
                right = (key(order[i + 1]) - c) / 2.0 if i + 1 < len(order) else max(0.0, hi - c)
                try:
                    s = float(p.get('size') or 0)
                except (TypeError, ValueError):
                    s = 0.0
                size = '6x6' if s >= 5.5 else '4x4' if s > 0 else str(settings.post_size)
                # Size and height only. Footing diameter and tributary area
                # come from the takeoff plan (deck_plans / _with_takeoff_footings),
                # the same source house-drawn decks use (4851e2c).
                out[id(p)] = {'post_size': size,
                              'post_height_ft': round(g['post_in'] / 12.0, 2)}
        return out

    def _calc_attached_deck(self, report, sched, plan: dict, joistfills,
                            posts, settings):
        """Deck project with the host house drawn (GC-17 P0-D1): only the
        deck is taken off; the host carries the ledger and is not listed."""
        left = list(posts)
        for room in plan['decks']:
            mine_jf = [jf for jf in joistfills if self._center_inside(jf, [room])]
            mine_p = [p for p in left if self._post_at_room(p, room)]
            left = [p for p in left if not any(p is m for m in mine_p)]
            self._calc_house_deck(report, sched, room, mine_jf, plan['hosts'],
                                  settings, framing=settings.include_substructure,
                                  boards=settings.include_decking,
                                  drawn_posts=mine_p)
        msg = ('Attached deck: the house drawn beside the deck carries the '
               'ledger and is not on this list (deck only).')
        if msg not in report.warnings:
            report.warnings.append(msg)

    def _deck_stair_lines(self, report, sched, cat, pre, room, stairs,
                          deck_h_in, settings, waste):
        """Deck stair takeoff (R311.7.5 risers/treads, R311.7.8 handrail):
        stringers, connectors, treads, landing pad, handrail."""
        from code_tables import STAIR_MAX_RISER_IN, HANDRAIL_MIN_RISERS
        bw = float(settings.deck_board_width or 5.5)
        for fx in stairs:
            side, _s, width = self._deck_stair_side(room, fx)
            if width <= 0:
                width = min(float(fx.get('w') or 36), float(fx.get('h') or 36))
            n_r = max(1, math.ceil(deck_h_in / STAIR_MAX_RISER_IN - 1e-9))
            riser = deck_h_in / n_r
            n_t = max(0, n_r - 1)
            tread = 2 * bw
            run = n_t * tread
            n_str = math.ceil(width / self._DECK_STAIR_STRINGER_OC_IN) + 1
            s_len = math.hypot(deck_h_in, run) + self._DECK_STAIR_STRINGER_CUT_IN
            per = 2 if 2 * s_len <= max(sched._stock) * 12 else 1
            s_stock = sched.round_up(per * s_len / 12.0)
            report.add(cat, f'{pre}PT 2x12 stair stringer × {s_stock}\'',
                       math.ceil(n_str / per), 'pcs',
                       f'{n_str} stringers ({s_len:.0f}" each, {per} per board) at '
                       f'<= {self._DECK_STAIR_STRINGER_OC_IN:g}" o.c.: {n_r} risers of '
                       f'{riser:.2f}" (<= {STAIR_MAX_RISER_IN:g}", IRC R311.7.5.1), '
                       f'{n_t} treads of {tread:g}" (R311.7.5.2), {run:g}" run, '
                       f'{deck_h_in:g}" rise, {width:g}" wide')
            report.add(cat, f'{pre}Stair stringer connector', n_str, 'each',
                       'One per stringer at the deck rim')
            if n_t:
                t_len = width + self._DECK_STAIR_TREAD_OVERHANG_IN
                pieces = n_t * 2
                stock = sched.round_up(min(3 * t_len, max(sched._stock) * 12) / 12.0)
                per_t = max(1, int(stock * 12 // t_len))
                report.add(cat, f'{pre}Deck board ({bw:.1f}" wide) × {stock}\' (stair treads)',
                           math.ceil(pieces / per_t), 'pcs',
                           f'{n_t} treads, 2 boards each: {pieces} pieces at {t_len:g}"')
            pad_cuft = (width * self._DECK_STAIR_LANDING_DEPTH_IN
                        * self._DECK_STAIR_LANDING_THICK_IN) / 1728.0
            bags = math.ceil(pad_cuft * (1 + waste / 100.0) / self._DECK_STAIR_BAG_CUFT)
            report.add(cat, f'{pre}60 lb concrete bags (stair landing pad)', bags, 'bags',
                       f'{width:g}" x {self._DECK_STAIR_LANDING_DEPTH_IN:g}" x '
                       f'{self._DECK_STAIR_LANDING_THICK_IN:g}" pad at the foot of the stair')
            if n_r >= HANDRAIL_MIN_RISERS:
                rail_ft = math.hypot(deck_h_in, run) / 12.0 + 1.0
                report.add(cat, f'{pre}Graspable handrail × {sched.round_up(rail_ft)}\'', 1, 'pcs',
                           f'{n_r} risers: handrail on one side, 34-38" high '
                           f'(IRC R311.7.8)')
                report.add(cat, f'{pre}Handrail bracket', math.ceil(rail_ft / 4.0) + 1, 'each',
                           'About 4 ft apart')
                report.add(cat, f"{pre}PT 4x4 stair rail post × {sched.round_up(4.0)}'", 1, 'pcs',
                           'Bottom post for the handrail')


    @staticmethod
    def deck_has_band(settings) -> bool:
        """True when the house has a floor rim / band board a deck ledger can
        bolt to (2024 IRC R507.9). A slab house has none at the first floor,
        so its deck stands free on its own beams. One rule for the takeoff and
        the 3D view."""
        return str(getattr(settings, 'foundation_type', '') or '') != 'slab'

    def _calc_house_deck(self, report: MaterialReport, sched: LumberSchedule,
                         room: dict, fills: list[dict], house_rooms: list[dict],
                         settings: EstimatorSettings, framing: bool = True,
                         boards: bool = True, drawn_posts: list | None = None):
        """A deck drawn with the house: ledger, joists, beam, posts, footings,
        boards, screws and guard, all under the Deck section.

        The drawn joist fill is the framing when there is one, else the deck
        room. The side that meets the house is the ledger (IRC R507.9); the
        joists run away from it to a dropped beam on posts (R507.5, R507.4)
        over round footings (R507.3.1). Over 30" above grade the open sides
        get a 36" guard (2024 IRC R321.1)."""
        from code_tables import (min_deck_joist, DECK_JOIST_SPANS,
                                 deck_footing_dia_in, deck_footing_order_dia_in,
                                 DECK_FOOTING_MAX_TRIB_FT2)
        cat = self.CAT_DECKS

        def _run(ft):
            # A run that one stock length covers is one piece (an 11 ft
            # ledger is one 12', not 10' + 8').
            if ft <= max(sched._stock):
                return {sched.round_up(ft): 1}
            return sched.fill_run_best(ft)  # B3 GC 12:00
        label = str(room.get('label') or 'Deck').strip()
        pre = f'{label}: '
        # Framing and boards both from the deck room as drawn (CQ r6); the
        # joist fill only gives the joist spacing.
        geo = room
        x0, y0, x1, y1 = self._box(geo)
        rx0, ry0, rx1, ry1 = self._box(room)
        W, H = x1 - x0, y1 - y0
        if W <= 1 or H <= 1:
            return
        # Which side of the deck room meets the house (within 2 ft)?
        tol = 24.0
        ledger_axis = None          # 'x' = ledger runs along x (top/bottom edge)
        for hr in house_rooms or []:
            hx0, hy0, hx1, hy1 = self._box(hr)
            ox = min(rx1, hx1) - max(rx0, hx0)
            oy = min(ry1, hy1) - max(ry0, hy0)
            if ox > 12 and (abs(ry0 - hy1) <= tol or abs(ry1 - hy0) <= tol):
                ledger_axis = 'x'
                break
            if oy > 12 and (abs(rx0 - hx1) <= tol or abs(rx1 - hx0) <= tol):
                ledger_axis = 'y'
                break
        if ledger_axis == 'x':
            ledger_in, span_in = W, H
        elif ledger_axis == 'y':
            ledger_in, span_in = H, W
        else:
            ledger_in, span_in = max(W, H), min(W, H)   # freestanding
        L_ft, span_ft = ledger_in / 12.0, span_in / 12.0
        sp = float((fills[0].get('spacing') if fills else 16) or 16)
        waste = settings.waste_pct
        area = W * H / 144.0

        joist = min_deck_joist(span_ft, sp).rstrip('+') or '2x12'
        n_joists = ceil_qty(ledger_in / sp) + 1
        beams = 1 if ledger_axis else 2
        height_ft = float(settings.post_height_ft or 0)
        post = settings.post_size if height_ft <= 6.75 else '6x6'
        # OWNER5: the room's entered Deck height is the real height (posts,
        # guard, stair). A room with none keeps the settings post height.
        geo = self._house_deck_geo(room, house_rooms, fills, settings,
                                   len(drawn_posts or ()))
        deck_h_in = geo['deck_h_in']
        if deck_h_in is not None:
            height_ft = geo['post_in'] / 12.0
        else:
            deck_h_in = height_ft * 12.0
        if drawn_posts:
            try:
                _ps = [float(p.get('size') or 0) for p in drawn_posts]
            except (TypeError, ValueError):
                _ps = []
            if _ps and min(_ps) >= 5.5:
                post = '6x6'
        fx_here = getattr(self, '_deck_fx', {}).get(id(room), [])
        stairs = [fx for k, fx in fx_here if k == 'stair']
        drawn_guard = any(k == 'guard' for k, _fx in fx_here)

        if framing:
            if ledger_axis:
                import takeoff_rules as _tr
                # GC-A01: a ledger is never shallower than 2x8 (2024 IRC
                # R507.9.1.1) nor than the joists.
                ledger = _tr.deck_ledger_size(joist)
                for stock, cnt in sorted(_run(L_ft).items()):
                    report.add(cat, f'{pre}PT {ledger} ledger × {stock}\'', cnt, 'pcs',
                               f'Bolted to the house band joist; 2x8 minimum, No. 2 PT '
                               f'({_tr.ED} R507.9.1.1)')
                # GC-A02: spacing from Table R507.9.1.3(1) by joist span.
                n_lag, lag_oc, lag_past = _tr.deck_ledger_fastener_count(ledger_in, span_ft)
                report.add(cat, f'{pre}1/2" × 4" ledger lag screw', n_lag, 'each',
                           f'Staggered {lag_oc:g}" o.c. for a {span_ft:.1f} ft joist span, '
                           f'2" from the ends ({_tr.ED} Table R507.9.1.3(1)); full-body '
                           f'lags, tip through the band joist, predrilled; hot-dip '
                           f'galvanized or stainless ({_tr.ED} R507.2.3)')
                if lag_past:
                    _m = (f'{label}: joist span {span_ft:.1f} ft is past the 18 ft column of '
                          f'{_tr.ED} Table R507.9.1.3(1); the ledger connection needs a design.')
                    if _m not in report.warnings:
                        report.warnings.append(_m)
                report.add(cat, f'{pre}Ledger Z-flashing (10 ft)', ceil_qty(L_ft / 10), 'pcs',
                           f'Over the ledger, under the siding: 2" up the wall, 4" out or '
                           f'to the face and 1/4" down ({_tr.ED} R507.9.1.5)')
                # GC-A29: lateral load connection, two hold-downs >= 1,500 lb,
                # each within 24" of a deck end (R507.9.2 item 1).
                report.add(cat, f'{pre}Deck lateral-load hold-down, '
                           f'{_tr.T.DECK_LATERAL_HOLDDOWN_LB:,} lb min (e.g. Simpson DTT2Z)',
                           _tr.T.DECK_LATERAL_HOLDDOWNS, 'each',
                           f'One within 24" of each deck end, into the house floor framing '
                           f'with blocking ({_tr.ED} R507.9.2)')
                report.add(cat, f'{pre}2x blocking at lateral hold-down × 2\'',
                           _tr.T.DECK_LATERAL_HOLDDOWNS, 'pcs',
                           f'House-side blocking for each hold-down ({_tr.ED} R507.9.2)')
            jstock = sched.round_up(span_ft)
            # GC recheck: this size is read for Southern pine No. 2. Code Check
            # reads the most conservative column unless a species is set, so say
            # so on the line instead of letting the two disagree silently.
            _cons = min_deck_joist(span_ft, sp, None)
            _nomd = lambda s: int(s.split('x')[1]) if 'x' in s else 0
            _sp_note = ''
            if _cons == '2x12+' or _nomd(_cons) > _nomd(joist):
                _sp_note = (f'; sized for SP No. 2 only: other species (DF-L, HF, SPF) '
                            + ('are past Table R507.6 at this span and spacing'
                               if _cons == '2x12+' else f'need {_cons}')
                            + ', so confirm the species with the supplier')
            report.add(cat, f'{pre}PT {joist} deck joist × {jstock}\'',
                       ceil_qty(n_joists * (1 + waste / 100)), 'pcs',
                       f'{n_joists} joists @ {sp:.0f}" o.c. spanning {span_ft:.1f} ft '
                       f'(IRC R507.6, max {DECK_JOIST_SPANS.get(joist, {}).get(int(sp), 0)} ft)'
                       + _sp_note)
            # One outer rim against a ledger; a free-standing deck is rimmed
            # on both ends (the 3D deck draws both).
            for stock, cnt in sorted(_run(L_ft).items()):
                report.add(cat, f'{pre}PT {joist} rim joist × {stock}\'',
                           cnt * (1 if ledger_axis else 2), 'pcs',
                           'Outer rim' if ledger_axis else 'Rim on both ends (free-standing)')
            # Beam on posts: Table R507.5(1) at the next joist-span column.
            snow = float(getattr(settings, 'ground_snow_psf', 0) or 0)
            species = self._lumber_species(settings)
            prefer_2ply = bool(getattr(settings, 'prefer_2ply_beams', False))
            spec, post_sp, col, beam_note, is_pe = self._deck_beam_from_table(
                span_ft, L_ft, species, snow, prefer_2ply=prefer_2ply)
            plies = 0
            if is_pe:
                for stock, cnt in sorted(_run(L_ft).items()):
                    report.add(cat, f'{pre}PT dropped beam × {stock}\'',
                               cnt * beams, 'pcs', beam_note)
                per_beam = self._deck_posts_per_beam(L_ft, None)
                if beam_note and beam_note not in report.warnings:
                    report.warnings.append(beam_note)
            else:
                plies, member = self._split_beam(spec)
                per_beam = self._deck_posts_per_beam(L_ft, post_sp)
                # GC-A16: plies are continuous between bearings; a splice
                # lands over a post (2024 IRC R507.5), never mid-bay.
                bay_ft = L_ft / max(1, per_beam - 1)
                if L_ft <= max(sched._stock):
                    beam_pieces = {sched.round_up(L_ft): 1}
                else:
                    beam_pieces = {}
                    for _pc in self._run_pieces(L_ft, sched._stock, bay_ft):
                        beam_pieces[_pc] = beam_pieces.get(_pc, 0) + 1
                splice_note = ('' if sum(beam_pieces.values()) <= 1 else
                               f'; splices over posts ({bay_ft:.1f} ft bays, R507.5)')
                for stock, cnt in sorted(beam_pieces.items()):
                    report.add(cat, f'{pre}PT {plies}-ply {member} beam × {stock}\'',
                               cnt * plies * beams, 'pcs', beam_note + splice_note)
                if plies == 1 and sum(beam_pieces.values()) > 1:
                    _m = (f'{label}: a 1-ply beam is spliced over a post; each piece '
                          f'must bear fully on the post (R507.5). Consider a 2-ply beam.')
                    if _m not in report.warnings:
                        report.warnings.append(_m)
                if plies >= 3:
                    # 3-ply is 4-1/2" wide: 6x6 post and cap, full bearing
                    # for each ply (IRC R507.5.1). Independent of height.
                    post = '6x6'
            n_posts = per_beam * beams
            pstock = sched.round_up(height_ft + 0.5)
            # A free-standing deck has nothing to brace it sideways, and the IRC
            # gives no prescriptive free-standing bracing (R507.1 sends it to
            # R301): a supplier / PE note, not an invented count (GC 10:40 PM CT).
            lat_note = ('' if ledger_axis else
                        ' Free-standing: lateral bracing (knee or diagonal braces) is '
                        'not in the IRC tables; supplier or PE to design, not counted.')
            if drawn_posts:
                # Drawn posts are the deck's posts (CQ r9); each gets a
                # footing sized from the drawn bay, not the table layout.
                n_posts = len(drawn_posts)
                if geo['deck_h_in'] is not None:
                    post_in = max(1.0, geo['post_in'])
                    pstock = sched.round_up(max(post_in / 12.0, min(sched._stock)))
                    per_p = max(1, int(pstock * 12 // post_in))
                    report.add(cat, f'{pre}PT {post} post × {pstock}\'',
                               math.ceil(n_posts / per_p), 'pcs',
                               f'{n_posts} drawn posts ({per_beam} per beam by the beam '
                               f'table), cut {n_posts} at about {post_in:.1f}": '
                               f'{geo["deck_h_in"]:g}" deck - 1" board - '
                               f'{geo["joist_d"]:g}" joist - {geo["beam_d"]:g}" dropped beam '
                               f'(IRC R507.4)' + lat_note)
                else:
                    report.add(cat, f'{pre}PT {post} post × {pstock}\'', n_posts, 'pcs',
                               f'{n_posts} drawn posts ({per_beam} per beam by the beam '
                               f'table), {height_ft:.1f} ft above grade (IRC R507.4)'
                               + lat_note)
                need = per_beam * beams
                if n_posts < need:
                    msg = (f'{n_posts} drawn deck posts; the beam table wants {need} '
                           f'({per_beam} per beam × {beams} beams). '
                           f'Count is the {n_posts} drawn posts.')
                    # With fewer posts the beam bay is longer than the table allows.
                    _drawn_pb = max(1, n_posts // max(1, beams))
                    _bay = L_ft / (_drawn_pb - 1) if _drawn_pb > 1 else L_ft
                    if post_sp is not None and _bay > post_sp + 1e-6:
                        msg += (f' The beam bay is {_bay:.1f} ft, past the '
                                f'{post_sp:.1f} ft Table R507.5(1) allows for {spec}; '
                                f'supplier or PE to confirm.')
                    if msg not in report.warnings:
                        report.warnings.append(msg)

            else:
                report.add(cat, f'{pre}PT {post} post × {pstock}\'', n_posts, 'pcs',
                           f'{per_beam} per beam, {height_ft:.1f} ft above grade (IRC R507.4)'
                           + (self._DECK_POST_CAP_NOTE if self._deck_post_capped(
                               L_ft, None if is_pe else post_sp) else '')
                           + lat_note)
            # Footings: each post's diameter from the area it carries (IRC
            # R507.3.1 note e): an end post half a bay, an inner post a full
            # bay, over half the joist span. The set footing size is the floor.
            # Drawn posts: use the drawn count and bay, not the table's
            # 3-post layout (GC 11:30 PM CT Dec 6 2026; finishes-3d / wren C).
            tribs = None
            post_pts = None
            if drawn_posts:
                if ledger_axis == 'x':
                    beam_along = 'x'
                elif ledger_axis == 'y':
                    beam_along = 'y'
                else:
                    beam_along = 'y' if H >= W else 'x'
                post_pts = []
                tribs = self._tribs_from_drawn_posts(
                    span_ft, L_ft, beams, drawn_posts, beam_along, order=post_pts)
            if not tribs:
                post_pts = None
                trib_pb = (max(1, n_posts // max(1, beams)) if drawn_posts
                           else per_beam)
                tribs = self.deck_post_tribs(span_ft, L_ft, trib_pb, beams)
                if len(tribs) != n_posts:
                    tribs = (sorted(tribs, reverse=True)[:n_posts]
                             if n_posts < len(tribs)
                             else tribs + [min(tribs)] * (n_posts - len(tribs)))
            depth_ft = self._footing_depth_ft(settings)
            # OWNER6/OWNER9 merge: the pour waste is the owner's waste setting
            # (10% by default; the same value cq-fix-integ pins).
            _dw = float(settings.waste_pct) / 100.0
            dias, past = [], []
            for _t in tribs:
                _d = deck_footing_order_dia_in(_t, settings.footing_dia_in)
                if _d is None:
                    past.append(_t)
                    _d = float(settings.footing_dia_in)
                dias.append(_d)
            if past:
                _m = (f'{label}: a post carries {max(past):.0f} sq ft, past the '
                      f'{DECK_FOOTING_MAX_TRIB_FT2:.0f} sq ft of 2024 IRC Table R507.3.1; '
                      f'that footing needs an engineer.')
                if _m not in report.warnings:
                    report.warnings.append(_m)
            groups: dict = {}
            for _t, _d in zip(tribs, dias):
                groups.setdefault(_d, []).append(_t)
            for dia, ts in sorted(groups.items()):
                _lo, _hi = round(min(ts)), round(max(ts))
                _area = (f'{_lo} sqft each' if _lo == _hi
                         else f'{_lo}-{_hi} sqft carried')
                _form_note = (f'{len(ts)} footing{"s" if len(ts) != 1 else ""}, {_area} '
                              f'(IRC R507.3.1) ' + self._KY_DECK_FOOTING_NOTE)
                # 14 in. is a valid even-inch tube (Table R507.3.1, rounded up)
                # but the least common shelf size; 16 in. is the usual fallback
                # (GC 11:30 PM CT Dec 6 2026).
                if abs(dia - 14.0) < 1e-6:
                    _alt = sum(math.pi * ((16.0 if abs(d - 14.0) < 1e-6 else d) / 24.0) ** 2
                               * depth_ft for d in dias)
                    _alt_cy = _alt * (1 + _dw) / 27.0
                    _form_note += (f' If the yard has no 14 in. form, use 16 in. '
                                   f'({_alt_cy:.2f} cy).')
                report.add(cat, f'{pre}{dia:.0f}" dia. footing tube form (4 ft)',
                           ceil_qty(depth_ft / 4) * len(ts), 'pcs',
                           _form_note)
            cuft_net = sum(math.pi * (d / 24.0) ** 2 * depth_ft for d in dias)
            cuft = cuft_net * (1 + _dw)
            _mix = ' + '.join(f'{len(ts)} × {d:.0f}"' for d, ts in sorted(groups.items()))
            self._add_concrete(report, f'{pre}Deck footing concrete (ready-mix)', cuft,
                               settings, f'{_mix} footings × {depth_ft:.1f} ft, '
                               f'+{_dw * 100:.0f}% waste',
                               bag_desc=f'{pre}Deck footing 80 lb concrete bags',
                               small_default=True, category=cat)
            self.deck_plans.append({
                'label': label, 'ledger_axis': ledger_axis, 'span_ft': span_ft,
                'L_ft': L_ft, 'spacing': sp, 'joist': joist, 'beams': beams,
                'beam_spec': spec, 'plies': plies, 'beam_pe': bool(is_pe),
                'beam_note': beam_note, 'per_beam': per_beam, 'posts': n_posts,
                'post_size': post, 'height_ft': height_ft, 'tribs': list(tribs),
                'footing_dias': list(dias), 'footing_depth_in': depth_ft * 12.0,
                'ledger_in': ledger_in, 'post_pts': post_pts})
            base = 'ABU66' if post == '6x6' else 'ABU44'
            report.add(cat, f'{pre}Simpson {base} post base', n_posts, 'each')
            import takeoff_rules as _tr
            if is_pe:
                report.add(cat, f'{pre}Simpson BCS post-to-beam cap', n_posts, 'each')
            else:
                # GC-A30: cap sized to the beam's ply count.
                _cap, _cap_note = _tr.deck_beam_post_cap(plies, post)
                report.add(cat, f'{pre}{_cap}', n_posts, 'each', _cap_note)
            if ledger_axis:
                # GC-A28: real catalog part, G185 / HDG in treated wood.
                report.add(cat, f'{pre}Simpson {_tr.deck_joist_hanger_model(joist)} '
                           f'joist hanger (ZMAX/HDG)',
                           n_joists, 'each',
                           f'At the ledger; G185 (ZMAX) or hot-dip galvanized in treated '
                           f'lumber ({_tr.ED} R507.2.3)')
            report.add(cat, f'{pre}H2.5A joist-to-beam tie', n_joists * beams, 'each',
                       'One per joist at the beam')
            hangers = n_joists if ledger_axis else 0
            report.add(cat, f'{pre}1-1/2" joist hanger nails (10d)',
                       max(1, ceil_qty((hangers * 10 + n_joists * beams * 10) / 80)),
                       'lbs', '~80 per lb')
            # Guard on the open sides when the deck is over 30" up (R312.1),
            # or when a guard is drawn at the deck (counted once, here).
            # OWNER5: a stair opening is not guarded; each guard run between
            # corners and stair openings gets its own end posts.
            from code_tables import GUARD_REQUIRED_ABOVE_IN
            if deck_h_in > GUARD_REQUIRED_ABOVE_IN or drawn_guard:
                sides = ([span_ft, span_ft, L_ft] if ledger_axis
                         else [span_ft, span_ft, L_ft, L_ft])
                cut = {}
                for fx in stairs:
                    sd, s0, wd = self._deck_stair_side(room, fx)
                    cut.setdefault(sd, []).append((s0 / 12.0, wd / 12.0))
                open_sides = self._deck_open_sides(room, ledger_axis, geo)
                segs = []
                for sd_key, sd_len in open_sides:
                    pos = 0.0
                    for s0, wd in sorted(cut.get(sd_key, [])):
                        if s0 - pos > 0.05:
                            segs.append(s0 - pos)
                        pos = max(pos, s0 + wd)
                    if sd_len - pos > 0.05:
                        segs.append(sd_len - pos)
                if not open_sides:
                    segs = list(sides)
                sides = segs
                guard_lf = sum(sides)
                n_open = len(open_sides) or len(sides)
                gposts = (sum(math.ceil(sd / 6.0) + 1 for sd in sides)
                          - max(0, n_open - 1))
                # OWNER6 (GC ruling): 9 posts of about 4 ft are cut 2 per
                # 8 ft stick by the shared short-piece nesting; the post
                # count (3D, Code Check, bolts) stays gposts.
                from takeoff_rules import nest_short_pieces
                for _gs, _gn in sorted(nest_short_pieces([4.0] * gposts, sched._stock).items()):
                    report.add(cat, f"{pre}PT 4x4 guard post × {_gs}'", _gn, 'pcs',
                               f'{guard_lf:.0f} lf of 36" guard, {gposts} posts ≤ 6 ft o.c. '
                               f'(IRC R312.1), about 4 ft each, cut '
                               f'{max(1, int(_gs // 4))} per {_gs} ft stick')
                # OWNER6 (GC-check-MERGE-ALLACC): the guard runs on one row are
                # cut from shared boards (two short runs beside the stair come
                # from one 14 ft board), nested job-wide; a run longer than the
                # longest stock is spliced as before.
                rails: dict[int, int] = {}
                _top = max(sched._stock)
                _short = [sd for sd in sides if sd <= _top + 1e-9]
                if _short:
                    for stock, (cnt, _k) in self._nest_cuts(sched, _short).items():
                        rails[stock] = rails.get(stock, 0) + cnt
                for sd in sides:
                    if sd > _top + 1e-9:
                        for stock, cnt in _run(sd).items():
                            rails[stock] = rails.get(stock, 0) + cnt
                _cuts_note = ', '.join(f'{sd:.1f}' for sd in sorted(sides, reverse=True))
                for stock, cnt in sorted(rails.items()):
                    report.add(cat, f'{pre}PT 2x4 guard rail × {stock}\'', cnt * 2, 'pcs',
                               f'Top and bottom rail; runs of {_cuts_note} ft nested into boards')
                    report.add(cat, f'{pre}PT 2x6 rail cap × {stock}\'', cnt, 'pcs',
                               f'One row; runs of {_cuts_note} ft nested into boards')
                report.add(cat, f"{pre}PT 2x2 baluster × 3'",
                           math.ceil(math.ceil(guard_lf * 12 / 5.0) * (1 + waste / 100)),
                           'pcs', f'{guard_lf:g} lf at 5" o.c. (+{waste:.0f}% waste): '
                           'a 4" sphere does not pass (2024 IRC R321.1.3)')
                report.add(cat, f'{pre}1/2" × 8" guard post carriage bolt', gposts * 2,
                           'each', '2 per guard post')
                _gsc = math.ceil(guard_lf * 12 / 5.0) * 4 + gposts * 4
                _gsc_buy = int(ceil_qty(_gsc * (1 + waste / 100.0)))
                report.add(cat, f'{pre}2-1/2" deck screws (balusters, rails)',
                           _gsc_buy, 'each',
                           f'{_gsc} net (+{waste:.0f}% waste)' if waste else '')
                # OWNER8 (GC 0315a04): fasteners for the 2x6 rail cap.
                # OWNER9 (GC a2f046d): per cap run, one screw at each 16 in
                # station with both ends included (ceil(L / 16) + 1).
                if rails and sides:
                    _csc = int(sum(ceil_qty(sd * 12.0 / 16.0 - 1e-9) + 1 for sd in sides))
                    _csc_buy = int(ceil_qty(_csc * (1 + waste / 100.0) - 1e-9)) if waste else _csc
                    report.add(cat, f'{pre}3" deck screws (rail cap)',
                               _csc_buy, 'each',
                               f'{_csc} net: 2x6 cap to the top rail, one at every 16 in '
                               f'station along each run, ends included'
                               + (f' (+{waste:.0f}% waste)' if waste else ''))
            if stairs:
                self._deck_stair_lines(report, sched, cat, pre, room, stairs,
                                       deck_h_in, settings, waste)

        if framing and ledger_axis and not stairs:
            # GC-A12 / A50 / CQ-13: the stair the 3D side deck draws, listed
            # from the same rule (takeoff_rules.deck_stair_plan). OWNER5
            # merge: a drawn stair is listed from the drawing instead.
            self._add_deck_stair_lines(report, sched, cat, pre, label,
                                       height_ft * 12.0, ledger_in, settings)
        # H-plan walk bug 4: a deck / porch with its own cover lists that one.
        _own_cov = room.get('deck_cover') if isinstance(room.get('deck_cover'), dict) else None
        _cov_cfg = (_own_cov if _own_cov and _own_cov.get('style') else
                    {'style': getattr(settings, 'deck_cover', 'none'),
                     'roofing': getattr(settings, 'deck_cover_roofing', 'metal'),
                     'pitch': getattr(settings, 'deck_cover_pitch', 2.0)})
        if framing and ledger_axis and _cov_cfg.get('style', 'none') != 'none':
            # Attached awning / pergola over the deck (owner t815u): same plan as 3D.
            import deck_cover as _dc
            _cp = _dc.plan(ledger_in, span_in, _cov_cfg,
                           self._wall_height_in({}, settings), height_ft * 12.0)
            for _d, _q, _u, _n in _dc.lines(_cp, waste):
                report.add(cat, f'{pre}{_d}', _q, _u, _n)
        _comp_start = len(report.lines)
        if boards:
            # Boards cover the deck room as drawn, not just the joist fill
            # (CQ r5): they run along the ledger, across the joists.
            rW, rH = rx1 - rx0, ry1 - ry0
            if ledger_axis == 'x':
                run_in = rW
            elif ledger_axis == 'y':
                run_in = rH
            else:
                run_in = rW if ledger_in == W else rH
            area = rW * rH / 144.0
            run_ft = run_in / 12.0
            bw_ft = (settings.deck_board_width or 5.5) / 12.0
            lf = area * (1 + waste / 100) / bw_ft
            if run_ft <= max(sched._stock):
                bstock = self._deck_board_stock(sched, run_ft)
                nboards = ceil_qty(lf / bstock)
                report.add(cat, f'{pre}Deck board ({settings.deck_board_width:.1f}" wide) × {bstock}\'',
                           nboards, 'pcs', f'{area:.0f} sqft deck room, {lf:.0f} lf needed '
                                           f'(+{waste:.0f}% waste)')
                screws = nboards * n_joists * 2
            else:
                # Longer than any stock: pieces that break over joists (CQ r7).
                nrows = ceil_qty(lf / run_ft)
                runs = self._deck_board_runs(sched, run_in, sp, nrows)
                for bstock, cnt in sorted(runs['counts'].items(), reverse=True):
                    report.add(cat, f'{pre}Deck board ({settings.deck_board_width:.1f}" wide) × {bstock}\'',
                               cnt, 'pcs', f'{area:.0f} sqft deck room, {lf:.0f} lf needed '
                                           f'(+{waste:.0f}% waste); {runs["note"]}')
                if runs['joints'] and framing:
                    report.add(cat, f'{pre}PT {joist} butt-joint joist × {sched.round_up(span_ft)}\'',
                               len(runs['joints']), 'pcs',
                               'Doubled joist under each row of board butt joints')
                screws = round(nrows * (n_joists + runs['per_row_joints']) * 2)
            report.add(cat, f'{pre}3" deck screws (exterior)',
                       max(50, int(screws / 50.0 + 0.5) * 50), 'each',
                       '2 per joist per board, rounded to nearest 50')
            report.add(cat, f'{pre}Total deck area', area, 'sqft', 'Before waste factor')
            if getattr(settings, 'deck_material', 'wood') == 'composite':
                _fl = ((ledger_in + 2 * span_in) if ledger_axis
                       else 2 * (ledger_in + span_in)) / 12.0
                self._deck_composite_swap(report, _comp_start, cat, pre, area,
                                          _fl if framing else 0.0, settings)

    def _fills_perimeter_ft(self, fills) -> float:
        """Outline of the joist fills' bounding box, ft (composite fascia run)."""
        xs, ys = [], []
        for f in fills or []:
            try:
                x0, y0, x1, y1 = self._box(f)
            except Exception:
                continue
            xs += [x0, x1]
            ys += [y0, y1]
        if not xs:
            return 0.0
        return 2.0 * ((max(xs) - min(xs)) + (max(ys) - min(ys))) / 12.0

    def _deck_composite_swap(self, report, start, cat, pre, area, fascia_lf, settings):
        """Composite decking (owner t815u): the wood deck-board lines become composite
        boards (same rows and lengths), the 3 in wood deck screws give way to hidden
        clips (grooved) or colour-matched screws (solid), plus composite fascia."""
        import deck_cover as _dc
        style = 'solid' if getattr(settings, 'deck_comp_style', 'grooved') == 'solid' else 'grooved'
        color = str(getattr(settings, 'deck_comp_color', '') or '')
        tag = f'Composite deck board, {style}' + (f', {color}' if color else '') + ' ('
        screws = 0
        i = start
        while i < len(report.lines):
            ln = report.lines[i]
            if ln.category == cat and ln.description.startswith(f'{pre}Deck board ('):
                tmp = MaterialReport()
                tmp.add(ln.category, ln.description.replace(f'{pre}Deck board (', f'{pre}{tag}', 1),
                        ln.qty, ln.unit,
                        (ln.notes + '; ' if ln.notes else '') + 'composite: confirm lengths with the maker')
                report.lines[i] = tmp.lines[0]
            elif ln.category == cat and ln.description == f'{pre}3" deck screws (exterior)':
                screws = int(ln.qty)
                del report.lines[i]
                continue
            i += 1
        for d, q, u, nt in _dc.composite_lines(area, fascia_lf, screws, style, color,
                                               float(settings.waste_pct)):
            report.add(cat, f'{pre}{d}', q, u, nt)

    # ── Phase 1.6 — Decking / Subfloor ───────────────────────────────────────

    def _calc_decking(self, report: MaterialReport,
                      sched: LumberSchedule,
                      joistfills: list[dict],
                      settings: EstimatorSettings,
                      prefix: str = '', force_advantech: bool = False):
        total_area_sqft = 0.0
        for jf in joistfills:
            total_area_sqft += self._ft(jf['w']) * self._ft(jf['h'])

        if total_area_sqft <= 0:
            return

        area_w = self._waste(total_area_sqft, settings.waste_pct)
        waste  = settings.waste_pct

        if settings.decking_type == 'plywood' or force_advantech:
            sheets = ceil_qty(area_w / 32.0)
            house = force_advantech or settings.building_type in (
                'building', 'garage', 'shed')
            if house:
                sheet_name = f'{prefix}Advantech 4×8 T&G subfloor sheet'
                sheet_note = (
                    f'23/32" tongue-and-groove Advantech. '
                    f'{total_area_sqft:.0f} sqft + {waste:.0f}% waste')
            else:
                sheet_name = f'{prefix}4×8 Plywood / OSB subfloor sheet'
                sheet_note = f'{total_area_sqft:.0f} sqft + {waste:.0f}% waste'
            report.add(self.CAT_DECK, sheet_name, sheets, 'sheets', sheet_note)
            # Adhesive: 1 tube per 4 sheets
            adhesive = ceil_qty(sheets / 4)
            report.add(self.CAT_DECK, f'{prefix}Construction adhesive (28 oz tube)',
                       adhesive, 'each', '1 tube per 4 sheets')
            # Screws: ~40 per sheet (perimeter 6" + field 12")
            screws = sheets * 40
            report.add(self.CAT_DECK, f'{prefix}1-5/8" coarse-thread subfloor screws',
                       ceil_qty(screws / 100) * 100, 'each',
                       '~40 per sheet, rounded to nearest 100')
        else:
            # Deck boards
            _comp_start = len(report.lines)
            bw_ft = settings.deck_board_width / 12
            if bw_ft <= 0:
                bw_ft = 5.5 / 12
            linear_ft_needed = area_w / bw_ft
            # Assume one stock board length runs full span; pick dominant span
            dominant_span_ft = 16
            jf = None
            if joistfills:
                # The dominant span: the largest fill, never the first drawn
                # (Wren r7: scene order must not pick the board length).
                jf = max(joistfills, key=lambda j: (float(j.get('w', 0) or 0)
                                                    * float(j.get('h', 0) or 0),
                                                    _scene_key(j)))
                sp = jf.get('spacing', 16)
                dominant_span_ft = sched.round_up(
                    self._ft(jf['w'] if jf.get('direction', 'h') == 'v' else jf['h']))
            # Screws: 2 per board per joist crossing (rims + interior)
            total_joists = 0
            for fill in joistfills:
                _span, bay, sp = self._joist_span_bay(fill)
                total_joists += max(0, ceil_qty(bay / sp) - 1) + 2
            if dominant_span_ft <= max(sched._stock) or jf is None:
                dominant_span_ft = self._deck_board_stock(sched, dominant_span_ft)
                boards = ceil_qty(linear_ft_needed / dominant_span_ft)
                report.add(self.CAT_DECK,
                           f'{prefix}Deck board ({settings.deck_board_width:.1f}" wide)'
                           f' × {dominant_span_ft}\'',
                           boards, 'pcs',
                           f'{linear_ft_needed:.0f} lf needed (+{waste:.0f}% waste)')
                screws = boards * max(total_joists, 1) * 2
            else:
                # No board longer than the longest stock (CQ r7): the boards
                # run across the joists (along the bay) in pieces that break
                # over joists, butt joints staggered row to row.
                j_span, j_bay, j_sp = self._joist_span_bay(jf)
                nrows = ceil_qty(linear_ft_needed / (j_bay / 12.0))
                runs = self._deck_board_runs(sched, j_bay, j_sp, nrows)
                for bstock, cnt in sorted(runs['counts'].items(), reverse=True):
                    report.add(self.CAT_DECK,
                               f'{prefix}Deck board ({settings.deck_board_width:.1f}" wide)'
                               f' × {bstock}\'', cnt, 'pcs',
                               f'{linear_ft_needed:.0f} lf needed (+{waste:.0f}% waste); '
                               f'{runs["note"]}')
                if runs['joints']:
                    jl = self._ft(j_span)
                    for stock, cnt in sorted((sched.fill_run_best(jl) if jl > max(sched._stock)
                                              else {sched.round_up(jl): 1}).items()):
                        report.add(self.CAT_DECK,
                                   f'{prefix}Butt-joint joist × {stock}\'',
                                   cnt * len(runs['joints']), 'pcs',
                                   'Doubled joist under each row of board butt joints '
                                   '(size to match the floor joists)')
                screws = round(nrows * (max(total_joists, 1)
                                        + runs['per_row_joints']) * 2)
            report.add(self.CAT_DECK, f'{prefix}3" deck screws (exterior)',
                       max(50, int(screws / 50.0 + 0.5) * 50), 'each',
                       '2 per joist per board, rounded to nearest 50')
            if getattr(settings, 'deck_material', 'wood') == 'composite':
                self._deck_composite_swap(report, _comp_start, self.CAT_DECK, prefix,
                                          total_area_sqft,
                                          self._fills_perimeter_ft(joistfills), settings)

        report.add(self.CAT_DECK, f'{prefix}Total deck area', total_area_sqft, 'sqft',
                   'Before waste factor')

    # ── Phase 1.7 — Wall / Rail Framing ──────────────────────────────────────

    @staticmethod
    def _rail_cap_pieces(centers_in: list[float], stock_ft: list[int]) -> list[float]:
        """Cap lengths whose ends land on a post center. Longest stock that reaches one."""
        if len(centers_in) < 2:
            return []
        stocks = sorted(int(s) for s in stock_ft) or list(STOCK_LENGTHS_FT)
        max_stock = stocks[-1]
        pieces: list[float] = []
        i = 0
        last = len(centers_in) - 1
        while i < last:
            best = i + 1
            for j in range(i + 1, last + 1):
                dist_ft = (centers_in[j] - centers_in[i]) / 12.0
                if dist_ft <= max_stock + 0.02:
                    best = j
                else:
                    break
            pieces.append((centers_in[best] - centers_in[i]) / 12.0)
            i = best
        return pieces

    def _calc_rails(self, report: MaterialReport,
                    sched: LumberSchedule,
                    walls: list[dict],
                    settings: EstimatorSettings):
        """Wood guard between the deck posts.

        A 2x4 on edge is cut tight between posts, top at 7 in and top at 36 in.
        A 2x6 or 2x8 lies flat on the upper rail and breaks on a post center
        or a corner. 2x2 pre-cut spindles fill the opening at 4 in or 5.5 in
        on center. The posts themselves are the deck posts already listed.
        """
        mode = str(settings.surface_mode)
        spacing_oc = 5.5 if mode in ('rails_55', 'rails_5.5') else 4.0
        cap = str(getattr(settings, 'rail_cap_size', '2x6') or '2x6')
        if not cap.startswith('2x8'):
            cap = '2x6'
        else:
            cap = '2x8'
        post_face = {'4x4': 3.5, '6x6': 5.5, '6x8': 5.5, '8x8': 7.25}.get(
            settings.post_size, 3.5)
        sp_x = max(settings.post_spacing_x_ft, 0.5) * 12.0
        sp_y = max(settings.post_spacing_y_ft, 0.5) * 12.0

        low_rails: list[float] = []
        high_rails: list[float] = []
        cap_lengths: list[float] = []
        balusters = 0
        bays = 0

        for wall in walls:
            x1 = wall.get('x1', wall.get('x', 0))
            y1 = wall.get('y1', wall.get('y', 0))
            x2 = wall.get('x2', x1 + wall.get('w', 0))
            y2 = wall.get('y2', y1 + wall.get('h', 0))
            length_in = math.hypot(x2 - x1, y2 - y1)
            if length_in < 1:
                continue
            spacing = sp_x if abs(x2 - x1) >= abs(y2 - y1) else sp_y
            centers = self._grid_positions(length_in, spacing)
            for a, b in zip(centers, centers[1:]):
                clear = (b - a) - post_face
                if clear <= 1:
                    continue
                bays += 1
                cut_ft = clear / 12.0
                low_rails.append(cut_ft)
                high_rails.append(cut_ft)
                balusters += max(0, ceil_qty(clear / spacing_oc) - 1)
            cap_lengths.extend(self._rail_cap_pieces(centers, sched._stock))

        def _add_cuts(lengths: list[float], desc: str, note: str):
            if not lengths:
                return
            for stock, count in sorted(sched.summarize(lengths).items()):
                report.add(self.CAT_WALL, f'{desc} × {stock}\'', count, 'pcs', note)

        _add_cuts(
            low_rails, '2x4 bottom rail, on edge (top at 7")',
            'Cut tight between the posts. Top of the 2x4 is 7" above the deck. '
            f'{bays} bays.')
        _add_cuts(
            high_rails, '2x4 top rail, on edge (top at 36")',
            'Cut tight between the posts. Top of the 2x4 is 36" above the deck. '
            f'{bays} bays.')
        _add_cuts(
            cap_lengths, f'{cap} cap rail, laid flat',
            f'Laid flat on the 36" rail, so the top of the cap is 37-1/2". '
            'Ends break at a post center or a corner post.')
        if balusters:
            if abs(spacing_oc - 5.5) < 0.01:
                space_note = '5.5" on center (4" clear between 1-1/2" spindles)'
            else:
                space_note = '4" on center (2-1/2" clear between 1-1/2" spindles)'
            report.add(
                self.CAT_WALL, '2x2 pre-cut baluster (cut to 25-1/2")',
                balusters, 'pcs',
                f'{space_note}. Fits from the top of the 7" rail to the bottom '
                'of the 36" rail.')
        n_2x4 = len(low_rails) + len(high_rails)
        cap_screws = 0
        if cap_lengths:
            cap_screws = ceil_qty(sum(cap_lengths) * 12.0 / 16.0) + 2 * len(cap_lengths)
        screws = n_2x4 * 4 + cap_screws
        if screws:
            report.add(
                self.CAT_WALL, '3" deck screws (rails)',
                ceil_qty(screws / 25) * 25, 'each',
                'Two screws in each end of a 2x4, into the post, and the flat '
                'cap screwed to the top rail.')

    @staticmethod
    def _wall_pts(w: dict) -> tuple[tuple[float, float], tuple[float, float]]:
        x1 = float(w.get('x1', w.get('x', 0)))
        y1 = float(w.get('y1', w.get('y', 0)))
        x2 = float(w.get('x2', x1 + float(w.get('w', 0))))
        y2 = float(w.get('y2', y1 + float(w.get('h', 0))))
        return (x1, y1), (x2, y2)

    @staticmethod
    def _convex_hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
        """Outside corners of the plan. Colinear midpoints stay off the hull."""
        uniq = sorted({(round(p[0], 1), round(p[1], 1)) for p in points})
        if len(uniq) <= 1:
            return list(uniq)

        def cross(o, a, b):
            return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

        lower: list[tuple[float, float]] = []
        for p in uniq:
            while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
                lower.pop()
            lower.append(p)
        upper: list[tuple[float, float]] = []
        for p in reversed(uniq):
            while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
                upper.pop()
            upper.append(p)
        return lower[:-1] + upper[:-1]

    # Wall thickness by drawn wall type (inches), as the canvas draws it.
    # A wall with no type (one taken from the rooms) is the stud depth plus
    # a 1/2" face each side.
    _WALL_THICK_IN = {'interior': 4.0, 'exterior_6': 6.0, 'exterior_8': 8.0,
                      'structural': 12.0}
    _STUD_DEPTH_IN = {'2x4': 3.5, '2x6': 5.5, '2x8': 7.25}
    # A wall end that stops this far or less from the wall it faces, past
    # the snap, is reported (a near miss), not joined.
    _NEAR_MISS_IN = 18.0
    # A wall that runs this far or less past the wall it meets is an
    # overrun: the stub is ignored for the junction and reported.
    _OVERRUN_IN = 12.0
    # Studs per junction (CQ r7, GC audit 2026-11-28; model IRC Fig.
    # R602.3(2)): a corner is two end studs plus the drywall nailer; a wall-T
    # is a 3-stud backer added to the layout; a free end is one stud; a
    # straight splice keeps its layout stud and adds nothing.
    _STUDS_CORNER = 3
    _STUDS_TEE = 3
    _TEE_BACKERS = 2          # of _STUDS_TEE, in the through wall (GC P0-H3)
    # GC-check-OWNER5 P0-H3: field studs run through openings (cripples are
    # cut from them) and jacks are full-length studs on the stud line.
    _OPENING_STUDS_FROM_FIELD = True
    _STUDS_END = 1
    _STUDS_SPLICE = 1
    # Rough sills per window. One today (GC relays the owner keeping one;
    # not yet confirmed to CQ). One line to change.
    _SILLS_PER_WINDOW = 1
    # Pole barn wall metal: spare sheets at the longest gable sheet (eave
    # height + the full gable rise), in case the metal doesn't break where
    # intended (owner ruling via GC, Dec 6 2026 10:42 PM CT; was the eave-wall
    # length, Nov 28 3:32 AM).
    _PB_EXTRA_WALL_SHEETS = 2
    # House metal-clad gable spares: none (owner + GC 2, Dec 12 2026).
    _HOUSE_EXTRA_GABLE_SHEETS = 0
    _PB_16D_PER_LB = 48      # 16d galvanized common nails per lb (OWNER5)
    # Full-height wall sheet count. False: the eave walls only, since each
    # gable-end sheet is ordered full length to its high point and covers
    # its end wall (30x40: 2 x ceil(40 / 3) = 28). True: the whole
    # perimeter / 3 ft as before (30x40: ceil(140 / 3) = 47), which also
    # orders a full-height sheet behind every gable-end sheet. One line.
    _PB_GABLE_WALLS_IN_FULL = False
    # Pole barn walk doors under 6 ft and windows: True = header girt and
    # jamb girts only (GC relays an owner call, not yet confirmed to CQ);
    # False keeps today's doubled 2x header. Doors 6 ft and wider keep the
    # 2x sandwich header on jamb posts either way.
    _PB_GIRT_HEADERS = False

    # Exterior wall types frame with the Walls page stud setting (owner,
    # Nov 28 2026 3:30 AM): an 'exterior_6' wall with 2x4 studs is a 2x4
    # wall. Its framed depth is the stud depth plus a 1/2" face each side.
    # 'exterior_8' keeps its drawn 8" (r7 snap test: the face of a 2x8 wall).
    _EXT_WALL_TYPES = ('exterior', 'exterior_6')

    # ── Premier Plan Studio finish keys (qb-port1) ────────────────────────────
    # Walls: cladding, color, thickness_in, wainscot*, stone_style. Doors:
    # door_style. Every read below is gated on the key being on the item, so
    # a drawing saved before port1 takes off exactly as it always did.
    _FINISH_KEYS = ('cladding', 'color', 'thickness_in', 'wainscot',
                    'wainscot_height_in', 'wainscot_color', 'stone_style')
    # Owner-confirmed Nov 28 2026 12:00 PM CT:
    _STUD_FROM_THICK_IN = 5.5     # actual thickness at or past this: 2x6
    _CLAD_PANEL_COVER_FT = 3.0    # panel coverage, as the pole barn wall metal
    # Wall metal is cut to the exact wall height (no +12"). Wainscot metal
    # was already cut to the wainscot height. 10% waste, rounded up, is the
    # same rule as roof metal (and stone wainscot sqft).
    _CLAD_WASTE_PCT = 10.0
    _STONE_WASTE_PCT = 10.0       # sqft, rounded up to a whole sqft

    @staticmethod
    def _wall_height_in(w: dict, settings=None) -> float:
        try:
            h = float(w.get('height_in') or 0)
        except (TypeError, ValueError):
            h = 0.0
        if h > 0:
            return h
        return float(getattr(settings, 'ceiling_ht_ft', 8) or 8) * 12.0

    def _skin_plate_sqft(self, walls: list[dict], settings) -> float:
        """The exterior skin (sheathing, housewrap, siding) runs from the
        bottom of the bottom plate to the top of the top plates: the wall
        plates over the stud length (GC-check-OWNER5 P1-H8 / P1-S4: 8 ft
        studs + 3 plates = 8.375 ft)."""
        pc = int(getattr(settings, 'plate_count', 2) or 2)
        n_plates = 1 + max(1, pc)
        return sum(self._wall_len_ft(w) for w in walls) * n_plates * self._PLATE_IN / 12.0

    def _walls_area_sqft(self, walls: list[dict], settings) -> float:
        """Gross wall area in sqft: each wall's length times its own height
        (height_in, else the building ceiling). Walls with no height_in
        match length × ceiling_ht_ft, so an old drawing is unchanged."""
        return sum(self._wall_len_ft(w)
                   * self._wall_height_in(w, settings) / 12.0
                   for w in walls)


    def _stud_stock_for_height(self, height_ft, sched, n_plates: int) -> int:
        """Next purchasable stock length for a stud cut from this wall height."""
        return sched.round_up(float(height_ft) - (n_plates * 1.5 / 12.0))

    def _wall_full_height_in(self, w: dict, settings) -> float:
        """The wall's own height (height_in, else the ceiling) plus the band
        3D draws above it under a raised short-side eave: that wall is simply
        taller (GC 10:40 PM, Dec 6 2026). Studs, corner posts and the R602.3
        height check read this; areas come from the band summary."""
        return (self._wall_height_in(w, settings)
                + self._knee_rise_in_on_wall(w))

    def _wall_stud_stock(self, w: dict, settings, sched, n_plates: int) -> int:
        """Stock length for one wall: its own height_in (plus any raised-eave
        band), else the ceiling."""
        return self._stud_stock_for_height(
            self._wall_full_height_in(w, settings) / 12.0, sched, n_plates)

    @staticmethod
    def _stud_count_note(field, corner_studs, int_corner_studs, tee_studs,
                         end_studs, kings, jacks, waste, cut_jacks=0) -> str:
        return (
            f'{field} field + {corner_studs} at exterior corners '
            f'(3 studs each) + '
            + (f'{int_corner_studs} at interior corners (3 studs each) + '
               if int_corner_studs else '')
            + f'{tee_studs} at wall-T (3 studs each) + '
            f'{end_studs} at ends (1 stud each) + {kings} king + {jacks} jack '
            f'(+{waste:.0f}% waste)'
            + (f'; {cut_jacks} more jack{"" if cut_jacks == 1 else "s"} are cut '
               f'pieces, on the cripple and jack lines' if cut_jacks else ''))

    @staticmethod
    def _wall_height_key(w: dict):
        """The wall's own usable height_in (inches), or None when it has none."""
        try:
            h = float(w.get('height_in') or 0)
        except (TypeError, ValueError):
            return None
        return h if h > 0 else None

    def _wall_span_on(self, d: dict, w: dict):
        """(start, end, length) in inches of wall w along wall d, measured
        from d's first end. Within 6" of an end counts as that end."""
        (ax, ay), (bx, by) = self._wall_pts(d)
        length = math.hypot(bx - ax, by - ay)
        if length < 1e-9:
            return 0.0, 0.0, 0.0
        ux, uy = (bx - ax) / length, (by - ay) / length
        p, q = self._wall_pts(w)
        lo, hi = sorted(((p[0] - ax) * ux + (p[1] - ay) * uy,
                         (q[0] - ax) * ux + (q[1] - ay) * uy))
        tol = 6.0
        start = 0.0 if lo <= tol else min(lo, length)
        end = length if hi >= length - tol else max(hi, 0.0)
        return start, end, length

    def _apply_drawn_segments(self, dest: list[dict], drawn: list[dict],
                              ceiling_in: float | None = None,
                              keys: tuple = ('height_in', 'thickness_in'),
                              partial: set | None = None,
                              stud_size: str | None = None) -> list[dict]:
        """Walls rebuilt from rooms, with each drawn wall's height_in (qb-port1c)
        and thickness_in (qb-port1d) on the length that wall covers. A drawn
        wall that runs the whole room edge sets the edge. A shorter one splits
        the edge into pieces: its own length with its key, the rest without
        (the ceiling, the Walls setting). Every inch of the edge is in exactly
        one piece, so nothing counts twice. A height_in equal to the ceiling is
        the same as no height_in and splits nothing (qb-port1d). ``partial``
        collects the id of each drawn wall with a thickness that covers only
        part of an edge. No such key on a drawn wall: dest comes back as is.
        A thickness that frames at the Walls setting's own stud size (4.0" or
        5.4" under a 2x4 setting) is the same as no thickness and splits
        nothing (qb-port1e); ``stud_size`` is that setting."""
        def usable(k, w):
            if k == 'height_in':
                h = self._wall_height_key(w)
                if h is None:
                    return None
                if ceiling_in is not None and abs(h - ceiling_in) < 1e-6:
                    return None
                return h
            if k == 'thickness_in' and self._stud_differs(w, stud_size):
                return w['thickness_in']
            return None
        src = {k: [(w, usable(k, w)) for w in drawn if usable(k, w) is not None]
               for k in keys}
        if not any(src.values()):
            return dest
        out: list[dict] = []
        for d in dest:
            if d.get('_allow'):
                out.append(d)
                continue
            spans: dict = {}
            length = 0.0
            for k in keys:
                if k in d or (k == 'height_in'
                              and self._wall_height_key(d) is not None):
                    continue
                for w, val in src[k]:
                    if self._seg_covers(d, w):
                        s0, e0, length = self._wall_span_on(d, w)
                        if e0 - s0 >= 1.0:
                            spans.setdefault(k, []).append((s0, e0, val, w))
            if not spans:
                out.append(d)
                continue
            cuts = sorted({0.0, length} | {c for lst in spans.values()
                                           for s0, e0, _v, _w in lst
                                           for c in (s0, e0)})
            pieces: list = []
            for p0, p1 in zip(cuts, cuts[1:]):
                if p1 - p0 < 1e-6:
                    continue
                mid = (p0 + p1) / 2.0
                vals = {}
                for k, lst in spans.items():
                    v = next((v for s0, e0, v, _w in lst if s0 <= mid <= e0),
                             None)
                    if v is not None:
                        vals[k] = v
                if pieces and pieces[-1][2] == vals:
                    pieces[-1][1] = p1
                else:
                    pieces.append([p0, p1, vals])
            if len(pieces) > 1 and partial is not None:
                for s0, e0, _v, w in spans.get('thickness_in', []):
                    if e0 - s0 < length - 1e-6:
                        partial.add(id(w))
            if len(pieces) == 1:
                out.append(dict(d, **pieces[0][2]) if pieces[0][2] else d)
                continue
            (ax, ay), (bx, by) = self._wall_pts(d)
            ux, uy = (bx - ax) / length, (by - ay) / length
            for p0, p1, vals in pieces:
                out.append(dict(d, x1=ax + ux * p0, y1=ay + uy * p0,
                                x2=ax + ux * p1, y2=ay + uy * p1, **vals))
        return out

    def _stud_differs(self, w: dict, stud_size: str | None = None) -> bool:
        """True when the wall's own thickness_in frames at a different stud
        size than the Walls setting. With no setting given, any usable
        thickness counts."""
        over = self._wall_stud_override(w)
        return over is not None and (stud_size is None
                                     or over != str(stud_size))

    def _unframed_thick_walls(self, drawn: list[dict],
                              merged: list[dict],
                              stud_size: str | None = None) -> int:
        """Drawn walls that carry a usable thickness_in but did not make it
        into the framed set (they sit outside the outline rebuilt from the
        rooms). The takeoff does not frame those walls on that path."""
        n = 0
        for w in drawn:
            if not self._stud_differs(w, stud_size):
                continue
            if any(d is w for d in merged):
                continue
            if any('thickness_in' in d and self._seg_covers(d, w)
                   for d in merged):
                continue
            n += 1
        return n

    def _wall_finish(self, w: dict, settings=None):
        """The validated WallFinish of a wall, or None when the wall has none
        of the port1 keys (old drawings)."""
        if not any(k in w for k in self._FINISH_KEYS):
            return None
        from wall_finish import finish_from_wall_dict
        raw = {k: w[k] for k in self._FINISH_KEYS if k in w}
        h_in = self._wall_height_in(w, settings)
        raw['height_in'] = h_in
        return finish_from_wall_dict(raw, h_in)

    def _stamp_wall_material(self, walls: list, settings, floating=None):
        """Project wall material 'metal' on a house, garage or shed: every
        exterior wall with no cladding of its own is metal-clad, so the one
        existing metal-wall takeoff (panels, trim, no siding package) runs.
        Copies the wall dicts; a wall's own cladding always wins, and the
        default (siding) changes nothing. Returns (walls, floating)."""
        if (getattr(settings, 'building_type', 'building') not in
                ('building', 'garage', 'shed')
                or wall_material_of(settings) != 'metal'):
            return walls, floating
        ext_ids = {id(w) for w in self._exterior_walls(walls)}
        float_ids = {id(w) for w in (floating or ())}

        def stamp(w):
            if 'cladding' in w or (id(w) not in ext_ids and id(w) not in float_ids):
                return w
            return dict(w, cladding='metal')
        new = [stamp(w) for w in walls]
        by_old = {id(o): n for o, n in zip(walls, new)}
        fl = [by_old.get(id(w), stamp(w)) for w in (floating or ())]
        return new, (fl if floating is not None else None)

    # OWNER5 (owner 2026-12-06 via GC-17 P0-H3): the drawn wall thickness
    # drives the stud size. A wall drawn 6" or 8" (wall_type exterior_6 /
    # exterior_8) with no thickness_in of its own frames 2x6; this replaces
    # the Nov 28 rule that framed it at the Walls stud setting.
    _STUD_FROM_WALL_TYPE = {'exterior_6': '2x6', 'exterior_8': '2x6'}

    def _wall_stud_override(self, w: dict, settings=None, by_type: bool = False):
        """'2x4' or '2x6' from a wall's own thickness_in, else None. The
        Walls setting stays the size of every wall with no thickness.
        ``by_type`` (wall framing only): a wall with no thickness_in takes
        the stud size its drawn type is (_STUD_FROM_WALL_TYPE)."""
        fin = self._wall_finish(w, settings)
        if fin is None or fin.thickness_in is None:
            if by_type:
                return self._STUD_FROM_WALL_TYPE.get(str(w.get('wall_type') or ''))
            return None
        return '2x6' if fin.thickness_in >= self._STUD_FROM_THICK_IN else '2x4'

    @staticmethod
    def _door_style(d: dict) -> str:
        """The door's port1 style, or '' when the item carries none."""
        s = d.get('door_style')
        from door_styles import validate_door_style, inferred_style
        if not s:
            # UX1: an unstyled 7 ft+ / garage-named door is an overhead door (no lever set,
            # no pre-hung unit); every other unstyled door keeps the old '' (walk door).
            return 'overhead' if inferred_style(d) == 'overhead' else ''
        return validate_door_style(d).style

    def _door_hardware(self, d: dict) -> bool:
        """An overhead door and an open passage take no lever set, lockset,
        hinges or threshold."""
        return self._door_style(d) not in ('overhead', 'open')

    def _door_sliding(self, d: dict) -> bool:
        """Glass and storefront doors take a sliding door lockset, not a
        lever set or an entry lockset + deadbolt."""
        return self._door_style(d) in ('glass', 'storefront')

    def _wall_thick_in(self, w: dict, stud_depth: float = 3.5) -> float:
        if 'thickness_in' in w:
            fin = self._wall_finish(w)
            if fin is not None and fin.thickness_in:
                return float(fin.thickness_in)
        wt = str(w.get('wall_type') or '')
        if wt in self._EXT_WALL_TYPES:
            return stud_depth + 1.0
        t = self._WALL_THICK_IN.get(wt)
        return float(t) if t else stud_depth + 1.0

    def _dedupe_walls(self, walls: list[dict]) -> tuple[list[dict], list[str]]:
        """Drop walls drawn twice on the same floor (same ends, either
        direction, to the inch). The first one drawn stays. Returns the walls
        and one warning per doubled wall."""
        seen: dict = {}
        out: list[dict] = []
        times: dict = {}
        for w in walls:
            a, b = self._wall_pts(w)
            key = (self._story_of(w), tuple(sorted((
                (round(a[0]), round(a[1])), (round(b[0]), round(b[1]))))))
            if key in seen and seen[key] is not w:
                times[key] = times.get(key, 1) + 1
                continue
            if key not in seen:
                seen[key] = w
                out.append(w)
        msgs = []
        for key, n in times.items():
            (x1, y1), (x2, y2) = key[1]
            msgs.append(f'Wall ({x1}, {y1})-({x2}, {y2}) is drawn {n} times; '
                        f'counted once.')
        return out, msgs

    def _wall_junctions(self, walls: list[dict], spacing: float,
                        stud_depth: float = 3.5) -> dict:
        """Field studs and every junction of one floor's walls.

        A wall drawn twice is one wall (and a warning). The same wall dict
        listed more than once (an undrawn upper floor repeating the 1st) is
        one plan counted that many times (``copies``). Junctions are found at
        wall ends and where two walls cross or meet mid-span. At each node
        the arms (wall pieces leaving it) decide the type: one arm is a free
        end, two straight arms a splice, two turning arms a corner (exterior
        when both walls are exterior), three or more arms are wall-Ts, one
        3-stud package per arm past two (a + crossing is two Ts). A wall end
        snaps to the wall it meets within half that wall's thickness plus
        1" (never less than 3"); a bigger gap stays a free end and is
        reported, as is a wall running past the wall it meets."""
        out = {'field': 0, 'ext_corners': 0, 'int_corners': 0, 'tees': 0,
               'crossings': 0, 'ends': 0, 'splices': 0, 'copies': 1,
               'warnings': [], 'unique': [], 'detail': []}
        groups: dict = {}
        order: list = []
        times: dict = {}
        for w in walls:
            a, b = self._wall_pts(w)
            if math.hypot(b[0] - a[0], b[1] - a[1]) < 1:
                continue
            times[id(w)] = times.get(id(w), 0) + 1
            key = tuple(sorted((
                (round(a[0]), round(a[1])),
                (round(b[0]), round(b[1])),
            )))
            if key not in groups:
                groups[key] = []
                order.append(key)
            if not any(g is w for g in groups[key]):
                groups[key].append(w)
        if not groups:
            return out
        copies = max(times.values())
        unique = [groups[k][0] for k in order]
        for k in order:
            if len(groups[k]) > 1:
                (x1, y1), (x2, y2) = k
                out['warnings'].append(
                    f'Wall ({x1}, {y1})-({x2}, {y2}) is drawn {len(groups[k])} '
                    f'times; counted once.')
        segs = []
        for w in unique:
            a, b = self._wall_pts(w)
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            segs.append((a, b, length, self._wall_thick_in(w, stud_depth)))
        n = len(segs)
        ext_ids = {id(w) for w in self._exterior_walls(unique)}
        is_ext = [id(w) in ext_ids for w in unique]
        # Pair nodes: two walls that meet or cross (not parallel).
        nodes = []          # (x, y, arms)
        claimed = set()     # (wall, 0 start | 1 end) taken by a pair node
        overruns = []
        stub = self._OVERRUN_IN
        for i in range(n):
            a1, b1, l1, t1 = segs[i]
            d1 = ((b1[0] - a1[0]) / l1, (b1[1] - a1[1]) / l1)
            for j in range(i + 1, n):
                a2, b2, l2, t2 = segs[j]
                d2 = ((b2[0] - a2[0]) / l2, (b2[1] - a2[1]) / l2)
                den = d1[0] * d2[1] - d1[1] * d2[0]
                if abs(den) < 0.05:
                    continue
                rx, ry = a2[0] - a1[0], a2[1] - a1[1]
                s1 = (rx * d2[1] - ry * d2[0]) / den
                s2 = (rx * d1[1] - ry * d1[0]) / den
                tol1 = max(3.0, t2 / 2.0 + 1.0)   # wall i's end to wall j
                tol2 = max(3.0, t1 / 2.0 + 1.0)
                if not (-tol1 <= s1 <= l1 + tol1 and -tol2 <= s2 <= l2 + tol2):
                    continue
                arms, ends, runs = [], [], []
                ok = True
                for w_i, s_, l_, tol in ((i, s1, l1, tol1), (j, s2, l2, tol2)):
                    mine = []
                    for side, arm in ((0, s_), (1, l_ - s_)):
                        # side 0: arm back to the start; 1: on to the end
                        if arm > stub:
                            mine.append((w_i, side))
                        else:
                            ends.append((w_i, side))
                            if arm > tol:
                                runs.append((w_i, arm))
                    if not mine:
                        ok = False
                    arms.extend(mine)
                if not ok:
                    continue
                claimed.update(ends)
                overruns.extend(runs)
                px, py = a1[0] + d1[0] * s1, a1[1] + d1[1] * s1
                nodes.append((px, py, arms))
        # Wall ends not taken by a pair node: free ends and straight splices.
        for i, (a, b, _l, _t) in enumerate(segs):
            if (i, 0) not in claimed:
                nodes.append((a[0], a[1], [(i, 1)]))
            if (i, 1) not in claimed:
                nodes.append((b[0], b[1], [(i, 0)]))
        clusters = []
        for x, y, arms in nodes:
            for c in clusters:
                if abs(c['x'] - x) <= 3.0 and abs(c['y'] - y) <= 3.0:
                    m = c['n']
                    c['x'] = (c['x'] * m + x) / (m + 1)
                    c['y'] = (c['y'] * m + y) / (m + 1)
                    c['n'] = m + 1
                    c['arms'] |= set(arms)
                    break
            else:
                clusters.append({'x': x, 'y': y, 'n': 1, 'arms': set(arms)})
        hull = self._convex_hull([(c['x'], c['y']) for c in clusters])

        def arm_dir(arm):
            i, side = arm
            a, b, l_, _t = segs[i]
            d = ((b[0] - a[0]) / l_, (b[1] - a[1]) / l_)
            return (-d[0], -d[1]) if side == 0 else d

        story = self._story_of(unique[0])
        # Partition allowance pieces (entered rows, no positions) stand for
        # partitions that meet other walls: each end is a wall-T, not a
        # free end, and no bead.
        allowance = all(w.get('_allow') for w in unique)
        allow_ends = []
        for c in clusters:
            arms = sorted(c['arms'])
            k = len(arms)
            if k == 0:
                continue
            hit = [unique[a[0]] for a in arms]
            if k == 1 and allowance:
                allow_ends.append(hit)
            elif k == 1:
                out['ends'] += 1
                out['detail'].append(('end', 1, hit))
                i = arms[0][0]
                gap = min((self._dist_point_seg(c['x'], c['y'], segs[j][0], segs[j][1])
                           for j in range(n) if j != i), default=1e9)
                if gap <= self._NEAR_MISS_IN:
                    out['warnings'].append(
                        f'Wall end at ({c["x"]:.0f}, {c["y"]:.0f}) on floor {story} '
                        f'stops {gap:.0f}" short of the next wall; framed as a '
                        f'free end. Join it or confirm the gap.')
            elif k == 2:
                u, v = arm_dir(arms[0]), arm_dir(arms[1])
                if u[0] * v[0] + u[1] * v[1] < -0.95:
                    out['splices'] += 1
                    out['detail'].append(('splice', 1, hit))
                else:
                    on_hull = any(math.hypot(c['x'] - hx, c['y'] - hy) <= 6.0
                                  for hx, hy in hull)
                    both = is_ext[arms[0][0]] and is_ext[arms[1][0]]
                    if both or on_hull:
                        out['ext_corners'] += 1
                        out['detail'].append(('ext', 1, hit))
                    else:
                        out['int_corners'] += 1
                        out['detail'].append(('int', 1, hit))
            else:
                # OWNER8 (GC-check-MERGE-ALLACC 0315a04): at a node where
                # four walls meet and the two exteriors turn (the L
                # reentrant, OWNER4 home at (20,32)), book those as
                # corners, not only 2 wall-Ts. The two interiors still
                # T into the exterior package.
                ext_arms = [a for a in arms if is_ext[a[0]]]
                int_arms = [a for a in arms if not is_ext[a[0]]]

                def _turning(pair):
                    if len(pair) != 2:
                        return False
                    u, v = arm_dir(pair[0]), arm_dir(pair[1])
                    return u[0] * v[0] + u[1] * v[1] > -0.95

                if (k >= 4 and len(ext_arms) == 2 and len(int_arms) == 2
                        and _turning(ext_arms) and _turning(int_arms)):
                    # OWNER9 (GC a2f046d): the two exteriors are the corner;
                    # the two interiors stay the 2 existing wall-Ts (no
                    # separate interior corner, which double-counted).
                    out['ext_corners'] += 1
                    out['detail'].append(('ext', 1, [unique[a[0]] for a in ext_arms]))
                    out['tees'] += 2
                    out['detail'].append(('tee', 2, hit))
                    out['crossings'] += 1
                else:
                    out['tees'] += k - 2
                    out['detail'].append(('tee', k - 2, hit))
                    if k >= 4:
                        out['crossings'] += 1
        if allow_ends:
            # OWNER7 (GC-check-MERGE-ALLACC Q1): an entered partition piece has
            # no drawn junctions; two pieces share a junction, so its two ends
            # are one wall-T between them (not one T per entered wall end).
            m = int(math.ceil(len(allow_ends) / 2.0 - 1e-9))
            out['tees'] += m
            out['detail'].append(('tee', m, allow_ends[0]))
        for i, arm in overruns:
            a, b, _l, _t = segs[i]
            msg = (
                f'Wall ({a[0]:.0f}, {a[1]:.0f})-({b[0]:.0f}, {b[1]:.0f}) on floor '
                f'{story} runs {arm:.0f}" past the wall it meets; the stub is '
                f'not framed as a junction.')
            if msg not in out['warnings']:
                out['warnings'].append(msg)
        field = 0
        for w in unique:
            lf_in = self._wall_len_ft(w) * 12.0
            field += max(0, ceil_qty(lf_in / spacing) - 1)
        out.update(field=field, copies=copies, unique=unique)
        return out

    def _wall_assemblies(self, walls: list[dict], spacing: float):
        """(field, corner studs, wall-T studs, end studs, mid-T count) of one
        floor, from ``_wall_junctions``. Interior corners are 3-stud packages
        and count with the wall-Ts here; splices count with the ends."""
        j = self._wall_junctions(walls, spacing)
        c = j['copies']
        return (j['field'] * c,
                j['ext_corners'] * self._STUDS_CORNER * c,
                (j['int_corners'] * self._STUDS_CORNER + j['tees'] * self._STUDS_TEE) * c,
                (j['ends'] * self._STUDS_END + j['splices'] * self._STUDS_SPLICE) * c,
                0)

    def _exterior_walls(self, walls: list[dict]) -> list[dict]:
        """Walls that sit on one outside edge of the plan."""
        if any('_wkind' in w for w in walls):
            return [w for w in walls if w.get('_wkind') in self._EXTERIOR_KINDS]
        segs = []
        pts = []
        for w in walls:
            a, b = self._wall_pts(w)
            segs.append((w, a, b))
            pts.extend((a, b))
        if not pts:
            return []
        minx = min(p[0] for p in pts)
        maxx = max(p[0] for p in pts)
        miny = min(p[1] for p in pts)
        maxy = max(p[1] for p in pts)
        ext = []
        for w, a, b in segs:
            dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
            if dx >= dy:
                on = (
                    (abs(a[1] - miny) <= 6 and abs(b[1] - miny) <= 6)
                    or (abs(a[1] - maxy) <= 6 and abs(b[1] - maxy) <= 6)
                )
            else:
                on = (
                    (abs(a[0] - minx) <= 6 and abs(b[0] - minx) <= 6)
                    or (abs(a[0] - maxx) <= 6 and abs(b[0] - maxx) <= 6)
                )
            if on:
                ext.append(w)
        return ext or list(walls)

    @staticmethod
    def _dist_point_seg(px: float, py: float, a, b) -> float:
        ax, ay = a
        bx, by = b
        dx, dy = bx - ax, by - ay
        span = dx * dx + dy * dy
        if span < 1.0:
            return math.hypot(px - ax, py - ay)
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / span))
        return math.hypot(px - (ax + t * dx), py - (ay + t * dy))

    def _split_walls(self, walls: list[dict]):
        """Exterior walls, interior walls, and their lengths in feet."""
        ext = self._exterior_walls(walls)
        ext_ids = {id(w) for w in ext}
        interior = [w for w in walls if id(w) not in ext_ids]
        ext_lf = sum(self._wall_len_ft(w) for w in ext)
        int_lf = sum(self._wall_len_ft(w) for w in interior)
        return ext, interior, ext_lf, int_lf

    @staticmethod
    def _unplaced_opening(kind: str, spec: dict) -> dict:
        """A door or window from the entered schedule: sizes only, no plan
        position. wall_type / exterior on the spec is kept when present."""
        spec = spec or {}
        if kind == 'door':
            d = {'type': 'door', 'x': 0, 'y': 0,
                 'width': float(spec.get('width_in', 36) or 36),
                 'height': float(spec.get('height_in', 80) or 80),
                 '_unplaced': True}
        else:
            w = float(spec.get('width_in', 36) or 36)
            d = {'type': 'window', 'x1': 0, 'y1': 0, 'x2': w, 'y2': 0,
                 'height': float(spec.get('height_in', 36) or 36),
                 '_unplaced': True}
        wt = spec.get('wall_type') or spec.get('on_wall')
        if wt:
            d['wall_type'] = wt
        if 'exterior' in spec:
            d['exterior'] = bool(spec['exterior'])
        return d

    def _opening_is_placed(self, d: dict) -> bool:
        """False for form-entered / schedule openings with no plan position."""
        if d.get('_unplaced'):
            return False
        return self._opening_ends(d) is not None

    def _opening_own_role(self, d: dict) -> str:
        """'ext' or 'int' from the opening's own wall type, else ''."""
        if isinstance(d.get('exterior'), bool):
            return 'ext' if d['exterior'] else 'int'
        wt = str(d.get('wall_type') or d.get('on_wall') or d.get('_wkind') or '')
        wt = wt.lower().strip()
        if wt in ('exterior', 'exterior_6', 'exterior_8', 'ext', 'ext_unc',
                  'structural', 'outside'):
            return 'ext'
        if wt in ('interior', 'int', 'partition', 'inside'):
            return 'int'
        return ''

    def _host_wall_role(self, host: dict | None, walls: list[dict]) -> str:
        """'ext' or 'int' from a host wall, else ''."""
        if host is None:
            return ''
        kind = host.get('_wkind')
        if kind in self._EXTERIOR_KINDS:
            return 'ext'
        if kind is not None:
            return 'int'
        ext_ids = {id(w) for w in self._exterior_walls(walls)}
        return 'ext' if id(host) in ext_ids else 'int'

    def _opening_unit_width(self, d: dict) -> float:
        if d.get('type') == CASED_OPENING_KEYS['type'] or 'wall_thickness_in' in d:
            return _cased_wh(d)[0]
        if d.get('type') == 'door' or ('width' in d and 'x2' not in d):
            return self._opening_wh(d, default_h=80)[0]
        return self._opening_wh(d)[0]

    def _opening_wall_roles(self, openings: list[dict],
                            walls: list[dict]) -> dict:
        """id(opening) -> 'ext' or 'int'.

        Use the opening's own wall type when it is known; a placed opening
        takes its host wall. Unplaced (entered-schedule) openings are split
        in proportion to the entered walls' exterior vs interior length;
        the widest fill the exterior share so the answer does not depend
        on entry order. (qb-r13)
        """
        known: dict = {}
        unknown: list = []
        for d in openings:
            own = self._opening_own_role(d)
            if own:
                known[id(d)] = own
                continue
            # Form-entered schedule items are tagged _unplaced so they do
            # not pick up a wall at the origin. Anything else (including a
            # drawn cased opening at 0,0) still takes its host wall.
            if not d.get('_unplaced'):
                role = self._host_wall_role(self._opening_host(d, walls), walls)
                if role:
                    known[id(d)] = role
                    continue
            unknown.append(d)
        if unknown:
            stories = {self._story_of(d) for d in unknown}
            pool = [w for w in walls if self._story_of(w) in stories] or list(walls)
            _ext, _intw, ext_lf, int_lf = self._split_walls(pool)
            total = ext_lf + int_lf
            n = len(unknown)
            n_ext = n if total <= 1e-9 else int(round(n * ext_lf / total))
            n_ext = max(0, min(n, n_ext))
            ranked = sorted(range(n), key=lambda i: (
                -self._opening_unit_width(unknown[i]),
                i))
            ext_set = set(ranked[:n_ext])
            for i, d in enumerate(unknown):
                known[id(d)] = 'ext' if i in ext_set else 'int'
        return known

    def _opening_is_exterior(self, d: dict, ext_walls: list[dict],

                             tol: float = 18.0) -> bool:
        """True when the opening sits on an exterior wall."""
        if d.get('type') == 'door' or ('width' in d and 'x2' not in d):
            x = float(d.get('x', 0) or 0)
            y = float(d.get('y', 0) or 0)
        else:
            x = float(d.get('x1', d.get('x', 0)) or 0)
            y = float(d.get('y1', d.get('y', 0)) or 0)
        for w in ext_walls:
            if self._dist_point_seg(x, y, *self._wall_pts(w)) <= tol:
                return True
        return False

    def _opening_host(self, d: dict, walls: list[dict],
                      tol: float = 18.0) -> dict | None:
        """The wall an opening sits on: the nearest one on the opening's own
        floor within ``tol`` inches."""
        if d.get('type') == 'door' or ('width' in d and 'x2' not in d):
            x = float(d.get('x', 0) or 0)
            y = float(d.get('y', 0) or 0)
        else:
            x = float(d.get('x1', d.get('x', 0)) or 0)
            y = float(d.get('y1', d.get('y', 0)) or 0)
        best, best_d = None, tol
        story = self._story_of(d)
        for w in walls:
            if self._story_of(w) != story:
                continue
            dist = self._dist_point_seg(x, y, *self._wall_pts(w))
            if dist <= best_d:
                best, best_d = w, dist
        return best

    @staticmethod
    def _opening_ends(d: dict):
        """The two ends of a placed door or window, in plan inches, or None
        when it was never placed. A door sits at its hinge point and runs
        its width along its rotation; a window is drawn x1,y1 to x2,y2."""
        if 'x1' in d and 'x2' in d:
            a = (float(d.get('x1') or 0), float(d.get('y1') or 0))
            b = (float(d.get('x2') or 0), float(d.get('y2') or 0))
        else:
            if d.get('x') is None and d.get('y') is None:
                return None
            a = (float(d.get('x') or 0), float(d.get('y') or 0))
            r = math.radians(float(d.get('rotation') or 0))
            wd = float(d.get('width') or 36)
            b = (a[0] + wd * math.cos(r), a[1] + wd * math.sin(r))
        if a == (0.0, 0.0) and b[1] == 0.0 and 'x1' not in d:
            return None              # entered on the form, never placed
        return a, b

    @staticmethod
    def _opening_name(d: dict) -> str:
        if d.get('type') == 'door':
            return f'Door {float(d.get("width") or 36):g}"'
        a = (float(d.get('x1') or 0), float(d.get('y1') or 0))
        b = (float(d.get('x2') or 0), float(d.get('y2') or 0))
        return f'Window {math.hypot(b[0] - a[0], b[1] - a[1]):g}"'

    def _opening_warnings(self, openings: list[dict], walls: list[dict],
                          tol: float = 18.0,
                          skip: set | None = None) -> list[str]:
        """Plain warnings for doors and windows that are not along a wall on
        their own floor (both ends within 18" of it) and for two openings
        that overlap on the same wall by more than 1".

        Those openings are not framed (CQ r10, GC item 11): ``skip`` gets
        the id() of each one so kings, jacks, header and cripples are left
        out. The unit, hardware and casing are still listed (qb-r13).
        Nothing is removed from the drawing. Of an overlapping pair, the one framed is the first along
        the wall from its start point (then the wider, then drawing order);
        a later one that overlaps any framed opening there is skipped."""
        msgs: list[str] = []
        on_wall: dict = {}
        if skip is None:
            skip = set()
        for idx, d in enumerate(openings):
            ends = self._opening_ends(d)
            if ends is None or d.get('_unplaced'):
                continue
            (ax, ay), (bx, by) = ends
            story = self._story_of(d)
            mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
            host, best = None, None
            touch = False
            for w in walls:
                if self._story_of(w) != story:
                    continue
                pa, pb = self._wall_pts(w)
                da = self._dist_point_seg(ax, ay, pa, pb)
                db = self._dist_point_seg(bx, by, pa, pb)
                touch = touch or min(da, db) <= tol
                if da <= tol and db <= tol:
                    dm = self._dist_point_seg(mx, my, pa, pb)
                    if best is None or dm < best:
                        host, best = w, dm
            if host is None:
                where = (f'only one end is on a wall on floor {story}' if touch
                         else f'no wall on floor {story} within 18"')
                msgs.append(f'{self._opening_name(d)} at ({ax:g}, {ay:g})-({bx:g}, {by:g}) '
                            f'is not along a wall ({where}); not framed.')
                skip.add(id(d))
                continue
            p, q = self._wall_pts(host)
            ln = math.hypot(q[0] - p[0], q[1] - p[1])
            if ln < 1:
                continue
            ux, uy = (q[0] - p[0]) / ln, (q[1] - p[1]) / ln
            t1 = (ax - p[0]) * ux + (ay - p[1]) * uy
            t2 = (bx - p[0]) * ux + (by - p[1]) * uy
            on_wall.setdefault(id(host), (host, []))[1].append(
                (min(t1, t2), max(t1, t2), d, idx))
        for host, spans in on_wall.values():
            # Stable: first along the wall, then the wider, then drawing order.
            spans.sort(key=lambda s: (round(s[0], 3), -round(s[1] - s[0], 3), s[3]))
            (x1, y1), (x2, y2) = self._wall_pts(host)
            kept: list = []
            for i in range(len(spans)):
                b0, b1, db, _ = spans[i]
                for a0, a1, da, _ in kept:
                    over = min(a1, b1) - max(a0, b0)
                    if over > 1.0:
                        msgs.append(f'{self._opening_name(da)} and {self._opening_name(db)} '
                                    f'overlap {over:g}" on wall ({x1:g}, {y1:g})-'
                                    f'({x2:g}, {y2:g}); {self._opening_name(db)} '
                                    f'not framed.')
                        skip.add(id(db))
                        break
                else:
                    kept.append(spans[i])
        return msgs

    # Rough opening allowance over the unit width, 1/2 in shim each side.
    _RO_SHIM_IN = 1.0

    def _roof_span_ft(self, d: dict, walls: list[dict]) -> float:
        """Building width for IRC R602.7(1) at an opening: the roof span
        across the ridge. A drawn roof piece over the opening gives it;
        else the short side of the roof footprint (the drawn rooms, house
        and garage each their own, or the outline of the exterior walls)."""
        ends = self._opening_ends(d)
        if ends:
            px = (ends[0][0] + ends[1][0]) / 2.0
            py = (ends[0][1] + ends[1][1]) / 2.0
        else:
            px = py = None

        def _dist(b):
            dx = max(b[0] - px, 0.0, px - b[2])
            dy = max(b[1] - py, 0.0, py - b[3])
            return math.hypot(dx, dy)

        # A drawn roof piece over the opening: its span across the ridge,
        # the same span Code Check uses for rafters (code_checks_irc).
        best = None
        for rf in (getattr(self, '_rw_roofs', None) or []):
            b = self._box(rf)
            span = abs(float(rf.get('h') or 0)) if rf.get('ridge') == 'x' \
                else abs(float(rf.get('w') or 0))
            if span < 12 or px is None or _dist(b) > 24.0:
                continue
            key = (_dist(b), -span)
            if best is None or key < best[0]:
                best = (key, span)
        if best is not None:
            return best[1] / 12.0
        boxes = list(getattr(self, '_rw_boxes', None) or [])
        if not boxes:
            pts = [p for w in (self._exterior_walls(walls) or walls)
                   for p in self._wall_pts(w)]
            if not pts:
                return 0.0
            boxes = [(min(p[0] for p in pts), min(p[1] for p in pts),
                      max(p[0] for p in pts), max(p[1] for p in pts))]
        if len(boxes) > 1:
            if px is not None:
                boxes = [min(boxes, key=_dist)]
            else:
                boxes = [max(boxes, key=lambda b: min(b[2] - b[0], b[3] - b[1]))]
        b = boxes[0]
        # No roof drawn: the short side, as Code Check does for rafters.
        return min(b[2] - b[0], b[3] - b[1]) / 12.0

    _WIDE_BUILDING_NOTE = (
        'building width over 36 ft: headers sized as LVL; verify with supplier/PE')
    # Owner 2026-12-06 7:22: always the national model code, 2024 IRC.
    _KY_JURISDICTION_NOTE = (
        'Code basis: 2024 IRC (national model code); confirm with the local building official.')

    def _maybe_wide_building_note(self, report, d, walls, settings) -> None:
        """One list note when an exterior bearing header sits on a roof
        span past the R602.7(1) 36 ft column (kyle2 is 50 ft)."""
        note = self._WIDE_BUILDING_NOTE
        if note in report.warnings:
            return
        width = self._roof_span_ft(d, walls)
        if width <= 0:
            width = float(getattr(settings, 'building_width_ft', 0) or 0)
        if width > 36.0 + 1e-9:
            report.warnings.append(note)

    def _maybe_jurisdiction_note(self, report) -> None:
        note = self._KY_JURISDICTION_NOTE
        if note not in report.warnings:
            report.warnings.append(note)

    def _opening_header(self, d: dict, unit_in: float, walls: list[dict],
                        settings: EstimatorSettings, top_floor: int,
                        ext_ids: set, wall_sz: str, *,
                        role: str | None = None,
                        interior_table: bool = False
                        ) -> tuple[str, int, str, int | None]:
        """Header for a bearing-wall opening, by rough opening (unit + 1 in).
        Exterior walls follow 2024 IRC Table R602.7(1) (building width,
        ground snow, floors above) and go to an LVL past the table. A
        cased opening in an interior bearing wall uses 2024 IRC Table
        R602.7(2) (qb-r13). Other interior bearing openings keep the
        rough-opening rows (_header_spec). Table NJ is applied only to
        exterior bearing openings (qb-r13). The 4th value is the table
        NJ (jacks per end) or None."""
        ro_in = unit_in + self._RO_SHIM_IN
        if role is None:
            if not d.get('_unplaced'):
                host = self._opening_host(d, walls)
                if host is not None and id(host) not in ext_ids:
                    return (*_header_spec(ro_in), None)
                if host is not None:
                    role = 'ext'
            if role is None:
                role = self._opening_own_role(d) or 'ext'
        width = self._roof_span_ft(d, walls)
        if width <= 0:
            width = float(getattr(settings, 'building_width_ft', 0) or 0)
        story = self._story_of(d)
        floors = max(0, int(top_floor) - max(1, story))
        if role != 'ext':
            if interior_table:
                return _interior_header_spec(ro_in, width, floors,
                                             wall_sz != '2x4')
            return (*_header_spec(ro_in), None)
        snow = float(getattr(settings, 'ground_snow_psf', 0) or 0) or 30.0
        return _exterior_header_spec(ro_in, width, snow, floors,
                                     wall_sz != '2x4')

    def _jack_note(self, note: str, nj, unit_in: float, used_nj='same') -> str:
        """The header note's "N jacks a side" must match the jacks listed in
        the stud line (max of the table NJ and the rough-opening row)."""
        if nj is None:
            return note
        real = _jacks_both_ends(unit_in + self._RO_SHIM_IN,
                                nj if used_nj == 'same' else used_nj)[1] // 2
        if real == int(nj):
            return note
        old = f"{nj} jack{'' if nj == 1 else 's'} a side"
        new = f"{real} jack{'' if real == 1 else 's'} a side"
        return note.replace(old, new + f' (rough-opening row; the table asks {nj})')

    def _header_len_in(self, unit_in: float, nj_per_end=None) -> float:
        """Header length for a unit width: the rough opening (unit + 1 in)
        plus 1-1/2 in of bearing per jack at each end. A 72 in unit with 2
        jacks a side: 73 + 4 x 1.5 = 79 in (GC item 13). Jacks per side are
        max(the table NJ, the r10 RO row); kings stay on the RO row."""
        ro_in = unit_in + self._RO_SHIM_IN
        jack = _jacks_both_ends(ro_in, nj_per_end)[1]
        return ro_in + jack * 1.5

    def _wall_is_bearing(self, w: dict | None, top_floor: int,
                         settings: EstimatorSettings) -> bool:
        """True unless the wall is known not to carry load.

        A ``bearing`` key on the wall wins. Exterior walls, the house-to-
        garage wall and 'structural' walls bear. A partition bears unless it
        is on the top floor under a truss roof (the trusses span the
        exterior walls). A partition under another floor is left bearing:
        which ones carry that floor is the designer's call (GC item 12)."""
        if w is None:
            return True
        flag = w.get('bearing', w.get('load_bearing'))
        if isinstance(flag, bool):
            return flag
        kind = w.get('_wkind')
        if kind is not None and kind != 'int':
            return True
        if str(w.get('wall_type') or '') in ('structural', 'exterior_6', 'exterior_8'):
            return True
        if kind is None:
            return True
        truss = str(getattr(settings, 'roof_framing', 'stick')) == 'truss'
        return not (truss and self._story_of(w) >= top_floor)

    def _calc_walls(self, report: MaterialReport,
                    sched: LumberSchedule,
                    walls: list[dict],
                    doors: list[dict],
                    windows: list[dict],
                    settings: EstimatorSettings,
                    band_sqft: float = 0.0,
                    cased: list[dict] | tuple = (),
                    _ctx: dict | None = None):

        if not walls and _ctx is None:
            return
        if _ctx is None:
            self._cut_pool = {'header': {}, 'sill': {}, 'trim': {}}
        # A wall with its own thickness_in is framed at that size (qb-port1);
        # the rest keep the Walls setting. No wall carries the key on an old
        # drawing, so that path never leaves this function.
        if _ctx is None and not str(settings.surface_mode).startswith('rails'):
            over = {id(w): self._wall_stud_override(w, settings, by_type=True)
                    for w in walls}
            if any(v and v != settings.stud_size for v in over.values()):
                return self._calc_walls_by_size(
                    report, sched, walls, doors, windows, settings,
                    band_sqft, cased, over)
        walls_all = _ctx['all'] if _ctx is not None else walls

        waste  = settings.waste_pct
        mode   = settings.surface_mode
        ss     = settings.stud_spacing   # inches
        sz     = settings.stud_size
        ht_ft  = settings.ceiling_ht_ft
        pc     = settings.plate_count

        total_lf = sum(self._wall_len_ft(w) for w in walls)

        if str(mode).startswith('rails'):
            self._calc_rails(report, sched, walls, settings)
            return

        # ── Wall framing mode ─────────────────────────────────────────────────
        # Plates are CONTINUOUS runs cut from stock (bottom + top/cap layers).
        plate_layers = 1 + max(1, pc)      # 1 bottom + (1 or 2) top plates
        plate_run_ft = total_lf * (1 + waste / 100)
        # OWNER5 (GC-17 P1-S2): on a slab the first-floor bottom plate is PT
        # (R317.1.2) and is the sill; upper floors keep a plain plate.
        slab_lf = (sum(self._wall_len_ft(w) for w in walls if self._story_of(w) <= 1)
                   if str(settings.foundation_type) == 'slab' else 0.0)
        plate_note = f"{total_lf:.0f} lf run (+{waste:.0f}% waste)"
        for layer in range(plate_layers):
            lbl = ('bottom plate' if layer == 0
                   else 'top plate' if layer == 1 else 'cap plate')
            if layer == 0 and slab_lf > 0:
                runs = [(f'PT {sz} bottom plate (sill on the slab)', slab_lf)]
                if total_lf - slab_lf > 0.5:
                    runs.append((f'{sz} bottom plate', total_lf - slab_lf))
                for name, lf in runs:
                    for stock, count in sorted(sched.fill_run_best(lf * (1 + waste / 100)).items()):
                        report.add(self.CAT_WALL, f'{name} × {stock}\'', count, 'pcs',
                                   f'{lf:.0f} lf run (+{waste:.0f}% waste)')
                continue
            for stock, count in sorted(sched.fill_run_best(plate_run_ft).items()):
                report.add(self.CAT_WALL, f'{sz} {lbl} × {stock}\'',
                           count, 'pcs',
                           plate_note)

        # Stud cut: each wall's own height_in, else the building ceiling,
        # minus bottom plate + top plate(s). The next stock length in
        # sched (default STOCK_LENGTHS_FT) is ordered; mixed heights are
        # separate lines. No height_in (or height at the ceiling) keeps
        # the same single line as before.
        n_plates = 1 + max(1, pc)
        ceiling_stock = self._stud_stock_for_height(ht_ft, sched, n_plates)

        def _stock_of(w):
            return self._wall_stud_stock(w, settings, sched, n_plates)

        def _empty_grp():
            return dict(field=0, corner_studs=0, int_corner_studs=0,
                        tee_studs=0, end_studs=0, kings=0, jacks=0,
                        cut_jacks=0)

        stud_groups: dict = {}

        def _grp(stock):
            if stock not in stud_groups:
                stud_groups[stock] = _empty_grp()
            return stud_groups[stock]

        # Ends are the corner, wall-T, or splice package. Field studs are
        # the ones between those ends. An opening removes the studs it
        # covers, then kings and jacks are added back.
        # Each floor is its own plan: corners and wall-Ts are found per floor.
        by_story: dict = {}
        for w in walls_all:
            by_story.setdefault((self._story_of(w), bool(w.get('_allow'))),
                                []).append(w)
        field = corner_studs = int_corner_studs = tee_studs = end_studs = 0
        depth = (_ctx['depth'] if _ctx is not None
                 else self._STUD_DEPTH_IN.get(str(sz), 3.5))
        for _story in sorted(by_story):
            j = self._wall_junctions(by_story[_story], ss, depth)
            if _ctx is not None:
                j = self._junctions_for_size(j, _ctx['sizes'], sz, ss)
            c = j['copies']
            field += j['field'] * c
            corner_studs += j['ext_corners'] * self._STUDS_CORNER * c
            int_corner_studs += j['int_corners'] * self._STUDS_CORNER * c
            tee_studs += j.get('tee_studs', j['tees'] * self._STUDS_TEE) * c
            end_studs += (j['ends'] * self._STUDS_END
                          + j['splices'] * self._STUDS_SPLICE) * c
            for msg in j['warnings']:
                if msg not in report.warnings:
                    report.warnings.append(msg)
            sizes = _ctx['sizes'] if _ctx is not None else None
            for w in j['unique']:
                if sizes is not None and sizes.get(id(w), sz) != sz:
                    continue
                _grp(_stock_of(w))['field'] += (
                    max(0, ceil_qty(self._wall_len_ft(w) * 12.0 / ss) - 1) * c)
            for kind, n, arms in j['detail']:
                arms_all = list(arms)
                if sizes is not None:
                    owner = max((sizes.get(id(a), '2x4') for a in arms),
                                key=lambda s: self._STUD_DEPTH_IN.get(s, 3.5))
                    if kind == 'tee':
                        hosts, branch = self._tee_split(arms_all)
                        if hosts and branch:
                            owner = sz      # split below by wall
                    if owner != sz:
                        continue
                    arms = [a for a in arms if sizes.get(id(a), sz) == sz] or arms
                st = max(_stock_of(a) for a in arms)
                g = _grp(st)
                if kind == 'ext':
                    g['corner_studs'] += n * self._STUDS_CORNER * c
                elif kind == 'int':
                    g['int_corner_studs'] += n * self._STUDS_CORNER * c
                elif kind == 'tee' and sizes is not None:
                    hosts, branch = self._tee_split(arms_all)
                    if hosts and branch:
                        h_sz = max((sizes.get(id(a), '2x4') for a in hosts),
                                   key=lambda s: self._STUD_DEPTH_IN.get(s, 3.5))
                        b_sz = max((sizes.get(id(a), '2x4') for a in branch),
                                   key=lambda s: self._STUD_DEPTH_IN.get(s, 3.5))
                        if h_sz == sz:
                            _grp(max(_stock_of(a) for a in hosts))['tee_studs'] += (
                                n * self._TEE_BACKERS * c)
                        if b_sz == sz:
                            _grp(max(_stock_of(a) for a in branch))['tee_studs'] += (
                                n * (self._STUDS_TEE - self._TEE_BACKERS) * c)
                    else:
                        _cs = self._crossing_split(arms_all, n, sizes)
                        if _cs is not None:
                            if sz in _cs:
                                _grp(max(_stock_of(a) for a in arms_all))[
                                    'tee_studs'] += _cs[sz] * c
                        else:
                            g['tee_studs'] += n * self._STUDS_TEE * c
                elif kind == 'tee':
                    g['tee_studs'] += n * self._STUDS_TEE * c
                elif kind == 'end':
                    g['end_studs'] += n * self._STUDS_END * c
                elif kind == 'splice':
                    g['end_studs'] += n * self._STUDS_SPLICE * c
        # Openings in a non-bearing partition: one king and one jack each
        # side to hang the door, a flat 2x head, no R602.7 header
        # (CQ r7, GC audit item 12).
        top_floor = max([self._story_of(w) for w in walls_all]
                        + [int(getattr(settings, 'num_stories', 1) or 1)])
        roles = (_ctx['roles'] if _ctx is not None
                 else self._opening_wall_roles(
                     list(doors) + list(windows) + list(cased), walls))
        nonbearing = set()
        for o in list(doors) + list(cased):
            # OWNER7 (GC-check-MERGE-ALLACC Q1): an entered door that falls in
            # the interior share hangs in a partition (one king and one jack
            # a side, flat head), as the drawn partition doors do.
            if o.get('_unplaced') and roles.get(id(o)) == 'int':
                nonbearing.add(id(o))
                continue
            if not self._wall_is_bearing(self._opening_host(o, walls_all),
                                         top_floor, settings):
                nonbearing.add(id(o))
        ext_ids = {id(w) for w in self._exterior_walls(walls_all)}
        kings = jacks = cut_jacks_all = 0
        # Kings by the r10 rough-opening row (unit + 1"). Jacks per side are
        # max(the R602.7(1) NJ, that same row) (qb-r12), and the table NJ
        # applies only to exterior bearing openings (qb-r13). A cased
        # opening takes the same 1 in rough-opening allowance (qb-r12).

        def _opening_stock(opening):
            host = self._opening_host(opening, walls_all)
            if host is not None:
                return _stock_of(host)
            return ceiling_stock

        def _host_h_in(opening):
            host = self._opening_host(opening, walls_all)
            if host is not None:
                return self._wall_full_height_in(host, settings)
            return ht_ft * 12.0

        def _trim(opening, kind, ow, oh, hdr_depth, jack, above, below):
            """Jacks and cripples of one opening that are cut from longer
            stock go to the job-wide cut pool; the rest of the jacks stay
            in the stud line. Returns the jacks that stay."""
            nonlocal cut_jacks_all
            if self._OPENING_STUDS_FROM_FIELD:
                self._pool_trim(report, sz, opening, kind, oh,
                                _host_h_in(opening), n_plates, hdr_depth,
                                jack, 0, 0, _opening_stock(opening),
                                keep_jacks=True)
                return jack
            stay = self._pool_trim(report, sz, opening, kind, oh,
                                   _host_h_in(opening), n_plates, hdr_depth,
                                   jack, above, below,
                                   _opening_stock(opening))
            _grp(_opening_stock(opening))['cut_jacks'] += jack - stay
            cut_jacks_all += jack - stay
            return stay

        def _take_field(opening, ow):
            nonlocal field
            if self._OPENING_STUDS_FROM_FIELD:
                return
            red = max(0, math.floor(ow / ss) - 1)
            field = max(0, field - red)
            g = _grp(_opening_stock(opening))
            g['field'] = max(0, g['field'] - red)

        for d in doors:
            ow, _oh = self._opening_wh(d, default_h=80)
            if id(d) in nonbearing:
                king, jack = 2, 2
                hd = 1.5                         # one flat 2x
            else:
                hsz, _hp, _hn, nj = self._opening_header(
                    d, ow, walls_all, settings, top_floor, ext_ids, sz,
                    role=roles.get(id(d)))
                hd = self._header_depth_in(hsz)
                king, jack = _jacks_both_ends(
                    ow + self._RO_SHIM_IN, None if d.get('_unplaced') else nj,
                    KY_DEFAULTS.get('wind_speed_mph'))
            jack = _trim(d, 'door', ow, _oh, hd, jack, ceil_qty(ow / ss), 0)
            kings += king
            jacks += jack
            _take_field(d, ow)
            g = _grp(_opening_stock(d))
            g['kings'] += king
            g['jacks'] += jack
        for wn in windows:
            ow, _oh = self._opening_wh(wn)
            hsz, _hp, _hn, nj = self._opening_header(
                wn, ow, walls_all, settings, top_floor, ext_ids, sz,
                role=roles.get(id(wn)))
            king, jack = _jacks_both_ends(
                ow + self._RO_SHIM_IN, None if wn.get('_unplaced') else nj,
                KY_DEFAULTS.get('wind_speed_mph'))
            jack = _trim(wn, 'window', ow, _oh, self._header_depth_in(hsz),
                         jack, ceil_qty(ow / ss), ceil_qty(ow / ss))
            kings += king
            jacks += jack
            _take_field(wn, ow)
            g = _grp(_opening_stock(wn))
            g['kings'] += king
            g['jacks'] += jack
        for co in cased:
            # Framed like a door: the same king / jack rule, cripples over
            # the header only (no sill).
            ow, _coh, _t = _cased_wh(co)
            if id(co) in nonbearing:
                king, jack = 2, 2
                hd = 1.5
            else:
                hsz, _hp, _hn, nj = self._opening_header(
                    co, ow, walls_all, settings, top_floor, ext_ids, sz,
                    role=roles.get(id(co)), interior_table=True)
                hd = self._header_depth_in(hsz)
                king, jack = _jacks_both_ends(
                    ow + self._RO_SHIM_IN, None if co.get('_unplaced') else nj,
                    KY_DEFAULTS.get('wind_speed_mph'))
            jack = _trim(co, 'cased opening', ow, _coh, hd, jack,
                         ceil_qty(ow / ss), 0)
            kings += king
            jacks += jack
            _take_field(co, ow)
            g = _grp(_opening_stock(co))
            g['kings'] += king
            g['jacks'] += jack

        knee_note = ""
        if self._knee_eave_bands:
            _tall = []
            for _w in self._exterior_walls(walls_all):
                _rise = self._knee_rise_in_on_wall(_w)
                if _rise <= 0.5:
                    continue
                if _ctx is not None and _ctx['sizes'].get(id(_w), sz) != sz:
                    continue
                _full = self._wall_height_in(_w, settings) + _rise
                _tall.append(
                    f"{self._wall_len_ft(_w):.0f} lf wall is {_full:.0f} in. tall "
                    f"({_full - _rise:.0f} in. + {_rise:.0f} in. under the raised "
                    f"short-side eave): studs cut {_full - n_plates * 1.5:.1f} in. "
                    f"from {_stock_of(_w)}' stock, corner posts the same")
            if _tall:
                knee_note = " Taller wall: " + "; ".join(_tall) + "."
        total_studs = (field + corner_studs + int_corner_studs + tee_studs
                       + end_studs + kings + jacks)
        live_groups = {st: g for st, g in stud_groups.items()
                       if (g['field'] + g['corner_studs'] + g['int_corner_studs']
                           + g['tee_studs'] + g['end_studs'] + g['kings']
                           + g['jacks']) > 0}
        if len(live_groups) <= 1:
            stud_stock = (next(iter(live_groups)) if live_groups
                          else ceiling_stock)
            # Fasteners follow every stud, the cut jacks too.
            adj_studs = self._waste_pcs(total_studs + cut_jacks_all, waste)
            adj_line = self._waste_pcs(total_studs, waste)
            if total_studs or adj_line:
                report.add(self.CAT_WALL, f'{sz} stud × {stud_stock}\'',
                           adj_line, 'pcs',
                           self._stud_count_note(
                               field, corner_studs, int_corner_studs, tee_studs,
                               end_studs, kings, jacks, waste, cut_jacks_all)
                            + knee_note)
        else:
            adj_studs = 0
            for stud_stock in sorted(live_groups):
                g = live_groups[stud_stock]
                tot = (g['field'] + g['corner_studs'] + g['int_corner_studs']
                       + g['tee_studs'] + g['end_studs'] + g['kings']
                       + g['jacks'])
                adj = self._waste_pcs(tot, waste)
                adj_studs += self._waste_pcs(tot + g['cut_jacks'], waste)
                report.add(self.CAT_WALL, f'{sz} stud × {stud_stock}\'',
                           adj, 'pcs',
                           self._stud_count_note(
                               g['field'], g['corner_studs'],
                               g['int_corner_studs'], g['tee_studs'],
                               g['end_studs'], g['kings'], g['jacks'], waste,
                               g['cut_jacks'])
                            + knee_note)

        if windows:
            n_sill = self._SILLS_PER_WINDOW
            sill_note = ('1 sill per window' if n_sill == 1
                         else f'{n_sill} sills per window')
            for wn in windows:
                w_in = self._opening_wh(wn)[0]
                ro_in = w_in + self._RO_SHIM_IN
                self._pool_cut(
                    report, 'sill', sz, n_sill, ro_in / 12.0, 'window',
                    f'{sz} rough sill (cut to opening)',
                    f'{sill_note}: {ro_in:g}" (rough opening = unit + 1")')

        # Headers sized per opening — dimensional to 8 ft, LVL for wider spans.
        # Header length runs the rough opening (the unit plus 1/2 in each
        # side for shimming) plus 1-1/2 in of bearing per jack at each end
        # (GC item 13). Header size and the king/jack rows follow the rough
        # opening too (qb-r10): a 72" unit is a 73" RO, past the 6 ft 2x8 row.
        ro = self._RO_SHIM_IN
        spacers = 0
        fillers = 0     # OWNER5 (GC-17 P0-H3): 2-ply 2x headers in a 2x6 wall
        for d in doors:
            opening_in, _ = self._opening_wh(d, default_h=80)
            if id(d) in nonbearing:
                stock = sched.round_up(self._ft(opening_in) + 0.5)
                self._pool_cut(
                    report, 'header', sz, 1, self._ft(opening_in) + 0.5,
                    'door, non-bearing wall',
                    f'{sz} flat header × {stock}\' (door, non-bearing wall)',
                    f'{int(opening_in)}" opening in a non-bearing partition: '
                    f'one flat 2x, no load-bearing header (IRC R602.7)')
                continue
            size, plies, note, nj = self._opening_header(
                d, opening_in, walls_all, settings, top_floor, ext_ids, sz,
                role=roles.get(id(d)))
            nj_tab = nj
            self._maybe_wide_building_note(report, d, walls_all, settings)
            self._maybe_jurisdiction_note(report)
            if d.get('_unplaced'):
                nj = None       # no plan position: the rough-opening row only
            note = self._jack_note(note, nj_tab, opening_in, nj)
            hdr_in = self._header_len_in(opening_in, nj)
            stock  = sched.round_up(self._ft(hdr_in))
            self._pool_cut(
                report, 'header', size, plies, hdr_in / 12.0, 'door',
                f'{size} header × {stock}\' (door)',
                f'{int(opening_in)}" opening → {note}; '
                f'{opening_in + ro:g}" RO, {hdr_in:g}" header'
                + ('; overhead door, plies sandwich the jacks'
                   if self._door_style(d) == 'overhead' else ''))
            if sz == '2x4' and str(size).startswith('2x'):
                spacers += 1
            elif sz == '2x6' and str(size).startswith('2x') and int(plies or 0) == 2:
                fillers += 1

        for wn in windows:
            opening_in, _ = self._opening_wh(wn)
            size, plies, note, nj = self._opening_header(
                wn, opening_in, walls_all, settings, top_floor, ext_ids, sz,
                role=roles.get(id(wn)))
            nj_tab = nj
            self._maybe_wide_building_note(report, wn, walls_all, settings)
            self._maybe_jurisdiction_note(report)
            if wn.get('_unplaced'):
                nj = None
            note = self._jack_note(note, nj_tab, opening_in, nj)
            hdr_in = self._header_len_in(opening_in, nj)
            stock  = sched.round_up(self._ft(hdr_in))
            self._pool_cut(
                report, 'header', size, plies, hdr_in / 12.0, 'window',
                f'{size} header × {stock}\' (window)',
                f'{int(opening_in)}" opening → {note}; '
                f'{opening_in + ro:g}" RO, {hdr_in:g}" header')
            if sz == '2x4' and str(size).startswith('2x'):
                spacers += 1
            elif sz == '2x6' and str(size).startswith('2x') and int(plies or 0) == 2:
                fillers += 1
        for co in cased:
            opening_in = _cased_wh(co)[0]
            if id(co) in nonbearing:
                stock = sched.round_up(self._ft(opening_in) + 0.5)
                self._pool_cut(
                    report, 'header', sz, 1, self._ft(opening_in) + 0.5,
                    'cased opening, non-bearing wall',
                    f'{sz} flat header × {stock}\' (cased opening, non-bearing wall)',
                    f'{int(opening_in)}" cased opening in a non-bearing partition: '
                    f'one flat 2x, no load-bearing header (IRC R602.7)')
                continue
            # Interior bearing cased openings: IRC 2024 Table R602.7(2)
            # (qb-r13). Exterior cased openings stay on R602.7(1).
            size, plies, note, nj = self._opening_header(
                co, opening_in, walls_all, settings, top_floor, ext_ids, sz,
                role=roles.get(id(co)), interior_table=True)
            nj_tab = nj
            self._maybe_wide_building_note(report, co, walls_all, settings)
            self._maybe_jurisdiction_note(report)
            if co.get('_unplaced'):
                nj = None
            note = self._jack_note(note, nj_tab, opening_in, nj)
            hdr_in = self._header_len_in(opening_in, nj)
            stock = sched.round_up(self._ft(hdr_in))
            self._pool_cut(
                report, 'header', size, plies, hdr_in / 12.0, 'cased opening',
                f'{size} header × {stock}\' (cased opening)',
                f'{int(opening_in)}" cased opening (no door) → {note}; '
                f'{opening_in + ro:g}" RO, {hdr_in:g}" header')
            if sz == '2x4' and str(size).startswith('2x'):
                spacers += 1
            elif sz == '2x6' and str(size).startswith('2x') and int(plies or 0) == 2:
                fillers += 1
        if spacers:
            report.add(self.CAT_WALL, '1/2" plywood header spacer',
                       spacers, 'pcs',
                       'Two 1-1/2" plies plus a 1/2" spacer make a 3-1/2" header '
                       'in a 2x4 wall.')
        if fillers:
            report.add(self.CAT_WALL, '2" rigid foam header filler (2x6 wall)',
                       fillers, 'pcs',
                       'Two 1-1/2" plies plus 2" of rigid foam (or 1/2" plywood '
                       'and foam) fill a 5-1/2" wall at each 2-ply header.')

        if _ctx is not None:
            _ctx['adj'] = _ctx.get('adj', 0) + adj_studs
            return
        self._emit_cut_pool(report, sched)
        self._emit_wall_sheathing(report, walls, band_sqft, settings)

        wall_screws = adj_studs * 6
        report.add(self.CAT_WALL, '3" framing screws / 16d sinkers',
                   ceil_qty(wall_screws / 50) * 50, 'each',
                   '~6 per stud for plate connections')

    # ── OWNER5 (GC-17 P0-H6): crawl vents per R408.2 + ground cover ─────────
    def _crawl_vents_r408(self, report, foot_rooms, settings) -> None:
        """Recount the crawl vents the foundation listed: net free area at
        1 sf per 1,500 sf with a vapor-retarder ground cover (R408.2
        exception), at least one vent within 3 ft of each corner, and list
        the ground cover. Values from code_tables."""
        idx = [i for i, ln in enumerate(report.lines)
               if ln.description == 'Foundation crawl space vent']
        if not idx or not foot_rooms:
            return
        import code_tables as _ct
        area, perim, _e = self._rect_union(foot_rooms)
        out_c, in_c = self._union_corners(foot_rooms)
        corners = int(out_c) + int(in_c)
        need_sf = area / _ct.CRAWL_VENT_SF_PER_NET_SF_COVERED
        by_area = int(math.ceil(need_sf / _ct.CRAWL_VENT_NET_SF_EACH - 1e-9))
        vents = max(2, corners, by_area)
        ln = report.lines[idx[0]]
        ln.qty = vents
        ln.notes = (f'IRC R408.2: {need_sf:.2f} sf net free area (1 sf per '
                    f'{_ct.CRAWL_VENT_SF_PER_NET_SF_COVERED:g} sf of {area:.0f} sf crawl, '
                    f'with the ground cover) = {by_area} vents at about '
                    f'{_ct.CRAWL_VENT_NET_SF_EACH:g} sf each (check the vent label); '
                    f'one within {_ct.CRAWL_VENT_CORNER_FT:g} ft of each of {corners} corners')
        for i in reversed(idx[1:]):
            del report.lines[i]
        if any((ln.description or '').startswith('6-mil poly crawl ground vapor retarder')
               for ln in report.lines):
            return        # OWNER6: the b3 vapor retarder line is the ground cover
        cover = (area + perim * _ct.CRAWL_GROUND_COVER_UP_WALL_FT) * (1 + settings.waste_pct / 100.0)
        report.add(self.CAT_CONC, '6-mil poly crawl space ground cover (1000 sqft roll)',
                   int(math.ceil(cover / _ct.CRAWL_GROUND_COVER_ROLL_SF - 1e-9)), 'rolls',
                   f'{area:.0f} sf crawl + {_ct.CRAWL_GROUND_COVER_UP_WALL_FT:g} ft up '
                   f'{perim:.0f} lf of wall, laps and waste ({cover:.0f} sf); the vapor '
                   'retarder that allows the R408.2 vent exception')

    # ── OWNER5 (GC-17 P1-S5): fascia on a truss roof (shed / garage) ─────────
    def _add_truss_fascia(self, report, scene_items, sched, settings) -> None:
        """2x6 fascia board along every eave and rake of the drawn roof
        pieces: eave = piece length + 2 overhangs, rake = (half span +
        overhang) on the slope. A stick roof lists its own subfascia."""
        roofs = [d for d in scene_items or [] if d.get('type') == 'roof']
        counts: dict = {}
        eave_lf = rake_lf = 0.0
        for rf in roofs:
            sp = self._piece_settings(settings, rf)
            x0, y0, x1, y1 = self._box(rf)
            w, h = (x1 - x0) / 12.0, (y1 - y0) / 12.0
            if w <= 0 or h <= 0:
                continue
            ov = float(sp.rafter_overhang_ft or 0)
            try:
                pitch = float(rf.get('pitch') or sp.roof_pitch or 0)
            except (TypeError, ValueError):
                pitch = 0.0
            slope = math.sqrt(1 + (pitch / 12.0) ** 2)
            if self._stick_roof_is_hip(sp, [rf]):
                runs_e = [w + 2 * ov, w + 2 * ov, h + 2 * ov, h + 2 * ov]
                runs_r = []
            else:
                rdg = str(rf.get('ridge') or '').lower()
                if rdg not in ('x', 'y'):
                    rdg = 'y' if self.ridge_along_y(w, h) else 'x'
                length, span = (w, h) if rdg == 'x' else (h, w)
                runs_e = [length + 2 * ov] * 2
                runs_r = [(span / 2.0 + ov) * slope] * 4
            stocks = sorted(sched._stock)
            for run in runs_e + runs_r:
                fit = [st for st in stocks if st >= run - 1e-6]
                parts = {fit[0]: 1} if fit else sched.fill_run_best(run)
                for stock, n in parts.items():
                    counts[stock] = counts.get(stock, 0) + n
            eave_lf += sum(runs_e)
            rake_lf += sum(runs_r)
        for stock, n in sorted(counts.items()):
            report.add(self.CAT_ROOF, f"2x6 fascia × {stock}'", n, 'pcs',
                       f'{eave_lf:.0f} lf of eaves + {rake_lf:.0f} lf of rakes, '
                       'one board per run where it fits')

    # ── OWNER5 (GC-17 P1-S4/P1-H7/P1-H8/P1-H9): gable-end triangles ───────────
    def _gable_end_area(self, scene_items: list[dict], foot_rooms: list[dict],
                        settings) -> tuple[float, int]:
        """(sqft, ends) of the exterior gable-end triangles of the drawn gable
        roof pieces: each end of a piece across its ridge, half the span times
        the rise at the roof pitch (ridge taken as centered). An end that sits
        inside another roof piece or a room (an ell meeting the main roof) is
        not an outside wall. No drawn roof, or a hip: nothing."""
        roofs = [d for d in scene_items or [] if d.get('type') == 'roof']
        if not roofs:
            return 0.0, 0
        boxes = [self._box(r) for r in roofs]
        rboxes = [self._box(r) for r in foot_rooms or []]
        area, ends = 0.0, 0
        for i, rf in enumerate(roofs):
            sp = self._piece_settings(settings, rf)
            if self._stick_roof_is_hip(sp, [rf]):
                continue
            x0, y0, x1, y1 = boxes[i]
            w, h = (x1 - x0) / 12.0, (y1 - y0) / 12.0
            if w <= 0 or h <= 0:
                continue
            rdg = str(rf.get('ridge') or '').lower()
            if rdg not in ('x', 'y'):
                rdg = 'y' if self.ridge_along_y(w, h) else 'x'
            try:
                pitch = float(rf.get('pitch') or sp.roof_pitch or 0)
            except (TypeError, ValueError):
                pitch = 0.0
            if rdg == 'x':     # ridge runs along x: the ends are the x0 / x1 edges
                span = h
                mids = [(x0 - 12.0, (y0 + y1) / 2.0), (x1 + 12.0, (y0 + y1) / 2.0)]
            else:
                span = w
                mids = [((x0 + x1) / 2.0, y0 - 12.0), ((x0 + x1) / 2.0, y1 + 12.0)]
            tri = 0.5 * span * (span / 2.0) * pitch / 12.0
            for mx, my in mids:
                if any(j != i and b[0] < mx < b[2] and b[1] < my < b[3]
                       for j, b in enumerate(boxes)):
                    continue
                if any(b[0] < mx < b[2] and b[1] < my < b[3] for b in rboxes):
                    continue
                area += tri
                ends += 1
        return area, ends

    def _emit_wall_sheathing(self, report: MaterialReport, walls: list[dict],
                             band_sqft: float, settings: EstimatorSettings):
        waste = settings.waste_pct
        # Structural wall sheathing stays with framing. Walls that know their
        # kind are sheathed on the exterior only; partitions are not.
        if any('_wkind' in w for w in walls):
            sheath = self._exterior_walls(walls)
        else:
            sheath = list(walls)
        # The rim band at each framed floor line is sheathed too: the same
        # band the siding covers (_shell_outline), none under a slab floor.
        # Each wall's own height_in (qb-port1b); no key keeps the ceiling.
        _klf, knee_area, _kb = self._knee_eave_summary()
        wall_area_sqft = (self._walls_area_sqft(sheath, settings)
                          + max(0.0, float(band_sqft or 0))
                          + max(0.0, knee_area))
        plate_sf = self._skin_plate_sqft(sheath, settings)
        wall_area_sqft += plate_sf
        gable_sf = float(getattr(self, '_gable_sqft', 0.0) or 0.0)
        wall_area_sqft += gable_sf
        sheathing_sheets = ceil_qty(self._waste(wall_area_sqft, waste) / 32)
        report.add(self.CAT_WALL, '7/16" OSB wall sheathing (4×8 sheet)',
                   sheathing_sheets, 'sheets',
                   f'{wall_area_sqft:.0f} sqft wall area + {waste:.0f}% waste'
                   + (f' (includes {plate_sf:.0f} sqft over the wall plates)'
                      if plate_sf > 0 else '')
                   + self._knee_eave_area_note(band_sqft, knee_area)
                   + (f' (includes {gable_sf:.0f} sqft of gable-end triangles)'
                      if gable_sf > 0 else ''))
        # Sheathing fasteners: ~60 nails per 4×8 sheet (6" edge / 12" field).
        report.add(self.CAT_WALL, '8d ring-shank sheathing nails (per lb)',
                   max(1, ceil_qty(sheathing_sheets * 60 / 100)), 'lbs',
                   '~60 nails per sheet, ~100/lb')

    def _junctions_for_size(self, j: dict, sizes: dict, sz: str, ss: float) -> dict:
        """One floor's junction counts, only the part framed at ``sz``.

        A wall's field studs go to its own size. A corner, wall-T, end or
        splice goes to the larger stud size of the walls that meet there."""
        out = dict(j)
        out.update(field=0, ext_corners=0, int_corners=0, tees=0, ends=0,
                   splices=0)
        for w in j['unique']:
            if sizes.get(id(w), sz) == sz:
                out['field'] += max(0, ceil_qty(self._wall_len_ft(w) * 12.0 / ss) - 1)
        key = {'ext': 'ext_corners', 'int': 'int_corners', 'tee': 'tees',
               'end': 'ends', 'splice': 'splices'}
        out['tee_studs'] = 0
        for kind, n, arm_walls in j['detail']:
            owner = max((sizes.get(id(a), '2x4') for a in arm_walls),
                        key=lambda s: self._STUD_DEPTH_IN.get(s, 3.5))
            if kind == 'tee':
                hosts, branch = self._tee_split(list(arm_walls))
                if hosts and branch:
                    h_sz = max((sizes.get(id(a), '2x4') for a in hosts),
                               key=lambda s: self._STUD_DEPTH_IN.get(s, 3.5))
                    b_sz = max((sizes.get(id(a), '2x4') for a in branch),
                               key=lambda s: self._STUD_DEPTH_IN.get(s, 3.5))
                    if h_sz == sz:
                        out['tees'] += n
                        out['tee_studs'] += n * self._TEE_BACKERS
                    if b_sz == sz:
                        out['tee_studs'] += n * (self._STUDS_TEE - self._TEE_BACKERS)
                    continue
            if kind == 'tee':
                cs = self._crossing_split(arm_walls, n, sizes)
                if cs is not None:
                    if sz in cs:
                        out['tees'] += n if owner == sz else 0
                        out['tee_studs'] += cs[sz]
                    continue
            if owner == sz:
                out[key[kind]] += n
                if kind == 'tee':
                    out['tee_studs'] += n * self._STUDS_TEE
        return out

    def _crossing_split(self, arm_walls, n, sizes):
        """{stud size: studs} for a wall crossing (4 arms, two through lines)
        framed in mixed stud sizes, or None. Each wall of the smaller size
        stops there: one stud of its own size (GC-check-MERGE-ALLACC 2.4: the
        two interior branch ends at (20,32) are 2x4); the rest of the 3-stud
        tees go to the larger size."""
        arms = list(arm_walls)
        if len(arms) != 4 or n != 2 or not sizes:
            return None
        sz_of = [sizes.get(id(a), '2x4') for a in arms]
        big = max(sz_of, key=lambda s: self._STUD_DEPTH_IN.get(s, 3.5))
        small = [s for s in sz_of if s != big]
        if not small or len(small) == len(arms):
            return None
        out = {big: n * self._STUDS_TEE}
        for s in small:
            out[s] = out.get(s, 0) + 1
            out[big] -= 1
        return out

    def _tee_split(self, walls):
        """(through walls, walls that stop) at a wall-T: a wall parallel to
        another arm runs through; the rest stop there."""
        dirs = []
        for w in walls:
            (ax, ay), (bx, by) = self._wall_pts(w)
            L = math.hypot(bx - ax, by - ay)
            dirs.append(((bx - ax) / L, (by - ay) / L) if L > 1e-9 else (0.0, 0.0))
        hosts, branch = [], []
        for i, w in enumerate(walls):
            par = any(j != i and abs(dirs[i][0] * dirs[j][1] - dirs[i][1] * dirs[j][0]) < 0.05
                      for j in range(len(walls)))
            (hosts if par else branch).append(w)
        return hosts, branch

    # Headers and rough sills are cut pieces; the list shows the boards to
    # buy (owner, Nov 28: "list only the boards to buy"). Pieces collect here
    # across every wall group and are nested once, job-wide per lumber size.
    _cut_pool: dict | None = None

    # Up to this many pieces the nesting is solved exactly (every way to
    # group them); beyond it, first-fit decreasing, then any two boards (or
    # three, when few pieces are on them) are regrouped exactly if that
    # buys less. The regrouping stops after a fixed amount of work
    # (_NEST_WORK_MAX, counted in grouping steps, not seconds), so a large
    # pool costs a bounded, repeatable time and gives the same answer every
    # run.
    _NEST_EXACT_MAX = 10
    _NEST_REGROUP_PAIR = 10
    _NEST_REGROUP_TRIPLE = 9
    _NEST_WORK_MAX = 3000000

    @staticmethod
    def _nest_exact(fit: list, top, cost,
                    prefer: int | None = None) -> list[list]:
        """The grouping of `fit` (sorted, each piece <= top) into boards that
        buys the fewest feet, then (with `prefer`) the fewest boards of any
        other length, then the fewest boards. Ties keep the first grouping
        found, so the answer is fixed by the sorted pieces."""
        n = len(fit)
        size = 1 << n
        sums = [0] * size
        cst = [0] * size                  # feet bought for the group, 0 = no fit
        for m in range(1, size):
            low = m & -m
            sums[m] = sums[m ^ low] + fit[low.bit_length() - 1]
            if sums[m] <= top:
                cst[m] = cost(sums[m])
        dp: list = [None] * size
        dp[0] = ((0, 0, 0), 0)
        for m in range(1, size):
            low = m & -m
            rest = m ^ low
            sub = rest
            best = None
            while True:
                s = sub | low
                cs = cst[s]
                if cs:
                    c, o, b = dp[m ^ s][0]
                    cand = (c + cs,
                            o + (1 if prefer is not None and cs != prefer else 0),
                            b + 1)
                    if best is None or cand < best[0]:
                        best = (cand, s)
                if sub == 0:
                    break
                sub = (sub - 1) & rest
            dp[m] = best
        out = []
        m = size - 1
        while m:
            s = dp[m][1]
            out.append([fit[i] for i in range(n) if s >> i & 1])
            m ^= s
        return out

    # Cut pieces are nested in whole units of 1/4800 ft (1/400 in; port1h
    # c4). Every 1/16 in and every 0.01 ft is a whole number of units, so an
    # exact fit stays exact: 3 x 32" or 12 x 8" fill an 8' board, where the
    # old 6-decimal feet overflowed onto a 10'.
    _NEST_UNIT = 4800
    _NEST_CACHE: dict = {}   # B3 GC 12:00: nesting results by pool
    _NEST_LEGACY_STOCK = (8, 10, 12, 16)   # B3 GC 12:00: the pre-14 ft list

    @classmethod
    def _nest_cuts(cls, sched: LumberSchedule, pieces_ft: list[float],
                   prefer: int | None = None) -> dict:
        """_nest_cuts_one, never buying more feet than the 8/10/12/16 ft list
        (B3 GC 12:00).

        The exact path (up to _NEST_EXACT_MAX pieces) is least-feet for any
        stock list, so adding a length can only help. Past it, first-fit +
        regrouping is a heuristic, and 14 ft could buy more feet (e.g. 20 x
        40 in headers: 5 x 14' = 70 ft vs 6 x 10' + 8' = 68 ft). The pool is
        then also nested on the job's lengths that are in the old
        8/10/12/16 list, and the least feet (then the fewest boards) is
        kept: never more than the 8/10/12/16 result or the 0671be9 one. A
        full search of every sub-list is too slow (40 s on h-concrete).
        Results are cached by pool."""
        stocks = tuple(sorted(getattr(sched, '_stock', None) or STOCK_LENGTHS_FT))
        u = cls._NEST_UNIT
        top = float(stocks[-1])
        n_fit = sum(1 for x in pieces_ft if 0 < x <= top + 0.5 / u)
        legacy = tuple(s for s in stocks if s in cls._NEST_LEGACY_STOCK)
        if (n_fit <= cls._NEST_EXACT_MAX or legacy == stocks or not legacy
                or legacy[-1] != stocks[-1]):
            return cls._nest_cuts_one(sched, pieces_ft, prefer)
        ck = (stocks, prefer, tuple(sorted(int(round(float(x) * u))
                                           for x in pieces_ft if x > 0)))
        hit = cls._NEST_CACHE.get(ck)
        if hit is not None:
            return dict(hit)
        key = lambda r: (sum(s * b for s, (b, _k) in r.items()),   # noqa: E731
                         sum(b for b, _k in r.values()))
        best = cls._nest_cuts_one(sched, pieces_ft, prefer)
        # Lower bound: the pieces' total, up to the next foot.
        if key(best)[0] > ceil_qty(sum(x for x in pieces_ft if x > 0) - 1e-9):
            alt = cls._nest_cuts_one(LumberSchedule(list(legacy)), pieces_ft, prefer)
            if key(alt) < key(best):
                best = alt
        if len(cls._NEST_CACHE) > 512:
            cls._NEST_CACHE.clear()
        cls._NEST_CACHE[ck] = dict(best)
        return best

    @classmethod
    def _nest_cuts_one(cls, sched: LumberSchedule, pieces_ft: list[float],
                       prefer: int | None = None) -> dict:
        """{stock ft: (boards, pieces)} for the cut pieces, minimizing the
        total length bought (port1h; first-fit decreasing alone bought 16'+8'
        where 10'+8' holds the same four sills).

        Every board is bought at the shortest stock length the job carries
        that holds what is on it, never a length the job does not carry. No
        board takes more than the longest stock length; a piece longer than
        every stock length is its own special-order board
        (LumberSchedule.round_up). No kerf. Lengths are counted in whole
        _NEST_UNIT units (the nearest 1/400 in), so float noise never pushes
        an exact fit onto a longer board.
        Up to _NEST_EXACT_MAX pieces the best grouping is found exactly:
        fewest feet, then (with `prefer`, a stock length) fewest boards of
        any other length, then fewest boards.
        Past that: first-fit decreasing, then boards are regrouped exactly
        in twos and threes while that buys fewer feet (then fewer boards),
        within _NEST_WORK_MAX grouping steps. `prefer` is not in that key
        (port1h c4: it steered the search to more feet); it is a last pass
        that costs nothing (_nest_prefer). The pieces are sorted first, so
        the answer does not depend on the order they arrive in."""
        stocks = sorted(getattr(sched, '_stock', None) or STOCK_LENGTHS_FT)
        u = cls._NEST_UNIT
        top = int(round(float(stocks[-1]) * u))
        ps = sorted((max(1, int(round(float(x) * u)))
                     for x in pieces_ft if x > 0), reverse=True)
        special = [p for p in ps if p > top]
        fit = [p for p in ps if p <= top]
        cost = lambda used: sched.round_up(used / u)   # noqa: E731
        bins: list[list[int]] = []
        if fit and len(fit) <= cls._NEST_EXACT_MAX:
            bins = cls._nest_exact(fit, top, cost, prefer)
        elif fit:
            for p in fit:                                  # first fit, decreasing
                for b in bins:
                    if sum(b) + p <= top:
                        b.append(p)
                        break
                else:
                    bins.append([p])
            from itertools import combinations
            memo: dict = {}
            work = 0
            improved = True
            while improved and work < cls._NEST_WORK_MAX:
                improved = False
                for k, cap in ((2, cls._NEST_REGROUP_PAIR),
                               (3, cls._NEST_REGROUP_TRIPLE)):
                    for ids in combinations(range(len(bins)), k):
                        work += 1
                        if work >= cls._NEST_WORK_MAX:
                            break
                        n_u = sum(len(bins[i]) for i in ids)
                        if n_u > cap:
                            continue
                        union = sorted((x for i in ids for x in bins[i]),
                                       reverse=True)
                        now = (sum(cost(sum(bins[i])) for i in ids), k)
                        if now[0] * u <= sum(union):
                            continue          # nothing left to gain
                        key = tuple(union)
                        if key not in memo:
                            work += 3 ** n_u
                            memo[key] = cls._nest_exact(union, top, cost)
                        new = memo[key]
                        if (sum(cost(sum(g)) for g in new), len(new)) < now:
                            bins = [g for i, g in enumerate(bins)
                                    if i not in ids] + new
                            bins.sort(key=lambda g: (-sum(g), g))
                            improved = True
                            break
                    if improved or work >= cls._NEST_WORK_MAX:
                        break
            if prefer is not None:
                bins = cls._nest_prefer(bins, top, cost, prefer)
        out: dict = {}
        for b in bins:
            got = out.setdefault(cost(sum(b)), [0, 0])
            got[0] += 1
            got[1] += len(b)
        for p in special:
            got = out.setdefault(sched.round_up(p / u), [0, 0])
            got[0] += 1
            got[1] += 1
        return {s: (b, k) for s, (b, k) in sorted(out.items())}

    @classmethod
    def _nest_prefer(cls, bins: list, top: int, cost, prefer: int) -> list:
        """The last nesting pass (port1h c4): any one board, or any two,
        not of the `prefer` length is regrouped exactly when that keeps the
        feet bought the same (or lowers them) and puts fewer boards on other
        lengths, e.g. a 16' holding two 80-1/2" jacks becomes 2 x 8'.
        Repeated until nothing changes or _NEST_WORK_MAX steps are spent.
        It never buys more feet, so the result stays as cheap as the
        feet-optimal one, and it is fixed by the sorted boards."""
        from itertools import combinations
        other = lambda g: 0 if cost(sum(g)) == prefer else 1   # noqa: E731
        bins = sorted((sorted(g, reverse=True) for g in bins),
                      key=lambda g: (-sum(g), g))
        memo: dict = {}
        work = 0
        changed = True
        while changed and work < cls._NEST_WORK_MAX:
            changed = False
            for k in (1, 2):
                for ids in combinations(range(len(bins)), k):
                    work += 1
                    if work >= cls._NEST_WORK_MAX:
                        break
                    if not any(other(bins[i]) for i in ids):
                        continue
                    n_u = sum(len(bins[i]) for i in ids)
                    if n_u > cls._NEST_REGROUP_PAIR:
                        continue
                    key = tuple(sorted((x for i in ids for x in bins[i]),
                                       reverse=True))
                    if key not in memo:
                        work += 3 ** n_u
                        memo[key] = cls._nest_exact(list(key), top, cost, prefer)
                    new = memo[key]
                    now = (sum(cost(sum(bins[i])) for i in ids),
                           sum(other(bins[i]) for i in ids))
                    if (sum(cost(sum(g)) for g in new),
                            sum(other(g) for g in new)) < now:
                        bins = [g for i, g in enumerate(bins)
                                if i not in ids] + new
                        bins.sort(key=lambda g: (-sum(g), g))
                        changed = True
                        break
                if changed or work >= cls._NEST_WORK_MAX:
                    break
        return bins

    # Standard rough-opening head height above the floor (a 6'-8" door unit
    # + 2"), bottom plate and rough-sill thickness, for the jack and cripple
    # lengths (port1h).
    _STD_HEAD_IN = 82.0
    _PLATE_IN = 1.5
    _MIN_CRIPPLE_IN = 3.0
    _HDR_DEPTH_IN = {'2x4': 3.5, '2x6': 5.5, '2x8': 7.25, '2x10': 9.25,
                     '2x12': 11.25}

    def _header_depth_in(self, size: str) -> float:
        """Depth of a header member: a 2xN by its actual depth, an LVL by the
        depth in its name (1-3/4x9-1/4 LVL = 9-1/4 in)."""
        s = str(size)
        if s in self._HDR_DEPTH_IN:
            return self._HDR_DEPTH_IN[s]
        m = re.search(r'x(\d+)(?:-(\d+)/(\d+))?', s)
        if m and 'LVL' in s.upper():
            return int(m.group(1)) + (int(m.group(2)) / int(m.group(3))
                                      if m.group(2) else 0.0)
        return 5.5

    def _pool_trim(self, report: MaterialReport, sz: str, opening: dict,
                   kind: str, oh: float, host_h_in: float, n_plates: int,
                   hdr_depth: float, jack: int, above: int, below: int,
                   stud_stock: int = 8, keep_jacks: bool = False) -> int:
        """Record the jacks and cripples of one opening that are cut from
        longer stock; return how many jacks stay full-length studs.

        Jack: bottom plate to the underside of the header, head height
        max(82", sill + unit height + 1") less the plate. Cripples: above the
        header (stud length - jack - header depth) and, under a window, from
        the plate to the rough sill (RO bottom - plate - sill). A jack as long
        as the stud stays in the stud line. A cripple under 3" is a shim, not
        built (the header meets the plate), and is not listed."""
        try:
            from wall_hosting import opening_from_dict
            sill = max(0.0, float(opening_from_dict(opening).sill_in))
        except Exception:
            sill = 0.0
        p = self._PLATE_IN
        stud_len = host_h_in - n_plates * p
        head = max(self._STD_HEAD_IN, sill + oh + self._RO_SHIM_IN)
        jack_len = head - p
        pieces = []
        stay = jack
        c_above = stud_len - jack_len - hdr_depth
        at_plate = no_jack = False
        ro_top = sill + oh + self._RO_SHIM_IN
        short = 0.0
        if jack and jack_len < stud_len - 0.5 and not keep_jacks:
            stay = 0
            if c_above < self._MIN_CRIPPLE_IN:
                # the header reaches the top plate: no cripple over it, and
                # a header deeper than the room left is seated on the plate
                at_plate = True
                if c_above < 0:
                    jack_len = stud_len - hdr_depth
            if jack_len >= self._MIN_CRIPPLE_IN:
                pieces.append(('jack stud', jack, jack_len))
            else:
                no_jack = True               # under 3": no jack piece
        # port1h c4: the highest the head can sit is the top plate less the
        # header depth; a rough opening taller than that does not fit (the
        # header seated on the plate leaves the head low, or the opening is
        # taller than the wall). Say so, never hide it.
        # OWNER7 (GC-check-MERGE-ALLACC): the header runs at the standard head
        # (82"), so a doubled 2x12 on an 8' wall (head limit 81-3/4") is 1/4"
        # short even for an 80" door.
        if jack and head - (stud_len + p - hdr_depth) > 1e-6:
            short = round(head - (stud_len + p - hdr_depth), 2)
        if above and c_above >= self._MIN_CRIPPLE_IN:
            pieces.append(('cripple above header', above, c_above))
        c_below = head - (oh + self._RO_SHIM_IN) - 2 * p
        if below and c_below >= self._MIN_CRIPPLE_IN:
            pieces.append(('cripple below sill', below, c_below))
        pool = self._cut_pool
        if pool is None:
            pool = self._cut_pool = {'header': {}, 'sill': {}, 'trim': {}}
        recs = []
        fit_txt = ''
        if short:
            fit_txt = (f'; header does not fit: wall needs {short:g}" more '
                       f'height or a shallower header')
            msg = (f'{kind.capitalize()} header does not fit: wall needs '
                   f'{short:g}" more height or a shallower header (a '
                   f'{oh:g}" tall {kind} under a {hdr_depth:g}" deep header '
                   f'in a {host_h_in:g}" wall: head at '
                   f'{round(stud_len - hdr_depth + p, 2):g}", rough opening '
                   f'top at {round(ro_top, 2):g}")')
            if msg not in report.warnings:
                report.warnings.append(msg)
        for label, qty, ln in pieces:
            if label == 'jack stud':
                head_eff = ln + p
                text = (f'{round(ln, 2):g}" jack ({round(head_eff, 2):g}" head), '
                        f'{kind}{fit_txt}')
            else:
                head_eff = 0.0
                text = f'{label}: {ln:.1f}" long ({kind})'
            report.cut_lines.append(ReportLine(
                self.CAT_WALL, f'{sz} {label}', qty, 'pcs', text))
            recs.append(
                {'qty': int(qty), 'ft': ln / 12.0, 'opening': kind,
                 'oid': id(opening), 'stock': int(stud_stock),
                 'piece': label.split(' ')[0], 'len': round(ln, 2),
                 'head': round(head_eff, 2),
                 'label': label, 'note': '', 'plate': at_plate,
                 'no_jack': no_jack, 'short': short})
        if (at_plate or no_jack) and not pieces:
            recs.append({'qty': 0, 'ft': 0.0, 'opening': kind,
                         'oid': id(opening), 'stock': int(stud_stock),
                         'piece': 'plate', 'len': 0.0, 'head': 0.0,
                         'label': 'header on plate', 'note': '',
                         'plate': at_plate, 'no_jack': no_jack,
                         'short': short})
        if recs:
            pool['trim'].setdefault(sz, []).extend(recs)
        if at_plate or no_jack:
            report.cut_lines.append(ReportLine(
                self.CAT_WALL, f'{sz} opening seated on the top plate', 0,
                'pcs', f'header against the top plate ({kind})'
                + ('; jack under 3", none cut' if no_jack else '')
                + fit_txt))
        elif short:
            # Taller than the wall only when the rough opening itself passes the
            # top plate; otherwise the header is too deep for the standard head.
            what = ('opening taller than the wall'
                    if ro_top > stud_len + p + 1e-6 else
                    'header too deep for the wall height')
            report.cut_lines.append(ReportLine(
                self.CAT_WALL, f'{sz} {what}', 0, 'pcs',
                f'{kind}{fit_txt}'))
        return stay

    def _pool_cut(self, report: MaterialReport, kind: str, size: str,
                  qty: int, piece_ft: float, opening: str,
                  desc: str, note: str) -> None:
        """Record one opening's header or sill cuts (qty pieces of piece_ft).
        A dimensional 2xN is pooled and nested at the end; anything else
        (an LVL) is listed per opening as before."""
        report.cut_lines.append(
            ReportLine(self.CAT_WALL, desc, qty, 'pcs', note))
        if not re.match(r'^2x\d+$', str(size)):
            report.add(self.CAT_WALL, desc, qty, 'pcs', note)
            return
        pool = self._cut_pool
        if pool is None:
            pool = self._cut_pool = {'header': {}, 'sill': {}, 'trim': {}}
        pool[kind].setdefault(size, []).append(
            {'qty': int(qty), 'ft': float(piece_ft), 'opening': opening,
             'note': note})

    def _emit_cut_pool(self, report: MaterialReport,
                       sched: LumberSchedule) -> None:
        """One line per lumber size and stock length: the boards to buy for
        every header (and, separately, every rough sill) on the job."""
        pool, self._cut_pool = self._cut_pool or {}, None
        for kind, word in (('header', 'header'), ('sill', 'rough sill'),
                           ('trim', 'cripple and jack')):
            for size, recs in pool.get(kind, {}).items():
                pieces = [r['ft'] for r in recs for _ in range(r['qty'])]
                prefer = None
                if kind == 'trim' and pieces:
                    # port1h c4: at equal feet, boards go to the shortest
                    # stock length the job carries that holds the longest
                    # jack or cripple (8' for an 80-1/2" jack, also on 9' and
                    # 10' walls), as a last pass that costs nothing
                    prefer = sched.round_up(max(pieces) - 1e-9)
                nested = self._nest_cuts(sched, pieces, prefer)
                boards_all = sum(b for b, _n in nested.values())
                if kind == 'sill':
                    self._emit_sill_lines(report, size, recs, nested)
                    continue
                if kind == 'trim':
                    self._emit_trim_lines(report, size, recs, nested)
                    continue
                kinds: dict = {}
                for r in recs:
                    kinds[r['opening']] = kinds.get(r['opening'], 0) + 1
                kind_txt = ', '.join(f'{n} {k}'
                                     for k, n in sorted(kinds.items()))
                distinct: dict = {}
                for r in recs:
                    distinct[r['note']] = distinct.get(r['note'], 0) + 1
                detail = '; '.join(
                    (f'{n}\u00d7 ' if n > 1 else '') + t
                    for t, n in sorted(distinct.items()))
                first = True
                for stock, (boards, n_pcs) in nested.items():
                    def _pl(n, w):
                        return f'{n} {w}' + ('' if n == 1 else 's')
                    note = (f"{_pl(n_pcs, 'cut piece')} from "
                            f"{_pl(boards, 'board')} "
                            f"({_pl(len(recs), 'opening')}: {kind_txt}; "
                            f"{_pl(len(pieces), 'piece')} from "
                            f"{_pl(boards_all, 'board')} in all, nested "
                            f"job-wide)")
                    if first:
                        note += f'. {detail}'
                        first = False
                    report.add(self.CAT_WALL, f"{size} {word} × {stock}'",
                               boards, 'pcs', note)

    def _emit_trim_lines(self, report: MaterialReport, size: str,
                         recs: list, nested: dict) -> None:
        """Jack and cripple board lines: pieces, boards and openings in the
        note (port1h, item 5 round B)."""
        def _pl(n, one, many=None):
            return f'{n} ' + (one if n == 1 else (many or one + 's'))
        n_jack = sum(r['qty'] for r in recs if r['piece'] == 'jack')
        n_crip = sum(r['qty'] for r in recs if r['piece'] == 'cripple')
        n_all = n_jack + n_crip
        # an opening is counted once, however many piece types it has
        kinds: dict = {}
        seen: set = set()
        for r in recs:
            if r['oid'] not in seen:
                seen.add(r['oid'])
                kinds[r['opening']] = kinds.get(r['opening'], 0) + 1
        kind_txt = ', '.join(f'{n} {k}' for k, n in sorted(kinds.items()))
        n_open_all = sum(kinds.values())
        parts: dict = {}
        for r in recs:
            if r['qty']:
                key = (r['label'], r['len'], r['head'])
                parts[key] = parts.get(key, 0) + r['qty']
        detail = '; '.join(
            (f'{n}\u00d7 {ln:g}" jack ({hd:g}" head)' if lbl == 'jack stud'
             else f'{n}\u00d7 {lbl} {ln:g}"')
            for (lbl, ln, hd), n in sorted(parts.items()))
        plate_oids = {r['oid'] for r in recs if r['plate']}
        nojack_oids = {r['oid'] for r in recs if r['no_jack']}
        short_oids = {r['oid'] for r in recs if r.get('short')}
        if plate_oids:
            detail += (f'. {_pl(len(plate_oids), "opening")} with the header '
                       f'against the top plate (no cripple over it)')
        if short_oids:
            detail += (f'; {_pl(len(short_oids), "opening")} where the header '
                       f'does not fit (head below the rough opening, see the '
                       f'warnings)')
        if nojack_oids:
            detail += (f'; {_pl(len(nojack_oids), "opening")} with no jack '
                       f'piece (under 3")')
        boards_all = sum(b for b, _n in nested.values())
        first = True
        for stock, (boards, n_pcs) in nested.items():
            note = (f"{_pl(n_pcs, 'cut piece')} from {_pl(boards, 'board')} "
                    f"({_pl(n_open_all, 'opening')}: {kind_txt}; "
                    f"{_pl(n_all, 'piece')} = {_pl(n_jack, 'jack')} + "
                    f"{_pl(n_crip, 'cripple')} from "
                    f"{_pl(boards_all, 'board')} in all, nested job-wide)")
            if first:
                note += f'. {detail}'
                first = False
            report.add(self.CAT_WALL, f"{size} cripple and jack \u00d7 {stock}'",
                       boards, 'pcs', note)

    def _emit_sill_lines(self, report: MaterialReport, size: str,
                         recs: list, nested: dict) -> None:
        """The rough sill board lines and their note: how many sills, how
        long, how many boards they are cut from (port1h)."""
        def _pl(n, one, many=None):
            return f'{n} ' + (one if n == 1 else (many or one + 's'))
        lens = sorted({round(r['ft'] * 12, 2) for r in recs})
        n_sills = sum(r['qty'] for r in recs)
        per = recs[0]['qty'] if len({r['qty'] for r in recs}) == 1 else 0
        if len(lens) == 1:
            len_txt = f'{lens[0]:g}" each'
        else:
            len_txt = ', '.join(f'{x:g}"' for x in lens)
        whole = (f"{_pl(n_sills, 'sill')}, "
                 + ('one per window' if per == 1 else
                    f'{per} per window' if per else 'per window')
                 + f': {len_txt} (rough opening = unit + 1")')
        boards_all = sum(b for b, _n in nested.values())
        for stock, (boards, n_pcs) in nested.items():
            if len(nested) == 1:
                note = f"{whole}, cut from {_pl(boards_all, 'board')}."
            else:
                note = (f"{whole}; {n_pcs} of them cut from "
                        f"{_pl(boards, 'board')} of this length "
                        f"({_pl(boards_all, 'board')} in all).")
            report.add(self.CAT_WALL, f"{size} rough sill × {stock}'",
                       boards, 'pcs', note)

    def _calc_walls_by_size(self, report: MaterialReport, sched: LumberSchedule,
                            walls: list[dict], doors: list[dict],
                            windows: list[dict], settings: EstimatorSettings,
                            band_sqft: float, cased, over: dict):
        """Wall framing when some walls carry their own thickness_in.

        Each stud size is framed as its own group (plates, studs, cripples,
        sills, headers; an opening goes with the wall it sits on), sheathing
        and screws are one line each for the whole job (qb-port1)."""
        base = settings.stud_size
        sizes = {id(w): (over.get(id(w)) or base) for w in walls}
        every = list(doors) + list(windows) + list(cased)
        roles = self._opening_wall_roles(every, walls)
        # OWNER5 (GC-17 #2): an opening on no wall (the default doors and
        # windows when none are drawn) frames at the size most exterior
        # walls take, so 6 in walls do not list 2x4 kings and jacks.
        from collections import Counter
        ext_sz = Counter(sizes[id(w)] for w in walls
                         if str(w.get('wall_type') or '').startswith('exterior'))
        loose = ext_sz.most_common(1)[0][0] if ext_sz else base
        osz = {}
        for o in every:
            host = None if o.get('_unplaced') else self._opening_host(o, walls)
            osz[id(o)] = sizes.get(id(host), base) if host is not None else loose
        present = set(sizes.values()) | set(osz.values())
        order = sorted(present, key=lambda s: (self._STUD_DEPTH_IN.get(s, 3.5), s))
        ctx = {'all': walls, 'sizes': sizes, 'roles': roles, 'adj': 0,
               'depth': self._STUD_DEPTH_IN.get(str(base), 3.5)}
        for size in order:
            self._calc_walls(
                report, sched,
                [w for w in walls if sizes[id(w)] == size],
                [d for d in doors if osz[id(d)] == size],
                [d for d in windows if osz[id(d)] == size],
                replace(settings, stud_size=size), 0.0,
                [d for d in cased if osz[id(d)] == size], _ctx=ctx)
        self._emit_cut_pool(report, sched)
        self._emit_wall_sheathing(report, walls, band_sqft, settings)
        report.add(self.CAT_WALL, '3" framing screws / 16d sinkers',
                   ceil_qty(ctx['adj'] * 6 / 50) * 50, 'each',
                   '~6 per stud for plate connections')

    # ── Phase 1.8 — Concrete & Footings (all foundation types) ──────────────

    @staticmethod
    def _use_ready_mix(settings: EstimatorSettings, cuyd: float,
                       small_default: bool = False) -> bool:
        """Ready-mix or bags, per settings.concrete_supply (never both)."""
        mode = str(getattr(settings, 'concrete_supply', 'auto') or 'auto').lower()
        if mode in ('ready_mix', 'readymix', 'ready-mix', 'truck'):
            return True
        if mode in ('bags', 'bag', 'self_mix', 'self-mix'):
            return False
        # Auto: one rule for every pour, READY_MIX_MIN_CUYD (1.0 cu yd)
        # and up by truck, below it 80 lb bags; _one_concrete_supply then
        # applies the same rule to the job total so it is one or the other.
        return cuyd >= READY_MIX_MIN_CUYD

    def _add_concrete(self, report: MaterialReport, ready_desc: str,
                      cuft: float, settings: EstimatorSettings, note: str,
                      bag_desc: str = '80 lb concrete bags',
                      small_default: bool = False, category: str | None = None,
                      **list_overrides):
        """One concrete line: ready-mix cu yd or 80 lb bags, per the setting."""
        cat = category or self.CAT_CONC
        cuyd = cuft / 27.0
        if self._use_ready_mix(settings, cuyd, small_default):
            report.add(cat, ready_desc, round(cuyd, 2), 'cu yd', note, **list_overrides)
        else:
            report.add(cat, bag_desc, ceil_qty(cuft / 0.60), 'bags',
                       f'{note}  ({cuyd:.2f} cu yd, 0.60 cu ft per bag)',
                       **list_overrides)

    def _add_mudsill(self, report: MaterialReport, perim_ft: float,
                     settings: EstimatorSettings) -> None:
        """PT 2x6 mudsill: the perimeter + the owner's 10% waste, bought as
        stock boards (LumberSchedule.fill_run_best: least LF, then fewest
        boards) in the job's stock lengths (qb-gc3 fix 6; was
        ceil(perimeter / 16) with no waste)."""
        waste = float(settings.waste_pct)
        sched = LumberSchedule(getattr(settings, 'stock_lengths_ft', None))
        run = self._waste(perim_ft, waste)
        counts = sched.fill_run_best(run)
        for stock, cnt in sorted(counts.items()):
            report.add(self.CAT_CONC, f'PT 2×6 mudsill ({stock} ft length)',
                       cnt, 'each',
                       f'{perim_ft:.0f} lf perimeter + {waste:.0f}% waste = '
                       f'{run:.0f} lf in stock boards')

    def _footing_depth_ft(self, settings) -> float:
        """Pier / tube / wall depth in feet: at least the 24 in frost floor."""
        import takeoff_rules as _tr
        return _tr.pier_footing_depth_in(
            getattr(settings, 'footing_depth_in', 0),
            getattr(settings, 'frost_depth_in', None)) / 12.0

    def _calc_concrete(self, report: MaterialReport,
                       post_count: int,
                       rooms: list[dict],
                       settings: EstimatorSettings):
        ftype     = settings.foundation_type
        # B3 GC 14:53: pier / wall depth is at least the 24 in frost floor.
        depth_ft  = self._footing_depth_ft(settings)
        # GC B3 (10:29): post/pier footings above a set frost depth warn
        # (2024 IRC R403.1.4 / R403.1.4.1). No frost depth set: no warning.
        if ftype == 'posts' and post_count > 0:
            import takeoff_rules as _tr
            _fw = _tr.footing_above_frost_warning(
                settings.footing_depth_in, getattr(settings, 'frost_depth_in', None),
                'Post footing')
            if _fw and _fw not in report.warnings:
                report.warnings.append(_fw)

        if ftype == 'posts':
            # ── Helical / tube-form post footings ────────────────────────────
            if post_count <= 0:
                return
            dia_ft = settings.footing_dia_in / 12

            tube_sections = ceil_qty(depth_ft / 4) * post_count
            tube_note = f'{post_count} posts × {depth_ft:.1f} ft depth'
            if settings.building_type in ('deck', 'porch'):
                tube_note = tube_note + ' ' + self._KY_DECK_FOOTING_NOTE
            report.add(self.CAT_CONC,
                       f'{settings.footing_dia_in}" dia. Sonotube tube form (4 ft section)',
                       tube_sections, 'each',
                       tube_note)

            vol_cuft_each = math.pi * (dia_ft / 2) ** 2 * depth_ft
            total_cuft    = vol_cuft_each * post_count
            self._add_concrete(report, 'Post footing concrete (ready-mix)',
                               total_cuft, settings,
                               f'{total_cuft:.1f} cu ft total  ({post_count} footings)',
                               small_default=True, section='Footings')

            rebar_len_ft = (depth_ft + 1) * 2 * post_count
            report.add(self.CAT_CONC, '#4 rebar (10 ft lengths)',
                       ceil_qty(rebar_len_ft / 10), 'each',
                       f'{rebar_len_ft:.0f} lf total, 2 per footing',
                       section='Footings')

            base_model = 'Simpson ABA44' if settings.post_size == '4x4' else 'Simpson CB66'
            report.add(self.CAT_CONC, f'{base_model} post base', post_count, 'each')
            report.add(self.CAT_CONC, '1/2" J-bolt anchor (set in wet concrete)',
                       post_count, 'each')

        else:
            if ftype in ('footer_block', 'concrete_wall'):
                self._girder_post_footings(report, settings)
            # ── Building footprint from rooms ─────────────────────────────────
            if not rooms:
                return
            xs = [r['x'] for r in rooms] + [r['x'] + r['w'] for r in rooms]
            ys = [r['y'] for r in rooms] + [r['y'] + r['h'] for r in rooms]
            w_ft      = self._ft(max(xs) - min(xs))
            l_ft      = self._ft(max(ys) - min(ys))
            perim_ft  = 2 * (w_ft + l_ft)
            area_sqft = w_ft * l_ft
            bolts_outline = None
            plates = 4
            # An L or a house plus garage follows the real outline, not
            # the box around it (and not under a deck or porch).
            u_area, u_perim, u_edges = self._rect_union(rooms)
            if len(rooms) > 1 and u_area > 0 and abs(u_area - area_sqft) > 0.5:
                perim_ft, area_sqft = u_perim, u_area
                half = perim_ft / 4.0
                disc = half * half - area_sqft
                if disc >= 0:
                    w_ft, l_ft = half + math.sqrt(disc), half - math.sqrt(disc)
                from takeoff_rules import anchor_bolts_for_run
                bolts_outline = sum(
                    anchor_bolts_for_run(
                        math.hypot(b[0] - a[0], b[1] - a[1]) / 12.0,
                        max(settings.stock_lengths_ft or [16]))
                    for a, b in u_edges)
                plates = len(u_edges)

            if ftype == 'footer_block':
                # ── Continuous footing + CMU block stem wall ──────────────────
                # Footing: 16" wide × 8" deep continuous strip
                import takeoff_rules as _tr
                ftg_cuft = perim_ft * (16/12) * (8/12)
                # qb-gc3 fix 6: the owner's 10% on the footing pour.
                ftg_buy = self._waste(ftg_cuft, settings.waste_pct)
                self._add_concrete(report, 'Footing concrete (ready-mix)', ftg_buy,
                                   settings,
                                   f'{perim_ft:.0f} lf × 16"w × 8"d = {ftg_cuft:.1f} cu ft '
                                   f'+ {settings.waste_pct:.0f}% waste = {ftg_buy:.1f} cu ft',
                                   bag_desc='Footing concrete 80 lb bags')

                # Rebar in footing: 2 × #4 continuous, plus a 40 db lap
                # (20 in for #4) at each splice including the closer.
                _ftg_lap = _tr.bar_lap_in(4)
                _bars = _tr.continuous_bar_pieces(perim_ft, 2, _tr.REBAR_STOCK_FT,
                                                  _ftg_lap, True)
                # GC P1-H11: one bent corner bar at each outline corner, and
                # the owner's waste on the bar count.
                _corners = plates if plates else 4
                _buy = ceil_qty((_bars + _corners)
                                * (1 + settings.waste_pct / 100.0) - 1e-9)
                report.add(self.CAT_CONC, '#4 rebar for footing (10 ft length)',
                           _buy, 'each',
                           f'2 bars × {perim_ft:.0f} lf continuous footing, '
                           f'{_ftg_lap:g} in lap (40 db) at each splice ({_bars}), '
                           f'+ {_corners} corner bars, +{settings.waste_pct:.0f}% waste')

                # CMU blocks: 8×8×16 nominal
                # B3 (GC B4): crawl height is grade to the bottom of the
                # joists (2024 IRC R317.1); the stem wall runs from the
                # footing top to the sill: W = C + (F - T) - sill, courses
                # ceil((W - joint)/8) (was ceil(C/8), one short at C = 24).
                import takeoff_rules as _tr
                crawl_ht_ft    = settings.crawl_space_ht_in / 12
                blocks_per_row = perim_ft / (16/12)      # 16" long block
                # B3 GC 14:53: footing bottom = max(24 in floor, job frost).
                frost_in       = getattr(settings, 'frost_depth_in', None)
                ftg_bot_in     = _tr.footing_bottom_in(frost_in)
                stem_in        = _tr.crawl_stem_wall_in(settings.crawl_space_ht_in, ftg_bot_in)
                courses        = _tr.crawl_block_courses(settings.crawl_space_ht_in, ftg_bot_in)
                _cw = _tr.crawl_clearance_warning(settings.crawl_space_ht_in)
                if _cw and _cw not in report.warnings:
                    report.warnings.append(_cw)
                # qb-gc3 fix 6: the owner's 10% (was 5%).
                total_blocks   = self._waste_pcs(blocks_per_row * courses,
                                                 settings.waste_pct)
                report.add(self.CAT_CONC, '8×8×16 CMU concrete block',
                           total_blocks, 'each',
                           f'{courses} courses × {perim_ft:.0f} lf perimeter '
                           f'+ {settings.waste_pct:.0f}% waste; stem wall '
                           f'{stem_in:g} in = {settings.crawl_space_ht_in:g} in crawl '
                           f'(drawing/owner crawl height, grade to joist bottom; 18 in '
                           f'wood clearance {_T.cite("crawl_clearance")}, crawl space '
                           f'{_T.cite("crawl_vent").rsplit(" ", 1)[0]} R408) + '
                           f'{ftg_bot_in - _tr.STEM_FOOTING_THICK_IN:g} in '
                           f'footing top below grade ({_T.cite("footing_depth")}'
                           + (f'; {ftg_bot_in:g} in frost depth, {_T.FROST_PROTECTION_SECTION}'
                              if ftg_bot_in > _T.FOOTING_MIN_DEPTH_IN + 1e-9 else '')
                           + ') - 1.5 in sill')

                # Mortar: 1 bag (60 lb) per 25 blocks
                mortar_bags = ceil_qty(total_blocks / 25)
                report.add(self.CAT_CONC, 'Type S mortar mix (60 lb bag)',
                           mortar_bags, 'bags', '1 bag per ~25 blocks')

                # Rebar vertical in CMU cores: #4 every 32" (IRC minimum)
                vert_bars   = ceil_qty(perim_ft * 12 / 32)
                # Stem wall height (includes the below-grade run to the
                # footing top) plus 1.5 ft into the footing.
                bar_len_ft  = stem_in / 12.0 + 1.5
                report.add(self.CAT_CONC, '#4 rebar vertical in CMU cores (10 ft)',
                           ceil_qty(vert_bars * bar_len_ft / 10), 'each',
                           f'{vert_bars} cores × {bar_len_ft:.1f} ft each  (32" o.c.)')

                # Anchor bolts: one at each corner, then at most 6 ft apart.
                anchor_bolts = (bolts_outline if bolts_outline is not None
                                else self._anchor_bolt_count(
                                    w_ft, l_ft, max(settings.stock_lengths_ft or [16])))
                report.add(self.CAT_CONC, '1/2"×10" J-bolt anchor',
                           anchor_bolts, 'each',
                           f'Per sill piece (wall lines cut at '
                           f'{max(settings.stock_lengths_ft or [16]):g} ft): 12" from each '
                           f'end, 6 ft o.c. max, 2 per piece min  ({plates} wall lines, '
                           f'{perim_ft:.0f} lf; 2024 IRC R403.1.6)')

                # PT mudsill + sill gasket
                self._add_mudsill(report, perim_ft, settings)
                report.add(self.CAT_CONC, 'Sill gasket / foam seal (50 ft roll)',
                           ceil_qty(perim_ft / 50), 'each')

                # GC-A04: vents by net free area (2024 IRC R408.2): 1 sq ft
                # per 150 sq ft, or 1/1,500 with a Class I ground cover
                # (exception 1); one vent within 3 ft of each corner.
                import takeoff_rules as _tr
                nfa = float(getattr(settings, 'crawl_vent_nfa_sqin', 0)
                            or _tr.CRAWL_VENT_NFA_SQIN_DEFAULT)
                cover = bool(getattr(settings, 'crawl_vent_with_retarder', False))
                vents, need_sqin = _tr.crawl_vent_count(area_sqft, nfa, cover)
                report.add(self.CAT_CONC, 'Foundation crawl space vent',
                           vents, 'each',
                           f'{need_sqin:.0f} sq in net free area required '
                           f'({area_sqft:.0f} sqft / {"1,500" if cover else "150"}) at '
                           f'{nfa:g} sq in per vent (check the vent label), one within 3 ft '
                           f'of each corner ({_tr.ED} R408.2). Option: 1/1,500 with a Class I '
                           f'ground cover (R408.2 exc. 1) or unvented (R408.3).')
                # GC-A27: ground vapor retarder, crawl access, grouted cores.
                gv_sqft = area_sqft * 1.10
                report.add(self.CAT_CONC, '6-mil poly crawl ground vapor retarder '
                           '(1000 sqft roll)', max(1, ceil_qty(gv_sqft / 1000)), 'rolls',
                           f'{area_sqft:.0f} sqft crawl floor + 10% for 6" laps '
                           f'(Class I; {_tr.ED} R408.2 exc. 1 / R408.3)')
                report.add(self.CAT_CONC, 'Crawl space access door, 16" x 24" min '
                           '(foundation wall)', 1, 'each',
                           f'Access through the perimeter wall ({_tr.ED} R408.4)')
                grout_cuft = (vert_bars * courses + anchor_bolts) * 0.13 * (
                    1 + settings.waste_pct / 100.0)
                report.add(self.CAT_CONC, 'CMU core grout / fill, 80 lb bags',
                           max(1, ceil_qty(grout_cuft / 0.60 - 1e-9)), 'bags',
                           f'{vert_bars} reinforced cores full height + {anchor_bolts} '
                           f'anchor-bolt cells (top course), 0.13 cu ft per cell per course '
                           f'+{settings.waste_pct:.0f}% waste; grout cells with steel '
                           f'(R606)')

                # Dampproofing: exterior CMU face, grade-to-joist plus the
                # below-grade stem (F - T), which grows with the frost floor.
                damp_area = perim_ft * ((stem_in + _tr.SILL_IN) / 12.0)
                report.add(self.CAT_CONC, 'CMU block sealer / dampproofing (1 gal)',
                           max(1, ceil_qty(damp_area / 100)), 'gal',
                           f'{damp_area:.0f} sqft exterior face')

            elif ftype == 'slab':
                # ── Concrete pad on grade, turned-down edge to the frost
                # floor (B3 GC 15:30, 2024 IRC R403.1.4). FPSF R403.3 is
                # not designed by DennCad.
                import takeoff_rules as _tr
                frost_in   = getattr(settings, 'frost_depth_in', None)
                edge_bot   = _tr.slab_edge_bottom_in(frost_in)
                edge_w     = _tr.SLAB_EDGE_WIDTH_IN
                slab_th    = _tr.SLAB_THICK_IN
                slab_net   = area_sqft * (slab_th / 12)
                # GC P1-S3: the owner's waste on the slab pour too.
                slab_cuft  = self._waste(slab_net, settings.waste_pct)
                slab_cuyd  = slab_cuft / 27
                self._add_concrete(report, 'Concrete slab (ready-mix)', slab_cuft,
                                   settings,
                                   f'{area_sqft:.0f} sqft × {slab_th:g}" thick = {slab_net:.1f} cu ft'
                                   f' + {settings.waste_pct:.0f}% waste = {slab_cuft:.1f} cu ft',
                                   bag_desc='Concrete slab 80 lb concrete bags')
                extra_cuft = _tr.slab_edge_extra_cuft(perim_ft, frost_in)
                extra_buy  = self._waste(extra_cuft, settings.waste_pct)
                job_frost_set = (bool(getattr(settings, 'frost_depth_set', False))
                                 and _tr.frost_depth_is_set(frost_in))
                cl_ft = _tr.slab_edge_centerline_ft(perim_ft, edge_w)
                edge_note = (
                    f'{cl_ft:.2f} lf centerline (P {perim_ft:.0f} lf − 4×{edge_w:g}") '
                    f'× {edge_w:g}"w × {edge_bot:g}" bottom below grade '
                    f'({_T.cite("footing_depth")} / {_T.FROST_PROTECTION_SECTION}; '
                    f'{slab_th:g}" slab already in the pad pour) = {extra_cuft:.1f} cu ft '
                    f'+ {settings.waste_pct:.0f}% waste = {extra_buy:.1f} cu ft')
                if not job_frost_set:
                    edge_note = edge_note + '  ' + _tr.FROST_CONFIRM_WARNING_SLAB
                self._add_concrete(
                    report, 'Slab edge / perimeter footing concrete (ready-mix)',
                    extra_buy, settings, edge_note,
                    bag_desc='Slab edge / perimeter footing 80 lb bags',
                    section='Footings')
                _edge_lap = _tr.bar_lap_in(4)
                # GC 16:28: bar path is the outer perimeter (same 128 lf
                # closed loop as the crawl footing), not the concrete centerline.
                report.add(self.CAT_CONC, '#4 rebar for slab edge footing (10 ft length)',
                           _tr.continuous_bar_pieces(perim_ft, 2, _tr.REBAR_STOCK_FT, _edge_lap, True),
                           'each',
                           f'2 bars × {perim_ft:.0f} lf turned-down edge / perimeter footing '
                           f'({_T.cite("footing_depth")}), {_edge_lap:g} in lap (40 db) at each splice',
                           section='Footings')

                # Compacted gravel base: 4" deep
                gravel_cuyd = self._waste(area_sqft * (4/12) / 27, settings.waste_pct)
                report.add(self.CAT_CONC, 'Compacted gravel base 4" (cu yd)',
                           round(gravel_cuyd, 2), 'cu yd',
                           f'{area_sqft:.0f} sqft footprint + {settings.waste_pct:.0f}% waste')

                # Vapor barrier under slab
                vb_rolls = ceil_qty(area_sqft / 1000)
                report.add(self.CAT_CONC, '6-mil poly vapor barrier (1000 sqft roll)',
                           max(1, vb_rolls), 'rolls',
                           'Under slab moisture retarder (6 mil, 2024 IRC R506.3.3)')

                # GC-A34: one reinforcement option (setting
                # 'slab_reinforcement': 'rebar' default, or 'mesh'). The IRC
                # does not require slab reinforcement; where used it is
                # supported per 2024 IRC R506.3.4.
                if str(getattr(settings, 'slab_reinforcement', 'rebar')) == 'mesh':
                    report.add(self.CAT_CONC, '6×6 W1.4 wire mesh (100 sqft roll)',
                               ceil_qty(area_sqft / 100), 'rolls',
                               'Slab reinforcement as specified (not required by the IRC; '
                               'supported per 2024 IRC R506.3.4)')
                else:
                    # GC P1-S5: bars at 18" o.c. each way, 3 in cover at
                    # each end; a bar is one stick where it fits a 10 or
                    # 20 ft stick (cut), lapped past that.
                    sticks: dict = {}
                    grid_txt = []
                    for across, along in ((l_ft, w_ft), (w_ft, l_ft)):
                        n_bars = _tr_station_count(across * 12.0, 18.0)
                        bar = max(0.0, along - 0.5)
                        if bar <= 10.0 + 1e-9:
                            sticks[10] = sticks.get(10, 0) + n_bars
                        elif bar <= 20.0 + 1e-9:
                            sticks[20] = sticks.get(20, 0) + n_bars
                        else:
                            sticks[10] = sticks.get(10, 0) + _tr.continuous_bar_pieces(
                                bar, n_bars, 10.0, _tr.bar_lap_in(4), False)
                        grid_txt.append(f'{n_bars} bars × {bar:.1f} ft')
                    for st, cnt in sorted(sticks.items()):
                        report.add(self.CAT_CONC, f'#4 rebar slab grid 18" o.c. ({st} ft)',
                                   cnt, 'each',
                                   f'{" + ".join(grid_txt)}, 3 in cover at the ends, one '
                                   f'stick per bar where it fits (as specified, not required '
                                   f'by the IRC; supported per 2024 IRC R506.3.4). Wire mesh '
                                   f'is the other option, not both.')

                # Form boards: the trench is earth-formed below grade.
                # List 2×8 courses only for the exposed slab edge (the 4 in
                # pad at the default); more only if the drawn exposed height
                # needs it.
                form_courses = _tr.slab_edge_form_courses(slab_th)
                report.add(self.CAT_CONC, '2×8 form board (16 ft length)',
                           ceil_qty(perim_ft / 16) * form_courses, 'each',
                           f'{perim_ft:.0f} lf exposed edge × {form_courses} course'
                           f'{"s" if form_courses != 1 else ""} '
                           f'({slab_th:g} in exposed; trench earth-formed below grade)')
                exc_cuyd = _tr.slab_edge_prism_cuft(perim_ft, edge_bot, edge_w) / 27.0
                report.add(self.CAT_CONC, 'Perimeter footing excavation',
                           round(exc_cuyd, 2), 'cu yd',
                           f'{cl_ft:.2f} lf centerline × {edge_w:g}"w × {edge_bot:g}" deep '
                           f'(bottom at the frost floor, {_T.cite("footing_depth")} / '
                           f'{_T.FROST_PROTECTION_SECTION}; corners not double-counted)')

                # Fiber reinforcement — whole pour (pad + edge)
                total_cuyd = (slab_cuft + extra_buy) / 27.0
                report.add(self.CAT_CONC, 'Fiber mesh additive (1.5 lb / cu yd)',
                           ceil_qty(total_cuyd * 1.5), 'lbs',
                           f'Mix into concrete — reduces shrinkage cracking '
                           f'({total_cuyd:.2f} cu yd pad + edge)')

                # Anchor bolts: one at each corner, then at most 6 ft apart.
                anchor_bolts = (bolts_outline if bolts_outline is not None
                                else self._anchor_bolt_count(
                                    w_ft, l_ft, max(settings.stock_lengths_ft or [16])))
                anchor_bolts = self._slab_door_split_bolts(
                    rooms, settings, anchor_bolts)
                report.add(self.CAT_CONC, '1/2"×10" anchor bolt (embedded in slab)',
                           anchor_bolts, 'each',
                           f'Per sill piece (wall lines cut at '
                           f'{max(settings.stock_lengths_ft or [16]):g} ft): 12" from each '
                           f'end, 6 ft o.c. max, 2 per piece min  ({plates} wall lines, '
                           f'{perim_ft:.0f} lf; 2024 IRC R403.1.6)')

                # PT mudsill + sill gasket
                self._add_mudsill(report, perim_ft, settings)
                report.add(self.CAT_CONC, 'Sill gasket / foam seal (50 ft roll)',
                           ceil_qty(perim_ft / 50), 'each')

                # Control joints: every 10 ft grid
                cj_lf = (ceil_qty(w_ft / 10) * l_ft) + (ceil_qty(l_ft / 10) * w_ft)
                report.add(self.CAT_CONC, 'Control joint — saw-cut or tooled (lf)',
                           ceil_qty(cj_lf), 'lf',
                           '10 ft grid spacing prevents random cracking')

            elif ftype == 'concrete_wall':
                # ── Poured concrete foundation walls ─────────────────────────
                wall_ht_ft = depth_ft + 0.67   # frost depth + 8" above grade
                # Footing: 16" wide × 8" deep strip
                ftg_cuft  = perim_ft * (16/12) * (8/12)
                # qb-gc3 fix 6: the owner's 10% on the continuous footing.
                ftg_buy   = self._waste(ftg_cuft, settings.waste_pct)
                # Wall: 8" thick × wall_ht_ft tall
                wall_cuft = perim_ft * (8/12) * wall_ht_ft
                total_cuft = ftg_buy + wall_cuft

                self._add_concrete(
                    report, 'Concrete — footing + walls (ready-mix)', total_cuft,
                    settings,
                    f'Ftg {ftg_cuft:.1f} + {settings.waste_pct:.0f}% waste = '
                    f'{ftg_buy:.1f} + walls {wall_cuft:.1f} = {total_cuft:.1f} cu ft',
                    bag_desc='Concrete — footing + walls, 80 lb bags')

                # Rebar in footing: 2 × #4 continuous, same lap helper as crawl / slab edge.
                import takeoff_rules as _tr
                _ftg_lap = _tr.bar_lap_in(4)
                report.add(self.CAT_CONC, '#4 rebar in footing (10 ft)',
                           _tr.continuous_bar_pieces(perim_ft, 2, _tr.REBAR_STOCK_FT, _ftg_lap, True),
                           'each',
                           f'2 continuous bars × {perim_ft:.0f} lf, '
                           f'{_ftg_lap:g} in lap (40 db) at each splice')

                # Vertical rebar: #5 every 24" (IRC R404.1). Short dowels, not a
                # closed ring — stock count stays length / 10 (no ring lap).
                vert_count  = ceil_qty(perim_ft * 12 / 24)
                vert_len_ft = wall_ht_ft + 1.5   # extends into footing
                report.add(self.CAT_CONC, '#5 rebar vertical in walls (10 ft)',
                           ceil_qty(vert_count * vert_len_ft / 10), 'each',
                           f'{vert_count} bars × {vert_len_ft:.1f} ft  (24" o.c. IRC R404.1)')

                # Horizontal rebar: #4 every 24"; each row is a closed loop.
                horiz_rows = ceil_qty(wall_ht_ft / 2)
                report.add(self.CAT_CONC, '#4 rebar horizontal in walls (10 ft)',
                           _tr.continuous_bar_pieces(perim_ft, horiz_rows, _tr.REBAR_STOCK_FT, _ftg_lap, True),
                           'each',
                           f'{horiz_rows} rows every 24" × {perim_ft:.0f} lf, '
                           f'{_ftg_lap:g} in lap (40 db) at each splice')

                # Form panels (rental): both faces of wall
                form_sqft = perim_ft * wall_ht_ft * 2
                report.add(self.CAT_CONC, 'Concrete form panel — rental (sqft)',
                           ceil_qty(form_sqft), 'sqft',
                           f'{perim_ft:.0f} lf × {wall_ht_ft:.1f} ft × 2 faces')
                # One tie through both faces on a 12" x 24" grid: a column
                # every 24" along the wall, a row every 12" up it (CQ r5).
                tie_cols = ceil_qty(perim_ft / 2.0 - 1e-9)
                tie_rows = ceil_qty(wall_ht_ft / 1.0 - 1e-9)
                report.add(self.CAT_CONC, 'Snap tie, 8" wall (12" x 24" layout)',
                           tie_cols * tie_rows, 'each',
                           f'{tie_cols} columns at 24" o.c. along {perim_ft:.0f} lf × '
                           f'{tie_rows} rows at 12" up {wall_ht_ft:.1f} ft '
                           f'({form_sqft / 2:.0f} sqft per face)')
                report.add(self.CAT_CONC, 'Form release agent (1 gal per 400 sqft)',
                           max(1, ceil_qty(form_sqft / 400)), 'gal')

                # Anchor bolts: one at each corner, then at most 6 ft apart.
                anchor_bolts = (bolts_outline if bolts_outline is not None
                                else self._anchor_bolt_count(
                                    w_ft, l_ft, max(settings.stock_lengths_ft or [16])))
                report.add(self.CAT_CONC, '1/2"×10" anchor bolt (embedded in wall)',
                           anchor_bolts, 'each',
                           f'Per sill piece (wall lines cut at '
                           f'{max(settings.stock_lengths_ft or [16]):g} ft): 12" from each '
                           f'end, 6 ft o.c. max, 2 per piece min  ({plates} wall lines, '
                           f'{perim_ft:.0f} lf; 2024 IRC R403.1.6)')

                # PT mudsill + sill gasket
                self._add_mudsill(report, perim_ft, settings)
                report.add(self.CAT_CONC, 'Sill gasket / foam seal (50 ft roll)',
                           ceil_qty(perim_ft / 50), 'each')

                # Dampproofing: exterior wall face
                damp_area = perim_ft * wall_ht_ft
                report.add(self.CAT_CONC, 'Dampproofing / waterproofing (1 gal)',
                           max(1, ceil_qty(damp_area / 100)), 'gal',
                           f'{damp_area:.0f} sqft exterior wall face')

                # Perimeter drain tile
                report.add(self.CAT_CONC, 'Perforated drain pipe (10 ft length)',
                           ceil_qty(perim_ft / 10), 'each',
                           f'Perimeter drain  ({perim_ft:.0f} lf)')
                report.add(self.CAT_CONC, 'Drainage gravel 3/4" stone (cu yd)',
                           max(1, ceil_qty(perim_ft * 0.5 / 27)), 'cu yd',
                           'Around perimeter drain tile')


    @staticmethod
    def _add_or_sum_line(report: MaterialReport, category, description, qty,
                         unit, notes, merge_notes):
        """Add a line, or add qty to an existing same-name line (qb-r12:
        kyle2 crawl caps and bases were two lines of 48 and 16)."""
        for ln in report.lines:
            if (ln.category == category and ln.description == description
                    and ln.unit == unit):
                first = int(ln.qty)
                ln.qty = first + qty
                ln.notes = merge_notes(first)
                ln.refresh_list_fields(report._style_for(ln.category))
                return
        report.add(category, description, qty, unit, notes)

    def _cant_post_size(self, settings) -> str:
        """GC-A31: a 3-ply (4-1/2") house cantilever does not fit a 4x4 cap;
        its posts are 6x6 PT (full bearing, 2024 IRC R317.1 decay protection)."""
        from takeoff_rules import cantilever_post_size
        return cantilever_post_size(settings.post_size,
                                    int(getattr(self, '_house_cant_plies', 0) or 0))

    def _cant_cap_desc(self, settings) -> str:
        if self._cant_post_size(settings) == '6x6' and settings.post_size != '6x6':
            return 'Simpson 3-ply-on-6x6 post cap (cantilever-to-post)'
        return 'Simpson BC post cap (cantilever-to-post)'

    def _add_upper_girder_posts(self, report: MaterialReport, sched=None,
                                settings=None) -> None:
        """Upper-floor girder posts on every foundation (CQ r11).

        They go on the girder post line (added to the first-floor crawl
        line when it exists; otherwise a line of their own). Each gets a
        BC post cap at the cantilever and a post base nailed or bolted to the
        floor framing. They bear on the cantilever or blocking below: no
        footing, rebar or J-bolt. kyle2: 16 upper posts, 16 caps, 16 bases
        on crawl, posts and slab."""
        up = int(getattr(self, '_upper_girder_posts', 0) or 0)
        if up <= 0:
            return
        if settings is None:
            return
        found = False
        for ln in report.lines:
            if (ln.category == self.CAT_SUB and ' post × ' in ln.description
                    and (ln.notes or '').endswith('  (under the cantilevers)')):
                first = int(ln.qty)
                ln.qty = first + up
                stock = ln.notes.split(' posts × ', 1)[1].split(' ft stock', 1)[0]
                ln.notes = (f'{first + up} posts × {stock} ft stock  (under the cantilevers: '
                            f'{first} first floor on footings + {up} upper floor, '
                            f'bear on the cantilever or blocking below)')
                ln.refresh_list_fields(report._style_for(ln.category))
                found = True
                break
        if not found:
            post_stock = (sched.round_up(settings.post_height_ft + 0.5)
                          if sched is not None else 8)
            report.add(self.CAT_SUB, f'PT {self._cant_post_size(settings)} cantilever post × {post_stock}\'',
                       up, 'pcs',
                       f'{up} posts × {post_stock} ft stock  (under the cantilevers: '
                       f'{up} upper floor, bear on the cantilever or blocking below)')
        base_model = ('Simpson ABA44' if self._cant_post_size(settings) == '4x4'
                      else 'Simpson CB66')
        up_base_note = (f'{up} upper-floor cantilever posts, nailed or bolted to the floor '
                        f'framing; bear on the cantilever or blocking below')
        up_cap_note = (f'{up} upper-floor cantilever posts, cap at the cantilever; bear on the '
                       f'cantilever or blocking below')
        self._add_or_sum_line(
            report, self.CAT_CONC, f'{base_model} cantilever post base', up, 'each',
            up_base_note,
            lambda first: (f'{first} first-floor + {up} upper-floor cantilever posts, '
                           f'nailed or bolted to the floor framing; bear on the '
                           f'cantilever or blocking below'))
        self._add_or_sum_line(
            report, self.CAT_HW, self._cant_cap_desc(settings), up, 'each',
            up_cap_note,
            lambda first: (f'{first} first-floor + {up} upper-floor cantilever posts, '
                           f'cap at the cantilever; bear on the cantilever or blocking below'))

    def _girder_post_footings(self, report: MaterialReport,
                              settings: EstimatorSettings):
        """One footing per first-floor crawl girder post (CQ r9), posts added
        by tightening included once (they are in the girder post count).

        Same size and pour rules as the pier footings on a posts foundation:
        settings.footing_dia_in tube form, settings.footing_depth_in deep,
        0.60 cu ft per 80 lb bag. Bagged: bags per hole for that hole size
        plus a total; READY_MIX_MIN_CUYD by truck (_use_ready_mix, then the
        job total in _one_concrete_supply)."""
        n = int(getattr(self, '_girder_footing_posts', 0) or 0)
        if n <= 0:
            return
        if getattr(self, '_crawl_pad', None):
            self._crawl_pads_ok = True
            return      # pads are listed with the posts (_emit_crawl_posts)
        dia_in = settings.footing_dia_in
        depth_ft = self._footing_depth_ft(settings)
        dia_ft = dia_in / 12.0
        each_cuft = math.pi * (dia_ft / 2) ** 2 * depth_ft
        per_hole = ceil_qty(each_cuft / 0.60 - 1e-9)
        total_cuft = each_cuft * n
        cuyd = total_cuft / 27.0
        report.add(self.CAT_CONC,
                   f'Cantilever post {dia_in}" dia. Sonotube tube form (4 ft section)',
                   ceil_qty(depth_ft / 4) * n, 'each',
                   f'{n} cantilever post footings × {depth_ft:.1f} ft depth',
                   section='Footings')
        # Rebar, post base and post cap by the posts-foundation rules
        # (_calc_concrete 'posts', _calc_hardware): 2 #4 bars of depth + 1 ft
        # per footing; ABA44 for a 4x4 post, else CB66, with its J-bolt; one
        # BC post cap per post (CQ r10 e).
        rebar_lf = (depth_ft + 1) * 2 * n
        report.add(self.CAT_CONC, 'Cantilever post #4 rebar (10 ft lengths)',
                   ceil_qty(rebar_lf / 10), 'each',
                   f'{rebar_lf:.0f} lf total, 2 per cantilever post footing',
                   section='Footings')
        base_model = ('Simpson ABA44' if self._cant_post_size(settings) == '4x4'
                      else 'Simpson CB66')
        self._add_or_sum_line(
            report, self.CAT_CONC, f'{base_model} cantilever post base', n, 'each',
            '',
            lambda first: (f'{n} first-floor + {first} upper-floor cantilever posts, '
                           f'nailed or bolted to the floor framing; bear on the '
                           f'cantilever or blocking below'))
        report.add(self.CAT_CONC, 'Cantilever post 1/2" J-bolt (cast in the footing)',
                   n, 'each')
        self._add_or_sum_line(
            report, self.CAT_HW, self._cant_cap_desc(settings), n, 'each',
            '',
            lambda first: (f'{n} first-floor + {first} upper-floor cantilever posts, '
                           f'cap at the cantilever; bear on the cantilever or blocking below'))
        note = (f'{n} cantilever post footings, {dia_in}" × {depth_ft:.1f} ft = '
                f'{each_cuft:.2f} cu ft each, {total_cuft:.1f} cu ft total')
        if self._use_ready_mix(settings, cuyd, True):
            report.add(self.CAT_CONC, 'Cantilever post footing concrete (ready-mix)',
                       round(cuyd, 2), 'cu yd', note, section='Footings')
            return
        report.add(self.CAT_CONC, f'80lb bags per {dia_in}" cantilever post hole x{n}',
                   per_hole, 'bags',
                   f'Cantilever post footing: {each_cuft:.2f} cu ft per hole / 0.60 cu ft '
                   f'per bag', section='Footings')
        report.add(self.CAT_CONC, 'Cantilever post footing concrete 80 lb bags',
                   per_hole * n, 'bags',
                   f'{note}; {per_hole} bags per hole x {n}  ({cuyd:.2f} cu yd, '
                   f'0.60 cu ft per bag)', section='Footings')

    # ── Phase 1.9 — Structural Hardware ──────────────────────────────────────

    def _calc_hardware(self, report: MaterialReport,
                       joistfills: list[dict],
                       post_count: int,
                       settings: EstimatorSettings):

        total_interior_joists = 0
        for jf in joistfills:
            _span, bay, sp = self._joist_span_bay(jf)
            total_interior_joists += max(0, ceil_qty(bay / sp) - 1)

        if total_interior_joists > 0:
            # Joist hangers: 2 per interior joist (both ends)
            report.add(self.CAT_HW,
                       'Joist hanger (Simpson LUS210 or LU)',
                       total_interior_joists * 2, 'each',
                       '2 per interior joist')
            # Hurricane ties: 2 per joist
            report.add(self.CAT_HW,
                       'Hurricane tie (Simpson H2.5A)',
                       total_interior_joists * 2, 'each',
                       '1 per joist end × 2 ends')
            # Structural screws for rim/joist connection: 3 per end
            report.add(self.CAT_HW,
                       '1-1/2" joist hanger nails / screws (1 lb box)',
                       ceil_qty(total_interior_joists * 2 * 8 / 50), 'each',
                       '~8 nails per hanger, 50 per box')

        if post_count > 0:
            # Post caps: 1 per post
            report.add(self.CAT_HW,
                       'Simpson BC post cap (beam-to-post)',
                       post_count, 'each')
            # Lag screws for ledger (if any joistfills exist). A standalone
            # deck is freestanding: no ledger (qb-gc3 fix 9).
            # OWNER5 (GC-17 P1-D1): a deck drawn with the house carries its own
            # ledger lags (Table R507.9.1.3(1)) in the deck section.
            if (joistfills and settings.building_type != 'deck'
                    and not getattr(self, '_deck_fx_rooms', None)):
                longest_edge = max(
                    max(jf['w'], jf['h']) for jf in joistfills)
                lag_count = ceil_qty(self._ft(longest_edge) * 12 / 16)
                report.add(self.CAT_HW,
                           '1/2"×3.5" ledger lag bolt',
                           lag_count, 'each',
                           'Every 16 in along ledger')

    # ── Phase 1.10 — Roof Framing ─────────────────────────────────────────────

    def _drawn_roof_run(self, rooms: list[dict], roofs: list[dict] | None):
        """(run_ft, basis) of the drawn roof over these rooms, or None.

        Same run as the Code Check rafter row (code_checks_irc.rafter_runs):
        the drawn roof's span across its ridge, split at the ridge."""
        best = self._drawn_roof_item(rooms, roofs)
        if best is None:
            return None
        from code_checks_irc import rafter_runs
        runs = rafter_runs([best])
        if not runs:
            return None
        _loc, run_ft, basis = runs[0]
        return run_ft, f'drawn roof, {basis}'

    def _drawn_roof_item(self, rooms: list[dict], roofs: list[dict] | None):
        """The drawn roof piece that covers most of these rooms, or None."""
        if not roofs or not rooms:
            return None
        x0 = min(self._box(r)[0] for r in rooms)
        y0 = min(self._box(r)[1] for r in rooms)
        x1 = max(self._box(r)[2] for r in rooms)
        y1 = max(self._box(r)[3] for r in rooms)
        best, best_area = None, 0.0
        for rf in roofs:
            bx0, by0, bx1, by1 = self._box(rf)
            ov = max(0.0, min(x1, bx1) - max(x0, bx0)) * max(0.0, min(y1, by1) - max(y0, by0))
            if ov > best_area:
                best, best_area = rf, ov
        return best

    @staticmethod
    def _stick_roof_is_hip(settings: EstimatorSettings, roofs) -> bool:
        """Hip plan shape for stick framing, roofing, and trim.

        Stick mode uses stick_roof_style and never truss_type, so a leftover
        Hip truss setting cannot leak into a stick roof. Truss mode still
        uses truss_type (section-only takeoffs, drip edge, ridge cap, soffit).
        In both modes, drawn roof pieces with no ridge direction, ridge
        position, plate or peak also count as a hip (the 3D view rule), so
        old files that relied on that stay byte-identical.
        """
        framing = normalize_roof_framing(getattr(settings, 'roof_framing', None))
        if framing == 'truss':
            if str(getattr(settings, 'truss_type', '') or '').lower() == 'hip':
                return True
        elif normalize_stick_roof_style(
                getattr(settings, 'stick_roof_style', None)) == 'hip':
            return True
        roofs = [r for r in (roofs or []) if r.get('type', 'roof') == 'roof']
        if not roofs:
            return False
        return not any(
            r.get('ridge') in ('x', 'y')    # OWNER5: a saved 'y' is a gable too
            or r.get('plate_in') not in (None, '', 0, 0.0)
            or r.get('peak_in') not in (None, '', 0, 0.0)
            or r.get('ridge_at') not in (None, '')
            for r in roofs)

    def _calc_hip_rafters(self, report: MaterialReport, sched: LumberSchedule,
                          span_ft: float, eave_ft: float, run_ft: float,
                          basis: str, member: str, size: str,
                          settings: EstimatorSettings):
        """Stick-framed hip roof over one W x L rectangle (W the short side).

        Ridge L - W (none on a square: the hips meet at a hub). Commons both
        sides along the ridge plus a king common at each end. Four hips, each
        (run + overhang) x sqrt(2) in plan, sloped at the hip pitch, one size
        deeper than the commons so the jack plumb cuts bear full depth (IRC
        R802.3). Jacks at the rafter spacing on both sides of every hip,
        each as long as its distance from the corner."""
        from code_tables import rafter_length as _rafter_len
        pitch = float(settings.roof_pitch)
        ov_ft = float(settings.rafter_overhang_ft)
        r_sp = float(settings.rafter_spacing)
        waste = float(settings.waste_pct)
        W, L = min(span_ft, eave_ft), max(span_ft, eave_ft)
        run = float(run_ft) if run_ft else W / 2.0
        ridge_ft = max(0.0, L - W)

        def _adj(n):
            return int(ceil_qty(n * (1 + waste / 100)))

        # Commons: on the ridge section, both sides, plus a king common at
        # each hip end (the end-wall center rafter).
        common_len = _rafter_len(run, pitch, ov_ft * 12.0)
        common_stock = sched.round_up(common_len)
        per_side = _tr_station_count(ridge_ft * 12, r_sp) if ridge_ft > 0 else 0  # B3: ceil(L/s)+1, 2024 IRC R802.4
        kings = 2 if ridge_ft > 0 else 4
        commons = per_side * 2 + kings
        note = (f'{commons} commons × {common_stock} ft (+{waste:.0f}% waste): '
                f'{per_side} each side along the {ridge_ft:.1f} ft ridge + '
                f'{kings} king commons. IRC size for a {run:.1f} ft run '
                + (f'({basis}) ' if basis else '')
                + f'at {r_sp:g}" o.c. is {size}.')
        if size == '2x12+':
            note += ' That run is past the rafter table. Have the roof engineered.'
        report.add(self.CAT_ROOF, f'{member} rafter × {common_stock}\'',
                   _adj(commons), 'pcs', note)

        # Hips: 4, plan length (run + overhang) x sqrt(2).
        order = ['2x4', '2x6', '2x8', '2x10', '2x12']
        hip_sz = order[min(len(order) - 1, order.index(member) + 1)] \
            if member in order else '2x12'
        hip_len = (run + ov_ft) * math.sqrt(2.0 + (pitch / 12.0) ** 2)
        hip_stock = sched.round_up(hip_len)
        hip_note = (f'4 hips, {(run + ov_ft) * math.sqrt(2):.1f} ft plan × hip slope '
                    f'= {hip_len:.1f} ft; one size deeper than the {member} commons '
                    f'(IRC R802.3)')
        if hip_len > max(sched._stock):
            hip_note += '; longer than stock: splice over a brace or order LVL'
        report.add(self.CAT_ROOF, f'{hip_sz} hip rafter × {hip_stock}\'',
                   4, 'pcs', hip_note)

        # Jacks: at each spacing step from each corner, both sides of each hip.
        jack_runs = []
        jack_lengths = []
        i = 1
        while i * r_sp / 12.0 < run - 1e-6:
            jack_runs.append(i * r_sp / 12.0)
            i += 1
        jack_lengths = [_rafter_len(x, pitch, ov_ft * 12.0)
                        for x in jack_runs for _ in range(8)]
        if jack_lengths:
            summary = sched.summarize(jack_lengths)
            n_j = len(jack_lengths)
            for stock, count in sorted(summary.items()):
                report.add(self.CAT_ROOF, f'{member} jack rafter × {stock}\'',
                           _adj(count), 'pcs',
                           f'{n_j} jacks: {len(jack_runs)} per side of each hip '
                           f'at {r_sp:g}" o.c., runs {jack_runs[0]:.1f}-'
                           f'{jack_runs[-1]:.1f} ft (+{waste:.0f}% waste)')

        # Ridge, ceiling joists, ties and fascia are added by _calc_roof
        # after this returns, so a cathedral / LVL ridge is applied once.
        n_rafters = _adj(commons) if False else (commons + 4 + (len(jack_lengths) if jack_lengths else 0))
        return n_rafters

    def _add_nested_brace_boards(self, report: MaterialReport, name: str,
                                 lengths_in: list[float], waste: float,
                                 note: str) -> None:
        """Nest brace runs into 10/12/16 ft stock and add 10% waste."""
        lengths_ft = [float(x) / 12.0 for x in lengths_in if x and x > 0]
        if not lengths_ft:
            return
        brace = LumberSchedule(list(BRACE_STOCK_FT))
        net: dict[int, int] = {}
        top = max(brace._stock)
        for lf in lengths_ft:
            part = brace.fill_run_best(lf) if lf > top else {brace.round_up(lf): 1}
            for stock, count in part.items():
                net[stock] = net.get(stock, 0) + count
        for stock, count in sorted(net.items()):
            qty = self._waste_pcs(count, waste)
            # Keep the note stable so two roof masses merge cleanly.
            report.add(self.CAT_ROOF, f'2x4 {name} × {stock}\'',
                       qty, 'pcs', note)

    def _roof_hardware_spec(self, width_ft: float, length_ft: float,
                            settings: EstimatorSettings, n_stations: int,
                            along_y: bool = True, **extra) -> dict:
        """Plan-inch hardware for a W x L rectangle origin at (0, 0)."""
        width_in = float(width_ft) * 12.0
        length_in = float(length_ft) * 12.0
        spacing = float(extra.pop('spacing_in', 0) or 0)
        if spacing <= 0:
            if str(getattr(settings, 'roof_framing', 'stick')) == 'truss':
                spacing = float(getattr(settings, 'truss_spacing_in', 24.0) or 24.0)
            else:
                spacing = float(getattr(settings, 'rafter_spacing', 16) or 16)
        stations = truss_stations_in(length_in if along_y else width_in, spacing)
        if n_stations and len(stations) != int(n_stations):
            eave_in_len = length_in if along_y else width_in
            if int(n_stations) <= 1:
                stations = [0.0] if eave_in_len <= 0 else [0.0, eave_in_len][:int(n_stations)]
            else:
                step = eave_in_len / (int(n_stations) - 1)
                stations = [i * step for i in range(int(n_stations) - 1)] + [eave_in_len]
        extra.setdefault(
            'roof_framing', str(getattr(settings, 'roof_framing', 'stick') or 'stick'))
        extra.setdefault(
            'cathedral_ceiling', bool(getattr(settings, 'cathedral_ceiling', False)))
        extra.setdefault(
            'truss_type', str(getattr(settings, 'truss_type', '') or ''))
        extra.setdefault(
            'stick_roof_style',
            str(getattr(settings, 'stick_roof_style', '') or ''))
        return roof_hardware_points(
            bb=(0.0, 0.0, width_in, length_in),
            plate_z=0.0,
            pitch=float(settings.roof_pitch or 4),
            eave_in=float(settings.rafter_overhang_ft or 0.0) * 12.0,
            stations=stations,
            along_y=along_y,
            spacing_in=spacing,
            **extra)

    def _add_truss_bracing(self, report: MaterialReport, bldg_w_ft: float,
                           bldg_l_ft: float, settings: EstimatorSettings,
                           total: int, hip: bool, waste: float = 10.0) -> None:
        """Stock-board laterals, diagonals and gable braces from the schema."""
        spec = self._roof_hardware_spec(
            bldg_w_ft, bldg_l_ft, settings, total, along_y=True,
            roof_framing='truss', include_gable_braces=not hip)
        lat_note = (
            'Bottom-chord laterals about 10 ft apart, nested 10/12/16 ft '
            'with 10% waste. Placement and size per BCSI / truss supplier')
        self._add_nested_brace_boards(
            report, 'bottom-chord lateral brace',
            [hardware_run_length_in(r) for r in spec.get('laterals') or []],
            waste, lat_note)
        diag_note = (
            'Diagonal braces in the bottom-chord plane, one per bay between '
            'laterals, nested 10/12/16 ft with 10% waste. Per BCSI / supplier')
        self._add_nested_brace_boards(
            report, 'diagonal truss brace',
            [hardware_run_length_in(r) for r in spec.get('diagonals') or []],
            waste, diag_note)
        if not hip:
            gable_note = (
                'Gable brace, end-truss peak to first interior bottom chord '
                'at mid-span, nested 10/12/16 ft with 10% waste. Per BCSI / supplier')
            self._add_nested_brace_boards(
                report, 'gable brace',
                [hardware_run_length_in(r) for r in spec.get('gable_braces') or []],
                waste, gable_note)

    def _add_stick_roof_accessories(self, report: MaterialReport,
                                    sched: LumberSchedule, span_ft: float,
                                    eave_ft: float, slope_len_ft: float,
                                    rafter_count: int, settings: EstimatorSettings,
                                    hip: bool) -> None:
        """Fascia, subfascia, barge rafters, lookouts, one hurricane tie each."""
        ov_ft = float(settings.rafter_overhang_ft or 0.0)
        eave_run = eave_ft + 2.0 * ov_ft
        rake_run = slope_len_ft
        sub_runs = [eave_run, eave_run]
        if hip:
            sub_runs.extend([span_ft + 2.0 * ov_ft, span_ft + 2.0 * ov_ft])
        else:
            sub_runs.extend([rake_run] * 4)
        cover = 'eaves + rakes' if not hip else 'all eaves (hip)'

        def _add_nested_runs(runs, desc, note):
            net = {}
            for run in runs:
                for stock, count in sched.fill_run_best(run).items():  # B3 GC 12:00
                    net[stock] = net.get(stock, 0) + count
            for stock, count in sorted(net.items()):
                report.add(self.CAT_ROOF, f'{desc} × {stock}\'',
                           count, 'pcs', note)

        _add_nested_runs(sub_runs, '2x6 subfascia (gutter board)',
                         f'{sum(sub_runs):.0f} lf {cover}; subfascia / gutter board')
        _add_nested_runs(sub_runs, '1x6 fascia',
                         f'{sum(sub_runs):.0f} lf fascia over the subfascia')
        if not hip:
            barges = [slope_len_ft] * 4
            _add_nested_runs(barges, '2x6 barge rafter',
                             'Two barge rafters on each gable rake')
            looks = ceil_qty(slope_len_ft / 2.0 - 1e-9) * 4
            from takeoff_rules import nest_short_pieces
            look_cut = max(6.0, ov_ft + 3.0)
            for look_len, cnt in sorted(nest_short_pieces([look_cut] * looks, sched._stock).items()):
                report.add(self.CAT_ROOF, f'2x4 lookout × {look_len}\'',
                           cnt, 'pcs', f'Both gable overhangs @ 24" o.c.: {looks} lookouts '
                           f'× {look_cut:g} ft nested into stock')
        report.add(self.CAT_ROOF, 'Hurricane tie (Simpson H2.5A)',
                   rafter_count, 'each', '1 per rafter')
        if rafter_count:
            report.add(self.CAT_ROOF, 'Teco / connector nails 1-1/2" (per lb)',
                       max(1, ceil_qty(rafter_count * 8 / 100)), 'lbs',
                       '~8 nails per connector')

    @staticmethod
    def _ceiling_joist_jobs(rooms, span_ft: float, eave_ft: float,
                            along_y: bool | None = None,
                            short_way: bool = False) -> list:
        """(span_ft, eave_ft, room) per ceiling-joist job: every room that is
        not open or cathedral. Default: joists parallel to the rafters
        (ridge_along_y, B4-9). Piece mode (short_way): each room spans its
        short side so a wing is 30 ft, not 50 (GC-check-INTEG-27c34f1 #2).
        The room copy may carry _joist_along_y. No rooms: one job over the
        plan box. The 3D view draws these same jobs."""
        jobs = []
        room_list = [r for r in (rooms or [])
                     if isinstance(r, dict) and r.get('type', 'room') == 'room']
        if not room_list:
            if short_way and span_ft and eave_ft and eave_ft < span_ft:
                span_ft, eave_ft = eave_ft, span_ft
            return [(span_ft, eave_ft, None)]
        xs = [float(r.get('x', 0) or 0) for r in room_list]
        xs += [float(r.get('x', 0) or 0) + float(r.get('w', 0) or 0) for r in room_list]
        ys = [float(r.get('y', 0) or 0) for r in room_list]
        ys += [float(r.get('y', 0) or 0) + float(r.get('h', 0) or 0) for r in room_list]
        if along_y is None:
            along_y = MaterialEstimator.ridge_along_y(
                max(xs) - min(xs), max(ys) - min(ys))
        for r in room_list:
            if _room_is_open_ceiling(r):
                continue
            if room_ceiling_type(r) == 'cathedral':
                continue
            w_ft = float(r.get('w', 0) or 0) / 12.0
            h_ft = float(r.get('h', 0) or 0) / 12.0
            if short_way:
                along_r = w_ft <= h_ft
                # OWNER7 (GC-check-MERGE-ALLACC 2.3): under a single gable run
                # the joists across the ridge (like the rafters) unless the
                # room is much longer that way; then the short way to the
                # nearest bearing walls. Keeps a room off an open line.
                if along_y is not None:
                    cross_ft = w_ft if along_y else h_ft
                    if 0 < cross_ft <= 1.5 * min(w_ft, h_ft) + 1e-9:
                        along_r = bool(along_y)
                r_span, r_eave = (w_ft, h_ft) if along_r else (h_ft, w_ft)
            else:
                along_r = along_y
                r_span, r_eave = (w_ft, h_ft) if along_y else (h_ft, w_ft)
            if r_span <= 0 or r_eave <= 0:
                continue
            rec = dict(r)
            rec['_joist_along_y'] = along_r
            jobs.append((r_span, r_eave, rec))
        return jobs

    def _add_stick_ceiling_and_ties(self, report: MaterialReport,
                                    sched: LumberSchedule, span_ft: float,
                                    eave_ft: float, settings: EstimatorSettings,
                                    cathedral: bool,
                                    rooms=None, scene_items=None,
                                    along_y: bool | None = None,
                                    short_way: bool = False,
                                    ridge_axis: str | None = None,
                                    plate_in: float | None = None,
                                    label: str = '') -> None:
        """2x6 ceiling joists. They are the R802.3.1 rafter ties only when they run
        across the ridge; parallel to the ridge they are not ties and the LVL
        ridge carries the roof (R802.3 / R802.5.2.2). One board when the span
        fits one stock board, two lapped boards otherwise.

        Joists are listed only for non-cathedral rooms (global cathedral
        still suppresses all of them). Each line is two stock boards
        lapped over center (2024 IRC R802.5.2.1, 3 in past mid-span).
        """
        if cathedral:
            return
        r_sp = float(settings.rafter_spacing or 16)
        jobs = self._ceiling_joist_jobs(rooms, span_ft, eave_ft, along_y,
                                           short_way=short_way)
        if not jobs:
            return
        lapped_entries = []        # (room, line) of every lapped joist line
        end_lines = []             # joist lines for the end-bearing check
        job_stock = getattr(sched, '_stock', None)  # B3 GC 11:32: job stock
        for j_span, j_eave, room in jobs:
            n = _tr_station_count(j_eave * 12, r_sp)  # B3: ceil(L/s)+1, 2024 IRC R802.5
            if isinstance(room, dict) and n > 0:
                end_lines.append({
                    'box': tuple(float(v) for v in self._box(room)),
                    'along_y': bool(room.get('_joist_along_y',
                                             True if along_y is None else along_y)),
                    'offsets': truss_stations_in(j_eave * 12.0, r_sp)})
            one = ceiling_joist_single_stock_ft(j_span, job_stock)
            stock = ceiling_joist_stock_ft(j_span, job_stock)
            half = float(j_span or 0.0) / 2.0
            need = half + CEILING_JOIST_LAP_PAST_CENTER_FT
            # Joists that run across the rafters tie them (R802.3.1). Joists
            # parallel to the ridge do not: the ridge must carry the roof.
            parallel = False
            if ridge_axis in ('x', 'y') and isinstance(room, dict):
                j_axis = 'x' if room.get('_joist_along_y') else 'y'
                parallel = j_axis == ridge_axis
            if parallel:
                tie_txt = (
                    f'They run parallel to the ridge, so they are not rafter '
                    f'ties. The LVL ridge carries the roof (structural ridge '
                    f'per {IRC_EDITION} {CEILING_JOIST_RIDGE_CITE}; size by LVL '
                    f'supplier or licensed PE). ')
            else:
                tie_txt = (
                    f'They are the rafter ties ({_T.cite("rafter_ties")}) when '
                    f'nailed to the rafters at the plate. ')
            span_txt = (
                f'Ceiling-joist span {_T.CEILING_JOIST_TABLES} are not in this '
                f'app; ')
            if one is not None:
                # The span fits one stock board: wall to wall, no lap, no
                # center bearing needed (owner rule 5:05 PM).
                note = (
                    f'{n} ceiling joists at {r_sp:g}" o.c. spanning {j_span:.1f} '
                    f'ft; one {one}\' board each, wall to wall, so there is no '
                    f'lap and no center bearing is needed. ' + tie_txt + span_txt
                    + 'size is a supplier/PE check (no span value was invented)')
                if n > 0:
                    report.add(self.CAT_ROOF, f'2x6 ceiling joist × {one}\'',
                               n, 'pcs', note)
                continue
            note = (
                f'{n} ceiling joists at {r_sp:g}" o.c. spanning {j_span:.1f} ft; '
                f'each line is two boards lapped over the center bearing '
                f'({_T.cite("ceiling_joist_lap")}, 3 in past mid-span). ' + tie_txt + span_txt
                + 'size and splice/lap are a supplier/PE check (no span value '
                'was invented)')
            if stock is None:
                note += (
                    f' Half-span plus lap is {need:.2f} ft, past '
                    f'{max(getattr(sched, '_stock', None) or [CEILING_JOIST_MAX_STOCK_FT]):g} ft stock; length is a '
                    f'supplier/PE check (no size was invented).')
                msg = (
                    f'Ceiling joists spanning {j_span:.1f} ft: half-span plus '
                    f'lap is {need:.2f} ft, past {max(getattr(sched, '_stock', None) or [CEILING_JOIST_MAX_STOCK_FT]):g} ft '
                    f'stock. Length by supplier or PE (no size was invented).')
                if msg not in report.warnings:
                    report.warnings.append(msg)
                if n > 0:
                    report.add(self.CAT_ROOF, '2x6 ceiling joist',
                               2 * n, 'pcs', note)
                    lapped_entries.append((room, report.lines[-1]))
            elif n > 0:
                report.add(self.CAT_ROOF, f'2x6 ceiling joist × {stock}\'',
                           2 * n, 'pcs', note)
                lapped_entries.append((room, report.lines[-1]))
        if end_lines:
            chk = self.joist_end_support(end_lines, scene_items, plate_in, settings)
            if chk.get('all_bad'):
                carried = self._ceiling_beam_lines(
                    report, [b[:4] for b in chk['all_bad']], scene_items,
                    settings, label)
                if carried:
                    left = {b[4] for b in chk['all_bad']
                            if (round(b[0], 2), round(b[1], 2)) not in carried}
                    chk['bad_lines'] = len(left)
            if chk['bad_lines']:
                where = (f' on roof piece "{label}"' if label else '')
                n_bad, n_all = chk['bad_lines'], chk['lines']
                msg = (f'{n_bad} of {n_all} ceiling joists{where} '
                       f'have an end with no drawn wall or beam under it. Draw '
                       f'the wall, or have a PE check the support.')
                if msg not in report.warnings:
                    report.warnings.append(msg)
        if not lapped_entries:
            return
        # Only lapped lines need a bearing under the lap, and the note and the
        # warning list come from the same test, line by line.
        legacy_ok = None
        if not short_way:
            bear_rooms = [r for r, _l in lapped_entries if r is not None] or rooms
            legacy_ok = ceiling_joists_have_center_bearing(
                bear_rooms, scene_items, settings, span_is_x=True,
                drawn_only=False)
        msg = CEILING_JOIST_CENTER_BEARING_NOTE
        lap = CEILING_JOIST_LAP_NEEDS_BEARING
        extra = 'No drawn bearing wall or beam for the mid-span lap. ' + lap
        for room, ln in lapped_entries:
            if legacy_ok is not None:
                ok = legacy_ok
            elif room is not None and '_joist_along_y' in room:
                ok = ceiling_joists_have_center_bearing(
                    [room], scene_items, settings,
                    span_is_x=bool(room.get('_joist_along_y')), drawn_only=True)
            else:
                ok = ceiling_joists_have_center_bearing(
                    rooms, scene_items, settings, span_is_x=True, drawn_only=True)
            if ok:
                continue
            if msg not in report.warnings:
                report.warnings.append(msg)
            if lap not in report.warnings:
                report.warnings.append(lap)
            note = ln.notes or ''
            if msg not in note:
                note = ((note + ' ') if note else '') + msg
            if 'No drawn bearing wall or beam' not in note:
                note = ((note + ' ') if note else '') + extra
            ln.notes = note

    JOIST_END_TOL_IN = 8.0

    def _joist_support_members(self, items, plate_in, wall_h, bearing_only=True):
        """(wall segments, joist-fill beam boxes) that can carry a ceiling
        joist whose plate is plate_in: drawn walls (bearing is not False)
        whose top is within 12 in of that plate, and joist-fill beams."""
        segs = []
        for w in items:
            if w.get('type') != 'wall' or w.get('bearing') is False:
                continue
            try:
                x1, y1 = float(w.get('x1')), float(w.get('y1'))
                x2, y2 = float(w.get('x2')), float(w.get('y2'))
            except (TypeError, ValueError):
                continue
            if plate_in is not None and (
                    w.get('height_in') not in (None, '')
                    or w.get('elev_in') not in (None, '')
                    or w.get('_story') not in (None, '')):
                try:
                    base = float(w.get('elev_in') or 0)
                except (TypeError, ValueError):
                    base = 0.0
                try:
                    hh = float(w.get('height_in')) if w.get('height_in') \
                        not in (None, '') else wall_h
                except (TypeError, ValueError):
                    hh = wall_h
                if abs(base + hh - float(plate_in)) > 12.0:
                    continue          # a wall on another level, not under this plate
            segs.append((x1, y1, x2, y2))
        beams = []
        for jf in items:
            if jf.get('type') == 'joist_fill' and str(jf.get('beam_size') or '').strip():
                try:
                    bx = float(jf.get('x', 0)); by = float(jf.get('y', 0))
                    beams.append((bx, by, bx + float(jf.get('w', 0)),
                                  by + float(jf.get('h', 0))))
                except (TypeError, ValueError):
                    pass
        return segs, beams

    def joist_end_support(self, lines, scene_items, plate_in=None,
                          settings=None) -> dict:
        '''Shared check (owner 5:05 PM): every ceiling joist end must sit on a
        plate or beam. lines are {box, along_y, offsets[, plate_in]} as the
        takeoff lists them and the 3D view draws them. An end bears when a
        drawn wall (bearing is not False) on that level passes within 8 in of
        it, or a joist-fill beam covers it. With no wall drawn at all the
        takeoff frames the walls from the rooms, so every end bears. Returns
        {'lines', 'bad_lines', 'bad_ends', 'checked', 'bad'}; bad is
        [(x, y)] of the first few unsupported ends.'''
        items = [d for d in (scene_items or []) if isinstance(d, dict)]
        out = {'lines': 0, 'bad_lines': 0, 'bad_ends': 0, 'checked': False,
               'bad': [], 'all_bad': []}
        if not any(d.get('type') == 'wall' for d in items):
            out['lines'] = sum(len(l.get('offsets') or ()) for l in (lines or ()))
            return out
        out['checked'] = True
        tol = self.JOIST_END_TOL_IN
        wall_h = float(getattr(settings, 'ceiling_ht_ft', 8) or 8) * 12.0
        cache = {}

        def members(pl):
            if pl not in cache:
                cache[pl] = self._joist_support_members(items, pl, wall_h)
            return cache[pl]

        def bears(px, py, segs, beams):
            for x1, y1, x2, y2 in segs:
                dx, dy = x2 - x1, y2 - y1
                L2 = dx * dx + dy * dy
                t = 0.0 if L2 <= 1e-9 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
                if math.hypot(px - (x1 + t * dx), py - (y1 + t * dy)) <= tol:
                    return True
            for bx0, by0, bx1, by1 in beams:
                if bx0 - tol <= px <= bx1 + tol and by0 - tol <= py <= by1 + tol:
                    return True
            return False

        for ln in lines or ():
            x0, y0, x1, y1 = ln['box']
            pl = ln.get('plate_in', plate_in)
            segs, beams = members(None if pl is None else round(float(pl), 3))
            for off in ln.get('offsets') or ():
                out['lines'] += 1
                if ln['along_y']:
                    y = min(y1 - 0.75, max(y0 + 0.75, y0 + off))
                    ends = ((x0, y), (x1, y))
                else:
                    x = min(x1 - 0.75, max(x0 + 0.75, x0 + off))
                    ends = ((x, y0), (x, y1))
                bad = [e for e in ends if not bears(e[0], e[1], segs, beams)]
                if bad:
                    out['all_bad'].extend((e[0], e[1], bool(ln['along_y']),
                                           (x0, y0, x1, y1), out['lines'])
                                          for e in bad)
                    out['bad_lines'] += 1
                    out['bad_ends'] += len(bad)
                    if len(out['bad']) < 6:
                        out['bad'].extend(bad)
        return out

    def _ceiling_joists_parallel(self, rooms, span_ft, eave_ft, along_y,
                                 ridge_axis, short_way=True) -> bool:
        '''True when a listed ceiling joist runs parallel to the ridge (so it
        is not a rafter tie and the ridge has to carry the roof).'''
        if ridge_axis not in ('x', 'y'):
            return False
        for _js, _je, r in self._ceiling_joist_jobs(
                rooms, span_ft, eave_ft, along_y, short_way=short_way):
            if r is None:
                continue
            if ('x' if r.get('_joist_along_y') else 'y') == ridge_axis:
                return True
        return False


    def _add_stick_collar_ties(self, report: MaterialReport,
                               sched: LumberSchedule, span_ft: float,
                               eave_ft: float, settings: EstimatorSettings,
                               *, ridge_is_beam: bool = False) -> None:
        """2x4 collar ties in the upper third of the rise (IRC R802.4.6).

        Listed only for stick-built gable roofs with a ridge board (not an
        engineered ridge beam). Spacing is a multiple of the rafter spacing
        and never more than 48 in. o.c. Count skips the two gable-end rafters.
        """
        # GC-A07: an LVL picked because the plumb cut is deep is still a
        # ridge board; ties stay unless cathedral or a PE structural ridge.
        from takeoff_rules import collar_ties_required
        if ridge_is_beam and not collar_ties_required(
                bool(getattr(settings, 'cathedral_ceiling', False)),
                bool(getattr(settings, 'structural_ridge_pe', False))):
            return
        r_sp = float(getattr(settings, 'rafter_spacing', 0) or 24.0)
        _n_unused, oc = collar_tie_count_and_oc(eave_ft, r_sp)
        if span_ft < 4 or eave_ft <= 0:
            return
        # GC-check-OWNER5 #3: one at each oc station along the ridge,
        # ends included (48/4 + 1 = 13), + waste, rounded to the nearest
        # piece. They stay with an LVL ridge unless cathedral or a PE
        # structural ridge (collar_ties_required above).
        n = _tr_station_count(float(eave_ft) * 12.0, oc)
        if n <= 0:
            return
        waste = float(getattr(settings, 'waste_pct', 10) or 0)
        buy = int(n * (1 + waste / 100.0) + 0.5)
        length_ft = float(span_ft) / 3.0
        stock = sched.round_up(max(4.0, length_ft))
        report.add(self.CAT_ROOF, f'2x4 collar tie × {stock}\'',
                   buy, 'pcs',
                   f'{n} collar ties at {oc:g}" o.c. along {eave_ft:.1f} ft in the upper '
                   f'third of the rafter rise (IRC R802.4.6; 48 in. o.c. maximum), '
                   f'+{waste:.0f}% waste. Each ties a rafter pair (~{length_ft:.1f} ft).')


    def _stick_ridge_and_warnings(self, report: MaterialReport,
                                  sched: LumberSchedule, ridge_ft: float,
                                  run_ft: float, settings: EstimatorSettings,
                                  basis: str, r_sp: float,
                                  rafter_size: str = '2x6',
                                  cathedral: bool | None = None,
                                  hip_lw: tuple[float, float] | None = None,
                                  splice_supports=None, splice_label: str = '',
                                  no_ties: bool = False,
                                  ties_parallel: bool = False) -> str:
        """List the 2x8 ridge or an unsized LVL; emit code/PE warnings.

        Returns the ridge_type schema value. Plumb-cut vs a 2x8 ridge uses
        the listed rafter size (2x6 or 2x8).
        """
        from code_tables import min_rafter
        if cathedral is None:
            cathedral = bool(getattr(settings, 'cathedral_ceiling', False))
        pitch = float(settings.roof_pitch or 4)
        member = rafter_size or '2x6'
        rtype = ridge_type_for_stick(
            pitch, cathedral=(cathedral or no_ties or ties_parallel),
            rafter_size=member)
        plumb = plumb_cut_depth_in(member, pitch)
        if ridge_ft > 0:
            if rtype == RIDGE_TYPE_LVL:
                why = []
                if no_ties and not cathedral:
                    why.append('no ceiling joists or rafter ties under this '
                               'roof piece')
                if ties_parallel and not (no_ties or cathedral):
                    why.append('the ceiling joists run parallel to the ridge, so '
                               'they are not rafter ties (the ridge carries the '
                               'roof, IRC R802.3 / R802.5.2.2)')
                if cathedral:
                    why.append(
                        'cathedral ceiling (no ceiling joists or rafter ties)')
                if ridge_needs_engineered(pitch, cathedral=False, rafter_size=member):
                    why.append(
                        f'{member} plumb cut {plumb:.2f}" is deeper than a 2x8 ridge '
                        f'({RIDGE_2X8_DEPTH_IN:g}", IRC R802.3)')
                if splice_supports is not None:
                    self._add_lvl_spliced(report, ridge_ft, splice_supports,
                                          splice_label, why)
                    n_lvl, lvl_len = 0, 0
                else:
                    n_lvl, lvl_len = lvl_ridge_pieces(ridge_ft)
                splice = (
                    f'{n_lvl} supplier lengths of {lvl_len} ft, spliced only '
                    f'over a post or bearing wall (no splice in a clear span); '
                    if n_lvl > 1 else
                    f'one supplier length of {lvl_len} ft; ')
                note = (
                    f'{ridge_ft:.0f} lf ridge, engineered ridge beam (LVL), '
                    + splice
                    + 'size by LVL supplier or licensed PE. '
                    + '; '.join(why))
                if n_lvl:
                    report.add(self.CAT_ROOF,
                               f'engineered ridge beam (LVL) × {lvl_len}\'',
                               n_lvl, 'pcs', note)
                msg = (
                    'Engineered ridge beam (LVL) required: ' + '; '.join(why)
                    + '. Size by LVL supplier or licensed PE (IRC R802.3).')
                if msg not in report.warnings:
                    report.warnings.append(msg)
            else:
                # Fewest purchased feet of the job's stock; leftover-board
                # fill_run bought 50 lf for a 43 lf ridge.
                if hip_lw is not None:
                    L, W = hip_lw
                    # Pre-75d28a9 wording, e.g. '11.0 lf hip ridge (L 38 - W 27)'.
                    ridge_note = (
                        f'{ridge_ft:.1f} lf hip ridge (L {L:.0f} - W {W:.0f}) '
                        f'(IRC R802.3)')
                else:
                    ridge_note = f'{ridge_ft:.0f} lf ridge (IRC R802.3)'
                for stock, count in sorted(sched.fill_run_best(ridge_ft).items()):
                    report.add(self.CAT_ROOF, f'2x8 ridge board × {stock}\'',
                               count, 'pcs', ridge_note)
        size_req = min_rafter(run_ft, r_sp, getattr(settings, 'lumber_species', 'SP'))
        listed = stick_listed_rafter_size(size_req)
        order = ('2x4', '2x6', '2x8', '2x10', '2x12', '2x12+')
        req_i = order.index(size_req) if size_req in order else -1
        got_i = order.index(listed) if listed in order else -1
        if req_i > got_i:
            label = (f'past {IRC_EDITION} {RAFTER_CITE}' if size_req == '2x12+'
                     else f'{IRC_EDITION} {RAFTER_CITE} requires {size_req}')
            msg = (
                f'{listed} rafter at {r_sp:g}" o.c. for a {run_ft:.1f} ft run '
                + (f'({basis}) ' if basis else '')
                + f'is {label}. Have the rafters checked by a supplier or PE.')
            if msg not in report.warnings:
                report.warnings.append(msg)
        if no_ties and not cathedral:
            msg = (
                'Roof piece with no ceiling joists or rafter ties: engineered '
                'ridge beam (LVL), size by LVL supplier or licensed PE '
                '(IRC R802.3).')
            if msg not in report.warnings:
                report.warnings.append(msg)
        if not cathedral:
            msg = (
                f'Ceiling joist span is a supplier/PE check ({_T.IRC_EDITION} '
                f'{CEILING_JOIST_CITE}; {_T.CEILING_JOIST_TABLES} are not in this '
                f'app; no span value was invented).')
            if msg not in report.warnings:
                report.warnings.append(msg)
        else:
            msg = (
                'Cathedral ridge: no ceiling joists or rafter ties; '
                'engineered ridge beam, size by LVL supplier or licensed PE '
                '(IRC R802.3).')
            if msg not in report.warnings:
                report.warnings.append(msg)
        if plumb > RIDGE_2X8_DEPTH_IN + 1e-9:
            msg = (
                f'Rafter plumb cut {plumb:.2f}" is deeper than a 2x8 ridge '
                f'({RIDGE_2X8_DEPTH_IN:g}"; IRC R802.3). Listed as an '
                f'engineered ridge beam (LVL); size by LVL supplier or licensed PE.')
            if msg not in report.warnings:
                report.warnings.append(msg)
        return rtype

    def _calc_roof(self, report: MaterialReport,
                   sched: LumberSchedule,
                   rooms: list[dict],
                   settings: EstimatorSettings,
                   roofs: list[dict] | None = None,
                   scene_items: list[dict] | None = None,
                   *, ridge: str | None = None,
                   joist_rooms: list[dict] | None = None,
                   hip: bool | None = None):
        """Roof framing over rooms (or over one drawn roof piece).

        Per-piece mode (_frame_roof_mass): rooms is the piece's own box,
        ridge its drawn ridge, joist_rooms the rooms under it (ceiling joists
        and cathedral test), hip the decision for the whole roof.
        """
        if not rooms:
            return
        piece_mode = joist_rooms is not None

        from code_tables import min_rafter, rafter_length
        pitch      = settings.roof_pitch
        ov_ft      = settings.rafter_overhang_ft
        r_sp       = settings.rafter_spacing
        waste      = settings.waste_pct

        # Width (X) is the front wall. Rafters span it. The ridge runs the depth.
        span_ft, eave_ft = self._plan_span(rooms, ridge)
        run_ft       = span_ft / 2.0
        joist_along_y = None
        joist_list = rooms
        if piece_mode:
            joist_along_y = abs(span_ft * 12.0 - self._box(rooms[0])[2]
                                + self._box(rooms[0])[0]) < 1e-6
            joist_list = joist_rooms
        # Overhang is part of the horizontal run, then the whole run is sloped.
        slope_len_ft = rafter_length(run_ft, pitch, ov_ft * 12.0)

        if getattr(settings, 'roof_framing', 'stick') == 'truss':
            self._calc_trusses(report, sched, span_ft, eave_ft, settings)
        else:
            # Size and cut the rafters from the drawn roof's real run when a
            # roof is drawn over these rooms (Wren int-r2: 13.5 ft and 11 ft
            # runs need 2x6, not the size for the plan box).
            r_run, basis = run_ft, ''
            drawn = self._drawn_roof_run(rooms, roofs)
            if piece_mode and ridge is None:
                # No drawn ridge: the piece's own short-side run (the Code
                # Check default of a Y ridge would size it on the long side).
                drawn = (run_ft, f'drawn roof piece, {span_ft:.1f} ft span')
            if drawn:
                r_run, basis = drawn
                slope_len_ft = rafter_length(r_run, pitch, ov_ft * 12.0)
            # Owner (2026-11-29): size up to 2x8 when Table R802.4.1(1)
            # requires it. Do not invent a 2x10 / 2x12 takeoff.
            size = min_rafter(r_run, r_sp, getattr(settings, 'lumber_species', 'SP'))
            member = stick_listed_rafter_size(size)
            over_table = size not in ('2x4', '2x6', '2x8')
            all_items = list(scene_items or []) or list(rooms or []) + list(roofs or [])
            room_cath = any(room_ceiling_type(r) == 'cathedral'
                            and not _room_is_open_ceiling(r)
                            for r in (joist_list or [])
                            if isinstance(r, dict) and r.get('type', 'room') == 'room')
            # Global cathedral still suppresses every joist. Per-room
            # cathedral only skips those rooms; LVL still fires if any
            # room under the ridge is cathedral.
            global_cath = bool(getattr(settings, 'cathedral_ceiling', False))
            cathedral = bool(global_cath or room_cath)
            joist_cathedral = global_cath
            is_hip = (hip if hip is not None
                      else self._stick_roof_is_hip(settings, roofs))
            if piece_mode and not joist_list:
                # No room under this piece (porch strip): no ceiling joists.
                joist_cathedral = True
            if is_hip:
                # Hip roof: hip rafters, jacks, commons on the ridge
                # section only, and a ridge board only L - W long.
                # The hip's W x L is the drawn roof piece's own outline when
                # one is drawn (CQ r5: 27x38, not the 28x40 walls).
                h_span, h_eave = span_ft, eave_ft
                rf = self._drawn_roof_item(rooms, roofs)
                if rf is not None:
                    bx0, by0, bx1, by1 = self._box(rf)
                    if bx1 - bx0 > 12 and by1 - by0 > 12:
                        h_span, h_eave = (bx1 - bx0) / 12.0, (by1 - by0) / 12.0
                n_rafters = self._calc_hip_rafters(
                    report, sched, h_span, h_eave, r_run,
                    basis, member, size, settings)
                W, L = min(h_span, h_eave), max(h_span, h_eave)
                ridge_ft = max(0.0, L - W)
                self._stick_ridge_and_warnings(
                    report, sched, ridge_ft, r_run, settings, basis, r_sp,
                    rafter_size=member, cathedral=cathedral, hip_lw=(L, W))
                self._add_stick_ceiling_and_ties(
                    report, sched, W, L, settings, joist_cathedral,
                    rooms=joist_list, scene_items=all_items,
                    along_y=joist_along_y)
                self._add_stick_roof_accessories(
                    report, sched, W, L, slope_len_ft, n_rafters, settings,
                    hip=True)
            else:
                rafter_stock = sched.round_up(slope_len_ft)
                rafter_count = _tr_station_count(eave_ft * 12, r_sp) * 2  # both sides; B3: ceil(L/s)+1, 2024 IRC R802.4
                note = (f'{rafter_count} rafters × {rafter_stock} ft. '
                        f'IRC size for a {r_run:.1f} ft run '
                        + (f'({basis}) ' if basis else '')
                        + f'at {r_sp}" o.c. is {size}; listed as {member}.')
                if over_table:
                    note += ' That run is past the rafter table. Have the rafters checked.'
                report.add(self.CAT_ROOF, f'{member} rafter × {rafter_stock}\'',
                           rafter_count, 'pcs', note)

                ridge_ft = eave_ft + 2 * ov_ft
                rtype = self._stick_ridge_and_warnings(
                    report, sched, ridge_ft, r_run, settings, basis, r_sp,
                    rafter_size=member, cathedral=cathedral)
                # GC B3 A07: the tie spans the drawn roof, not the plan box
                # (kyle2: 41 ft roof -> ~13.7 ft tie, not 116 ft / 3).
                tie_span_ft = span_ft
                if basis:
                    _m = re.search(r'([0-9.]+) ft roof span', basis)
                    if _m:
                        tie_span_ft = float(_m.group(1))
                self._add_stick_collar_ties(
                    report, sched, tie_span_ft, eave_ft, settings,
                    ridge_is_beam=(rtype == RIDGE_TYPE_LVL))
                self._add_stick_ceiling_and_ties(
                    report, sched, span_ft, eave_ft, settings, joist_cathedral,
                    rooms=joist_list, scene_items=all_items,
                    along_y=joist_along_y)
                self._add_stick_roof_accessories(
                    report, sched, span_ft, eave_ft, slope_len_ft,
                    rafter_count, settings, hip=False)

        # Roof sheathing (both systems). Cover the rake overhang too.
        roof_area = slope_len_ft * (eave_ft + 2 * ov_ft) * 2
        sheets = ceil_qty(self._waste(roof_area, waste) / 32)
        report.add(self.CAT_ROOF, '7/16" OSB roof sheathing (4×8 sheet)',
                   sheets, 'sheets',
                   f'{roof_area:.0f} sqft roof area + {waste:.0f}% waste')
        report.add(self.CAT_ROOF, '8d ring-shank roof sheathing nails (per lb)',
                   max(1, ceil_qty(sheets * 60 / 100)), 'lbs',
                   '~60 nails per 4×8 sheet')
        report.add(self.CAT_ROOF, 'Plywood H-clips (panel edge support)',
                   sheets * 2, 'each', '~2 clips per sheet')
        # Underlayment, drip edge, and shingles belong to the Roofing trade.

    def _calc_trusses(self, report: MaterialReport,
                      sched: LumberSchedule,
                      bldg_w_ft: float,
                      bldg_l_ft: float,
                      settings: EstimatorSettings,
                      ridge_at: float | None = None,
                      clip_sides: int | None = None,
                      n_clips: int | None = None):
        """Engineered roof-truss take-off — count, geometry, chord/web board-feet,
        connectors and bracing.  Overhang comes from the eave-overhang setting.
        Piece mode may pass ridge_at so the peak is offset (GC-check-INTEG-27c34f1 #5)."""
        pitch = settings.roof_pitch
        sp_in = getattr(settings, 'truss_spacing_in', 24.0) or 24.0
        ttype = getattr(settings, 'truss_type', 'fink')
        oh_ft = getattr(settings, 'rafter_overhang_ft', 1.5)      # eave overhang → truss tail
        span  = bldg_w_ft
        chord = getattr(settings, 'truss_chord', '') or ('2x6' if span > 32 else '2x4')

        # ── Geometry ──────────────────────────────────────────────────────
        t = 0.5
        try:
            if ridge_at is not None:
                t = max(0.08, min(0.92, float(ridge_at)))
        except (TypeError, ValueError):
            t = 0.5
        # The same gable geometry the stick takeoff and the 3D view use: both
        # faces hold the drawn pitch, the short side's eave sits higher.
        geo = gable_roof_geometry(span, t, pitch, oh_ft, oh_ft)
        run1, run2 = geo['run1'], geo['run2']
        offset = geo['offset']
        rise_ft    = geo['rise']                                   # peak rise above heel
        chord_dep  = 5.5 if chord.endswith('x6') else 3.5          # actual chord depth (in)
        heel_in    = chord_dep / math.cos(math.atan(pitch / 12))   # plumb-cut heel height
        overall_ft = rise_ft + heel_in / 12                        # peak → bottom chord
        tc_len_ft  = geo['len1']
        tc_len_ft2 = geo['len2']
        bc_len_ft  = span                                          # bottom chord
        oh_in      = int(round(oh_ft * 12))

        def _fi(ft):
            f = int(ft); i = int(round((ft - f) * 12))
            if i >= 12:
                f += 1; i -= 12
            return f"{f}'{i}\""

        if abs(sp_in - 48.0) < 0.1:
            sp_label = '4 ft o.c. (48")'
        elif abs(sp_in - round(sp_in)) < 0.05:
            sp_label = f'{sp_in:.0f}" o.c.'
        else:
            sp_label = f'{sp_in:g}" o.c.'
        total      = _tr_station_count(bldg_l_ft * 12, sp_in)  # B3: ceil(L/s)+1 (GC B4-7)
        gable_ends = 2 if total >= 2 else 0
        common     = max(0, total - gable_ends)

        label = {
            'fink': 'Fink (common W)', 'king_post': 'King Post', 'queen': 'Queen Post',
            'howe': 'Howe', 'double_fink': 'Double Fink (WW)',
            'scissor': 'Scissor (vaulted)', 'attic': 'Attic (room-in-attic)',
            'mono': 'Mono (single-slope)', 'gambrel': 'Gambrel (barn)', 'hip': 'Hip',
        }.get(ttype, str(ttype).replace('_', ' ').title())

        if offset:
            geom = (f'{_fi(overall_ft)} overall ht · {heel_in:.1f}" heel · '
                    f'{oh_in}" overhang · TC {_fi(tc_len_ft)} / {_fi(tc_len_ft2)} '
                    f'(ridge at {t:.2f}, short-side eave raised '
                    f'{abs(geo["eave_rise1"] - geo["eave_rise2"]) * 12:.1f}") '
                    f'· BC {_fi(bc_len_ft)}')
        else:
            geom = (f'{_fi(overall_ft)} overall ht · {heel_in:.1f}" heel · '
                    f'{oh_in}" overhang · TC {_fi(tc_len_ft)} · BC {_fi(bc_len_ft)}')

        site_built = str(getattr(settings, 'truss_source', 'bought')
                         or 'bought').lower().startswith('site')
        # Bought trusses are listed as truss units. Site-built trusses are
        # the chord / web lumber and gussets below, so the units are not
        # listed as well (CQ r5): the unit lines go to a scratch report.
        units = MaterialReport() if site_built else report
        if common:
            units.add(self.CAT_ROOF,
                       f"{int(round(span))}' {label} roof truss ({pitch}/12, {chord} chords)",
                       common, 'each',
                       f'{sp_label} over {bldg_l_ft:.0f} ft — {geom}')
        hip = ttype == 'hip'
        if gable_ends and hip:
            # A hip roof has no gable ends: each end is a hip girder truss
            # that carries a step-down / jack set from the truss plant.
            units.add(self.CAT_ROOF,
                       f"{int(round(span))}' hip girder roof truss ({pitch}/12, multi-ply)",
                       gable_ends, 'each',
                       'One at each hip end; carries the hip jacks. Ply count per the truss design.')
            units.add(self.CAT_ROOF,
                       f"Hip jack / step-down set ({int(round(span))}' span, {pitch}/12)",
                       gable_ends, 'set',
                       'One per hip end: step-down hips, end jacks and corner jacks, '
                       'from the truss plant with the girder')
        elif gable_ends:
            units.add(self.CAT_ROOF,
                       f"{int(round(span))}' gable-end truss ({pitch}/12, {chord} vertical web)",
                       gable_ends, 'each',
                       f'One at each end wall — {oh_in}" rake overhang via lookouts')

        # ── On-site build: chord + web board-feet ─────────────────────────
        bf_per_ft = (2 * (6 if chord.endswith('x6') else 4)) / 12.0   # bd-ft per lineal ft
        web_pct   = {'king_post': 0.20, 'mono': 0.20, 'queen': 0.35, 'fink': 0.45,
                     'howe': 0.50, 'scissor': 0.45, 'hip': 0.45, 'attic': 0.55,
                     'double_fink': 0.65, 'gambrel': 0.60}.get(ttype, 0.45)
        n_web        = common if common else total     # webs on common trusses (gable = studs)
        tc_pair_ft   = tc_len_ft + tc_len_ft2          # both top chords of one truss
        chord_ft_per = tc_pair_ft + bc_len_ft
        tc_ft        = tc_pair_ft * total
        bc_ft        = bc_len_ft * total
        web_ft       = web_pct * chord_ft_per * n_web
        if site_built:
            report.add(self.CAT_ROOF, f'Truss top-chord lumber ({chord}) — board feet',
                       ceil_qty(tc_ft * bf_per_ft), 'bd ft',
                       (f'2 × {_fi(tc_len_ft)} × {total} trusses (incl. {oh_in}" overhang tails)'
                        if not offset else
                        f'{_fi(tc_len_ft)} + {_fi(tc_len_ft2)} × {total} trusses (incl. {oh_in}" overhang tails)'))
            report.add(self.CAT_ROOF, f'Truss bottom-chord lumber ({chord}) — board feet',
                       ceil_qty(bc_ft * bf_per_ft), 'bd ft',
                       f'{_fi(bc_len_ft)} × {total} trusses')
            report.add(self.CAT_ROOF, f'Truss web lumber ({chord}) — board feet',
                       ceil_qty(web_ft * bf_per_ft), 'bd ft',
                       f'{label} web allowance ~{web_pct*100:.0f}% of chord run × {n_web} trusses')

        # Site-built joints: plywood gussets (both faces) + adhesive
        joints_per  = {'king_post': 4, 'mono': 4, 'queen': 6, 'fink': 8, 'howe': 9,
                       'scissor': 8, 'hip': 8, 'attic': 10, 'double_fink': 11,
                       'gambrel': 10}.get(ttype, 8)
        gusset_sqft = joints_per * 2 * 1.5 * n_web      # 2 faces, ~1.5 sqft each
        if site_built:
            report.add(self.CAT_ROOF, '1/2" plywood gusset plates (site-built trusses)',
                       ceil_qty(self._waste(gusset_sqft, 10) / 32), 'sheets',
                       f'~{joints_per} joints × 2 faces per truss')
            report.add(self.CAT_ROOF, 'Construction adhesive for gussets (10 oz tube)',
                       max(1, ceil_qty(n_web * joints_per / 12)), 'tubes',
                       'Glue-and-nail each gusset plate')

        # Truss-to-top-plate connectors (uplift)
        # A piece's truss bears on a wall or beam at each end; a bearing with
        # nothing drawn under it gets no clip (same rule as the stick ties,
        # GC-check-INTEG-28a4434 D). None = both ends bear.
        sides_n = 2 if clip_sides is None else max(0, min(2, int(clip_sides)))
        ties = total * sides_n if n_clips is None else max(0, int(n_clips))
        report._truss_bearings = getattr(report, '_truss_bearings', 0) + total * 2
        report.add(self.CAT_ROOF, 'Hurricane tie / truss clip (Simpson H2.5A)',
                   ties, 'each',
                   '2 per truss (one at each bearing)' if ties == total * 2 else
                   f'1 per truss at each bearing that sits on a wall or beam '
                   f'({ties} of {total * 2}; none at an unsupported bearing)')
        report.add(self.CAT_ROOF, 'Teco / connector nails 1-1/2" (per lb)',
                   max(1, ceil_qty(ties * 8 / 100)), 'lbs', '~8 nails per connector')

        # Permanent truss bracing from the plan-inch hardware schema:
        # bottom-chord laterals about 10 ft apart, diagonals, gable brace.
        # Nested into 10/12/16 ft stock with 10% waste. Hip roofs have no
        # gable brace (no gable).
        self._add_truss_bracing(
            report, bldg_w_ft, bldg_l_ft, settings, total, hip,
            waste=float(getattr(settings, 'waste_pct', 10.0) or 10.0))

        # Gable-end outriggers / lookouts for the overhang, both ends.
        # A hip roof has no gable overhang to carry.
        if not hip:
            # GC P1-S7: at 24" along each rake (half span + overhang on the
            # slope), 4 rakes; each runs from the fascia back to the first
            # truss past the gable (overhang + truss spacing + 6").
            rake_ft = (bldg_w_ft / 2.0 + oh_ft) * math.sqrt(1 + (pitch / 12.0) ** 2)
            looks = ceil_qty(rake_ft / 2.0 - 1e-9) * 4
            cut_ft = (oh_ft * 12.0 + sp_in + 6.0) / 12.0
            from takeoff_rules import nest_short_pieces
            for look_len, cnt in sorted(nest_short_pieces([cut_ft] * looks, sched._stock).items()):
                report.add(self.CAT_ROOF, f'2x4 gable outrigger / lookout × {look_len}\'',
                           cnt, 'pcs', f'Both gable overhangs @ 24" along the rakes: {looks} '
                           f'outriggers × {cut_ft * 12:.0f}" nested into stock')

    # ── Phase 1.11 — Finish & Paint ───────────────────────────────────────────

    def _calc_finish(self, report: MaterialReport,
                     rooms: list[dict],
                     walls: list[dict],
                     settings: EstimatorSettings):
        ht = settings.ceiling_ht_ft
        _ext, _interior, ext_lf, int_lf = self._split_walls(walls)
        ext_area = ext_lf * ht
        # Interior paint: the inside of the shell, and both faces of a partition.
        int_area = (ext_lf + 2.0 * int_lf) * ht
        floor_area = self._floor_area(rooms)
        is_deck    = (settings.building_type == 'deck'
                      or str(settings.surface_mode).startswith('rails'))

        if is_deck:
            if floor_area > 0:
                report.add(self.CAT_FIN, 'Deck stain / sealer (1 gal)',
                           ceil_qty(floor_area / 200), 'gal',
                           '200 sqft/gal coverage')
            return

        if ext_area > 0:
            report.add(self.CAT_FIN, 'Exterior paint / stain (1 gal)',
                       ceil_qty(ext_area / 350 * 2), 'gal',
                       '2 coats, 350 sqft/gal coverage, exterior walls only')
            report.add(self.CAT_FIN, 'Exterior primer (1 gal)',
                       ceil_qty(ext_area / 400), 'gal')
        if int_area > 0:
            report.add(self.CAT_FIN, 'Interior wall paint (1 gal)',
                       max(1, ceil_qty(int_area / 350 * 2)), 'gal',
                       f'2 coats, {int_area:.0f} sqft. Partitions are painted both sides.')
        if floor_area > 0:
            report.add(self.CAT_FIN, 'Ceiling paint (1 gal)',
                       max(1, ceil_qty(floor_area / 400 * 2)), 'gal',
                       f'2 coats, {floor_area:.0f} sqft ceiling')
        if ext_lf:
            report.add(self.CAT_FIN, 'Exterior caulk (10 oz tube)',
                       ceil_qty(ext_lf / 25), 'each',
                       '1 per 25 lf of seams')

    # ── Phase 1.12 — Electrical rough-in stub ────────────────────────────────

    def _calc_electrical_stub(self, report: MaterialReport,
                              rooms: list[dict],
                              walls: list[dict],
                              doors: list[dict],
                              settings: EstimatorSettings):

        _ext, _interior, ext_lf, int_lf = self._split_walls(walls)
        # Receptacles follow the wall line. A partition has a habitable side
        # on each face, so it is counted twice. This is a rough-in estimate.
        total_wall_lf = ext_lf + 2.0 * int_lf

        def add(desc, qty, unit, notes=''):
            report.add(self.CAT_ELEC, f'Allowance — {desc}', qty, unit, notes)

        outlets = ceil_qty(total_wall_lf / 12) if total_wall_lf else 0
        add('Outlet box (single gang)',
            outlets, 'each',
            '1 per 12 lf of wall space (NEC 210.52 spacing, estimate)')

        switches = len(doors)
        add('Switch box (single gang)',
            max(switches, 1), 'each', '1 per door opening')

        total_boxes = outlets + switches
        romex_lf = ceil_qty(settings.ceiling_ht_ft * total_boxes * 1.25)
        sqft = self._floor_area(rooms)
        baths = sum(1 for r in rooms
                    if self._has_word(r.get('label', ''), self._BATH_WORDS))
        house = settings.building_type == 'building' and sqft > 0
        c15 = max(ceil_qty(total_boxes / 10),
                  ceil_qty(sqft * 3 / 1440) if sqft else 0, 1)
        # NEC 210.11(C): 2 kitchen small-appliance, 1 laundry, 1 per bath.
        c20 = (3 + max(1, baths)) if house else 0
        # Range, dryer, water heater, heat pump + air handler.
        c240 = 5 if house else 0
        add('14/2 NM-B wire (250 ft roll)',
            ceil_qty(romex_lf / 250), 'rolls',
            f'{romex_lf} lf: 15A lighting and receptacle circuits')
        if c20:
            add('12/2 NM-B wire (250 ft roll)',
                ceil_qty(c20 * 50 / 250), 'rolls',
                f'{c20 * 50} lf: {c20} 20A circuits × 50 lf (NEC 210.11(C))')

        add('Electrical panel circuits (est.)',
            c15 + c20 + c240, 'each',
            f'{c15} × 15A (3 VA/sqft, NEC 220.12, or 10 boxes each)'
            + (f' + {c20} × 20A kitchen/laundry/bath + {c240} × 240V '
               '(range, dryer, water heater, heat pump, air handler)' if house else ''))

    # ── Phase 1.13 — Drywall & Finishing ─────────────────────────────────────

    # Drywall sheet lengths (ft) the takeoff figures, all 4 ft wide (owner).
    _DW_SHEET_FT = (8, 10, 12)
    _DW_LABELS = {0.375: '3/8"', 0.5: '1/2"', 0.625: '5/8"', 0.75: '3/4"'}

    @classmethod
    def _dw_label(cls, thickness_in: float) -> str:
        return cls._DW_LABELS.get(round(float(thickness_in), 3),
                                  f'{float(thickness_in):g}"')

    @staticmethod
    def _dw_override(settings: EstimatorSettings, key: str) -> float:
        """The drywall thickness the user set (inches), else 0."""
        try:
            v = float(getattr(settings, key, 0) or 0)
        except (TypeError, ValueError):
            return 0.0
        return v if v > 0 else 0.0

    @classmethod
    def _dw_sheets(cls, area_sqft: float) -> tuple[int, int]:
        """(sheet length ft, sheets) buying the least board for the area;
        a tie keeps the shortest (4x8)."""
        if area_sqft <= 0:
            return cls._DW_SHEET_FT[0], 0
        best = None
        for ft in cls._DW_SHEET_FT:
            n = ceil_qty(area_sqft / (4.0 * ft) - 1e-9)
            bought = n * 4 * ft
            if best is None or bought < best[0]:
                best = (bought, ft, n)
        return best[1], best[2]

    @classmethod
    def _dw_wall_sheets(cls, area_sqft: float, height_in: float):
        """(sheet length ft, sheets, how) for the wall drywall of one height.

        Rule (port1g): a sheet is hung one of two ways. Vertical (floor to
        ceiling, no butt seam) needs a sheet at least as long as the wall is
        high and gives 4 ft of wall per sheet, so a sheet yields 4 x H sqft
        and the rest of its length is waste (a 4x10 on a 9 ft wall wastes 1
        ft). Horizontal (the long edge along the wall, 4 ft courses) needs
        ceil(H / 4) courses, so a sheet yields its area times H over the
        course height (a 9 ft wall is 3 courses = 12 ft, 25% waste). Over
        the 4x8 / 4x10 / 4x12 sheets and both hangs, pick the least board
        bought; a tie keeps the shortest sheet (4x8), and at the same length
        the vertical hang. Sheet lengths are the ones the takeoff already
        figures; there is no 54 in sheet."""
        if area_sqft <= 0:
            return cls._DW_SHEET_FT[0], 0, ''
        h_ft = max(float(height_in), 1.0) / 12.0
        courses = max(1, ceil_qty(h_ft / 4.0 - 1e-9))
        best = None
        for ft in cls._DW_SHEET_FT:
            opts = []
            if ft + 1e-9 >= h_ft - 0.02:
                opts.append(('vertical', 4.0 * h_ft))
            opts.append(('horizontal', 4.0 * ft * h_ft / (4.0 * courses)))
            for way, yield_sf in opts:
                n = ceil_qty(area_sqft / yield_sf - 1e-9)
                key = (n * 4 * ft, ft, 0 if way == 'vertical' else 1)
                if best is None or key < best[0]:
                    best = (key, ft, n, way)
        _key, ft, n, way = best
        hung = ('hung vertically, floor to ceiling' if way == 'vertical'
                else f'hung horizontally in {courses} courses')
        return ft, n, f'{hung} on {h_ft:g} ft walls'

    def _dw_wall_area_by_height(self, walls: list[dict], openings: list[dict],
                                settings: EstimatorSettings, kinds: bool,
                                wall_area: float) -> dict:
        """{wall height in: drywall sqft}, summing to wall_area. Each wall's
        faces count by its own height; an opening comes off its host wall's
        height (else the tallest group). Groups are scaled to wall_area."""
        groups: dict = {}
        ext_ids = {id(w) for w in self._split_walls(walls)[0]}
        faces_of = {'ext': 1, 'ext_unc': 0, 'sep': 2, 'int': 2}
        for w in walls:
            h = round(self._wall_height_in(w, settings), 3)
            faces = (faces_of.get(w.get('_wkind'), 2) if kinds
                     else (1.0 if id(w) in ext_ids else 2.0))
            groups[h] = groups.get(h, 0.0) + (
                self._wall_len_ft(w) * faces * h / 12.0)
        if not groups:
            return {}
        for opening in openings:
            if opening.get('type') == CASED_OPENING_KEYS['type']:
                ow, oh, _t = _cased_wh(opening)
            else:
                default_h = 80 if opening.get('type') == 'door' else 36
                ow, oh = self._opening_wh(opening, default_h=default_h)
            hole = self._ft(ow) * self._ft(oh)
            host = self._opening_host(opening, walls)
            if kinds:
                faces = faces_of.get((host or {}).get('_wkind'), 2) if host else 1
            else:
                faces = 1 if self._opening_is_exterior(opening, list(
                    self._split_walls(walls)[0])) else 2
            h = (round(self._wall_height_in(host, settings), 3) if host
                 else max(groups, key=lambda k: groups[k]))
            if h not in groups:
                h = max(groups, key=lambda k: groups[k])
            groups[h] -= hole * faces
        clamped = {h: max(0.0, a) for h, a in groups.items()}
        total = sum(clamped.values())
        if total <= 1e-9 or wall_area <= 0:
            return {}
        k = wall_area / total
        return {h: a * k for h, a in clamped.items() if a > 0}

    def _dw_ceiling_parts(self, rooms: list[dict],
                          settings: EstimatorSettings) -> list[tuple]:
        """[(thickness_in, sqft, note)] for the ceilings. A ceiling under
        another floor hangs on the floor framing (16" o.c., 24" for a floor
        truss); the top ceiling on the trusses or the rafters/ceiling joists.
        Over 16" o.c. is 5/8", 16" or less 1/2" (owner: 24 -> 5/8, 16 -> 1/2)."""
        override = self._dw_override(settings, 'drywall_ceiling_in')
        groups: dict = {}
        for r in rooms:
            groups.setdefault(self._story_of(r), []).append(r)
        if not groups:
            return []
        top = max(max(groups), 1)
        roof_oc = float((settings.truss_spacing_in
                         if str(settings.roof_framing).lower() == 'truss'
                         else settings.rafter_spacing) or 16)
        floor_oc = 24.0 if self._floor_system_key(settings) == 'floor_truss' else 16.0
        by_t: dict = {}
        for story, grp in groups.items():
            oc = roof_oc if story >= top else floor_oc
            t = override or (0.625 if oc > 16.0 + 1e-9 else 0.5)
            area, note = by_t.get(t, (0.0, ''))
            by_t[t] = (area + self._rect_union(grp)[0],
                       note or (' (set)' if override else
                                f' (framing {oc:g}" o.c.)'))
        return [(t, a, n) for t, (a, n) in sorted(by_t.items())]

    def _calc_drywall(self, report: MaterialReport,
                      rooms: list[dict],
                      walls: list[dict],
                      doors: list[dict],
                      windows: list[dict],
                      settings: EstimatorSettings,
                      cased: list[dict] | tuple = ()):
        ht     = settings.ceiling_ht_ft
        waste  = settings.waste_pct

        ext, _interior, ext_lf, int_lf = self._split_walls(walls)
        kinds = any('_wkind' in w for w in walls)
        if kinds:
            # One face on the heated shell, none on the garage's outside
            # walls, both on a partition and on the house-to-garage wall
            # (1/2" gypsum on the garage side, IRC R302.6).
            faces_of = {'ext': 1, 'ext_unc': 0, 'sep': 2, 'int': 2}
            wall_area = sum(
                self._wall_len_ft(w) * faces_of.get(w.get('_wkind'), 2)
                * self._wall_height_in(w, settings) / 12.0
                for w in walls)
        else:
            # One face on the shell, both faces on a partition.
            ext_ids = {id(w) for w in ext}
            wall_area = sum(
                self._wall_len_ft(w)
                * (1.0 if id(w) in ext_ids else 2.0)
                * self._wall_height_in(w, settings) / 12.0
                for w in walls)
        # Subtract openings so this trade does not double-count empty air.
        # A partition opening cuts two faces. An exterior opening cuts one.
        for opening in list(doors) + list(windows) + list(cased):
            if opening.get('type') == CASED_OPENING_KEYS['type']:
                ow, oh, _t = _cased_wh(opening)     # width_in x height_in
            else:
                default_h = 80 if opening.get('type') == 'door' else 36
                ow, oh = self._opening_wh(opening, default_h=default_h)
            hole = self._ft(ow) * self._ft(oh)
            if kinds:
                near = [w for w in walls if self._opening_is_exterior(opening, [w])]
                faces = (faces_of.get(near[0].get('_wkind'), 2) if near else 1)
            else:
                faces = 1 if self._opening_is_exterior(opening, ext) else 2
            wall_area -= hole * faces
        wall_area = max(0.0, wall_area)
        wall_by_ht = self._dw_wall_area_by_height(
            walls, list(doors) + list(windows) + list(cased), settings,
            kinds, wall_area)

        ceiling_area = self._floor_area(rooms)
        total_area   = wall_area + ceiling_area

        if total_area <= 0:
            return

        # Sheets: 4x8, 4x10 or 4x12, whichever buys the least board for the
        # area (a tie keeps 4x8). Thickness: walls 1/2" unless set; a ceiling
        # by its framing o.c. (owner, Nov 28), unless set (port1f).
        wall_t = self._dw_override(settings, 'drywall_wall_in') or 0.5
        # Wall sheets follow the wall height and the way they hang (port1g):
        # one line per sheet length, the hang named in the note.
        by_len: dict = {}
        for h_in, h_area in sorted(wall_by_ht.items()):
            ft, n, how = self._dw_wall_sheets(self._waste(h_area, waste), h_in)
            if n:
                got = by_len.setdefault(ft, [0, [], 0.0])
                got[0] += n
                got[2] += h_area
                if how not in got[1]:
                    got[1].append(how)
        for wall_ft, (wall_sheets, hows, share) in sorted(by_len.items()):
            # Each line shows its own share of the wall area (port1h).
            report.add(self.CAT_DW,
                       f'{self._dw_label(wall_t)} drywall walls (4x{wall_ft} sheet)',
                       wall_sheets, 'sheets',
                       f'{share:.0f} sqft walls + {waste:.0f}% waste'
                       + (' (set)' if self._dw_override(settings, 'drywall_wall_in')
                          else '') + ' (' + '; '.join(hows) + ')')
        for ceil_t, c_area, c_note in self._dw_ceiling_parts(rooms, settings):
            c_ft, c_sheets = self._dw_sheets(self._waste(c_area, waste))
            if c_sheets:
                report.add(self.CAT_DW,
                           f'{self._dw_label(ceil_t)} drywall ceiling (4x{c_ft} sheet)',
                           c_sheets, 'sheets',
                           f'{c_area:.0f} sqft ceiling area + {waste:.0f}% waste'
                           f'{c_note}')

        # 5/8" Type-X for fire-rated areas (garage ceiling etc.) — 1 sheet note
        # Joint compound: 1 bucket (4.5 gal) per 200 sqft
        jc_buckets = ceil_qty(total_area / 200)
        report.add(self.CAT_DW, 'Joint compound (4.5 gal bucket)',
                   max(1, jc_buckets), 'each',
                   f'{total_area:.0f} sqft total drywall area')

        # Drywall tape: 1 roll (500 ft) per 1000 sqft
        tape_rolls = ceil_qty(total_area / 1000)
        report.add(self.CAT_DW, 'Drywall tape (500 ft roll)',
                   max(1, tape_rolls), 'rolls')

        # Corner bead goes on outside drywall corners only: both sides of a
        # free wall end and the outside of an interior corner. The building's
        # own corners are inside drywall corners (tape, no bead), and so is
        # a wall-T (CQ r7, GC audit item 1). Sold 8 ft; + waste.
        bead_corners = 0
        by_story: dict = {}
        for w in walls:
            by_story.setdefault((self._story_of(w), bool(w.get('_allow'))),
                                []).append(w)
        for key in sorted(by_story):
            j = self._wall_junctions(by_story[key], settings.stud_spacing)
            bead_corners += (2 * j['ends'] + j['int_corners']) * j['copies']
        if bead_corners:
            # Each corner uses the height of the walls that meet there
            # (height_in, else the ceiling). 8 ft stock, stacked.
            raw_bead = 0.0
            bead_hts = []
            for key in sorted(by_story):
                j = self._wall_junctions(by_story[key], settings.stud_spacing)
                c = j['copies']
                for kind, n, arms in j['detail']:
                    if kind == 'end':
                        # Both faces of a free wall end take bead (same as
                        # the bead_corners ×2 rule).
                        h = self._wall_height_in(arms[0], settings) / 12.0
                        raw_bead += 2 * n * c * ceil_qty(h / 8 - 1e-9)
                    elif kind == 'int':
                        h = max(self._wall_height_in(a, settings) / 12.0
                                for a in arms)
                        raw_bead += n * c * ceil_qty(h / 8 - 1e-9)
                    else:
                        continue
                    bead_hts.append(h)
            if not bead_hts:
                raw_bead = bead_corners * ceil_qty(ht / 8 - 1e-9)
                bead_hts = [ht]
            corner_bead = ceil_qty(raw_bead * (1 + waste / 100) - 1e-9)
            uniq = {round(h, 6) for h in bead_hts}
            ht_txt = (f'{next(iter(uniq)):.0f} ft' if len(uniq) == 1
                      else 'per wall height')
            report.add(self.CAT_DW, 'Metal corner bead (8 ft)',
                       corner_bead, 'each',
                       f'{bead_corners} outside drywall corners (free wall ends '
                       f'x2 + interior corners) × {ht_txt} + {waste:.0f}% waste')

        # Drywall screws: 1 lb per 500 sqft (1-5/8" coarse)
        dw_screws_lbs = ceil_qty(total_area / 500)
        report.add(self.CAT_DW, 'Drywall screws 1-5/8" coarse (1 lb box)',
                   max(1, dw_screws_lbs), 'lbs')

        # Interior primer: 1 gal per 400 sqft
        int_primer = ceil_qty(total_area / 400)
        report.add(self.CAT_DW, 'Interior drywall primer (1 gal)',
                   max(1, int_primer), 'gal',
                   f'{total_area:.0f} sqft total surface')

        # Paint belongs to the Finish trade — counted in _calc_finish when that
        # trade is on, not here.

    # ── Phase 1.14 — Insulation ───────────────────────────────────────────────

    def _tall_wall_checks(self, report: MaterialReport, sched: LumberSchedule,
                          walls: list[dict], settings: EstimatorSettings) -> None:
        """GC-A08 / A33: walls over 10 ft.

        A08: list warning past the Table R602.3(5) 10 ft height (2x4 and 2x6
        alike); never auto-sizes (takeoff_rules.tall_stud_warning).
        A33: one intermediate horizontal fireblock row per 10 ft of cavity
        (2024 IRC R302.11), blocks between studs nested into stock."""
        import takeoff_rules as _tr
        if not walls:
            return
        size = str(getattr(settings, 'stud_size', '2x4') or '2x4')
        sp = float(getattr(settings, 'stud_spacing', 16) or 16)
        tallest = 0.0
        warn_size = size
        # F-2 (R302.11.1): fireblocks are the same nominal width as the studs
        # (2x6 in a 2x6 wall), grouped so mixed walls stay on their own lines.
        by_size: dict[str, dict] = {}
        for w in walls:
            h_ft = self._wall_full_height_in(w, settings) / 12.0
            sz = (self._wall_stud_override(w, settings, by_type=True) or size)
            if h_ft > tallest + 1e-9:
                tallest = h_ft
                warn_size = sz
            elif abs(h_ft - tallest) <= 1e-9:
                tallest = max(tallest, h_ft)
            rows = _tr.fireblock_rows(h_ft)
            if rows <= 0:
                continue
            L = self._wall_len_ft(w)
            rec = by_size.setdefault(sz, {'pieces': [], 'lf': 0.0})
            rec['lf'] += L * rows
            bays = max(1, ceil_qty(L * 12.0 / sp - 1e-9))
            rec['pieces'].extend([max(sp - 1.5, 1.0) / 12.0] * (bays * rows))
        spans = None
        try:
            from code_checks_irc import _roof_spans_past_24_ft
            spans = _roof_spans_past_24_ft(list(getattr(self, '_run_items', None) or []),
                                           settings)
        except Exception:
            spans = None
        msg = _tr.tall_stud_warning(warn_size, tallest, spans)
        if msg and msg not in report.warnings:
            report.warnings.append(msg)
        for sz, rec in sorted(by_size.items()):
            pieces, lf = rec['pieces'], rec['lf']
            for stock, cnt in sorted(_tr.nest_cut_pieces(pieces, sched._stock,
                                                          settings.waste_pct).items()):
                report.add(self.CAT_WALL, f"{sz} fireblocking (mid-height row) × {stock}'",
                           cnt, 'pcs',
                           f'{lf:.0f} lf of horizontal fireblock rows in stud cavities over '
                           f'10 ft, {len(pieces)} blocks of {sz} stock nested into stock '
                           f'+{settings.waste_pct:.0f}% waste ({_tr.ED} R302.11 / R302.11.1)')

    def _calc_insulation(self, report: MaterialReport,
                         rooms: list[dict],
                         walls: list[dict],
                         settings: EstimatorSettings):
        ceiling_area = self._floor_area(rooms)
        r_val        = int(settings.ceiling_insul_r or 30)
        ht           = settings.ceiling_ht_ft
        if any('_wkind' in w for w in walls):
            # The heated envelope: outside walls of heated rooms plus the
            # house-to-garage wall; not the garage's own outside walls.
            ext_walls = [w for w in walls if w.get('_wkind') in self._ENVELOPE_KINDS]
        else:
            ext_walls = self._exterior_walls(walls)
        wall_area    = sum(self._wall_len_ft(w)
                           * self._wall_height_in(w, settings) / 12.0
                           for w in ext_walls)
        _klf, knee_area, _kb = self._knee_eave_summary()
        wall_area += max(0.0, knee_area)
        # GC P0-H7: batts fill the wall net of its doors and windows.
        open_sf = 0.0
        for o in (list(getattr(self, '_scene_doors', None) or [])
                  + list(getattr(self, '_scene_windows', None) or [])):
            if ext_walls and self._opening_host(o, ext_walls, tol=8.0) is not None:
                ow, oh = self._opening_wh(o, default_h=80 if o.get('type') == 'door' else 36)
                open_sf += ow * oh / 144.0
        gross_wall = wall_area
        wall_area = max(0.0, wall_area - open_sf)
        waste        = settings.waste_pct

        if ceiling_area <= 0 and wall_area <= 0:
            return

        import code_tables as _ct
        _prov = getattr(_ct, 'INSUL_PROVISIONAL_NOTE', '')
        _ext_2x6 = bool(ext_walls) and all(
            (self._wall_stud_override(w, settings, by_type=True)
             or str(settings.stud_size or '2x4')) == '2x6' for w in ext_walls)
        if wall_area > 0 and _ext_2x6:
            # OWNER5 (GC-17 P0-H7): a 2x6 wall takes a 2x6 batt.
            _wr = int(_ct.INSUL_WALL_2X6_R)
            report.add(self.CAT_INSUL, f'Batt insulation (R-{_wr}, 2x6 wall)',
                       int(math.ceil(self._waste(wall_area, waste))), 'sqft',
                       f'{gross_wall:.0f} sqft exterior walls'
                       + (f' (includes {knee_area:.0f} sqft of taller wall at the '
                          f'raised short-side eave)' if knee_area else '')
                       + f' - {open_sf:.0f} sqft of '
                       f'openings = {wall_area:.0f} sqft + {waste:.0f}% waste. '
                       f'R-{_wr} batts in a 2x6 cavity (CZ {_ct.INSUL_CLIMATE_ZONE}; {_prov}). '
                       'Bags per the product label.')
        elif wall_area > 0:
            raw = str(getattr(settings, 'wall_insul', 'R-13') or 'R-13').upper()
            batt_r = 'R-15' if '15' in raw else 'R-13'
            per_bag = 34.0 if batt_r == 'R-15' else 40.0
            insul_bags = ceil_qty(self._waste(wall_area, waste) / per_bag)
            report.add(self.CAT_INSUL, f'Batt insulation ({batt_r})',
                       insul_bags, 'bags',
                       f'{wall_area:.0f} sqft exterior walls'
                       + (f' (includes {knee_area:.0f} sqft of taller wall '
                          f'at the raised short-side eave)'
                          if knee_area else '')
                       + f'. {batt_r} batts in a 2x4 cavity'
                       + (' (high-density).' if batt_r == 'R-15' else '.'))

        # GC-A32: R-values vs 2024 IRC Table N1102.1.3 by climate zone, and
        # the interior poly (Class I) only where R702.7 requires Class I/II.
        import takeoff_rules as _tr
        zone = getattr(settings, 'climate_zone', '')
        for _m in _tr.insulation_warnings(zone, settings.ceiling_insul_r,
                                          getattr(settings, 'wall_insul', 'R-13')):
            if _m not in report.warnings:
                report.warnings.append(_m)
        if _tr.interior_poly_allowed(zone):
            vb_area = wall_area + max(0.0, ceiling_area)
            vb_note = ' + '.join(
                t for t in ((f'{wall_area:.0f} sqft walls' if wall_area > 0 else ''),
                            (f'{ceiling_area:.0f} sqft attic floor' if ceiling_area > 0 else ''))
                if t)
            report.add(self.CAT_INSUL, 'Vapor barrier (6-mil poly, 1000 sqft roll)',
                       max(1, ceil_qty(vb_area / 1000)), 'rolls',
                       f'{vb_note} vapor retarder, Class I/II required in climate zone '
                       f'{_tr.normalize_climate_zone(zone)} ({_tr.ED} R702.7; energy '
                       f'chapter provisional)')

        if ceiling_area <= 0:
            return

        def _chart(table):
            if r_val in table:
                return table[r_val]
            return table[min(table, key=lambda k: abs(k - r_val))]

        method = str(getattr(settings, 'attic_insul', 'batt') or 'batt').lower()
        _set_r = r_val
        if r_val < int(_ct.INSUL_CEILING_R):
            r_val = int(_ct.INSUL_CEILING_R)       # OWNER5 (GC-17 P0-H7)
        if r_val not in (30, 38, 49):
            # No bag chart in the app at this R: list the area to cover.
            report.add(self.CAT_INSUL, f'Attic insulation (R-{r_val})',
                       int(math.ceil(self._waste(ceiling_area, waste))), 'sqft',
                       f'{ceiling_area:.0f} sqft attic + {waste:.0f}% waste'
                       + (f' (setting R-{_set_r} raised to R-{r_val})' if _set_r != r_val else '')
                       + f'; {_prov}. Bags per the product chart '
                       '(batts or blown-in).')
        elif method in ('blow_cellulose', 'cellulose'):
            per_1k, depth = _chart({30: (37, '8.3 in settled'),
                                    38: (48, '10.8 in settled'),
                                    49: (64, '13.6 in settled')})
            bags = ceil_qty(ceiling_area / 1000.0 * per_1k)
            report.add(self.CAT_INSUL, f'Blow-in cellulose (R-{r_val})',
                       max(1, bags), 'bags',
                       f'About {per_1k} bags per 1,000 sqft, {depth}. '
                       f'{ceiling_area:.0f} sqft attic. Coverage does not deduct framing.')
        elif method in ('blow_fiberglass', 'fiberglass', 'blow_fg'):
            per_1k, depth = _chart({30: (15, 'about 10.75 in'),
                                    38: (20, 'bag chart'),
                                    49: (27, 'bag chart')})
            bags = ceil_qty(ceiling_area / 1000.0 * per_1k)
            depth_bit = f', {depth}' if depth != 'bag chart' else ''
            report.add(self.CAT_INSUL, f'Blow-in fiberglass (R-{r_val})',
                       max(1, bags), 'bags',
                       f'About {per_1k} bags per 1,000 sqft{depth_bit}. '
                       f'{ceiling_area:.0f} sqft attic. Coverage does not deduct framing.')
        else:
            per_bag = _chart({30: 40, 38: 32, 49: 24})
            bags = ceil_qty(self._waste(ceiling_area, waste) / per_bag)
            report.add(self.CAT_INSUL, f'Attic batt insulation (R-{r_val})',
                       max(1, bags), 'bags',
                       f'{ceiling_area:.0f} sqft attic or roof joists')

        if str(settings.foundation_type) in ('footer_block', 'posts'):
            # OWNER5 (GC-17 P0-H7): a vented crawl or piers put the thermal
            # envelope at the floor.
            _fr = int(_ct.INSUL_FLOOR_R)
            report.add(self.CAT_INSUL, f'Floor batt insulation (R-{_fr}) with supports',
                       int(math.ceil(self._waste(ceiling_area, waste))), 'sqft',
                       f'{ceiling_area:.0f} sqft floor over the crawl + {waste:.0f}% waste, '
                       f'between the floor joists, held with wire supports; {_prov}')

        # Rigid foam for rim joist: perimeter estimate from rooms. A slab has
        # no rim joist at the first floor (OWNER5, GC-17 P1-S1).
        if str(settings.foundation_type) == 'slab' and self._stories_count(settings) <= 1:
            return
        xs = [r['x'] for r in rooms] + [r['x'] + r['w'] for r in rooms]
        ys = [r['y'] for r in rooms] + [r['y'] + r['h'] for r in rooms]
        perim_ft = (self._ft(max(xs) - min(xs)) + self._ft(max(ys) - min(ys))) * 2
        rim_boards = ceil_qty(perim_ft / 4)   # 2x4 ft rigid foam panels
        report.add(self.CAT_INSUL, '2" rigid foam (R-10) for rim joist (2x4 ft panel)',
                   rim_boards, 'each',
                   f'{perim_ft:.0f} lf perimeter rim joist')

    # ── Phase 1.15 — Flooring ─────────────────────────────────────────────────

    def _calc_flooring(self, report: MaterialReport,
                       rooms: list[dict],
                       settings: EstimatorSettings):
        floor_sqft = self._floor_area(rooms)
        if floor_sqft <= 0:
            return

        waste  = settings.waste_pct
        ftype  = settings.flooring_type
        total  = self._waste(floor_sqft, waste)

        if ftype == 'lvp':
            boxes = ceil_qty(total / 20)   # ~20 sqft per box
            report.add(self.CAT_FLOOR, 'LVP flooring (box ≈ 20 sqft)',
                       boxes, 'boxes',
                       f'{floor_sqft:.0f} sqft + {waste:.0f}% waste')
            report.add(self.CAT_FLOOR, 'LVP underlayment (200 sqft roll)',
                       ceil_qty(total / 200), 'rolls')
        elif ftype == 'tile':
            sqft_adj = ceil_qty(total)
            report.add(self.CAT_FLOOR, 'Ceramic / porcelain tile (sqft)',
                       sqft_adj, 'sqft',
                       f'{floor_sqft:.0f} sqft + {waste:.0f}% waste')
            thinset_bags = ceil_qty(total / 40)   # 50 lb bag covers ~40 sqft
            report.add(self.CAT_FLOOR, 'Thinset mortar (50 lb bag)',
                       max(1, thinset_bags), 'bags')
            grout_bags = ceil_qty(total / 50)
            report.add(self.CAT_FLOOR, 'Grout (25 lb bag)',
                       max(1, grout_bags), 'bags')
        elif ftype == 'carpet':
            sy = ceil_qty(total / 9)   # convert sqft to sq yards
            report.add(self.CAT_FLOOR, 'Carpet (sq yd)',
                       sy, 'sq yd',
                       f'{floor_sqft:.0f} sqft = {ceil_qty(floor_sqft/9)} sy + waste')
            report.add(self.CAT_FLOOR, 'Carpet pad (sq yd)',
                       sy, 'sq yd')
            perim_lf = 0
            for r in rooms:
                perim_lf += 2 * (self._ft(r['w']) + self._ft(r['h']))
            report.add(self.CAT_FLOOR, 'Tack strip (8 ft length)',
                       ceil_qty(perim_lf / 8), 'each',
                       f'{perim_lf:.0f} lf room perimeter')
        elif ftype == 'hardwood':
            waste_hw = settings.waste_pct + 5   # hardwood needs extra
            total_hw = self._waste(floor_sqft, waste_hw)
            report.add(self.CAT_FLOOR, 'Hardwood flooring (sqft)',
                       ceil_qty(total_hw), 'sqft',
                       f'{floor_sqft:.0f} sqft + {waste_hw:.0f}% waste')
            report.add(self.CAT_FLOOR, 'Hardwood underlayment (200 sqft roll)',
                       ceil_qty(total_hw / 200), 'rolls')

        # Transition strips: estimate 1 per door opening between rooms. One
        # floating LVP floor runs through the doorways (OWNER5, GC-17 P2-H6).
        if ftype != 'lvp':
            door_count_adj = max(1, len(rooms) - 1)
            report.add(self.CAT_FLOOR, 'Transition strip (T-molding, 6 ft)',
                       door_count_adj, 'each',
                       '1 per doorway between floored rooms')

    # ── Phase 1.16 — Doors & Windows ─────────────────────────────────────────

    def _opening_unit_note(self, w_in: float, h_in: float) -> str:
        """Unit size, then the rough-opening width the headers use (CP-UI-048)."""
        # round(), not int(): a canvas width of 35.99999999999997 is 36" (GC F2)
        ro = w_in + self._RO_SHIM_IN
        return (f'{int(round(w_in))}" W × {int(round(h_in))}" H unit size; '
                f'rough opening {ro:g}" W (unit + {self._RO_SHIM_IN:g}")')

    def _calc_doors_windows(self, report: MaterialReport,
                            doors: list[dict],
                            windows: list[dict],
                            settings: EstimatorSettings):
        # Identical units are one line with a count (CP-UI-050), first-seen order.
        units: dict[tuple, int] = {}
        for d in doors:
            w_in, h_in = self._opening_wh(d, default_h=80)
            style = self._door_style(d)
            if style == 'open':
                continue          # an open passage: framing only, no unit
            if style == 'overhead':
                label = f'{int(round(w_in))}"×{int(round(h_in))}" overhead garage door unit'
            elif style in ('glass', 'storefront'):
                label = (f'{int(round(w_in))}"×{int(round(h_in))}" '
                         + ('storefront glass door unit' if style == 'storefront'
                            else 'glass door unit'))
            else:
                label = f'{int(round(w_in))}"×{int(round(h_in))}" pre-hung door unit'
            k = (label, self._opening_unit_note(w_in, h_in))
            units[k] = units.get(k, 0) + 1
        for (label, note), n in units.items():
            report.add(self.CAT_DWIN, label, n, 'each', note)
            report.lines[-1].labor_per_unit = True

        hw_doors = [d for d in doors if self._door_hardware(d)]
        hinged = [d for d in hw_doors if not self._door_sliding(d)]
        sliding = [d for d in hw_doors if self._door_sliding(d)]
        if hinged:
            # Door hardware: lever/knob set per hinged door
            report.add(self.CAT_DWIN, 'Door lever/knob set',
                       len(hinged), 'each', '1 per door')
            # Hinges and stop are part of a pre-hung unit: not listed on
            # top of it (GC item 17).
        if sliding:
            report.add(self.CAT_DWIN, 'Sliding door lockset',
                       len(sliding), 'each',
                       '1 per glass or storefront door')

        units = {}
        for wn in windows:
            w_in, h_in = self._opening_wh(wn)
            label = f'{int(round(w_in))}"×{int(round(h_in))}" window unit'
            k = (label, self._opening_unit_note(w_in, h_in))
            units[k] = units.get(k, 0) + 1
        for (label, note), n in units.items():
            report.add(self.CAT_DWIN, label, n, 'each', note)
            report.lines[-1].labor_per_unit = True

        if windows:
            report.add(self.CAT_DWIN, 'Window lock / hardware set',
                       len(windows), 'each', '1 per window')

    # ── Phase 1.17 — Exterior Finish (Siding + Housewrap) ────────────────────

    def _calc_siding(self, report: MaterialReport,
                     rooms: list[dict],
                     walls: list[dict],
                     doors: list[dict],
                     windows: list[dict],
                     settings: EstimatorSettings,
                     shell=None, floating=()):
        ht    = settings.ceiling_ht_ft
        waste = settings.waste_pct

        ext, _interior, total_lf, _int_lf = self._split_walls(walls)
        # Corner posts go on the building's own corners, one per corner per
        # floor; an inside (re-entrant) corner gets an inside corner post.
        # Partitions are not corners (CQ r7, GC audit item 2).
        corner_hts = None        # (outside, inside) corner heights, inches
        if shell and len(shell) > 3:
            out_corners, in_corners = shell[3]
        else:
            out_corners = in_corners = 0
            out_hts: list = []
            by_story: dict = {}
            for w in walls:
                by_story.setdefault(self._story_of(w), []).append(w)
            for key in sorted(by_story):
                j = self._wall_junctions(by_story[key], settings.stud_spacing)
                out_corners += j['ext_corners'] * j['copies']
                # Each corner post is as tall as the walls that meet there.
                for kind, n, arms in j['detail']:
                    if kind == 'ext':
                        h = max(self._wall_full_height_in(a, settings) for a in arms)
                        out_hts.extend([h] * (n * j['copies']))
            corner_hts = (out_hts, [])
        # ``shell`` is (lf, outline walls) of the full envelope, every floor.
        # A partly drawn wall set does not shrink the siding order.
        height_extra = 0.0
        if shell and shell[0] > total_lf + 0.5:
            total_lf = float(shell[0])
            ext = list(ext) + list(shell[1])
            area_walls = [dict(w) for w in shell[1]]
            # A drawn wall's height_in covers its own length of the outline
            # (qb-port1c), not the whole edge it sits on.
            area_walls = self._apply_drawn_segments(
                area_walls, walls, self._wall_height_in({}, settings),
                keys=('height_in',))
            area_walls = self._tag_wainscot_off(area_walls, walls)
            if not any(not r.get('_synth') for r in rooms):
                # No drawn rooms: the outline is the entered size and the drawn
                # walls are partial. A drawn exterior wall that is not on that
                # outline still has its own height: its length at (height_in
                # minus the ceiling) is added, so siding, sheathing and
                # housewrap move with insulation and drywall.
                base_h = self._wall_height_in({}, settings)
                for w in ext:
                    hk = self._wall_height_key(w)
                    if hk is None or any(self._seg_covers(sw, w)
                                         for sw in area_walls):
                        continue
                    height_extra += self._wall_len_ft(w) * (hk - base_h) / 12.0
        else:
            area_walls = list(ext)
        band = float(shell[2]) if shell and len(shell) > 2 else 0.0
        # Each wall's own height_in (qb-port1b). No key: the building ceiling,
        # so an old drawing stays byte-identical.
        wall_area = self._walls_area_sqft(area_walls, settings) + band
        wrap_area = self._walls_area_sqft(area_walls, settings)
        wall_area += height_extra
        wrap_area += height_extra
        _plate_sf = self._skin_plate_sqft(area_walls, settings)
        wall_area += _plate_sf
        wrap_area += _plate_sf
        # OWNER5: the gable-end triangles are sided and wrapped too.
        _gable_sf = float(getattr(self, '_gable_sqft', 0.0) or 0.0)
        wall_area += _gable_sf
        wrap_area += _gable_sf
        _klf, knee_area, _kb = self._knee_eave_summary()
        wall_area += max(0.0, knee_area)
        wrap_area += max(0.0, knee_area)

        # Only openings that sit on the shell come out of the siding.
        # A bedroom door does not reduce the siding order.
        ext_doors = []
        ext_windows = []
        for d in doors:
            if self._opening_is_exterior(d, ext):
                ext_doors.append(d)
                w_in, h_in = self._opening_wh(d, default_h=80)
                wall_area -= self._ft(w_in) * self._ft(h_in)
        for wn in windows:
            if self._opening_is_exterior(wn, ext):
                ext_windows.append(wn)
                w_in, h_in = self._opening_wh(wn)
                wall_area -= self._ft(w_in) * self._ft(h_in)

        # Walls set to metal cladding are panels, not the building siding
        # (qb-port1): their net area leaves the siding order. The housewrap
        # still covers every wall.
        metal_net = self._metal_clad_net_area(walls, doors, windows, settings)
        if metal_net:
            wall_area -= metal_net
        # Wainscot area leaves the siding order (height x length). Metal-clad
        # walls are already out (their wainscot is the lower band of that wall).
        wain_area = self._wainscot_area_sqft(
            area_walls, settings, skip_ids=self._metal_clad_ids(walls, settings))
        if wain_area:
            wall_area -= wain_area
            # An opening under the wainscot top is already out of the wainscot
            # band's wall, so its overlap comes back once (qb-port1c).
            wall_area += self._wainscot_opening_overlap_sqft(
                area_walls, [(d, 80) for d in ext_doors]
                + [(x, 36) for x in ext_windows], settings,
                skip_ids=self._metal_clad_ids(walls, settings))
        # Building-level wainscot (owner t795u): off by default, so nothing
        # below runs for an old drawing. The band comes off the siding order
        # (openings inside it come back once); the wrap still covers it.
        bw = None
        bw_walls = self._bldg_wainscot_walls(area_walls, settings)
        if bw_walls:
            bw_h = self._bldg_wainscot_h_in(settings)
            bw_gross = sum(bw_h / 12.0 * self._wall_len_ft(w) for w in bw_walls)
            bw_open = [(d, 80) for d in ext_doors] + [(x, 36) for x in ext_windows]
            bw_ovl = self._bldg_wainscot_overlap_sqft(bw_walls, bw_open, bw_h)
            bw_door_lf = self._bldg_wainscot_door_lf(bw_walls, ext_doors)
            wall_area -= bw_gross
            wall_area += bw_ovl
            bw = (bw_walls, bw_h, max(0.0, bw_gross - bw_ovl), bw_door_lf)
        # Floating exterior walls (off every room edge) are in the siding and
        # the housewrap once, at their own height, less their openings and
        # wainscot (qb-port1d). Metal-clad ones are panels, housewrap only.
        fl_note = ''
        fl_open: list = []
        if floating:
            fl_lf = fl_siding = fl_wrap = 0.0
            fl_ids = set()
            for w in floating:
                fin = self._wall_finish(w, settings)
                area = (self._wall_len_ft(w)
                        * self._wall_height_in(w, settings) / 12.0)
                fl_wrap += area
                if fin is not None and fin.cladding == 'metal':
                    continue
                fl_ids.add(id(w))
                fl_lf += self._wall_len_ft(w)
                fl_siding += area
                if fin is not None and fin.wainscot in ('metal', 'stone'):
                    fl_siding -= (float(fin.wainscot_height_in or 0) / 12.0
                                  * self._wall_len_ft(w))
            on_fl = [w for w in floating if id(w) in fl_ids]
            for o, dh in ([(d, 80) for d in doors]
                          + [(x, 36) for x in windows]):
                if o.get('_unplaced') or any(o is e for e in ext_doors) \
                        or any(o is e for e in ext_windows):
                    continue
                host = self._opening_host(o, on_fl) if on_fl else None
                if host is None:
                    continue
                w_in, h_in = self._opening_wh(o, default_h=dh)
                fl_siding -= self._ft(w_in) * self._ft(h_in)
                fl_siding += self._wainscot_opening_overlap_sqft(
                    on_fl, [(o, dh)], settings)
                fl_open.append((o, dh))
            wall_area += max(0.0, fl_siding)
            wrap_area += fl_wrap
            total_lf += fl_lf
            fl_note = (f'; includes {max(0.0, fl_siding):.0f} sqft on '
                       f'{len(on_fl)} floating exterior wall(s)'
                       if on_fl else '')
        wall_area = max(0.0, wall_area)
        if bw is not None:
            if self._bldg_wainscot_subset(area_walls):
                bw_corners = self._bldg_wainscot_corners(bw[0])
            else:
                bw_corners = int(round(out_corners / max(1, int(
                    getattr(settings, 'num_stories', 1) or 1))))
            self._calc_building_wainscot(report, bw, settings, corners=bw_corners)
        self._add_overhead_door_trim(report, doors, ext, settings)
        self._add_door_access(report, settings)
        # qb-gc3 fix 5: metal-clad walls get metal trim (corners, J-mold,
        # base) as pieces @ inches, and no vinyl trim. When every exterior
        # wall is metal there is no vinyl package at all (the rim band is
        # said in the base-trim note).
        metal_ids = self._metal_clad_ids(walls, settings) if metal_net else set()
        all_metal = False
        if metal_ids:
            drawn_ext = self._exterior_walls(walls)
            drawn_lf = sum(self._wall_len_ft(w) for w in drawn_ext)
            all_metal = (bool(drawn_ext)
                         and all(id(w) in metal_ids for w in drawn_ext)
                         and not (shell and shell[0] > drawn_lf + 0.5)
                         and not any(id(w) not in metal_ids for w in floating))
            if all_metal and corner_hts is None:
                corner_hts = self._shell_corner_heights(
                    area_walls, rooms, out_corners, in_corners, settings)
            self._add_house_metal_trim(
                report, walls, doors, windows, settings, metal_ids,
                corner_hts if all_metal else None, band if all_metal else 0.0)
        if all_metal:
            self._siding_housewrap(report, wrap_area, waste)
            return
        if wall_area <= 0:
            if metal_net:
                self._siding_housewrap(report, wrap_area, waste)
            return

        choice = siding_choice(settings)
        family = choice['family']
        adj    = self._waste(wall_area, waste)

        if family == 'vinyl':
            squares = ceil_qty(adj / 100)
            plain = (choice['id'] == 'vinyl_lap4'
                     and not str(getattr(settings, 'siding_profile', '') or ''))
            if plain:
                name = 'Vinyl siding (1 square = 100 sqft)'
            else:
                nice = choice['label'].split('—')[-1].strip().lower()
                name = f'Vinyl siding, {nice} (1 square = 100 sqft)'
            report.add(self.CAT_EXT, name,
                       squares, 'squares',
                       f'{wall_area:.0f} sqft net wall area + {waste:.0f}% waste'
                       + (f' (includes {band:.0f} sqft rim band at the floor lines)'
                          if band > 0 else '') + (f' (includes {knee_area:.0f} sqft of taller wall '
                           f'at the raised short-side eave)' if knee_area else '')
                        + fl_note)
            # J-channel: around every window/door + top of wall. A metal-clad
            # wall (and its openings) has metal trim instead (qb-gc3 fix 5).
            metal_lf = sum(self._wall_len_ft(w) for w in walls
                           if id(w) in metal_ids)
            vinyl_lf = max(0.0, total_lf - metal_lf)

            def _on_metal(o):
                if not metal_ids:
                    return False
                host = self._opening_host(o, walls)
                return host is not None and id(host) in metal_ids
            jchannel_lf = vinyl_lf
            for d in ext_doors:
                if _on_metal(d):
                    continue
                w_in, h_in = self._opening_wh(d, default_h=80)
                jchannel_lf += (w_in + h_in) * 2 / 12
            for wn in ext_windows:
                if _on_metal(wn):
                    continue
                w_in, h_in = self._opening_wh(wn)
                jchannel_lf += (w_in + h_in) * 2 / 12
            for o, dh in fl_open:
                w_in, h_in = self._opening_wh(o, default_h=dh)
                jchannel_lf += (w_in + h_in) * 2 / 12
            report.add(self.CAT_EXT, 'Vinyl J-channel (12 ft length)',
                       self._waste_pcs(jchannel_lf / 12, waste), 'each',
                       f'{jchannel_lf:.0f} lf around openings + top + {waste:.0f}% waste')
            report.add(self.CAT_EXT, 'Vinyl starter strip (12 ft length)',
                       self._waste_pcs(vinyl_lf / 12, waste), 'each',
                       f'{vinyl_lf:.0f} lf wall base + {waste:.0f}% waste')
            # Vinyl posts are 10 ft stock, stacked: ceil(height / 10). Each
            # corner takes the height of the walls that meet there (qb-port1c);
            # no height_in anywhere keeps the building ceiling at every corner.
            if corner_hts is None:
                corner_hts = self._shell_corner_heights(
                    area_walls, rooms, out_corners, in_corners, settings)
            out_hts, in_hts = corner_hts

            def _posts(hts):
                return [ceil_qty(h / 12.0 / 10 - 1e-9) for h in hts]

            def _post_note(n, label, per):
                return (f'{n} {label}'
                        if len(set(per)) <= 1 else
                        f'{n} {label}, each post as tall as its own walls')
            if out_corners:
                per = _posts(out_hts)
                net = sum(per)
                qty = self._waste_pcs(net, waste)
                report.add(self.CAT_EXT, 'Outside corner post (10 ft)',
                           qty, 'each',
                           self._rounded_waste_note(
                               _post_note(out_corners,
                                          'outside building corners (every floor)',
                                          per),
                               net, waste, qty))
            if in_corners:
                per = _posts(in_hts)
                net = sum(per)
                qty = self._waste_pcs(net, waste)
                report.add(self.CAT_EXT, 'Inside corner post (10 ft)',
                           qty, 'each',
                           self._rounded_waste_note(
                               _post_note(in_corners,
                                          'inside corner (house/garage)', per),
                               net, waste, qty))
        elif family == 'hardie':
            if 'batten' in choice['id']:
                label = 'Fiber cement (Hardie) board and batten (sqft)'
            else:
                label = 'Fiber cement (Hardie) siding (sqft)'
            report.add(self.CAT_EXT, label,
                       ceil_qty(adj), 'sqft',
                       f'{wall_area:.0f} sqft + {waste:.0f}% waste'
                       + (f' (includes {knee_area:.0f} sqft of taller wall '
                          f'at the raised short-side eave)' if knee_area else ''))
            nails_lbs = ceil_qty(adj / 150)
            report.add(self.CAT_EXT, 'Siding nails (1 lb box)',
                       max(1, nails_lbs), 'lbs')
        elif family == 'wood':
            if 'batten' in choice['id']:
                label = 'Wood board and batten siding (sqft)'
            else:
                label = 'Wood lap siding (sqft)'
            report.add(self.CAT_EXT, label,
                       ceil_qty(adj), 'sqft',
                       f'{wall_area:.0f} sqft + {waste:.0f}% waste'
                       + (f' (includes {knee_area:.0f} sqft of taller wall '
                          f'at the raised short-side eave)' if knee_area else ''))
            nails_lbs = ceil_qty(adj / 150)
            report.add(self.CAT_EXT, 'Siding nails (1 lb box)',
                       max(1, nails_lbs), 'lbs')
        else:
            report.add(self.CAT_EXT, f'{choice["label"]} (sqft)',
                       ceil_qty(adj), 'sqft',
                       f'{wall_area:.0f} sqft + {waste:.0f}% waste'
                       + (f' (includes {knee_area:.0f} sqft of taller wall '
                          f'at the raised short-side eave)' if knee_area else ''))

        self._siding_housewrap(report, wrap_area, waste)

    _FLOATING_WALL_TYPES = ('exterior', 'exterior_6', 'exterior_8')

    def _floating_exterior_walls(self, drawn: list[dict], model: dict) -> list:
        """Drawn exterior-type walls (wall_type exterior, exterior_6 or
        exterior_8) whose middle is off every room, so they are on no outline
        or room edge. The rooms rebuild the outline without them; siding and
        housewrap still cover them (qb-port1d)."""
        boxes = [self._box(r) for r in model['foot_rooms']]
        for rooms in model['upper_rooms'].values():
            boxes.extend(self._box(r) for r in rooms)
        out = []
        for w in drawn:
            if str(w.get('wall_type') or '') not in self._FLOATING_WALL_TYPES:
                continue
            if self._wall_len_ft(w) <= 0:
                continue
            p, q = self._wall_pts(w)
            mx, my = (p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0
            if not any(b[0] - 6 <= mx <= b[2] + 6 and b[1] - 6 <= my <= b[3] + 6
                       for b in boxes):
                out.append(w)
        return out

    def _shell_corner_heights(self, walls: list[dict], rooms: list[dict],
                              out_n: int, in_n: int, settings):
        """Heights (inches) of the outside and inside corners of the shell
        outline: at each corner the taller of the walls that meet there.
        The corner counts stay those of the outline; heights are fitted to
        them (padded with the ceiling, or the shortest dropped)."""
        base = self._wall_height_in({}, settings)
        if not any(self._wall_height_key(w) is not None
                   or self._knee_rise_in_on_wall(w, any_story=True) > 0.5
                   for w in walls):
            return [base] * out_n, [base] * in_n
        pts: dict = {}
        for w in walls:
            (ax, ay), (bx, by) = self._wall_pts(w)
            if abs(ay - by) < 0.5 and abs(ax - bx) >= 0.5:
                axis = 'h'
            elif abs(ax - bx) < 0.5 and abs(ay - by) >= 0.5:
                axis = 'v'
            else:
                continue
            # The outline walls carry no floor number: a raised-eave band
            # counts on its edge (any_story).
            h = (self._wall_height_in(w, settings)
                 + self._knee_rise_in_on_wall(w, any_story=True))
            for p in ((ax, ay), (bx, by)):
                pts.setdefault((round(p[0]), round(p[1])),
                               {'h': [], 'v': []})[axis].append(h)
        boxes = []
        for r in rooms:
            x0, y0, x1, y1 = self._box(r)
            if x1 - x0 > 0.5 and y1 - y0 > 0.5:
                boxes.append((x0, y0, x1, y1))

        def inside(px, py):
            return any(b[0] < px < b[2] and b[1] < py < b[3] for b in boxes)

        e = 0.25
        out_h: list = []
        in_h: list = []
        for (px, py), arms in pts.items():
            k = sum((inside(px - e, py - e), inside(px + e, py - e),
                     inside(px + e, py + e), inside(px - e, py + e)))
            hh = sorted(arms['h'], reverse=True)
            vv = sorted(arms['v'], reverse=True)
            for a, b in zip(hh, vv):
                (in_h if k == 3 else out_h).append(max(a, b))

        def fit(hts, n):
            hts = sorted(hts, reverse=True)[:n]
            return hts + [base] * (n - len(hts))
        return fit(out_h, out_n), fit(in_h, in_n)

    def _wainscot_opening_overlap_sqft(self, walls: list[dict], openings,
                                       settings, skip_ids=None) -> float:
        """Sqft of openings (door or window, with the default height to use)
        that lie inside the wainscot band of the wall they sit on. A wall's
        wainscot is taken off the siding as length x wainscot height, and an
        opening's full area is taken off as well, so the part of an opening
        below the wainscot top would leave the order twice. The opening
        starts at its sill_in (the wall-hosting default, 0 when the opening
        has none) and is cut off at the wainscot top."""
        from wall_hosting import opening_from_dict
        skip = skip_ids or set()
        ext_ids = {id(w) for w in self._exterior_walls(walls)}
        total = 0.0
        for o, default_h in openings:
            if o.get('_unplaced'):
                continue
            host = self._opening_host(o, walls)
            if host is None or id(host) in skip or id(host) not in ext_ids:
                continue
            fin = self._wall_finish(host, settings)
            if fin is None or fin.wainscot not in ('metal', 'stone'):
                continue
            w_in, h_in = self._opening_wh(o, default_h=default_h)
            try:
                sill = max(0.0, float(opening_from_dict(o).sill_in))
            except (TypeError, ValueError):
                sill = 0.0
            top = min(sill + h_in, float(fin.wainscot_height_in or 0))
            if top > sill:
                total += self._ft(w_in) * self._ft(top - sill)
        return total

    def _siding_housewrap(self, report: MaterialReport, gross_area: float,
                          waste: float):
        # Housewrap: same as gross wall area (no opening deductions needed)
        hw_net = gross_area / 900   # 900 sqft roll
        hw_with_waste = hw_net * (1 + waste / 100)
        hw_rolls = max(1, self._waste_pcs(hw_net, waste))
        # N5: show the pre-ceil amount with waste (e.g. 3.09 -> 4 rolls).
        hw_note = (f'{gross_area:.0f} sqft gross wall area, net {hw_with_waste:.2f} '
                   f'rolls, rounded up to {hw_rolls} with {waste:.0f}% waste'
                   if hw_rolls > hw_with_waste + 1e-9
                   else f'{gross_area:.0f} sqft gross wall area + {waste:.0f}% waste')
        _karea = self._knee_eave_summary()[1]
        if _karea:
            hw_note += (f' (includes {_karea:.0f} sqft of taller wall at the '
                        f'raised short-side eave)')
        report.add(self.CAT_EXT, 'Housewrap / Tyvek (900 sqft roll)',
                   hw_rolls, 'rolls', hw_note)
        hw_tape_rolls = self._waste_pcs(gross_area / 500, waste)
        report.add(self.CAT_EXT, 'Housewrap seam tape (164 ft roll)',
                   max(1, hw_tape_rolls), 'rolls')

    @staticmethod
    def _gable_panel_rises_in(span_ft, pitch, panel_width_ft: float = 3.0,
                              ridge_at: float = 0.5) -> list:
        """Rise (inches above the wall plate) of each 3 ft sheet on one gable
        wall of length span_ft.

        The sheet at plan position [a, b] is taken at the high point in that
        interval (the point closest to the ridge). Same math as the pole-barn
        wall metal (owner Nov 28 2026 3:32 AM CT). With the ridge off-centre
        (ridge_at, fraction of the span from the left end) both faces keep
        the drawn pitch and the short side's eave sits higher (owner
        Dec 6 2026, 9:17 PM CT): the roof line is H - |x - ridge| x pitch/12
        with H = longest run x pitch/12 (gable_roof_geometry).
        """
        if span_ft <= 0 or panel_width_ft <= 0:
            return []
        rises = []
        span = float(span_ft)
        n = int(ceil_qty(span / panel_width_ft - 1e-9))
        t = max(0.0, min(1.0, float(ridge_at)))
        ridge = span * t
        slope = float(pitch) / 12.0
        peak = max(ridge, span - ridge) * slope
        for k in range(n):
            a = k * panel_width_ft
            b = min(span, a + panel_width_ft)
            c = min(max(ridge, a), b)
            h_ft = peak - abs(c - ridge) * slope
            rises.append(int(ceil_qty(h_ft * 12.0 - 1e-9)))
        return rises

    def _gable_wall_ridge(self, w: dict, rooms: list, roofs, settings):
        """(ridge_at, pitch) of the drawn roof piece over a gable-end wall:
        ridge_at is the ridge as a fraction of the wall length from its left
        end. (0.5, None) when no drawn piece with a Y ridge covers it."""
        try:
            (ax, ay), (bx, by) = self._wall_pts(w)
            lo, hi = min(ax, bx), max(ax, bx)
            y = (ay + by) / 2.0
            if hi - lo <= 1e-6 or not roofs:
                return 0.5, None
            pieces = self._roof_piece_geoms(
                self._drawn_roof_pieces(rooms, roofs), [])
            for g in pieces:
                rf = g['rf']
                pw, ph = g['x1'] - g['x0'], g['y1'] - g['y0']
                rdg = str(rf.get('ridge') or '').lower()
                if rdg not in ('x', 'y'):
                    rdg = 'y' if self.ridge_along_y(pw, ph) else 'x'
                if rdg != 'y':
                    continue
                if not (g['x0'] - 6.0 <= (lo + hi) / 2.0 <= g['x1'] + 6.0):
                    continue
                if not (g['y0'] - 6.0 <= y <= g['y1'] + 6.0):
                    continue
                t = self._piece_ridge_at(rf)
                ridge_x = g['x0'] + t * pw
                t_wall = (ridge_x - lo) / (hi - lo)
                pitch = float(self._piece_settings(settings, rf).roof_pitch or 0)
                return max(0.0, min(1.0, t_wall)), (pitch or None)
        except Exception:
            return 0.5, None
        return 0.5, None

    def _raised_eave_bands(self, items, settings) -> list:
        """Wall bands 3D draws under a raised short-side eave (off-centre ridge).

        Each dict: label, length_ft, height_in. The wall under the eave is taller by
        this band, the same rectangle 3D draws (owner Dec 6 2026, 10:12 PM CT).
        Hip pieces have no such band.
        """
        rooms = self._foot_rooms_for_items(items, settings)
        roofs = [d for d in (items or [])
                 if isinstance(d, dict) and d.get('type') == 'roof']
        if not rooms or not roofs:
            return []
        out = []
        for g in self._roof_piece_geoms(self._drawn_roof_pieces(rooms, roofs), []):
            rf = g['rf']
            sp = self._piece_settings(settings, rf)
            # Trusses honor the drawn ridge_at even with the Hip truss setting
            # (the truss branch of _frame_roof_piece), so presets A and C both
            # carry the raised eave 3D draws; only stick hips have none.
            if (self._stick_roof_is_hip(sp, [rf])
                    and getattr(sp, 'roof_framing', 'stick') != 'truss'):
                continue
            # A ridge drawn past the piece (ridge_at > 1, in plan inches) is one
            # slope that dies into the taller wall behind it: no raised eave
            # (3D draws it the same way, _span_gable).
            try:
                if float(rf.get('ridge_at')) > 1.0:
                    continue
            except (TypeError, ValueError):
                pass
            w = (g['x1'] - g['x0']) / 12.0
            h = (g['y1'] - g['y0']) / 12.0
            rdg = str(rf.get('ridge') or '').lower()
            if rdg not in ('x', 'y'):
                rdg = 'y' if self.ridge_along_y(w, h) else 'x'
            ridge_x = rdg == 'x'
            span, length = (h, w) if ridge_x else (w, h)
            t = self._piece_ridge_at(rf)
            pitch = float(sp.roof_pitch or 0)
            geo = gable_roof_geometry(span, t, pitch)
            lab = g.get('label') or str(rf.get('label') or '') or 'roof'
            for rise, side in ((geo['eave_rise1'], '1'), (geo['eave_rise2'], '2')):
                ht = float(rise) * 12.0
                if ht <= 0.5 or length <= 0:
                    continue
                # Side 1 is the low edge of the span (x0 / y0); side 2 the far edge.
                if ridge_x:
                    edge, along = (g['y0'] if side == '1' else g['y1']), 'x'
                else:
                    edge, along = (g['x0'] if side == '1' else g['x1']), 'y'
                lo, hi = ((g['x0'], g['x1']) if along == 'x' else (g['y0'], g['y1']))
                band = {'label': lab, 'length_ft': length,
                        'height_in': ht, 'side': side,
                        'edge': edge, 'along': along, 'lo': lo, 'hi': hi,
                        'story': None}
                # The band sits on the wall that carries the eave: the highest
                # floor with a drawn wall along that edge (a story-1 wall at the
                # same line is under the second floor, not under this roof).
                hits = [self._story_of(d) for d in (items or [])
                        if isinstance(d, dict) and d.get('type') == 'wall'
                        and self._band_hits_wall(band, d)]
                if hits:
                    band['story'] = max(hits)
                out.append(band)
        return out

    def raised_wall_rises(self, items, settings) -> dict:
        """{id(wall item): inches} the wall carrying a raised short-side eave is
        taller by. One source for the takeoff and 3D (a wall drawn at its full
        height has studs cut to it); empty without a raised eave."""
        saved = getattr(self, '_knee_eave_bands', None)
        try:
            self._knee_eave_bands = self._raised_eave_bands(items, settings)
            out = {}
            for d in (items or []):
                if isinstance(d, dict) and d.get('type') == 'wall':
                    rise = self._knee_rise_in_on_wall(d)
                    if rise > 0.5:
                        out[id(d)] = rise
            return out
        finally:
            self._knee_eave_bands = saved

    def _band_hits_wall(self, b: dict, w: dict) -> bool:
        """True when wall w runs along the raised eave edge of band b, inside
        the span of the roof piece."""
        along, edge = b.get('along'), b.get('edge')
        if along is None or edge is None:
            return False
        try:
            (ax, ay), (bx, by) = self._wall_pts(w)
        except Exception:
            return False
        if along == 'x':
            if abs(bx - ax) < abs(by - ay):
                return False
            mid, pos = (ay + by) / 2.0, (ax + bx) / 2.0
        else:
            if abs(by - ay) < abs(bx - ax):
                return False
            mid, pos = (ax + bx) / 2.0, (ay + by) / 2.0
        lo, hi = b.get('lo'), b.get('hi')
        if lo is not None and hi is not None and not (lo - 6.0 <= pos <= hi + 6.0):
            return False
        return abs(mid - float(edge)) <= 6.0

    def _knee_eave_summary(self):
        """(total lf, total sqft, bands) of the wall height added under raised eaves this run."""
        bands = list(getattr(self, '_knee_eave_bands', None) or [])
        lf = sum(float(b['length_ft']) for b in bands)
        area = sum(float(b['length_ft']) * float(b['height_in']) / 12.0
                   for b in bands)
        return lf, area, bands

    def _knee_rise_in_on_wall(self, w, any_story: bool = False) -> float:
        """Wall height (inches) 3D draws above this wall under a raised eave.

        Only the wall on the floor that carries the eave takes it; any_story
        is for the siding outline, whose walls carry no floor number."""
        bands = list(getattr(self, '_knee_eave_bands', None) or [])
        if not bands:
            return 0.0
        total = 0.0
        for b in bands:
            ht = float(b.get('height_in') or 0)
            if ht <= 0.5 or not self._band_hits_wall(b, w):
                continue
            if (not any_story and b.get('story') is not None
                    and self._story_of(w) != b['story']):
                continue
            total += ht
        return total

    @staticmethod
    def _knee_eave_area_note(band_sqft, knee_area) -> str:
        extras = []
        if band_sqft and band_sqft > 0:
            extras.append(f'{band_sqft:.0f} sqft rim band at the floor lines')
        if knee_area and knee_area > 0:
            extras.append(f'{knee_area:.0f} sqft of taller wall at the '
                          f'raised short-side eave')
        return (' (includes ' + '; '.join(extras) + ')') if extras else ''

    def _is_gable_end_wall(self, w: dict, rooms: list[dict],
                           settings, roofs=None) -> bool:
        """True when this wall closes a gable: it runs the span (X) and sits
        at a Y extreme of the rooms. Hip roofs have no gable ends. Same
        axes as _plan_span (rafters span X; ridge and eaves run Y)."""
        if not rooms or self._stick_roof_is_hip(settings, roofs):
            return False
        if float(getattr(settings, 'roof_pitch', 0) or 0) <= 0:
            return False
        boxes = [self._box(r) for r in rooms]
        y0 = min(b[1] for b in boxes)
        y1 = max(b[3] for b in boxes)
        (ax, ay), (bx, by) = self._wall_pts(w)
        if abs(bx - ax) < abs(by - ay):
            return False
        y = (ay + by) / 2.0
        return abs(y - y0) <= 6.0 or abs(y - y1) <= 6.0

    def _metal_clad_ids(self, walls: list[dict], settings) -> set:
        """Exterior walls set to metal cladding."""
        if not any('cladding' in w for w in walls):
            return set()
        ext_ids = {id(w) for w in self._exterior_walls(walls)}
        ids = set()
        for w in walls:
            fin = self._wall_finish(w, settings)
            if fin is not None and fin.cladding == 'metal' and id(w) in ext_ids:
                ids.add(id(w))
        return ids

    @staticmethod
    def _bldg_wainscot_on(settings) -> bool:
        """The per-structure wainscot option (houses, sheds, garages). Pole
        barns use pb_wainscot instead, so it is ignored for them."""
        return bool(getattr(settings, 'wainscot_on', False)
                    and getattr(settings, 'building_type', 'building')
                    != 'pole_barn')

    @staticmethod
    def _bldg_wainscot_h_in(settings) -> float:
        from wainscot_catalog import clamp_height_ft
        return clamp_height_ft(
            getattr(settings, 'wainscot_height_ft', 3.0)) * 12.0

    def _bldg_wainscot_walls(self, area_walls: list[dict], settings) -> list:
        """Ground-floor exterior walls that carry the building wainscot: not
        metal-clad, and with no wainscot of their own (a per-wall wainscot
        wins)."""
        if not self._bldg_wainscot_on(settings):
            return []
        ext_ids = {id(w) for w in self._exterior_walls(area_walls)}
        skip = self._metal_clad_ids(area_walls, settings)
        out = []
        for w in area_walls:
            if id(w) not in ext_ids or id(w) in skip:
                continue
            if self._story_of(w) != 1 or self._wall_len_ft(w) <= 0:
                continue
            if w.get('wainscot_off') is True:      # the user left this wall out
                continue
            fin = self._wall_finish(w, settings)
            if fin is not None and fin.wainscot in ('metal', 'stone'):
                continue
            out.append(w)
        return out

    def _tag_wainscot_off(self, dest: list[dict], drawn: list[dict]) -> list[dict]:
        """A drawn wall the user left out of the wainscot passes that choice to the
        outline wall it sits on (same rule as its other finish keys). No such
        wall: ``dest`` comes back untouched, so old drawings are unchanged."""
        off = [w for w in drawn if isinstance(w, dict) and w.get('wainscot_off') is True]
        if not off:
            return dest
        out = []
        for d in dest:
            if d.get('wainscot_off') is True or not any(self._seg_covers(d, w) for w in off):
                out.append(d)
            else:
                out.append(dict(d, wainscot_off=True))
        return out

    @staticmethod
    def _bldg_wainscot_subset(area_walls) -> bool:
        """True when the user left at least one wall out of the building wainscot."""
        return any(isinstance(w, dict) and w.get('wainscot_off') is True for w in area_walls)

    def _bldg_wainscot_corners(self, walls) -> int:
        """Outside corners where two chosen wainscot walls meet (subset only; with the
        default every-wall choice the building's own corner count is used)."""
        pts = []
        for w in walls:
            try:
                pts.append(((float(w['x1']), float(w['y1']), float(w['x2']), float(w['y2']))))
            except (KeyError, TypeError, ValueError):
                continue
        uniq = []
        for p in pts:                    # the outline can list one wall twice
            if not any((abs(p[0] - q[0]) < 6 and abs(p[1] - q[1]) < 6 and abs(p[2] - q[2]) < 6
                        and abs(p[3] - q[3]) < 6) for q in uniq):
                uniq.append(p)
        pts = uniq
        if len(pts) < 2:
            return 0
        cx = sum((a + c) / 2.0 for a, b, c, d in pts) / len(pts)
        cy = sum((b + d) / 2.0 for a, b, c, d in pts) / len(pts)
        tol = 6.0
        n = 0
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                a1, b1, c1, d1 = pts[i]
                a2, b2, c2, d2 = pts[j]
                for p, q in (((a1, b1), (c1, d1)), ((c1, d1), (a1, b1))):
                    for r, s in (((a2, b2), (c2, d2)), ((c2, d2), (a2, b2))):
                        if abs(p[0] - r[0]) > tol or abs(p[1] - r[1]) > tol:
                            continue
                        u = (q[0] - p[0], q[1] - p[1])
                        v = (s[0] - r[0], s[1] - r[1])
                        cross = u[0] * v[1] - u[1] * v[0]
                        if abs(cross) < 1e-6 * (math.hypot(*u) * math.hypot(*v) or 1.0):
                            continue                  # straight run: no corner
                        g = (cx - p[0], cy - p[1])    # building middle inside the corner's cone = outside corner
                        det = u[0] * v[1] - u[1] * v[0]
                        al = (g[0] * v[1] - g[1] * v[0]) / det
                        be = (u[0] * g[1] - u[1] * g[0]) / det
                        if al > 0 and be > 0:
                            n += 1
        return n

    def _bldg_wainscot_overlap_sqft(self, walls, openings, h_in) -> float:
        """Sqft of openings that lie inside the building wainscot band (the
        part below ``h_in``), taken off the siding twice otherwise."""
        from wall_hosting import opening_from_dict
        total = 0.0
        for o, default_h in openings:
            if o.get('_unplaced'):
                continue
            host = self._opening_host(o, walls)
            if host is None:
                continue
            w_in, oh_in = self._opening_wh(o, default_h=default_h)
            try:
                sill = max(0.0, float(opening_from_dict(o).sill_in))
            except (TypeError, ValueError):
                sill = 0.0
            top = min(sill + oh_in, float(h_in))
            if top > sill:
                total += self._ft(w_in) * self._ft(top - sill)
        return total

    def _bldg_wainscot_door_lf(self, walls, doors) -> float:
        """Width of the doors that break the wainscot (and its cap trim)."""
        lf = 0.0
        for d in doors:
            if d.get('_unplaced') or self._opening_host(d, walls) is None:
                continue
            w_in, _h = self._opening_wh(d, default_h=80)
            lf += self._ft(w_in)
        return lf

    def _calc_building_wainscot(self, report: MaterialReport, bw,
                                settings: EstimatorSettings, corners=0):
        """Wainscot material + cap trim lines for a house, shed or garage.
        Units and coverage come from wainscot_catalog (maker pages); 10%
        waste is the owner rule, rounded up."""
        import wainscot_catalog as wc
        walls, h_in, net_sqft, door_lf = bw
        mid = str(getattr(settings, 'wainscot_material', '')
                  or wc.DEFAULT_MATERIAL)
        color = wc.color_name(mid, getattr(settings, 'wainscot_color', ''))
        lfs = [self._wall_len_ft(w) for w in walls]
        cap_lf = max(0.0, sum(lfs) - door_lf)
        for row in wc.wainscot_lines(
                mid, color, net_sqft, lfs, cap_lf, h_in, corners=corners,
                waste=self._CLAD_WASTE_PCT,
                trim_waste=float(settings.waste_pct)):
            extra = {'display': row['display']} if row.get('display') else {}
            report.add(self.CAT_EXT, row['desc'], row['qty'], row['unit'],
                       row['note'], **extra)

    def _wainscot_area_sqft(self, walls: list[dict], settings,
                            skip_ids=None) -> float:
        """Wainscot area (wainscot_height_in x wall length) on exterior walls
        that are still in the building siding (not metal-clad)."""
        skip = skip_ids or set()
        ext_ids = {id(w) for w in self._exterior_walls(walls)}
        area = 0.0
        for w in walls:
            if id(w) in skip or id(w) not in ext_ids:
                continue
            fin = self._wall_finish(w, settings)
            if fin is None or fin.wainscot not in ('metal', 'stone'):
                continue
            area += float(fin.wainscot_height_in) / 12.0 * self._wall_len_ft(w)
        return area

    _METAL_TRIM_PIECE_IN = 120      # base trim and J-mold pieces (10 ft)

    def _add_house_metal_trim(self, report, walls, doors, windows, settings,
                              metal_ids, corner_hts=None, band_sqft=0.0):
        """Metal trim on the house's metal-clad exterior walls (qb-gc3 fix
        5), the barn's trim as pieces @ inches: corner trim one piece per
        corner cut to the corner's wall height; base trim along each metal
        wall less its door openings and J-mold around its windows and walk
        doors, both in 120" (10 ft) pieces. Each + the job waste, rounded up;
        profiles per supplier. Overhead doors keep their own trim line.
        ``corner_hts`` (outside, inside heights) is the building's own
        corners when every exterior wall is metal; else the corners where a
        metal wall meets another exterior wall."""
        waste = float(settings.waste_pct)
        piece = self._METAL_TRIM_PIECE_IN
        mwalls = [w for w in walls if id(w) in metal_ids]
        if not mwalls:
            return
        if corner_hts is not None:
            out_hts, in_hts = list(corner_hts[0]), list(corner_hts[1])
        else:
            out_hts, in_hts = [], []
            ext = self._exterior_walls(walls)
            seen = set()
            for w in mwalls:
                for pt in self._wall_pts(w):
                    key = (round(pt[0]), round(pt[1]))
                    if key in seen:
                        continue
                    for o in ext:
                        if o is w:
                            continue
                        op = self._wall_pts(o)
                        if not any(abs(q[0] - pt[0]) <= 1.0 and abs(q[1] - pt[1]) <= 1.0
                                   for q in op):
                            continue
                        (ax, ay), (bx, by) = self._wall_pts(w)
                        (cx, cy), (dx, dy) = op
                        cross = (bx - ax) * (dy - cy) - (by - ay) * (dx - cx)
                        if abs(cross) < 1e-6:
                            continue
                        seen.add(key)
                        out_hts.append(max(self._wall_height_in(w, settings),
                                           self._wall_height_in(o, settings)))
                        break
        for label, hts in (('outside', out_hts), ('inside', in_hts)):
            groups: dict = {}
            for h in hts:
                hi = int(round(float(h)))
                groups[hi] = groups.get(hi, 0) + 1
            for hi, n in sorted(groups.items()):
                qty = self._waste_pcs(n, waste)
                report.add(self.CAT_EXT, f'{label.capitalize()} corner trim (metal, {hi}" cut)',
                           qty, 'pcs',
                           self._rounded_waste_note(
                               f'{n} {label} corner(s) of metal-clad wall, one piece '
                               f'each cut to the {hi}" wall height', n, waste, qty)
                           + '. Profile per supplier.',
                           display='{q}@' + f'{hi}" {label} corner trim (metal)')
        base_lf = j_lf = 0.0
        per_wall = []
        for w in mwalls:
            lf = self._wall_len_ft(w)
            dw = 0.0
            for d in doors or []:
                if d.get('_unplaced'):
                    continue
                host = self._opening_host(d, walls)
                if host is not w:
                    continue
                ow, oh = self._opening_wh(d, default_h=80)
                dw += ow / 12.0
                if self._door_style(d) != 'overhead':
                    j_lf += (2 * oh + ow) / 12.0
            for wn in windows or []:
                if wn.get('_unplaced'):
                    continue
                if self._opening_host(wn, walls) is not w:
                    continue
                ow, oh = self._opening_wh(wn)
                j_lf += 2 * (ow + oh) / 12.0
            base_lf += max(0.0, lf - dw)
            per_wall.append(f'{max(0.0, lf - dw):.0f}')
        band_txt = (f' The {band_sqft:.0f} sqft rim band below the walls is not in '
                    f'the panel count: run the panels down over it or trim it, '
                    f'per supplier.' if band_sqft and band_sqft > 0 else '')
        for desc, lf, what, extra in (
                ('Base trim (metal', base_lf,
                 f'metal wall base less door openings ({" + ".join(per_wall)} lf by wall)',
                 band_txt),
                ('J-mold (metal', j_lf, 'around windows and walk doors on metal walls', '')):
            if lf <= 0:
                continue
            qty = self._waste_pcs(lf * 12.0 / piece, waste)
            name = desc.split(' (')[0]
            report.add(self.CAT_EXT, f'{desc}, {piece}" pieces)', qty, 'pcs',
                       f'{lf:.0f} lf {what}, +{waste:.0f}% waste. Profile per '
                       f'supplier.{extra}',
                       display='{q}@' + f'{piece}" {name.lower()} (metal)')

    def _add_door_access(self, report, settings):
        """Stairs / landing / deck / porch / awning lines for every door access the 3D
        view draws, automatic stairs included (t800u)."""
        items = getattr(self, '_run_items', None) or []
        if not any(d.get('type') == 'door' for d in items):
            return
        try:
            import door_access_takeoff as dat
            dat.add_to_report(report, items, settings,
                              self._wall_height_in({}, settings),
                              'pole' if settings.building_type == 'pole_barn' else 'stick')
        except Exception as exc:                      # a take-off must never break on the 3D plan
            report.warnings.append(f'Door access lines skipped: {exc}')

    def _add_overhead_door_trim(self, report, doors, ext_walls, settings):
        """House-path exterior OH jamb/head trim, same as the barn path."""
        waste = float(settings.waste_pct)
        oh_lf = 0.0
        for d in doors or []:
            if self._door_style(d) != 'overhead':
                continue
            if ext_walls and not self._opening_is_exterior(d, ext_walls):
                continue
            ow, oh = self._opening_wh(d, default_h=80)
            oh_lf += (2 * oh + ow) / 12.0
        if oh_lf <= 0:
            return
        report.add(
            self.CAT_EXT, 'Overhead door trim (metal, 10 ft)',
            self._waste_pcs(oh_lf / 10.0, waste), 'pcs',
            f'{oh_lf:.0f} lf overhead door jambs and head, +{waste:.0f}% waste. '
            f'Profile per supplier.')

    def _metal_clad_net_area(self, walls: list[dict], doors: list[dict],
                             windows: list[dict], settings) -> float:
        """Net sqft of the exterior walls set to metal cladding: length times
        height, less the openings on those walls. 0 when no wall is."""
        if not any('cladding' in w for w in walls):
            return 0.0
        ext_ids = {id(w) for w in self._exterior_walls(walls)}
        metal = set()
        area = 0.0
        for w in walls:
            fin = self._wall_finish(w, settings)
            if fin is not None and fin.cladding == 'metal' and id(w) in ext_ids:
                metal.add(id(w))
                area += (self._wall_len_ft(w)
                         * (self._wall_height_in(w, settings)
                            + self._knee_rise_in_on_wall(w)) / 12.0)
        if not metal:
            return 0.0
        for o, dh in [(d, 80) for d in doors] + [(x, 36) for x in windows]:
            if o.get('_unplaced'):
                continue
            host = self._opening_host(o, walls)
            if host is not None and id(host) in metal:
                w_in, h_in = self._opening_wh(o, default_h=dh)
                area -= self._ft(w_in) * self._ft(h_in)
        return max(0.0, area)

    def _color_label(self, hexcode) -> str:
        from metal_palette import color_name
        if not hexcode:
            return 'color not set'
        return color_name(hexcode) or str(hexcode)


    # House metal-siding nailers (cq-gc1): 2x4 laid flat at 24" o.c.
    _SIDING_NAILER_SIZE = '2x4'
    _SIDING_NAILER_OC_IN = 24.0

    def _add_metal_siding_nailers(self, report: MaterialReport,
                                  walls: list[dict],
                                  settings: EstimatorSettings) -> None:
        """Horizontal 2x4 flat stringers / furring on exterior metal-clad walls.

        Default (cq-gc1, owner via GC): 2x4 laid flat, 24 in o.c. vertically
        across the wall height, including a row at the bottom and the top so
        the spacing stays at most 24 in
        (rows = ceil(height_in / 24) + 1). Each row is a wall-length run
        broken into the job's stock boards by LumberSchedule.fill_run_best
        (minimum purchased LF, then fewest boards; a 30 ft run buys 30 ft,
        not greedy 16+12+8 = 36 ft). Off-cuts are the waste; no extra 10%
        is added (the fill_run convention for continuous lumber runs). The metal-panel 10% rule
        applies to panels, not this lumber. Only walls with cladding ==
        'metal' get the line; metal wainscot on a vinyl (or other) wall
        does not. Pole barn girts are unchanged (separate path).
        """
        ids = self._metal_clad_ids(walls, settings)
        if not ids:
            return
        # qb-gc3 owner default E (Nov 29 2026 7:24 PM CT, via GC): flat
        # stringers / furring go on metal siding only, and not when the walls
        # are sheathed with OSB (the OSB holds the metal screws).
        if any(str(ln.description).startswith('7/16" OSB wall sheathing')
               for ln in report.lines):
            return
        sched = LumberSchedule(getattr(settings, 'stock_lengths_ft', None))
        oc = self._SIDING_NAILER_OC_IN
        counts: dict[int, int] = {}
        n_walls = 0
        total_rows = 0
        total_lf = 0.0
        for w in walls:
            if id(w) not in ids:
                continue
            lf = self._wall_len_ft(w)
            if lf <= 0:
                continue
            h_in = self._wall_height_in(w, settings)
            rows = max(2, int(ceil_qty(h_in / oc - 1e-9)) + 1)
            n_walls += 1
            total_rows += rows
            total_lf += rows * lf
            for _ in range(rows):
                for stock, cnt in sched.fill_run_best(lf).items():
                    counts[stock] = counts.get(stock, 0) + cnt
        if not counts:
            return
        size = self._SIDING_NAILER_SIZE
        for stock_len, count in sorted(counts.items()):
            report.add(
                self.CAT_EXT,
                f"{size} flat stringer / furring × {stock_len}'",
                count, 'pcs',
                f'{n_walls} metal-clad exterior wall(s), {total_rows} rows of '
                f'{size} laid flat at 24" o.c. (top and bottom included so '
                f'spacing stays at most 24"). Wall-length runs in stock '
                f'boards; off-cuts are the waste, no extra 10% (lumber '
                f'fill_run_best, min LF then fewest boards). {total_lf:.0f} lf net.')

    def _calc_wall_finish(self, report: MaterialReport, walls: list[dict],
                          settings: EstimatorSettings, rooms=None, roofs=None):
        """Metal wall panels, metal wainscot and stone wainscot from the
        port1 wall keys (cladding, color, wainscot, wainscot_height_in,
        wainscot_color, stone_style). Nothing on a wall without those keys.

        Panels are 3 ft cover like the pole barn wall metal, one run per
        wall, listed count@inches by color. Wall metal is cut to the exact
        wall height (owner Nov 28 2026 12:00 PM CT); a wainscot on the same
        wall shortens that cut by the wainscot height. Gable-end metal uses
        the barn rule: each sheet is ordered full length to its high point
        (eave panel plus that sheet's rise) plus 2 spare eave-length sheets,
        no 10% on those wall-sheet counts. Eave metal and wainscot keep the
        owner's 10% waste, rounded up. Stone is sqft + 10%, rounded up."""
        if not any(k in w for w in walls for k in self._FINISH_KEYS):
            return
        self._add_metal_siding_nailers(report, walls, settings)
        from metal_palette import CLADDING, STONE_STYLES
        ext_ids = {id(w) for w in self._exterior_walls(walls)}
        cover = self._CLAD_PANEL_COVER_FT
        clad: dict = {}          # (color, panel in) -> [net panels, lf]
        gable_clad: dict = {}    # (color, eave_in, high_in) -> [pcs, lf]
        gable_eave_ins: list = []
        wain: dict = {}
        stone: dict = {}         # style label -> [sqft, lf]
        wain_trim_lf = 0.0
        not_priced: dict = {}
        interior_clad = 0
        pitch = float(getattr(settings, 'roof_pitch', 0) or 0)
        for w in walls:
            fin = self._wall_finish(w, settings)
            if fin is None:
                continue
            lf = self._wall_len_ft(w)
            if lf <= 0:
                continue
            if fin.cladding == 'metal':
                if id(w) in ext_ids:
                    h_in = (self._wall_height_in(w, settings)
                            + self._knee_rise_in_on_wall(w))
                    wain_in = 0.0
                    if fin.wainscot in ('metal', 'stone'):
                        wain_in = float(fin.wainscot_height_in or 0)
                    eave_in = int(ceil_qty(h_in - wain_in - 1e-9))
                    color = self._color_label(fin.color)
                    if eave_in > 0:
                        if (rooms is not None
                                and self._is_gable_end_wall(
                                    w, rooms, settings, roofs)):
                            g_t, g_pitch = self._gable_wall_ridge(
                                w, rooms, roofs, settings)
                            for rise in self._gable_panel_rises_in(
                                    lf, g_pitch or pitch, cover, g_t):
                                high = eave_in + rise
                                key = (color, eave_in, high)
                                row = gable_clad.setdefault(key, [0, 0.0])
                                row[0] += 1
                                row[1] += cover
                            gable_eave_ins.append(eave_in)
                        else:
                            key = (color, eave_in)
                            row = clad.setdefault(key, [0, 0.0])
                            row[0] += max(1, ceil_qty(lf / cover - 1e-9))
                            row[1] += lf
                else:
                    interior_clad += 1
            elif fin.cladding in ('stone', 'concrete', 'plain'):
                not_priced[fin.cladding] = not_priced.get(fin.cladding, 0) + 1
            if fin.wainscot == 'metal':
                h_in = float(fin.wainscot_height_in)
                panel_in = int(ceil_qty(h_in - 1e-9))
                key = (self._color_label(fin.wainscot_color), panel_in)
                row = wain.setdefault(key, [0, 0.0])
                row[0] += max(1, ceil_qty(lf / cover - 1e-9))
                row[1] += lf
                wain_trim_lf += lf
            elif fin.wainscot == 'stone':
                label = STONE_STYLES.get(fin.stone_style, 'style not set')
                row = stone.setdefault(label, [0.0, 0.0])
                row[0] += float(fin.wainscot_height_in) / 12.0 * lf
                row[1] += lf
        pct = self._CLAD_WASTE_PCT
        for (color, panel_in), (net, lf) in sorted(clad.items()):
            qty = self._waste_pcs(net, pct)
            report.add(
                self.CAT_EXT, f'Metal wall panel, {color} ({panel_in}" cut)',
                qty, 'pcs',
                self._rounded_waste_note(
                    f'{lf:.0f} lf of metal-clad wall at {cover:g} ft cover, '
                    f'{panel_in}" panels', net, pct, qty)
                + '. 10% waste is the owner rule (Nov 28, 12:00 PM CT). '
                'Profile per supplier.',
                display='{q}@' + f'{panel_in}" {color} metal panel')
        for (color, eave_in, high_in), (net, lf) in sorted(gable_clad.items()):
            rise_in = high_in - eave_in
            report.add(
                self.CAT_EXT, f'Metal wall panel, {color} ({high_in}" cut)',
                net, 'pcs',
                f'{lf:.0f} lf of gable-end metal at {cover:g} ft cover. '
                f"Full length to the sheet's high point: {eave_in}\" eave "
                f'panel + {rise_in}" gable rise ({int(pitch)}/12). Crew cuts '
                f'the rake on site.',
                display='{q}@' + f'{high_in}" {color} metal panel')
        if gable_eave_ins:
            # UX2-4b (owner + GC 2, Dec 12 2026): house metal-clad gables get
            # no spare gable sheets (the pole barn spares stay).
            extra = self._HOUSE_EXTRA_GABLE_SHEETS
            spare_in = max(gable_eave_ins)
            if extra:
                report.add(
                    self.CAT_EXT, f'Metal wall panel, spare ({spare_in}" cut)',
                    extra, 'pcs',
                    'Spares at the eave wall sheet length, in case the metal '
                    "doesn't break where intended",
                    display='{q}@' + f'{spare_in}" spare metal panel')
        for (color, panel_in), (net, lf) in sorted(wain.items()):
            qty = self._waste_pcs(net, pct)
            report.add(
                self.CAT_EXT, f'Metal wainscot panel, {color} ({panel_in}" cut)',
                qty, 'pcs',
                self._rounded_waste_note(
                    f'{lf:.0f} lf of wainscot at {cover:g} ft cover, cut to '
                    f'{panel_in}"', net, pct, qty)
                + '. 10% waste is the owner rule (Nov 28, 12:00 PM CT). Profile per supplier.',
                display='{q}@' + f'{panel_in}" {color} wainscot panel')
        if wain_trim_lf > 0:
            tw = float(settings.waste_pct)
            report.add(
                self.CAT_EXT, 'Wainscot cap trim (metal, 10 ft)',
                self._waste_pcs(wain_trim_lf / 10.0, tw), 'pcs',
                f'{wain_trim_lf:.0f} lf at the top of the metal wainscot, '
                f'+{tw:.0f}% waste. Profile per supplier.')
        for label, (sqft, lf) in sorted(stone.items()):
            qty = int(ceil_qty(sqft * (1 + self._STONE_WASTE_PCT / 100.0) - 1e-9))
            report.add(
                self.CAT_EXT, f'Stone veneer wainscot, {label} (sqft)',
                qty, 'sqft',
                f'{sqft:.0f} sqft ({lf:.0f} lf of wall at the wainscot height), '
                f'+{self._STONE_WASTE_PCT:.0f}% waste, rounded up to a whole '
                f'sqft. 10% waste is the owner rule (Nov 28, 12:00 PM CT).')
        for kind, n in sorted(not_priced.items()):
            msg = (f'{n} wall(s) are set to {CLADDING.get(kind, kind).lower()} '
                   f'cladding, which the list does not price: those walls stay '
                   f'in the building siding. Confirm by hand.')
            if msg not in report.warnings:
                report.warnings.append(msg)
        if interior_clad:
            msg = (f'{interior_clad} interior wall(s) are set to metal '
                   f'cladding. Metal panels are listed for exterior walls only.')
            if msg not in report.warnings:
                report.warnings.append(msg)

    # ── Phase 1.18 — Roofing Materials ───────────────────────────────────────

    @staticmethod
    def _metal_sheets(eave_ft: float, slope_len_in: float) -> tuple[int, int]:
        """Sheets across the eave at 3 ft coverage, and the cut length in inches.

        Length is the sloped eave-to-peak distance plus 1.5 in past the eave.
        The count is exact: a 30 ft eave is 10 sheets, with no waste added.
        """
        if eave_ft <= 0:
            return 0, 0
        count = max(1, ceil_qty(eave_ft / 3.0 - 1e-9))
        # GC-A43: order to the next full inch, never short.
        from takeoff_rules import metal_sheet_cut_in
        length_in = metal_sheet_cut_in(slope_len_in, 1.5)
        return count, length_in

    # Metal roof sheets get 10% waste, rounded up to whole sheets (owner,
    # Nov 28 2026 2:41 AM CT). The per-slope count above stays exact.
    _METAL_ROOF_SHEET_WASTE_PCT = 10.0

    def _add_metal_roof(self, report: MaterialReport, category: str,
                        eave_ft: float, slope_len_in: float, slopes: int,
                        note_extra: str = ''):
        per, length_in = self._metal_sheets(eave_ft, slope_len_in)
        total = per * max(slopes, 1)
        if self._METAL_ROOF_SHEET_WASTE_PCT:
            total = self._waste_pcs(total, self._METAL_ROOF_SHEET_WASTE_PCT)
        if total <= 0 or per <= 0:
            return
        pct = self._METAL_ROOF_SHEET_WASTE_PCT
        plus = f' + {pct:.0f}% waste' if pct else ''
        if slopes > 1:
            slope_txt = f'Order {total} sheets ({slopes} slopes × {per}{plus}).'
        else:
            slope_txt = (f'Order {total} sheets ({per} across {eave_ft:.0f} ft{plus}).'
                         if pct else f'Order {per} sheets across {eave_ft:.0f} ft.')
        note = (
            f'{slope_txt} Each sheet covers 3 ft across a {eave_ft:.0f} ft eave '
            f'and is cut {length_in}" (eave to peak + 1.5").'
        )
        if note_extra:
            note = f'{note} {note_extra}'
        report.add(category, f'Metal roofing ({per}-sheets @ {length_in}")',
                   total, 'sheets', note)

    def _add_metal_roof_faces(self, report: MaterialReport, category: str,
                              faces: list) -> None:
        '''Metal panels for drawn roof faces: (across_ft, slope_len_in) each.
        Panels are 3 ft wide; a face is its across length / 3 ft panels, cut
        to its own slope length. Faces of one cut length are one line, with
        the same 10% sheet waste as the single-roof rule.'''
        by_len: dict = {}
        for across, sl_in in faces:
            per, length_in = self._metal_sheets(across, sl_in)
            if per <= 0:
                continue
            slot = by_len.setdefault(length_in, [0, 0])
            slot[0] += per
            slot[1] += 1
        pct = self._METAL_ROOF_SHEET_WASTE_PCT
        for length_in, (per, n_faces) in sorted(by_len.items()):
            total = self._waste_pcs(per, pct) if pct else per
            plus = f' + {pct:.0f}% waste' if pct else ''
            report.add(category, f'Metal roofing ({per}-sheets @ {length_in}")',
                       total, 'sheets',
                       f'Order {total} sheets ({n_faces} roof faces, {per} panels '
                       f'at 3 ft{plus}) off the drawn roof pieces, cut {length_in}" '
                       f'(eave to peak + 1.5").')

    def _hip_roof_edges(self, rooms: list[dict], settings: EstimatorSettings,
                        roofs=None) -> dict | None:
        """Edges of a hip roof over these rooms, or None for a gable.

        Hip when the framing would frame a hip (_stick_roof_is_hip). Each
        roof mass (house, garage) is a W x L hip, from its drawn roof piece
        when one is drawn: ridge L - W and four hips, each (W/2 + overhang)
        x sqrt(2) in plan, sloped at the hip pitch (as the hip rafters).
        The eave runs all the way round the outline, overhang out: the
        union perimeter + 8 x overhang (a hip has no rakes)."""
        if not rooms or not self._stick_roof_is_hip(settings, roofs):
            return None
        pitch = float(settings.roof_pitch or 0)
        ov = float(settings.rafter_overhang_ft or 0)
        masses = self._roof_masses(rooms, True)
        if not masses:
            boxes = [self._box(r) for r in rooms]
            x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
            masses = [{'x': x0, 'y': y0, 'w': max(b[2] for b in boxes) - x0,
                       'h': max(b[3] for b in boxes) - y0}]
        hip_k = math.sqrt(2.0 + (pitch / 12.0) ** 2)
        ridge_lf = hip_lf = 0.0
        for m in masses:
            a, b = self._ft(m['w']), self._ft(m['h'])
            rf = self._drawn_roof_item([m], roofs)
            if rf is not None:
                bx0, by0, bx1, by1 = self._box(rf)
                if bx1 - bx0 > 12 and by1 - by0 > 12:
                    a, b = (bx1 - bx0) / 12.0, (by1 - by0) / 12.0
            W, L = min(a, b), max(a, b)
            ridge_lf += max(0.0, L - W)
            hip_lf += 4 * (W / 2.0 + ov) * hip_k
        _area, perim, _e = self._rect_union(rooms)
        return {'eave_lf': perim + 8 * ov, 'ridge_lf': ridge_lf, 'hip_lf': hip_lf,
                'masses': len(masses)}

    def _roof_piece_mode(self, rooms, classify, roofs) -> bool:
        """True when the framing goes per drawn piece: one roof mass with two
        or more drawn pieces over it, or a mass (house / garage) that sees
        two or more. Files whose masses each see one piece keep the plan-box
        roofing (ridge cap) as at f101ca4 / B2."""
        if not rooms or not roofs:
            return False
        masses = self._roof_masses(rooms, classify)
        if len(masses) <= 1:
            return len(self._drawn_roof_pieces(rooms, roofs)) >= 2
        return any(len(self._drawn_roof_pieces([m], roofs)) >= 2 for m in masses)

    def _calc_roofing(self, report: MaterialReport,
                      rooms: list[dict],
                      settings: EstimatorSettings, roofs=None,
                      piece_mode: bool | None = None):
        """Roofing over the rooms. Area, eaves, drip edge and vents stay on
        the plan outline (no shared edge counted twice). With two or more
        drawn roof pieces the ridge cap is the sum of the pieces' own ridges
        (and hips), like the framing (GC-check-INTEG roof-on: kyle2's ridge
        cap was the 120 ft plan box)."""
        cap = None
        metrics = None
        pieces = self._drawn_roof_pieces(rooms, roofs)
        if piece_mode is None:
            piece_mode = len(pieces) >= 2
        if piece_mode and len(pieces) >= 2:
            geoms = self._roof_piece_geoms(pieces, [])
            metrics = self._piece_roofing_metrics(geoms, settings)
            ridge_lf = hip_lf = 0.0
            for g in geoms:
                rf = g['rf']
                sp = self._piece_settings(settings, rf)
                ov = float(sp.rafter_overhang_ft or 0)
                box = {'type': 'room', 'x': g['x0'], 'y': g['y0'],
                       'w': g['x1'] - g['x0'], 'h': g['y1'] - g['y0']}
                hp = self._hip_roof_edges([box], sp, [rf])
                if hp is not None:
                    ridge_lf += hp['ridge_lf']
                    hip_lf += hp['hip_lf']
                else:
                    rdg = str(rf.get('ridge') or '').lower()
                    w, h = box['w'] / 12.0, box['h'] / 12.0
                    if rdg not in ('x', 'y'):
                        rdg = 'y' if self.ridge_along_y(w, h) else 'x'
                    e = g['ext']
                    if rdg == 'x':
                        ridge_lf += w + ov * (e['x0'] + e['x1'])
                    else:
                        ridge_lf += h + ov * (e['y0'] + e['y1'])
            cap = (ridge_lf, hip_lf)
        self._calc_roofing_one(report, rooms, settings, roofs=roofs,
                               cap=cap, metrics=metrics)

    def _piece_roofing_metrics(self, geoms, settings) -> dict:
        """Area, eaves, drip perimeter and attic of the clipped pieces,
        the same plan and slope the sheathing uses (GC-check-INTEG-27c34f1 #1)."""
        area = eaves = perim = attic = 0.0
        has_rakes = False
        all_hip = True
        metal = []              # (across_ft, slope_len_in) per roof face
        for g in geoms:
            rf = g['rf']
            sp = self._piece_settings(settings, rf)
            ov = float(sp.rafter_overhang_ft or 0)
            pitch = float(sp.roof_pitch or 0)
            slope = math.sqrt(1 + (pitch / 12.0) ** 2)
            ed = self._piece_edges(g, ov)
            p_area, _geo, p_sides = self._piece_slope_area(g, sp, ed)
            area += p_area
            attic += ed['w'] * ed['h']
            hip = self._stick_roof_is_hip(sp, [rf])
            if hip:
                # Four faces at one pitch. A long face is a trapezoid (eave
                # E, ridge L - W) and an end face a triangle: the panels are
                # cut from coil, so the sheet count is the face's sloped
                # footage at its longest cut (across = mean width).
                e = g['ext']
                w_ft, h_ft = ed['w'], ed['h']
                W, L = min(w_ft, h_ft), max(w_ft, h_ft)
                long_x = w_ft >= h_ft
                for side in ('y0', 'y1', 'x0', 'x1'):
                    across = ((w_ft + ov * (e['x0'] + e['x1']))
                              if side in ('y0', 'y1')
                              else (h_ft + ov * (e['y0'] + e['y1'])))
                    is_long = (side in ('y0', 'y1')) == long_x
                    ridge_len = max(0.0, L - W) if is_long else 0.0
                    run = W / 2.0 + ov * int(bool(e[side]))
                    mean_w = (across + ridge_len) / 2.0
                    metal.append((mean_w, run * slope * 12.0))
            else:
                metal.extend((cross, sl_in) for _pl, _fc, cross, sl_in in p_sides)
            rdg = str(rf.get('ridge') or '').lower()
            if rdg not in ('x', 'y'):
                rdg = 'y' if (hip and ed['w'] <= ed['h']) or (
                    not hip and self.ridge_along_y(ed['w'], ed['h'])) else 'x'
            if hip:
                ev = sum(ed['runs'].values())
                eaves += ev
                perim += ev
            else:
                all_hip = False
                eave_sides = ('y0', 'y1') if rdg == 'x' else ('x0', 'x1')
                rake_sides = ('x0', 'x1') if rdg == 'x' else ('y0', 'y1')
                ev = sum(ed['runs'][sd] for sd in eave_sides if sd in ed['runs'])
                rv = sum(ed['runs'][sd] for sd in rake_sides if sd in ed['runs'])
                eaves += ev
                perim += ev + rv
                if rv:
                    has_rakes = True
        return {'area': area, 'eaves_lf': eaves, 'perim_lf': perim,
                'attic': attic, 'has_rakes': has_rakes, 'all_hip': all_hip,
                'metal': metal}

    def _calc_roofing_one(self, report: MaterialReport,
                          rooms: list[dict],
                          settings: EstimatorSettings, roofs=None,
                          cap: tuple[float, float] | None = None,
                          metrics: dict | None = None):
        if not rooms:
            return

        from code_tables import rafter_length
        pitch  = settings.roof_pitch
        ov_ft  = settings.rafter_overhang_ft
        waste  = settings.waste_pct

        # Same axes as the framing takeoff: span the width, eave along the depth.
        span_ft, eave_ft = self._plan_span(rooms)
        bldg_w_ft, bldg_l_ft = span_ft, eave_ft

        run_ft        = span_ft / 2.0
        rafter_len_ft = rafter_length(run_ft, pitch, ov_ft * 12.0)
        roof_area     = rafter_len_ft * (eave_ft + 2 * ov_ft) * 2   # both slopes, with rakes

        rtype = roof_material_of(settings)
        perimeter_lf = (eave_ft + span_ft) * 2 + 4 * ov_ft
        # A gable has two eaves. A hip breaks all four sides.
        if getattr(settings, 'truss_type', '') == 'hip':
            eaves_lf = (eave_ft + span_ft) * 2
        else:
            eaves_lf = eave_ft * 2
        attic_sqft = span_ft * eave_ft
        # Several roofed rooms (house plus garage, an L): roof the outline.
        # Plan area grows by the overhang on every side, times the slope.
        u_area, u_perim, _edges = self._rect_union(rooms)
        if len(rooms) > 1 and u_area > 0 and abs(u_area - attic_sqft) > 0.5:
            slope = math.sqrt(1 + (pitch / 12.0) ** 2)
            roof_area = (u_area + u_perim * ov_ft + 4 * ov_ft * ov_ft) * slope
            perimeter_lf = u_perim + 4 * ov_ft
            if getattr(settings, 'truss_type', '') == 'hip':
                eaves_lf = u_perim
            attic_sqft = u_area
        # Hip roof (GC item 15): eaves all round, no rakes, and the ridge cap
        # runs the ridge plus the four hips of every roof mass.
        hip = self._hip_roof_edges(rooms, settings, roofs)
        if hip is not None:
            eaves_lf = perimeter_lf = hip['eave_lf']
        if metrics:
            # Drawn pieces: the same clipped area and exterior edges as the
            # sheathing, not the room outline (GC-check-INTEG-27c34f1 #1).
            roof_area = metrics['area']
            eaves_lf = metrics['eaves_lf']
            perimeter_lf = metrics['perim_lf']
            attic_sqft = metrics['attic']
            if metrics.get('all_hip'):
                hip = hip or {'eave_lf': eaves_lf, 'ridge_lf': 0.0, 'hip_lf': 0.0}
            else:
                hip = None  # drip / starter follow the pieces (eaves + rakes)
        adj_roof      = self._waste(roof_area, waste)
        squares       = ceil_qty(adj_roof / 100)
        report.add(self.CAT_ROOFING, 'Synthetic roof underlayment (400 sqft roll)',
                   max(1, ceil_qty(roof_area / 400)), 'rolls',
                   f'{roof_area:.0f} sqft roof area')
        drip_lf = perimeter_lf
        if hip is None and getattr(settings, 'truss_type', '') != 'hip':
            # GC-A26: rakes along the slope, as the subfascia line uses
            # (2024 IRC R905.2.8.5: drip edge at eaves and rakes).
            slope_f = math.sqrt(1 + (pitch / 12.0) ** 2)
            plan_rakes = perimeter_lf - eaves_lf - 4 * ov_ft
            if plan_rakes > 0:
                drip_lf = (eaves_lf + 4 * ov_ft) + (plan_rakes + 4 * ov_ft) * slope_f
        report.add(self.CAT_ROOFING, 'Drip edge (10 ft section)',
                   self._waste_pcs(drip_lf / 10, waste), 'each',
                   f'{drip_lf:.0f} lf '
                   + ('eaves (hip, no rakes)' if hip is not None else
                      'eaves + rakes along the slope (2024 IRC R905.2.8.5)')
                   + f' + {waste:.0f}% waste')

        if rtype == 'shingles':
            report.add(self.CAT_ROOFING,
                       'Architectural shingles (bundle, 33 sqft)',
                       squares * 3, 'bundles',
                       f'{roof_area:.0f} sqft roof area + {waste:.0f}% waste')
            report.add(self.CAT_ROOFING, 'Starter strip shingle (bundle ≈ 100 lf)',
                       max(1, self._waste_pcs(eaves_lf / 100, waste)), 'bundles',
                       f'Along the eaves + {waste:.0f}% waste')
            # Ridge cap: 1 bundle per 35 lf of ridge (and hips on a hip roof)
            if cap is not None:
                cap_lf = cap[0] + cap[1]
                cap_note = (f'{cap[0]:.0f} lf ridge'
                            + (f' + {cap[1]:.0f} lf hips' if cap[1] else '')
                            + f' + {waste:.0f}% waste')
            elif hip is not None:
                cap_lf = hip['ridge_lf'] + hip['hip_lf']
                cap_note = (f'{hip["ridge_lf"]:.0f} lf ridge + {hip["hip_lf"]:.0f} lf hips '
                            f'+ {waste:.0f}% waste')
            else:
                cap_lf = eave_ft + 2 * ov_ft
                cap_note = f'{cap_lf:.0f} lf ridge + {waste:.0f}% waste'
            report.add(self.CAT_ROOFING, 'Ridge cap shingles (bundle ≈ 35 lf)',
                       max(1, self._waste_pcs(cap_lf / 35, waste)), 'bundles',
                       cap_note)
            # Roofing nails: 2 lbs per square
            report.add(self.CAT_ROOFING, 'Roofing nails 1-3/4" (5 lb box)',
                       ceil_qty(squares * 2 / 5), 'boxes',
                       '2 lbs per square')
        else:  # metal — 3 ft coverage across the eave
            # Run is wall to fascia. The extra 1.5 in is panel past that fascia,
            # on top of the framing overhang already in the run.
            mono = settings.truss_type == 'mono'
            if mono:
                sheet_run = span_ft + ov_ft
                slopes = 1
            else:
                sheet_run = span_ft / 2.0 + ov_ft
                slopes = 2
            slope_in = sheet_run * math.sqrt(1 + (pitch / 12) ** 2) * 12.0
            if metrics and metrics.get('metal'):
                # Drawn pieces: panels off each roof face, like the shingles
                # (GC-check-INTEG-28a4434 D).
                self._add_metal_roof_faces(report, self.CAT_ROOFING,
                                           metrics['metal'])
            else:
                self._add_metal_roof(report, self.CAT_ROOFING, eave_ft, slope_in, slopes)
            # qb-gc3 fix 4: ridge cap, closures and boxed screws, the same
            # rules as the pole barn path (pieces + the job waste; profiles
            # per supplier). A mono roof has no ridge.
            if not mono:
                if cap is not None:
                    cap_lf = cap[0] + cap[1]
                    cap_txt = (f'{cap[0]:.0f} lf ridge'
                               + (f' + {cap[1]:.0f} lf hips' if cap[1] else '')
                               )
                elif hip is not None:
                    cap_lf = hip['ridge_lf'] + hip['hip_lf']
                    cap_txt = (f'{hip["ridge_lf"]:.0f} lf ridge + '
                               f'{hip["hip_lf"]:.0f} lf hips')
                else:
                    cap_lf = eave_ft + 2 * ov_ft
                    cap_txt = f'{cap_lf:.0f} lf ridge'
                report.add(self.CAT_ROOFING, 'Ridge cap (metal, 10 ft)',
                           self._waste_pcs(cap_lf / 10.0, waste), 'pcs',
                           f'{cap_txt}, +{waste:.0f}% waste. Profile per supplier.')
            report.add(self.CAT_ROOFING, 'Inside closure strip (eave, 3 ft)',
                       self._waste_pcs(eaves_lf / 3.0, waste), 'pcs',
                       f'{eaves_lf:.0f} lf eaves, +{waste:.0f}% waste. '
                       f'Profile per supplier.',
                       display='{q}-inside closures (eave)')
            if not mono:
                report.add(self.CAT_ROOFING, 'Outside closure strip (ridge, 3 ft)',
                           self._waste_pcs(2 * cap_lf / 3.0, waste), 'pcs',
                           f'{2 * cap_lf:.0f} lf, ridge both sides, +{waste:.0f}% '
                           f'waste. Profile per supplier.',
                           display='{q}-outside closures (ridge)')
            report.add(self.CAT_ROOFING,
                       'Metal roofing screws w/ neoprene washer (250-ct box)',
                       int(ceil_qty(roof_area / 150)), 'boxes',
                       f'{roof_area:.0f} sqft roof, ~1 screw per sqft, boxed by '
                       f'the pole barn rule (1 box of 250 per 150 sqft)',
                       display='{q} boxes of 250 metal roofing screws w/ neoprene washer')

        if not getattr(settings, 'include_roof_extras', True):
            return        # GC F3/F4: vents + ice barrier off (rules wait on B3 / owner)

        # GC-A09 (B3): ice barrier is an owner call; default OFF on every
        # type (house, garage, shed alike) until the owner rules. When on,
        # 2024 IRC R905.1.2: eave to 24 in inside the wall line along the
        # slope, 36 in rolls, eaves only (not the rakes).
        import takeoff_rules as _tr
        # GC B3 (10:29): R905.1.2 exception, detached unconditioned garage /
        # shed (and the other accessory types) never list it, toggle or not.
        if (bool(getattr(settings, 'include_ice_barrier', False))
                and not _tr.ice_barrier_exempt(
                    getattr(settings, 'building_type', ''),
                    attached=bool(getattr(settings, 'attached_structure', False)))):
            self._add_ice_barrier(report, self.CAT_ROOFING, eaves_lf, ov_ft, pitch)

        # OWNER6 (GC item 7): R806.1 ventilation is for an enclosed attic,
        # i.e. a ceiling under the roof (ceiling joists or a ceiling board).
        # An open truss shed or barn has no attic and lists no roof vent.
        if not getattr(self, '_enclosed_attic', True):
            return

        # GC-A05: net free area 1/150 of the attic (2024 IRC R806.2; the
        # 1/300 exception is CZ 6-8 with a ceiling retarder only). Exhaust
        # counted by the vent label; intake half in the vented soffit.
        import takeoff_rules as _tr
        need = _tr.attic_vent_nfa_sqin(attic_sqft)
        v_nfa = float(getattr(settings, 'roof_vent_nfa_sqin', 0)
                      or _tr.ROOF_STATIC_VENT_NFA_SQIN_DEFAULT)
        report.add(self.CAT_ROOFING, 'Roof vent (static or ridge vent)',
                   max(1, ceil_qty(need / 2.0 / v_nfa - 1e-9)), 'each',
                   f'{attic_sqft:.0f} sqft attic: {need:.0f} sq in net free area at 1/150 '
                   f'({_tr.ED} R806.2); half ({need / 2:.0f} sq in) as upper exhaust at '
                   f'{v_nfa:g} sq in per static vent (label value; a ridge vent at its '
                   f'label sq in per lf is the alternative), half as soffit intake')

    def _has_ceiling_listed(self, report) -> bool:
        """OWNER6: True when the list so far carries a ceiling under the
        roof (ceiling joists, a ceiling board line or attic insulation), the
        enclosed attic that R806.1 ventilates."""
        for ln in report.lines:
            d = (ln.description or '').lower()
            if 'ceiling joist' in d or 'attic insulation' in d or 'ceiling beam' in d:
                return True
            if ln.category == self.CAT_DW and 'ceiling' in (
                    d + ' ' + (ln.notes or '').lower()):
                return True
        return False

    def _add_ice_barrier(self, report, cat, eaves_lf, ov_ft, pitch) -> None:
        """2024 IRC R905.1.2 ice barrier line: 36 in courses from the eave
        edge to 24 in inside the exterior wall line, along the slope, eaves
        only. One calc for houses and (B3 GC 12:00) attached or heated
        shingled pole barns."""
        import takeoff_rules as _tr
        ice_courses = _tr.ice_barrier_courses(float(ov_ft or 0) * 12.0, pitch)
        ice_sqft = eaves_lf * 3 * ice_courses
        report.add(cat, 'Ice & water shield (225 sqft roll)',
                   max(1, ceil_qty(ice_sqft / 225)), 'rolls',
                   f'{ice_courses} x 36 in course(s) up from {eaves_lf:.0f} lf of eaves: '
                   f'eave edge to 24 in inside the wall line ({_T.cite("ice_barrier")})')

    # ── Phase 1.19 — Interior Trim ────────────────────────────────────────────

    def _calc_interior_trim(self, report: MaterialReport,
                            rooms: list[dict],
                            doors: list[dict],
                            windows: list[dict],
                            settings: EstimatorSettings,
                            cased: list[dict] | tuple = (),
                            walls: list[dict] | tuple = (),
                            garage: bool = False):
        ext_flags = self._exterior_door_flags(list(doors), list(walls), garage)
        # Baseboard: room perimeter minus door widths
        total_perim_lf = sum(
            2 * (self._ft(r['w']) + self._ft(r['h'])) for r in rooms
        )
        # Both faces of every partition standing inside a finished room
        # (the room outline already carries walls on its edges; GC item 18).
        part_lf = 2 * self._partition_lf_in_rooms(rooms, walls)
        total_perim_lf += part_lf
        # A door breaks the base on each face it has: an interior door both
        # faces, an exterior door the inside face only.
        door_openings_lf = sum((1 if ext else 2) * float(d.get('width', 36) or 36) / 12
                               for d, ext in zip(doors, ext_flags))
        # A cased opening breaks the baseboard on both faces (CQ r6).
        door_openings_lf += sum(2 * _cased_wh(c)[0] / 12 for c in cased)
        base_lf = max(0, total_perim_lf - door_openings_lf)
        base_note = (f'{base_lf:.0f} lf (room perimeters'
                     + (f' + {part_lf:.0f} lf partition faces' if part_lf else '')
                     + ' minus doors)')

        # Trim waste (GC item 20 / N6): settings.waste_pct on every trim
        # line, after the lineal feet.
        waste = float(settings.waste_pct)
        report.add(self.CAT_TRIM, 'Baseboard (3.5", 16 ft length)',
                   self._waste_pcs(base_lf / 16, waste), 'each',
                   f'{base_note}, +{waste:.0f}% waste')
        report.add(self.CAT_TRIM, 'Base shoe molding (16 ft length)',
                   self._waste_pcs(base_lf / 16, waste), 'each',
                   f'{base_lf:.0f} lf, +{waste:.0f}% waste')

        # Door casing per face: 2 legs (door height + 2") and a head (width
        # + 5"). Interior doors are cased both faces; an exterior door only
        # inside, the outside is the unit's brickmould (GC item 16).
        door_casing_lf = 0.0
        # An overhead door has no interior casing (qb-port1); every other
        # door is cased as before.
        cased_doors = [(d, ext) for d, ext in zip(doors, ext_flags)
                       if self._door_style(d) != 'overhead']
        if cased_doors:
            n_ext = sum(ext for _d, ext in cased_doors)
            for d, ext in cased_doors:
                w_in, h_in = self._opening_wh(d, default_h=80)
                door_casing_lf += (1 if ext else 2) * (2 * (h_in + 2) + w_in + 5) / 12.0
            report.add(self.CAT_TRIM, 'Door casing (16 ft length)',
                       self._waste_pcs(door_casing_lf / 16, waste), 'each',
                       f'{door_casing_lf:.0f} lf: {len(cased_doors) - n_ext} interior doors both '
                       f'faces + {n_ext} exterior doors inside face, 2 legs + head, '
                       f'+{waste:.0f}% waste')
            # Threshold on exterior doors only (GC item 17); not on an
            # open passage.
            n_thr = sum(ext for d, ext in cased_doors if self._door_hardware(d))
            if n_thr:
                report.add(self.CAT_TRIM, 'Door threshold / sill',
                           n_thr, 'each', f'{n_thr} exterior doors')

        # Window casing: ~10 lf per window (4 sides)
        if windows:
            win_casing_lf = len(windows) * 10
            report.add(self.CAT_TRIM, 'Window casing (16 ft length)',
                       self._waste_pcs(win_casing_lf / 16, waste), 'each',
                       f'{len(windows)} windows × 10 lf each, +{waste:.0f}% waste')
            report.add(self.CAT_TRIM, 'Window stool & apron (8 ft length)',
                       len(windows), 'each')

        # Cased openings: casing both faces (2 legs + head each face) and a
        # flat jamb lining the wall thickness wide (2 legs + head).
        cased_lf = 0.0
        if cased:
            jamb_lf = 0.0
            widest = 0.0
            for c in cased:
                w, h, t = _cased_wh(c)
                cased_lf += 2 * (2 * (h + 2.5) + (w + 5.0)) / 12.0
                jamb_lf += (2 * h + w) / 12.0
                widest = max(widest, t)
            report.add(self.CAT_TRIM, 'Cased opening casing (16 ft length)',
                       self._waste_pcs(cased_lf / 16, waste), 'each',
                       f'{len(cased)} cased openings, {cased_lf:.0f} lf: both faces, '
                       f'2 legs + head each (no door), +{waste:.0f}% waste')
            report.add(self.CAT_TRIM, f'Cased opening flat jamb {widest:g}" wide (16 ft length)',
                       self._waste_pcs(jamb_lf / 16, waste), 'each',
                       f'{jamb_lf:.0f} lf: 2 legs + head per opening, '
                       f'wall thickness {widest:g}", +{waste:.0f}% waste')
            cased_lf += jamb_lf

        # Trim nails / finish nails
        total_trim_lf = base_lf + door_casing_lf + (len(windows) * 10 if windows else 0)
        total_trim_lf += cased_lf
        report.add(self.CAT_TRIM, 'Finish nails 2" (1 lb box)',
                   max(1, ceil_qty(total_trim_lf / 200)), 'lbs',
                   '~1 lb per 200 lf of trim')
        report.add(self.CAT_TRIM, 'Interior caulk (10 oz tube)',
                   max(1, ceil_qty(total_trim_lf / 50)), 'each',
                   '1 tube per 50 lf of trim joints')
        report.add(self.CAT_TRIM, 'Trim paint / wood filler',
                   1, 'allowance')

    # ── Phase 1.20 — Plumbing Rough-In ───────────────────────────────────────

    def _calc_plumbing_stub(self, report: MaterialReport,
                            rooms: list[dict],
                            settings: EstimatorSettings,
                            fixtures: list[dict] | None = None):
        total_sqft = self._floor_area(rooms)
        if total_sqft <= 0:
            return
        # A room named Bath, Powder, WC... is a bathroom. Else count drawn
        # toilets. Else (qb-gc3 fix 2) one bathroom allowance, flagged: the
        # old 1-per-200-sqft guess bought 6 tubs on a plain 30x40.
        named = sum(1 for r in rooms
                    if self._has_word(r.get('label', ''), self._BATH_WORDS))
        toilets = sum(1 for f in (fixtures or [])
                      if 'toilet' in str(f.get('fixture_type', '')).lower()
                      or str(f.get('fixture_type', '')).lower().startswith('p_wc'))
        # A drawn toilet already takes off its own closet flange (fixture
        # list). The allowance flange is only for toilets nobody drew.
        drawn_flanges = 0.0
        for f in (fixtures or []):
            for comp in FIXTURE_MATERIALS.get(f.get('fixture_type'), []) or []:
                if 'flange' in str(comp[1]).lower():
                    drawn_flanges += float(comp[2])
        undrawn = ''
        if named:
            bath_count = named
        elif toilets:
            bath_count = toilets
        else:
            bath_count = 1
            undrawn = ('; no bathroom drawn or named, so 1 bathroom allowance. '
                       'Draw or name the bathrooms for a real count')
            msg = ('Plumbing: no bathroom is drawn or named; the plumbing '
                   'allowance is for 1 bathroom.')
            if msg not in report.warnings:
                report.warnings.append(msg)

        def add(desc, qty, unit, notes=''):
            report.add(self.CAT_PLUMB, f'Allowance — {desc}', qty, unit, notes)

        add('ABS/PVC drain pipe 3" (10 ft length)',
            ceil_qty(bath_count * 30 / 10), 'each',
            f'~30 lf per bathroom ({bath_count} bath est.{undrawn})')
        house = settings.building_type == 'building'
        ftypes = [str(f.get('fixture_type', '')).lower() for f in (fixtures or [])]
        if house:
            n_st = self._stories_count(settings)
            xs = [r.get('x', 0) for r in rooms] + [r.get('x', 0) + r.get('w', 0) for r in rooms]
            ys = [r.get('y', 0) for r in rooms] + [r.get('y', 0) + r.get('h', 0) for r in rooms]
            long_ft = self._ft(max(max(xs) - min(xs), max(ys) - min(ys))) if rooms else 30.0
            # Kitchen sink, laundry, and a tub/shower per bath on 2" branches;
            # a lav per bath on 1-1/2".
            add('2" PVC DWV pipe (10 ft length)',
                ceil_qty((15 + 15 + 10 * bath_count) / 10), 'each',
                'Kitchen 15 lf + laundry 15 lf + 10 lf per tub/shower')
            add('1-1/2" PVC DWV pipe (10 ft length)',
                ceil_qty(10 * bath_count / 10), 'each', '10 lf per lavatory')
            stack = n_st * (settings.ceiling_ht_ft + 1) + 4
            add('2" PVC vent pipe (10 ft length)',
                ceil_qty((stack + 10 * bath_count) / 10), 'each',
                f'Vent stack {stack:.0f} lf through the roof + 10 lf per bath')
            add('Roof vent pipe flashing boot', max(1, bath_count), 'each',
                '1 per vent stack')
            add('4" PVC SDR-35 building sewer (10 ft length)', 5, 'each',
                '50 lf to the street tap or septic tank; adjust on site')
            add('4" sewer cleanout + fittings', 1, 'each', 'At the house wall')
            # Supply: hot + cold home runs per outlet; 3/4" trunk.
            outlets = bath_count * 5 + 2 + 2 + 2 + 2
            pex_lf = outlets * ceil_qty(long_ft / 2 + settings.ceiling_ht_ft)
            add('PEX supply line 1/2" (100 ft roll)',
                ceil_qty(pex_lf / 100), 'rolls',
                f'{outlets} outlets (per bath toilet, lav, tub; kitchen, laundry, '
                f'water heater, 2 hose bibs) × {pex_lf // outlets} lf')
            add('PEX supply line 3/4" trunk (100 ft roll)',
                ceil_qty((2 * long_ft + 10) / 100), 'rolls',
                f'Hot + cold trunk the length of the house ({long_ft:.0f} ft)')
            tubs = sum(1 for t in ftypes if 'tub' in t or 'shower' in t)
            if bath_count - tubs > 0:
                add('Tub/shower 60" with valve + trim', bath_count - tubs, 'each',
                    '1 per bath not drawn')
            lavs = sum(1 for t in ftypes if t.startswith('vanity') or 'lav' in t)
            if bath_count - lavs > 0:
                add('Lavatory sink + faucet + drain', bath_count - lavs, 'each',
                    '1 per bath not drawn')
        else:
            add('PEX supply line 1/2" (100 ft roll)',
                ceil_qty(bath_count * 50 / 100), 'rolls',
                f'~50 lf per bathroom')
        add('PVC drain fittings kit',
            bath_count, 'each', 'Elbows, tees, couplings per bathroom')
        add('PEX crimp fitting kit',
            bath_count, 'each')
        add('P-trap 1-1/2" (per sink)',
            bath_count, 'each')
        if drawn_flanges <= 0:
            add('Toilet flange 3" PVC',
                bath_count, 'each')
        add('Water heater stub-out kit',
            1, 'each')
        add('Shutoff valve 1/2" (angle stop)',
            bath_count * 2, 'each', '2 per bathroom (hot + cold)')
        add('Main shutoff valve 3/4"',
            1, 'each')

    # ── Phase 1.21 — HVAC Rough-In ───────────────────────────────────────────

    def _supply_registers(self, rooms: list[dict]) -> int:
        """SUPPLY_REGISTER_RULE: 1 per room, +1 for each full 200 sqft over
        the first 200; a kitchen gets 1 more (cooking load); every room,
        bath and kitchen included, gets at least 1."""
        n = 0
        for r in rooms or []:
            x0, y0, x1, y1 = self._box(r)
            sf = max(0.0, (x1 - x0) * (y1 - y0) / 144.0)
            k = max(1, ceil_qty(sf / 200.0 - 1e-9))
            if self._has_word(str(r.get('label', '') or ''), ('kitchen',)):
                k += 1
            n += k
        return max(1, n)

    def _calc_hvac_stub(self, report: MaterialReport,
                        rooms: list[dict],
                        settings: EstimatorSettings):
        total_sqft = self._floor_area(rooms)
        if total_sqft <= 0:
            return

        room_count = max(1, len(rooms))
        ht         = settings.ceiling_ht_ft
        # Rough duct LF: ceiling height × room count × 2 (supply + return)
        duct_lf    = ceil_qty(ht * room_count * 2)
        # HVAC tonnage: 1 ton per 600 sqft (approx. Manual J simplified)
        tons       = max(1, ceil_qty(total_sqft / 600))

        def add(desc, qty, unit, notes=''):
            report.add(self.CAT_HVAC, f'Allowance — {desc}', qty, unit, notes)

        add('Flexible duct 6" (25 ft section)',
            ceil_qty(duct_lf / 25), 'each',
            f'~{duct_lf} lf supply + return estimate')
        supplies = self._supply_registers(rooms)
        add('Supply register 4"×10" (floor/wall)',
            supplies, 'each', SUPPLY_REGISTER_RULE)
        add('Return air grille 14"×14"',
            max(1, ceil_qty(room_count / 2)), 'each', '1 per 2 rooms')
        add('Duct takeoff collar 6"',
            supplies, 'each', '1 per supply run')
        add(f'HVAC unit ({tons} ton heat pump / split)',
            1, 'each',
            f'{total_sqft:.0f} sqft ÷ 600 sqft/ton = {tons} ton')
        add('Thermostat (programmable)',
            1, 'each')
        add('Plenum / air handler box',
            1, 'each')
        add('Duct insulation wrap (1" fiberglass, 25 ft roll)',
            ceil_qty(duct_lf / 25), 'each')
        add('HVAC disconnect box',
            1, 'each')

    # ── Fixtures → materials takeoff ──────────────────────────────────────────

    def _calc_fixtures(self, report: MaterialReport,
                       fixtures: list[dict],
                       settings: EstimatorSettings):
        """Take off every drawn fixture into its real construction materials.

        Identical component lines are aggregated across all fixtures so the
        list reads cleanly (e.g. one 'Wire connectors' line, not one per box).
        """
        from collections import Counter
        counts = Counter(f.get('fixture_type') for f in fixtures)

        agg: dict = {}
        order: list = []
        for ftype, n in counts.items():
            comps = FIXTURE_MATERIALS.get(ftype)
            if comps is None:
                # Catalog item without an explicit rough-in bill: list the unit
                # itself under its own category.  Pure drawing symbols
                # (annotations, layout templates, floor plans) are not materials.
                label = str(ftype)
                cat = 'Other Fixtures'
                try:
                    from fixtures import FIXTURE_SPECS
                    spec = FIXTURE_SPECS.get(ftype)
                    if spec:
                        label = spec[0]
                        spec_cat = str(spec[1])
                        if (spec_cat.startswith('Layout')
                                or spec_cat.startswith('Floor Plans')
                                or spec_cat == 'Annotation & Symbols'):
                            continue
                        cat = spec_cat
                except Exception:
                    pass
                comps = [(cat, label, 1, 'each', 'Drawn item')]
            for (cat, desc, per, unit, note) in comps:
                key = (cat, desc, unit, note)
                if key not in agg:
                    agg[key] = 0.0
                    order.append(key)
                agg[key] += per * n

        stair_n = counts.get('stairs_straight', 0)
        if stair_n:
            # GC-A35: straight stair from the floor-to-floor rise, risers per
            # 2024 IRC R318.7.5.1, treads = risers - 1; opening framing R502.10.
            from code_checks_irc import story_rise_in
            from takeoff_rules import deck_stair_risers, ED
            rise = story_rise_in(settings)
            n_r = deck_stair_risers(rise)
            fix = {'Stair tread (bullnose)': (n_r - 1,
                    f'{n_r - 1} treads for {n_r} risers ({rise:.1f}" floor to floor, '
                    f'{ED} R318.7.5)'),
                   'Riser board (1x8)': (n_r, f'{n_r} risers @ {rise / n_r:.2f}"'),
                   '2x12 stair stringer': (3, f'Cut {n_r} risers @ {rise / n_r:.2f}" '
                                              f'(max 7-3/4", {ED} R318.7.5.1)')}
            straight = {(c, d, u, nt): per for (c, d, per, u, nt)
                        in FIXTURE_MATERIALS['stairs_straight']}
            new_order, new_agg = [], {}
            for key in order:
                q = agg[key]
                cat, desc, unit, note = key
                if key in straight and desc in fix:
                    per_new, note_new = fix[desc]
                    rest = q - straight[key] * stair_n      # same key from other stairs
                    if rest > 1e-9:
                        new_order.append(key)
                        new_agg[key] = rest
                    key = (cat, desc, unit, note_new)
                    q = per_new * stair_n
                if key not in new_agg:
                    new_order.append(key)
                    new_agg[key] = 0
                new_agg[key] += q
            order, agg = new_order, new_agg
            joist = str(getattr(settings, 'joist_size', '2x10') or '2x10')
            order.append((_FX_STAIR, f'{joist} doubled trimmer joist at stair opening',
                          'each', f'Both sides of the opening ({ED} R502.10)'))
            agg[order[-1]] = 2 * stair_n
            order.append((_FX_STAIR, f'{joist} doubled header joist at stair opening',
                          'each', f'Header over 4 ft is doubled ({ED} R502.10)'))
            agg[order[-1]] = 2 * stair_n
            order.append((_FX_STAIR, 'Face-mount hanger, header and trimmer joists',
                          'each', f'Header-to-trimmer and tail joists ({ED} R502.10)'))
            agg[order[-1]] = 4 * stair_n

        for key in order:
            cat, desc, unit, note = key
            report.add(cat, desc, agg[key], unit, note)

    # ── Open-structure helpers ────────────────────────────────────────────────

    @staticmethod
    def _perimeter_posts(w_ft: float, l_ft: float, spacing_ft: float) -> int:
        """Posts around a rectangle perimeter at spacing (corners always incl.)."""
        sp = spacing_ft if spacing_ft > 0 else 8.0
        per_long  = math.floor(l_ft / sp) + 1
        per_short = math.floor(w_ft / sp) + 1
        return max(4, 2 * per_long + 2 * per_short - 4)

    # ── Pergola (open shade structure) ────────────────────────────────────────

    def _calc_pergola(self, report: MaterialReport,
                      sched: LumberSchedule,
                      sections: list[dict],
                      settings: EstimatorSettings):
        CAT_POST = 'Pergola – Posts & Footings'
        CAT_FRAME = 'Pergola – Beams / Rafters / Slats'
        CAT_HW   = 'Pergola – Hardware & Fasteners'
        CAT_FIN  = 'Pergola – Finish'

        post_sz   = settings.os_post_size
        post_ht   = settings.os_post_height_ft
        post_sp   = settings.os_post_spacing_ft
        beam_sz   = settings.os_beam_size
        raft_sz   = settings.os_rafter_size
        raft_sp   = settings.os_rafter_spacing_in
        slat_sp   = settings.os_slat_spacing_in
        overhang  = 1.0                        # aesthetic overhang each end (ft)
        depth_ft  = self._footing_depth_ft(settings)
        dia_ft    = settings.footing_dia_in / 12.0
        waste     = settings.waste_pct

        total_posts = 0
        beam_lengths:  list[float] = []
        rafter_lengths: list[float] = []
        slat_lengths:  list[float] = []
        rafter_count = 0
        slat_count   = 0

        for sec in sections:
            W = sec.get('width_ft',  settings.building_width_ft)
            L = sec.get('length_ft', settings.building_length_ft)
            total_posts += self._perimeter_posts(W, L, post_sp)

            # Carrier beams run the length on the two long sides, doubled ply
            beam_lengths += [L, L, L, L]           # 2 sides × 2-ply

            # Rafters span the width, spaced along the length
            n_raft = _tr_station_count(L * 12, raft_sp)  # B3: ceil(L/s)+1, 2024 IRC R802.4
            rafter_count += n_raft
            rafter_lengths += [W + 2 * overhang] * n_raft

            # Top shade slats run the length, spaced across the width
            n_slat = math.floor(W * 12 / slat_sp) + 1
            slat_count += n_slat
            slat_lengths += [L + 2 * overhang] * n_slat

        # Posts
        post_stock = sched.round_up(post_ht)
        report.add(CAT_POST, f'{post_sz} pergola post × {post_stock}\'',
                   total_posts, 'pcs',
                   f'{total_posts} posts @ {post_ht:.0f} ft above grade')

        # Concrete pier footings (posts on bases above grade)
        vol_cuft_each = math.pi * (dia_ft / 2) ** 2 * depth_ft
        total_cuft    = vol_cuft_each * total_posts
        report.add(CAT_POST, f'{settings.footing_dia_in}" Sonotube form (4 ft section)',
                   ceil_qty(depth_ft / 4) * total_posts, 'each',
                   f'{total_posts} pier footings')
        report.add(CAT_POST, '80 lb concrete bags',
                   ceil_qty(total_cuft / 0.60), 'bags',
                   f'{total_cuft:.1f} cu ft in {total_posts} footings')

        # Framing lumber
        self._add_lumber_summary(report, sched, CAT_FRAME, f'{beam_sz} beam (2-ply)',
                                 beam_lengths, 'Carrier beams, doubled')
        self._add_lumber_summary(report, sched, CAT_FRAME, f'{raft_sz} rafter',
                                 rafter_lengths,
                                 f'{rafter_count} rafters @ {raft_sp:.0f}" o.c.')
        self._add_lumber_summary(report, sched, CAT_FRAME, '2x2 shade slat',
                                 slat_lengths,
                                 f'{slat_count} slats @ {slat_sp:.0f}" o.c.')

        # Hardware — down to the last screw
        report.add(CAT_HW, 'Simpson post base (w/ standoff)', total_posts, 'each',
                   'Keeps post off concrete')
        report.add(CAT_HW, '5/8" anchor bolt (post base)', total_posts, 'each')
        report.add(CAT_HW, '1/2"×6" carriage bolt (beam-to-post)',
                   total_posts * 2, 'each', '2 per post/beam connection')
        report.add(CAT_HW, 'Hurricane / rafter tie (H1)', rafter_count * 2, 'each',
                   '2 per rafter (both beams)')
        screw_ct = (rafter_count + slat_count) * 4
        report.add(CAT_HW, '3" structural / deck screws',
                   ceil_qty(screw_ct / 100) * 100, 'each',
                   'Rafter + slat attachment, rounded to 100')

        # Finish — protect all the lumber
        lumber_area = sum(beam_lengths) * 0.5 + sum(rafter_lengths) * 0.5 \
                      + sum(slat_lengths) * 0.25
        report.add(CAT_FIN, 'Exterior wood stain / sealer (1 gal)',
                   max(1, ceil_qty(lumber_area / 200)), 'gal',
                   '~200 sqft/gal — coat all members')

    # ── Carport (posts + roof + slab, open sides) ─────────────────────────────

    def _calc_carport(self, report: MaterialReport,
                      sched: LumberSchedule,
                      sections: list[dict],
                      settings: EstimatorSettings):
        CAT_POST = 'Carport – Posts & Footings'
        CAT_FRAME = 'Carport – Roof Framing'
        CAT_ROOF = 'Carport – Roofing'
        CAT_BASE = 'Carport – Slab'
        CAT_HW   = 'Carport – Hardware & Fasteners'

        post_sz  = settings.os_post_size
        post_ht  = settings.os_post_height_ft
        post_sp  = settings.os_post_spacing_ft
        beam_sz  = settings.os_beam_size
        pitch    = settings.roof_pitch
        overhang = settings.rafter_overhang_ft
        raft_sp  = settings.os_rafter_spacing_in
        depth_ft = self._footing_depth_ft(settings)
        dia_ft   = settings.footing_dia_in / 12.0
        slope    = math.sqrt(1 + (pitch / 12) ** 2)

        total_posts = 0
        beam_lengths: list[float] = []
        rafter_lengths: list[float] = []
        rafter_count = 0
        purlin_lf = 0.0
        roof_area = 0.0
        floor_area = 0.0
        ridge_lf = 0.0
        metal_jobs: list[tuple[float, float, int]] = []

        for sec in sections:
            W = sec.get('width_ft',  settings.building_width_ft)
            L = sec.get('length_ft', settings.building_length_ft)
            total_posts += self._perimeter_posts(W, L, post_sp)
            beam_lengths += [L, L, L, L]            # 2 sides × 2-ply carrier
            rlen = (W / 2.0 + overhang) * slope
            n_raft = _tr_station_count(L * 12, raft_sp)  # B3: ceil(L/s)+1, 2024 IRC R802.4
            rafter_count += n_raft * 2              # both slopes (gable)
            rafter_lengths += [rlen] * (n_raft * 2)
            # metal purlins @ 24" o.c. up each slope
            purlin_rows = ceil_qty(rlen / 2) + 1
            purlin_lf += purlin_rows * 2 * (L + 2 * overhang)
            roof_area += rlen * (L + 2 * overhang) * 2
            floor_area += W * L
            ridge_lf += L + 2 * overhang
            # Sheet length slopes the framing overhang; count is the eave / 3.
            sheet_in = (W / 2.0 + overhang) * slope * 12.0
            metal_jobs.append((L, sheet_in, 2))

        # Posts
        post_stock = sched.round_up(post_ht)
        report.add(CAT_POST, f'{post_sz} carport post × {post_stock}\'',
                   total_posts, 'pcs', f'{total_posts} posts @ {post_ht:.0f} ft')
        vol_cuft = math.pi * (dia_ft / 2) ** 2 * depth_ft * total_posts
        report.add(CAT_POST, '80 lb concrete bags (post footings)',
                   ceil_qty(vol_cuft / 0.60), 'bags',
                   f'{total_posts} footings × {depth_ft:.1f} ft deep')

        # Framing
        self._add_lumber_summary(report, sched, CAT_FRAME, f'{beam_sz} beam (2-ply)',
                                 beam_lengths, 'Carrier beams, doubled')
        self._add_lumber_summary(report, sched, CAT_FRAME, '2x8 rafter',
                                 rafter_lengths,
                                 f'{rafter_count} rafters @ {raft_sp:.0f}" o.c.')
        waste = settings.waste_pct
        if roof_material_of(settings) == 'metal':
            self._add_lumber_summary(report, sched, CAT_FRAME, '2x4 purlin',
                                     [8.0] * ceil_qty(purlin_lf / 8),
                                     f'{purlin_lf:.0f} lf roof purlins')
            # Metal roofing: 3 ft sheets, both slopes (sheet waste is added in
            # _add_metal_roof). Metal trim gets the job waste (GC item 20).
            for eave_ft, slope_in, slopes in metal_jobs:
                self._add_metal_roof(report, CAT_ROOF, eave_ft, slope_in, slopes)
            report.add(CAT_ROOF, 'Metal roofing screws w/ washer (250 ct)',
                       ceil_qty(roof_area / 150), 'boxes', '~1 screw/sqft at purlins')
            report.add(CAT_ROOF, 'Ridge cap (metal, 10 ft)',
                       self._waste_pcs(ridge_lf / 10, waste), 'each',
                       f'{ridge_lf:.0f} lf ridge, +{waste:.0f}% waste')
            report.add(CAT_ROOF, 'Foam closure strip (ridge + eave)',
                       ceil_qty(ridge_lf * 2 / 4), 'each')
            report.add(CAT_ROOF, 'Gable / rake + eave trim (10 ft)',
                       self._waste_pcs((ridge_lf * 2) / 10, waste), 'each',
                       f'{ridge_lf * 2:.0f} lf, +{waste:.0f}% waste')
        else:
            # Shingled carport roof: sheathing under the shingles instead of
            # purlins, and no metal panels, closures or trim.
            report.add(CAT_ROOF, '7/16" OSB roof sheathing (4×8)',
                       ceil_qty(self._waste(roof_area, waste) / 32), 'sheets',
                       f'{roof_area:.0f} sqft')
            report.add(CAT_ROOF, 'Synthetic underlayment (400 sqft roll)',
                       max(1, ceil_qty(roof_area / 400)), 'rolls')
            report.add(CAT_ROOF, 'Architectural shingles (bundle, 33 sqft)',
                       ceil_qty(self._waste(roof_area, waste) / 33), 'bundles',
                       f'{roof_area:.0f} sqft + {waste:.0f}% waste')
            report.add(CAT_ROOF, 'Ridge cap shingles (bundle ≈ 35 lf)',
                       max(1, self._waste_pcs(ridge_lf / 35, waste)), 'bundles',
                       f'{ridge_lf:.0f} lf ridge, +{waste:.0f}% waste')
            report.add(CAT_ROOF, 'Roofing nails (5 lb box)',
                       max(1, ceil_qty(roof_area / 100 * 2 / 5)), 'boxes',
                       '2 lbs per square')
            report.add(CAT_ROOF, 'Drip edge (10 ft)',
                       self._waste_pcs((ridge_lf * 2) / 10, waste), 'each',
                       f'{ridge_lf * 2:.0f} lf eaves, +{waste:.0f}% waste')

        # Slab
        if settings.include_concrete:
            slab_cuft = floor_area * (4 / 12)
            report.add(CAT_BASE, 'Concrete slab (4" ready-mix)',
                       round(slab_cuft / 27, 2), 'cu yd',
                       f'{floor_area:.0f} sqft × 4"')
            report.add(CAT_BASE, 'Compacted gravel base (4")',
                       round(floor_area * (4 / 12) / 27, 2), 'cu yd')
            report.add(CAT_BASE, '6×6 W1.4 wire mesh (100 sqft roll)',
                       ceil_qty(floor_area / 100), 'rolls')

        # Hardware
        report.add(CAT_HW, 'Simpson post base + anchor', total_posts, 'each')
        report.add(CAT_HW, 'Post cap (beam-to-post)', total_posts, 'each')
        report.add(CAT_HW, 'Hurricane tie (H2.5A)', rafter_count, 'each',
                   '1 per rafter at beam')
        report.add(CAT_HW, '3" structural screws (framing)',
                   ceil_qty(rafter_count * 6 / 100) * 100, 'each')

    # ── Gazebo (octagon roofed sitting structure) ─────────────────────────────

    @staticmethod
    def _gazebo_rafter_lengths(flat: float, slope: float,
                               spacing_in: float) -> tuple[list[float], list[float]]:
        """Commons and jacks for one octagon roof.

        `flat` is the bounding square of the eave, overhang included.
        The common run is the apothem (center of a side to the hub).
        Jacks step off that common at `spacing_in`, perpendicular to the
        plate, and stop 6 in short of the hip. A run under 1 ft is omitted.
        """
        spacing_in = max(1.0, float(spacing_in))
        oct_k = math.sqrt(2.0) - 1.0
        half_eave_in = flat * oct_k / 2.0 * 12.0
        apothem = flat / 2.0
        commons: list[float] = []
        jacks: list[float] = []
        if apothem >= 1.0 and slope > 0:
            commons = [apothem * slope] * 8
        n = 1
        while n * spacing_in < half_eave_in - 6.0:
            run = apothem * (1.0 - (n * spacing_in) / half_eave_in)
            if run >= 1.0:
                # Left and right of the common, on each of the eight sides.
                jacks.extend([run * slope] * 16)
            n += 1
            if n > 80:
                break
        return commons, jacks

    def _calc_gazebo(self, report: MaterialReport,
                     sched: LumberSchedule,
                     sections: list[dict],
                     settings: EstimatorSettings):
        CAT_POST = 'Gazebo – Posts & Footings'
        CAT_FLOOR = 'Gazebo – Floor'
        CAT_ROOF = 'Gazebo – Roof'
        CAT_RAIL = 'Gazebo – Railings'
        CAT_HW   = 'Gazebo – Hardware & Fasteners'

        post_sz  = settings.os_post_size
        post_ht  = settings.os_post_height_ft
        pitch    = max(settings.roof_pitch, 6)   # gazebos are steep
        depth_ft = self._footing_depth_ft(settings)
        dia_ft   = settings.footing_dia_in / 12.0
        waste    = settings.waste_pct
        slope    = math.sqrt(1 + (pitch / 12) ** 2)

        n_posts = 0
        floor_area = 0.0
        roof_area = 0.0
        perim_ft = 0.0
        rail_lf = 0.0
        rafter_lengths: list[float] = []
        rafter_count = 0
        common_lengths: list[float] = []
        jack_lengths: list[float] = []
        joist_lengths: list[float] = []
        rim_runs: list[float] = []
        spacing_in = max(1.0, float(settings.os_rafter_spacing_in or 16))
        # Regular octagon inscribed in a square: area = 2*(√2-1)*side²,
        # perimeter = 8*side*(√2-1). A long rectangle does not stretch it;
        # the octagon sits on the shorter side.
        oct_k = math.sqrt(2.0) - 1.0
        oct_area_k = 2.0 * oct_k
        overhang = max(0.0, float(settings.rafter_overhang_ft))
        cos22 = math.cos(math.radians(22.5))

        for sec in sections:
            W = sec.get('width_ft',  settings.building_width_ft)
            L = sec.get('length_ft', settings.building_length_ft)
            side = min(W, L)
            n_posts += 8
            floor_area += oct_area_k * side * side
            side_len = side * oct_k
            perim_ft += 8.0 * side_len
            # One side is the entry. The rail covers the other seven.
            rail_lf += 7.0 * side_len
            # Hip run is the circumradius of the eave, overhang included
            # before the slope so the tail is a sloped length.
            flat = side + 2.0 * overhang
            hip_run = (flat / 2.0) / cos22
            rlen = hip_run * slope
            rafter_count += 8
            rafter_lengths += [rlen] * 8
            commons, jacks = self._gazebo_rafter_lengths(flat, slope, spacing_in)
            common_lengths.extend(commons)
            jack_lengths.extend(jacks)
            roof_area += oct_area_k * flat * flat * slope
            n_joists = max(0, ceil_qty(side * 12.0 / 16.0) - 1)
            joist_lengths.extend([side] * n_joists)
            rim_runs.append(8.0 * side * oct_k)

        # Posts + footings
        post_stock = sched.round_up(post_ht)
        report.add(CAT_POST, f'{post_sz} gazebo post × {post_stock}\'',
                   n_posts, 'pcs', f'{n_posts} posts')
        vol_cuft = math.pi * (dia_ft / 2) ** 2 * depth_ft * n_posts
        report.add(CAT_POST, '80 lb concrete bags (footings)',
                   ceil_qty(vol_cuft / 0.60), 'bags', f'{n_posts} pier footings')
        report.add(CAT_POST, 'Simpson post base + anchor', n_posts, 'each')

        # Floor joists run the flat-to-flat at 16 in o.c. The octagon is
        # narrower at the ends, so a full-length joist is a little long.
        if joist_lengths:
            self._add_lumber_summary(
                report, sched, CAT_FLOOR, '2x8 floor joist', joist_lengths,
                '16" o.c. across the octagon')
        rim_counts: dict = {}
        for run in rim_runs:
            for stock, cnt in sched.fill_run_best(run).items():  # B3 GC 12:00
                rim_counts[stock] = rim_counts.get(stock, 0) + cnt
        for stock_len, count in sorted(rim_counts.items()):
            report.add(CAT_FLOOR, f'2x8 octagon rim × {stock_len}\'',
                       count, 'pcs', 'Rim follows the eight sides')
        deck_bf = self._waste(floor_area, waste) / (5.5 / 12)
        report.add(CAT_FLOOR, '5/4×6 decking board × 12\'',
                   ceil_qty(deck_bf / 12), 'pcs',
                   f'{floor_area:.0f} sqft floor (+{waste:.0f}% waste)')
        report.add(CAT_FLOOR, '3" deck screws',
                   ceil_qty(floor_area * 3 / 50) * 50, 'each')

        # Roof (hip + shingles or metal)
        self._add_lumber_summary(
            report, sched, CAT_ROOF, '2x6 hip rafter', rafter_lengths,
            f'{rafter_count} hip rafters to the hub. Overhang is sloped.')
        if common_lengths:
            self._add_lumber_summary(
                report, sched, CAT_ROOF, '2x6 common rafter', common_lengths,
                'One per side, from the eave midpoint to the hub.')
        if jack_lengths:
            self._add_lumber_summary(
                report, sched, CAT_ROOF, '2x6 jack rafter', jack_lengths,
                f'{spacing_in:.0f}" o.c. from the common into the hips.')
        report.add(CAT_ROOF, 'Center hub / king block', len(sections), 'each')
        report.add(CAT_ROOF, '7/16" OSB roof sheathing (4×8)',
                   ceil_qty(self._waste(roof_area, waste) / 32), 'sheets',
                   f'{roof_area:.0f} sqft hip roof')
        if roof_material_of(settings) == 'metal':
            report.add(CAT_ROOF, 'Metal roofing panel 29 ga (sqft)',
                       ceil_qty(self._waste(roof_area, waste)), 'sqft',
                       f'{roof_area:.0f} sqft hip roof + {waste:.0f}% waste; panels '
                       f'are cut to the hips on site. Profile per supplier.')
            report.add(CAT_ROOF, 'Metal roofing screws w/ washer (250 ct)',
                       ceil_qty(roof_area / 150), 'boxes', '~1 screw/sqft')
            hip_lf = sum(rafter_lengths)
            report.add(CAT_ROOF, 'Hip cap (metal, 10 ft)',
                       self._waste_pcs(hip_lf / 10, waste), 'each',
                       f'{hip_lf:.0f} lf of hips, +{waste:.0f}% waste')
        else:
            report.add(CAT_ROOF, 'Architectural shingles (bundle, 33 sqft)',
                       ceil_qty(self._waste(roof_area, waste) / 33), 'bundles')
        report.add(CAT_ROOF, 'Cupola / finial (optional)', len(sections), 'each',
                   'Owner option')

        # Railings: perimeter minus the one open entry side.
        report.add(CAT_RAIL, '2x4 top & bottom rail',
                   ceil_qty(rail_lf * 2 / 8), 'pcs @ 8\'',
                   f'{rail_lf:.0f} lf railing, one side open')
        report.add(CAT_RAIL, 'Baluster (4" o.c.)',
                   ceil_qty(rail_lf * 12 / 4), 'pcs', 'Code max 4" gap')

        # Hardware
        report.add(CAT_HW, 'Post cap / beam connector', n_posts, 'each')
        n_rafters = rafter_count + len(common_lengths) + len(jack_lengths)
        report.add(CAT_HW, 'Hurricane tie (rafters)', n_rafters, 'each',
                   '1 per rafter at each bearing')
        report.add(CAT_HW, '3" structural screws',
                   ceil_qty((n_rafters * 6 + rail_lf) / 100) * 100, 'each')

    # ── Covered porch / lean-to (attached roof) ───────────────────────────────

    def _calc_porch(self, report: MaterialReport,
                    sched: LumberSchedule,
                    sections: list[dict],
                    settings: EstimatorSettings,
                    roofed: bool = True):
        CAT_POST = 'Porch – Posts & Footings'
        CAT_FRAME = 'Porch – Roof Framing'
        CAT_ROOF = 'Porch – Roofing'
        CAT_FLOOR = 'Porch – Floor / Deck'
        CAT_HW   = 'Porch – Hardware & Fasteners'

        is_lean = (settings.building_type == 'lean_to')
        post_sz  = settings.os_post_size
        post_ht  = settings.os_post_height_ft
        post_sp  = settings.os_post_spacing_ft
        beam_sz  = settings.os_beam_size
        raft_sz  = settings.os_rafter_size
        raft_sp  = settings.os_rafter_spacing_in
        pitch    = settings.roof_pitch
        overhang = settings.rafter_overhang_ft
        depth_ft = self._footing_depth_ft(settings)
        dia_ft   = settings.footing_dia_in / 12.0
        waste    = settings.waste_pct
        slope    = math.sqrt(1 + (pitch / 12) ** 2)

        total_posts = 0
        front_lf   = 0.0
        beam_lengths: list[float] = []
        rafter_lengths: list[float] = []
        rafter_count = 0
        roof_area = 0.0
        floor_area = 0.0
        ledger_lf = 0.0

        for sec in sections:
            W = sec.get('width_ft',  settings.building_width_ft)   # depth from house
            L = sec.get('length_ft', settings.building_length_ft)  # along the house
            # Front posts only (attached to house on the back edge)
            n_front = max(2, math.floor(L / post_sp) + 1)
            total_posts += n_front
            front_lf += L
            ledger_lf += L
            beam_lengths += [L, L]                    # front carrier beam, 2-ply
            rlen = (W + overhang) * slope             # mono-slope, overhang included in the run
            n_raft = _tr_station_count(L * 12, raft_sp)  # B3: ceil(L/s)+1, 2024 IRC R802.4
            rafter_count += n_raft
            rafter_lengths += [rlen] * n_raft
            roof_area += rlen * (L + 2 * overhang)
            floor_area += W * L

        # Posts + footings
        post_stock = sched.round_up(post_ht)
        report.add(CAT_POST, f'{post_sz} porch post × {post_stock}\'',
                   total_posts, 'pcs', f'{total_posts} front posts')
        vol_cuft = math.pi * (dia_ft / 2) ** 2 * depth_ft * total_posts
        report.add(CAT_POST, '80 lb concrete bags (post footings)',
                   ceil_qty(vol_cuft / 0.60), 'bags',
                   self._KY_DECK_FOOTING_NOTE)
        report.add(CAT_POST, 'Simpson post base + anchor', total_posts, 'each')

        # Framing
        self._add_lumber_summary(report, sched, CAT_FRAME, f'{beam_sz} beam (2-ply)',
                                 beam_lengths, 'Front carrier beam, doubled')
        self._add_lumber_summary(report, sched, CAT_FRAME, f'{raft_sz} rafter',
                                 rafter_lengths,
                                 f'{rafter_count} rafters @ {raft_sp:.0f}" o.c. (mono-slope)')
        # Ledger against the house
        report.add(CAT_FRAME, f'{raft_sz} ledger board × 16\'',
                   ceil_qty(ledger_lf / 16), 'pcs',
                   f'{ledger_lf:.0f} lf ledger at house wall')

        # Roofing
        if roofed:
            report.add(CAT_ROOF, '7/16" OSB roof sheathing (4×8)',
                       ceil_qty(self._waste(roof_area, waste) / 32), 'sheets',
                       f'{roof_area:.0f} sqft')
            if roof_material_of(settings) == 'metal':
                for sec in sections:
                    W = sec.get('width_ft', settings.building_width_ft)
                    L = sec.get('length_ft', settings.building_length_ft)
                    # Mono slope: the sheet runs the porch depth plus the overhang.
                    slope_in = (W + overhang) * slope * 12.0
                    self._add_metal_roof(report, CAT_ROOF, L, slope_in, 1)
                report.add(CAT_ROOF, 'Metal roofing screws (250 ct)',
                           ceil_qty(roof_area / 150), 'boxes')
            else:
                report.add(CAT_ROOF, 'Architectural shingles (bundle, 33 sqft)',
                           ceil_qty(self._waste(roof_area, waste) / 33), 'bundles')
                report.add(CAT_ROOF, 'Roofing nails (5 lb box)',
                           max(1, ceil_qty(roof_area / 100 * 2 / 5)), 'boxes')
            report.add(CAT_ROOF, 'Synthetic underlayment (400 sqft roll)',
                       max(1, ceil_qty(roof_area / 400)), 'rolls')
            report.add(CAT_ROOF, 'Drip edge (10 ft)',
                       self._waste_pcs((front_lf + 2 * roof_area / max(front_lf, 1)) / 10,
                                       settings.waste_pct),
                       'each', f'+{settings.waste_pct:.0f}% waste')
            report.add(CAT_ROOF, 'Step / apron flashing at house (10 ft)',
                       max(1, ceil_qty(ledger_lf / 10)), 'each',
                       'Waterproof roof-to-wall joint')

        # Floor joists run the short side. A porch over 8 ft gets the dropped
        # beam. A lean-to carries a light roof load and skips that package.
        porch_joists: list[float] = []
        for sec in sections:
            W = sec.get('width_ft', settings.building_width_ft)
            L = sec.get('length_ft', settings.building_length_ft)
            span_ft = min(W, L)
            bay_ft = max(W, L)
            spacing = 16.0
            num_interior = max(0, ceil_qty(bay_ft * 12.0 / spacing) - 1)
            porch_joists.extend([span_ft] * num_interior)
            self._add_cantilever(report, sched, span_ft * 12.0, bay_ft * 12.0,
                                 spacing, '2x8', settings,
                                 cat_lumber=CAT_FLOOR, cat_hw=CAT_HW)
        if porch_joists:
            for stock_len, count in sorted(sched.summarize(porch_joists).items()):
                adj = int(ceil_qty(count * (1 + waste / 100)))
                report.add(CAT_FLOOR, f'2x8 PT floor joist × {stock_len}\'',
                           adj, 'pcs', 'Joists run the short side of the porch')
        deck_bf = self._waste(floor_area, waste) / (5.5 / 12)
        report.add(CAT_FLOOR, '5/4×6 PT decking board × 12\'',
                   ceil_qty(deck_bf / 12), 'pcs',
                   f'{floor_area:.0f} sqft floor (+{waste:.0f}% waste)')
        report.add(CAT_FLOOR, '3" deck screws',
                   ceil_qty(floor_area * 3 / 50) * 50, 'each')

        # Hardware
        report.add(CAT_HW, 'Post cap (beam-to-post)', total_posts, 'each')
        report.add(CAT_HW, 'Hurricane tie (H2.5A)', rafter_count, 'each')
        report.add(CAT_HW, '1/2"×4" ledger lag screw (16" o.c.)',
                   ceil_qty(ledger_lf * 12 / 16), 'each',
                   'Attach ledger to house band')
        report.add(CAT_HW, 'Joist hanger (rafter/joist at ledger)',
                   rafter_count, 'each')
        report.add(CAT_HW, '3" structural screws',
                   ceil_qty(rafter_count * 6 / 100) * 100, 'each')

    # ── Pole Barn ─────────────────────────────────────────────────────────────

    @staticmethod
    def _run_pieces(run_ft: float, stocks, bay_ft: float = 0.0) -> list[int]:
        """Stock pieces for one continuous run, splices on the posts.

        Shortest path over the post lines (multiples of the bay): each piece
        spans one or more bays and is the next stock length up. Least total
        stock length, then fewest pieces. With no bay, or a bay longer than
        the longest stock, longest-first."""
        stocks = sorted({int(x) for x in stocks if x > 0})
        if not stocks or run_ft <= 0:
            return []
        n = int(round(run_ft / bay_ft)) if bay_ft > 0 else 0
        if n < 1 or bay_ft > stocks[-1] + 1e-9 or abs(n * bay_ft - run_ft) > 0.01:
            out, left = [], run_ft
            while left > stocks[-1] + 1e-9:
                out.append(stocks[-1])
                left -= stocks[-1]
            out.append(next(x for x in stocks if x >= left - 1e-9))
            return out
        best = [None] * (n + 1)
        best[0] = (0, 0, [])
        for q in range(1, n + 1):
            for p in range(q - 1, -1, -1):
                need = (q - p) * bay_ft
                if need > stocks[-1] + 1e-9:
                    break
                if best[p] is None:
                    continue
                st = next(x for x in stocks if x >= need - 1e-9)
                cand = (best[p][0] + st, best[p][1] + 1, best[p][2] + [st])
                if best[q] is None or cand[:2] < best[q][:2]:
                    best[q] = cand
        return sorted(best[n][2], reverse=True)

    def _pb_outline_sections(self, sections: list[dict],
                             rooms: list[dict]) -> list[dict]:
        """One pole barn shell from the drawn rooms' outline.

        A barn preset draws its open bay and shop/office/bath as rooms, and
        each room is also a size row. Summing the rows counts posts, girts,
        bands, trusses and metal once per room. When every size row is one
        of the drawn rooms and the rooms fill one rectangle, the barn is
        that rectangle: width the X extent, length the Y extent. Anything
        else (a row with no drawn room, an L-shaped outline) is left as is."""
        if len(sections) < 2:
            return sections
        rects = [r for r in rooms or []
                 if float(r.get('w', 0) or 0) > 0 and float(r.get('h', 0) or 0) > 0]
        if len(rects) < 2:
            return sections

        def same(sec, r):
            a = (float(sec.get('width_ft', 0) or 0), float(sec.get('length_ft', 0) or 0))
            b = (self._ft(float(r['w'])), self._ft(float(r['h'])))
            return any(abs(a[0] - x) <= 0.1 and abs(a[1] - y) <= 0.1
                       for x, y in (b, b[::-1]))

        if not all(any(same(sec, r) for r in rects) for sec in sections):
            return sections
        boxes = [self._box(r) for r in rects]
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        area_sf = self._rect_union(rects)[0]
        box_sf = (x1 - x0) * (y1 - y0) / 144.0
        if box_sf <= 0 or area_sf < 0.98 * box_sf:
            return sections
        return [{'label': 'Barn outline', 'width_ft': (x1 - x0) / 12.0,
                 'length_ft': (y1 - y0) / 12.0,
                 '_rooms': len(rects)}]

    def _calc_pole_barn(self, report: MaterialReport,
                        sched: LumberSchedule,
                        sections: list[dict],
                        settings: EstimatorSettings,
                        doors: list[dict] | None = None,
                        windows: list[dict] | None = None,
                        walls: list[dict] | None = None,
                        rooms: list[dict] | None = None):
        """
        Pole barn (post-frame) material estimate.
        References: 2024 IRC R602 (national model code); post-frame per NFBA / supplier.
        Minimum column: 6×6  |  Max col spacing: 12 ft  |  Frost depth: DEFAULT_FROST_DEPTH_IN
        Embed rule-of-thumb: building_ht / 5 + 2 ft  (min embed 4 ft for KY).
        """
        CAT_COL   = 'Pole Barn – Columns'
        CAT_GIRT  = 'Pole Barn – Girts & Framing'
        CAT_ROOF  = 'Pole Barn – Roof Structure'
        CAT_CLAD  = 'Pole Barn – Cladding'
        CAT_BASE  = 'Pole Barn – Foundation & Floor'
        CAT_HW    = 'Pole Barn – Hardware'

        # GC-A17 / A19: the takeoff reads the size rows; warn when the drawn
        # walls describe a different building (no side picked: Batch 4).
        from takeoff_rules import drawn_size_mismatch_warning
        _m = drawn_size_mismatch_warning(sections, walls, rooms)
        if _m and _m not in report.warnings:
            report.warnings.append(_m)
        col_sp    = settings.pb_col_spacing_ft
        import takeoff_rules as _tr
        # B3 GC 14:53: embed is at least the DEFAULT_FROST_DEPTH_IN floor.
        frost_bot = _tr.footing_bottom_in(getattr(settings, 'frost_depth_in', None))
        embed     = max(float(settings.pb_col_embed_ft), frost_bot / 12.0)
        col_ht    = settings.pb_col_height_ft
        girt_sp   = settings.pb_girt_spacing_in / 12.0   # convert to ft
        truss_sp  = settings.pb_truss_spacing_ft
        purlin_sp = settings.pb_purlin_spacing_in / 12.0
        pitch     = settings.roof_pitch
        waste     = settings.waste_pct
        col_size  = settings.pb_col_size
        girt_size = '2x6' if col_size in ('8x8', '8x10') else '2x4'

        slope_factor   = math.sqrt(1 + (pitch / 12) ** 2)
        overhang_ft    = settings.rafter_overhang_ft

        total_cols        = 0
        total_truss_count = 0
        column_truss_count = 0      # GC-A15: trusses landing on a column
        total_truss_width = 0.0
        total_purlin_lf   = 0.0
        total_girt_lf     = 0.0
        total_wall_sf     = 0.0
        total_floor_sf    = 0.0
        total_roof_sf     = 0.0
        total_perim_ft    = 0.0
        sidewall_posts    = 0
        girt_cross        = 0      # OWNER5: girt-to-post nail crossings
        purlin_cross      = 0      # OWNER5: purlin-to-truss crossings
        brace_lf          = 0.0    # OWNER5: truss bracing allowance
        girt_bays: dict   = {}
        band_runs: list   = []
        gable_spans: list = []
        eave_lens: list   = []

        for sec in sections:
            W = sec.get('width_ft', settings.building_width_ft)
            L = sec.get('length_ft', settings.building_length_ft)

            # Perimeter columns: one at each corner + intermediate on each
            # wall. A bay is never longer than the spacing: a 30 ft wall at
            # 8 ft is 4 bays of 7.5 ft, 5 posts (CQ r7, GC audit item 23).
            cols_long  = ceil_qty(L / col_sp - 1e-9) + 1   # per long wall
            cols_short = ceil_qty(W / col_sp - 1e-9) + 1   # per short wall
            sec_cols   = 2 * cols_long + 2 * cols_short - 4  # corners shared
            total_cols += sec_cols
            sidewall_posts += 2 * cols_long

            # Girts (horizontal wall nailers between columns), cut to the
            # real bay on each wall. Rows above the skirt board / bottom
            # nailer at the girt spacing, the top row at the wall top. On the
            # eave walls the truss-carrier band is that top row, so they get
            # one row less; the end walls keep it (Wren int-r9: 30x40x16 at
            # 48" o.c. is 3 rows on the eaves, 4 on the ends).
            girt_rows  = ceil_qty(col_ht / girt_sp)
            eave_rows  = max(girt_rows - 1, 0)
            perim_ft   = 2 * (W + L)
            total_perim_ft += perim_ft
            bay_long  = L / max(cols_long - 1, 1)
            bay_short = W / max(cols_short - 1, 1)
            for bay, n_bays, rows in ((bay_long, 2 * (cols_long - 1), eave_rows),
                                      (bay_short, 2 * (cols_short - 1), girt_rows)):
                key = round(bay, 3)
                girt_bays[key] = girt_bays.get(key, 0) + n_bays * rows
                total_girt_lf += n_bays * rows * bay * (1 + waste / 100)
            # Bands: a full run on the inside and the outside face of the
            # posts on both eave walls, where the trusses bear.
            band_runs.extend([(L, bay_long)] * 4)
            gable_spans.append(W)
            eave_lens.append(L)
            girt_cross += 2 * eave_rows * cols_long + 2 * girt_rows * cols_short

            # Trusses: no bay wider than the truss spacing (ceil + 1, same
            # as the posts; GC N3: 42 ft at 8 ft is 7 trusses, not 6).
            sec_trusses = ceil_qty(L / truss_sp - 1e-9) + 1
            total_truss_count += sec_trusses
            from takeoff_rules import trusses_on_columns
            column_truss_count += trusses_on_columns(L, sec_trusses, cols_long)
            total_truss_width = max(total_truss_width, W)  # span of widest section

            # Purlins follow the sloped run, overhang included before the slope.
            # Waste is applied once, when the pieces are counted.
            rafter_run_ft     = (W / 2.0 + overhang_ft) * slope_factor
            purlin_rows_slope = ceil_qty(rafter_run_ft / purlin_sp) + 1
            purlin_run_ft     = L + 2 * overhang_ft
            total_purlin_lf  += purlin_rows_slope * 2 * purlin_run_ft
            purlin_cross     += purlin_rows_slope * 2 * sec_trusses
            # Bottom-chord laterals about 10 ft apart the length of the
            # building, plus 2 diagonals at each end (OWNER5, GC-17 P1-B7).
            lat_rows = max(1, math.ceil(W / 10.0 - 1e-9) - 1)
            brace_lf += lat_rows * L + 4 * math.hypot(truss_sp, W / 2.0)

            # Areas. Roof area is the sloped surface, both sides, rake included.
            # Waste is applied once at the shingle or panel order.
            total_wall_sf  += perim_ft * col_ht
            total_floor_sf += W * L
            total_roof_sf  += rafter_run_ft * (L + 2 * overhang_ft) * 2

        if not doors and settings.door_specs:
            doors = [{'type': 'door',
                      'width': float(s.get('width_in', 36)),
                      'height': float(s.get('height_in', 80)),
                      'label': str(s.get('label', ''))}
                     for s in settings.door_specs
                     for _ in range(int(s.get('qty', 1) or 1))]
        if not windows and settings.window_specs:
            windows = [{'type': 'window',
                        'x1': 0, 'y1': 0,
                        'x2': float(s.get('width_in', 36)), 'y2': 0,
                        'height': float(s.get('height_in', 36))}
                       for s in settings.window_specs
                       for _ in range(int(s.get('qty', 1) or 1))]
        # qb-gc3 fix 3: each overhead/garage door stands on 2 jamb posts that
        # get their own hole, concrete and base bracket; a wall-grid post that
        # lands inside a placed overhead door opening is left out.
        jamb_posts = removed_posts = 0
        if settings.include_doors_windows:
            oh_doors = [d for d in (doors or []) if self._pb_is_garage(d)]
            jamb_posts = 2 * len(oh_doors)
            removed_posts = self._pb_posts_in_openings(
                sections, oh_doors, rooms, col_sp, settings)
        grid_cols = total_cols - removed_posts
        hole_cols = grid_cols + jamb_posts
        post_txt = (f' ({grid_cols} wall posts + {jamb_posts} overhead door jamb posts)'
                    if jamb_posts else '')

        # ── Columns ──────────────────────────────────────────────────────────
        col_total_ft = embed + col_ht + 0.5   # +6" for ridge-notch allowance
        col_stock_ft = int(ceil_qty(col_total_ft / 2) * 2)   # next even ft
        col_stock_ft = max(col_stock_ft, 8)
        report.add(CAT_COL, f'{col_size} column × {col_stock_ft}\'',
                   grid_cols, 'pcs',
                   f'{grid_cols} columns: {embed:.1f} ft embed + {col_ht:.0f} ft above grade  '
                   f'(KY min embed 4 ft, frost {frost_bot:g}")'
                   + (f'. One {sections[0]["width_ft"]:g}x{sections[0]["length_ft"]:g} '
                      f'shell: the outline of {sections[0]["_rooms"]} drawn rooms'
                      if len(sections) == 1 and sections[0].get('_rooms') else '')
                   + (f'. {removed_posts} grid post(s) inside overhead door openings '
                      f'left out; the door jamb posts are listed with the doors'
                      if removed_posts else ''))
        report.add(CAT_COL, f'Column total length each',
                   1, 'note',
                   f'{col_total_ft:.1f} ft = {embed:.1f} ft embed + {col_ht:.0f} ft wall + 0.5 ft trim')

        # ── Girts ────────────────────────────────────────────────────────────
        girt_pieces = []
        for bay, n in sorted(girt_bays.items()):
            girt_pieces += [bay] * self._waste_pcs(n, waste)
        self._add_lumber_summary(report, sched, CAT_GIRT, girt_size,
                                 girt_pieces,
                                 f'{settings.pb_girt_spacing_in:.0f}" o.c. horizontal wall nailers, '
                                 f'one per bay: {max(ceil_qty(col_ht / girt_sp) - 1, 0)} rows on '
                                 f'the eave walls (the band is the top row), '
                                 f'{ceil_qty(col_ht / girt_sp)} on the end walls  '
                                 f'({total_girt_lf:.0f} lf + {waste:.0f}% waste)'
                                 + ('. 2x4 girts laid flat: size and spacing for the '
                                    'wind load per the building supplier or a PE'
                                    if '2x4' in str(girt_size) else ''))

        # OWNER5 (GC-17 P1-B9): girt rows in the gable triangles above the
        # eave, at the girt spacing, both ends; one board per row where it fits.
        g_girts: dict = {}
        for W in gable_spans:
            rise = W / 2.0 * pitch / 12.0
            z = girt_sp
            while z < rise - 0.25:
                width = W * (1 - z / rise)
                fit = [st for st in sorted(sched._stock) if st >= width - 1e-6]
                parts = {fit[0]: 1} if fit else sched.fill_run_best(width)
                for st, n in parts.items():
                    g_girts[st] = g_girts.get(st, 0) + 2 * n
                z += girt_sp
        for st, n in sorted(g_girts.items()):
            report.add(CAT_GIRT, f"{girt_size} gable girt × {st}'", n, 'pcs',
                       f'Girt rows in the gable triangles above the eave at '
                       f'{settings.pb_girt_spacing_in:.0f}" o.c., both ends')

        # ── Bands (truss carriers) ────────────────────────────────────────────
        # Owner 11/27: a full run on both faces of the posts. The size is the
        # supplier's or PE's (GC audit item 21); the runs are counted here.
        band_size = str(getattr(settings, 'pb_band_size', '') or '').strip()
        band_stock: dict = {}
        for run, bay in band_runs:
            for stock in self._run_pieces(run, sched._stock, bay):
                band_stock[stock] = band_stock.get(stock, 0) + 1
        band_lf = sum(r for r, _b in band_runs)
        for stock, cnt in sorted(band_stock.items()):
            n = self._waste_pcs(cnt, waste)
            note = (f'{len(band_runs)} runs, {band_lf:.0f} lf: both faces of the posts '
                    f'on each eave wall (+{waste:.0f}% waste)')
            if band_size:
                report.add(CAT_GIRT, f"{band_size} band × {stock}'", n, 'pcs', note)
            else:
                report.add(CAT_GIRT, f"Band (truss carrier) × {stock}'", n, 'pcs',
                           note + '. Size per supplier/PE.', section='Bands',
                           display=f"{{q}}-band x{stock}' (size per supplier/PE)")

        # ── Knee braces ───────────────────────────────────────────────────────
        # Walls over 10 ft get knee braces (MSU Basic Pole Barn). The lines
        # are counted, one per truss-bearing post; size, length and the final
        # count are the supplier's or PE's (GC audit).
        if col_ht > 10.0 and sidewall_posts:
            report.add(CAT_GIRT, 'Knee brace (post to truss)', sidewall_posts, 'each',
                       f'One per truss-bearing post on a {col_ht:.0f} ft wall. '
                       f'Size, length and count per supplier/PE.',
                       section='Bracing',
                       display='{q}-knee brace (size and count per supplier/PE)')

        # Skirt / bottom girt (PT at grade) — only added here if skirt_type is 'none'
        # (pt_skirt and grade_beam are handled under CAT_BASE below)
        if settings.pb_skirt_type == 'none':
            report.add(CAT_GIRT, f'2x8 PT nailer (bottom girt) × {int(col_sp)}\'',
                       2 * int(ceil_qty(total_perim_ft / col_sp)),
                       'pcs', f'Bottom nailer at grade, {total_perim_ft:.0f} lf perimeter')

        # Ridge length (for the ridge cap). No ridge board: the roof is
        # trussed and the trusses carry it (GC item 27).
        ridge_lf = sum(s.get('length_ft', settings.building_length_ft) + 2 * overhang_ft
                       for s in sections)

        # ── Roof trusses ──────────────────────────────────────────────────────
        report.add(CAT_ROOF, f'Prefab roof truss (span {total_truss_width:.0f}\' / {pitch}/12 pitch)',
                   total_truss_count, 'each',
                   f'Trusses @ {truss_sp:.0f} ft o.c. — order from local truss plant  '
                   f'(verify bearing, snow 20 psf KY central)')
        if brace_lf > 0:
            b_stock = max(sched._stock)
            report.add(CAT_ROOF, f"2x4 truss bracing × {b_stock}'",
                       int(math.ceil(brace_lf * (1 + waste / 100) / b_stock - 1e-9)), 'pcs',
                       f'About {brace_lf:.0f} lf: bottom-chord laterals about 10 ft apart '
                       f'plus end diagonals (+{waste:.0f}% waste). Allowance; final per '
                       'the truss drawings / BCSI.')

        # ── Purlins ───────────────────────────────────────────────────────────
        purlin_pieces = [purlin_sp * 12 / 12] * int(total_purlin_lf / (purlin_sp) + 0.5)
        # Use standard 8/10/12 ft stock for purlins
        purlin_stock_pieces = [settings.rafter_overhang_ft * 2 + s.get('length_ft', 30)
                                for s in sections] * int(total_purlin_lf / 20 + 1)
        report.add(CAT_ROOF, '2x4 purlin (roof nailer)',
                   int(ceil_qty(total_purlin_lf / 8 * (1 + waste / 100))), 'pcs @ 8\'',
                   f'{total_purlin_lf:.0f} lf @ {settings.pb_purlin_spacing_in:.0f}" o.c. '
                   f'(+{waste:.0f}% waste). Purlin size and spacing per supplier/PE '
                   f'for the {truss_sp:g} ft truss spacing (2x4 flat is a light-duty '
                   f'pick; no code table here).')

        # ── Roof cladding ─────────────────────────────────────────────────────
        from takeoff_rules import roof_material
        _pb_roof_metal = roof_material(settings, 'pole_barn') == 'metal'
        if not settings.include_roofing:
            pass
        elif roof_material_of(settings) == 'metal':
            # 3 ft coverage across each eave, rake overhang included at both
            # ends (L + 2 x overhang, GC item 25). Length is eave to peak
            # + 1.5 in. Sheet waste is added in _add_metal_roof.
            for sec in sections:
                W = sec.get('width_ft', settings.building_width_ft)
                L = sec.get('length_ft', settings.building_length_ft)
                slope_in = (W / 2.0 + overhang_ft) * slope_factor * 12.0
                self._add_metal_roof(report, CAT_CLAD, L + 2 * overhang_ft, slope_in, 2)
            report.add(CAT_CLAD, 'Metal roofing screws w/ neoprene washer (250-ct box)',
                       int(math.ceil(total_roof_sf * (1 + waste / 100) / 250 - 1e-9)), 'boxes',
                       f'~1 screw per sqft at purlins: {total_roof_sf:.0f} sqft '
                       f'(+{waste:.0f}% waste) / 250')
            report.add(CAT_CLAD, 'Ridge cap (metal, 10 ft length)',
                       int(ceil_qty(ridge_lf / 10 * (1 + waste / 100))), 'pcs',
                       f'{ridge_lf:.0f} lf ridge')
        else:
            # Shingles
            roof_squares = ceil_qty(total_roof_sf * (1 + waste / 100) / 100)
            report.add(CAT_CLAD, 'Architectural shingles (1 square / bundle = 33 sqft)',
                       int(ceil_qty(roof_squares * 3)), 'bundles',
                       f'{total_roof_sf:.0f} sqft roof area + {waste:.0f}% waste')
            report.add(CAT_CLAD, 'Roofing felt / underlayment (4-square roll)',
                       int(ceil_qty(roof_squares / 4)), 'rolls', '')
            # B3 GC 12:00: R905.1.2 exempts only a detached, unconditioned
            # pole barn. 'Attached or heated' on + the ice toggle on lists the
            # house ice barrier line (eaves of each gable section, 2 x L).
            # Off (the default and every old file): no line, as before.
            import takeoff_rules as _tr
            _ah = bool(getattr(settings, 'pb_attached_or_heated', False))
            if (bool(getattr(settings, 'include_ice_barrier', False))
                    and not _tr.ice_barrier_exempt('pole_barn', conditioned=_ah,
                                                   attached=_ah)):
                pb_eaves_lf = sum(2 * float(s.get('length_ft', settings.building_length_ft))
                                  for s in sections)
                self._add_ice_barrier(report, CAT_CLAD, pb_eaves_lf, overhang_ft, pitch)

        # ── Wall cladding ─────────────────────────────────────────────────────
        net_wall_sf = total_wall_sf * (1 + waste / 100)
        if not settings.include_siding:
            pass
        elif pb_wall_cladding_of(settings) == 'metal':
            panel_width_ft = 3.0
            # Owner default D (Nov 29 2026, via GC): the sheet is the wall
            # height, so a 16 ft wall takes 192" sheets (was col_ht + 1 ft).
            # When wainscot is on, upper sheets are wall height minus the
            # wainscot height (owner t793u); wainscot sheets are a separate
            # cut in the wainscot color. Off/missing keeps today's lengths.
            wain_ft = self._pb_wainscot_height_ft(settings)
            panel_ht_ft    = col_ht - wain_ft
            panel_in       = int(round(panel_ht_ft * 12))
            # Owner's pick (Nov 28 2026 3:32 AM CT, via GC): the eave walls
            # are full-height sheets; each gable-end sheet is ordered full
            # length to its high point (eave panel + the gable rise at that
            # sheet) and the crew cuts the rake on site. No rise-only pieces.
            # Each wall is its own run of 3 ft sheets.
            if self._PB_GABLE_WALLS_IN_FULL:
                full = int(ceil_qty(total_perim_ft / panel_width_ft - 1e-9))
                full_note = (f'{total_perim_ft:.0f} lf perimeter / 3 ft = {full} '
                             f'full-height sheets')
            else:
                full = sum(2 * int(ceil_qty(L / panel_width_ft - 1e-9))
                           for L in eave_lens)
                eave_lf = sum(2 * L for L in eave_lens)
                full_note = (f'Eave walls: {eave_lf:.0f} lf / 3 ft = {full} '
                             f'full-height sheets')
            if wain_ft:
                wall_color = self._color_label(getattr(settings, 'pb_wall_color', None))
                wain_in_note = int(round(wain_ft * 12))
                if self._PB_GABLE_WALLS_IN_FULL:
                    full_note = (
                        f"{total_perim_ft:.0f} lf perimeter / 3 ft = {full} "
                        f"sheets × {panel_ht_ft:.0f}' (wall height minus "
                        f"{wain_ft:g} ft wainscot)")
                else:
                    full_note = (
                        f"Eave walls: {eave_lf:.0f} lf / 3 ft = {full} "
                        f"sheets × {panel_ht_ft:.0f}' (wall height minus "
                        f"{wain_ft:g} ft wainscot)")
                eave_item = (
                    f"Metal wall panel, {wall_color} "
                    f"(3' wide × {panel_ht_ft:.0f}' tall)")
                spare_item = (
                    f"Metal wall panel, spare, {wall_color} "
                    f"(3' wide × {panel_ht_ft:.0f}' tall)")
            else:
                wall_color = ''
                eave_item = f"Metal wall panel (3' wide × {panel_ht_ft:.0f}' tall)"
                spare_item = f"Metal wall panel, spare (3' wide × {panel_ht_ft:.0f}' tall)"
            report.add(CAT_CLAD, eave_item, full, 'pcs', full_note)
            gable: dict = {}
            for span in gable_spans:
                for rise_in in self._gable_panel_rises_in(span, pitch, panel_width_ft):
                    gable[rise_in] = gable.get(rise_in, 0) + 2    # both ends
            # UX2-4c: the full peak, before overhead doors trim gable sheets.
            peak_rises = list(gable)
            # OWNER5 (GC-17 B2): a gable sheet wholly over an overhead door
            # stops at the header: high point minus the door head.
            over_door: dict = {}
            if settings.include_doors_windows and len(gable_spans) == 1:
                _W = gable_spans[0]
                _rises = self._gable_panel_rises_in(_W, pitch, panel_width_ft)
                for lo, hi, head_in in self._pb_overhead_on_ends(sections, doors, rooms, settings):
                    for k, r_in in enumerate(_rises):
                        a = k * panel_width_ft
                        b = min(_W, a + panel_width_ft)
                        if a >= lo - 1e-6 and b <= hi + 1e-6 and gable.get(r_in, 0) > 0:
                            gable[r_in] -= 1
                            cut = int(math.ceil(panel_in + r_in - head_in - 1e-9))
                            if cut > 0:
                                over_door[cut] = over_door.get(cut, 0) + 1
            gable = {k: v for k, v in gable.items() if v > 0}
            for rise_in in sorted(gable, reverse=True):
                high = panel_in + rise_in
                if wain_ft:
                    gdesc = f'Metal wall panel, {wall_color}, gable end × {high}"'
                    gnote = (
                        f"Full length to the sheet's high point: {panel_in}\" "
                        f"(eave height minus {wain_in_note}\" wainscot) + "
                        f"{rise_in}\" gable rise ({pitch}/12). Crew cuts the "
                        f"rake on site.")
                else:
                    gdesc = f'Metal wall panel, gable end × {high}"'
                    gnote = (
                        f"Full length to the sheet's high point: {panel_in}\" eave "
                        f"panel + {rise_in}\" gable rise ({pitch}/12). Crew cuts the "
                        f"rake on site.")
                report.add(CAT_CLAD, gdesc, gable[rise_in], 'pcs', gnote)
            for cut in sorted(over_door, reverse=True):
                report.add(CAT_CLAD, f'Metal wall panel, gable end × {cut}" (over the overhead door)',
                           over_door[cut], 'pcs',
                           f'Gable sheet over the overhead door: high point down to the '
                           f'door header. Crew cuts the rake on site.')
            extra = self._PB_EXTRA_WALL_SHEETS
            if extra:
                # Owner rule (via GC-17 P2-B2): spares full length to the
                # highest point, so any sheet can be replaced.
                # UX2-4c (owner + GC 2, Dec 12 2026): always cut at the full
                # gable peak, even when overhead doors are centered on both
                # gable ends and their peak sheets became over-door cuts.
                top_in = max([panel_in + r for r in peak_rises] + [panel_in])
                if top_in > panel_in:
                    # Owner ruling (GC, Dec 6 2026 10:42 PM CT): spares are the
                    # longest gable sheet (eave height + the full gable rise).
                    report.add(CAT_CLAD,
                               (f'Metal wall panel, spare, {wall_color} × {top_in}"'
                                if wain_ft else f'Metal wall panel, spare × {top_in}"'),
                               extra, 'pcs',
                               "Spares at the longest gable sheet (eave height + the full "
                               "gable rise), in case the metal doesn't break where intended")
                else:
                    report.add(CAT_CLAD, spare_item,
                               extra, 'pcs',
                               "Spares at the eave wall sheet length, in case the metal "
                               "doesn't break where intended")
            if wain_ft:
                wain_in = int(round(wain_ft * 12))
                wain_color = self._color_label(
                    getattr(settings, 'pb_wainscot_color', None))
                runs = []
                for L in eave_lens:
                    runs.extend((L, L))
                for S in gable_spans:
                    runs.extend((S, S))
                if not runs and total_perim_ft > 0:
                    runs = [total_perim_ft]
                open_lf = self._pb_opening_lf_in_band(
                    doors or [], windows or [], 0.0, float(wain_in))
                pcs, net_lf = self._pb_sheets_after_openings(
                    runs, open_lf, panel_width_ft)
                if pcs:
                    report.add(
                        CAT_CLAD,
                        f'Metal wainscot panel, {wain_color} ({wain_in}" cut)',
                        pcs, 'pcs',
                        f'{net_lf:.0f} lf of wainscot (perimeter minus openings in '
                        f'the {wain_ft:g} ft band) at {panel_width_ft:g} ft cover, '
                        f'cut to {wain_in}".',
                        display='{q}@' + f'{wain_in}" {wain_color} wainscot')
            # OWNER5 (GC-17 P1-B3): walls + gable triangles - openings, ~1/sqft.
            gable_sf = sum(S * (S / 2.0 * pitch / 12.0) for S in gable_spans)  # 2 ends x half
            open_sf = 0.0
            if settings.include_doors_windows:
                for o in list(doors or []) + list(windows or []):
                    ow_, oh_ = self._opening_wh(o, default_h=80 if o.get('type') == 'door' else 36)
                    open_sf += ow_ * oh_ / 144.0
            screw_sf = max(0.0, total_wall_sf + gable_sf - open_sf)
            report.add(CAT_CLAD, 'Metal wall screws w/ neoprene washer (250-ct box)',
                       int(math.ceil(screw_sf * (1 + waste / 100) / 250 - 1e-9)), 'boxes',
                       f'~1 screw per sqft at girts: {total_wall_sf:.0f} sqft walls + '
                       f'{gable_sf:.0f} gables - {open_sf:.0f} openings (+{waste:.0f}% waste) / 250')
            # 4 building corners, each a run of 10 ft pieces up the wall
            # (GC item 26: 4 x ceil(16 / 10) = 8, + 10% = 9 on a 16 ft wall).
            corner_raw = 4 * int(math.ceil(col_ht / 10.0 - 1e-9))
            if col_ht <= 20.0 + 1e-9:
                # Owner rule (via GC-17 P2-B3): trim in pieces at inches, one
                # full-height piece per corner plus 1 spare.
                report.add(CAT_CLAD, f'Corner trim (metal) × {int(round(col_ht * 12))}"',
                           5, 'pcs', f'4 corners, one {col_ht:g} ft piece each + 1 spare. '
                           'Profile per supplier.')
            else:
              report.add(CAT_CLAD, 'Corner trim (metal, 10 ft)',
                       self._waste_pcs(corner_raw, waste),
                       'pcs', f'4 corners × {int(ceil_qty(col_ht / 10.0 - 1e-9))} pieces '
                       f'up the {col_ht:g} ft wall = {corner_raw}, +{waste:.0f}% waste. '
                       f'Profile per supplier.')
        elif pb_wall_cladding_of(settings) == 'board_batten':
            report.add(CAT_CLAD, '1×6 board (board & batten siding)',
                       int(ceil_qty(net_wall_sf / 4)), 'pcs @ 8\'',
                       f'{net_wall_sf:.0f} sqft wall area (rough estimate)')
            report.add(CAT_CLAD, '1×3 batten strip',
                       int(ceil_qty(net_wall_sf / 12)), 'pcs @ 8\'', '1 batten per 12" o.c.')
        else:  # LP SmartSide
            sheets = int(ceil_qty(net_wall_sf / 32))   # 4×8 panel
            report.add(CAT_CLAD, 'LP SmartSide panel (4×8 sheet)',
                       sheets, 'sheets', f'{net_wall_sf:.0f} sqft wall area')

        # ── Perimeter treatment ───────────────────────────────────────────────
        if not settings.include_concrete:
            pass
        elif settings.pb_skirt_type == 'pt_skirt':
            # 2×8 PT skirt board at grade around perimeter
            # OWNER5 (GC-17 P1-B4): one board per bay so the joints land on
            # posts; no skirt across an overhead door.
            skirt: dict = {}
            short_stock = None
            for sec in sections:
                W = sec.get('width_ft', settings.building_width_ft)
                L = sec.get('length_ft', settings.building_length_ft)
                for wall_len in (L, L, W, W):
                    nb = max(1, math.ceil(wall_len / col_sp - 1e-9))
                    st = sched.round_up(wall_len / nb)
                    skirt[st] = skirt.get(st, 0) + nb
                    if wall_len == W:
                        short_stock, short_bay = st, wall_len / nb
            if settings.include_doors_windows and short_stock:
                for d in (doors or []):
                    if self._pb_is_garage(d):
                        gap = int(self._opening_wh(d, default_h=80)[0] / 12.0 / short_bay + 0.05)
                        skirt[short_stock] = max(0, skirt[short_stock] - gap)
            for st, n in sorted(skirt.items()):
                if n:
                    report.add(CAT_BASE, f"2x8 PT skirt board × {st}'",
                               self._waste_pcs(n, waste), 'pcs',
                               f'{n} boards, one per post bay so the joints land on posts, '
                               f'none across overhead doors; ground contact (+{waste:.0f}% waste)')
        elif settings.pb_skirt_type == 'grade_beam':
            beam_lf  = total_perim_ft
            conc_cyd = beam_lf * (1 / 3) * (2 / 3) / 27   # 4"×8" grade beam (ft units)
            report.add(CAT_BASE, 'Concrete grade beam (4" wide × 8" deep)',
                       int(ceil_qty(beam_lf)), 'lf', 'Perimeter grade beam')
            report.add(CAT_BASE, 'Concrete (grade beam)',
                       ceil_qty(conc_cyd * 1.1), 'cu yd', '+10% waste')
            report.add(CAT_BASE, '#4 rebar (10 ft)',
                       int(ceil_qty(beam_lf * 2 / 10 * 1.1)), 'pcs',
                       '2 continuous bars in grade beam')

        # ── Floor ─────────────────────────────────────────────────────────────
        if not settings.include_concrete:
            pass
        elif settings.pb_floor_type == 'concrete':
            conc_cyd = total_floor_sf * (4 / 12) / 27   # 4" slab
            report.add(CAT_BASE, 'Concrete slab (4" thick)',
                       ceil_qty(conc_cyd * 1.05), 'cu yd',
                       f'{total_floor_sf:.0f} sqft floor area (+5% waste)')
            report.add(CAT_BASE, '6-mil poly vapor barrier (1000 sqft roll)',
                       int(ceil_qty(total_floor_sf / 900)), 'rolls',
                       'Under slab moisture barrier')
            report.add(CAT_BASE, 'Wire mesh (6×6 W1.4/W1.4, 5×10 sheet)',
                       int(ceil_qty(total_floor_sf / 50 * 1.1)), 'sheets',
                       'Slab reinforcement (+10% waste)')
            report.add(CAT_BASE, 'Compactable gravel base (4", tons)',
                       ceil_qty(total_floor_sf * (4 / 12) / 27 * 1.4), 'tons',
                       '4" compacted base under slab (1.4 t/cu yd)')
        elif settings.pb_floor_type == 'gravel':
            report.add(CAT_BASE, 'Crushed stone / gravel (4" depth, tons)',
                       ceil_qty(total_floor_sf * (4 / 12) / 27 * 1.4), 'tons',
                       f'{total_floor_sf:.0f} sqft floor @ 4" depth')

        # ── Post holes ────────────────────────────────────────────────────────
        # One hole per post. Bags per hole come from the footing design
        # (supplier/PE, GC audit); when set, the owner's "bags per hole" lines.
        if settings.include_concrete and hole_cols:
            dia = float(getattr(settings, 'pb_hole_dia_in', 0) or 0)
            per = float(getattr(settings, 'pb_bags_per_hole', 0) or 0)
            if dia > 0 and per > 0:
                report.add(CAT_BASE, f'80lb bags per {dia:g}" hole x{hole_cols}',
                           ceil_qty(per), 'bags', 'Post hole concrete, per the footing design')
                report.add(CAT_BASE, '80lb bags total', ceil_qty(per) * hole_cols, 'bags',
                           f'{hole_cols} post holes{post_txt}')
            else:
                report.add(CAT_BASE, 'Post hole concrete', hole_cols, 'each',
                           f'One hole per post{post_txt} ({embed:.1f} ft embed). Hole size and '
                           f'bags per hole per footing design (supplier/PE).',
                           section='Concrete',
                           display='{q} post holes - bags per hole per supplier/PE')

        # ── Hardware ──────────────────────────────────────────────────────────
        if settings.include_hardware:
            report.add(CAT_HW, 'Column uplift anchor / footing pad',
                       hole_cols, 'each',
                       'One per embedded column; size per supplier/PE' + post_txt)
            # OWNER5 (GC-17 P1-B5): through-bolts, band-post-band and header.
            _face = {'6x6': 5.5, '6x8': 5.5, '8x8': 7.25, '8x10': 7.25}.get(col_size, 5.5)
            _blen = int(math.ceil((_face + 3.0 + 1.0) / 2.0) * 2)
            _n_oh = (sum(1 for d in (doors or []) if self._pb_is_garage(d))
                     if settings.include_doors_windows else 0)
            report.add(CAT_HW, f'1/2"×{_blen}" through-bolt with washers and nut',
                       2 * sidewall_posts + 4 * _n_oh, 'each',
                       f'2 per eave post through both bands ({2 * sidewall_posts}) + 4 per '
                       f'overhead door header ({4 * _n_oh}). Stack 1.5 + {_face:g} + 1.5 in. '
                       'Size per supplier/PE.')
            # GC-A15: only trusses at a column get the column bracket; the
            # rest bear on the doubled carrier bands between columns.
            carrier_trusses = max(0, total_truss_count - column_truss_count)
            report.add(CAT_HW, 'Truss-to-column bracket (Simpson H10 or equal)',
                       column_truss_count * 2, 'each',
                       f'{column_truss_count} trusses that land on a column, both '
                       f'bearing walls')
            if carrier_trusses:
                report.add(CAT_HW, 'Truss-to-carrier connector (per post-frame supplier)',
                           carrier_trusses * 2, 'each',
                           f'{carrier_trusses} trusses between columns bear on the '
                           f'carrier bands, both bearing walls')
            # OWNER5 merge: the through-bolt line above replaces the integ
            # 'Carrier / header through-bolt set' line (same bolts, counted once).
            report.add(CAT_HW, 'Lag bolt 1/2"×4" (girt-to-column)',
                       int(ceil_qty(hole_cols * 3)), 'each',
                       '~3 per column for girt attachment')
            _nails = 3 * girt_cross + 2 * purlin_cross
            _lb = _nails * (1 + waste / 100) / self._PB_16D_PER_LB
            report.add(CAT_HW, '16d galvanized spike nails (5 lb box)',
                       max(1, int(math.ceil(_lb / 5 - 1e-9))), 'boxes',
                       f'{girt_cross} girt-to-post crossings × 3 + {purlin_cross} '
                       f'purlin-to-truss crossings × 2 = {_nails} nails, about '
                       f'{_lb:.0f} lb (+{waste:.0f}% waste)')

        # ── Interior partitions & openings from a drawn floor plan ────────────
        int_walls = [w for w in (walls or []) if w.get('wall_type') == 'interior']
        if settings.include_walls and int_walls:
            CAT_PART = 'Pole Barn – Interior Partitions'
            part_lf = 0.0
            for wd in int_walls:
                dx = wd.get('x2', 0) - wd.get('x1', 0)
                dy = wd.get('y2', 0) - wd.get('y1', 0)
                part_lf += math.hypot(dx, dy) / 12.0
            studs = int(ceil_qty((part_lf * 12 / 16 + len(int_walls)) * (1 + waste / 100)))
            report.add(CAT_PART, "2x4 stud × 8'", studs, 'pcs',
                       f'{part_lf:.0f} lf interior partitions @16" o.c. (+{waste:.0f}%)')
            plate_pcs = int(ceil_qty(part_lf * 3 / 8 * (1 + waste / 100)))
            report.add(CAT_PART, "2x4 plate × 8'", plate_pcs, 'pcs',
                       'Bottom + double top plate')
            dw_sf = part_lf * 8 * 2
            report.add(CAT_PART, '1/2" drywall (4×8 sheet)',
                       int(ceil_qty(dw_sf / 32 * (1 + waste / 100))), 'sheets',
                       'Both faces of interior partitions')

        if settings.include_doors_windows and (doors or windows):
            CAT_OPEN = 'Pole Barn – Doors & Windows'
            face = {'6x6': 5.5, '6x8': 7.25, '8x8': 7.25, '8x10': 7.5}.get(
                col_size, 6.0)
            if 'steel' in str(col_size).lower():
                face = 6.0
            # qb-gc3 fix 8: 2x headers and window sills are cut pieces nested
            # into stock boards across the job (_nest_cuts); LVL stays per
            # opening.
            hdr_pool: dict = {}
            sill_pool: list = []
            _gs_in = float(settings.pb_girt_spacing_in or 36.0)

            def _trimmer(sill_in, h_in, what):
                # OWNER5 (GC-17 P1-B8): 2 trimmers from the girt below the
                # opening to the girt above it.
                bot = math.floor(sill_in / _gs_in + 1e-9) * _gs_in
                top = min(col_ht * 12.0, math.ceil((sill_in + h_in) / _gs_in - 1e-9) * _gs_in)
                st = sched.round_up(max(1.0, (top - bot) / 12.0))
                report.add(CAT_OPEN, f"2x4 opening trimmer × {st}'", 2, 'pcs',
                           f'{what}: girt to girt beside the opening. The wall stays posts and girts.')

            def _pool_header(ow_in, what):
                size, plies, note = _header_spec(ow_in)
                if 'LVL' in size:
                    stock = sched.round_up(self._ft(ow_in) + 0.5)
                    report.add(CAT_OPEN, f"{size} header × {stock}' ({what})", plies,
                               'pcs', f'{int(ow_in)}" opening → {note}')
                    return
                hdr_pool.setdefault(size, []).extend(
                    [(self._ft(ow_in) + 0.5, f'{int(ow_in)}" {what}')] * plies)
            for d in (doors or []):
                ow, oh = self._opening_wh(d, default_h=80)
                label = str(d.get('label', '') or d.get('name', '')).lower()
                style = self._door_style(d)
                garage = (ow >= 72.0 or 'overhead' in label or 'garage' in label
                          or style == 'overhead')
                if garage:
                    member = '2x12' if ow > 120.0 else '2x10'
                    stock = sched.round_up((ow + face) / 12.0)
                    report.add(CAT_OPEN, f'{col_size} garage door jamb post × {col_stock_ft}\'',
                               2, 'pcs',
                               f'Set {int(ow)}" apart, the rough opening. '
                               f'These posts carry the header.')
                    report.add(CAT_OPEN,
                               f"{member} header × {stock}' (garage door, sandwich)",
                               2, 'pcs',
                               f'One {member} on each face of the jamb posts, '
                               f'through-bolted. {int(ow)}" rough opening.')
                elif self._PB_GIRT_HEADERS:
                    stock = sched.round_up(self._ft(ow) + 0.5)
                    report.add(CAT_OPEN, f"{girt_size} header girt × {stock}' (door)", 1, 'pcs',
                               f'{int(ow)}" walk door: header girt between the jamb girts')
                    _trimmer(0.0, oh, f'{int(ow)}" walk door')
                else:
                    _pool_header(ow, 'door')
                    _trimmer(0.0, oh, f'{int(ow)}" walk door')
                if not garage and style != 'open':
                    report.add(CAT_OPEN, 'Door lockset (walk door)', 1, 'each', '')
                if style == 'open':
                    pass          # an open passage: framing only, no unit
                else:
                    kind = {'overhead': 'overhead door unit',
                            'glass': 'glass door unit',
                            'storefront': 'storefront glass door unit',
                            }.get(style, 'door unit')
                    report.add(CAT_OPEN, f'{int(ow)}"×{int(oh)}" {kind}', 1, 'each', '')
            for wn in (windows or []):
                ow, oh = self._opening_wh(wn)
                stock = sched.round_up(self._ft(ow) + 0.5)
                if self._PB_GIRT_HEADERS:
                    report.add(CAT_OPEN, f"{girt_size} header girt × {stock}' (window)", 1,
                               'pcs', f'{int(ow)}" window: header girt between the jamb girts')
                else:
                    _pool_header(ow, 'window')
                sill_pool.append((self._ft(ow), f'{int(ow)}" window'))
                _trimmer(self._pb_opening_sill_in(wn), oh, f'{int(ow)}" window')
                report.add(CAT_OPEN, f'{int(ow)}"×{int(oh)}" window unit', 1, 'each', '')
            for size, recs in sorted(hdr_pool.items()):
                self._pb_nested_lines(report, CAT_OPEN, sched, f'{size} header', recs,
                                      'doubled header plies, + ½ ft bearing')
            if sill_pool:
                self._pb_nested_lines(report, CAT_OPEN, sched, '2x4 window sill',
                                      sill_pool, 'sills between the girts; cut the '
                                      'girts for the opening')

        self._pb_metal_trim(report, CAT_CLAD, sections, settings, overhang_ft,
                            slope_factor, total_perim_ft, doors or [], windows or [])

    def _pb_nested_lines(self, report, cat, sched, name, recs, what):
        """One line per stock length for pole barn cut pieces (qb-gc3 fix
        8): `recs` is [(piece ft, opening text)], nested into the job's stock
        boards with _nest_cuts (fewest feet, then boards)."""
        pieces = [ft for ft, _t in recs]
        nested = self._nest_cuts(sched, pieces)
        kinds: dict = {}
        for _ft, t in recs:
            kinds[t] = kinds.get(t, 0) + 1
        detail = ', '.join(f'{n}× {t}' for t, n in sorted(kinds.items()))
        has_d = any(' door' in t for t in kinds)
        has_w = any(' window' in t for t in kinds)
        where = ('door & window' if has_d and has_w
                 else 'door' if has_d else 'window')
        tag = '' if where in name else f' ({where})'
        for stock, (boards, n_pcs) in sorted(nested.items()):
            report.add(cat, f"{name} × {stock}'{tag}", boards, 'pcs',
                       f'{n_pcs} of the {len(recs)} pieces on {boards} board(s); '
                       f'all pieces: {detail} ({what}). Nested into stock boards, '
                       f'off-cuts are the waste.')

    def _pb_is_garage(self, d: dict) -> bool:
        """An overhead/garage door on a pole barn: 6 ft and wider, or
        named or styled overhead/garage (stands on its own jamb posts)."""
        ow, _oh = self._opening_wh(d, default_h=80)
        label = str(d.get('label', '') or d.get('name', '')).lower()
        return (ow >= 72.0 or 'overhead' in label or 'garage' in label
                or self._door_style(d) == 'overhead')

    def _pb_posts_in_openings(self, sections, doors, rooms, col_sp,
                              settings) -> int:
        """Wall-grid posts that land strictly inside a placed overhead door
        opening (qb-gc3 fix 3). One rectangular shell only; the barn's
        origin is its drawn room outline (else 0,0). Posts sit at even bays
        (wall / (posts - 1)), as the column count."""
        if len(sections) != 1 or not doors:
            return 0
        W = float(sections[0].get('width_ft', settings.building_width_ft))
        L = float(sections[0].get('length_ft', settings.building_length_ft))
        boxes = [self._box(r) for r in rooms or []
                 if float(r.get('w', 0) or 0) > 0 and float(r.get('h', 0) or 0) > 0]
        x0 = min((b[0] for b in boxes), default=0.0)
        y0 = min((b[1] for b in boxes), default=0.0)
        Wi, Li = W * 12.0, L * 12.0
        n_s = ceil_qty(W / col_sp - 1e-9) + 1
        n_l = ceil_qty(L / col_sp - 1e-9) + 1
        walls = (('S', True, y0, Wi, n_s), ('N', True, y0 + Li, Wi, n_s),
                 ('W', False, x0, Li, n_l), ('E', False, x0 + Wi, Li, n_l))
        hit = set()
        for d in doors:
            ends = self._opening_ends(d)
            if not ends:
                continue
            (ax, ay), (bx, by) = ends
            for name, horiz, c, length, n in walls:
                if horiz:
                    if abs(ay - c) > 12 or abs(by - c) > 12:
                        continue
                    lo, hi = sorted((ax - x0, bx - x0))
                else:
                    if abs(ax - c) > 12 or abs(bx - c) > 12:
                        continue
                    lo, hi = sorted((ay - y0, by - y0))
                if n < 3:
                    break
                bay = length / (n - 1)
                for k in range(1, n - 1):
                    # OWNER5 (GC-17 P1-B1): a grid post inside the opening or
                    # at a jamb (within a foot) is the jamb post moved out to
                    # the rough opening, not an extra post.
                    if lo - 12.0 <= k * bay <= hi + 12.0:
                        hit.add((name, k))
                break
        return len(hit)

    def _pb_overhead_on_ends(self, sections, doors, rooms, settings) -> list:
        """Overhead doors on the gable-end (width) walls of a one-shell barn:
        [(lo_ft, hi_ft, head_in)] along the wall, head = door top plus the
        2x header board (OWNER5, GC-17 B2)."""
        if len(sections) != 1 or not doors:
            return []
        W = float(sections[0].get('width_ft', settings.building_width_ft))
        L = float(sections[0].get('length_ft', settings.building_length_ft))
        boxes = [self._box(r) for r in rooms or []
                 if float(r.get('w', 0) or 0) > 0 and float(r.get('h', 0) or 0) > 0]
        x0 = min((b[0] for b in boxes), default=0.0)
        y0 = min((b[1] for b in boxes), default=0.0)
        out = []
        for d in doors:
            if not self._pb_is_garage(d):
                continue
            ends = self._opening_ends(d)
            if not ends:
                continue
            (ax, ay), (bx, by) = ends
            if not any(abs(ay - c) <= 12 and abs(by - c) <= 12 for c in (y0, y0 + L * 12.0)):
                continue
            ow, oh = self._opening_wh(d, default_h=80)
            lo, hi = sorted(((ax - x0) / 12.0, (bx - x0) / 12.0))
            out.append((max(0.0, lo), min(W, hi), oh + (11.25 if ow > 120.0 else 9.25)))
        return out

    @staticmethod
    def _pb_wainscot_height_ft(settings) -> float:
        """Wainscot height in feet, or 0 when the option is off or missing.

        Clamped to 3–6 ft, same as the 3D option (owner t792u).
        """
        if not getattr(settings, 'pb_wainscot', False):
            return 0.0
        try:
            h = float(getattr(settings, 'pb_wainscot_height_ft', 3.0) or 3.0)
        except (TypeError, ValueError):
            h = 3.0
        return min(6.0, max(3.0, h))

    def _pb_opening_sill_in(self, o: dict, is_door: bool = False) -> float:
        """Sill height in inches. Doors default to grade. Windows with no
        sill key default to 36 in so they are not taken out of a 3 ft
        wainscot band."""
        if is_door or (o.get('type') == 'door'):
            try:
                return max(0.0, float(o.get('sill_in', o.get('sill', 0)) or 0))
            except (TypeError, ValueError):
                return 0.0
        if 'sill_in' in o or 'sill' in o:
            try:
                return max(0.0, float(o.get('sill_in', o.get('sill', 0)) or 0))
            except (TypeError, ValueError):
                return 36.0
        return 36.0

    def _pb_opening_lf_in_band(self, doors, windows, z0_in, z1_in,
                               cross_only=False) -> float:
        """Lineal feet of door/window widths in the height band [z0, z1].

        cross_only: only openings that straddle z1 (sill below the break,
        head above) — used for transition/Z trim interruptions.
        """
        z0, z1 = float(z0_in), float(z1_in)
        if z1 <= z0:
            return 0.0

        def width_if(o, default_h, is_door):
            w_in, h_in = self._opening_wh(o, default_h=default_h)
            sill = self._pb_opening_sill_in(o, is_door=is_door)
            head = sill + h_in
            if cross_only:
                return (w_in / 12.0) if (sill < z1 < head) else 0.0
            if head > z0 and sill < z1:
                return w_in / 12.0
            return 0.0

        total = 0.0
        for d in doors or []:
            total += width_if(d, 80, True)
        for wn in windows or []:
            total += width_if(wn, 36, False)
        return total

    @staticmethod
    def _pb_sheets_after_openings(runs, open_lf, cover) -> tuple:
        """3 ft (or cover) sheet count after shrinking wall lengths by openings.

        Each wall is its own run, same rounding as eave/gable wall metal.
        Opening widths come off the longest walls first.
        """
        adj = []
        remain = max(0.0, float(open_lf or 0))
        cover = float(cover)
        for L in sorted((float(x) for x in runs if float(x) > 1e-12), reverse=True):
            take = min(L, remain)
            adj.append(L - take)
            remain -= take
        net = sum(adj)
        pcs = sum(int(ceil_qty(L / cover - 1e-9)) for L in adj if L > 1e-12)
        return pcs, net

    def _pb_metal_trim(self, report: MaterialReport, cat: str, sections: list[dict],

                       settings: EstimatorSettings, overhang_ft: float,
                       slope_factor: float, perim_ft: float,
                       doors: list[dict], windows: list[dict]) -> None:
        """Pole barn metal trim and closures as 10 ft pieces (GC item 26),
        each net lineal feet + the job waste. Profiles, gauges and exact
        piece lengths are the supplier's."""
        waste = float(settings.waste_pct)
        piece = 10.0

        def add(desc, lf, note, **ov):
            if lf > 0:
                report.add(cat, desc, self._waste_pcs(lf / piece, waste), 'pcs',
                           f'{lf:.0f} lf {note}, +{waste:.0f}% waste. '
                           f'Profile per supplier.', **ov)

        if settings.include_roofing and roof_material_of(settings) == 'metal':
            eave_lf = rake_lf = ridge_lf = 0.0
            for sec in sections:
                W = sec.get('width_ft', settings.building_width_ft)
                L = sec.get('length_ft', settings.building_length_ft)
                eave_lf += 2 * (L + 2 * overhang_ft)
                rake_lf += 4 * (W / 2.0 + overhang_ft) * slope_factor
                ridge_lf += L + 2 * overhang_ft
            add('Drip edge (metal, 10 ft)', eave_lf, 'eaves')
            add('Eave / fascia trim (metal, 10 ft)', eave_lf, 'eaves')
            add('Rake trim (metal, 10 ft)', rake_lf, 'rakes (4 per gable roof, sloped)')
            # Foam closures, 3 ft strips: inside closures under the sheets at
            # both eaves, outside closures under the ridge cap both sides.
            report.add(cat, 'Inside closure strip (eave, 3 ft)',
                       self._waste_pcs(eave_lf / 3.0, waste), 'pcs',
                       f'{eave_lf:.0f} lf eaves, +{waste:.0f}% waste. Profile per supplier.',
                       display='{q}-inside closures (eave)')
            report.add(cat, 'Outside closure strip (ridge, 3 ft)',
                       self._waste_pcs(2 * ridge_lf / 3.0, waste), 'pcs',
                       f'{2 * ridge_lf:.0f} lf, ridge both sides, +{waste:.0f}% waste. '
                       f'Profile per supplier.',
                       display='{q}-outside closures (ridge)')
        if settings.include_siding and pb_wall_cladding_of(settings) == 'metal':
            door_w_lf = j_lf = oh_lf = 0.0
            for d in doors:
                ow, oh = self._opening_wh(d, default_h=80)
                label = str(d.get('label', '') or d.get('name', '')).lower()
                door_w_lf += ow / 12.0
                if (ow >= 72.0 or 'overhead' in label or 'garage' in label
                        or self._door_style(d) == 'overhead'):
                    oh_lf += (2 * oh + ow) / 12.0
                else:
                    j_lf += (2 * oh + ow) / 12.0
            for wn in windows:
                ow, oh = self._opening_wh(wn)
                j_lf += 2 * (ow + oh) / 12.0
            add('Base trim (metal, 10 ft)', max(0.0, perim_ft - door_w_lf),
                'wall base (perimeter minus door openings)')
            add('J-mold (metal, 10 ft)', j_lf, 'around windows and walk doors')
            add('Overhead door trim (metal, 10 ft)', oh_lf,
                'overhead door jambs and head')
            wain_ft = self._pb_wainscot_height_ft(settings)
            if wain_ft:
                wain_in = wain_ft * 12.0
                cross_lf = self._pb_opening_lf_in_band(
                    doors, windows, 0.0, wain_in, cross_only=True)
                trim_lf = max(0.0, perim_ft - cross_lf)
                trim_color = self._color_label(
                    getattr(settings, 'pb_trim_color', None))
                add(f'Wainscot trim (transition/Z), {trim_color} (metal, 10 ft)',
                    trim_lf,
                    'at the wainscot / chair-rail break (perimeter minus openings '
                    'that cross the break; waste covers laps)',
                    display="{q}@10' Wainscot trim (transition/Z) " + trim_color)


# ══════════════════════════════════════════════════════════════════════════════
# 2024 IRC Code Compliance Engine
# ══════════════════════════════════════════════════════════════════════════════

from code_tables import (
    KY_DEFAULTS,
    min_deck_joist, min_floor_joist, max_deck_beam_span_ft,
    min_rafter, min_footing_dia, max_cantilever,
    blocking_rows_required, joist_deeper_than_2x12,
    header_size as _header_size_code,
    footing_depth_required, rafter_length, POST_MAX_HEIGHTS,
    NOMINAL_TO_ACTUAL, DECK_JOIST_SPANS, FLOOR_JOIST_SPANS,
    DECK_JOIST_CANTILEVER, FOOTING_DIA_BY_TRIB,
)


@dataclass
class CodeIssue:
    """One structural code compliance finding."""
    element:     str        # e.g. 'Joist Fill', 'Footing', 'Rafter'
    location:    str        # e.g. 'bay 1' or 'wall at x=120"'
    check:       str        # short description of the rule checked
    required:    str        # what the code requires
    provided:    str        # what was found in the drawing ('' if missing)
    severity:    str        # 'OK' | 'WARN' | 'ERROR'
    auto_fixable: bool = False   # True = AutoDrawEngine can resolve it


@dataclass
class CodeReport:
    """Collection of all code compliance findings for the current scene."""
    issues: list[CodeIssue] = field(default_factory=list)

    def add(self, element: str, location: str, check: str,
            required: str, provided: str, severity: str,
            auto_fixable: bool = False):
        self.issues.append(CodeIssue(
            element, location, check, required, provided, severity, auto_fixable
        ))

    def errors(self)   -> list[CodeIssue]:
        return [i for i in self.issues if i.severity == 'ERROR']

    def warnings(self) -> list[CodeIssue]:
        return [i for i in self.issues if i.severity == 'WARN']

    def ok_items(self) -> list[CodeIssue]:
        return [i for i in self.issues if i.severity == 'OK']

    def to_csv(self) -> str:
        from app_defaults import DISCLAIMER
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(['Element', 'Location', 'Check', 'Required', 'Provided', 'Severity', 'Auto-fixable'])
        for i in self.issues:
            w.writerow([i.element, i.location, i.check,
                        i.required, i.provided, i.severity,
                        'Yes' if i.auto_fixable else 'No'])
        w.writerow(['Note', DISCLAIMER, '', '', '', '', ''])
        return buf.getvalue()

    def to_plain_text(self) -> str:
        from app_defaults import DISCLAIMER
        lines = [f'DennCad - Code Compliance Report ({_T.IRC_EDITION})',
                 DISCLAIMER,
                 '=' * 60]
        for sev, label in (('ERROR', 'ERRORS'), ('WARN', 'WARNINGS'), ('OK', 'PASSING')):
            group = [i for i in self.issues if i.severity == sev]
            if not group:
                continue
            lines.append(f'\n{label} ({len(group)})')
            lines.append('-' * 40)
            for i in group:
                lines.append(f'  {i.element} - {i.location}')
                lines.append(f'    {i.check}: required {i.required}, provided {i.provided}')
        return '\n'.join(lines)


def _beam_meets(provided: str, required: str) -> bool:
    """True when the stored beam is at least the table spec.

    A required '3-2x12+' means the table ran out. Only a spec marked
    the same way (the auto-draw stores that string) satisfies it.
    """
    def parts(spec: str) -> tuple[int, int, bool]:
        text = str(spec).strip()
        plus = text.endswith('+')
        text = text[:-1].strip() if plus else text
        plies = 1
        member = text
        if '-' in text:
            head, tail = text.split('-', 1)
            try:
                plies = int(head)
                member = tail.strip()
            except ValueError:
                plies = 1
        depth = 0
        if 'x' in member:
            try:
                depth = int(float(member.split('x', 1)[1]))
            except ValueError:
                depth = 0
        return plies, depth, plus

    if str(required).strip().endswith('+'):
        return str(provided).strip().endswith('+')
    pp, pd, _pp = parts(provided)
    rp, rd, _rp = parts(required)
    if pd <= 0 or rd <= 0:
        return str(provided).strip() == str(required).strip()
    return pp >= rp and pd >= rd


class CodeChecker:
    """
    Validates scene items against 2024 IRC structural requirements.

    Usage:
        ky  = KY_DEFAULTS.copy()
        ky['ground_snow_psf'] = 20          # optionally override
        report = CodeChecker().run(scene_items, settings, ky)
    """

    # ── Public entry point ────────────────────────────────────────────────────

    def run(self, scene_items: list[dict],
            settings: EstimatorSettings,
            ky: dict | None = None) -> CodeReport:
        """Run all checks and return a CodeReport."""
        if ky is None:
            ky = KY_DEFAULTS.copy()

        report = CodeReport()
        if getattr(settings, 'building_type', '') == 'pole_barn':
            # OWNER5 (GC-17 B4/P2-B1): a pole barn's Code Check reads the
            # barn's own truss spacing (pb_truss_spacing_ft), not the house
            # truss setting. The overhang is the same rafter_overhang_ft the
            # barn takeoff uses.
            import copy as _copy
            settings = _copy.copy(settings)
            settings.truss_spacing_in = float(getattr(settings, 'pb_truss_spacing_ft', 4) or 4) * 12.0
            settings.roof_framing = 'truss'

        # One order whatever the scene gave: 'bay 2', 'post 3', 'door 1' name
        # the same member every run (CQ r8 item 3). Lumber species comes from
        # ky['lumber_species']; missing reads the most conservative column.
        from code_checks_irc import canonical_order, species_basis
        scene_items = canonical_order(scene_items)
        import takeoff_rules as _dk
        all_scene_items = scene_items                    # Kind decks are checked by check_kind_decks
        scene_items = _dk.house_items(scene_items)       # and are not house rooms for the other rows
        species, sp_txt = species_basis(ky)

        joistfills = [d for d in scene_items if d.get('type') == 'joist_fill']
        posts      = [d for d in scene_items if d.get('type') == 'post']
        walls      = [d for d in scene_items if d.get('type') == 'wall']
        doors      = [d for d in scene_items if d.get('type') == 'door']
        windows    = [d for d in scene_items if d.get('type') == 'window']
        rooms      = [d for d in scene_items if d.get('type') == 'room']

        # A deck typed in Sections on a walls-only file has no joist bay or
        # post in the scene: its members are the takeoff's, so its R507 rows
        # read them (joist, beam, ledger, posts, footings).
        typed_plans = []
        if walls and not rooms and not joistfills and not posts:
            typed_plans = self._typed_deck_plans(report, scene_items, settings)
        typed_posts = self._typed_deck_posts(typed_plans)
        if typed_posts:
            posts = typed_posts
        # OWNER5 (GC-17 P1-D3): drawn deck posts read the takeoff's size and
        # height above grade, not the settings.
        try:
            _facts = MaterialEstimator()._deck_post_facts(scene_items, settings)
        except Exception:
            import logging
            logging.getLogger(__name__).exception('deck post facts failed')
            _facts = {}
        if _facts:
            posts = [dict(p, **_facts[id(p)]) if id(p) in _facts else p for p in posts]
        # F-3 / 4851e2c: footing diameter and tributary come from the takeoff
        # plan (even-inch tubes on deck_plans), so Code Check and the list
        # agree. Applies to a deck drawn with the house and to a standalone
        # deck (OWNER4). A post that already stores its own size is left alone.
        drawn_plans = []
        if not typed_plans and any(MaterialEstimator._is_deck_like(r) for r in rooms):
            drawn_plans = self._takeoff_deck_plans(scene_items, settings)
            if posts and drawn_plans:
                posts = self._with_takeoff_footings(posts, drawn_plans)
            elif drawn_plans:
                # No post items in the scene: the takeoff still sized the
                # implied posts (deck_plans). Check those members, not a
                # settings grid at footing_dia_in (the 12 in ERRORs on the
                # deck-* samples, which list 2x12 in + 2x16 in).
                posts = self._typed_deck_posts(drawn_plans)

        self._check_joists(report, joistfills, settings, species, sp_txt)
        self._check_blocking(report, joistfills, settings)
        self._check_cantilevers(report, joistfills, settings, species, sp_txt)
        self._check_footings(report, joistfills, posts, settings, ky, scene_items)
        self._check_posts(report, joistfills, posts, settings)
        self._check_beams(report, joistfills, settings, species)
        self._check_rafters(report, rooms, walls, settings, ky, scene_items,
                            species, sp_txt)
        self._check_headers(report, walls, doors, windows, settings)
        self._check_typed_decks(report, typed_plans, species, sp_txt)
        for pl in drawn_plans:
            if not pl.get('ledger_axis'):
                self._free_standing_deck_rows(report, pl['label'])

        # IRC stairs, egress, guards, anchor bolts, studs, fireblocking,
        # roof uplift (Wren FAIL 8). The rows live in code_checks_irc.py.
        try:
            from code_checks_irc import run_irc_checks
            # OWNER5: deck posts carry the takeoff's facts (height, size).
            irc_items = ([dict(d, **_facts[id(d)]) if id(d) in _facts else d
                          for d in all_scene_items] if _facts else all_scene_items)
            run_irc_checks(report, irc_items, settings, ky)
        except Exception as exc:   # keep the older rows; log the traceback
            import logging
            logging.getLogger(__name__).exception('IRC code checks failed')
            report.add('IRC checks', 'engine', 'IRC checks did not run (see log)',
                       'run', f'error: {type(exc).__name__}: {exc}', 'WARN')

        return report

    # ── Typed decks (walls-only files) ────────────────────────────────────────

    @staticmethod
    def _typed_deck_plans(report: CodeReport, scene_items: list[dict],
                          settings: EstimatorSettings) -> list[dict]:
        """The deck / porch members the takeoff sizes for sections typed in
        Sections. Empty when the file has none."""
        import copy
        if not [s for s in (getattr(settings, 'building_sections', None) or [])
                if MaterialEstimator._has_word(
                    s.get('label', ''), ('deck', 'balcony', 'porch'))]:
            return []
        try:
            est = MaterialEstimator()
            est.run(copy.deepcopy(scene_items), copy.deepcopy(settings))
            return list(getattr(est, 'deck_plans', None) or [])
        except Exception as exc:
            import logging
            logging.getLogger(__name__).exception('typed deck code check failed')
            report.add('Deck R507', 'typed deck',
                       'Typed deck rows did not run (see log)', 'run',
                       f'error: {type(exc).__name__}: {exc}', 'WARN')
            return []

    @staticmethod
    def _typed_deck_posts(plans: list[dict]) -> list[dict]:
        out = []
        for pl in plans:
            for i, (trib, dia) in enumerate(zip(pl['tribs'], pl['footing_dias'])):
                out.append({'_loc': f"{pl['label']} post {i + 1}",
                            'trib_area_ft2': float(trib),
                            'footing_dia_in': dia,
                            'footing_depth_in': pl['footing_depth_in'],
                            'post_size': pl['post_size'],
                            'post_height_ft': pl['height_ft']})
        return out

    def _check_typed_decks(self, report: CodeReport, plans: list[dict],
                           species: str | None, sp_txt: str):
        """IRC R507 rows for decks typed in Sections: joists (R507.6), beam
        (R507.5), ledger (R507.9) and the free-standing note. Posts (R507.4)
        and footings (R507.3) are read from the same members in _check_posts and
        _check_footings."""
        import takeoff_rules as _tr
        for pl in plans:
            loc = pl['label']
            span_ft, L_ft, sp = pl['span_ft'], pl['L_ft'], pl['spacing']
            required = min_deck_joist(span_ft, sp, species)
            provided = pl['joist']

            def _nom(sz):
                return int(sz.split('x')[1]) if 'x' in sz else 0
            bad = required == '2x12+' or _nom(required) > _nom(provided)
            report.add('Joist Fill', loc,
                       f'Joist size for {span_ft:.1f} ft span @ {sp:g}" o.c. '
                       f'(IRC R507.6' + (f', {sp_txt})' if sp_txt else ')'),
                       required, provided, 'ERROR' if bad else 'OK')
            if pl['beam_pe']:
                report.add('Beam', loc,
                           f'Deck beam for a {span_ft:.1f} ft joist span, {L_ft:.1f} ft '
                           f'beam is past IRC Table R507.5(1)',
                           'engineered beam', 'PE sized', 'WARN')
            else:
                report.add('Beam', loc,
                           f'Deck beam for a {span_ft:.1f} ft joist span, '
                           f'{L_ft:.1f} ft beam, {pl["per_beam"]} posts per beam '
                           f'(IRC R507.5(1))',
                           pl['beam_spec'], pl['beam_spec'], 'OK')
            if pl['ledger_axis']:
                ledger = _tr.deck_ledger_size(pl['joist'])
                report.add('Ledger', loc,
                           'Ledger size (IRC R507.9.1.1: 2x8 minimum, not shallower '
                           'than the joists)', ledger, ledger, 'OK')
                _n, lag_oc, lag_past = _tr.deck_ledger_fastener_count(
                    pl['ledger_in'], span_ft)
                if lag_past:
                    report.add('Ledger', loc,
                               'Ledger lag spacing: joist span past the 18 ft column '
                               'of IRC Table R507.9.1.3(1)',
                               'engineered connection', 'not designed', 'WARN')
                else:
                    report.add('Ledger', loc,
                               f'Ledger 1/2" lag spacing for a {span_ft:.1f} ft joist '
                               f'span (IRC Table R507.9.1.3(1))',
                               f'{lag_oc:g}" o.c.', f'{lag_oc:g}" o.c.', 'OK')
            else:
                self._free_standing_deck_rows(report, loc)

    @staticmethod
    def _free_standing_deck_rows(report: CodeReport, loc: str) -> None:
        """The Ledger and Lateral rows of every free-standing deck."""
        report.add('Ledger', loc,
                   'Free-standing deck: no house ledger; a beam and posts '
                   'at each end (IRC R507.1, R507.8)', 'own beams', 'two beams', 'OK')
        report.add('Lateral', loc,
                   'Free-standing deck lateral bracing: no prescriptive text in '
                   'IRC R507 (R507.1 sends it to R301; R507.8: decks shall be '
                   'self-supporting where a positive connection to the primary '
                   'structure cannot be verified)',
                   'supplier or PE bracing design', 'not designed', 'WARN')

    # ── Individual checks ─────────────────────────────────────────────────────

    def _check_joists(self, report: CodeReport,
                      joistfills: list[dict],
                      settings: EstimatorSettings,
                      species: str | None = None,
                      sp_txt: str = ''):
        """Check each JoistFillItem span against IRC joist span tables.

        Deck joists read Table R507.6 and floor joists Table R502.3.1(2), both
        by lumber species (None = most conservative species)."""
        for idx, jf in enumerate(joistfills):
            loc = f'bay {idx + 1}'
            span_in, _bay, spacing = MaterialEstimator._joist_span_bay(jf)
            span_ft = span_in / 12.0
            joist_size = jf.get('joist_size', settings.joist_size)

            deckish = settings.building_type in (
                'deck', 'porch', 'gazebo', 'pergola', 'lean_to', 'carport')
            required = (min_deck_joist(span_ft, spacing, species) if deckish
                        else min_floor_joist(span_ft, spacing, species))
            table_name = 'IRC R507.6' if deckish else 'IRC R502.3.1(2)'
            provided = joist_size

            def _nom(s):
                return int(s.split('x')[1]) if 'x' in s else 0

            if required == '2x12+' or _nom(required) > _nom(provided):
                sev = 'ERROR'
            elif _nom(required) == _nom(provided):
                sev = 'OK'
            else:
                sev = 'OK'   # provided > required → fine

            report.add(
                'Joist Fill', loc,
                f'Joist size for {span_ft:.1f} ft span @ {spacing}" o.c. '
                f'({table_name}, {sp_txt})' if sp_txt else
                f'Joist size for {span_ft:.1f} ft span @ {spacing}" o.c.',
                required, provided, sev,
                auto_fixable=False,  # size upgrade requires user decision
            )

    def _check_blocking(self, report: CodeReport,
                        joistfills: list[dict],
                        settings: EstimatorSettings):
        """Check that required mid-span blocking rows are present in each bay."""
        for idx, jf in enumerate(joistfills):
            loc = f'bay {idx + 1}'
            span_in, _bay, _sp = MaterialEstimator._joist_span_bay(jf)
            rows_required = blocking_rows_required(span_in)
            rows_present  = jf.get('blocking_rows', 0)

            if rows_required == 0 or rows_present >= rows_required:
                report.add('Blocking', loc,
                           'Mid-span blocking', f'{rows_required} rows',
                           f'{rows_present} rows', 'OK')
            else:
                # R502.7.1 requires bridging only for joists deeper than 2x12
                # (Wren int-r1 N). Shallower is best practice: WARN, still auto-fix.
                size = jf.get('joist_size') or settings.joist_size
                if joist_deeper_than_2x12(size):
                    report.add('Blocking', loc,
                               'Mid-span blocking (IRC R502.7.1)',
                               f'{rows_required} rows',
                               f'{rows_present} rows present',
                               'ERROR', auto_fixable=True)
                else:
                    report.add('Blocking', loc,
                               'Mid-span blocking (best practice; IRC '
                               'R502.7.1 requires it only for joists deeper '
                               'than 2x12)',
                               f'{rows_required} rows',
                               f'{rows_present} rows present',
                               'WARN', auto_fixable=True)

    def _check_cantilevers(self, report: CodeReport,
                           joistfills: list[dict],
                           settings: EstimatorSettings,
                           species: str | None = None,
                           sp_txt: str = ''):
        """Floor cantilevers use IRC R502.3.3. Decks use Table R507.6."""
        from code_tables import max_deck_cantilever_in
        deckish = settings.building_type in (
            'deck', 'porch', 'gazebo', 'pergola', 'lean_to', 'carport')
        for idx, jf in enumerate(joistfills):
            loc = f'bay {idx + 1}'
            cantilever_in = jf.get('cantilever_in', 0) or 0
            try:
                cantilever_in = float(cantilever_in)
            except (TypeError, ValueError):
                cantilever_in = 0.0
            if cantilever_in <= 0:
                continue
            joist_size = jf.get('joist_size', settings.joist_size)
            if deckish:
                span_in, _bay, _sp = MaterialEstimator._joist_span_bay(jf)
                if span_in > cantilever_in + 1e-9:
                    backspan_ft = (span_in - cantilever_in) / 12.0
                else:
                    backspan_ft = span_in / 12.0
                max_cant_in = max_deck_cantilever_in(
                    joist_size, backspan_ft, species)
                note = f', {sp_txt}' if sp_txt else ''
                rule = (f'IRC R507.6, {backspan_ft:.1f} ft backspan{note}')
                if max_cant_in is None:
                    report.add('Cantilever', loc,
                               f'Max cantilever for {joist_size} ({rule})',
                               'not permitted (Table R507.6)',
                               f'{cantilever_in:.2f}"', 'ERROR')
                    continue
            else:
                max_cant_in = max_cantilever(joist_size)
                rule = 'IRC R502.3.3'

            if cantilever_in <= max_cant_in + 1e-9:
                report.add('Cantilever', loc,
                           f'Max cantilever for {joist_size} ({rule})',
                           f'{max_cant_in:.2f}"', f'{cantilever_in:.2f}"', 'OK')
            else:
                report.add('Cantilever', loc,
                           f'Max cantilever for {joist_size} ({rule})',
                           f'{max_cant_in:.2f}"', f'{cantilever_in:.2f}"',
                           'ERROR')

    @staticmethod
    def _takeoff_deck_plans(scene_items, settings: EstimatorSettings) -> list[dict]:
        """The deck members the takeoff sizes for decks drawn with the house."""
        import copy
        try:
            est = MaterialEstimator()
            est.run(copy.deepcopy(scene_items), copy.deepcopy(settings))
            return list(getattr(est, 'deck_plans', None) or [])
        except Exception:
            import logging
            logging.getLogger(__name__).exception('deck plans for code check')
            return []

    @staticmethod
    def _with_takeoff_footings(posts: list[dict],
                               plans: list[dict]) -> list[dict]:
        """Drawn posts that the takeoff sizes as a deck's posts carry the
        takeoff's tributary area and footing diameter. Others are unchanged."""
        sized = {}
        for pl in plans:
            pts = pl.get('post_pts')
            if not pts:
                continue
            for (x, y), trib, dia in zip(pts, pl['tribs'], pl['footing_dias']):
                sized[(round(float(x), 1), round(float(y), 1))] = (
                    float(trib), dia, pl.get('footing_depth_in'))
        if not sized:
            return posts
        out = []
        for p in posts:
            try:
                key = (round(float(p.get('x')), 1), round(float(p.get('y')), 1))
            except (TypeError, ValueError):
                out.append(p)
                continue
            hit = sized.get(key)
            if hit is None or p.get('trib_area_ft2') or p.get('footing_dia_in'):
                out.append(p)
                continue
            q = dict(p)
            q['trib_area_ft2'] = hit[0]
            q['footing_dia_in'] = hit[1]
            q['_takeoff_footing'] = True
            out.append(q)
        return out

    def _check_footings(self, report: CodeReport,
                        joistfills: list[dict],
                        posts: list[dict],
                        settings: EstimatorSettings,
                        ky: dict,
                        scene_items: list[dict] | None = None):
        """Footing diameter (2024 IRC Table R507.3.1) and frost depth (R507.3.2)."""
        from code_tables import (deck_footing_dia_in, deck_footing_order_dia_in,
                                 deck_footing_load_block,
                                 deck_footing_soil_block, DECK_FOOTING_MAX_TRIB_FT2)
        # B3 GC 14:53: one default / floor (DEFAULT_FROST_DEPTH_IN = 24)
        # for the checker and the takeoff. A job frost depth that is set
        # (and > 0, <= 120 in) wins, but is raised to 24 if shallower.
        import takeoff_rules as _tr
        job_frost = getattr(settings, 'frost_depth_in', None)
        job_set = (bool(getattr(settings, 'frost_depth_set', False))
                   and _tr.frost_depth_is_set(job_frost))
        raw_frost = (job_frost if job_set
                     else ky.get('frost_depth_in', _T.DEFAULT_FROST_DEPTH_IN))
        used_frost, raised = _tr.resolved_frost_depth_in(
            raw_frost if _tr.frost_depth_is_set(raw_frost) else None)
        frost_in    = int(round(used_frost))
        soil_psf    = ky.get('soil_bearing_psf', 1500)
        min_depth   = footing_depth_required(frost_in)
        is_slab = str(getattr(settings, 'foundation_type', '') or '') == 'slab'
        if not job_set and frost_in == _T.DEFAULT_FROST_DEPTH_IN and not raised:
            report.add(
                'Footing', 'job',
                (_tr.FROST_CONFIRM_WARNING_SLAB if is_slab
                 else _tr.FROST_CONFIRM_WARNING),
                'local frost depth', f'{frost_in}" (default)', 'WARN')
        elif raised:
            report.add(
                'Footing', 'job', raised,
                'local frost depth', f'{frost_in}" (floor)', 'WARN')
        live_psf    = ky.get('deck_live_psf', 40)
        snow_psf    = ky.get('ground_snow_psf', 20)
        load_blk    = deck_footing_load_block(live_psf, snow_psf)
        soil_blk    = deck_footing_soil_block(soil_psf)
        if soil_psf < 1500:
            report.add(
                'Footing', 'soil',
                'IRC R507.3.1 footing table starts at 1500 psf soil',
                '1500 psf, or a larger footing',
                f'{soil_psf:.0f} psf', 'WARN')
        if load_blk is None:
            report.add(
                'Footing', 'load',
                'IRC R507.3.1 footing table stops at 70 psf (live or snow)',
                'engineered footing',
                f'{max(live_psf, snow_psf):.0f} psf', 'WARN')

        # Build list of posts from explicit post items + grid-implied posts
        if posts:
            all_posts = posts
            try:
                from code_checks_irc import post_tributary_ft2
                drawn_trib = post_tributary_ft2(posts, scene_items or [])
            except Exception:
                import logging
                logging.getLogger(__name__).exception('post tributary failed')
                drawn_trib = [None] * len(posts)
        else:
            # Estimate implied posts from joist fill grids
            all_posts = self._implied_posts(joistfills, settings)
            drawn_trib = [None] * len(all_posts)

        tab_soil = soil_blk or 1500
        for idx, post in enumerate(all_posts):
            loc = post.get('_loc') or f'post {idx + 1}'
            trib_ft2 = post.get('trib_area_ft2', 0) or 0
            basis = ('takeoff deck' if post.get('_loc') or post.get('_takeoff_footing')
                     else 'stored on post')
            if trib_ft2 <= 0 and drawn_trib[idx]:
                trib_ft2 = drawn_trib[idx]
                basis = 'from drawn posts'
            if trib_ft2 <= 0:
                trib_ft2 = (settings.post_spacing_x_ft *
                            settings.post_spacing_y_ft)
                basis = 'settings post spacing'

            act_dia_in = post.get('footing_dia_in')
            if not act_dia_in:
                # No takeoff-plan size on this post: order the same even-inch
                # tube the list would (deck_footing_order_dia_in).
                if load_blk is not None:
                    act_dia_in = deck_footing_order_dia_in(
                        trib_ft2, settings.footing_dia_in, load_blk, tab_soil)
                act_dia_in = act_dia_in or settings.footing_dia_in
            act_depth_in = post.get('footing_depth_in',
                                     settings.footing_depth_in)

            req = None
            if load_blk is not None:
                req = deck_footing_order_dia_in(
                    trib_ft2, settings.footing_dia_in, load_blk, tab_soil)
            if req is None:
                report.add(
                    'Footing', loc,
                    f'Tributary area exceeds IRC R507.3.1 '
                    f'({DECK_FOOTING_MAX_TRIB_FT2:.0f} sq ft; {basis})'
                    if trib_ft2 > DECK_FOOTING_MAX_TRIB_FT2 else
                    'Outside IRC R507.3.1 (load or soil not tabulated)',
                    'engineered footing', f'{trib_ft2:.0f} sq ft', 'WARN')
            else:
                def _dia_txt(d):
                    return (f'{d:.1f}"' if abs(float(d) - round(float(d))) > 1e-6
                            else f'{float(d):.0f}"')
                req_txt = _dia_txt(req)
                got_txt = _dia_txt(act_dia_in)
                tab = f'{load_blk} psf load, {tab_soil} psf soil'
                if act_dia_in < req - 1e-6:
                    report.add('Footing', loc,
                               f'Min dia for {trib_ft2:.0f} sq ft trib. area ({basis}; '
                               f'IRC R507.3.1, {tab})',
                               req_txt, got_txt,
                               'ERROR', auto_fixable=False)
                else:
                    report.add('Footing', loc,
                               f'Footing diameter for {trib_ft2:.0f} sq ft ({basis}; '
                               f'IRC R507.3.1, {tab})',
                               req_txt, got_txt, 'OK')

            if act_depth_in < min_depth:
                report.add('Footing', loc,
                           f'Depth below frost line (IRC R507.3.2, frost={frost_in}")',
                           f'{min_depth}"', f'{act_depth_in}"',
                           'ERROR')
            else:
                report.add('Footing', loc,
                           'Footing depth (frost line)',
                           f'{min_depth}"', f'{act_depth_in}"', 'OK')

    def _check_posts(self, report: CodeReport,
                     joistfills: list[dict],
                     posts: list[dict],
                     settings: EstimatorSettings):
        """Check post sizes against IRC R507.4 height limits."""
        all_posts = posts if posts else self._implied_posts(joistfills, settings)

        for idx, post in enumerate(all_posts):
            loc  = post.get('_loc') or f'post {idx + 1}'
            ht   = post.get('post_height_ft', settings.post_height_ft)
            size = post.get('post_size', '4x4')
            max_ht = POST_MAX_HEIGHTS.get(size, 8.0)

            if ht > max_ht:
                report.add('Post', loc,
                           f'{size} post max height (IRC R507.4)',
                           f'{max_ht:.0f} ft', f'{ht:.1f} ft',
                           'ERROR')
            else:
                report.add('Post', loc,
                           f'{size} post height check',
                           f'<= {max_ht:.0f} ft', f'{ht:.1f} ft', 'OK')

    def _check_beams(self, report: CodeReport,
                     joistfills: list[dict],
                     settings: EstimatorSettings,
                     species: str | None = None):
        """Check mid-span beam requirements where joist span exceeds single-piece max."""
        for idx, jf in enumerate(joistfills):
            loc = f'bay {idx + 1}'
            span_in, bay_in, spacing = MaterialEstimator._joist_span_bay(jf)
            span_ft    = span_in / 12.0
            joist_size = jf.get('joist_size', settings.joist_size)

            # Max span from the table that matches the building.
            from code_tables import _spacing_covered
            deckish = settings.building_type in (
                'deck', 'porch', 'gazebo', 'pergola', 'lean_to', 'carport')
            from code_tables import (DECK_JOIST_SPANS_BY_SPECIES,
                                     FLOOR_JOIST_SPANS_BY_SPECIES,
                                     span_table_for)
            book = span_table_for(
                DECK_JOIST_SPANS_BY_SPECIES if deckish
                else FLOOR_JOIST_SPANS_BY_SPECIES, species)
            sz_table = book.get(joist_size, {})
            if sz_table:
                key = _spacing_covered(sz_table, spacing)
                # Wider than the table: do not borrow a closer column's span.
                max_span = sz_table[key] if key is not None else 0.0
            else:
                max_span = 16.0   # fallback

            if span_ft > max_span:
                # Need an intermediate beam. A stored spec that meets the
                # table clears the check, so auto-draw does not stack lines.
                half_span_ft  = span_ft / 2.0
                beam_span_ft  = bay_in / 12.0
                snow = float(getattr(settings, 'ground_snow_psf', 0) or 0)
                prefer_2ply = bool(getattr(settings, 'prefer_2ply_beams', False))
                spec, post_sp, _col, _note, is_pe = MaterialEstimator()._deck_beam_from_table(
                    half_span_ft, beam_span_ft, species, snow,
                    prefer_2ply=prefer_2ply)
                # Past the table (or snow over 40): same sentinel auto-draw
                # already stores, so one beam is drawn and not stacked.
                if (is_pe or not spec or post_sp is None
                        or post_sp + 1e-9 < beam_span_ft):
                    required_beam = '3-2x12+'
                else:
                    required_beam = spec
                provided_beam = str(jf.get('beam_size') or '').strip()
                if provided_beam and _beam_meets(provided_beam, required_beam):
                    report.add('Beam', loc,
                               f'Intermediate beam for joist span {span_ft:.1f} ft',
                               required_beam, provided_beam, 'OK')
                else:
                    report.add(
                        'Beam', loc,
                        f'Intermediate beam needed: joist span {span_ft:.1f} ft '
                        f'> table max {max_span:.1f} ft',
                        required_beam, provided_beam or 'none',
                        'ERROR', auto_fixable=True)
            else:
                report.add('Beam', loc,
                           'Intermediate beam check',
                           'not required', '-', 'OK')

    def _check_rafters(self, report: CodeReport,
                       rooms: list[dict],
                       walls: list[dict],
                       settings: EstimatorSettings,
                       ky: dict,
                       scene_items: list[dict] | None = None,
                       species: str | None = None,
                       sp_txt: str = ''):
        """Rafter size from the real roof runs, and the eave overhang.

        Table R802.4.1(1) by lumber species (None = most conservative)."""
        if not settings.include_roof:
            return   # skip if roof framing not selected

        overhang_in    = settings.rafter_overhang_ft * 12
        rafter_spacing = settings.rafter_spacing
        # _plan_span takes max()/min() of the room corners and raises on an
        # empty list (walls only, or an empty scene), so ask only with rooms.
        span_ft = MaterialEstimator._plan_span(rooms)[0] if rooms else 0.0
        is_truss = getattr(settings, 'roof_framing', 'stick') == 'truss'
        from code_checks_irc import rafter_runs
        runs = rafter_runs(scene_items if scene_items is not None else rooms)
        if span_ft <= 0 and not runs:
            if not rooms:
                report.add('Rafter span R802.4.1', 'roof',
                           'Roof framing is on but no rooms are drawn, so there '
                           'is no roof span to check',
                           'room outline to size the rafters', 'no rooms drawn',
                           'WARN')
            return
        if is_truss:
            # Engineered trusses are not sized from the rafter table (FAIL 8).
            from code_checks_irc import add_truss_roof_row
            real_span = max((r[1] * 2 for r in runs), default=span_ft)
            add_truss_roof_row(report, settings, real_span or span_ft)
        else:
            # Required size comes from each real run (Wren int-r1 P). Provided
            # is whatever the takeoff actually ordered, not an outline-derived
            # size. MaterialEstimator is not changed here (QB owns the over-order).
            from code_checks_irc import takeoff_rafter_size
            ordered = takeoff_rafter_size(
                scene_items if scene_items is not None else rooms, settings)
            _rfs = [d for d in (scene_items or []) if d.get('type') == 'roof']
            # Per-run listed size only when each drawn roof is its own piece
            # (a saved ridge on every roof); else one governing takeoff size.
            per_run = bool(_rfs) and all(
                str(d.get('ridge') or '').lower() in ('x', 'y') for d in _rfs)
            for loc, run_ft, basis in runs:
                size_req = min_rafter(run_ft, rafter_spacing, species)
                if ordered and per_run and size_req != '2x12+':
                    # Each piece is listed by the owner rule (2x6, or 2x8
                    # when the table wants more): that is what the list buys
                    # for this run (GC-check-OWNER5 P2-H2).
                    ordered = stick_listed_rafter_size(size_req)
                if not ordered:
                    size_prov = 'not in takeoff'
                    sev = 'ERROR' if size_req == '2x12+' else 'WARN'
                else:
                    rank_p = self._rafter_rank(ordered)
                    rank_r = self._rafter_rank(size_req)
                    if rank_p < rank_r or size_req == '2x12+':
                        # Undersized, or the run is past Table R802.4.1.
                        size_prov = f'{ordered} (takeoff)'
                        sev = 'ERROR'
                    elif rank_p > rank_r:
                        # Over-order: passing, with a note. No INFO severity.
                        size_prov = (f'{ordered} (takeoff; larger than '
                                     f'required {size_req})')
                        sev = 'OK'
                    else:
                        size_prov = f'{ordered} (takeoff)'
                        sev = 'OK'
                report.add('Rafter', loc,
                           f'Rafter size for {run_ft:.1f} ft run ({basis}) '
                           f'@ {rafter_spacing}" o.c. ({IRC_EDITION} {RAFTER_CITE}'
                           + (f', {sp_txt})' if sp_txt else ')'),
                           size_req, size_prov, sev)

        member = 'Truss' if is_truss else 'Rafter'
        if overhang_in > 24:
            report.add(member, 'roof',
                       'Eave overhang > 24" (IRC R802.7.1.1)' if not is_truss
                       else 'Eave overhang > 24" (truss design, IRC R802.10.1)',
                       '<= 24" or engineered',
                       f'{overhang_in:.0f}"',
                       'WARN')
        else:
            report.add(member, 'roof',
                       'Eave overhang check',
                       '<= 24"', f'{overhang_in:.0f}"', 'OK')
        if not is_truss:
            self._check_stick_ridge(report, rooms, settings, species, sp_txt,
                                    scene_items, span_ft, rafter_spacing)

    def _check_stick_ridge(self, report: CodeReport, rooms, settings, species,
                           sp_txt, scene_items, span_ft, rafter_spacing):
        """Plumb-cut vs 2x8, cathedral PE flag, and R802.5 availability."""
        from code_checks_irc import rafter_runs
        pitch = float(getattr(settings, 'roof_pitch', 4) or 4)
        cathedral = bool(getattr(settings, 'cathedral_ceiling', False))
        plumb = plumb_cut_depth_in('2x6', pitch)
        if cathedral:
            report.add('Ridge R802.3', 'roof',
                       'Cathedral ridge (no ceiling joists or rafter ties)',
                       'ridge beam designed in accepted engineering practice',
                       'engineered ridge beam (LVL), size by supplier or PE',
                       'WARN')
        if plumb > RIDGE_2X8_DEPTH_IN + 1e-9:
            report.add('Ridge R802.3', 'roof',
                       f'2x6 plumb cut {plumb:.2f}" vs 2x8 ridge '
                       f'({RIDGE_2X8_DEPTH_IN:g}")',
                       'ridge not less in depth than the cut end of the rafter',
                       'engineered ridge beam (LVL), size by supplier or PE',
                       'WARN')
        if not cathedral:
            report.add('Ceiling joists R802.5', 'roof',
                       f'Ceiling joist span {_T.CEILING_JOIST_TABLES} are not in this app',
                       'supplier/PE check (no span value invented)',
                       '2x6 ceiling joists listed; PE/supplier to confirm span',
                       'WARN')

    @staticmethod
    def _rafter_rank(size: str) -> int:
        """2x4 < 2x6 < 2x8 < 2x10 < 2x12 < 2x12+ (anything else ranks lowest)."""
        order = ['2x4', '2x6', '2x8', '2x10', '2x12', '2x12+']
        return order.index(size) if size in order else -1

    def _check_headers(self, report: CodeReport,
                       walls: list[dict],
                       doors: list[dict],
                       windows: list[dict],
                       settings: EstimatorSettings):
        """Check door and window header sizes against IRC R602.7."""
        def _nom(s):
            text = str(s)
            if 'x' not in text:
                return 0
            tail = text.split('x')[-1]
            digits = ''
            for ch in tail:
                if ch.isdigit():
                    digits += ch
                else:
                    break
            return int(digits) if digits else 0

        def _one(item, kind, idx):
            loc = f'{kind} {idx + 1}'
            default_h = 80 if kind == 'door' else 36
            width, _h = MaterialEstimator._opening_wh(item, default_h=default_h)
            if (getattr(settings, 'building_type', '') == 'pole_barn' and kind == 'door'
                    and (width >= 72.0 or MaterialEstimator._door_style(item) == 'overhead')):
                # OWNER5 (GC-17 B3): a post-frame overhead door hangs on a 2x
                # sandwich header on the jamb posts (owner rule: 2x10 up to
                # 10 ft, 2x12 over), not the stud-wall header table.
                member = '2x12' if width > 120.0 else '2x10'
                report.add('Header', loc,
                           f'Post-frame header for {width:.0f}" overhead door '
                           '(owner rule: 2x10 sandwich up to 10 ft, 2x12 over; '
                           'size per supplier/PE)',
                           f'2-ply {member} on the jamb posts', f'2-ply {member} (takeoff)', 'OK')
                return
            req = _header_size_code(width)
            stored = str(item.get('header_size', '') or '')
            # No stored header means the takeoff will order _header_size.
            prov = stored or _header_size(width)
            if req == 'engineered':
                sev = 'WARN'
            elif _nom(prov) >= _nom(req) and _nom(req) > 0:
                sev = 'OK'
            else:
                sev = 'ERROR'
            report.add('Header', loc,
                       f'Header size for {width:.0f}" opening (IRC R602.7)',
                       req, prov if stored else f'{prov} (takeoff)', sev)

        for idx, door in enumerate(doors):
            _one(door, 'door', idx)
        for idx, win in enumerate(windows):
            _one(win, 'window', idx)

    # ── Private helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _implied_posts(joistfills: list[dict],
                       settings: EstimatorSettings) -> list[dict]:
        """Generate implied post list from joist fill grids when no explicit posts drawn."""
        posts = []
        sx = settings.post_spacing_x_ft * 12
        sy = settings.post_spacing_y_ft * 12

        for jf in joistfills:
            x0 = jf.get('x', 0)
            y0 = jf.get('y', 0)
            # Same corners as the material takeoff, including the far edge
            # and the under-6-inch stub stretch.
            xs = MaterialEstimator._grid_positions(jf.get('w', 0), sx)
            ys = MaterialEstimator._grid_positions(jf.get('h', 0), sy)
            for x in xs:
                for y in ys:
                    posts.append({
                        'x': x0 + x,
                        'y': y0 + y,
                        'post_height_ft': settings.post_height_ft,
                        'post_size': '4x4',
                        'footing_dia_in': settings.footing_dia_in,
                        'footing_depth_in': settings.footing_depth_in,
                        'trib_area_ft2': (settings.post_spacing_x_ft *
                                          settings.post_spacing_y_ft),
                    })
        return posts
