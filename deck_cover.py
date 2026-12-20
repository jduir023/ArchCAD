"""Deck cover (owner t815u): an attached awning (lean-to roof on posts off a ledger on the
house) or an attached pergola over a deck drawn against the house.  One plan feeds both the
take-off lines and the 3D model, so every post, beam, rafter, purlin, slat and roof panel
drawn in 3D is a line in the estimate and the other way round.  Off ('none') by default:
drawings without a cover keep identical take-offs."""
from __future__ import annotations

import math
from takeoff_rules import ceil_qty

STYLES = ('none', 'awning', 'pergola')
ROOFINGS = ('metal', 'shingles', 'polycarbonate')
PITCHES = (1.0, 2.0, 3.0, 4.0)
DEFAULT = {'style': 'none', 'roofing': 'metal', 'pitch': 2.0}
# One list for every cover picker (3D right-click, plan right-click, plan Properties):
# (label, style, roofing or None)
CHOICES = (('No cover', 'none', None),
           ('Awning, metal roof', 'awning', 'metal'),
           ('Awning, shingle roof', 'awning', 'shingles'),
           ('Awning, clear polycarbonate', 'awning', 'polycarbonate'),
           ('Pergola (open slats)', 'pergola', None))


def choice_index(style, roofing) -> int:
    """Index into CHOICES for a saved style / roofing (0 = no cover)."""
    for i, (_l, st, rf) in enumerate(CHOICES):
        if st == style and (rf is None or rf == roofing):
            return i
    return 0


def choice_kw(i) -> dict:
    """The MainWindow._set_deck_opts keywords for CHOICES[i]."""
    _l, st, rf = CHOICES[int(i)]
    kw = {'cover': st}
    if rf:
        kw['cover_roofing'] = rf
    return kw

POST_SP_IN = 96.0          # cover posts at 8 ft max along the outer beam
OVERHANG_IN = 12.0         # rafters run 12 in past the beam
BEAM_DEPTH_IN = 9.25       # doubled 2x10 beam
POST_IN = 5.5              # 6x6 posts
MIN_BEAM_TOP_IN = 88.0     # about 6'-7" clear under the doubled 2x10 beam
PERGOLA_TOP_MAX_IN = 108.0
SLAT_SP_IN = 12.0          # pergola 2x2 shade slats
FOOTING_DIA_IN = 12.0
FOOTING_DEPTH_IN = 42.0
BAG_CUFT = 0.6             # 80 lb bag yields about 0.6 cu ft


def norm(cfg) -> dict:
    c = dict(DEFAULT)
    if isinstance(cfg, dict):
        c.update({k: cfg[k] for k in DEFAULT if k in cfg})
    elif isinstance(cfg, str):
        c['style'] = cfg
    if c['style'] not in STYLES:
        c['style'] = 'none'
    if c['roofing'] not in ROOFINGS:
        c['roofing'] = 'metal'
    try:
        c['pitch'] = float(c['pitch'])
    except (TypeError, ValueError):
        c['pitch'] = 2.0
    c['pitch'] = max(0.5, min(6.0, c['pitch']))
    return c


def is_on(cfg) -> bool:
    return norm(cfg)['style'] != 'none'


def _stock(ft: float) -> int:
    for s in (8, 10, 12, 14, 16, 20):
        if ft <= s + 1e-6:
            return s
    return int(ceil_qty(ft / 2.0) * 2)


def _even(a: float, b: float, n: int) -> list:
    if n <= 1:
        return [(a + b) / 2.0]
    return [a + (b - a) * i / (n - 1) for i in range(n)]


