"""
code_checks_irc.py - 2024 IRC life-safety and framing rows for Code Check.

CodeChecker.run (estimator.py) calls run_irc_checks() after its own span,
footing and header checks. Every row names its IRC section in the element
column, so the Results table shows the citation without a new column.

What each row can see is limited to the drawing and the estimator settings.
Where the drawing does not carry the value a section limits (sill height,
headroom, net clear opening, connector capacity), the row says so and is a
WARN, never an OK.

Sections covered:
  R311.7    stairs: width, riser/tread run, flight rise, headroom, spiral, ships ladder
  R311.7.8  stair handrails
  R312      guards at raised deck surfaces
  R310      bedroom and basement emergency escape openings (5.7 / 5.0 sf)
  R403.1.6  foundation anchor bolts
  R602.3    stud size, spacing and height, Table R602.3(5)
  R302.11 / R602.8  fireblocking
  R802.11   roof uplift ties
  R802.10   engineered trusses (replaces the rafter span row; see estimator)
  R802.3    stick ridge: plumb cut vs 2x8, cathedral / no rafter ties
  R802.4    stick rafter span (table values already in code_tables)
  R802.5    stick ceiling joists: PE/supplier note when the table is not in the app
"""
from __future__ import annotations

import copy
import json
import logging
import math
import re

from code_tables import max_girder_span_in, girder_table_width_ft
from code_tables import (
    NOMINAL_TO_ACTUAL,
    STAIR_MIN_WIDTH_IN, STAIR_MIN_DRAWN_WIDTH_IN, STAIR_MIN_HEADROOM_IN, STAIR_MAX_FLIGHT_RISE_IN,
    STAIR_MAX_RISER_IN, STAIR_MIN_TREAD_IN, SPIRAL_MIN_WIDTH_IN,
    HANDRAIL_MIN_RISERS, HANDRAIL_HEIGHT_IN,
    STAIR_FIXTURE_KINDS, HANDRAIL_FIXTURES, GUARD_FIXTURES,
    FLOOR_SYSTEM_DEPTH_IN,
    GUARD_REQUIRED_ABOVE_IN, GUARD_MIN_HEIGHT_IN, GUARD_MAX_OPENING_IN,
    BALUSTER_WIDTH_IN, RAIL_TOP_IN,
    EGRESS_MIN_AREA_SF, EGRESS_MIN_AREA_GRADE_SF, EGRESS_MIN_HEIGHT_IN,
    EGRESS_MIN_WIDTH_IN, EGRESS_MAX_SILL_IN, GRADE_FLOOR_MAX_SILL_IN,
    BASEMENT_STORY, BASEMENT_EERO_EXEMPT_SF,
    EGRESS_DOOR_MIN_CLEAR_W_IN, EGRESS_DOOR_MIN_CLEAR_H_IN,
    DOOR_CLEAR_W_DEDUCT_IN, DOOR_CLEAR_H_DEDUCT_IN, EGRESS_DOOR_SIDE_HINGED_STYLES,
    HALLWAY_MIN_WIDTH_IN, EGRESS_WELL_MIN_AREA_SF, EGRESS_WELL_MIN_PROJECTION_IN,
    EGRESS_WELL_LADDER_DEPTH_IN, WINDOW_HEAD_HEIGHT_IN, DH_NET_FRAME_W_IN, DH_NET_FRAME_H_IN,
    ANCHOR_BOLT_MAX_SPACING_FT, ANCHOR_BOLT_END_MAX_IN, ANCHOR_BOLT_EMBED_IN,
    STUD_MAX_HEIGHT_BEARING_FT,
    FIREBLOCK_MAX_HORIZONTAL_FT,
    UPLIFT_TOENAIL_MAX_LB,
    UPLIFT_TABLE, UPLIFT_TABLE_SOURCE, UPLIFT_WIND_SPEEDS_MPH, UPLIFT_SPANS_FT,
    UPLIFT_SPACINGS_IN, UPLIFT_MAX_OVERHANG_IN, UPLIFT_MAX_MEAN_ROOF_HT_FT,
    UPLIFT_PITCH_SPLIT, UPLIFT_DEFAULT_WIND_MPH, UPLIFT_DEFAULT_EXPOSURE,
    TIE_UPLIFT_CAPACITY_LB,
    LUMBER_SPECIES_NAMES, normalize_species,
    stair_risers, stair_min_run_in, anchor_bolts_for_plate, stud_max_spacing,
)

_log = logging.getLogger(__name__)

# Takeoff description substrings this module matches (case-insensitive).
# QB: keep these stable in MaterialEstimator, or update the matchers here.
#   Anchor bolts (category 'Concrete & Footings'): 'anchor' AND '1/2"';
#       excluded: 'post base', 'wet concrete' (the deck post J-bolt line).
#   Roof ties (category 'Roof Framing'): 'hurricane', 'truss clip', 'rafter tie'.
#   Truss count, bought (category 'Roof Framing', unit 'each'): 'roof truss',
#       'gable-end truss' (includes 'hip girder roof truss').
#   Truss count, site-built (truss_source starts with 'site'; qb-r5 omits the
#       unit lines): parse 'x N trusses' in notes on 'truss top-chord lumber'
#       / 'truss bottom-chord lumber' (not web lumber, which is commons only).
#       If those notes are not usable: floor(eave_ft * 12 / truss_spacing_in) + 1
#       per roof mass, the same formula as MaterialEstimator._calc_trusses.
#   Roof tie product (category 'Roof Framing', same lines as the tie count):
#       model token 'h2.5a' (code_tables.TIE_UPLIFT_CAPACITY_LB). Any other tie
#       model is 'tie capacity unknown'.
#   Tie nails (category 'Roof Framing'): 'nail' AND ('connector' OR 'teco')
#       AND '1-1/2' - the capacity only holds for 0.131" x 1-1/2" nails.
#   Stair handrail (FIXTURE_MATERIALS[fixture_type] descriptions): 'handrail'.
#   House floor cantilevers (category 'Substructure'): the note on the first
#       line of each group, '<place>: joist span N ft is over 8 ft, so K dropped
#       cantilever(s) (P-2xS) carry the joists, B ft bays ... Posts about every
#       S ft'. Older files may still say girder(s). <place> is 'crawl space',
#       'second floor', 'third floor'.
_TAKEOFF_CAT_CONC = 'Concrete & Footings'
_TAKEOFF_CAT_ROOF = 'Roof Framing'

_DECKISH = ('deck', 'porch')
_OPEN_STRUCTURES = ('pergola', 'carport', 'gazebo', 'lean_to', 'pole_barn')
_BOLTED_FOUNDATIONS = ('concrete_wall', 'footer_block', 'slab')
_EXTERIOR_WALLS = ('exterior_6', 'exterior_8')
_EDGE_TOL_IN = 8.0      # a window/door this close to a room edge is on that wall
_NEAR_TOL_IN = 12.0     # a rail symbol this close to a stair belongs to it

_BEDROOM_RE = re.compile(r'bed|bdrm|\bbr\s*\d*\b|sleep|nursery', re.IGNORECASE)
_NOT_BEDROOM_RE = re.compile(r'bath|closet|w\.?i\.?c|laundry|hall', re.IGNORECASE)


# ── Order-independent scene order and lumber species ─────────────────────────

def _num(v) -> float:
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return 0.0


def _canon_key(d: dict) -> tuple:
    """Sort key that does not depend on scene order.

    Same idea as QB's room sort in the estimator (_rooms_from_sections._canon):
    enclosed before open, porch before deck, larger first, then label and
    position, and the item's own values as the last tie-break.
    """
    label = str(d.get('label', '') or '')
    low = label.lower()
    try:
        from estimator import MaterialEstimator
        kind = MaterialEstimator._room_kind(d, True)
    except Exception:
        kind = ('open' if _DECK_LABEL_RE.search(label)
                else 'garage' if 'garage' in low else 'conditioned')
    rank = {'conditioned': 0, 'garage': 1, 'open': 2}.get(kind, 1)
    open_rank = (0 if 'porch' in low else 1) if kind == 'open' else 0
    w, h = abs(_num(d.get('w'))), abs(_num(d.get('h')))
    x = d.get('x', d.get('x1'))
    y = d.get('y', d.get('y1'))
    return (str(d.get('type', '')), rank, open_rank, -round(w * h, 2), low,
            _num(x), _num(y), _num(d.get('x2')), _num(d.get('y2')),
            round(w, 2), round(h, 2), str(d.get('_story', '')),
            str(d.get('fixture_type', '')),
            json.dumps({k: v for k, v in d.items() if k != 'id'},
                       sort_keys=True, default=str))


def canonical_order(items) -> list[dict]:
    """The items in one fixed order, whatever order the scene gave them.

    Rows named by position in a list ('stair 1', 'bay 2', 'post 3', 'roof 1',
    'door 2') are numbered from this order, so the same drawing always gets
    the same row names.
    """
    return sorted(items or [], key=_canon_key)


def species_basis(ky) -> tuple[str | None, str]:
    """(species or None, text for the row) from ky['lumber_species'].

    SP, DF-L, HF or SPF. Missing or unrecognised reads the most conservative
    column of the span table and the row says so.
    """
    raw = (ky or {}).get('lumber_species')
    sp = normalize_species(raw)
    if sp:
        return sp, f'{LUMBER_SPECIES_NAMES[sp]} No. 2'
    why = ('lumber species not set' if raw in (None, '')
           else f'lumber species "{raw}" not recognised')
    return None, f'most conservative of SP / DF-L / HF / SPF No. 2 ({why})'


# ── Public entry point ───────────────────────────────────────────────────────

def run_irc_checks(report, scene_items: list[dict], settings,
                   ky: dict | None = None, takeoff=None) -> None:
    """Append the IRC rows to a CodeReport.

    takeoff is an optional MaterialReport. When it is None and a row needs
    to read what the estimator orders (anchor bolts, roof ties), the
    estimator is run once on copies of the items and settings.
    """
    all_items = canonical_order(scene_items)
    import takeoff_rules as _dk
    items = _dk.house_items(all_items)      # Deck / Porch / Patio Kind rooms are not house rooms
    lazy = _Takeoff(items, settings, takeoff)

    check_stairs(report, items, settings)
    check_guards(report, items, settings)
    check_egress(report, items, settings)
    check_means_of_egress(report, items, settings)
    check_anchor_bolts(report, items, settings, lazy)
    check_studs(report, items, settings)
    check_fireblocking(report, items, settings)
    check_uplift(report, items, settings, lazy, ky)
    check_kind_decks(report, all_items, settings)
    check_girders(report, items, settings, lazy)
    check_stick_roof_framing(report, items, settings, lazy)
    check_low_slope(report, items, settings)



def check_low_slope(report, items: list[dict], settings) -> None:
    """Low-slope roof rows (2024 IRC R905.2.2 / R905.1.1 / R905.10.2), one per
    roof plane and rule, including both faces of an off-centre ridge. Same
    planes and same text as the takeoff warning (estimator.roof_plane_pitches
    and irc2024_tables.low_slope_message); the numbers are baked into
    irc2024_tables, nothing is looked up."""
    if not bool(getattr(settings, 'include_roofing', True)):
        return
    import irc2024_tables as T
    from estimator import MaterialEstimator, roof_material_of
    est = MaterialEstimator()
    mat = roof_material_of(settings)
    seen = set()
    for plane, pitch in est.roof_plane_pitches(items, settings):
        kind = T.low_slope_finding(mat, pitch)
        if kind is None:
            continue
        msg = T.low_slope_message(plane, mat, pitch)
        if msg in seen:
            continue
        seen.add(msg)
        pt = T._pitch_text(pitch)
        if kind == 'shingle_not_allowed':
            sec, req = T.SHINGLE_SLOPE_SECTION, (
                f'shingles only on {T.SHINGLE_MIN_PITCH:g}:12 or steeper')
        elif kind == 'shingle_double_underlay':
            sec = f'{T.SHINGLE_SLOPE_SECTION} / {T.UNDERLAYMENT_SECTION}'
            req = (f'double underlayment below '
                   f'{T.SHINGLE_DOUBLE_UNDERLAY_BELOW_PITCH:g}:12')
        else:
            sec, req = T.METAL_SLOPE_SECTION, (
                f'lapped metal panels with no lap sealant: '
                f'{T.METAL_LAPPED_NO_SEALANT_MIN_PITCH:g}:12 or steeper')
        report.add(f'Roof slope {sec}', 'roof', f'{plane}: {pt}:12', req, msg, 'WARN')


