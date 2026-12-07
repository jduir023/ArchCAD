"""irc2024_tables.py - code tables used by the takeoff rules (DennCad Batch 3).

Owner rule (Dec 6, 2026 7:22 AM CT): the takeoff follows the national model
code, the International Residential Code, current edition 2024, not any state
code. Every table below is one named constant, and each cites its 2024 IRC
section, so a future edition change is one edit in this file.

Values were read from 2024 IRC adoption copies (ICC chapter handouts and
jurisdiction deck/energy guides that reprint the 2024 tables). Where the
2024 value differs from the 2021 value that GC quoted, the constant says so.
GC re-checks these against the book (assessment-2026-12-06, B3 diff).
"""
from __future__ import annotations

IRC_EDITION: str = '2024 IRC'

# ── Decks: ledger ────────────────────────────────────────────────────────────
# R507.9.1.1 (and Table R507.9.1.3(1) footnote): a deck ledger is at least a
# 2x8 PT. Same in 2021 and 2024.
DECK_LEDGER_MIN_SIZE: str = '2x8'

# Table R507.9.1.3(1): 1/2" lag screw, 15/32" max sheathing, 2x band joist,
# 40 psf live + 10 psf dead. (max joist span ft, max o.c. in). Same in 2021
# and 2024. Past 18 ft the table does not apply (R507.9.1.4: design).
DECK_LEDGER_LAG_OC_IN: tuple[tuple[float, float], ...] = (
    (6.0, 30.0), (8.0, 23.0), (10.0, 18.0), (12.0, 15.0),
    (14.0, 13.0), (16.0, 11.0), (18.0, 10.0),
)
# Table R507.9.1.3(2): fasteners at least 2" from the ledger ends.
DECK_LEDGER_END_DIST_IN: float = 2.0

# R507.9.2 lateral load connection, item 1: two hold-down devices, each at
# least 1,500 lb (ASD), within 24" of each end of the deck. (2024 also allows
# item 2: four 750 lb devices.)
DECK_LATERAL_HOLDDOWNS: int = 2
DECK_LATERAL_HOLDDOWN_LB: int = 1500
DECK_LATERAL_HOLDDOWN_END_IN: float = 24.0

# ── Crawl space ventilation and access ───────────────────────────────────────
# R408.1 / R408.2: 1 sq ft net free area per 150 sq ft of crawl space, one
# opening within 3 ft of each corner. Where the ground is covered with a
# Class I vapor retarder, 1 sq ft per 1,500 sq ft (R408.2 exception).
CRAWL_VENT_SQFT_PER_NFA: float = 150.0
CRAWL_VENT_SQFT_PER_NFA_WITH_RETARDER: float = 1500.0
CRAWL_VENT_CORNER_MAX_FT: float = 3.0
# R408.2: ground vapor retarder joints lapped 6".
CRAWL_RETARDER_LAP_IN: float = 6.0
# R408.4: access opening at least 18" x 24" through the floor, or 16" x 24" through the perimeter wall.
CRAWL_ACCESS_WALL_IN: tuple[float, float] = (16.0, 24.0)

# ── Attic ventilation ────────────────────────────────────────────────────────
# R806.2: net free area at least 1/150 of the vented space (1/300 only under
# the R806.2 exception: 40-50% of the area in the upper attic, plus a Class
# I/II ceiling vapor retarder in CZ 6-8). The takeoff uses 1/150.
ATTIC_VENT_SQFT_PER_NFA: float = 150.0

# ── Tall stud walls ──────────────────────────────────────────────────────────
# Table R602.3(5): laterally unsupported bearing stud height 10 ft for 2x4
# and 2x6 (code_tables.STUD_MAX_HEIGHT_BEARING_FT holds the same values and
# feeds the Code Check panel). Same in 2021 and 2024.
TALL_STUD_SECTION: str = 'Table R602.3(5)'

# ── Fireblocking ─────────────────────────────────────────────────────────────
# R302.11 item 1.2: horizontal fireblocks at intervals no more than 10 ft
# (code_tables.FIREBLOCK_MAX_HORIZONTAL_FT, same value).
FIREBLOCK_SECTION: str = 'R302.11'