def _clear_stair_posts(posts: list, L_in: float, stair_gap) -> list:
    """Walk #42 (New Orleans Shotgun): keep cover posts out of an outer-edge stair
    opening. Any post landing inside the stair opening (+ stair newel clearance) is
    replaced by flanking posts on both sides, keeping every span <= POST_SP_IN."""
    if not stair_gap or len(posts) < 2:
        return posts
    g0, g1 = float(stair_gap[0]), float(stair_gap[1])
    if g1 <= g0:
        return posts
    margin = 3.0 + POST_IN / 2.0
    lo_c, hi_c = g0 - margin, g1 + margin
    if not any(lo_c < p < hi_c for p in posts):
        return posts
    end_lo, end_hi = POST_IN / 2.0, L_in - POST_IN / 2.0
    kept = [p for p in posts if not (lo_c < p < hi_c)]
    for flank in (lo_c, hi_c):
        if end_lo + 12.0 <= flank <= end_hi - 12.0:
            kept.append(flank)
    kept.sort()
    out = [kept[0]]
    for b in kept[1:]:
        a = out[-1]
        if b - a > POST_SP_IN + 1e-6:
            n_seg = int(ceil_qty((b - a) / POST_SP_IN))
            for k in range(1, n_seg):
                out.append(a + (b - a) * k / n_seg)
        out.append(b)
    return out


def plan(L_in: float, D_in: float, cfg, wall_h_in: float = 96.0, deck_h_in: float = 36.0,
         stair_gap=None):
    """Layout in deck-local inches: 'along' runs the ledger (0..L), 'span' runs away from the
    house (0 at the wall, D at the outer deck edge).  z is above the deck surface."""
    c = norm(cfg)
    if c['style'] == 'none' or L_in < 36.0 or D_in < 36.0:
        return None
    awning = c['style'] == 'awning'
    top_wall = float(wall_h_in or 96.0) - 4.0          # ledger just under the eave / soffit
    pitch = c['pitch'] if awning else 0.0
    fitted = False
    if awning:
        # The ledger stays on the wall below the eave; a pitch that would drop the beam
        # under head height is flattened to fit (never below 1/4 in 12).
        room = top_wall - MIN_BEAM_TOP_IN
        fit = room * 12.0 / D_in if room > 0 else 0.0
        if fit < pitch:
            pitch = max(0.25, round(fit * 4.0 - 0.5) / 4.0 if fit >= 0.25 else 0.25)
            fitted = True
        z_ledger = top_wall
        z_beam = z_ledger - D_in * pitch / 12.0
    else:
        z_beam = max(MIN_BEAM_TOP_IN, min(top_wall, PERGOLA_TOP_MAX_IN))
        z_ledger = z_beam
    n_posts = int(ceil_qty(L_in / POST_SP_IN)) + 1
    posts = _even(POST_IN / 2.0, L_in - POST_IN / 2.0, n_posts)
    if stair_gap is not None:
        posts = _clear_stair_posts(posts, L_in, stair_gap)
    oc = 24.0 if awning else 16.0
    # Rafter size by the run from the ledger to the beam (light roof, 20 psf): up to 10 ft
    # 2x6, up to 14 ft 2x8, longer 2x10 (pergola rafters at least 2x8).
    if D_in <= 120 and awning:
        rsize = '2x6'
    elif D_in <= 168:
        rsize = '2x8'
    else:
        rsize = '2x10'
    rdepth = {'2x6': 5.5, '2x8': 7.25, '2x10': 9.25}[rsize]
    n_raf = int(ceil_qty(L_in / oc)) + 1
    rafters = _even(0.75, L_in - 0.75, n_raf)
    slope = math.sqrt(1.0 + (pitch / 12.0) ** 2)
    raf_len_in = (D_in + OVERHANG_IN) * slope
    roof_area = L_in * (D_in + OVERHANG_IN) * slope / 144.0 if awning else 0.0
    slats = []
    if not awning:
        n_s = int(ceil_qty((D_in + OVERHANG_IN) / SLAT_SP_IN)) + 1
        slats = _even(1.0, D_in + OVERHANG_IN - 1.0, n_s)
    purlins = []
    if awning and c['roofing'] in ('metal', 'polycarbonate'):
        n_p = int(ceil_qty((D_in + OVERHANG_IN) / 24.0)) + 1
        purlins = _even(2.0, D_in + OVERHANG_IN - 2.0, n_p)
    # Post from its footing at grade to the beam (deck height + clear height under the beam).
    post_len_in = float(deck_h_in) + z_beam - BEAM_DEPTH_IN
    return {'style': c['style'], 'roofing': c['roofing'], 'pitch': pitch,
            'L': float(L_in), 'D': float(D_in), 'z_beam': z_beam, 'z_ledger': z_ledger,
            'posts': posts, 'rafters': rafters, 'rsize': rsize, 'rdepth': rdepth, 'oc': oc,
            'raf_len_in': raf_len_in, 'roof_area': roof_area, 'slats': slats,
            'purlins': purlins, 'post_len_in': post_len_in, 'deck_h_in': float(deck_h_in),
            'asked_pitch': c['pitch'], 'fitted': fitted}