def check_stick_roof_framing(report, items: list[dict], settings,
                             lazy=None) -> None:
    """Stick-built ridge and span flags (R802.3 / R802.4 / R802.5).

    Truss roofs are unchanged. Tables R802.5.1(1)/(2) are not in the repo, so that
    row is a supplier/PE note rather than an invented span.
    """
    if str(getattr(settings, 'roof_framing', 'stick')) == 'truss':
        return
    if not bool(getattr(settings, 'include_roof', False)):
        return
    from code_tables import min_rafter
    from roof_hardware_data import (
        RIDGE_2X8_DEPTH_IN, plumb_cut_depth_in, ridge_needs_engineered,
    )
    from estimator import (
        CEILING_JOIST_CENTER_BEARING_NOTE, ceiling_joists_have_center_bearing,
        room_ceiling_type, stick_listed_rafter_size, _room_is_open_ceiling,
    )
    pitch = float(getattr(settings, 'roof_pitch', 4) or 4)
    spacing = float(getattr(settings, 'rafter_spacing', 16) or 16)
    rooms = [d for d in (items or []) if d.get('type') == 'room']
    room_cath = any(room_ceiling_type(r) == 'cathedral'
                    and not _room_is_open_ceiling(r) for r in rooms)
    cathedral = bool(getattr(settings, 'cathedral_ceiling', False) or room_cath)
    # Horizontal run from the plan width when rooms are present.
    run_ft = 0.0
    drawn = [r for r in rafter_runs(items or [])] if any(
        d.get('type') == 'roof' for d in (items or [])) else []
    if drawn:
        # Drawn roof pieces: the longest real run, not the envelope of
        # every room (GC-check-OWNER5 P2-H3: 24.0 ft vs a 16 ft run).
        run_ft = max(r[1] for r in drawn)
    elif rooms:
        try:
            from estimator import MaterialEstimator
            span_ft = MaterialEstimator._plan_span(rooms)[0]
            run_ft = span_ft / 2.0
        except Exception:
            run_ft = 0.0
    listed = '2x6'
    if run_ft > 0:
        size_req = min_rafter(run_ft, spacing, getattr(settings, 'lumber_species', 'SP'))
        listed = stick_listed_rafter_size(size_req)
        order = ('2x4', '2x6', '2x8', '2x10', '2x12', '2x12+')
        req_i = order.index(size_req) if size_req in order else -1
        got_i = order.index(listed) if listed in order else -1
        if req_i > got_i:
            from estimator import IRC_EDITION, RAFTER_CITE
            req = (f'past {IRC_EDITION} {RAFTER_CITE}' if size_req == '2x12+'
                   else f'{size_req} ({IRC_EDITION} {RAFTER_CITE})')
            report.add('Rafter span R802.4.1', 'roof',
                       f'{listed} rafter at {spacing:g}" o.c. for a {run_ft:.1f} ft run',
                       req, f'{listed} listed; supplier/PE to confirm', 'WARN')
    plumb = plumb_cut_depth_in(listed, pitch)
    if cathedral or ridge_needs_engineered(pitch, cathedral=cathedral, rafter_size=listed):
        why = []
        if cathedral:
            why.append('no ceiling joists or rafter ties (cathedral)')
        if plumb > RIDGE_2X8_DEPTH_IN + 1e-9:
            why.append(
                f'plumb cut {plumb:.2f}" deeper than a 2x8 ({RIDGE_2X8_DEPTH_IN:g}")')
        report.add('Ridge R802.3', 'roof',
                   '; '.join(why) or 'engineered ridge required',
                   'ridge board not less in depth than the cut end, or a '
                   'ridge beam where ties are omitted (IRC R802.3)',
                   'engineered ridge beam (LVL), size by supplier or PE',
                   'WARN')
    if not cathedral:
        from estimator import IRC_EDITION, CEILING_JOIST_CITE
        if not any(getattr(i, 'element', '') == 'Ceiling joists R802.5'
                   for i in getattr(report, 'issues', []) or []):
            report.add('Ceiling joists R802.5', 'roof',
                       'Ceiling joist span Tables R802.5.1(1) and R802.5.1(2) are not in this app',
                       'supplier/PE check (no span value invented)',
                       '2x6 ceiling joists listed; PE/supplier to confirm span',
                       'WARN')
        lap_bad = None
        tk = lazy.lines() if lazy is not None else None
        if tk is not None:
            # The takeoff decides line by line (one board needs no lap; a
            # dropped ceiling beam carries a lap): warn when it flagged one.
            lap_bad = any(CEILING_JOIST_CENTER_BEARING_NOTE in (ln.notes or '')
                          for ln in tk)
        elif rooms:
            lap_bad = not ceiling_joists_have_center_bearing(rooms, items, settings)
        if lap_bad:
            report.add('Ceiling joists R802.5.2.1', 'roof',
                       CEILING_JOIST_CENTER_BEARING_NOTE,
                       'lap at a center bearing wall or beam (2024 IRC R802.5.2.1)',
                       'no center bearing wall or Cantilever/beam under the lap',
                       'WARN')


def add_truss_roof_row(report, settings, span_ft: float) -> None:
    """Row used instead of the rafter-size row when the roof is trussed.

    Table R802.4.1 sizes site-cut rafters. Engineered trusses are sized by
    their design drawings (R802.10.1), so a 2x12 rafter limit does not apply.
    """
    ttype = str(getattr(settings, 'truss_type', '') or 'fink')
    label = ttype.replace('_', ' ').title()
    sp = float(getattr(settings, 'truss_spacing_in', 24.0) or 24.0)
    report.add('Roof trusses R802.10.1', 'roof',
               f'Engineered {label} trusses over {span_ft:.1f} ft; '
               'rafter span Table R802.4.1 does not apply',
               'truss design drawings (R802.10.1)',
               f'{label} trusses @ {sp:g}" o.c.', 'OK')


# ── Helpers ──────────────────────────────────────────────────────────────────

class _Takeoff:
    """Runs the material estimator at most once, only if a row needs it."""

    def __init__(self, items, settings, report=None):
        self._items = items
        self._settings = settings
        self._report = report
        self._tried = report is not None
        self.error = ''          # last line of the traceback when the run failed

    def lines(self) -> list | None:
        if not self._tried:
            self._tried = True
            try:
                from estimator import MaterialEstimator
                self._report = MaterialEstimator().run(
                    copy.deepcopy(self._items), copy.deepcopy(self._settings))
            except Exception as exc:
                # Logged with the traceback; the rows that needed it say so.
                _log.exception('IRC code checks: MaterialEstimator.run failed')
                self.error = f'{type(exc).__name__}: {exc}'
                self._report = None
        return None if self._report is None else list(self._report.lines)

    def failed_text(self) -> str:
        return f'takeoff failed ({self.error}); see log' if self.error else ''