# ── Energy: insulation by climate zone ───────────────────────────────────────
# Table N1102.1.3 (2024 IRC). {zone: (ceiling R, wood-framed wall options)}.
# 2024 differs from 2021: ceilings in CZ 2-3 are R-38 (2021: R-49) and in
# CZ 4-8 R-49 (2021: R-60). Wood walls CZ 4-8: R-30, or 20+5ci, 13+10ci,
# 0+20ci. Keys: '0'..'8' and '4C' (marine 4 uses the CZ 5 column).
INSULATION_MIN_R: dict[str, tuple[int, str, int]] = {
    # zone: (ceiling R, wall text, wall cavity R with no continuous insulation)
    '0':  (30, 'R-13 or R-0+10ci', 13),
    '1':  (30, 'R-13 or R-0+10ci', 13),
    '2':  (38, 'R-13 or R-0+10ci', 13),
    '3':  (38, 'R-20, R-13+5ci or R-0+15ci', 20),
    '4':  (49, 'R-30, R-20+5ci, R-13+10ci or R-0+20ci', 30),
    '4C': (49, 'R-30, R-20+5ci, R-13+10ci or R-0+20ci', 30),
    '5':  (49, 'R-30, R-20+5ci, R-13+10ci or R-0+20ci', 30),
    '6':  (49, 'R-30, R-20+5ci, R-13+10ci or R-0+20ci', 30),
    '7':  (49, 'R-30, R-20+5ci, R-13+10ci or R-0+20ci', 30),
    '8':  (49, 'R-30, R-20+5ci, R-13+10ci or R-0+20ci', 30),
}
INSULATION_SECTION: str = 'Table N1102.1.3'
# R702.7: a Class I or II interior vapor retarder is required on frame walls
# in CZ 5-8 and Marine 4; elsewhere the class is limited by R702.7.
VAPOR_RETARDER_REQUIRED_ZONES: tuple[str, ...] = ('4C', '5', '6', '7', '8')
VAPOR_RETARDER_SECTION: str = 'R702.7'

# ── Roof (cites for the takeoff and for the B2 roof-on warning) ─────────────
# Import these, never retype them: a future edition is one edit here.
# All loaded by GC from the ICC 2024 pages (fixes/GC-IRC2024-check.md).
# R806.2: attic NFA 1/150; 1/300 only in CZ 6-8 with a Class I/II ceiling
# retarder AND 40-50% of the area in upper vents (rest low).
ATTIC_VENT_SECTION: str = 'R806.2'
ATTIC_VENT_SQFT_PER_NFA_REDUCED: float = 300.0
ATTIC_VENT_REDUCED_ZONES: tuple = ('6', '7', '8')
ATTIC_VENT_UPPER_SHARE: tuple = (0.40, 0.50)
ATTIC_CROSS_VENT_SECTION: str = 'R806.1'
ATTIC_AIR_SPACE_SECTION: str = 'R806.3'       # 1" air space at the vents
# R905.1.2 ice barrier: eave edge to 24" inside the exterior wall line;
# 36" along the slope at 8:12 and steeper; detached unconditioned accessory
# structures exempt. Whether the takeoff lists it is an owner call (GC-A09).
ICE_BARRIER_SECTION: str = 'R905.1.2'
ICE_BARRIER_INSIDE_WALL_IN: float = 24.0
ICE_BARRIER_STEEP_PITCH: int = 8
ICE_BARRIER_STEEP_ALONG_SLOPE_IN: float = 36.0
# R905.2.8.5: drip edge at eaves and rake edges of shingle roofs (code
# flashing, not metal-roof trim).
DRIP_EDGE_SECTION: str = 'R905.2.8.5'

