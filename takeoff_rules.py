"""takeoff_rules.py - small construction rules shared by the takeoff and 3D.

DennCad Batch 3 (Dec 6, 2026). Each function is one rule, pure (no Qt, no
report), so the estimator and the 3D builders (Batch 4) call the same code.
Code values come from irc2024_tables (2024 IRC, owner rule 7:22 AM CT);
practice and catalog values (not code) are named here and say so.
"""
from __future__ import annotations

import math
import re

import irc2024_tables as T
from code_tables import (STAIR_MAX_RISER_IN, STAIR_MIN_TREAD_IN,
                         STUD_MAX_HEIGHT_BEARING_FT,
                         FIREBLOCK_MAX_HORIZONTAL_FT, ANCHOR_BOLT_END_MAX_IN,
                         ANCHOR_BOLT_MAX_SPACING_FT, ANCHOR_BOLT_MIN_PER_PLATE,
                         HANDRAIL_MIN_RISERS, GUARD_REQUIRED_ABOVE_IN)

ED = T.IRC_EDITION


def ceil_qty(x) -> int:
    """Whole-unit buy count. Round off 1e-6 float noise, then ceil.

    B3 GC 15:30: 25.000000000000004 must buy 25, not 26.
    """
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0
    if v != v:  # NaN
        return 0
    return int(math.ceil(round(v, 6)))


def _depth(size: str) -> float:
    try:
        return float(str(size).lower().split('x', 1)[1].rstrip('+'))
    except (IndexError, ValueError):
        return 0.0


# ── Decks ────────────────────────────────────────────────────────────────────

def deck_ledger_size(joist_size: str) -> str:
    """Ledger: the joist size, never less than a 2x8 (R507.9.1.1)."""
    if _depth(joist_size) >= _depth(T.DECK_LEDGER_MIN_SIZE):
        return str(joist_size)
    return T.DECK_LEDGER_MIN_SIZE


def deck_ledger_fastener_oc_in(joist_span_ft: float) -> tuple[float, bool]:
    """(max o.c. in, past_table) for 1/2" lags, Table R507.9.1.3(1).

    The next longer span column governs. Past 18 ft the table does not
    apply: the 18 ft value is returned with past_table True (design)."""
    span = float(joist_span_ft or 0)
    for max_span, oc in T.DECK_LEDGER_LAG_OC_IN:
        if span <= max_span + 1e-9:
            return oc, False
    return T.DECK_LEDGER_LAG_OC_IN[-1][1], True


def deck_ledger_fastener_count(ledger_in: float, joist_span_ft: float) -> tuple[int, float, bool]:
    """(count, o.c. in, past_table): ceil((L - 2 x end) / oc) + 1."""
    oc, past = deck_ledger_fastener_oc_in(joist_span_ft)
    run = max(0.0, float(ledger_in) - 2 * T.DECK_LEDGER_END_DIST_IN)
    return int(ceil_qty(run / oc - 1e-9)) + 1, oc, past


# Simpson face-mount hanger for one 2x joist (catalog, not code). A 2x12
# takes the LUS210 (hanger at least 60% of the joist depth).
DECK_JOIST_HANGER_MODEL: dict[str, str] = {
    '2x6': 'LUS26', '2x8': 'LUS28', '2x10': 'LUS210', '2x12': 'LUS210',
}


def deck_joist_hanger_model(joist_size: str) -> str:
    return DECK_JOIST_HANGER_MODEL.get(str(joist_size), 'LUS210')


def deck_beam_post_cap(plies: int, post: str) -> tuple[str, str]:
    """(description, note) for the post-to-beam cap by beam plies and post.

    Each ply needs full bearing (R507.5.1). Models are Simpson catalog
    names (not code)."""
    p = int(plies or 0)
    if p >= 3:
        return ('Simpson post-to-beam cap (3-ply on 6x6)',
                '3-ply beam (4-1/2"): 6x6 post and cap, full bearing for each ply (R507.5.1)')
    if p == 2:
        if post == '6x6':
            return ('Simpson post-to-beam cap (2-ply on 6x6)',
                    '2-ply beam (3") on a 6x6: cap sized to the beam (R507.5.1)')
        return ('Simpson BCS2-2/4 post-to-beam cap (2-ply on 4x4)',
                '2-ply beam (3") on a 4x4 (R507.5.1)')
    return ('Post-to-beam cap sized for a 1-ply beam (per Simpson)',
            '1-ply beam (1-1/2"): no standard 4x4 cap fits; use a cap made for '
            'a single 2x or a 2-ply beam (R507.5.1)')


# AWC/DCA-6 style cut-stringer spacing (practice, not IRC text).
DECK_STAIR_STRINGER_MAX_OC_IN: float = 18.0
DECK_STAIR_TREAD_IN: float = 10.5       # same tread the 3D side deck draws
DECK_STAIR_MIN_RISE_IN: float = 7.5     # 3D draws stairs from one riser up
DECK_STAIR_MIN_ALONG_IN: float = 84.0
DECK_STAIR_MAX_OPENING_IN: float = 46.0
DECK_STAIR_MIN_OPENING_IN: float = 30.0
DECK_STAIR_LANDING_DEPTH_IN: float = 36.0   # R318.7.6 bottom landing


def deck_stair_risers(rise_in: float) -> int:
    """Fewest risers with none over 7-3/4" (R318.7.5.1). No step cap."""
    r = float(rise_in or 0)
    if r <= 0:
        return 0
    return max(1, int(ceil_qty(r / STAIR_MAX_RISER_IN - 1e-9)))


def deck_stair_plan(rise_in: float, along_in: float) -> dict | None:
    """One straight stair off the outer side of an attached deck.

    Same placement rule as the 3D side deck (viewer3d._deck_plan): a stair
    when the deck is at least 7.5" up and 84" long, opening min(46,
    along - 36) and at least 30". Risers per R318.7.5.1, treads = risers - 1,
    10-1/2" treads (>= 10", R318.7.5.2)."""
    rise = float(rise_in or 0)
    along = float(along_in or 0)
    if rise < DECK_STAIR_MIN_RISE_IN or along < DECK_STAIR_MIN_ALONG_IN:
        return None
    width = min(DECK_STAIR_MAX_OPENING_IN, along - 36.0)
    if width < DECK_STAIR_MIN_OPENING_IN:
        return None
    n = deck_stair_risers(rise)
    treads = max(0, n - 1)
    run = treads * DECK_STAIR_TREAD_IN
    stringers = int(ceil_qty(width / DECK_STAIR_STRINGER_MAX_OC_IN - 1e-9)) + 1
    return {
        'risers': n, 'treads': treads, 'riser_in': rise / n,
        'tread_in': DECK_STAIR_TREAD_IN, 'run_in': run, 'width_in': width,
        'stringers': stringers,
        'stringer_len_in': math.hypot(rise, run + DECK_STAIR_TREAD_IN),
        'handrail': n >= HANDRAIL_MIN_RISERS,
        'guard': rise > GUARD_REQUIRED_ABOVE_IN,
        'closed_risers': rise > GUARD_REQUIRED_ABOVE_IN,
    }


# ── Stock lengths (app default) ─────────────────────────────────────────────
# GC 11:15 / 11:32: 14 ft is stock. App default is 8/10/12/14/16 ft
# (EstimatorSettings, LumberSchedule, the Materials 'Stock lengths' combo,
# which already offers '8,10,12,14,16 ft'); a job can still pick another
# list on the Materials page. Not saved in .acad files or settings, so no
# owner-saved value changes. 18/20 ft wait on the owner (estimator
# _ALL_STOCK_FT lists them; unused).
STOCK_LENGTHS_FT = (8, 10, 12, 14, 16)

# ── Stock nesting (nest cut pieces into the job's stock lengths) ────────────