def _f(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _depth_in(size: str, default: float = 9.25) -> float:
    """Dressed depth of a nominal member ('2x10' -> 9.25, '3x10' -> 9.25)."""
    text = str(size or '').strip().lower()
    if '-' in text:
        text = text.split('-', 1)[1]
    if text in NOMINAL_TO_ACTUAL:
        return NOMINAL_TO_ACTUAL[text][1]
    if 'x' in text:
        tail = text.split('x', 1)[1]
        key = f'2x{tail}'
        if key in NOMINAL_TO_ACTUAL:
            return NOMINAL_TO_ACTUAL[key][1]
    return default


def story_rise_in(settings) -> float:
    """Floor-to-floor rise of one story: ceiling height + floor framing."""
    ceiling = _f(getattr(settings, 'ceiling_ht_ft', 8.0), 8.0) * 12.0
    fs = str(getattr(settings, 'floor_system', '') or '')
    if fs.endswith('_12'):
        fs = fs[:-3]    # qb-gc3: '2x10_12' / '2x12_12' are 2x10 / 2x12 at 12" o.c.
    if fs in FLOOR_SYSTEM_DEPTH_IN:
        floor = FLOOR_SYSTEM_DEPTH_IN[fs]
    else:
        floor = _depth_in(getattr(settings, 'joist_size', '2x10')) + 0.75
    return ceiling + floor


def deck_height_in(settings) -> float:
    """Deck walking surface above grade: post + beam + joist + 1" board."""
    post = _f(getattr(settings, 'post_height_ft', 3.0), 3.0) * 12.0
    beam = _depth_in(getattr(settings, 'beam_size', '3x10'))
    joist = _depth_in(getattr(settings, 'joist_size', '2x10'))
    return post + beam + joist + 1.0


def _story_of(d: dict) -> int:
    """Story number. Missing is the first floor; 0 is the basement."""
    v = d.get('_story')
    if v is None or v == '':
        return 1
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 1


def _story_span(items: list[dict], settings) -> tuple[int, int]:
    """(lowest, highest) story. A basement (0) extends the bottom."""
    top = max(1, int(_f(getattr(settings, 'num_stories', 1), 1) or 1))
    low = 1
    for d in items:
        st = _story_of(d)
        top = max(top, st)
        low = min(low, st)
    return low, top


def _stories(items: list[dict], settings) -> int:
    low, top = _story_span(items, settings)
    return top - low + 1


def first_floor_above_grade_in(settings) -> float:
    """Story-1 floor surface above grade, from the foundation settings."""
    ftype = str(getattr(settings, 'foundation_type', 'posts') or 'posts')
    floor = story_rise_in(settings) - _f(getattr(settings, 'ceiling_ht_ft', 8.0), 8.0) * 12.0
    if ftype == 'slab':
        return 8.0
    if ftype == 'footer_block':
        return _f(getattr(settings, 'crawl_space_ht_in', 30.0), 30.0) + floor
    if ftype == 'concrete_wall':
        return 8.0 + floor      # the takeoff carries the wall 8" above grade
    return deck_height_in(settings) - 1.0


def _rect(d: dict) -> tuple[float, float, float, float]:
    return (_f(d.get('x')), _f(d.get('y')), _f(d.get('w')), _f(d.get('h')))


def _near_rect(px: float, py: float, rect, tol: float) -> bool:
    x, y, w, h = rect
    return (x - tol) <= px <= (x + w + tol) and (y - tol) <= py <= (y + h + tol)


def _on_edge(px: float, py: float, rect, tol: float) -> bool:
    if not _near_rect(px, py, rect, tol):
        return False
    x, y, w, h = rect
    return min(abs(px - x), abs(px - (x + w)),
               abs(py - y), abs(py - (y + h))) <= tol


def _rects_touch(a, b, tol: float) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (bx > ax + aw + tol or bx + bw < ax - tol or
                by > ay + ah + tol or by + bh < ay - tol)


def _fixtures(items: list[dict], ids) -> list[dict]:
    ids = set(ids)
    return [d for d in items
            if d.get('type') == 'fixture' and d.get('fixture_type') in ids]


def _fmt_in(v: float) -> str:
    return f'{v:.0f}"' if abs(v - round(v)) < 0.05 else f'{v:.1f}"'


# ── R311.7 Stairs, R311.7.8 handrails ────────────────────────────────────────

def check_stairs(report, items: list[dict], settings) -> None:
    stairs = [d for d in items if d.get('type') == 'fixture'
              and d.get('fixture_type') in STAIR_FIXTURE_KINDS]
    if not stairs:
        return
    rails = _fixtures(items, HANDRAIL_FIXTURES + GUARD_FIXTURES)
    deckish = str(getattr(settings, 'building_type', '')) in _DECKISH
    rise0 = deck_height_in(settings) if deckish else story_rise_in(settings)
    rise_note0 = 'deck height' if deckish else 'one story'
    # OWNER5 (GC-17 P2-D2): a stair at a deck room with an entered Deck
    # height rises that height; it is an outside stair (no drywall), and the
    # deck takeoff orders its handrail (estimator _deck_stair_lines).
    deck_surfs = _deck_surfaces(items, settings)
    taken_off = str(getattr(settings, 'building_type', '')) in ('building', 'deck')
    any_inside = False

    try:
        from estimator import FIXTURE_MATERIALS as _fx_mat
    except Exception:
        _log.exception('IRC code checks: FIXTURE_MATERIALS import failed')
        _fx_mat = {}

    for idx, st in enumerate(canonical_order(stairs)):
        loc = f'stair {idx + 1}'
        kind = STAIR_FIXTURE_KINDS[st['fixture_type']]
        deck_s = next((s for s in deck_surfs if s.get('entered')
                       and _rects_touch(_rect(st), s['rect'], _NEAR_TOL_IN)), None)
        if deck_s is not None:
            rise, rise_note = deck_s['entered'], f"entered height of {deck_s['label']}"
        else:
            rise, rise_note = rise0, rise_note0
            any_inside = True
        w, h = _f(st.get('w')), _f(st.get('h'))
        if w <= 0 or h <= 0:
            report.add('Stair R311.7', loc,
                       'Stair symbol has no size in the drawing; width and run '
                       'cannot be checked',
                       f'width >= {_fmt_in(STAIR_MIN_WIDTH_IN)}, run per R311.7.5',
                       'size not in drawing', 'WARN')
            continue
        width, run = min(w, h), max(w, h)
        n = stair_risers(rise)

        if kind == 'ships':
            report.add('Ships ladder R311.7.12', loc,
                       'A ships ladder is not the required stair between stories '
                       '(R311.7.12 limits where it may serve)',
                       'stairway per R311.7, or a permitted ships-ladder use',
                       "ship's ladder symbol", 'WARN')
            continue

        if kind == 'spiral':
            radius = width / 2.0
            report.add('Spiral stair R311.7.10.1', loc,
                       'Spiral stair clear width (plan radius includes the center column)',
                       f'>= {_fmt_in(SPIRAL_MIN_WIDTH_IN)} clear',
                       f'{_fmt_in(radius)} radius drawn',
                       'ERROR' if radius < SPIRAL_MIN_WIDTH_IN else 'WARN')
        elif deck_s is not None:
            report.add('Stair width R311.7.1', loc,
                       'Outside deck stair, drawn width is the clear width (no drywall)',
                       f'>= {_fmt_in(STAIR_MIN_WIDTH_IN)} clear',
                       f'{_fmt_in(width)} drawn',
                       'ERROR' if width + 0.05 < STAIR_MIN_WIDTH_IN else 'OK')
        else:
            # Drawn width is to the framing; 1/2" drywall per side takes 1" off.
            if width + 0.05 < STAIR_MIN_WIDTH_IN:
                wsev, wnote = 'ERROR', 'under 36" even before drywall'
            elif width + 0.05 < STAIR_MIN_DRAWN_WIDTH_IN:
                wsev, wnote = 'WARN', 'clear width not modeled; drywall may leave < 36"'
            else:
                wsev, wnote = 'OK', 'clear >= 36" after 1/2" drywall each side'
            report.add('Stair width R311.7.1', loc,
                       'Stair width, drawn to the framing; clear width at the '
                       f'handrail is not modeled ({wnote})',
                       f'>= {_fmt_in(STAIR_MIN_DRAWN_WIDTH_IN)} framed '
                       f'(>= {_fmt_in(STAIR_MIN_WIDTH_IN)} clear)',
                       f'{_fmt_in(width)} drawn', wsev)

        if kind == 'straight':
            min_run = stair_min_run_in(rise)
            report.add('Stair riser/tread R311.7.5', loc,
                       f'Run for {rise:.1f}" rise ({rise_note}): {n} risers '
                       f'<= {STAIR_MAX_RISER_IN:g}" and {max(0, n - 1)} treads '
                       f'>= {STAIR_MIN_TREAD_IN:g}"',
                       f'>= {_fmt_in(min_run)} run',
                       f'{_fmt_in(run)} drawn run',
                       'ERROR' if run + 0.5 < min_run else 'OK')
            if rise > STAIR_MAX_FLIGHT_RISE_IN:
                report.add('Stair flight rise R311.7.3', loc,
                           'One flight rises more than 12\'-7" without a landing',
                           f'<= {_fmt_in(STAIR_MAX_FLIGHT_RISE_IN)} per flight',
                           f'{rise:.1f}" single flight', 'ERROR')
        elif kind != 'spiral':
            report.add('Stair riser/tread R311.7.5', loc,
                       f'{kind.title()} stair: riser and tread layout cannot be '
                       'read from the plan symbol',
                       f'risers <= {STAIR_MAX_RISER_IN:g}", treads >= {STAIR_MIN_TREAD_IN:g}"',
                       'not modeled', 'WARN')

        report.add('Stair headroom R311.7.2', loc,
                   'Headroom over the stair (no ceiling/opening geometry in the plan)',
                   f'>= {_fmt_in(STAIR_MIN_HEADROOM_IN)} (6\'-8")',
                   'not modeled', 'WARN')

        if n >= HANDRAIL_MIN_RISERS:
            st_rect = _rect(st)
            near = [r for r in rails if _rects_touch(st_rect, _rect(r), _NEAR_TOL_IN)]
            in_takeoff = any('handrail' in str(t[1]).lower()
                             for t in _fx_mat.get(st['fixture_type'], []))
            if deck_s is not None and kind == 'straight' and taken_off:
                in_takeoff = True      # deck stair takeoff orders the handrail
            lo, hi = HANDRAIL_HEIGHT_IN
            req = f'1 side, {lo:g}-{hi:g}" high ({n} risers)'
            # Height is never in the drawing, so this row cannot be OK.
            if near:
                prov = 'handrail symbol drawn; verify height'
            elif in_takeoff:
                prov = 'handrail in stair takeoff; verify height'
            else:
                prov = 'none drawn or in takeoff'
            # Nothing at all for a 4+ riser flight is a missing handrail
            # (Wren int-r1 O); drawn or ordered still needs a height check.
            sev = 'WARN' if (near or in_takeoff) else 'ERROR'
            report.add('Handrail R311.7.8', loc,
                       'Handrail on a flight with 4 or more risers', req, prov, sev)

    if any_inside:      # an open outside deck stair has no concealed space
        report.add('Fireblocking R302.11', 'stair stringers',
                   'Fireblock concealed space between stringers at top and bottom '
                   '(R302.11 item 3)',
                   'top and bottom of each run', 'not modeled', 'WARN')


# ── R312 Guards ──────────────────────────────────────────────────────────────

_DECK_LABEL_RE = re.compile(r'deck|porch|balcony', re.IGNORECASE)
_DECK_POST_TOL_IN = 36.0


def _rect_overlap(a, b) -> bool:
    """Interiors overlap; rects are (x, y, w, h)."""
    return (a[0] < b[0] + b[2] and b[0] < a[0] + a[2]
            and a[1] < b[1] + b[3] and b[1] < a[1] + a[3])


DECK_HEIGHT_KEY = 'deck_height_in'     # room property; omitted/blank = unknown
_DECK_HEIGHT_MAX_IN = 600.0            # 50 ft; anything above is a typo, not a deck


def entered_deck_height_in(d) -> float | None:
    """Per-room 'Deck height' (inches above grade) the user typed, or None.

    Read defensively from a scene dict (dict get) or an item object (getattr).
    None, '', 0, negatives, booleans, NaN/inf and non-numbers all mean unset.
    A string such as '54', '54.5' or '54"' is accepted.
    """
    try:
        raw = (d.get(DECK_HEIGHT_KEY) if isinstance(d, dict)
               else getattr(d, DECK_HEIGHT_KEY, None))
    except Exception:
        return None
    if raw is None or isinstance(raw, bool):
        return None
    try:
        if isinstance(raw, str):
            s = raw.strip().rstrip('"').strip()
            if not s:
                return None
            raw = s
        v = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v <= 0 or v > _DECK_HEIGHT_MAX_IN:
        return None
    return v


def _deck_surfaces(items: list[dict], settings) -> list[dict]:
    """Deck / porch / balcony surfaces: labelled rooms plus deck joist fills.

    Each entry: {'label', 'rect', 'story', 'posts', 'entered'} where posts is
    True when a drawn post sits within 36" of the surface and entered is the
    room's 'deck_height_in' (None when blank). A joist fill that overlaps a
    labelled deck room is the same deck and is not listed twice; the room's
    entered height stands for the fill.
    """
    posts = [d for d in items if d.get('type') == 'post']
    deckish = str(getattr(settings, 'building_type', '')) in _DECKISH

    def _has_posts(r):
        return any(_near_rect(_f(p.get('x')), _f(p.get('y')), r, _DECK_POST_TOL_IN)
                   for p in posts)

    def _post_hts(r):
        # OWNER5: post heights the takeoff worked out (CodeChecker passes
        # them on the post dicts); none on a plain drawing.
        return [_f(p.get('post_height_ft')) for p in posts
                if p.get('post_height_ft') is not None
                and _near_rect(_f(p.get('x')), _f(p.get('y')), r, _DECK_POST_TOL_IN)]

    out = []
    for rm in items:
        if rm.get('type') != 'room':
            continue
        label = str(rm.get('label', '') or '')
        if not _DECK_LABEL_RE.search(label):
            continue
        r = _rect(rm)
        out.append({'label': label, 'rect': r, 'story': _story_of(rm),
                    'posts': _has_posts(r),
                    'post_hts': _post_hts(r),
                    'entered': entered_deck_height_in(rm)})
    n_fill = 0
    for jf in canonical_order(items):
        if jf.get('type') != 'joist_fill':
            continue
        r = _rect(jf)
        label = str(jf.get('label', '') or '')
        if not (deckish or _DECK_LABEL_RE.search(label) or _has_posts(r)):
            continue
        if any(_rect_overlap(r, o['rect']) for o in out):
            continue
        n_fill += 1
        out.append({'label': label or f'deck {n_fill}', 'rect': r,
                    'story': _story_of(jf), 'posts': _has_posts(r),
                    'entered': entered_deck_height_in(jf)})
    return out


def _derived_height_in(surf: dict, settings) -> float | None:
    """Height from drawn posts or the deck/porch settings, or None."""
    deckish = str(getattr(settings, 'building_type', '')) in _DECKISH
    if surf['posts'] or deckish:
        above = max(0, surf['story'] - 1) * story_rise_in(settings)
        hts = surf.get('post_hts') or []
        if surf['posts'] and hts:
            import copy as _copy
            s2 = _copy.copy(settings)
            try:
                s2.post_height_ft = max(hts)
                return deck_height_in(s2) + above
            except (AttributeError, TypeError, ValueError):
                pass
        return deck_height_in(settings) + above
    return None


def _surface_height_in(surf: dict, settings) -> tuple[float, str, bool]:
    """(height above grade, basis, assumed) for a deck surface.

    Precedence: the room's entered Deck height wins over everything else.
    Then drawn posts, or a deck/porch project's post + beam + joist + board
    height. Otherwise the first-floor level is assumed, not entered or drawn.
    """
    entered = surf.get('entered')
    if entered:
        return entered, 'entered Deck height', False
    derived = _derived_height_in(surf, settings)
    if derived is not None:
        return derived, 'post + beam + joist + board', False
    above = max(0, surf['story'] - 1) * story_rise_in(settings)
    return (first_floor_above_grade_in(settings) + above,
            'assumed at the first-floor level', True)


def check_guards(report, items: list[dict], settings) -> None:
    """IRC R312.1.1: guards on open sides more than 30" above grade."""
    decks = _deck_surfaces(items, settings)
    if not decks:
        return
    mode = str(getattr(settings, 'surface_mode', 'walls') or 'walls')
    guard_syms = _fixtures(items, GUARD_FIXTURES)

    for surf in decks:
        loc = surf['label']
        height, basis, assumed = _surface_height_in(surf, settings)
        ht = _fmt_in(height)
        deck = f'(deck {ht} above grade)'
        assumed_req = f'height assumed {ht} - set Deck height in the room properties'
        entered = surf.get('entered')
        # The entered height always wins. Say so when the drawn posts or the
        # project settings give a different height.
        disagree = ''
        # OWNER5 (GC-17 P2-D3): the derived height reads the takeoff's post
        # height when the Code Check passes it on the drawn posts.
        if entered:
            derived = _derived_height_in(surf, settings)
            if derived is not None and abs(derived - entered) > 1.0:
                disagree = (f'; entered height used, drawn/derived height '
                            f'{_fmt_in(derived)} differs')
        if height <= GUARD_REQUIRED_ABOVE_IN:
            report.add('Guard R312.1.1', loc,
                       f'Walking surface {ht} above grade ({basis}){disagree}',
                       f'guard where > {GUARD_REQUIRED_ABOVE_IN:g}" {deck}',
                       f'not required (entered height {ht})' if entered
                       else 'not required', 'OK')
            continue

        if mode.startswith('rails'):
            oc = 5.5 if mode in ('rails_55', 'rails_5.5') else 4.0
            gap = oc - BALUSTER_WIDTH_IN
            report.add('Guard height R312.1.2', loc,
                       f'Walking surface {ht} above grade ({basis}){disagree}; '
                       'guard top from the rail takeoff',
                       f'guard >= {_fmt_in(GUARD_MIN_HEIGHT_IN)} {deck}',
                       f'{_fmt_in(RAIL_TOP_IN)} rail top (takeoff)',
                       'ERROR' if RAIL_TOP_IN < GUARD_MIN_HEIGHT_IN else 'OK')
            report.add('Guard openings R312.1.3', loc,
                       f'2x2 balusters @ {oc:g}" o.c. leave a {gap:g}" gap; '
                       'a 4" sphere shall not pass',
                       f'< {_fmt_in(GUARD_MAX_OPENING_IN)} opening {deck}',
                       f'{gap:g}" opening',
                       'ERROR' if gap >= GUARD_MAX_OPENING_IN else 'OK')
            continue

        near = [g for g in guard_syms
                if _rects_touch(surf['rect'], _rect(g), _NEAR_TOL_IN)]
        req = (f'guard >= {_fmt_in(GUARD_MIN_HEIGHT_IN)} {deck}, '
               'openings < 4"')
        if near:
            # A guard is present; its height and openings are not in the plan.
            report.add('Guard R312.1.1', loc,
                       f'Walking surface {ht} above grade ({basis}) needs a '
                       f'guard on open sides (R312.1.2 height){disagree}',
                       req,
                       'guardrail symbol drawn; height and openings not modeled'
                       + (f' (entered height {ht})' if entered else ''),
                       'WARN')
        else:
            # No guard on a walking surface more than 30" up (R312.1.1).
            # An assumed height (not entered or drawn) is a WARN: set the
            # room's Deck height. ERROR only when the height is known.
            if assumed:
                report.add('Guard R312.1.1', loc,
                           f'Walking surface {ht} above grade ({basis}) needs a '
                           'guard on open sides (R312.1.2 height); height is '
                           'assumed, not entered or drawn',
                           assumed_req,
                           'none drawn',
                           'WARN')
            else:
                report.add('Guard R312.1.1', loc,
                           f'Walking surface {ht} above grade ({basis}) needs a '
                           f'guard on open sides (R312.1.2 height){disagree}',
                           req,
                           f'none drawn (entered height {ht})' if entered
                           else 'none drawn',
                           'ERROR')


# ── R310 Emergency escape openings ───────────────────────────────────────────

def _is_bedroom(label: str) -> bool:
    return bool(_BEDROOM_RE.search(label or '')) and not _NOT_BEDROOM_RE.search(label or '')


def _egress_min_area(story: int, settings) -> tuple[float, str]:
    """(minimum net clear sf, basis) for an opening on this story.

    R310.2.1: 5.7 sf, except 5.0 sf for grade-floor and below-grade openings.
    Story 0 (basement) is below grade. Story 1 can be a grade-floor opening
    only when its floor is within 44" of grade; the sill is not in the drawing,
    so a story-1 window that passes only at 5.0 sf is reported as a WARN.
    """
    if story <= BASEMENT_STORY:
        return EGRESS_MIN_AREA_GRADE_SF, 'below grade'
    if story == 1 and first_floor_above_grade_in(settings) <= GRADE_FLOOR_MAX_SILL_IN:
        return EGRESS_MIN_AREA_GRADE_SF, 'grade floor if sill <= 44" above grade'
    return EGRESS_MIN_AREA_SF, 'above grade floor'


def _openings_on(rects: list, story: int, windows: list[dict]) -> list[tuple]:
    """[(width_in, height_in or None, area_sf or None)] for windows on these rooms."""
    out = []
    for win in windows:
        # Untagged openings are 1st floor (Wren int-r1 K): an upstairs
        # bedroom does not get credit for a window or door below it.
        if _story_of(win) != story:
            continue
        if any(win.get(k) is None for k in ('x1', 'y1', 'x2', 'y2')):
            continue
        x1, y1 = _f(win.get('x1')), _f(win.get('y1'))
        x2, y2 = _f(win.get('x2')), _f(win.get('y2'))
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        if not any(_on_edge(mx, my, r, _EDGE_TOL_IN) for r in rects):
            continue
        wid = math.hypot(x2 - x1, y2 - y1)
        hgt = _f(win.get('height'))
        if hgt <= 0:
            out.append((wid, None, None))     # height missing: do not assume 36"
        else:
            out.append((wid, hgt, wid * hgt / 144.0))
    return out


def _egress_row(report, element: str, loc: str, rects: list, story: int,
                windows: list[dict], doors: list[dict], settings,
                missing_sev: str) -> None:
    min_sf, basis = _egress_min_area(story, settings)
    req = (f'>= {min_sf:g} sf net clear ({basis}), >= {EGRESS_MIN_WIDTH_IN:g}" W, '
           f'>= {EGRESS_MIN_HEIGHT_IN:g}" H, sill <= {EGRESS_MAX_SILL_IN:g}"')
    found = _openings_on(rects, story, windows)
    if not found:
        door_on_wall = any(_on_edge(_f(d.get('x')), _f(d.get('y')), r, _EDGE_TOL_IN)
                           for d in doors if _story_of(d) == story
                           for r in rects)
        report.add(f'{element} R310.1', loc,
                   'Needs an emergency escape and rescue opening',
                   req,
                   'no window; a door is drawn (exterior? not modeled)'
                   if door_on_wall else 'no window or door drawn',
                   'WARN' if door_on_wall else missing_sev)
        return

    known = [o for o in found if o[1] is not None]
    passing = [o for o in known
               if o[0] >= EGRESS_MIN_WIDTH_IN and o[1] >= EGRESS_MIN_HEIGHT_IN
               and o[2] >= min_sf]
    if passing:
        wid, hgt, area = max(passing, key=lambda o: o[2])
        # Owner t883u: say pass/fail per drawing. The drawing has no sash or
        # sill, so take the worst common sash (double-hung, one sash open) and
        # a 6'-8" head: if even that meets R310.2, the room passes.
        for w2, h2, _a2 in sorted(passing, key=lambda o: -o[2]):
            nw = w2 - DH_NET_FRAME_W_IN
            nh = (h2 - DH_NET_FRAME_H_IN) / 2.0
            na = nw * nh / 144.0
            sill = WINDOW_HEAD_HEIGHT_IN - h2
            if (nw >= EGRESS_MIN_WIDTH_IN and nh >= EGRESS_MIN_HEIGHT_IN
                    and na >= min_sf and sill <= EGRESS_MAX_SILL_IN):
                report.add(f'{element} R310.2', loc,
                           'Meets the minimums even as a double-hung window '
                           f'(head at {WINDOW_HEAD_HEIGHT_IN:g}")',
                           req,
                           f'RO {w2:.0f}"x{h2:.0f}": net clear about {nw:.0f}"x{nh:.0f}" '
                           f'= {na:.1f} sf, sill {sill:.0f}"',
                           'OK')
                return
        extra = ''
        if area < EGRESS_MIN_AREA_SF and story >= 1:
            extra = '; meets 5.0 sf only as a grade-floor opening'
        report.add(f'{element} R310.2', loc,
                   'Rough opening meets the minimums; net clear opening '
                   '(sash type) and sill height are not modeled',
                   req,
                   f'RO {wid:.0f}"x{hgt:.0f}" = {area:.1f} sf{extra}; '
                   'verify net clear & sill',
                   'WARN')
        return
    if len(known) < len(found):
        report.add(f'{element} R310.2.1', loc,
                   'A window on this room has no height in the drawing',
                   req, 'window height not in drawing', 'WARN')
        return
    wid, hgt, area = max(known, key=lambda o: o[2])
    report.add(f'{element} R310.2.1', loc,
               'Largest window rough opening is already under the net '
               'clear minimum',
               req, f'RO {wid:.0f}"x{hgt:.0f}" = {area:.1f} sf', 'ERROR')


def check_egress(report, items: list[dict], settings) -> None:
    rooms = [d for d in items if d.get('type') == 'room']
    windows = [d for d in items if d.get('type') == 'window']
    doors = [d for d in items if d.get('type') == 'door']

    # R310.1: every sleeping room.
    for room in rooms:
        if not _is_bedroom(str(room.get('label', '') or '')):
            continue
        _egress_row(report, 'Egress', str(room.get('label') or 'bedroom'),
                    [_rect(room)], _story_of(room), windows, doors, settings, 'ERROR')

    # R310.1: a basement needs one too (exception: mechanical-only <= 200 sf).
    basement = [r for r in rooms if _story_of(r) <= BASEMENT_STORY]
    if basement:
        area_sf = sum(_f(r.get('w')) * _f(r.get('h')) for r in basement) / 144.0
        _egress_row(report, 'Basement egress', 'basement',
                    [_rect(r) for r in basement], BASEMENT_STORY, windows, doors,
                    settings,
                    'ERROR' if area_sf > BASEMENT_EERO_EXEMPT_SF else 'WARN')


# ── R311 means of egress, R310.4 wells, exits from accessory buildings ────────
# Owner t883u (2026-12-06): every drawing with rooms is checked for its exit
# door, hallway widths, a stair between floors, basement wells and the man
# door of a garage, shed or pole barn. Rows are named without the 'Egress'
# prefix so the R310 escape-opening rows keep their own names.

_HALL_RE = re.compile(r'\bhall', re.IGNORECASE)
_GARAGE_RE = re.compile(r'garage', re.IGNORECASE)
_OUTSIDE_RE = re.compile(r'garage|porch|deck|patio|balcony|carport', re.IGNORECASE)


def _door_center(d: dict) -> tuple[float, float]:
    w = _f(d.get('width'), 36.0)
    r = math.radians(_f(d.get('rotation')))
    return (_f(d.get('x')) + w / 2.0 * math.cos(r), _f(d.get('y')) + w / 2.0 * math.sin(r))


def _door_style(d: dict) -> str:
    return str(d.get('door_style') or 'interior')


def _door_clear(d: dict) -> tuple[float, float]:
    return (_f(d.get('width'), 36.0) - DOOR_CLEAR_W_DEDUCT_IN,
            _f(d.get('height'), 80.0) - DOOR_CLEAR_H_DEDUCT_IN)


def _union_edges(rects: list) -> list[tuple]:
    """Boundary segments of a union of (x0, y0, x1, y1) rectangles."""
    xs = sorted({r[0] for r in rects} | {r[2] for r in rects})
    ys = sorted({r[1] for r in rects} | {r[3] for r in rects})

    def inside(cx, cy):
        return any(r[0] < cx < r[2] and r[1] < cy < r[3] for r in rects)

    segs = []
    for i in range(len(xs) - 1):
        cx = (xs[i] + xs[i + 1]) / 2.0
        for y in ys:
            if inside(cx, y - 0.5) != inside(cx, y + 0.5):
                segs.append((xs[i], y, xs[i + 1], y))
    for j in range(len(ys) - 1):
        cy = (ys[j] + ys[j + 1]) / 2.0
        for x in xs:
            if inside(x - 0.5, cy) != inside(x + 0.5, cy):
                segs.append((x, ys[j], x, ys[j + 1]))
    return segs


def _on_segs(px: float, py: float, segs: list, tol: float) -> bool:
    for x1, y1, x2, y2 in segs:
        if (min(x1, x2) - tol <= px <= max(x1, x2) + tol
                and min(y1, y2) - tol <= py <= max(y1, y2) + tol):
            return True
    return False


def check_means_of_egress(report, items: list[dict], settings) -> None:
    rooms = [d for d in items if d.get('type') == 'room']
    if not rooms:
        return
    doors = [d for d in items if d.get('type') == 'door']
    btype = str(getattr(settings, 'building_type', 'building') or 'building')
    first = [r for r in rooms if _story_of(r) == 1]
    living = [r for r in first if not _OUTSIDE_RE.search(str(r.get('label') or ''))]

    # R311.2: one side-hinged exit door to the outside, 32" x 78" clear.
    if btype == 'building' and living:
        segs = _union_edges([(x, y, x + w, y + h) for x, y, w, h in map(_rect, living)])
        req = (f'side-hinged, >= {EGRESS_DOOR_MIN_CLEAR_W_IN:g}" clear wide, '
               f'>= {EGRESS_DOOR_MIN_CLEAR_H_IN:g}" clear high, to the outside')
        garages = [_rect(r) for r in first if _GARAGE_RE.search(str(r.get('label') or ''))]
        outside = []
        for d in doors:
            if _story_of(d) != 1:
                continue
            cx, cy = _door_center(d)
            if not _on_segs(cx, cy, segs, _EDGE_TOL_IN):
                continue
            if any(_on_edge(cx, cy, g, _EDGE_TOL_IN) for g in garages):
                continue    # into the garage, not to the outside
            outside.append(d)
        ok = [d for d in outside
              if _door_style(d) in EGRESS_DOOR_SIDE_HINGED_STYLES
              and _door_clear(d)[0] >= EGRESS_DOOR_MIN_CLEAR_W_IN
              and _door_clear(d)[1] >= EGRESS_DOOR_MIN_CLEAR_H_IN]
        if ok:
            cw, ch = _door_clear(ok[0])
            report.add('Exit door R311.2', 'dwelling', 'Egress door to the outside', req,
                       f'{_f(ok[0].get("width")):.0f}"x{_f(ok[0].get("height")):.0f}" door, '
                       f'about {cw:.1f}"x{ch:.0f}" clear', 'OK')
        else:
            prov = ('no door on an outside wall' if not outside else
                    'outside door(s) too small or not side-hinged')
            report.add('Exit door R311.2', 'dwelling', 'Egress door to the outside', req,
                       prov, 'ERROR')

    # R311.6: hallways 36" wide.
    for r in rooms:
        lab = str(r.get('label') or '')
        if not _HALL_RE.search(lab):
            continue
        w = min(_f(r.get('w')), _f(r.get('h')))
        report.add('Hallway R311.6', lab, 'Hallway width',
                   f'>= {HALLWAY_MIN_WIDTH_IN:g}"', f'{w:.0f}" drawn',
                   'OK' if w + 0.05 >= HALLWAY_MIN_WIDTH_IN else 'ERROR')

    # R311.7: a stair between floors when rooms are drawn on two floors.
    stories = {_story_of(r) for r in rooms}
    if len(stories) > 1 or int(getattr(settings, 'num_stories', 1) or 1) >= 2 and any(
            _story_of(r) >= 2 for r in rooms):
        has_stair = any(d.get('type') == 'fixture'
                        and d.get('fixture_type') in STAIR_FIXTURE_KINDS for d in items)
        report.add('Stair between floors R311.7', 'stories', 'A stairway serves each floor',
                   f'stair >= {STAIR_MIN_WIDTH_IN:g}" wide, risers <= {STAIR_MAX_RISER_IN:g}", '
                   f'treads >= {STAIR_MIN_TREAD_IN:g}", headroom >= {STAIR_MIN_HEADROOM_IN:g}"',
                   'stair drawn' if has_stair else 'no stair drawn', 'OK' if has_stair else 'ERROR')

    # R310.4: a below-grade escape window needs an area well; wells are not
    # drawable yet, so the row lists what the well needs.
    if any(_story_of(r) <= BASEMENT_STORY for r in rooms):
        report.add('Window well R310.4', 'basement',
                   'Area well at each below-grade escape window (not drawable in the plan)',
                   f'>= {EGRESS_WELL_MIN_AREA_SF:g} sf, >= {EGRESS_WELL_MIN_PROJECTION_IN:g}" '
                   f'projection, ladder or steps if deeper than {EGRESS_WELL_LADDER_DEPTH_IN:g}"',
                   'not in the drawing', 'WARN')

    # Accessory buildings: one side-hinged man door; an attached garage has a
    # door into the house.
    man_req = 'one side-hinged man door (overhead doors do not count)'
    if btype in ('garage', 'shed', 'pole_barn'):
        man = [d for d in doors if _door_style(d) in EGRESS_DOOR_SIDE_HINGED_STYLES]
        report.add('Exit door R311', btype.replace('_', ' '), 'Man door', man_req,
                   f'{len(man)} drawn', 'OK' if man else 'ERROR')
    if btype == 'building':
        for g in [r for r in first if _GARAGE_RE.search(str(r.get('label') or ''))]:
            gr = _rect(g)
            house = [_rect(r) for r in living]
            if not any(_rects_touch(gr, h, 1.0) for h in house):
                continue
            between = [d for d in doors if _door_style(d) in EGRESS_DOOR_SIDE_HINGED_STYLES
                       and _on_edge(*_door_center(d), gr, _EDGE_TOL_IN)
                       and any(_on_edge(*_door_center(d), h, _EDGE_TOL_IN) for h in house)]
            man = [d for d in doors if _door_style(d) in EGRESS_DOOR_SIDE_HINGED_STYLES
                   and _on_edge(*_door_center(d), gr, _EDGE_TOL_IN)]
            report.add('Garage door to house R311', str(g.get('label') or 'garage'),
                       'Attached garage: a door into the house and a man door',
                       'side-hinged door on the garage/house wall',
                       f'{len(between)} into the house, {len(man)} side-hinged in all',
                       'OK' if between else 'ERROR')


# ── R403.1.6 Anchor bolts ────────────────────────────────────────────────────

def _merge_collinear(segs: list[tuple]) -> list[tuple]:
    """Join square-to-the-grid wall pieces that continue one straight plate.

    A wall drawn in pieces (split at a tee) is still one run of sill plate,
    so it should not pick up an extra pair of end bolts at every split.
    """
    tol = 1.0
    horiz: dict[int, list[list[float]]] = {}
    vert: dict[int, list[list[float]]] = {}
    other: list[tuple] = []
    for x1, y1, x2, y2 in segs:
        if abs(y1 - y2) <= tol:
            horiz.setdefault(int(round(y1)), []).append([min(x1, x2), max(x1, x2)])
        elif abs(x1 - x2) <= tol:
            vert.setdefault(int(round(x1)), []).append([min(y1, y2), max(y1, y2)])
        else:
            other.append((x1, y1, x2, y2))

    def merged(spans):
        spans.sort()
        out = [spans[0][:]]
        for a, b in spans[1:]:
            if a <= out[-1][1] + tol:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
        return out

    result = list(other)
    for y, spans in horiz.items():
        result += [(a, float(y), b, float(y)) for a, b in merged(spans)]
    for x, spans in vert.items():
        result += [(float(x), a, float(x), b) for a, b in merged(spans)]
    return result


def _required_bolts(items: list[dict], settings=None) -> tuple[int, int, float, str]:
    """(strict, once_per_corner, lf, basis) for story-1 exterior walls.

    Story 1 sits on the sill plate whether the foundation is a crawl wall or
    the top of a basement wall. Falls back to the enclosed 1st-floor outline (MaterialEstimator._rect_union on foot_rooms) when no story-1 exterior walls are drawn.

    strict           R403.1.6: every plate piece has its own bolts within 12"
                     of each end, so a corner takes one bolt per plate.
    once_per_corner  strict minus the corner double count: one bolt serves both
                     plates at a corner, the convention of the estimator's
                     _anchor_bolt_count. The difference is the shared corners.
    """
    walls = [d for d in items if d.get('type') == 'wall'
             and str(d.get('wall_type', '')) in _EXTERIOR_WALLS
             and _story_of(d) == 1]
    if walls:
        total, lf = 0, 0.0
        ends: dict[tuple[int, int], int] = {}
        segs = _merge_collinear([tuple(_f(w.get(k)) for k in ('x1', 'y1', 'x2', 'y2'))
                                 for w in walls])
        for x1, y1, x2, y2 in segs:
            length_ft = math.hypot(x2 - x1, y2 - y1) / 12.0
            if length_ft <= 0:
                continue
            lf += length_ft
            total += anchor_bolts_for_plate(length_ft)
            for px, py in ((x1, y1), (x2, y2)):
                key = (int(round(px / 2.0)), int(round(py / 2.0)))
                ends[key] = ends.get(key, 0) + 1
        shared = sum(c - 1 for c in ends.values() if c > 1)
        return total, max(0, total - shared), lf, 'exterior walls'
    rooms = [d for d in items if d.get('type') == 'room']
    if not rooms:
        return 0, 0, 0.0, ''
    # Same enclosed 1st-floor outline the takeoff uses (house + garage,
    # no porch or deck): MaterialEstimator._building_model / _rect_union.
    # Do not use the bounding box around every story-1 room.
    from estimator import MaterialEstimator, EstimatorSettings
    est = MaterialEstimator()
    if settings is None:
        settings = EstimatorSettings()
    classify = str(getattr(settings, 'building_type', 'building') or 'building') == 'building'
    n_stories = MaterialEstimator._stories_count(settings)
    walls_all = [d for d in items if d.get('type') == 'wall']
    foot = est._building_model(rooms, walls_all, classify, n_stories)['foot_rooms']
    if not foot:
        return 0, 0, 0.0, ''
    _area, perim, edges = MaterialEstimator._rect_union(foot)
    if not edges:
        return 0, 0, 0.0, ''
    total, ends = 0, {}
    for a, b in edges:
        length_ft = math.hypot(b[0] - a[0], b[1] - a[1]) / 12.0
        if length_ft <= 0:
            continue
        total += anchor_bolts_for_plate(length_ft)
        for px, py in (a, b):
            key = (int(round(px / 2.0)), int(round(py / 2.0)))
            ends[key] = ends.get(key, 0) + 1
    shared = sum(c - 1 for c in ends.values() if c > 1)
    return total, max(0, total - shared), perim, 'enclosed room outline'


def check_anchor_bolts(report, items: list[dict], settings, takeoff: _Takeoff) -> None:
    ftype = str(getattr(settings, 'foundation_type', '') or '')
    btype = str(getattr(settings, 'building_type', '') or '')
    if ftype not in _BOLTED_FOUNDATIONS or btype in _DECKISH + _OPEN_STRUCTURES:
        return
    need, once, lf, basis = _required_bolts(items, settings)
    if need <= 0:
        return
    req = (f'>= {need} x 1/2" bolts (one per plate end), <= {ANCHOR_BOLT_MAX_SPACING_FT:g} ft o.c., '
           f'<= {ANCHOR_BOLT_END_MAX_IN:g}" from plate ends, >= 2 per plate, '
           f'{ANCHOR_BOLT_EMBED_IN:g}" embed')
    check = (f'Sill anchor bolts on {lf:.0f} lf of {basis}; count only - '
             'bolt layout is field placement')
    if not getattr(settings, 'include_concrete', True):
        report.add('Anchor bolts R403.1.6', 'foundation', check, req,
                   'not in takeoff (concrete trade off)', 'WARN')
        return
    lines = takeoff.lines()
    if lines is None:
        report.add('Anchor bolts R403.1.6', 'foundation', check, req,
                   takeoff.failed_text() or 'no takeoff', 'WARN')
        return
    bolts = 0
    for ln in lines:
        desc = str(ln.description).lower()
        if (str(ln.category) == _TAKEOFF_CAT_CONC
                and 'anchor' in desc and '1/2"' in desc
                and 'post base' not in desc and 'wet concrete' not in desc):
            bolts += int(math.ceil(_f(ln.qty)))
    if bolts == 0:
        report.add('Anchor bolts R403.1.6', 'foundation', check, req,
                   'no anchor-bolt line in takeoff', 'WARN')
        return
    prov = f'takeoff {bolts} x 1/2" bolts'
    if bolts >= need:
        sev = 'OK'
    elif bolts >= once:
        # Short only by the corner double count: the takeoff puts one bolt at
        # each corner for both plates; R403.1.6 wants one per plate end.
        sev = 'WARN'
        prov += (f' (takeoff counts corners once; R403.1.6 needs one per '
                 f'plate end, {need - once} corner bolts)')
    else:
        sev = 'ERROR'
    report.add('Anchor bolts R403.1.6', 'foundation', check, req, prov, sev)


# ── R602.3 Studs ─────────────────────────────────────────────────────────────

def _framed_walls(items: list[dict], settings) -> list[dict]:
    btype = str(getattr(settings, 'building_type', '') or '')
    mode = str(getattr(settings, 'surface_mode', 'walls') or 'walls')
    if (not getattr(settings, 'include_walls', True) or mode.startswith('rails')
            or btype in _DECKISH + _OPEN_STRUCTURES):
        return []
    return [d for d in items if d.get('type') == 'wall']


def _stud_spacing_row(report, loc: str, size: str, spacing: float,
                      floors_above: int, maybe_concrete: bool) -> None:
    load = {0: 'roof and ceiling only', 1: 'one floor + roof',
            2: 'two floors + roof'}.get(min(floors_above, 2), f'{floors_above} floors + roof')
    max_sp = stud_max_spacing(size, floors_above)
    # Story-0 walls may be the concrete basement wall itself, so a fail there
    # is a WARN ("if wood-framed"), not an ERROR.
    fail = 'WARN' if maybe_concrete else 'ERROR'
    note = ' (if wood-framed)' if maybe_concrete else ''
    if size not in ('2x4', '2x6'):
        report.add('Studs R602.3(5)', loc,
                   f'{size} studs are outside the table rows the checker carries',
                   '2x4 or 2x6 per Table R602.3(5)', f'{size} @ {spacing:g}" o.c.', 'WARN')
    elif max_sp is None:
        report.add('Studs R602.3(5)', loc,
                   f'{size} bearing studs supporting {load}{note}',
                   'not permitted by Table R602.3(5); use 2x6 or engineer',
                   f'{size} @ {spacing:g}" o.c.', fail)
    else:
        report.add('Studs R602.3(5)', loc,
                   f'Bearing stud spacing, {size} supporting {load}{note} '
                   '(exterior walls assumed bearing)',
                   f'<= {max_sp}" o.c.', f'{size} @ {spacing:g}" o.c.',
                   fail if spacing > max_sp + 0.01 else 'OK')


def check_studs(report, items: list[dict], settings) -> None:
    walls = _framed_walls(items, settings)
    if not walls:
        return
    size = str(getattr(settings, 'stud_size', '2x4') or '2x4')
    # OWNER5: the drawn wall type sets the exterior stud size (a 6 in / 8 in
    # exterior wall is framed 2x6), the same rule the takeoff uses.
    _ext = [str(w.get('wall_type') or '') for w in walls
            if str(w.get('wall_type') or '').startswith('exterior')]
    if _ext and all(t in ('exterior_6', 'exterior_8') for t in _ext):
        size = '2x6'
    spacing = _f(getattr(settings, 'stud_spacing', 16), 16)
    height_ft = _f(getattr(settings, 'ceiling_ht_ft', 8.0), 8.0)
    _low, top = _story_span(items, settings)
    loc = 'bearing walls, story 1' if top > 1 else 'bearing walls'

    _stud_spacing_row(report, loc, size, spacing, top - 1, False)
    if any(_story_of(w) <= BASEMENT_STORY for w in walls):
        _stud_spacing_row(report, 'basement walls', size, spacing,
                          top - BASEMENT_STORY, True)

    max_h = STUD_MAX_HEIGHT_BEARING_FT.get(size)
    if max_h is not None:
        over = height_ft > max_h + 0.01
        report.add('Stud height R602.3(5)', loc,
                   'Laterally unsupported bearing stud height'
                   + (_r60231_exception_note(items, settings) if over else ''),
                   f'<= {max_h:g} ft (Table R602.3(5))', f'{height_ft:g} ft',
                   'WARN' if over else 'OK')
        _raised_eave_stud_rows(report, items, settings, walls, size, max_h)



def _roof_spans_past_24_ft(items, settings) -> list[float]:
    """Roof-piece spans (ft) that are past the 24 ft column of Table R602.3(6)."""
    from estimator import MaterialEstimator
    est = MaterialEstimator()
    out = []
    try:
        rooms = est._foot_rooms_for_items(items, settings)
        roofs = [d for d in (items or [])
                 if isinstance(d, dict) and d.get('type') == 'roof']
        for g in est._roof_piece_geoms(est._drawn_roof_pieces(rooms, roofs), []):
            w = (g['x1'] - g['x0']) / 12.0
            h = (g['y1'] - g['y0']) / 12.0
            rdg = str(g['rf'].get('ridge') or '').lower()
            if rdg not in ('x', 'y'):
                rdg = 'y' if est.ridge_along_y(w, h) else 'x'
            span = h if rdg == 'x' else w
            if span > 24.0 + 0.01:
                out.append(span)
    except Exception:
        return []
    return out


def _r60231_exception_note(items, settings) -> str:
    """Why R602.3.1 / Table R602.3(6) does or does not apply, plus supplier/PE."""
    import takeoff_rules as _tr
    return _tr.r60231_exception_note(_roof_spans_past_24_ft(items, settings))


def _raised_eave_stud_rows(report, items, settings, walls, size, max_h) -> None:
    """The wall under a raised short-side eave is as tall as 3D draws it (its
    own height plus the eave band). GC 10:40 PM Dec 6 2026: flag it against the
    10 ft stud height of R602.3(5) instead of leaving the checker on the
    ceiling height."""
    from estimator import MaterialEstimator
    est = MaterialEstimator()
    try:
        est._knee_eave_bands = est._raised_eave_bands(items, settings)
    except Exception:
        return
    if not est._knee_eave_bands:
        return
    seen = set()
    for w in walls:
        rise = est._knee_rise_in_on_wall(w)
        if rise <= 0.5:
            continue
        base = est._wall_height_in(w, settings)
        full = base + rise
        lf = est._wall_len_ft(w)
        key = (round(full, 1), round(lf, 1))
        if key in seen:
            continue
        seen.add(key)
        over = full / 12.0 > max_h + 0.01
        report.add('Stud height R602.3(5)',
                   f'{lf:.0f} lf wall under the raised short-side eave',
                   f'Wall is {full:.0f} in. tall ({base:.0f} in. + {rise:.0f} in. '
                   f'eave band), {size} studs cut {full - 4.5:.1f} in.'
                   + (_r60231_exception_note(items, settings) if over else ''),
                   f'<= {max_h:g} ft (Table R602.3(5))', f'{full / 12.0:g} ft',
                   'WARN' if over else 'OK')


# ── R302.11 / R602.8 Fireblocking ────────────────────────────────────────────

def check_fireblocking(report, items: list[dict], settings) -> None:
    if not _framed_walls(items, settings):
        return
    height_ft = _f(getattr(settings, 'ceiling_ht_ft', 8.0), 8.0)
    plates = int(_f(getattr(settings, 'plate_count', 2), 2) or 1)
    stories = _stories(items, settings)
    req = ('at ceiling and floor levels (R302.11 item 1.1); horizontal '
           f'fireblocks <= {FIREBLOCK_MAX_HORIZONTAL_FT:g} ft apart (item 1.2)')
    prov = (f'bottom + {plates} top plate(s) each of {stories} story(ies); '
            f'{height_ft:g} ft cavities')
    if height_ft > FIREBLOCK_MAX_HORIZONTAL_FT + 0.01:
        # Fireblocking is not modeled (no horizontal blocking in plan or
        # takeoff), so a tall cavity is a WARN to verify, not a failure.
        report.add('Fireblocking R602.8', 'stud walls',
                   f'R302.11: {height_ft:g} ft stud cavity is taller than '
                   f'{FIREBLOCK_MAX_HORIZONTAL_FT:g} ft; verify an intermediate '
                   'horizontal fireblock (not modeled)',
                   req, prov, 'WARN')
    else:
        report.add('Fireblocking R602.8', 'stud walls',
                   'Plates close the stud cavities at each floor and ceiling '
                   '(penetrations and soffits are not modeled)',
                   req, prov, 'OK')


# ── R802.11 Roof uplift ──────────────────────────────────────────────────────

# Site-built chord notes look like: 28'0" x 21 trusses
# or 2 x 16'4" x 21 trusses (top chord). Accept ASCII x too.
_SITE_BUILT_TRUSS_COUNT_RE = re.compile('[x' + chr(0xd7) + r']\s*(\d+)\s*trusses\b', re.I)


def _truss_source_is_site_built(settings) -> bool:
    return str(getattr(settings, 'truss_source', 'bought') or 'bought').lower().startswith('site')


def _bought_truss_count(roof: list) -> int:
    """Bought / manufactured units: 'roof truss' and 'gable-end truss' each."""
    n = 0
    for ln in roof:
        desc = str(ln.description).lower()
        if str(ln.unit) == 'each' and ('roof truss' in desc or 'gable-end truss' in desc):
            n += int(math.ceil(_f(ln.qty)))
    return n


def _site_built_truss_count_from_lines(roof: list) -> int:
    """Sum 'x N trusses' in top/bottom-chord lumber notes, not web lumber.

    Top- and bottom-chord notes use the full truss count. Web-lumber notes
    use the common-truss count (total minus gable ends) and must be skipped.
    Merged house+garage lines keep both counts, joined with '; '.
    """
    bottoms: list[int] = []
    tops: list[int] = []
    for ln in roof:
        desc = str(ln.description).lower()
        if 'web lumber' in desc:
            continue
        blob = f'{ln.description} {getattr(ln, "notes", "") or ""}'
        found = [int(m) for m in _SITE_BUILT_TRUSS_COUNT_RE.findall(blob)]
        if not found:
            continue
        if 'bottom-chord' in desc or 'bottom chord' in desc:
            bottoms.extend(found)
        elif 'top-chord' in desc or 'top chord' in desc:
            tops.extend(found)
    if bottoms:
        return sum(bottoms)
    if tops:
        return sum(tops)
    return 0


def _roof_masses_ft(items: list[dict], settings) -> list[tuple[float, float]]:
    """[(span_ft, eave_ft)] per roof the takeoff frames (MaterialEstimator).

    Mirrors the estimator: one box over the enclosed footprint, or one per
    house / garage mass when each fills a rectangle. Span is the X extent.
    """
    rooms = [d for d in items if d.get('type') == 'room']
    if not rooms:
        return []
    try:
        from estimator import MaterialEstimator, EstimatorSettings
        est = MaterialEstimator()
        if settings is None:
            settings = EstimatorSettings()
        classify = (str(getattr(settings, 'building_type', 'building') or 'building')
                    == 'building')
        n_stories = MaterialEstimator._stories_count(settings)
        walls_all = [d for d in items if d.get('type') == 'wall']
        foot = est._building_model(rooms, walls_all, classify, n_stories)['foot_rooms']
        use = foot or rooms
        masses = est._roof_masses(use, classify)
        if len(masses) > 1:
            return [(float(m['w']) / 12.0, float(m['h']) / 12.0) for m in masses]
        span, eave = MaterialEstimator._plan_span(use)
        return [(span, eave)]
    except Exception:
        _log.exception('IRC code checks: roof masses could not be read')
        enclosed = [r for r in rooms
                    if not _DECK_LABEL_RE.search(str(r.get('label', '') or ''))]
        use = enclosed or rooms
        xs = [r['x'] for r in use] + [r['x'] + r['w'] for r in use]
        ys = [r['y'] for r in use] + [r['y'] + r['h'] for r in use]
        return [((max(xs) - min(xs)) / 12.0, (max(ys) - min(ys)) / 12.0)]


def _site_built_truss_count_from_geometry(items: list[dict], settings) -> int:
    """ceil(eave_ft * 12 / spacing) + 1 per roof mass (_calc_trusses, B4-7)."""
    sp = _f(getattr(settings, 'truss_spacing_in', 24.0), 24.0)
    if sp <= 0:
        sp = 24.0
    from takeoff_rules import station_count as _sc
    return sum(_sc(eave * 12.0, sp)
               for _span, eave in _roof_masses_ft(items, settings) if eave > 0)


# ?? R802.11 Table R802.11 uplift demand and tie capacity ?????????????????????

def _interp(x: float, xs: tuple, ys: list) -> float:
    """Linear interpolation inside xs (xs ascending); x must be within range."""
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            if xs[i + 1] == xs[i]:
                return float(ys[i])
            t = (x - xs[i]) / (xs[i + 1] - xs[i])
            return ys[i] + t * (ys[i + 1] - ys[i])
    return float(ys[-1])


def uplift_demand_lb(exposure: str, wind_mph: float, span_ft: float,
                     spacing_in: float, pitch_in12: float):
    """(demand_lb, reason, interpolated). Demand is None when the table does not cover it.

    2024 IRC Table R802.11, pounds per connection (ASD). Footnote g allows
    linear interpolation between tabulated spans and wind speeds only; roof
    pitch and spacing are columns and groups, never interpolated. The 0.75
    (away from corners) and 0.70 (hip) reductions are permitted but not taken.
    """
    expo = str(exposure or '').strip().upper()[:1]
    if expo not in ('B', 'C', 'D'):
        return None, f'Exposure {exposure or "?"} is not B, C or D', False
    speeds = UPLIFT_WIND_SPEEDS_MPH
    use_expo, use_speed = ('C' if expo == 'D' else expo), float(wind_mph)
    if expo == 'D':
        higher = [s for s in speeds if s > use_speed]
        if not higher:
            return None, f'Exposure D at {wind_mph:g} mph is past the table', False
        use_speed = float(higher[0])      # footnote a: next highest tabulated speed
    if use_speed < speeds[0] or use_speed > speeds[-1]:
        return None, (f'{wind_mph:g} mph is outside the table '
                      f'({speeds[0]}-{speeds[-1]} mph)'), False
    if span_ft < UPLIFT_SPANS_FT[0] or span_ft > UPLIFT_SPANS_FT[-1]:
        return None, (f'{span_ft:.1f} ft span is outside the table '
                      f'({UPLIFT_SPANS_FT[0]}-{UPLIFT_SPANS_FT[-1]} ft)'), False
    spacing = next((s for s in UPLIFT_SPACINGS_IN if abs(s - spacing_in) < 0.05), None)
    if spacing is None:
        return None, (f'{spacing_in:g}" o.c. is not a tabulated spacing '
                      f'({"/".join(str(s) for s in UPLIFT_SPACINGS_IN)}")'), False
    rows = UPLIFT_TABLE[use_expo][spacing]
    steep = 1 if pitch_in12 >= UPLIFT_PITCH_SPLIT else 0
    spans = tuple(sorted(rows))
    per_speed = []
    for i in range(len(speeds)):
        col = [rows[sp][2 * i + steep] for sp in spans]
        per_speed.append(_interp(span_ft, spans, col))
    value = _interp(use_speed, tuple(float(s) for s in speeds), per_speed)
    interpolated = (span_ft not in spans) or (use_speed not in speeds)
    return int(math.ceil(value - 1e-9)), '', interpolated


def _wind_inputs(ky) -> tuple[float, str, list[str]]:
    """(Vult mph, exposure, [what was assumed]) from the ky dict."""
    ky = ky or {}
    assumed: list[str] = []
    speed = ky.get('wind_speed_mph')
    try:
        speed = float(speed)
    except (TypeError, ValueError):
        speed = None
    if speed is None or speed <= 0:
        speed = UPLIFT_DEFAULT_WIND_MPH
        assumed.append('wind speed')
    expo = str(ky.get('wind_exposure') or '').strip().upper()[:1]
    if not expo:
        expo = UPLIFT_DEFAULT_EXPOSURE
        assumed.append('exposure')
    return speed, expo, assumed


def _mean_roof_height_ft(settings, span_ft: float, pitch: float) -> float | None:
    """Rough mean roof height above grade: eave height plus half the rise."""
    try:
        n = max(1, int(_f(getattr(settings, 'num_stories', 1), 1) or 1))
        eave_in = first_floor_above_grade_in(settings) + n * story_rise_in(settings)
        return eave_in / 12.0 + (span_ft / 2.0) * (pitch / 12.0) / 2.0
    except Exception:
        return None


def _tie_capacity(roof: list, member: str, chord: str):
    """(capacity_lb | None, provided_text, basis) for the ties the takeoff orders.

    Capacity comes only from a mapped product (TIE_UPLIFT_CAPACITY_LB) and only
    for the nail the takeoff orders. Any unmapped tie or missing nail is None.
    """
    def has(ln, *subs):
        d = str(ln.description).lower()
        return any(s in d for s in subs)

    tie_lines = [ln for ln in roof if has(ln, 'hurricane', 'truss clip', 'rafter tie')]
    if not tie_lines:
        return None, 'no ties in takeoff', ''
    nails_ok = any(has(ln, 'nail') and has(ln, 'connector', 'teco')
                   and has(ln, '1-1/2', '1 1/2', '1' + chr(0xbd)) for ln in roof)
    caps: list[tuple[int, str, str]] = []
    for ln in tie_lines:
        desc = str(ln.description).lower()
        key = next((k for k in TIE_UPLIFT_CAPACITY_LB
                    if re.search(r'(?<![a-z0-9])' + re.escape(k) + r'(?![a-z0-9])', desc)),
                   None)
        if key is None:
            return None, f'tie capacity unknown ({str(ln.description).strip()})', ''
        spec = TIE_UPLIFT_CAPACITY_LB[key]
        if not nails_ok:
            return None, (f'tie capacity unknown ({spec["model"]}; connector nails '
                          f'{spec["nail"]} not in takeoff)'), ''
        if member == 'truss':
            if chord != '2x4':
                return None, (f'tie capacity unknown ({spec["model"]} on a {chord} '
                              f'bottom chord is not in the catalog note)'), ''
            cap = int(spec['truss_2x4_chord'])
            basis = (f'2x4 truss bottom chord, {spec["nail"]} nails, 160%, '
                     f'{spec["maker"]} C-C-2021')
        else:
            vals = spec['rafter_1_5in_nails']
            cap = int(min(vals.values()))
            low = min(vals, key=vals.get)
            basis = (f'{spec["nail"]} nails, lowest of DF/SP, SPF/HF, Southern pine '
                     f'({low}), 160%, {spec["maker"]} C-C-2021')
        caps.append((cap, str(spec['model']), basis))
    cap, model, basis = min(caps, key=lambda c: c[0])
    return cap, f'{model} {cap} lb ({basis})', basis


def _uplift_capacity(items, settings, ky, roof: list, truss: bool, ties: int):
    """Table R802.11 force per connection vs the tie capacity in the takeoff.

    Returns (check, required, provided, severity) or None when no row applies.
    ERROR needs the wind inputs to come from the project (ky) and the tie
    capacity to be a mapped catalog value; assumed inputs cap the row at WARN.
    """
    if truss and ties == 0:
        return None            # the connector count row is already an ERROR
    masses = _roof_masses_ft(items, settings)
    if not masses:
        return None
    wind, expo, assumed = _wind_inputs(ky)
    confident = not assumed
    pitch = _f(getattr(settings, 'roof_pitch', 4), 4)
    if truss:
        spacing = _f(getattr(settings, 'truss_spacing_in', 24.0), 24.0)
    else:
        spacing = _f(getattr(settings, 'rafter_spacing', 16), 16)
    overhang_in = _f(getattr(settings, 'rafter_overhang_ft', 1.5), 1.5) * 12.0
    pitch_txt = '>= 5:12' if pitch >= UPLIFT_PITCH_SPLIT else '< 5:12'
    where = 'R802.11.1 truss' if truss else 'R802.11.2 rafter'
    ass_txt = ''
    if assumed:
        ass_txt = ('; ' + ' and '.join(assumed) + ' assumed, not in the project '
                   f'(ky wind_speed_mph / wind_exposure; assumed {wind:g} mph, Exp {expo})')
    dead = ('table includes 15 psf roof + ceiling dead load; 0.75 away-from-corner and '
            '0.70 hip reductions not taken')

    evals = []
    for span, _eave in masses:
        chord = ''
        if truss:
            chord = (str(getattr(settings, 'truss_chord', '') or '')
                     or ('2x6' if span > 32 else '2x4'))
        reason = ''
        if overhang_in > UPLIFT_MAX_OVERHANG_IN + 0.05:
            reason = (f'{overhang_in:.0f}" overhang is past the {UPLIFT_MAX_OVERHANG_IN:g}" '
                      'limit (footnote c)')
        else:
            mh = _mean_roof_height_ft(settings, span, pitch)
            if mh is not None and mh > UPLIFT_MAX_MEAN_ROOF_HT_FT:
                reason = (f'mean roof height about {mh:.0f} ft is past '
                          f'{UPLIFT_MAX_MEAN_ROOF_HT_FT:g} ft (footnote a)')
        if reason:
            demand, interp = None, False
        else:
            demand, reason, interp = uplift_demand_lb(expo, wind, span, spacing, pitch)
        evals.append({'span': span, 'chord': chord, 'demand': demand,
                      'why': reason, 'interp': interp})

    bad = next((e for e in evals if e['demand'] is None), None)
    if bad is not None:
        # Past Table R802.11 (wind, span, spacing, overhang, height): the table
        # gives no force, so a prescriptive tie cannot be shown to work. That is
        # an ERROR; with the wind speed or exposure assumed it stays a WARN.
        if truss:
            # OWNER6 (GC P2-S3): trusses carry their own uplift reactions on
            # the truss design drawings (R802.10.1); the tie is sized to that
            # reaction, so past the table this is a WARN, not an ERROR.
            return (f'Tie capacity vs truss uplift ({where}): Table R802.11 does not cover '
                    f'this roof ({bad["why"]}). Size each truss tie to the uplift reaction '
                    f'on the truss design drawings (R802.10.1 / R802.11.1.1){ass_txt}',
                    f'uplift per the truss design drawings ({bad["why"]})',
                    f'{ties} ties in takeoff', 'WARN')
        return (f'Tie capacity vs Table R802.11 uplift ({where}): the table does not cover '
                f'this roof ({bad["why"]}). Needs an engineered uplift connection (truss '
                f'design drawings or accepted engineering practice){ass_txt}',
                f'outside R802.11 table, engineered connection required ({bad["why"]})',
                f'{ties} ties in takeoff', 'ERROR' if confident else 'WARN')

    for e in evals:
        if ties > 0:
            e['cap'], e['ptxt'], _basis = _tie_capacity(
                roof, 'truss' if truss else 'rafter', e['chord'])
        else:
            e['cap'], e['ptxt'] = None, 'no ties in takeoff'

    gov = max(evals, key=lambda e: e['demand'])
    other_txt = ''.join(f'; {e["span"]:g} ft roof needs {e["demand"]} lb'
                        for e in evals if e is not gov)
    v_txt = f'{wind:g} mph' + (' (assumed)' if 'wind speed' in assumed else '')
    e_txt = f'Exp {expo}' + (' (assumed)' if 'exposure' in assumed else '')

    def req_text(e):
        return (f'uplift >= {e["demand"]} lb per connection (Table R802.11, {v_txt}, '
                f'{e_txt}, {e["span"]:g} ft span, {spacing:g}" o.c., {pitch_txt} pitch)')

    def interp_txt(e):
        return ' (interpolated, footnote g)' if e['interp'] else ''

    if ties == 0:
        # No connector ordered. Toe-nailing is allowed when the table force is
        # 200 lb or less (R802.11 exception 1); otherwise a rated tie is needed.
        if gov['demand'] <= UPLIFT_TOENAIL_MAX_LB:
            return (f'Table R802.11 force {gov["demand"]} lb{interp_txt(gov)} is within the '
                    f'{UPLIFT_TOENAIL_MAX_LB:g} lb toe-nail exception (R802.11 exception 1), '
                    f'so Table R602.3(1) toe-nailing is allowed; {dead}{ass_txt}{other_txt}',
                    req_text(gov), 'toe-nail per Table R602.3(1); no connector in takeoff',
                    'OK' if confident else 'WARN')
        return (f'Table R802.11 force {gov["demand"]} lb{interp_txt(gov)} exceeds the '
                f'{UPLIFT_TOENAIL_MAX_LB:g} lb toe-nail exception and the takeoff orders no '
                f'connector ({where}); {dead}{ass_txt}{other_txt}',
                req_text(gov), 'no connectors in takeoff',
                'ERROR' if confident else 'WARN')

    unk = next((e for e in evals if e['cap'] is None), None)
    if unk is not None:
        return (f'Tie capacity vs Table R802.11 uplift ({where}): force {unk["demand"]} lb'
                f'{interp_txt(unk)} per connection for the {unk["span"]:g} ft roof; '
                f'{unk["ptxt"]}. Capacity is not assumed; {dead}{ass_txt}{other_txt}',
                req_text(unk), unk['ptxt'], 'WARN')

    cap_ok = all(e['cap'] >= e['demand'] for e in evals)
    # Show the roof with the least margin when one is short, else the highest force.
    show = gov if cap_ok else min(evals, key=lambda e: e['cap'] - e['demand'])
    if cap_ok:
        verdict, sev = ('tie allowable uplift meets the table force',
                        'OK' if confident else 'WARN')
    else:
        verdict, sev = ('tie allowable uplift is below the table force',
                        'ERROR' if confident else 'WARN')
    check = f'{verdict} per connection ({where}, allowable wind/160%); {dead}'
    if truss:
        check += '; truss design drawings govern R802.11.1'
    return (f'{check}{interp_txt(show)}{ass_txt}{other_txt}',
            req_text(show), show['ptxt'], sev)


_TIE_BEARING_NOTE_RE = re.compile(r'\((\d+) of (\d+)[;)]')


def check_uplift(report, items: list[dict], settings, takeoff: _Takeoff,
                 ky: dict | None = None) -> None:
    if not getattr(settings, 'include_roof', False):
        return
    btype = str(getattr(settings, 'building_type', '') or '')
    if btype in _DECKISH + _OPEN_STRUCTURES:
        return   # those takeoffs carry their own rafter-tie lines
    rooms = [d for d in items if d.get('type') == 'room']
    if not rooms:
        return
    truss = str(getattr(settings, 'roof_framing', 'stick')) == 'truss'
    note = 'connector capacity vs Table R802.11 uplift is not checked'
    lines = takeoff.lines()
    if lines is None:
        report.add('Roof uplift R802.11.1', 'roof',
                   f'Roof-to-wall connectors could not be read; {note}',
                   'connector at each rafter/truss bearing',
                   takeoff.failed_text() or 'no takeoff', 'WARN')
        return
    roof = [ln for ln in lines if str(ln.category) == _TAKEOFF_CAT_ROOF]

    def _has(ln, *subs):
        desc = str(ln.description).lower()
        return any(s in desc for s in subs)

    ties = sum(int(math.ceil(_f(ln.qty))) for ln in roof
               if _has(ln, 'hurricane', 'truss clip', 'rafter tie'))
    cap_row = _uplift_capacity(items, settings, ky, roof, truss, ties)
    cap_elem = 'Roof uplift capacity R802.11'
    if truss:
        source = ''
        if _truss_source_is_site_built(settings):
            members = _site_built_truss_count_from_lines(roof)
            if members > 0:
                source = 'site-built chord notes'
            else:
                members = _site_built_truss_count_from_geometry(items, settings)
                if members > 0:
                    source = 'roof length / spacing + 1'
        else:
            members = _bought_truss_count(roof)
        if members <= 0:
            report.add('Roof uplift R802.11.1', 'roof',
                       f'Trussed roof but no truss lines in the takeoff; {note}',
                       'connector at each truss bearing',
                       f'no truss lines; takeoff {ties} ties', 'WARN')
            return
        need = members * 2
        # The takeoff clips only the bearings that sit on a drawn wall or beam
        # ("N of M; none at an unsupported bearing", GC-check-INTEG-28a4434 D).
        # Count those out of the need and say so, so 151 ties for 90 trusses
        # is not a false ERROR (GC 10:40 PM Dec 6 2026).
        bare = 0
        for ln in roof:
            if _has(ln, 'hurricane', 'truss clip', 'rafter tie'):
                m = _TIE_BEARING_NOTE_RE.search(str(ln.notes or ''))
                if m:
                    bare += max(0, int(m.group(2)) - int(m.group(1)))
        need -= bare
        provided = f'takeoff {ties} ties for {members} trusses'
        if source:
            provided = f'{provided} ({source})'
        # The count is verified here. Capacity vs demand is the next row.
        if bare:
            report.add('Roof uplift R802.11.1', 'roof',
                       f'Truss-to-plate connector count at each bearing: {bare} of '
                       f'{members * 2} truss bearings have no wall or beam drawn under '
                       f'them, so the takeoff orders no clip there; add the support '
                       f'(and its clips) or confirm those ends with the truss supplier. '
                       f'Capacity vs Table R802.11 is the Roof uplift capacity row',
                       f'>= {need} connectors (2 per truss, less {bare} unsupported '
                       f'bearings)',
                       provided,
                       'ERROR' if ties < need else 'WARN')
        else:
            report.add('Roof uplift R802.11.1', 'roof',
                       'Truss-to-plate connector count at each bearing; capacity vs '
                       'Table R802.11 is the Roof uplift capacity row',
                       f'>= {need} connectors (2 per truss)',
                       provided,
                       'ERROR' if ties < need else 'OK')
        if cap_row is not None:
            report.add(cap_elem, 'roof', *cap_row)
        return

    # Stick-built rafters: the takeoff carries no per-rafter count to check.
    cap_sev = cap_row[3] if cap_row is not None else 'WARN'
    if ties > 0:
        report.add('Roof uplift R802.11.1', 'roof',
                   'Rafter-to-plate connectors in the takeoff; the count per '
                   'rafter is not checked, capacity is the Roof uplift capacity row',
                   'connector at each rafter bearing',
                   f'takeoff {ties} ties', 'WARN')
    elif cap_sev == 'OK':
        report.add('Roof uplift R802.11.1', 'roof',
                   f'No rafter-to-plate connectors in the takeoff; Table R802.11 uplift is '
                   f'<= {UPLIFT_TOENAIL_MAX_LB:g} lb so toe-nailing (Table R602.3(1)) is '
                   f'allowed (R802.11 exception 1); see the Roof uplift capacity row',
                   'connectors where uplift > 200 lb', 'none in takeoff (not required)', 'OK')
    else:
        report.add('Roof uplift R802.11.1', 'roof',
                   f'No rafter-to-plate connectors in the takeoff. Toe-nailing '
                   f'(Table R602.3(1)) is allowed only where Table R802.11 '
                   f'uplift is <= {UPLIFT_TOENAIL_MAX_LB:g} lb; see the Roof uplift '
                   f'capacity row for the table force',
                   'connectors where uplift > 200 lb',
                   'none in takeoff', 'ERROR' if cap_sev == 'ERROR' else 'WARN')
    if cap_row is not None:
        report.add(cap_elem, 'roof', *cap_row)



# -- R502.5 / Table R602.7(2) floor girders ------------------------------------

_GIRDER_NOTE_RE = re.compile(
    r'^\s*([a-z][a-z ]*?):\s*joist span\s*([\d.]+)\s*ft.*?'
    r'so\s+(\d+)\s+dropped\s+(?:girders?|cantilevers?)\s*\((\d)-(2x\d+)\).*?'
    r',\s*([\d.]+)\s*ft bays.*?posts about every\s+([\d.]+)\s*ft',
    re.IGNORECASE | re.DOTALL)
_STORY_WORDS = {'second': 2, 'third': 3, 'fourth': 4}


def _fmt_ftin_down(inches: float) -> str:
    """Feet and inches, rounded DOWN to the inch (a maximum span)."""
    n = int(math.floor(inches + 1e-6))
    return f"{n // 12}'-{n % 12}\""


def takeoff_girder_groups(lines) -> list[dict]:
    """House floor girder groups the takeoff orders, from the report notes.

    Each: {'place', 'story', 'joist_span_ft', 'n', 'plies', 'size',
    'bay_ft', 'post_ft'}.
    """
    return [g for g, _note in _takeoff_girder_groups_notes(lines)]


# Owner default A (Nov 29 2026, via GC; CQ agreed): a 3-ply 2x10 house
# girder with posts every 8 ft is kept as drawn even past Table R602.7(2);
# Code Check shows that post-spacing case as a WARN, not an ERROR. The
# estimator marks it in the girder note with this phrase.
_OWNER_DEFAULT_A_RE = re.compile(
    r'Owner default 3-ply 2x10 with posts every 8 ft', re.IGNORECASE)


_TIGHTENED_RE = re.compile(r'Posts tightened from ([\d.]+) ft', re.IGNORECASE)


def _is_owner_default_a(g: dict, note: str) -> bool:
    return (g['plies'] == 3 and g['size'] == '2x10'
            and abs(g['post_ft'] - 8.0) < 1e-6
            and bool(_OWNER_DEFAULT_A_RE.search(note or '')))


def _takeoff_girder_groups_notes(lines) -> list[tuple]:
    """(group, note) pairs; see takeoff_girder_groups."""
    out = []
    for ln in lines or []:
        note = str(getattr(ln, 'notes', '') or '')
        m = _GIRDER_NOTE_RE.match(note)
        desc = str(ln.description).lower()
        # House floor members were renamed Cantilever (cq-gc1); older
        # reports still say girder. Skip deck "cantilever beam" lines and
        # hip girder trusses (those notes do not match this regex anyway).
        is_house = (('girder' in desc and 'hip girder' not in desc)
                    or ('cantilever' in desc and 'cantilever beam' not in desc))
        if not m or not is_house:
            continue
        place = ' '.join(m.group(1).lower().split())
        story = 1
        for word, n in _STORY_WORDS.items():
            if place.startswith(word):
                story = n
        kind = ('cantilever' if ('cantilever' in desc and 'cantilever beam' not in desc)
                else 'girder')
        out.append(({'place': place, 'story': story,
                     'joist_span_ft': float(m.group(2)), 'n': int(m.group(3)),
                     'plies': int(m.group(4)), 'size': m.group(5).lower(),
                     'bay_ft': float(m.group(6)), 'post_ft': float(m.group(7)),
                     'kind': kind}, note))
    return out


def check_girders(report, items: list[dict], settings, takeoff: _Takeoff) -> None:
    """2024 IRC R502.5: dropped floor girders against Table R602.7(2).

    R502.5 sends dimension-lumber girders to Tables R602.7(1), (2) and (3); an
    interior floor girder is the interior-bearing-wall case, R602.7(2). The
    table is read at a building width of 2 x the girder's tributary width (the
    joist bay on each side). Required is the interpolated maximum span for the
    size, plies and floors supported; Provided is the post spacing the takeoff
    orders. ERROR when over, OK within, WARN when the size or width is not in
    the table, or when a second floor could bear on the girder. Owner
    default A (3-ply 2x10, posts every 8 ft) past the table is a WARN with
    the same text; the girder is not changed.
    """
    lines = takeoff.lines()
    if lines is None:
        return
    pairs = _takeoff_girder_groups_notes(lines)
    if not pairs:
        return
    stories = _stories(items, settings)
    seen: dict[str, int] = {}
    for g, note in pairs:
        seen[g['place']] = seen.get(g['place'], 0) + 1
        # Owner rule: house center beam labels say Cantilever, never girder,
        # even when an older takeoff note still used that word.
        word = 'cantilever'
        title = 'Cantilever R502.5 (Table R602.7(2))'
        loc = f"{g['place']} {word} {seen[g['place']]}"
        spec = f"{g['plies']}-ply {g['size']}"
        post_in = g['post_ft'] * 12.0
        # UX1-fix: W_eq = L_left + L_right (code_tables.girder_table_width_ft).
        table_w = girder_table_width_ft(g['bay_ft'], g.get('bay_right_ft'))
        if g.get('bay_right_ft') is not None:
            basis = (f"{g['bay_ft']:.1f} + {float(g['bay_right_ft']):.1f} ft joist spans = "
                     f"{table_w:.1f} ft table width, {spec}")
        else:
            basis = (f"{g['bay_ft']:.1f} ft tributary = {table_w:.1f} ft table width, "
                     f"{spec}")
        check = (f"Dropped floor {'Cantilever' if word == 'cantilever' else 'girder'} "
                 f"({g['place']}), {spec}, {g['n']} line(s), "
                 f"posts every {g['post_ft']:g} ft; top braced by lapped joists "
                 '(Table R602.7 note: the spans assume the beam top is braced by lapped '
                 'joists; an unbraced 2x8, 2x10 or 2x12 uses x0.70); No. 2 DF-L/HF/SP/SPF')
        prov = f"{g['post_ft']:g} ft between posts"
        max1 = max_girder_span_in(g['plies'], g['size'], table_w, 1)
        if max1 is None:
            known = max_girder_span_in(g['plies'], g['size'], 24.0, 1) is not None
            why = (f'{table_w:.1f} ft table width is outside 12-36 ft' if known
                   else f'{spec} is not a Table R602.7(2) size')
            report.add(title, loc, check,
                       f'no Table R602.7(2) value: {why}; engineer the {word}',
                       prov, 'WARN')
            continue
        if post_in > max1 + 1e-6:
            # UX2-4a: no owner-default pass; spacing past the table is an ERROR.
            report.add(title, loc, check,
                       f'max {_fmt_ftin_down(max1)} ({basis}, one floor)',
                       prov, 'ERROR')
            continue
        mt = _TIGHTENED_RE.search(note or '')
        tightened = bool(mt and float(mt.group(1)) * 12.0 > max1 + 1e-6)
        if tightened:
            # the drawn post spacing is past the table; the takeoff and plan use the table maximum
            report.add(title, loc, check,
                       f'max {_fmt_ftin_down(max1)} ({basis}, one floor); the drawn '
                       f'{float(mt.group(1)):g} ft post spacing is past the table, so the '
                       f'takeoff and plan use {g["post_ft"]:g} ft',
                       f'{float(mt.group(1)):g} ft between posts (drawn)', 'ERROR')
            # UX1-fix: no continue; the floors-above check below still runs.
        floors_above = max(0, stories - g['story'])
        max2 = (max_girder_span_in(g['plies'], g['size'], table_w, 2)
                if floors_above else None)
        if floors_above and (max2 is None or post_in > max2 + 1e-6):
            lim = (f'{_fmt_ftin_down(max2)} for two floors' if max2 is not None
                   else 'no two-floor value')
            report.add(title, loc,
                       check + '; a bearing wall above is not in the plan',
                       f'max {_fmt_ftin_down(max1)} one floor ({basis}); '
                       f'{lim} if a bearing wall above carries a second floor',
                       prov, 'WARN')
            continue
        if tightened:
            continue
        report.add(title, loc, check,
                   f'max {_fmt_ftin_down(max1)} ({basis}, one floor)',
                   prov, 'OK')

# ── R507.3.1 tributary area from drawn posts (Wren int-r1 L) ─────────────────

_POST_LINE_TOL_IN = 6.0


def _deck_rects(items: list[dict]) -> list[tuple]:
    rects = [_rect(d) for d in items if d.get('type') == 'joist_fill']
    rects += [_rect(d) for d in items if d.get('type') == 'room'
              and _DECK_LABEL_RE.search(str(d.get('label', '') or ''))]
    return rects


def post_tributary_ft2(posts: list[dict], items: list[dict]) -> list:
    """Deck area each drawn post carries, from the drawn post grid.

    Per axis: half the gap to the next post on the same line each side; on a
    side with no neighbour, the overhang out to the deck edge (joist fill or
    labelled deck room around the post). None for a post with no neighbour on
    an axis; the caller then falls back to the settings spacing.
    """
    rects = _deck_rects(items)
    pts = [(_f(p.get('x')), _f(p.get('y'))) for p in posts]
    out = []
    for px, py in pts:
        home = [r for r in rects if _near_rect(px, py, r, _POST_LINE_TOL_IN)]

        def _extent(axis):
            c, o = (px, py) if axis == 0 else (py, px)
            line = [(q[axis], q[1 - axis]) for q in pts]
            same = [v for v, w in line if abs(w - o) <= _POST_LINE_TOL_IN
                    and abs(v - c) > _POST_LINE_TOL_IN]
            lo = [v for v in same if v < c]
            hi = [v for v in same if v > c]
            if not lo and not hi:
                return None
            ext = 0.0
            for side, nb in ((-1, lo), (1, hi)):
                if nb:
                    ext += abs(c - (max(nb) if side < 0 else min(nb))) / 2.0
                elif home:
                    edge = (min(r[axis] for r in home) if side < 0
                            else max(r[axis] + r[axis + 2] for r in home))
                    ext += max(0.0, (c - edge) if side < 0 else (edge - c))
            return ext

        ex, ey = _extent(0), _extent(1)
        out.append(None if ex is None or ey is None else ex * ey / 144.0)
    return out


# ── R802.4.1 rafter runs from the drawn roofs (Wren int-r1 P) ────────────────


_RAFTER_TAKEOFF_RE = re.compile(r'(\d+x\d+)\s+rafter', re.IGNORECASE)


def rafter_size_from_takeoff_lines(lines) -> str | None:
    """Nominal size of a common rafter takeoff line, or None.

    Hip rafter and jack rafter lines are skipped so a stick hip roof is
    scored against the common rafter, not a larger hip.
    """
    if not lines:
        return None
    found = []
    for ln in lines:
        desc = str(getattr(ln, 'description', '') or '')
        low = desc.lower()
        use = str(getattr(ln, 'use_note', '') or '').lower()
        blob = f'{low} {use}'
        if 'rafter' not in blob or 'collar' in low or 'truss' in low:
            continue
        if 'hip rafter' in blob or 'jack rafter' in blob:
            continue
        m = _RAFTER_TAKEOFF_RE.search(desc)
        if m:
            found.append(m.group(1).lower())
    if not found:
        return None
    order = ['2x4', '2x6', '2x8', '2x10', '2x12', '2x12+']
    # The governing member: when QB orders a size per roof (2x8 and 2x6),
    # the check uses the largest so a long run is not scored against the
    # short-run size. A single-size takeoff is unchanged.
    return max(found, key=lambda sz: order.index(sz) if sz in order else -1)


def takeoff_rafter_size(items, settings) -> str | None:
    """Run the material takeoff (unchanged) and return the rafter size it ordered."""
    import copy
    try:
        from estimator import MaterialEstimator
        report = MaterialEstimator().run(copy.deepcopy(items), copy.deepcopy(settings))
    except Exception:
        _log.exception('rafter takeoff size failed')
        return None
    return rafter_size_from_takeoff_lines(report.lines)


def rafter_runs(items: list[dict]) -> list[tuple]:
    """[(location, run_ft, basis)] for stick rafters.

    Each drawn roof: span across the ridge (w when the ridge runs 'y', h when
    'x'), split at ridge_at (center by default); the longer side governs.
    No roofs drawn: each non-deck room's short side / 2. Never the envelope.
    """
    roofs = canonical_order([d for d in items if d.get('type') == 'roof'])
    out = []
    for idx, rf in enumerate(roofs):
        w, h = abs(_f(rf.get('w'))), abs(_f(rf.get('h')))
        span = h if rf.get('ridge') == 'x' else w
        if span < 1:
            continue
        raw = rf.get('ridge_at')
        try:
            t = 0.5 if raw in (None, '') else float(raw)
        except (TypeError, ValueError):
            t = 0.5
        if t > 1.0:
            run = span * t          # ridge beyond the piece (shed-like)
        else:
            t = min(0.92, max(0.08, t))
            run = span * max(t, 1.0 - t)
        label = str(rf.get('label', '') or '') or f'roof {idx + 1}'
        out.append((label, run / 12.0,
                    f'{span / 12.0:.1f} ft roof span'))
    if out:
        return out
    for rm in canonical_order(items):
        if rm.get('type') != 'room':
            continue
        label = str(rm.get('label', '') or '')
        if _DECK_LABEL_RE.search(label):
            continue
        w, h = abs(_f(rm.get('w'))), abs(_f(rm.get('h')))
        short = min(w, h)
        if short < 1:
            continue
        out.append((label or 'room', short / 24.0,
                    f'{short / 12.0:.1f} ft room span, no roof drawn'))
    return out


def check_kind_decks(report, items, settings) -> None:
    """Deck feature: PE flags and guard requirement for rooms with a saved Kind."""
    try:
        import takeoff_rules as dd
    except Exception:
        return
    if not dd.has_kind_deck(items):
        return
    for d, g in dd.designs_for(items, settings):
        lab = str(d.get('label') or '').strip() or g['kind']
        if g.get('patio'):
            continue
        add = report.add
        if g['guard']:
            msg = (f"{lab}: deck {g['height_in']:.0f} in above grade (over 30 in): guard "
                   f"{g['guard_height_in']:g} in high, {g['baluster_gap_in']:g} in balusters "
                   f"({dd.PRELIM})")
        else:
            msg = f"{lab}: deck {g['height_in']:.0f} in above grade: no guard required ({dd.PRELIM})"
        add('Deck guard (Kind)', 'Decks', lab, 'R312.1', msg, 'INFO')
        for kind_el, seq in (('Deck attachment (Kind)', g.get('warnings') or []),
                             ('Deck PE (Kind)', g['flags'])):
            for f in seq:
                w = f"{lab}: {f} ({dd.PRELIM})"
                add(kind_el, 'Decks', lab, 'design', w, 'WARN')