# 9:26 edition cleanup (GC B2-recheck / B4): every table and section the
# takeoff names, 2024 numbering only. No 2015/2021/KRC cite anywhere else.
HEADER_EXT_TABLE: str = 'Table R602.7(1)'      # exterior bearing wall headers
HEADER_INT_TABLE: str = 'Table R602.7(2)'      # interior bearing wall headers
DECK_BEAM_TABLE: str = 'Table R507.5(1)'       # deck beam spans
DECK_FOOTING_TABLE: str = 'Table R507.3.1'     # deck footing sizes
DECK_JOIST_TABLE: str = 'Table R507.6'         # deck joist spans
FLOOR_JOIST_TABLE: str = 'Table R502.3.1(2)'
FLOOR_JOIST_LAP_SECTION: str = 'R502.6'        # joists lapped over bearing
CEILING_JOIST_SECTION: str = 'R802.5'          # ceiling joists
CEILING_JOIST_TABLES: str = 'Tables R802.5.1(1) and R802.5.1(2)'
CEILING_JOIST_LAP_SECTION: str = 'R802.5.2.1'  # ceiling joists lapped over bearing
RAFTER_TIE_SECTION: str = 'R802.5.2.2'         # ceiling joists as rafter ties
RAFTER_SECTION: str = 'R802.4'                 # rafters
RAFTER_TABLE: str = 'Table R802.4.1(1)'
RAFTER_TABLES: str = 'Tables R802.4.1(1) through R802.4.1(9)'
UPLIFT_TABLE: str = 'Table R802.11'            # rafter/truss uplift
CLIMATE_SECTION: str = 'R301.2'                # wind / snow / design criteria
CRAWL_CLEARANCE_SECTION: str = 'R317.1'        # 18" wood clearance (R304.1 is room area)
CRAWL_CLEARANCE_MIN_IN: float = 18.0
CRAWL_ACCESS_SECTION: str = 'R408.4'
FOOTING_MIN_DEPTH_SECTION: str = 'R403.1.4'    # 12" below undisturbed grade
FOOTING_MIN_DEPTH_IN: float = 12.0
FROST_PROTECTION_SECTION: str = 'R403.1.4.1'  # below the frost line (Table R301.2)
# B3 GC 14:53 (owner: "Frost depth is a min. Of 24”"): the one default
# frost depth for the takeoff and the code checker, and the floor.
# Footings go at least 24 in below grade, deeper only if the job frost
# is greater (R403.1.4.1, Table R301.2). Confirm local; code may require
# deeper. The IRC R403.1.4 12 in minimum stays in FOOTING_MIN_DEPTH_IN.
DEFAULT_FROST_DEPTH_IN: int = 24
# A saved job frost depth counts only when it is a number > 0 and <= this.
FROST_DEPTH_MAX_IN: float = 120.0
WIND_MAP_FIGURE: str = 'Figure R301.2(2)'       # ultimate design wind speeds
SNOW_MAP_FIGURE: str = 'Figure R301.2(3)'       # ASD ground snow loads (or IBC 1608)
GROUND_SNOW_SECTION: str = 'R301.2.3'


def irc(ref: str) -> str:
    """'2024 IRC Table R602.7(1)' for a section or table string."""
    return f'{IRC_EDITION} {ref}'


# One lookup for warnings: {topic: 'YYYY IRC Rnnn'}.
CITES: dict = {
    'attic_vent': f'{IRC_EDITION} {ATTIC_VENT_SECTION}',
    'attic_cross_vent': f'{IRC_EDITION} {ATTIC_CROSS_VENT_SECTION}',
    'ice_barrier': f'{IRC_EDITION} {ICE_BARRIER_SECTION}',
    'drip_edge': f'{IRC_EDITION} {DRIP_EDGE_SECTION}',
    'crawl_vent': f'{IRC_EDITION} R408.2',
    'crawl_access': f'{IRC_EDITION} R408.4',
    'anchor_bolts': f'{IRC_EDITION} R403.1.6',
    'insulation': f'{IRC_EDITION} {INSULATION_SECTION}',
    'vapor_retarder': f'{IRC_EDITION} {VAPOR_RETARDER_SECTION}',
    'guards': f'{IRC_EDITION} R321.1',
    'stairs': f'{IRC_EDITION} R318.7',
    'handrails': f'{IRC_EDITION} R320',
    'decay_protection': f'{IRC_EDITION} R317.1',
    'deck_connectors': f'{IRC_EDITION} R507.2.3',
    'fireblocking': f'{IRC_EDITION} R302.11',
    'headers_ext': f'{IRC_EDITION} {HEADER_EXT_TABLE}',
    'headers_int': f'{IRC_EDITION} {HEADER_INT_TABLE}',
    'deck_beam': f'{IRC_EDITION} {DECK_BEAM_TABLE}',
    'deck_footing': f'{IRC_EDITION} {DECK_FOOTING_TABLE}',
    'ceiling_joists': f'{IRC_EDITION} {CEILING_JOIST_SECTION}',
    'ceiling_joist_lap': f'{IRC_EDITION} {CEILING_JOIST_LAP_SECTION}',
    'rafters': f'{IRC_EDITION} {RAFTER_SECTION}',
    'rafter_ties': f'{IRC_EDITION} {RAFTER_TIE_SECTION}',
    'uplift': f'{IRC_EDITION} {UPLIFT_TABLE}',
    'climate': f'{IRC_EDITION} {CLIMATE_SECTION}',
    'crawl_clearance': f'{IRC_EDITION} {CRAWL_CLEARANCE_SECTION}',
    'footing_depth': f'{IRC_EDITION} {FOOTING_MIN_DEPTH_SECTION}',
    'frost_protection': f'{IRC_EDITION} {FROST_PROTECTION_SECTION}',
    'wind_map': f'{IRC_EDITION} {WIND_MAP_FIGURE}',
    'snow_map': f'{IRC_EDITION} {SNOW_MAP_FIGURE}',
    'ice_barrier_exception': f'{IRC_EDITION} {ICE_BARRIER_SECTION} exception',
}