def _runs(ft: float, max_stock: int = 20) -> dict:
    if ft <= max_stock:
        return {_stock(ft): 1}
    n = int(ceil_qty(ft / max_stock))
    return {_stock(ft / n): n}


def lines(p, waste_pct: float = 10.0) -> list:
    """[(description, qty, unit, note)] for one cover plan (deck-section lines)."""
    if not p:
        return []
    out = []
    W = 1.0 + float(waste_pct) / 100.0
    L_ft = p['L'] / 12.0
    awn = p['style'] == 'awning'
    what = (f"attached awning, {p['pitch']:g}/12 {p['roofing']}" if awn else 'attached pergola')
    note = f"{what}, {p['L'] / 12:.1f} x {p['D'] / 12:.1f} ft"
    if p.get('fitted'):
        note += f" (pitch cut from {p['asked_pitch']:g}/12 to fit under the eave)"
    n_posts = len(p['posts'])
    out.append((f"Cover: PT 6x6 post × {_stock(p['post_len_in'] / 12.0)}'", n_posts, 'pcs',
                f'{note}; posts at 8 ft max on their own footings'))
    cuft = math.pi * (FOOTING_DIA_IN / 24.0) ** 2 * (FOOTING_DEPTH_IN / 12.0)
    out.append(('Cover: 12" dia. footing tube form (4 ft)', n_posts, 'pcs', 'One per cover post'))
    out.append(('Cover: 80 lb concrete bag (post footings)',
                n_posts * int(ceil_qty(cuft / BAG_CUFT)), 'bags', f'{cuft:.1f} cu ft per footing'))
    out.append(('Cover: Simpson ABU66 post base', n_posts, 'each', ''))
    out.append(('Cover: Simpson BCS post-to-beam cap', n_posts, 'each', ''))
    for s, c in sorted(_runs(L_ft).items()):
        out.append((f"Cover: PT 2x10 beam (2-ply) × {s}'", c * 2, 'pcs', 'Doubled beam on the posts'))
        out.append((f"Cover: PT 2x8 ledger × {s}'", c, 'pcs', 'On the house rim / wall framing'))
    out.append(('Cover: 1/2" × 4" ledger lag screw', int(ceil_qty(p['L'] / 16.0)) + 1, 'each',
                'Staggered about 16 in o.c.'))
    n_r = len(p['rafters'])
    out.append((f"Cover: PT {p['rsize']} {'rafter' if awn else 'pergola rafter'} × "
                f"{_stock(p['raf_len_in'] / 12.0)}'", n_r, 'pcs',
                f"{n_r} @ {p['oc']:.0f} in o.c., 12 in past the beam"
                + ('; over 14 ft: have the size checked' if p['D'] > 168 else '')))
    hz = {'2x6': 'LUS26', '2x8': 'LUS28', '2x10': 'LUS210'}[p['rsize']]
    out.append((f'Cover: Simpson {hz} rafter hanger', n_r, 'each', 'At the ledger'))
    out.append(('Cover: H2.5A rafter-to-beam tie', n_r, 'each', 'At the beam'))
    if awn:
        area = p['roof_area']
        out.append(('Cover: Ledger / wall flashing (10 ft)', int(ceil_qty(p['L'] / 120.0 - 1e-9)),
                    'pcs', 'Over the ledger, under the siding'))
        if p['purlins']:
            for s, c in sorted(_runs(L_ft).items()):
                out.append((f"Cover: 2x4 purlin × {s}'", c * len(p['purlins']), 'pcs',
                            f"{len(p['purlins'])} rows @ 24 in across the rafters"))
        if p['roofing'] == 'shingles' and p['pitch'] < 2.0:
            note += '; shingles need 2/12 or more, use metal or polycarbonate here'
        if p['roofing'] == 'metal':
            out.append(('Cover: Metal roof panel 29 ga (sqft)', round(area * W, 1), 'sqft', note))
            out.append(('Cover: Metal roof screws w/ washer (250 ct)', int(ceil_qty(area / 100.0)),
                        'pcs', ''))
        elif p['roofing'] == 'polycarbonate':
            sheets = int(ceil_qty(p['L'] / 24.0)) * int(ceil_qty(p['raf_len_in'] / 144.0))
            out.append(("Cover: Polycarbonate corrugated panel 26\" × 12'", sheets, 'pcs',
                        '24 in coverage per panel'))
            out.append(('Cover: Polycarbonate closure strip (pair)', int(ceil_qty(p['L'] / 24.0)),
                        'pair', 'Top and bottom of each panel run'))
            out.append(('Cover: Polycarbonate panel screws w/ washer (100 ct)',
                        int(ceil_qty(area / 50.0)), 'pcs', ''))
        else:
            out.append(('Cover: 1/2" CDX roof sheathing 4x8', int(ceil_qty(area * W / 32.0)),
                        'sheets', f'{area:.0f} sqft'))
            out.append(('Cover: Architectural shingles (squares)', round(area * 1.15 / 100.0, 2),
                        'squares', note))
            out.append(('Cover: Synthetic roof underlayment (400 sqft roll)',
                        int(ceil_qty(area * 1.1 / 400.0)), 'rolls', ''))
            out.append(('Cover: Roofing nails 1-3/4" (5 lb box)', 1, 'box', ''))
        edge = L_ft + 2.0 * p['raf_len_in'] / 12.0
        out.append(('Cover: Drip edge (10 ft section)', int(ceil_qty(edge * W / 10.0)), 'pcs', ''))
    else:
        for s, c in sorted(_runs(L_ft + 2.0).items()):
            out.append((f"Cover: 2x2 pergola shade slat × {s}'", c * len(p['slats']), 'pcs',
                        f"{len(p['slats'])} slats @ 12 in across the rafters"))
        out.append(('Cover: 2-1/2" exterior screws (slats)', len(p['slats']) * n_r * 2, 'each',
                    '2 per slat per rafter'))
    out.append(('Cover: 3" structural screws (1 lb)', 2, 'lb', ''))
    return out