def nest_short_pieces(lengths_ft, stocks, waste_pct: float = 0.0) -> dict[int, int]:
    """OWNER6 (GC): short cut pieces (lookouts, guard posts) come from the
    SHORTEST stock that holds one piece, k = floor(stock / piece) per board,
    boards = ceil(n / k): 9 guard posts of about 4 ft are 5 boards of 8 ft,
    16 lookouts of 3.5 ft are 8 boards of 8 ft. A piece longer than every
    stock is returned at its own rounded-up length."""
    stocks = tuple(sorted({int(s) for s in (stocks or STOCK_LENGTHS_FT) if int(s) > 0}))
    groups: dict[float, int] = {}
    out: dict[int, int] = {}
    for L in lengths_ft or ():
        L = float(L)
        if L <= 0:
            continue
        if L > stocks[-1] + 1e-9:
            s = int(ceil_qty(L))
            out[s] = out.get(s, 0) + 1
            continue
        key = round(L * 96.0) / 96.0
        groups[key] = groups.get(key, 0) + 1
    for L, n in sorted(groups.items()):
        n = with_waste(n, waste_pct)
        s = next(s for s in stocks if s + 1e-9 >= L)
        per = max(1, int((s + 1e-9) // L))
        out[s] = out.get(s, 0) + int(ceil_qty(n / per - 1e-9))
    return out


def nest_cut_pieces(lengths_ft, stocks, waste_pct: float = 0.0) -> dict[int, int]:
    """Boards per stock length for short cut pieces (owner nesting rule).

    Pieces of one length nest together, n per board = floor(stock / piece),
    all from ONE stock length per piece size: the least purchased LF, then
    the fewest boards. waste_pct is added to the piece count before nesting
    (so 10% waste on 30 blocks is 33 blocks, not 10% more boards per
    length). A piece longer than every stock is returned at its own
    rounded-up length (caller's run rule applies)."""
    stocks = tuple(sorted({int(s) for s in (stocks or STOCK_LENGTHS_FT) if int(s) > 0}))
    groups: dict[float, int] = {}
    out: dict[int, int] = {}
    for L in lengths_ft or ():
        L = float(L)
        if L <= 0:
            continue
        if L > stocks[-1]:
            s = int(ceil_qty(L))
            out[s] = out.get(s, 0) + 1
            continue
        key = round(L * 96.0) / 96.0      # 1/8 in
        groups[key] = groups.get(key, 0) + 1
    for L, n in sorted(groups.items()):
        n = with_waste(n, waste_pct)
        best = None
        for s in stocks:
            per = int((s + 1e-9) // L)
            if per <= 0:
                continue
            boards = int(ceil_qty(n / per - 1e-9))
            cand = (boards * s, boards, s)
            if best is None or cand < best:
                best = cand
        _lf, boards, s = best
        out[s] = out.get(s, 0) + boards
    return out


def with_waste(count: int, waste_pct: float) -> int:
    return int(ceil_qty(count * (1 + float(waste_pct or 0) / 100.0) - 1e-9))


# ── Crawl space and attic ventilation ────────────────────────────────────────

# Typical stamped 8x16 foundation vent with screen (label value, not code).
CRAWL_VENT_NFA_SQIN_DEFAULT: float = 45.0
# Typical static roof vent (label value, not code).
ROOF_STATIC_VENT_NFA_SQIN_DEFAULT: float = 50.0


def crawl_vent_count(area_sqft: float, nfa_sqin: float = CRAWL_VENT_NFA_SQIN_DEFAULT,
                     ground_retarder: bool = False) -> tuple[int, float]:
    """(vents, required NFA sq in) per R408.2 (exception 1 with a Class I
    ground retarder). Without the retarder, at least one per corner (4)."""
    ratio = (T.CRAWL_VENT_SQFT_PER_NFA_WITH_RETARDER if ground_retarder
             else T.CRAWL_VENT_SQFT_PER_NFA)
    need = max(0.0, float(area_sqft)) / ratio * 144.0
    n = int(ceil_qty(need / max(1.0, float(nfa_sqin)) - 1e-9))
    return max(4 if not ground_retarder else 2, n), need


def attic_vent_nfa_sqin(attic_sqft: float) -> float:
    """Required net free area, sq in, at 1/150 (R806.2)."""
    return max(0.0, float(attic_sqft)) / T.ATTIC_VENT_SQFT_PER_NFA * 144.0


# ── Walls ────────────────────────────────────────────────────────────────────

def r60231_exception_note(spans_past_24_ft) -> str:
    """Why R602.3.1 / Table R602.3(6) does or does not apply (Code Check and list)."""
    spans = [float(x) for x in (spans_past_24_ft or [])]
    if not spans:
        return ('; taller studs need R602.3.1 / Table R602.3(6) or '
                'engineering - supplier or PE to confirm, not checked')
    lo, hi = min(spans), max(spans)
    span_txt = (f'{lo:.0f} ft' if abs(hi - lo) < 0.51
                else f'{lo:.0f}-{hi:.0f} ft')
    return ('; Table R602.3(5) limits laterally unsupported bearing studs to '
            '10 ft for 2x4 and 2x6. The R602.3.1 / Table R602.3(6) exception '
            'does not apply: the roof span is ' + span_txt +
            ", past the table's 24 ft column; supplier or PE to confirm, not checked")


def tall_stud_warning(stud_size: str, height_ft: float,
                      spans_past_24_ft=None) -> str | None:
    """List warning for bearing studs past the Table R602.3(5) height.

    GC-IRC2024 / MERGE-FINAL F-1: 2x4 and 2x6 are both capped at 10 ft.
    When roof spans are known, the wording matches Code Check: Table
    R602.3(6) only where it applies; otherwise it does not. Never auto-size."""
    h = float(height_ft or 0)
    cap = STUD_MAX_HEIGHT_BEARING_FT.get(str(stud_size), 10.0)
    if h <= cap + 0.01:
        return None
    base = (f'{h:g} ft walls: {stud_size} bearing studs are past the {cap:g} ft '
            f'laterally unsupported height in {ED} {T.TALL_STUD_SECTION}.')
    if spans_past_24_ft is not None:
        # The note leads with '; ' for Code Check's message; here it follows a
        # sentence, so it starts its own (no '.;').
        note = r60231_exception_note(spans_past_24_ft).lstrip('; ')
        return base + ' ' + note[:1].upper() + note[1:]
    if h <= 12.0 + 0.01:
        return base + (' Exterior bearing walls up to 12 ft may follow R602.3.1 / Table '
                       'R602.3(6) only within its limits (Exposure B, roof live load <= 20 '
                       'psf, ground snow <= 30 psf, roof span <= 24 ft, No. 2 studs); '
                       'otherwise the walls need a design by a PE or supplier.')
    return base + ' Walls this tall need a design by a PE or supplier (R602.3.1).'


def fireblock_rows(height_ft: float) -> int:
    """Intermediate horizontal fireblock rows per stud cavity (R302.11 1.2)."""
    h = float(height_ft or 0)
    if h <= FIREBLOCK_MAX_HORIZONTAL_FT + 0.01:
        return 0
    return int(ceil_qty(h / FIREBLOCK_MAX_HORIZONTAL_FT - 1e-9)) - 1


# ── Roof ─────────────────────────────────────────────────────────────────────

def collar_ties_required(cathedral: bool, structural_ridge_pe: bool = False) -> bool:
    """R802.4.6 collar ties (or ridge straps) stay on a stick gable unless
    the ridge is a structural ridge beam: a cathedral ceiling (no ties) or a
    PE-designed structural ridge. An LVL picked only because the plumb cut
    is deep is still a ridge board with ceiling-joist ties (GC-A07)."""
    return not (bool(cathedral) or bool(structural_ridge_pe))


def metal_sheet_cut_in(slope_len_in: float, past_eave_in: float = 1.5) -> int:
    """Metal panel order length: the next full inch, never short (GC-A43)."""
    return int(ceil_qty(float(slope_len_in) + past_eave_in - 1e-9))


# ── Foundation ───────────────────────────────────────────────────────────────

def anchor_bolts_for_run(run_ft: float, max_piece_ft: float = 16.0) -> int:
    """R403.1.6 bolts on one wall line bought as sill pieces no longer than
    max_piece_ft: each piece gets its own end bolts (12" from each end),
    6 ft o.c. max, at least 2 per piece."""
    run = float(run_ft or 0)
    if run <= 0:
        return 0
    # OWNER6 (GC P1-H10): the line is bought as full stock pieces plus the
    # remainder (28 ft = 16 + 12: 4 + 3 bolts), each piece with its own
    # end bolts.
    top = float(max_piece_ft or 16.0)
    full = int(math.floor(run / top + 1e-9))
    rest = run - full * top
    pieces = [top] * full + ([rest] if rest > 1e-6 else [])

    def per(piece):
        between = max(0.0, piece - 2 * ANCHOR_BOLT_END_MAX_IN / 12.0)
        return max(ANCHOR_BOLT_MIN_PER_PLATE,
                   int(ceil_qty(between / ANCHOR_BOLT_MAX_SPACING_FT - 1e-9)) + 1)
    return sum(per(p) for p in pieces)


# ── Energy ───────────────────────────────────────────────────────────────────

def normalize_climate_zone(zone) -> str:
    z = str(zone or '').strip().upper().replace('ZONE', '').replace('CZ', '').strip()
    if not z:
        return ''
    if z.startswith('4') and z.endswith('C'):
        return '4C'
    return z[0] if z[0] in T.INSULATION_MIN_R else ''


def insulation_warnings(zone, ceiling_r, wall_r) -> list[str]:
    """List warnings: chosen R-values vs Table N1102.1.3 for the zone."""
    z = normalize_climate_zone(zone)
    prov = ' (2024 energy chapter marked not final by ICC; values provisional)'
    if not z:
        return [f'Climate zone not set: insulation R-values were not checked against '
                f'{ED} {T.INSULATION_SECTION} (CZ 4-5: ceiling R-49, wood walls R-30, '
                f'R-20+5ci or R-13+10ci){prov}. No interior poly is listed; '
                f'{T.VAPOR_RETARDER_SECTION} sets the vapor retarder class by climate zone.']
    ceil_min, wall_txt, wall_cav = T.INSULATION_MIN_R[z]
    out = []
    try:
        cr = float(ceiling_r)
    except (TypeError, ValueError):
        cr = 0.0
    if cr and cr < ceil_min:
        out.append(f'Ceiling R-{cr:g} is below R-{ceil_min} for climate zone {z} '
                   f'({ED} {T.INSULATION_SECTION}){prov}.')
    try:
        wr = float(str(wall_r).upper().replace('R-', '').split('+')[0])
    except (TypeError, ValueError):
        wr = 0.0
    if wr and wr < wall_cav:
        out.append(f'Wall R-{wr:g} cavity alone is below climate zone {z}: {wall_txt} '
                   f'({ED} {T.INSULATION_SECTION}){prov}.')
    return out


def interior_poly_allowed(zone) -> bool:
    """List the 6-mil poly (Class I) interior retarder only where R702.7
    requires Class I/II (CZ 5-8, Marine 4). Elsewhere it is not default."""
    return normalize_climate_zone(zone) in T.VAPOR_RETARDER_REQUIRED_ZONES


# ── Pole barn ────────────────────────────────────────────────────────────────

def trusses_on_columns(eave_len_ft: float, n_trusses: int, n_cols: int) -> int:
    """Trusses (equal bays along the eave) that land on a column station
    (equal bays too). The rest bear on the carrier bands (GC-A15)."""
    L = float(eave_len_ft or 0)
    if L <= 0 or n_trusses < 2 or n_cols < 2:
        return max(0, min(int(n_trusses), int(n_cols)))
    ts = [i * L / (n_trusses - 1) for i in range(n_trusses)]
    cs = [j * L / (n_cols - 1) for j in range(n_cols)]
    return sum(1 for t in ts if any(abs(t - c) <= 0.25 for c in cs))


def cantilever_post_size(post_size: str, plies: int) -> str:
    """Post under a house cantilever/girder: 6x6 under 3 or more plies
    (a 4-1/2" beam needs full bearing; a 4x4 cap takes 3-1/2"), GC-A31."""
    if int(plies or 0) >= 3 and str(post_size) == '4x4':
        return '6x6'
    return str(post_size or '4x4')


# ── Takeoff vs drawing ───────────────────────────────────────────────────────

def drawn_outline_ft(walls, rooms) -> tuple[float, float] | None:
    """(width, length) ft of the box around the drawn walls (else rooms)."""
    xs, ys = [], []
    for w in walls or []:
        for kx, ky in (('x1', 'y1'), ('x2', 'y2')):
            if kx in w and ky in w:
                xs.append(float(w[kx])); ys.append(float(w[ky]))
    if not xs:
        for r in rooms or []:
            if all(k in r for k in ('x', 'y', 'w', 'h')):
                xs += [float(r['x']), float(r['x']) + float(r['w'])]
                ys += [float(r['y']), float(r['y']) + float(r['h'])]
    if len(xs) < 2:
        return None
    a, b = (max(xs) - min(xs)) / 12.0, (max(ys) - min(ys)) / 12.0
    if a <= 1 or b <= 1:
        return None
    return (min(a, b), max(a, b))


def drawn_size_mismatch_warning(sections, walls, rooms, tol_ft: float = 0.5) -> str | None:
    """Warning when the size rows (the takeoff) differ from the drawing (3D)."""
    if not sections:
        return None
    drawn = drawn_outline_ft(walls, rooms)
    if drawn is None:
        return None
    sw = max(float(s.get('width_ft', 0) or 0) for s in sections)
    sl = sum(float(s.get('length_ft', 0) or 0) for s in sections)
    rows = (min(sw, sl), max(sw, sl))
    if abs(rows[0] - drawn[0]) <= tol_ft and abs(rows[1] - drawn[1]) <= tol_ft:
        return None
    return (f'The takeoff uses the size rows ({rows[0]:g} x {rows[1]:g} ft) but the drawing '
            f'is {drawn[0]:.1f} x {drawn[1]:.1f} ft; the 3D view shows the drawing. Update '
            f'the size rows or use the drawn size.')


# ── Roof / wall material (owner 2026-12-06 8:28 AM) ──────────────────────────
# Material is a choice on every building type, metal included. Metal roof and
# trim lines follow the chosen material, never the building type, and a
# shingled roof never gets metal-roof trim (ridge cap, closures, rake/eave
# trim). Code drip edge on shingles (R905.2.8.5) is flashing, not that trim.

ROOF_MATERIALS = ('shingles', 'metal')
# Used only when no material is chosen for that type: today's lists unchanged.
_ROOF_DEFAULT_BY_TYPE = {'pole_barn': 'metal', 'carport': 'metal', 'gazebo': 'shingles'}


def roof_material(settings, building_type: str | None = None) -> str:
    """'shingles' or 'metal' for this building's roof.

    Order: an explicit settings.roof_material (one key for every type, for
    the UI/project settings), then the type's own existing choice field
    (pole barn pb_roof_cladding; carport/gazebo os_roof_type when it names a
    roofing), then roofing_type for houses/porches, then the type default."""
    bt = str(building_type or getattr(settings, 'building_type', '') or '')
    chosen = str(getattr(settings, 'roof_material', '') or '').lower()
    if chosen in ROOF_MATERIALS:
        return chosen
    if bt == 'pole_barn':
        v = str(getattr(settings, 'pb_roof_cladding', '') or '').lower()
        return v if v in ROOF_MATERIALS else 'metal'
    if bt in ('carport', 'gazebo'):
        v = str(getattr(settings, 'os_roof_type', '') or '').lower()
        return v if v in ROOF_MATERIALS else _ROOF_DEFAULT_BY_TYPE[bt]
    v = str(getattr(settings, 'roofing_type', '') or '').lower()
    return v if v in ROOF_MATERIALS else 'shingles'


def is_metal_roof_trim(description: str) -> bool:
    """True for a metal-roof trim/accessory line (never on a shingled roof)."""
    d = str(description or '').lower()
    if 'drip edge' in d and 'metal' not in d:
        return False
    keys = ('ridge cap (metal', 'closure strip', 'rake trim (metal', 'eave / fascia trim (metal',
            'gable / rake + eave trim', 'metal roofing', 'drip edge (metal')
    return any(k in d for k in keys)


# -- 9:26 steering (GC B2-recheck / B4) ---------------------------------------

def station_count(length_in: float, spacing_in: float) -> int:
    """Framing stations along a run, both ends included: ceil(L/s) + 1.

    GC B4-7 (owner formula): 360 in at 16 in o.c. is 24 stations, not 23;
    the spacing is a maximum (2024 IRC R802.4 rafters, R802.5 ceiling joists),
    so the last bay is short, never long. Exact multiples are unchanged
    (480/16 -> 31). 0 for an empty run. One function for the takeoff and
    the 3D framing layout (B4).
    """
    try:
        L = float(length_in)
        s = float(spacing_in) or 24.0
    except (TypeError, ValueError):
        return 0
    if L <= 0:
        return 0
    if s <= 0:
        s = 24.0
    return int(ceil_qty(L / s - 1e-9)) + 1


def station_positions_in(length_in: float, spacing_in: float) -> list[float]:
    """Station offsets (in) for station_count: 0, s, 2s, ... and the far end."""
    n = station_count(length_in, spacing_in)
    if n <= 0:
        return []
    L = float(length_in)
    s = float(spacing_in) or 24.0
    return [i * s for i in range(n - 1)] + [L]


CMU_COURSE_IN = 8.0
CMU_JOINT_TOL_IN = 0.5          # one bed joint of play (GC B4: C 30 -> 4 courses)
STEM_FOOTING_THICK_IN = 8.0     # the takeoff's continuous footing is 16" x 8"
SILL_IN = 1.5                   # PT 2x mudsill
# B3 GC 15:30: monolithic slab turned-down edge / perimeter footing (R403.1.4).
# FPSF (R403.3) is not designed here. Width matches the 16" continuous footing.
SLAB_THICK_IN = 4.0
SLAB_EDGE_WIDTH_IN = 16.0
SLAB_FORM_EXISTING_IN = 8.0     # the 2x8 form boards already listed


def crawl_stem_wall_in(crawl_in: float,
                       footing_bottom_in: float = T.DEFAULT_FROST_DEPTH_IN,
                       footing_thick_in: float = STEM_FOOTING_THICK_IN,
                       sill_in: float = SILL_IN) -> float:
    """CMU stem wall height W (in) for a crawl height C.

    C is grade to the BOTTOM of the floor joists (2024 IRC R317.1 clearance).
    The wall runs from the footing top (F - T below grade) up to the sill:
    W = C + (F - T) - sill. F defaults to the 24 in frost floor (owner
    2026-12-06; a deeper job frost raises F and W).
    """
    c = max(0.0, float(crawl_in or 0))
    return c + (float(footing_bottom_in) - float(footing_thick_in)) - float(sill_in)


def crawl_block_courses(crawl_in: float,
                        footing_bottom_in: float = T.DEFAULT_FROST_DEPTH_IN,
                        footing_thick_in: float = STEM_FOOTING_THICK_IN,
                        sill_in: float = SILL_IN) -> int:
    """8 in CMU courses for the stem wall: ceil((W - joint tol) / 8), min 1.

    C 18 -> 3, 24 -> 4 (ceil(C/8) gave 3, short of the joists), 30 -> 4,
    36 -> 5.
    """
    w = crawl_stem_wall_in(crawl_in, footing_bottom_in, footing_thick_in, sill_in)
    return max(1, int(ceil_qty((w - CMU_JOINT_TOL_IN) / CMU_COURSE_IN - 1e-9)))


def crawl_floor_above_grade_in(crawl_in: float, joist_depth_in: float,
                               subfloor_in: float = 0.75) -> float:
    """Top of the first floor above grade (in): C + joist depth + subfloor.

    For the 3D (B4): grade sits this far below the floor surface on a crawl
    house, so the drawn grade and the takeoff block count agree.
    """
    return (max(0.0, float(crawl_in or 0)) + float(joist_depth_in or 0)
            + float(subfloor_in or 0))


def crawl_clearance_warning(crawl_in: float) -> str | None:
    """2024 IRC R317.1: wood joists under 18 in above exposed ground in a
    crawl space need naturally durable or treated lumber."""
    c = float(crawl_in or 0)
    if c + 1e-9 >= T.CRAWL_CLEARANCE_MIN_IN:
        return None
    return (f'Crawl height {c:g} in is under {T.CRAWL_CLEARANCE_MIN_IN:g} in from grade '
            f'to the bottom of the joists; joists must be treated or naturally durable '
            f'({T.cite("crawl_clearance")}).')


def ice_barrier_courses(overhang_in: float, pitch: float,
                        roll_width_in: float = 36.0) -> int:
    """36 in courses of ice barrier up from the eave (2024 IRC R905.1.2).

    Eave edge to 24 in inside the exterior wall line, measured along the
    slope (overhang + 24 in, times the slope factor); at 8:12 and steeper at
    least 36 in along the slope. Only listed when the owner turns it on
    (GC-A09, default off).
    """
    p = max(0.0, float(pitch or 0))
    k = math.sqrt(1.0 + (p / 12.0) ** 2)
    along = (max(0.0, float(overhang_in or 0)) + T.ICE_BARRIER_INSIDE_WALL_IN) * k
    if p + 1e-9 >= T.ICE_BARRIER_STEEP_PITCH:
        along = max(along, T.ICE_BARRIER_STEEP_ALONG_SLOPE_IN)
    return max(1, int(ceil_qty(along / float(roll_width_in) - 1e-9)))


# -- 10:29 (GC-check-B3) ---------------------------------------------------------

def resolved_frost_depth_in(frost_depth_in=None) -> tuple[float, str]:
    """(depth used, raise-note or '').

    B3 GC 14:53: 24 in (DEFAULT_FROST_DEPTH_IN) is a floor. A missing or
    invalid value (0, NaN, > 120, non-numeric) uses the floor with no raise
    note (the confirm-local warning covers that). A value under 24 but > 0
    is used as 24, with 'Frost depth X in raised to the 24 in minimum.'
    A value 24..120 is used as entered.
    """
    floor = float(T.DEFAULT_FROST_DEPTH_IN)
    if not frost_depth_is_set(frost_depth_in):
        return floor, ''
    f = float(frost_depth_in)
    if f + 1e-9 < floor:
        x = int(f) if abs(f - round(f)) < 1e-9 else f
        return floor, f'Frost depth {x:g} in raised to the {int(floor)} in minimum.'
    return f, ''


def frost_raised_note(frost_depth_in=None) -> str:
    """Takeoff note when a saved frost depth is under the 24 in floor."""
    return resolved_frost_depth_in(frost_depth_in)[1]


def footing_bottom_in(frost_depth_in: float | None = None) -> float:
    """Footing bottom below grade (in): max(24 in floor, job frost).

    Owner 2026-12-06: frost depth is a 24 in minimum. Deeper only if the
    job frost is greater (2024 IRC R403.1.4.1, Table R301.2). The IRC
    R403.1.4 12 in minimum stays in FOOTING_MIN_DEPTH_IN.
    """
    return resolved_frost_depth_in(frost_depth_in)[0]


def pier_footing_depth_in(footing_depth_in, frost_depth_in=None) -> float:
    """Tube / pier / post-hole depth (in): at least the frost floor."""
    try:
        d = float(footing_depth_in or 0)
    except (TypeError, ValueError):
        d = 0.0
    if d != d or d <= 0:
        d = 0.0
    return max(d, footing_bottom_in(frost_depth_in))


def slab_edge_bottom_in(frost_depth_in=None,
                        existing_depth_in: float = SLAB_FORM_EXISTING_IN) -> float:
    """Bottom of a slab turned-down edge / perimeter footing, below grade.

    B3 GC 15:30 (R403.1.4; FPSF R403.3 is not designed): at least
    footing_bottom_in() (the 24 in floor, or the job frost if deeper),
    and never shallower than an already-listed edge (the 8 in 2x8 forms).
    """
    try:
        e = float(existing_depth_in or 0)
    except (TypeError, ValueError):
        e = 0.0
    if e != e or e < 0:
        e = 0.0
    return max(e, footing_bottom_in(frost_depth_in))


def slab_edge_centerline_ft(perim_ft: float,
                            width_in: float = SLAB_EDGE_WIDTH_IN) -> float:
    """Centerline length of a rectangular perimeter strip of width W.

    Outer perimeter P times width double-counts a W×W square at each of
    the four corners. Centerline length is P - 4W (same as the 3D edge
    prism). Never negative on a tiny plan.
    """
    w_ft = float(width_in) / 12.0
    return max(0.0, float(perim_ft or 0) - 4.0 * w_ft)


def slab_edge_prism_cuft(perim_ft: float, depth_in: float,
                         width_in: float = SLAB_EDGE_WIDTH_IN) -> float:
    """Volume (cu ft) of a rectangular perimeter strip: (P - 4W) × W × H."""
    return (slab_edge_centerline_ft(perim_ft, width_in)
            * (float(width_in) / 12.0)
            * (max(0.0, float(depth_in)) / 12.0))


def slab_edge_extra_cuft(perim_ft: float, frost_depth_in=None,
                         existing_depth_in: float = SLAB_FORM_EXISTING_IN,
                         width_in: float = SLAB_EDGE_WIDTH_IN,
                         slab_thick_in: float = SLAB_THICK_IN) -> float:
    """Extra concrete (cu ft) in the downturn below the 4 in slab, no
    double-count of the slab thickness already in the pad pour.

    B3 16:06: uses the centerline length (P - 4W), not P, so the 16×16
    corner squares are not poured twice.
    """
    bot = slab_edge_bottom_in(frost_depth_in, existing_depth_in)
    extra_in = max(0.0, bot - float(slab_thick_in))
    return slab_edge_prism_cuft(perim_ft, extra_in, width_in)


def slab_edge_form_courses(exposed_in: float | None = None) -> int:
    """2×8 form courses for the *exposed* slab edge only.

    A trenched edge is earth-formed below grade (owner 4:06 / GC follow-up).
    Default exposed height is the 4 in pad; more courses only when the
    drawn exposed height needs them.
    """
    if exposed_in is None:
        exposed_in = SLAB_THICK_IN
    try:
        h = float(exposed_in)
    except (TypeError, ValueError):
        h = SLAB_THICK_IN
    if h != h or h < 0:
        h = 0.0
    return max(1, int(ceil_qty(h / SLAB_FORM_EXISTING_IN - 1e-9)))


# #4 bar: 4/8 in diameter. Typical lap is 40 bar diameters (20 in for #4).
REBAR_STOCK_FT = 10.0
REBAR_LAP_DIAMETERS = 40.0


def bar_diameter_in(size: int = 4) -> float:
    """Nominal bar diameter (in): #4 is 4/8 = 0.5 in."""
    return float(size) / 8.0


def bar_lap_in(size: int = 4, diameters: float = REBAR_LAP_DIAMETERS) -> float:
    """Lap length (in): 40 bar diameters (20 in for #4)."""
    return bar_diameter_in(size) * float(diameters)


def continuous_bar_pieces(run_ft: float, n_bars: int = 2,
                          stock_ft: float = REBAR_STOCK_FT,
                          lap_in: float | None = None,
                          closed: bool = True) -> int:
    """Sticks of stock for continuous / lapped rebar.

    GC 16:28: sticks = ceil_qty(run / (stock − lap)) × bars. A 128 lf
    closed loop with 10 ft stock and a 20 in lap is ceil(128 / 8.333)
    = 16 sticks per bar, × 2 = 32. One helper for the slab-edge ring,
    the crawl footing, and any other lapped rebar line (poured footing
    and horizontal wall bars). The run is the bar path (outer perimeter
    for a closed footing / edge, not the concrete centerline). ``closed``
    is accepted for callers; the formula is the same. Corner bends are
    not added (optional).
    """
    run = max(0.0, float(run_ft or 0))
    bars = max(0, int(n_bars or 0))
    stock = float(stock_ft or REBAR_STOCK_FT)
    if stock <= 0 or bars == 0 or run <= 0:
        return 0
    if lap_in is None:
        lap_in = bar_lap_in(4)
    lap_ft = max(0.0, float(lap_in) / 12.0)
    effective = stock - lap_ft
    if effective <= 1e-9:
        return int(ceil_qty(run / stock)) * bars
    return int(ceil_qty(run / effective)) * bars


# B3 GC 14:53 (owner: 24 in minimum): this warning shows on every job
# with footings until the job has a frost depth.
FROST_CONFIRM_WARNING = (
    f'{T.DEFAULT_FROST_DEPTH_IN} in minimum used; confirm local frost depth '
    'with the building department, code may require deeper.')

# B3 GC 15:30: slab jobs (R403.1.4; FPSF R403.3 is not designed).
FROST_CONFIRM_WARNING_SLAB = (
    f'Slab edge/perimeter footing taken to {T.DEFAULT_FROST_DEPTH_IN} in minimum '
    'frost depth; confirm local frost depth (code may require deeper). '
    'Frost-protected shallow foundations (R403.3) not designed by DennCad.')


def frost_depth_is_set(frost_depth_in) -> bool:
    """B3 GC 14:27: a saved job frost depth counts only when it is a number
    > 0 and <= T.FROST_DEPTH_MAX_IN (120 in); anything else is ignored and
    the 'confirm local frost depth' warning stays."""
    if isinstance(frost_depth_in, bool) or frost_depth_in is None:
        return False
    try:
        f = float(frost_depth_in)
    except (TypeError, ValueError):
        return False
    return f == f and 0.0 < f <= T.FROST_DEPTH_MAX_IN


def frost_confirm_warning(frost_depth_in) -> str:
    """The 'confirm local frost depth' text when no frost depth was entered
    for the job, else ''. The takeoff uses frost_confirm_job_warning (B3 GC
    12:54: on every job with footings until a frost depth is set)."""
    return '' if frost_depth_is_set(frost_depth_in) else FROST_CONFIRM_WARNING


_FOOTING_LINE_RE = re.compile(r'footing|footer|sonotube|tube form|post hole', re.I)


_SLAB_EDGE_RE = re.compile(r'slab edge|perimeter footing', re.I)


def frost_confirm_job_warning(descriptions, frost_depth_set: bool) -> str:
    """Confirm-local frost warning for a job whose list has footings when
    no frost depth was set; else ''. Slab edge / perimeter footing jobs
    get FROST_CONFIRM_WARNING_SLAB (B3 GC 15:30)."""
    if frost_depth_set:
        return ''
    descs = [str(d or '') for d in descriptions or ()]
    if any(_SLAB_EDGE_RE.search(d) for d in descs):
        return FROST_CONFIRM_WARNING_SLAB
    if any(_FOOTING_LINE_RE.search(d) for d in descs):
        return FROST_CONFIRM_WARNING
    return ''


def footing_above_frost_warning(footing_bottom: float, frost_depth_in: float | None,
                                what: str = 'Footing') -> str | None:
    """Warning when a footing bottom is shallower than the frost depth."""
    try:
        f = float(frost_depth_in or 0)
        b = float(footing_bottom or 0)
    except (TypeError, ValueError):
        return None
    if b + 1e-9 >= f:
        return None
    return (f'{what} bottom {b:g} in below grade is above the {f:g} in frost depth; '
            f'extend it below the frost line ({T.cite("footing_depth")} / '
            f'{T.FROST_PROTECTION_SECTION}).')


ICE_BARRIER_EXEMPT_TYPES = ('garage', 'shed', 'carport', 'gazebo', 'pole_barn')


def ice_barrier_exempt(building_type: str, conditioned: bool = False,
                       attached: bool = False) -> bool:
    """2024 IRC R905.1.2 exception: detached accessory structures with no
    conditioned floor area need no ice barrier. The project types listed in
    ICE_BARRIER_EXEMPT_TYPES are detached and unconditioned in DennCad.

    GC 11:15: detached unconditioned pole barns are exempt too; attached or
    conditioned ones are not. DennCad has no attached/conditioned flag for a
    pole barn (a pole barn project is a free-standing building), so it is
    exempt as detached. ``conditioned=True`` or ``attached=True`` (for a
    future flag) removes the exemption for any type."""
    if conditioned or attached:
        return False
    return str(building_type or '').strip().lower() in ICE_BARRIER_EXEMPT_TYPES



# -- Deck feature (GC deck ruling, Dec 13 2026) -------------------------------
# In takeoff_rules so no new runtime module needs a packaging allow-list entry.
import code_tables as _DDT
import irc2024_tables as _DDI

KINDS = ('Room', 'Deck', 'Porch', 'Patio', 'Garage')   # Garage: Cape Cod walk want 3
DECKING = ('5/4 wood', '2x', 'composite')
PRELIM = 'preliminary, not engineered'
JOIST_ORDER = ('2x6', '2x8', '2x10', '2x12')
BEAM_MEMBERS = ('2x8', '2x10', '2x12')
TOUCH_IN = 12.5          # a deck edge within this of a house wall / room edge is attached
STAIR_LANDING_IN = 36.0
MIN_FOOTING_DEPTH_IN = 24.0


def normalize_kind(v) -> str:
    t = str(v or '').strip().lower()
    for k in KINDS:
        if t == k.lower():
            return k
    return 'Room'


def stored_kind(d) -> str | None:
    """The Kind saved in the file, or None when the file has none (old files)."""
    if not isinstance(d, dict) or d.get('kind') in (None, ''):
        return None
    return normalize_kind(d.get('kind'))


def label_is_deck(label) -> bool:
    """One deck-name rule for the takeoff, Code Check and 3D: a word that
    starts with "deck" (Deck, Decks, Deck2, Back-Deck) or ends with it
    (Sundeck, Backdeck). Substring tests disagreed with the estimator's
    word test, so a "Sundeck" drew as a deck but was priced as a room."""
    for t in re.findall(r'[a-z]+', str(label or '').lower()):
        if t.startswith('deck') or t.endswith('deck'):
            return True
    return False


def effective_kind(d) -> str:
    """Kind first; with no Kind saved, the old name-says-"deck" rule."""
    k = stored_kind(d)
    if k is not None:
        return k
    return 'Deck' if label_is_deck((d or {}).get('label', '')) else 'Room'


def is_deck_like(d) -> bool:
    """Deck or Porch: deck framing, no walls or roof."""
    return effective_kind(d) in ('Deck', 'Porch')


def is_patio(d) -> bool:
    return effective_kind(d) == 'Patio'


def has_kind_deck(items) -> bool:
    return any(d.get('type') == 'room' and stored_kind(d) in ('Deck', 'Porch', 'Patio')
               for d in items or [])


def _f(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _box(d):
    x, y = _f(d.get('x')), _f(d.get('y'))
    return x, y, x + _f(d.get('w')), y + _f(d.get('h'))


def _depth(size) -> int:
    try:
        return int(str(size).split('x', 1)[1])
    except (IndexError, ValueError):
        return 0


def _overlap(a0, a1, b0, b1) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


# ── attachment ───────────────────────────────────────────────────────────────

def _house_box(h):
    """Plan box of a house room or wall (a wall is its segment's box), else None."""
    t = h.get('type')
    if t == 'room':
        if is_deck_like(h) or is_patio(h):
            return None
        return _box(h)
    if t == 'wall':
        if str(h.get('wall_type') or '').lower() == 'interior':
            return None
        try:
            xa, ya, xb, yb = (float(h['x1']), float(h['y1']), float(h['x2']), float(h['y2']))
        except (KeyError, TypeError, ValueError):
            return None
        return min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)
    return None


def touching_edges(bb, house_items, tol=None) -> list[str]:
    """Deck edges ('x0','x1','y0','y1') within tol (default TOUCH_IN) of a house room or
    exterior wall, with at least 12 in of overlap along the edge."""
    tol = TOUCH_IN if tol is None else float(tol)
    x0, y0, x1, y1 = bb
    hits = set()
    for h in house_items or []:
        hb = _house_box(h)
        if hb is None:
            continue
        hx0, hy0, hx1, hy1 = hb
        if _overlap(y0, y1, hy0, hy1) >= 12.0:
            if abs(x0 - hx1) <= tol or hx0 - tol <= x0 <= hx1:
                hits.add('x0')
            if abs(x1 - hx0) <= tol or hx0 <= x1 <= hx1 + tol:
                hits.add('x1')
        if _overlap(x0, x1, hx0, hx1) >= 12.0:
            if abs(y0 - hy1) <= tol or hy0 - tol <= y0 <= hy1:
                hits.add('y0')
            if abs(y1 - hy0) <= tol or hy0 <= y1 <= hy1 + tol:
                hits.add('y1')
    return [e for e in ('x0', 'x1', 'y0', 'y1') if e in hits]


def ledger_allowed(settings, house_items=None) -> tuple[bool, str]:
    """A ledger needs a floor band (not a slab), no veneer and no cantilevered floor."""
    if settings is not None and str(getattr(settings, 'foundation_type', '') or '') == 'slab':
        return False, 'slab house: no floor band for a ledger'
    sid = str(getattr(settings, 'siding_type', '') or '').lower() if settings is not None else ''
    if 'masonry' in sid or 'brick' in sid or 'veneer' in sid:
        return False, 'veneer wall: no ledger (R507.9.1.1)'
    for h in house_items or []:
        if h.get('floor_cantilever') or h.get('cantilevered_floor'):
            return False, 'cantilevered floor: no ledger'
        if 'veneer' in str(h.get('label', '')).lower() and h.get('type') == 'wall':
            return False, 'veneer wall: no ledger (R507.9.1.1)'
    return True, ''


def auto_attachment(bb, house_items, settings=None) -> tuple[str, str | None, str]:
    ok, why = ledger_allowed(settings, house_items)
    edges = touching_edges(bb, house_items)
    if edges and ok:
        return 'attached', edges[0], ''
    if edges and not ok:
        return 'freestanding', None, why
    return 'freestanding', None, 'no edge touches a house wall'


# ── member picks ─────────────────────────────────────────────────────────────

def max_joist_spacing(decking: str, diagonal: bool) -> float:
    """Decking limits on joist spacing: 5/4 wood 16, 2x 24; diagonal 12 / 16."""
    two_by = str(decking) == '2x'
    if diagonal:
        return 16.0 if two_by else 12.0
    return 24.0 if two_by else 16.0


def pick_joist(span_ft: float, spacing_in: float, species='SP') -> tuple[str | None, float]:
    """Smallest R507.6 joist (No. 2) whose table span covers span_ft."""
    book = _DDT.span_table_for(_DDT.DECK_JOIST_SPANS_BY_SPECIES, species) \
        if hasattr(_DDT, 'span_table_for') else _DDT.DECK_JOIST_SPANS_BY_SPECIES.get(species, {})
    sp = int(spacing_in) if int(spacing_in) in (12, 16, 24) else 16
    for size in JOIST_ORDER:
        mx = (book.get(size) or {}).get(sp)
        if mx is not None and span_ft <= float(mx) + 0.005:
            return size, float(mx)
    return None, 0.0


def pick_beam(joist_span_ft: float, beam_len_ft: float, species=None):
    """Beam and post spacing from 2024 R507.5(1). Default 2-ply 2x10; a longer
    joist span reads the next column up (the table read is conservative).
    Post spacing = table max rounded down to whole feet, at least 2 bays."""
    order = [(2, '2x10'), (2, '2x12'), (3, '2x10'), (3, '2x12')]
    for plies, size in order:
        mx, _ed = _DDT.max_deck_beam_span_2024(size, plies, joist_span_ft, species)
        if mx is None or mx <= 0:
            continue
        sp = float(math.floor(float(mx) + 1e-9))
        if sp < 1.0:
            continue
        bays = max(2, int(math.ceil(beam_len_ft / sp - 1e-9)))
        return {'plies': plies, 'member': size, 'table_max_ft': float(mx),
                'post_spacing_ft': beam_len_ft / bays, 'bays': bays, 'pe': False}
    return {'plies': 3, 'member': '2x12', 'table_max_ft': None,
            'post_spacing_ft': beam_len_ft / 2.0, 'bays': 2, 'pe': True}


def pick_post(height_ft: float, plies: int, want: str | None = None) -> tuple[str, bool]:
    """6x6 default. 4x4 only when asked and R507.4 allows it at this height with a
    2-ply beam. Past the 6x6 table height: PE."""
    h4 = float(_DDT.POST_MAX_HEIGHTS.get('4x4', 8.0))
    h6 = float(_DDT.POST_MAX_HEIGHTS.get('6x6', 14.0))
    if want == '4x4' and plies <= 2 and height_ft <= h4 + 1e-9:
        return '4x4', False
    return '6x6', height_ft > h6 + 1e-9


def stair_design(height_in: float) -> dict:
    h = max(0.0, float(height_in or 0))
    risers = int(math.ceil(h / _DDT.STAIR_MAX_RISER_IN - 1e-9)) if h > 0.5 else 0
    riser = h / risers if risers else 0.0
    treads = max(0, risers - 1)
    return {'risers': risers, 'riser_in': riser, 'treads': treads,
            'tread_in': _DDT.STAIR_MIN_TREAD_IN, 'width_in': _DDT.STAIR_MIN_WIDTH_IN,
            'run_in': treads * _DDT.STAIR_MIN_TREAD_IN,
            'handrail': risers >= _DDT.HANDRAIL_MIN_RISERS,
            'handrail_height_in': _DDT.HANDRAIL_HEIGHT_IN,
            'landing_in': STAIR_LANDING_IN}


def guard_required(height_in: float) -> bool:
    return float(height_in or 0) > _DDT.GUARD_REQUIRED_ABOVE_IN + 1e-9


# ── the design ───────────────────────────────────────────────────────────────

# Walking-surface height a Deck / Porch is designed at when none is entered.
DECK_DEFAULT_HEIGHT_IN = 36.0


def design_deck(deck: dict, house_items=None, settings=None, fixtures=None) -> dict:
    """Full framing design for one Deck / Porch / Patio room dict."""
    kind = effective_kind(deck)
    bb = _box(deck)
    x0, y0, x1, y1 = bb
    W, H = x1 - x0, y1 - y0
    flags: list[str] = []
    notes: list[str] = []
    warnings: list[str] = []          # visible Code Check WARN rows (a setting was overridden)
    height = deck.get('deck_height_in')
    height = (_f(height, DECK_DEFAULT_HEIGHT_IN) if height not in (None, '')
              else DECK_DEFAULT_HEIGHT_IN)
    out = {'kind': kind, 'bb': bb, 'height_in': height, 'flags': flags, 'notes': notes, 'warnings': warnings,
           'preliminary': PRELIM, 'label': str(deck.get('label') or kind)}
    if kind == 'Patio':
        out.update({'patio': True, 'attachment': 'slab', 'beams': []})
        return out

    snow = _f(getattr(settings, 'ground_snow_psf', 0)) if settings is not None else 0.0
    species = 'SP'
    decking = str(deck.get('decking') or '5/4 wood')
    if decking not in DECKING:
        decking = '5/4 wood'
    diag = str(deck.get('decking_dir') or 'perp').lower().startswith('diag')
    spacing = _f(deck.get('joist_spacing'), 16.0) or 16.0
    lim = max_joist_spacing(decking, diag)
    if spacing > lim + 1e-9:
        notes.append(f'Joist spacing {spacing:g}" reduced to {lim:g}" for {decking}'
                     + (' laid diagonal' if diag else ''))
        spacing = lim

    want = str(deck.get('attachment') or 'auto').lower()
    auto, edge, why = auto_attachment(bb, house_items, settings)
    if want == 'attached':
        ok, lwhy = ledger_allowed(settings, house_items)
        edges = touching_edges(bb, house_items)
        if ok and edges:
            attach, edge = 'attached', edges[0]
        else:
            attach, edge = 'freestanding', None
            why2 = lwhy or (f'no house wall or room edge within {TOUCH_IN:g} in of the deck')
            msg = f'Attachment set to attached, but {why2}: designed as freestanding'
            notes.append(msg)
            warnings.append(msg)
    elif want == 'freestanding':
        attach, edge = 'freestanding', None
    else:
        attach = auto
        if why and touching_edges(bb, house_items):
            notes.append(why + ': freestanding')

    jd = str(deck.get('joist_dir') or 'auto').lower()
    if attach == 'attached':
        # joists run perpendicular to the ledger
        jaxis = 'y' if edge in ('y0', 'y1') else 'x'
    elif jd in ('x', 'y'):
        jaxis = jd
    else:
        jaxis = 'x' if W <= H else 'y'      # joists span the shorter side
    # ledger_in: length along the ledger / beam line; span_in: along the joists
    if jaxis == 'y':
        ledger_in, span_in = W, H
    else:
        ledger_in, span_in = H, W
    L_ft, span_ft = ledger_in / 12.0, span_in / 12.0

    joist, jmax = pick_joist(span_ft, spacing, species)
    beams_n = 1 if attach == 'attached' else 2
    joist_span_ft = span_ft
    if joist is None:
        # past the table: add an intermediate beam, splitting the span
        joist_span_ft = span_ft / 2.0
        beams_n += 1
        joist, jmax = pick_joist(joist_span_ft, spacing, species)
        if joist is None:
            joist = '2x12'
            flags.append(f'Joist span {span_ft:.1f} ft is past R507.6 even with an added beam: PE')
        else:
            notes.append(f'Joist span {span_ft:.1f} ft is past R507.6: intermediate beam added')
    n_joists = int(math.ceil(ledger_in / spacing - 1e-9)) + 1

    beam = pick_beam(joist_span_ft, L_ft, None)
    if beam['pe']:
        flags.append('Beam past R507.5(1): PE')
    post, post_pe = pick_post(height / 12.0, beam['plies'], deck.get('post_size'))
    if post_pe:
        flags.append(f'Post height {height / 12.0:.1f} ft is past R507.4: PE')
    if snow > 40.0 + 1e-9:
        flags.append(f'Ground snow {snow:.0f} psf is over 40 psf: PE')
    for fx in fixtures or []:
        if 'hottub' in str(fx.get('kind', '')).lower() or 'hot tub' in str(fx.get('label', '')).lower():
            fx0, fy0, fx1, fy1 = _box(fx)
            if _overlap(x0, x1, fx0, fx1) > 0 and _overlap(y0, y1, fy0, fy1) > 0:
                flags.append('Hot tub on deck: PE')
                break

    # beam positions along the joist axis (distance from the low edge), cantilever <= L/4
    cant = min(24.0, span_in / 4.0) if beams_n >= 1 else 0.0
    if attach == 'attached':
        far = span_in if edge in ('y0', 'x0') else 0.0
        beam_s = [far - cant if far else cant]
        if beams_n > 1:
            beam_s.append(span_in / 2.0)
    else:
        beam_s = [cant, span_in - cant]
        if beams_n > 2:
            beam_s.append(span_in / 2.0)
    per_beam = beam['bays'] + 1
    posts = [ledger_in * i / beam['bays'] for i in range(per_beam)]

    # footings: R507.3.1 by tributary area (inner post governs)
    trib = (joist_span_ft / 2.0) * beam['post_spacing_ft']
    if attach == 'freestanding' and beams_n == 2:
        trib = (span_ft / 2.0) * beam['post_spacing_ft']
    dia = _DDT.deck_footing_order_dia_in(trib, 12, max(40.0, snow))
    if dia is None:
        flags.append(f'Footing tributary {trib:.0f} sq ft is past R507.3.1: PE')
    drawn_depth = _f(deck.get('footing_depth_in'), 0.0)
    depth = max(MIN_FOOTING_DEPTH_IN, drawn_depth)

    ledger = None
    if attach == 'attached':
        import takeoff_rules as tr
        lsize = tr.deck_ledger_size(joist)
        n_lag, lag_oc, lag_past = tr.deck_ledger_fastener_count(ledger_in, joist_span_ft)
        if lag_past:
            flags.append('Ledger joist span past R507.9.1.3(1): PE')
        ledger = {'edge': edge, 'size': lsize, 'lags': n_lag, 'lag_oc_in': lag_oc,
                  'lag_end_in': _DDI.DECK_LEDGER_END_DIST_IN, 'flashing': 'Z-flashing',
                  'hold_downs': _DDI.DECK_LATERAL_HOLDDOWNS,
                  'hold_down_lb': _DDI.DECK_LATERAL_HOLDDOWN_LB}
    else:
        notes.append('Freestanding: beams at both ends, no ledger; add lateral bracing '
                     '(knee braces or diagonal bracing) per R507.9.2 / design')

    out.update({
        'patio': False, 'attachment': attach, 'edge': edge, 'joist_axis': jaxis,
        'ledger_in': ledger_in, 'span_in': span_in, 'spacing': spacing,
        'decking': decking, 'decking_diagonal': diag, 'decking_gap_in': 0.125,
        'joist_size': joist, 'joist_max_ft': jmax, 'n_joists': n_joists,
        'joist_span_ft': joist_span_ft, 'cantilever_in': cant,
        'beams': beam_s, 'beam_plies': beam['plies'], 'beam_member': beam['member'],
        'beam_table_max_ft': beam['table_max_ft'], 'post_spacing_ft': beam['post_spacing_ft'],
        'bays': beam['bays'], 'posts': posts, 'posts_per_beam': per_beam,
        'post_size': post, 'footing_trib_ft2': trib, 'footing_dia_in': dia,
        'footing_depth_in': depth,
        'footing_note': 'Footings at least 24 in deep and below local frost depth',
        'ledger': ledger, 'guard': guard_required(height),
        'guard_height_in': _DDT.GUARD_MIN_HEIGHT_IN, 'baluster_gap_in': _DDT.GUARD_MAX_OPENING_IN,
        'stairs': stair_design(height),
    })
    # Hillside walk want 1: railing material and stairs to grade (on / off). The
    # stair side placement rule is unchanged.
    rail = str(deck.get('rail_material') or 'vinyl')
    out['rail_material'] = rail if rail in ('vinyl', 'wood', 'composite', 'aluminum', 'cable') else 'vinyl'
    if str(deck.get('stairs_to_grade') or 'auto') == 'none':
        out['stairs'] = stair_design(0)
        out['stairs_off'] = True
        notes.append('No stairs to grade (set in Properties)')
    return out


def kind_decks(items):
    return [d for d in items or [] if d.get('type') == 'room'
            and stored_kind(d) in ('Deck', 'Porch', 'Patio')]


def designs_for(items, settings=None):
    house = [d for d in items or [] if d.get('type') in ('room', 'wall')]
    fx = [d for d in items or [] if d.get('type') == 'fixture']
    return [(d, design_deck(d, house, settings, fx)) for d in kind_decks(items)]


def add_estimator_lines(est, report, items, settings) -> None:
    """Estimator deck lines for Kind decks, from design_deck."""
    cat = getattr(est, 'CAT_DECKS', 'Decks')
    for d, g in designs_for(items, settings):
        lab = str(d.get('label') or '').strip() or g['kind']
        pre = f'{lab}: '
        tag = f' ({PRELIM})'
        if g.get('patio'):
            x0, y0, x1, y1 = g['bb']
            report.add(cat, pre + 'concrete patio slab 4"', round((x1 - x0) * (y1 - y0) / 144.0, 1),
                       'sqft', 'Patio: slab, no framing' + tag)
            continue
        L_ft = g['ledger_in'] / 12.0
        span_ft = g['span_in'] / 12.0
        report.add(cat, f"{pre}PT {g['joist_size']} deck joists @ {g['spacing']:g}\" o.c.",
                   g['n_joists'], 'pcs', f"R507.6 SP No. 2; span {g['joist_span_ft']:.1f} ft" + tag)
        nb = len(g['beams'])
        report.add(cat, f"{pre}PT ({g['beam_plies']}) {g['beam_member']} beam x {L_ft:.1f} ft",
                   nb, 'pcs', 'R507.5(1); post spacing '
                   f"{g['post_spacing_ft']:.1f} ft, {g['bays']} bays" + tag)
        nposts = g['posts_per_beam'] * nb
        report.add(cat, f"{pre}{g['post_size']} posts", nposts, 'pcs', 'R507.4' + tag)
        if g.get('footing_dia_in'):
            report.add(cat, f"{pre}{g['footing_dia_in']}\" round footings, "
                       f"{g['footing_depth_in']:.0f}\" min depth", nposts, 'each',
                       f"R507.3.1 tributary {g['footing_trib_ft2']:.0f} sq ft; " + g['footing_note'] + tag)
        led = g.get('ledger')
        if led:
            report.add(cat, f"{pre}PT {led['size']} ledger x {L_ft:.1f} ft", 1, 'pcs',
                       '2x8 minimum, never smaller than the joist (R507.9.1.1)' + tag)
            report.add(cat, f'{pre}1/2" ledger lag screws', led['lags'], 'each',
                       f"{led['lag_oc_in']:g}\" o.c., {led['lag_end_in']:g}\" from the ends "
                       '(R507.9.1.3(1))' + tag)
            report.add(cat, pre + led['flashing'], 1, 'pcs', 'ledger flashing' + tag)
            report.add(cat, f"{pre}lateral hold-down {led['hold_down_lb']} lb",
                       led['hold_downs'], 'each', 'within 24" of each end (R507.9.2)' + tag)
        else:
            report.add(cat, pre + 'lateral bracing (freestanding)', 1, 'note',
                       'beams at both ends, no ledger' + tag)
        area = L_ft * span_ft
        report.add(cat, f"{pre}{g['decking']} decking" + (' (diagonal)' if g['decking_diagonal'] else ''),
                   round(area * 1.1, 1), 'sqft', '1/8" gap; perpendicular to the joists' + tag)
        if g['guard']:
            per = 2 * (L_ft + span_ft) - (L_ft if led else 0)
            _rm = g.get('rail_material') or 'vinyl'
            report.add(cat, f'{pre}guard {g["guard_height_in"]:g}" high, '
                       f'{g["baluster_gap_in"]:g}" balusters'
                       + ('' if _rm == 'vinyl' else f', {_rm} railing'), round(per, 1), 'lf',
                       'more than 30" above grade (R312.1)' + tag)
        st = g['stairs']
        if st['risers']:
            report.add(cat, f"{pre}stairs {st['width_in']:g}\" wide: {st['risers']} risers",
                       1, 'flight', f"riser {st['riser_in']:.2f}\", tread {st['tread_in']:g}\""
                       + ('; handrail 34-38"' if st['handrail'] else '')
                       + f"; {st['landing_in']:g}\" landing" + tag)
        for f in list(g.get('warnings') or []) + list(g['flags']):
            w = f'{pre}{f} ({PRELIM})'
            if hasattr(report, 'warnings') and w not in report.warnings:
                report.warnings.append(w)


def house_items(items):
    """Scene items without the Deck / Porch / Patio Kind rooms: the house takeoff and the
    legacy Code Check must not count them as rooms (their lines come from design_deck)."""
    return [d for d in items or []
            if not (d.get('type') == 'room' and stored_kind(d) in ('Deck', 'Porch', 'Patio'))]