def cite(topic: str) -> str:
    """'2024 IRC R806.2' for a CITES topic (KeyError on a typo, on purpose)."""
    return CITES[topic]

# ── Low-slope roofs (B4g, owner request Dec 6, 2026 7:10 PM CT) ─────────────
# Baked in on purpose: nothing here is looked up at run time. 2024 IRC, pitch
# in inches of rise per 12 in of run.
# R905.2.2: asphalt shingles only on 2:12 or steeper; from 2:12 up to (not
# including) 4:12, double underlayment per R905.1.1.
SHINGLE_MIN_PITCH: float = 2.0
SHINGLE_DOUBLE_UNDERLAY_BELOW_PITCH: float = 4.0
SHINGLE_SLOPE_SECTION: str = 'R905.2.2'
UNDERLAYMENT_SECTION: str = 'R905.1.1'
# R905.10.2 item 1: lapped, nonsoldered-seam metal roof panels without applied
# lap sealant need 3:12 or steeper (with applied lap sealant item 2 allows
# 1/2:12, standing seam item 3 allows 1/4:12). The takeoff lists no lap
# sealant on a metal roof, so its lapped panels are the no-sealant case.
METAL_LAPPED_NO_SEALANT_MIN_PITCH: float = 3.0
METAL_SLOPE_SECTION: str = 'R905.10.2'


def _pitch_text(pitch: float) -> str:
    return f'{float(pitch):.2f}'.rstrip('0').rstrip('.')


def low_slope_finding(material: str, pitch: float) -> str | None:
    """None when this pitch is fine for the covering, else which rule it
    breaks: 'shingle_not_allowed', 'shingle_double_underlay' or
    'metal_lapped_no_sealant'. A small tolerance keeps 4:12 drawn as 3.999
    from warning."""
    p = float(pitch or 0.0)
    eps = 0.005
    if str(material or '').lower() == 'metal':
        if p < METAL_LAPPED_NO_SEALANT_MIN_PITCH - eps:
            return 'metal_lapped_no_sealant'
        return None
    if p < SHINGLE_MIN_PITCH - eps:
        return 'shingle_not_allowed'
    if p < SHINGLE_DOUBLE_UNDERLAY_BELOW_PITCH - eps:
        return 'shingle_double_underlay'
    return None


def low_slope_message(plane: str, material: str, pitch: float) -> str | None:
    """The plain warning for one roof plane, or None when it is fine."""
    kind = low_slope_finding(material, pitch)
    if kind is None:
        return None
    pt = _pitch_text(pitch)
    if kind == 'shingle_not_allowed':
        return (f'Roof plane "{plane}" is {pt}:12. Asphalt shingles are not '
                f'allowed below {SHINGLE_MIN_PITCH:g}:12 ({IRC_EDITION} '
                f'{SHINGLE_SLOPE_SECTION}). Use a low-slope roof covering or '
                f'raise the pitch.')
    if kind == 'shingle_double_underlay':
        return (f'Roof plane "{plane}" is {pt}:12. Shingles below '
                f'{SHINGLE_DOUBLE_UNDERLAY_BELOW_PITCH:g}:12 need double '
                f'underlayment ({IRC_EDITION} {SHINGLE_SLOPE_SECTION} / '
                f'{UNDERLAYMENT_SECTION}); the takeoff lists a single layer, '
                f'so order the second one.')
    return (f'Roof plane "{plane}" is {pt}:12. Lapped metal panels with no '
            f'lap sealant need {METAL_LAPPED_NO_SEALANT_MIN_PITCH:g}:12 or '
            f'steeper ({IRC_EDITION} {METAL_SLOPE_SECTION}). The takeoff '
            f'lists no lap sealant: add applied lap sealant, use standing-seam '
            f'panels, or raise the pitch.')