# ── composite decking (owner t815u): lines that replace the wood board fasteners ───────────
COMP_STYLES = ('grooved', 'solid')
CLIPS_PER_BOX = 90          # hidden-fastener clips: a 90 ct box covers about 50 sqft
CLIP_BOX_SQFT = 50.0


def composite_lines(area_sqft: float, fascia_lf: float, screws_wood: int, style: str,
                    color: str, waste_pct: float = 10.0) -> list:
    """Composite board fasteners, fascia and fascia screws; screws_wood is the wood-deck
    screw count (2 per joist per board) the face screws replace for solid boards."""
    out = []
    col = color or 'color per maker'
    if style == 'grooved':
        out.append((f'Composite hidden-fastener clips, {col} (90 ct box)',
                    int(ceil_qty(area_sqft * (1 + waste_pct / 100.0) / CLIP_BOX_SQFT)), 'box',
                    f'{area_sqft:.0f} sqft; about 50 sqft per box at 16 in o.c.'))
        out.append(('Composite starter clips (bag of 20)', int(ceil_qty(fascia_lf / 40.0)) or 1, 'bag',
                    'First board at the ledger and at each picture-frame edge'))
        out.append((f'Color-matched composite face screws 2-1/2", {col} (350 ct)', 1, 'box',
                    'Picture-frame / end boards that clips cannot hold'))
    else:
        out.append((f'Color-matched composite deck screws 2-1/2", {col}',
                    int(ceil_qty(screws_wood / 50.0)) * 50, 'each',
                    '2 per joist per board, rounded to nearest 50'))
    if fascia_lf > 0:
        out.append((f"Composite fascia board 1/2\" × 11-1/4\" × 12', {col}",
                    int(ceil_qty(fascia_lf * (1 + waste_pct / 100.0) / 12.0)), 'pcs',
                    f'{fascia_lf:.0f} lf of rim fascia'))
        out.append((f'Color-matched fascia screws, {col} (100 ct)',
                    int(ceil_qty(fascia_lf * 12.0 / 16.0 * 2 / 100.0)), 'box',
                    '2 per joist / 16 in along the rim'))
    return out
