"""Exterior door access for the Quick 3D / finished view, the 2D plan and the takeoff.

Nothing is automatic (owner t801u): a door has no access until the user adds stairs,
a porch, a deck or an awning.  Everything the user adds is described by flat per-door
keys (``ACCESS_DEFAULTS``; only non-defaults are saved) and laid out by ``layout``, a
pure function, so the 2D symbols, the 3D build and the takeoff agree.  Dimensions follow
IRC R311.3 / R311.7 / R312 / R507.

Frame: ``t`` runs along the wall from the door centre, positive to the right of a person
standing outside facing the house (as the 3D view shows it, which is left in the plan); ``d`` runs outward from the wall centre line; ``z`` is
model height.  Stair flights use ``s`` (distance along the flight from the platform edge)
and a lateral value whose positive side is the right hand of a person walking up.
"""
from __future__ import annotations

import math

# ---- code dimensions (inches) ----------------------------------------------
RISER_MAX = 7.75            # R311.7.5.1
TREAD_RUN = 10.5            # R311.7.5.2 needs 10 min (nosing is extra)
TREAD_MIN = 10.0
TREAD_LIP = 1.0
STAIR_W = 43.0              # clear width, R311.7.1 needs 36 min
STAIR_W_MIN = 36.0
LAND_MIN_D = 36.0           # R311.3: landing 36 in deep in the travel direction
LAND_MIN_W = 48.0           # and at least as wide as the door
HAND_H = 36.0               # handrail 34-38 in above the nosing line
GUARD_H = 36.0              # R312.1.2
GUARD_TRIGGER = 30.0        # guard when the walking surface is > 30 in up
BAL_W = 1.5
BAL_CLEAR_MAX = 3.75        # < 4 in sphere
RAISED_MIN = 8.0            # threshold above grade that needs access
LANDING_DROP = 1.0          # landing top is this far under the threshold
DECK_DEFAULT = (144.0, 120.0)    # 12 ft along the wall x 10 ft out
PORCH_DEFAULT = (96.0, 72.0)
AWN_DEPTH_DEFAULT = 42.0
AWN_DEPTH_RANGE = (12.0, 96.0)
AWN_OVER_DEFAULT = 12.0
AWN_MOUNT_DEFAULT = {'lean_to': 8.0, 'gable': 7.0}
PITCH_DEFAULT = {'lean_to': 4.0, 'gable': 6.0}
ROOF_TH = 3.0
PORCH_ROOF_H = 83.0          # walking surface to the underside of the front beam
PT_DECK = '#a69a66'         # treated lumber look
PT_FRAME = '#8c7f55'
GAP_DARK = '#4a4330'      # shadow in the 1/8 in decking gaps
FASCIA = '#b4a778'       # the lighter 5/4x8 board wrapped round a deck's rim (site photos)
DECK_ALT = ('#a69a66', '#9c9060', '#ada26f')
CEDAR_ALT = ('#b9794e', '#ad6e46', '#c28258')
BOARD_W, BOARD_GAP = 5.5, 0.125
RAIL_WOOD = '#c2b27a'     # treated-wood guards and handrails (most site photos)
RAIL_CEDAR = '#b9794e'
RAIL_COMPOSITE = '#ece9e0'
RAIL_METAL = '#26272a'
RAIL_PAINT = '#f0ede6'
CAP_DARK = '#3d2b22'      # dark square post caps (site photo, covered porch)
LATTICE = '#cfc596'
LATTICE_BACK = '#2b271c'
CONC = '#b9b5ab'            # poured concrete
PRECAST = '#c9c4b8'
STEEL = '#3a3c40'
COMP_COLORS = {'gray': '#8d8a85', 'brown': '#6e5846', 'tan': '#b39b78', 'charcoal': '#4c4b4a',
               'redwood': '#8b4e3b', 'white': '#e8e6df'}
JOIST_DEPTH = {'2x6': 5.5, '2x8': 7.25, '2x10': 9.25, '2x12': 11.25}
# approximate maximum joist spans in feet at 12 / 16 / 24 in o.c. (AWC DCA 6, SYP #2, 40 psf); advisory only
JOIST_SPAN = {'2x6': (9.9, 9.0, 7.7), '2x8': (13.1, 11.9, 9.8), '2x10': (16.6, 14.6, 12.0),
              '2x12': (19.0, 17.0, 14.0)}

# grade (model z) per foundation kind, the floor top is z = 0
GRADE_Z = {'crawl': -30.0, 'poured': -32.0, 'piers': -36.0, 'grade': -0.6}
GRADE_SLAB = -6.15


def grade_for(kind):
    return GRADE_Z.get(kind, GRADE_SLAB)


def default_rise(kind, z_thr=0.0):
    """Top of a landing / deck (above grade) when the user gives no height."""
    return max(0.0, z_thr - LANDING_DROP - grade_for(kind))


KINDS = ('none', 'stairs', 'porch', 'deck')       # an old file's 'auto' reads as none
MATS = ('wood', 'cedar', 'composite', 'pvc', 'concrete', 'precast')
ROOFS = ('none', 'gable', 'lean_to')
DIRS = ('out', 'left', 'right', 'none')
SIDES = ('both', 'left', 'right', 'none')
BALS = ('wood', 'metal_sq', 'metal_round', 'cable', 'composite')
COMP_BAL_W = 1.25     # Barndo walk bug 10: composite square baluster, 1-1/4 in
RAIL_MATS = ('wood', 'composite', 'metal')
CAPS = ('pyramid', 'flat', 'none')
FOOTINGS = ('sonotube', 'pier', 'helical')
BOARDS = ('parallel', 'perp')
CEILINGS = ('none', 'beadboard')
SUPPORTS = ('knee', 'posts', 'brackets', 'none')
AWN_ROOFINGS = ('house', 'metal')
BEAMS = ('', '2x8x2', '2x10x2', '2x10x3', '2x12x2', '2x12x3')

# the saved per-door keys and their defaults (only non-defaults are written to a file)
ACCESS_DEFAULTS = {
    'access': 'none', 'access_mat': 'wood', 'access_color': '',
    'access_w': 0.0, 'access_d': 0.0, 'access_h': 0.0, 'access_off': 0.0, 'access_gap': 0.0,
    'access_roof': 'none', 'roof_pitch': 0.0, 'roof_post': 6, 'roof_ceiling': 'none', 'roof_h': 0.0,
    'stair_w': 0.0, 'stair_n': 0, 'stair_tread': 0.0, 'stair_dir': 'out', 'stair_open': 0,
    'stair_skirt': 0, 'stair_stringers': 0,
    'rail_side': 'both', 'rail_mat': 'wood', 'rail_bal': 'wood', 'rail_cap': 'pyramid',
    'lattice': 1, 'joist_size': '', 'joist_sp': 0.0, 'beam': '', 'footing': 'sonotube',
    'boards': 'parallel', 'picture': 0,
    'awning': 'none', 'awning_pitch': 0.0, 'awning_depth': 0.0, 'awning_over': AWN_OVER_DEFAULT,
    'awning_h': 0.0, 'awning_support': 'knee', 'awning_roofing': 'house',
}
DOOR_KEYS = tuple(ACCESS_DEFAULTS)


def _bal_for(raw, rail_mat, bal):
    """Barndo walk bug 10: a composite railing comes with composite balusters, so the
    stock '2x2 wood' default (or no pick) under a composite rail means composite."""
    if rail_mat == 'composite' and bal == 'wood':
        return 'composite'
    return bal


def normalize(raw):
    """Per-door settings from the saved door keys (all optional)."""
    raw = raw or {}

    def pick(key, allowed, default):
        v = str(raw.get(key) if raw.get(key) is not None else default).lower()
        v = v.replace('-', '_').replace(' ', '_')
        return v if v in allowed else default

    def num(key, lo, hi):
        """0 / missing means automatic (None)."""
        try:
            x = float(raw.get(key))
        except (TypeError, ValueError):
            return None
        return max(lo, min(hi, x)) if x > 0 else None

    def fnum(key, lo, hi, default):
        try:
            x = float(raw.get(key))
        except (TypeError, ValueError):
            return default
        return max(lo, min(hi, x))

    def flag(key, default):
        v = raw.get(key, default)
        try:
            return 1 if int(v) else 0
        except (TypeError, ValueError):
            return default

    try:
        post = 4 if int(float(raw.get('roof_post', 6))) == 4 else 6
    except (TypeError, ValueError):
        post = 6
    color = str(raw.get('access_color') or '').lower()
    beam = str(raw.get('beam') or '').lower()
    jsz = str(raw.get('joist_size') or '').lower()
    sp = num('joist_sp', 12.0, 24.0)
    return {
        'kind': pick('access', KINDS, 'none'),
        'mat': pick('access_mat', MATS, 'wood'),
        'color': color if color in COMP_COLORS else '',
        'roof': pick('access_roof', ROOFS, 'none'),
        'awning': pick('awning', ROOFS, 'none'),
        'pitch': num('awning_pitch', 1.0, 14.0),
        'depth': num('awning_depth', AWN_DEPTH_RANGE[0], AWN_DEPTH_RANGE[1]),
        'w': num('access_w', 24.0, 480.0),
        'd': num('access_d', 24.0, 240.0),
        'h': num('access_h', 1.0, 120.0),
        'off': fnum('access_off', -240.0, 240.0, 0.0),
        'gap': fnum('access_gap', 0.0, 12.0, 0.0),
        'roof_pitch': num('roof_pitch', 1.0, 14.0),
        'post': post,
        'ceiling': pick('roof_ceiling', CEILINGS, 'none'),
        'roof_h': num('roof_h', 72.0, 144.0),
        'sw': num('stair_w', 24.0, 96.0),
        'sn': int(num('stair_n', 1, 30) or 0) or None,
        'tread': num('stair_tread', 6.0, 16.0),
        'dir': pick('stair_dir', DIRS, 'out'),
        'open': flag('stair_open', 0),
        'skirt': flag('stair_skirt', 0),
        'stringers': int(num('stair_stringers', 2, 8) or 0) or None,
        'rail_side': pick('rail_side', SIDES, 'both'),
        'rail_mat': pick('rail_mat', RAIL_MATS, 'wood'),
        'bal': _bal_for(raw, pick('rail_mat', RAIL_MATS, 'wood'), pick('rail_bal', BALS, 'wood')),
        'cap': pick('rail_cap', CAPS, 'pyramid'),
        'lattice': flag('lattice', 1),
        'joist': jsz if jsz in JOIST_DEPTH else '',
        'sp': int(sp) if sp and int(sp) in (12, 16, 24) else (
            12 if sp and sp < 14 else (24 if sp and sp > 20 else (16 if sp else None))),
        'beam': beam if beam in BEAMS else '',
        'footing': pick('footing', FOOTINGS, 'sonotube'),
        'boards': pick('boards', BOARDS, 'parallel'),
        'picture': flag('picture', 0),
        'aw_over': fnum('awning_over', 0.0, 48.0, AWN_OVER_DEFAULT),
        'aw_h': num('awning_h', 2.0, 48.0),
        'aw_support': pick('awning_support', SUPPORTS, 'knee'),
        'aw_roofing': pick('awning_roofing', AWN_ROOFINGS, 'house'),
    }


def is_drawn(op_acc):
    """True when the door carries stairs, a porch, a deck, a porch roof or an awning."""
    cfg = normalize(op_acc)
    return bool(op_acc) and (cfg['kind'] != 'none' or cfg['awning'] != 'none'
                             or cfg['roof'] != 'none')


def stringer_count(cfg, sw):
    """Stair stringers: the user's count, else 16 in o.c. (12 in under composite / PVC treads)."""
    if cfg['stringers']:
        return max(2, int(cfg['stringers']))
    oc = 12.0 if cfg['mat'] in ('composite', 'pvc') else 16.0
    return max(2, int(math.ceil((sw - 3.0) / oc)) + 1)


def n_risers(rise):
    return max(1, int(math.ceil((rise - 1e-6) / RISER_MAX))) if rise > 0.5 else 0


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def layout(cfg, dw, half, thr_above, out_swing=False):
    """Every dimension of one door's access, in the door frame.  ``thr_above`` is
    the door threshold above grade; ``half`` is half the wall thickness."""
    kind, awn = cfg['kind'], cfg['awning']
    dw0 = half + 1.25
    L = {'kind': kind, 'dw': dw, 'dw0': dw0, 'thr_above': thr_above}
    gap = cfg['gap'] if kind != 'none' else 0.0
    d0 = dw0 + gap
    land_d = max(LAND_MIN_D, dw + 3.0) if out_swing else LAND_MIN_D
    sw = cfg['sw'] or STAIR_W
    run = cfg['tread'] or TREAD_RUN
    dirn = cfg['dir']
    if kind == 'none':
        dirn = 'none'
    elif dirn == 'none' and kind == 'stairs':
        dirn = 'out'
    if kind == 'stairs':
        W, D = cfg['w'] or max(LAND_MIN_W, dw + 12.0), cfg['d'] or land_d
    elif kind == 'porch':
        W, D = cfg['w'] or PORCH_DEFAULT[0], cfg['d'] or max(PORCH_DEFAULT[1], land_d)
    elif kind == 'deck':
        W, D = cfg['w'] or DECK_DEFAULT[0], cfg['d'] or max(DECK_DEFAULT[1], land_d)
    else:
        W = D = 0.0
    if kind != 'none':
        W = max(W, dw + 12.0)
        if dirn in ('left', 'right') and kind == 'stairs':
            D = max(D, sw + 3.0)
    h = cfg['h'] or max(0.0, thr_above - LANDING_DROP)
    L['h_high'] = h > thr_above - 0.5 and kind != 'none'
    h = _clamp(h, 0.0, max(thr_above - 0.5, 0.5))
    n = 0
    if kind != 'none' and dirn != 'none' and h > 0.5:
        n = cfg['sn'] or n_risers(h)
    lim = max(0.0, W / 2.0 - dw / 2.0 - 6.0)
    off = _clamp(cfg['off'], -lim, lim) if kind != 'none' else 0.0
    L['off_clamped'] = abs(off - cfg['off']) > 0.01 and kind != 'none'
    hw = W / 2.0
    tL, tR = off - hw, off + hw
    dF = d0 + D
    st_c = _clamp(0.0, tL + sw / 2.0 + 3.0, tR - sw / 2.0 - 3.0) if W > sw + 6.0 else off
    dc = dF - sw / 2.0 - 1.5
    run_len = (n - 1) * run if n > 1 else 0.0
    L.update(dict(gap=gap, d0=d0, W=W, D=D, dF=dF, h=h, n=n, run=run, sw=sw, dir=dirn,
                  tc=off, tL=tL, tR=tR, st_c=st_c, dc=dc, run_len=run_len))
    # footprint the landscaping must clear: platform, flight and 42 in beyond the bottom step
    t0 = tL - 6.0 if kind != 'none' else 0.0
    t1 = tR + 6.0 if kind != 'none' else 0.0
    d1 = dF if kind != 'none' else dw0
    if kind != 'none' and n:
        reach = run_len + 48.0 + 6.0
        if dirn == 'out':
            d1 = dF + reach
            t0, t1 = min(t0, st_c - sw / 2.0 - 6.0), max(t1, st_c + sw / 2.0 + 6.0)
        elif dirn == 'right':
            t1 = tR + reach
        else:
            t0 = tL - reach
    aw = None
    if awn != 'none':
        wa = dw + 2.0 * cfg['aw_over']
        depth = cfg['depth'] or AWN_DEPTH_DEFAULT
        aw = {'style': awn, 'w': wa, 'depth': depth, 't0': -wa / 2.0, 't1': wa / 2.0,
              'd0': dw0, 'd1': dw0 + depth,
              'pitch': cfg['pitch'] or PITCH_DEFAULT[awn],
              'mount': cfg['aw_h'] or AWN_MOUNT_DEFAULT[awn]}
        t0, t1 = min(t0, aw['t0']), max(t1, aw['t1'])
        d1 = max(d1, aw['d1'])
    L['aw'] = aw
    L['foot'] = (t0, t1, dw0, d1)
    return L


def shapes2d(L, roof=None):
    """2D plan symbols in (t, d): [(kind, args...)] kinds 'rect' (t0,t1,d0,d1,role),
    'line' (ta,da,tb,db,role), 'arrow' (ta,da,tb,db)."""
    S = []
    kind = L['kind']
    if kind != 'none':
        S.append(('rect', L['tL'], L['tR'], L['d0'], L['dF'], kind))
        n, run, sw, dirn = L['n'], L['run'], L['sw'], L['dir']
        if n:
            rl = max(L['run_len'], run)
            if dirn == 'out':
                c = L['st_c']
                S.append(('rect', c - sw / 2, c + sw / 2, L['dF'], L['dF'] + rl, 'flight'))
                for k in range(1, n):
                    S.append(('line', c - sw / 2, L['dF'] + k * run, c + sw / 2, L['dF'] + k * run, 'tread'))
                S.append(('arrow', c, L['dF'] + rl - 3.0, c, L['dF'] + 3.0))
            else:
                sg = 1.0 if dirn == 'right' else -1.0
                e = L['tR'] if dirn == 'right' else L['tL']
                dc = L['dc']
                S.append(('rect', min(e, e + sg * rl), max(e, e + sg * rl), dc - sw / 2, dc + sw / 2, 'flight'))
                for k in range(1, n):
                    S.append(('line', e + sg * k * run, dc - sw / 2, e + sg * k * run, dc + sw / 2, 'tread'))
                S.append(('arrow', e + sg * (rl - 3.0), dc, e + sg * 3.0, dc))
        if kind == 'porch' and roof and roof != 'none':
            S.append(('rect', L['tL'] - 6.0, L['tR'] + 6.0, L['d0'], L['dF'] + 8.0, 'roof'))
    aw = L.get('aw')
    if aw:
        S.append(('rect', aw['t0'], aw['t1'], aw['d0'], aw['d1'], 'awning'))
        if aw['style'] == 'gable':
            S.append(('line', 0.0, aw['d0'], 0.0, aw['d1'], 'ridge'))
    return S


def validate(cfg, L):
    """[(level, text)] IRC R311.7 / R311.3 / R312 / R507 checks, live in the panel.
    level is 'warn' (breaks a limit) or 'note' (applied for you)."""
    W = []
    kind = L['kind']
    if kind != 'none':
        n, h = L['n'], L['h']
        if n:
            riser = h / n
            if riser > RISER_MAX + 1e-6:
                W.append(('warn', f'Riser {riser:.2f} in is over the {RISER_MAX} in limit (R311.7.5.1); add risers.'))
            elif riser < 4.0:
                W.append(('note', f'Riser {riser:.2f} in is low; fewer risers would do.'))
            if L['run'] < TREAD_MIN - 1e-6:
                W.append(('warn', f"Tread {L['run']:.1f} in is under the 10 in minimum (R311.7.5.2)."))
            if L['sw'] < STAIR_W_MIN - 1e-6:
                W.append(('warn', f"Stair width {L['sw']:.0f} in is under 36 in (R311.7.1)."))
            if h > GUARD_TRIGGER:
                W.append(('note', 'Walking surface over 30 in: 36 in guards on both sides are added (R312.1).'))
            elif n >= 4:
                if cfg['rail_side'] == 'none':
                    W.append(('warn', '4 or more risers need a handrail (R311.7.8); choose a side.'))
        elif L['thr_above'] > 8.0 and L['dir'] == 'none' and h > 7.75:
            W.append(('warn', 'No stairs: the walking surface is more than 7.75 in up.'))
        if kind != 'none' and h > GUARD_TRIGGER and not n:
            W.append(('note', 'Guards are added round the edge (over 30 in up).'))
        if L['D'] < LAND_MIN_D - 1e-6:
            W.append(('warn', f"Landing {L['D']:.0f} in deep is under 36 in (R311.3)."))
        if L['W'] < L['dw'] + 12.0 - 1e-6 or (cfg['w'] and cfg['w'] < L['dw']):
            W.append(('warn', 'Landing is not wider than the door (R311.3).'))
        if L['h_high']:
            W.append(('note', 'Top surface was lowered to stay under the door threshold.'))
        if L['off_clamped']:
            W.append(('note', 'Offset moved so the door still opens onto the platform.'))
        if cfg['mat'] not in ('concrete', 'precast') and kind in ('deck', 'porch'):
            jsz = cfg['joist'] or ('2x10' if L['D'] > 96 else '2x8')
            sp = cfg['sp'] or 16
            span = (L['D'] - 6.0 if (cfg['beam'] or L['D'] > 96) else L['D']) / 12.0
            lim = JOIST_SPAN[jsz][(12, 16, 24).index(sp)]
            if span > lim:
                W.append(('warn', f'{jsz} joists @{sp} in span {span:.1f} ft, over about {lim:.1f} ft '
                          '(R507.6, check the span table).'))
            if h > 6.0:
                W.append(('note', 'Ledger bolted to the wall with flashing; footings below frost depth (R507).'))
        if cfg['bal'] == 'cable' and (h > GUARD_TRIGGER):
            W.append(('note', 'Cable rail: keep cable spacing under 4 in and tensioned (R312.1.3).'))
    aw = L.get('aw')
    if aw:
        if aw['depth'] < 24.0:
            W.append(('note', 'Awning is shallow; under 24 in gives little cover.'))
        if aw['t1'] - aw['t0'] < L['dw']:
            W.append(('warn', 'Awning is narrower than the door.'))
    return W


def _shade(hexcolor, f):
    c = hexcolor.lstrip('#')
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return '#%02x%02x%02x' % tuple(max(0, min(255, int(x * f))) for x in (r, g, b))


def palette(cfg):
    """Colours that follow the material, the deck colour and the rail choices."""
    mat = cfg['mat']
    if mat in ('composite', 'pvc'):
        base = COMP_COLORS[cfg['color'] or ('brown' if mat == 'composite' else 'gray')]
        deck = (base, _shade(base, 0.94), _shade(base, 1.06))
        fascia, tread = _shade(base, 0.85), base
    elif mat == 'cedar':
        deck, fascia, tread = CEDAR_ALT, '#a86a42', CEDAR_ALT[0]
    else:
        deck, fascia, tread = DECK_ALT, FASCIA, PT_DECK
    rm = cfg['rail_mat']
    if rm == 'metal':
        rail = RAIL_METAL
    elif rm == 'composite':
        rail = RAIL_COMPOSITE
    else:
        rail = RAIL_CEDAR if mat == 'cedar' else (RAIL_PAINT if mat in ('concrete', 'precast') else RAIL_WOOD)
    bal = rail if cfg['bal'] in ('wood', 'composite') else (STEEL if cfg['bal'] == 'cable' else RAIL_METAL)
    if cfg['bal'] == 'cable':
        bal = '#9a9ca0'
    return {'deck': deck, 'fascia': fascia, 'tread': tread, 'rail': rail, 'bal': bal}


PATIO_SLAB = 4.0            # a drawn Patio is a 4 in slab on grade


def _over_patio(pt, boxes, tol=6.0):
    return any(b[0] - tol <= pt[0] <= b[2] + tol and b[1] - tol <= pt[1] <= b[3] + tol
               for b in boxes or ())


def plan_door_access(v, walls, bb, grade_z, structure='stick', patio_boxes=None):
    """One plan per door the user gave access (stairs, porch, deck or awning).

    Tudor walk bug 5: a door that opens onto a drawn Patio more than 8 in above the
    slab gets a concrete landing and steps down to the slab, as part of that patio
    (patio_steps). Door access itself stays added, never automatic: a door with no
    patio outside it still gets nothing it was not given."""
    cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
    plans = []
    for wall in walls:
        if not wall.get('ext') or int(wall.get('story') or 1) != 1:
            continue
        ext = v._wall_ext_sign(wall, cx, cy)
        length, ux, uy, nx, ny = wall['seg']
        for op in wall.get('ops') or []:
            if op.get('kind') != 'door' or op.get('style') in ('overhead', 'open'):
                continue
            cfg = normalize(op.get('acc'))
            kind = cfg['kind']
            awning = cfg['awning']
            g_z = grade_z
            patio = False
            if kind == 'none' and awning == 'none':
                if not patio_boxes or op.get('no_walk') or is_drawn(op.get('acc')):
                    continue
                ext0 = v._wall_ext_sign(wall, cx, cy)
                s_m = (float(op['s0']) + float(op['s1'])) / 2.0
                bx, by = v._wall_xy(wall, s_m, 0.0)
                reach = float(wall.get('t') or 4.0) / 2.0 + 12.0
                out_pt = (bx + ext0 * nx * reach, by + ext0 * ny * reach)
                if not _over_patio(out_pt, patio_boxes):
                    continue
                g_z = grade_z + PATIO_SLAB
                if float(op['z0']) - g_z <= RAISED_MIN:
                    continue
                cfg = normalize({'access': 'stairs', 'access_mat': 'concrete'})
                kind = 'stairs'
                patio = True
            z_thr = float(op['z0'])
            dw = float(op['s1']) - float(op['s0'])
            s_c = (float(op['s0']) + float(op['s1'])) / 2.0
            half = float(wall.get('t') or 4.0) / 2.0
            L = layout(cfg, dw, half, z_thr - g_z, op.get('direction') == 'out')
            o = (ext * nx, ext * ny)
            plan = dict(L)
            plan.update({
                'wall': wall, 'ext': ext, 's_c': s_c, 'dw': dw, 'uid': op.get('uid'),
                'u': (-o[1], o[0]), 'o': o,       # +t is the right of a person outside facing the house, as the 3D view shows it
                'base': v._wall_xy(wall, s_c, 0.0),
                'kind': kind, 'cfg': cfg, 'awning': awning,
                'z_thr': z_thr, 'z_head': float(op['z1']), 'z_land': g_z + L['h'],
                'grade': g_z, 'rise': L['h'], 'raised': z_thr - g_z > RAISED_MIN,
                'door_h': float(op['z1']) - z_thr,
                'drawn': is_drawn(op.get('acc')),
                'patio_steps': patio,
            })
            if kind == 'porch' and cfg['roof'] != 'none':
                plan['awning'] = 'none'          # the porch roof already covers the door
                plan['aw'] = None
            plans.append(plan)
    return plans


def clear_landscaping(v, items, plans, clear=18.0, clear_out=36.0):
    """Slide shrubs and trees that stand in the way sideways past the steps
    (3D copy only: the dicts are the model's own copies)."""
    specs = v._specs()
    for p in plans:
        bx, by = p['base']
        ux, uy = p['u']
        ox, oy = p['o']
        t0, t1, d0, d1 = p['foot']
        for d in items:
            if d.get('type') != 'fixture':
                continue
            ftype = d.get('fixture_type', '')
            spec = specs.get(ftype)
            label = spec[0] if spec else ftype
            cat = spec[1] if spec else ''
            if v._fixture_kind(ftype, label, cat) not in ('tree', 'shrub'):
                continue
            w, h = float(d.get('w', 24)), float(d.get('h', 24))
            px, py = float(d.get('x', 0)), float(d.get('y', 0))
            rot = float(d.get('rotation', 0))
            pts = [v._xform(a, b, w, h, rot, px, py) for a, b in ((0, 0), (w, 0), (w, h), (0, h))]
            ts = [(x - bx) * ux + (y - by) * uy for x, y in pts]
            ds = [(x - bx) * ox + (y - by) * oy for x, y in pts]
            if max(ts) < t0 - clear or min(ts) > t1 + clear:
                continue
            if max(ds) < d0 - clear or min(ds) > d1 + clear_out:
                continue
            tc = (min(ts) + max(ts)) / 2.0
            if tc >= (t0 + t1) / 2.0:
                shift = t1 + clear_out - min(ts)
                sgn = 1.0
            else:
                shift = max(ts) - (t0 - clear_out)
                sgn = -1.0
            if shift > 0:
                d['x'] = px + ux * sgn * shift
                d['y'] = py + uy * sgn * shift
                d['_moved_for_access'] = True


class _B:
    """Local-coordinate builder for one door."""

    def __init__(self, v, faces, plan, roofing):
        self.v, self.faces, self.p = v, faces, plan
        self.roofing = roofing
        self.bx, self.by = plan['base']
        self.ux, self.uy = plan['u']
        self.ox, self.oy = plan['o']
        self.start = len(faces)
        self.pal = palette(plan['cfg'])

    def xy(self, t, d):
        return (self.bx + self.ux * t + self.ox * d, self.by + self.uy * t + self.oy * d)

    def rect(self, t0, t1, d0, d1):
        return [self.xy(t0, d0), self.xy(t1, d0), self.xy(t1, d1), self.xy(t0, d1)]

    def box(self, t0, t1, d0, d1, z0, z1, m, rgb=None):
        if z1 - z0 < 0.2 or t1 - t0 < 0.1 or d1 - d0 < 0.1:
            return
        n0 = len(self.faces)
        if m == 'rail' and rgb is None:
            rgb = self.pal['rail']
        if m in ('porch', 'foundation') and rgb is None:
            rgb = CONC
        self.v._prism(self.faces, self.rect(t0, t1, d0, d1), z0, z1, m, 1, rgb=rgb)
        return n0

    def post(self, t, d, size, z0, z1, m, rgb=None):
        h = size / 2.0
        self.box(t - h, t + h, d - h, d + h, z0, z1, m, rgb)

    def board(self, a, b, width, depth, zfloor, m, rgb=None):
        """Sloped member between two (t, d, z) points."""
        if m == 'rail' and rgb is None:
            rgb = self.pal['rail']
        pa = self.xy(a[0], a[1])
        pb = self.xy(b[0], b[1])
        n0 = len(self.faces)
        self.v._sloped_board(self.faces, (pa[0], pa[1], a[2]), (pb[0], pb[1], b[2]),
                             width, depth, zfloor, m)
        if rgb:
            for f in self.faces[n0:]:
                f['rgb'] = rgb

    def slab(self, top, th, detail, m_top='roof', m_edge='fascia', m_bot='soffit'):
        """A roof slab from four (t, d, z) corners; faces point outward."""
        v = self.v
        P = [(*self.xy(t, d), z) for t, d, z in top]
        Q = [(x, y, z - th) for x, y, z in P]
        cen = tuple(sum(p[i] for p in P + Q) / 8.0 for i in range(3))

        def out(face, m, **kw):
            fc = tuple(sum(p[i] for p in face) / len(face) for i in range(3))
            a, b, c = face[0], face[1], face[2]
            ux_, uy_, uz_ = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            vx_, vy_, vz_ = c[0] - a[0], c[1] - a[1], c[2] - a[2]
            n = (uy_ * vz_ - uz_ * vy_, uz_ * vx_ - ux_ * vz_, ux_ * vy_ - uy_ * vx_)
            if sum(n[i] * (fc[i] - cen[i]) for i in range(3)) < 0:
                face = list(reversed(face))
            v._add(self.faces, face, m, 1, **kw)

        out(P, m_top, detail=detail)
        out(Q, m_bot)
        for i in range(4):
            j = (i + 1) % 4
            out([P[i], P[j], Q[j], Q[i]], m_edge)

    def tag(self, part):
        self.v._mark_part(self.faces, self.start, part)
        uid = self.p.get('uid')
        if uid is not None:                    # Phase 2: 3D pick -> the door that owns this access
            for f in self.faces[self.start:]:
                f['uid'] = uid


def baluster_centers(a0, a1, bw=BAL_W):
    """Baluster centres between two posts' inner faces: every clear gap, the
    end gaps included, is at most BAL_CLEAR_MAX (< 4 in)."""
    span = a1 - a0
    m = max(1, int(math.ceil((span - BAL_CLEAR_MAX) / (bw + BAL_CLEAR_MAX))))
    gap = (span - m * bw) / (m + 1)
    return [a0 + gap * (i + 1) + bw * (i + 0.5) for i in range(m)]


def _bal_w(style):
    return {'wood': BAL_W, 'composite': COMP_BAL_W, 'metal_sq': 0.75, 'metal_round': 0.75}.get(style, 0.0)


def _bal_box(b, t, d, z0, z1):
    s = b.p['cfg']['bal']
    w = _bal_w(s) / 2.0
    if s == 'wood':
        b.box(t - 0.75, t + 0.75, d - 0.75, d + 0.75, z0, z1, 'rail', b.pal['bal'])
    else:
        b.box(t - w, t + w, d - w, d + w, z0, z1, 'rail', b.pal['bal'])


def _guard_run(b, axis, a0, a1, z):
    """36 in guard between two posts: cap, bottom rail, then balusters or cable."""
    if a1 - a0 < 3.0:
        return
    zt = z + GUARD_H
    style = b.p['cfg']['bal']
    rg = b.pal['rail']
    if axis[0] == 'd':
        t = axis[1]
        b.box(t - 2.75, t + 2.75, a0, a1, zt - 1.5, zt, 'rail', rg)
        b.box(t - 0.75, t + 0.75, a0, a1, z + 2.0, z + 3.5, 'rail', rg)
        if style == 'cable':
            zc = z + 5.5
            while zc < zt - 2.0:
                b.box(t - 0.125, t + 0.125, a0, a1, zc, zc + 0.25, 'rail', b.pal['bal'])
                zc += 3.0
    else:
        d = axis[1]
        b.box(a0, a1, d - 2.75, d + 2.75, zt - 1.5, zt, 'rail', rg)
        b.box(a0, a1, d - 0.75, d + 0.75, z + 2.0, z + 3.5, 'rail', rg)
        if style == 'cable':
            zc = z + 5.5
            while zc < zt - 2.0:
                b.box(a0, a1, d - 0.125, d + 0.125, zc, zc + 0.25, 'rail', b.pal['bal'])
                zc += 3.0
    if style == 'cable':
        return
    for c in baluster_centers(a0, a1, _bal_w(style)):
        if axis[0] == 'd':
            _bal_box(b, axis[1], c, z + 3.5, zt - 1.5)
        else:
            _bal_box(b, c, axis[1], z + 3.5, zt - 1.5)


def build_access(v, faces, plan, roofing='shingles'):
    """Faces for one door's access. Returns the platform and flight numbers."""
    b = _B(v, faces, plan, roofing)
    info = {'door': plan['kind'], 'risers': plan['n']}
    kind = plan['kind']
    if kind != 'none':
        info.update(_platform_and_stairs(b))
    b.tag('door_access')
    if plan['awning'] != 'none' or (kind == 'porch' and plan['cfg']['roof'] != 'none'):
        s2 = len(faces)
        b.start = s2
        info['roof'] = _roofs(b, info)
        b.tag('door_awning')
    return info


def _lattice(b, axis, a0, a1, fixed, z0, z1):
    """Diagonal (45 deg) lattice skirting like store-bought panels: 1.5 in wide x
    3/8 in slats crossing in two layers at about 3.5 in openings, inside a 1.5 in
    frame, over a dark back so the openings read as shade."""
    if a1 - a0 < 6.0 or z1 - z0 < 6.0:
        return

    def bx(s0, s1, f0, f1, za, zb, rgb):
        if axis == 't':
            b.box(s0, s1, f0, f1, za, zb, 'deck_frame', rgb)
        else:
            b.box(f0, f1, s0, s1, za, zb, 'deck_frame', rgb)

    def slat(sa, za, sb, zb, f):
        pa = (sa, f, za) if axis == 't' else (f, sa, za)
        pb = (sb, f, zb) if axis == 't' else (f, sb, zb)
        n0 = b.board(pa, pb, 0.4, 2.1, z0, 'deck_frame', LATTICE)
        return n0

    bx(a0, a1, fixed, fixed + 0.25, z0, z1, LATTICE_BACK)
    fw = 1.5
    ia0, ia1, iz0, iz1 = a0 + fw, a1 - fw, z0 + fw, z1 - fw
    pitch = 5.0                                  # horizontal pitch of a 45 deg slat = 3.5 in clear x sqrt(2)
    h = iz1 - iz0
    for sign, f in ((1, fixed + 0.5), (-1, fixed + 0.9)):
        c = ia0 - h if sign > 0 else ia0
        while c <= ia1 + (h if sign < 0 else 0.0):
            # line: s = c + sign * (z - iz0), clipped to the inner rectangle
            zs = [iz0, iz1, iz0 + (ia0 - c) * sign, iz0 + (ia1 - c) * sign]
            zl = max(iz0, min(iz0 + (ia0 - c) * sign, iz0 + (ia1 - c) * sign))
            zh = min(iz1, max(iz0 + (ia0 - c) * sign, iz0 + (ia1 - c) * sign))
            if zh - zl > 1.0:
                slat(c + sign * (zl - iz0), zl, c + sign * (zh - iz0), zh, f)
            c += pitch
    bx(a0, a0 + fw, fixed + 0.25, fixed + 1.4, z0, z1, LATTICE)
    bx(a1 - fw, a1, fixed + 0.25, fixed + 1.4, z0, z1, LATTICE)
    bx(a0, a1, fixed + 0.25, fixed + 1.4, z0, z0 + fw, LATTICE)
    bx(a0, a1, fixed + 0.25, fixed + 1.4, z1 - fw, z1, LATTICE)


def _split(a0, a1, op):
    """[(lo, hi)] pieces of a run with the stair opening ``op`` = (o0, o1) cut out."""
    if not op:
        return [(a0, a1)]
    o0, o1 = max(op[0], a0), min(op[1], a1)
    if o1 <= o0:
        return [(a0, a1)]
    return [s for s in ((a0, o0), (o1, a1)) if s[1] - s[0] > 0.2]


def _stack(lo, hi):
    """Start positions of boards across [lo, hi] with 1/8 in gaps."""
    nb = max(1, int((hi - lo + BOARD_GAP) / (BOARD_W + BOARD_GAP)))
    pitch = (hi - lo - BOARD_W) / (nb - 1) if nb > 1 else 0.0
    return [lo + i * pitch for i in range(nb)]


def _decking(b, cfg, t0, t1, da_, db, zL):
    pal = b.pal['deck']
    b.box(t0, t1, da_, db, zL - 1.5, zL - 0.75, 'deck_frame', GAP_DARK)
    z0, z1 = zL - 0.75, zL
    k = 0
    if cfg['picture'] and (t1 - t0) > 24 and (db - da_) > 24:
        bw = BOARD_W
        g = BOARD_GAP
        b.box(t0, t1, da_, da_ + bw, z0, z1, 'deck', pal[1])
        b.box(t0, t1, db - bw, db, z0, z1, 'deck', pal[1])
        b.box(t0, t0 + bw, da_ + bw + g, db - bw - g, z0, z1, 'deck', pal[2])
        b.box(t1 - bw, t1, da_ + bw + g, db - bw - g, z0, z1, 'deck', pal[2])
        t0, t1, da_, db = t0 + bw + g, t1 - bw - g, da_ + bw + g, db - bw - g
    if cfg['boards'] == 'perp':
        for t in _stack(t0, t1):
            b.box(t, min(t + BOARD_W, t1), da_, db, z0, z1, 'deck', pal[k % 3])
            k += 1
    else:
        for d in _stack(da_, db):
            b.box(t0, t1, d, min(d + BOARD_W, db), z0, z1, 'deck', pal[k % 3])
            k += 1


def _platform_and_stairs(b):
    p = b.p
    cfg = p['cfg']
    pal = b.pal
    conc = cfg['mat'] in ('concrete', 'precast')
    gz, zL = p['grade'], p['z_land']
    W, D, d0, dF = p['W'], p['D'], p['d0'], p['dF']
    tL, tR = p['tL'], p['tR']
    n = p['n']
    rise = zL - gz
    riser = rise / n if n else 0.0
    guard = rise > GUARD_TRIGGER
    hand = n >= 4 or guard
    run, lip, sw = p['run'], TREAD_LIP, p['sw']
    sdir = p['dir'] if n else 'none'
    sx = sw / 2.0 + 0.75                       # stair side rail line (lateral)
    st_c, dc = p['st_c'], p['dc']
    jsz = cfg['joist'] or ('2x10' if D > 96 else '2x8')
    sp = float(cfg['sp'] or 16)
    beam = cfg['beam'] or ('2x10x2' if D > 96 else '')
    info = {'riser': riser, 'run': run, 'stair_w': sw, 'landing_w': W,
            'landing_d': D, 'landing_top': zL, 'guard': guard,
            'handrail': hand, 'concrete': conc, 'walk_above_grade': rise,
            'joist': jsz, 'joist_sp': sp, 'beam': beam}
    cp = PRECAST if cfg['mat'] == 'precast' else CONC

    # ---- flight geometry helpers (lateral t2: + is the right hand of a person going up) -----
    def pt2(t2, s):
        if sdir == 'right':
            return (tR + s, dc - t2)
        if sdir == 'left':
            return (tL - s, dc + t2)
        return (st_c + t2, dF + s)

    def rect2(t2a, t2b, sa, sb):
        if sdir == 'right':
            return (tR + sa, tR + sb, dc - t2b, dc - t2a)
        if sdir == 'left':
            return (tL - sb, tL - sa, dc + t2a, dc + t2b)
        return (st_c + t2a, st_c + t2b, dF + sa, dF + sb)

    def ops():
        """Stair openings in the platform edges: (front, left, right)."""
        if not n:
            return None, None, None
        if sdir == 'out':
            return (st_c - sx, st_c + sx), None, None
        if sdir == 'right':
            return None, None, (dc - sx, dc + sx)
        return None, (dc - sx, dc + sx), None
    op_f, op_l, op_r = ops()

    # ---- platform ----------------------------------------------------------
    if not conc:
        jd = JOIST_DEPTH[jsz]
        zt_fr = zL - 1.5
        zb_fr = max(zt_fr - jd, gz + 0.25)
        d_end = dF + 0.75
        _decking(b, cfg, tL, tR, d0, d_end, zL)
        dl = p['dw0']                                       # ledger sits on the wall
        b.box(tL, tR, dl, dl + 1.5, zb_fr, zt_fr, 'deck_frame', PT_FRAME)            # ledger
        b.box(tL, tR, dF - 1.5, dF, zb_fr, zt_fr, 'deck_frame', PT_FRAME)           # rim
        b.box(tL, tL + 1.5, dl, dF, zb_fr, zt_fr, 'deck_frame', PT_FRAME)
        b.box(tR - 1.5, tR, dl, dF, zb_fr, zt_fr, 'deck_frame', PT_FRAME)
        nj = int(math.ceil(W / sp)) - 1
        for i in range(1, nj + 1):
            t = tL + W * i / (nj + 1)
            b.box(t - 0.75, t + 0.75, dl + 1.5, dF - 1.5, zb_fr, zt_fr, 'deck_frame', PT_FRAME)
        info['joist_count'] = nj + 2
        # rim fascia: a board wrapped round the outside of the rim, open at the stair
        zf0 = zb_fr - 0.5
        fc = pal['fascia']
        for lo, hi in _split(d0, d_end + 0.75, op_l):
            b.box(tL - 0.75, tL, lo, hi, zf0, zL, 'deck_frame', fc)
        for lo, hi in _split(d0, d_end + 0.75, op_r):
            b.box(tR, tR + 0.75, lo, hi, zf0, zL, 'deck_frame', fc)
        for lo, hi in _split(tL - 0.75, tR + 0.75, op_f):
            b.box(lo, hi, d_end, d_end + 0.75, zf0, zL, 'deck_frame', fc)
        if cfg['lattice'] and zL - gz > 12.0:            # lattice skirting under a raised deck, open at the stairs
            zb = gz + 0.5
            zt_ = zb_fr - 0.5
            for lo, hi in _split(d0 + 3.0, dF - 5.0, op_l):
                _lattice(b, 'd', lo, hi, tL + 6.0, zb, zt_)
            for lo, hi in _split(d0 + 3.0, dF - 5.0, op_r):
                _lattice(b, 'd', lo, hi, tR - 7.0, zb, zt_)
            for lo, hi in _split(tL + 6.0, tR - 6.0, op_f):
                _lattice(b, 't', lo, hi, dF - 4.0, zb, zt_)
        # beam (under the joists) and posts: corners, then at most 96 in apart on the front
        bm = 0.0
        if beam:
            bd = JOIST_DEPTH['2x' + beam.split('x')[1]]
            plies = int(beam.split('x')[2])
            bm = bd
            b.box(tL, tR, dF - 2.75 - 0.75 * plies, dF - 2.75 + 0.75 * plies, zb_fr - bd, zb_fr,
                  'deck_frame', PT_FRAME)
            info['beam_depth'] = bd
        z_post_top = zb_fr - bm
        fronts = max(2, int(math.ceil(W / 96.0)) + 1)
        pts = [(tL + 2.75 + (W - 5.5) * i / (fronts - 1), dF - 2.75) for i in range(fronts)]
        if D > 96.0:
            dm = (d0 + dF) / 2.0
            pts += [(tL + 2.75, dm), (tR - 2.75, dm)]
        for t, d in pts:
            _post_footing(b, cfg['footing'], t, d, gz, z_post_top)
        info['post_count'] = len(pts)
    else:
        b.box(tL, tR, d0, dF, gz, zL, 'porch', cp)
    # ---- flight ------------------------------------------------------------
    line = lambda s: zL - s * riser / run
    if n:
        z = lambda i: zL - i * riser
        for i in range(1, n + 1):
            s_i = (i - 1) * run
            if not conc:
                if i < n:
                    t0_, t1_, d0_, d1_ = rect2(-sw / 2, sw / 2, s_i, s_i + run + lip)
                    b.box(t0_, t1_, d0_, d1_, z(i) - 1.5, z(i), 'deck', pal['tread'])
                if not cfg['open']:
                    t0_, t1_, d0_, d1_ = rect2(-sw / 2, sw / 2, s_i, s_i + 0.75)
                    b.box(t0_, t1_, d0_, d1_, z(i) + (0 if i < n else 0.75), z(i - 1) - 1.5,
                          'deck_frame', pal['tread'] if cfg['mat'] != 'wood' else PT_FRAME)
            elif i < n:
                t0_, t1_, d0_, d1_ = rect2(-sw / 2 - 1.0, sw / 2 + 1.0, s_i, s_i + run)
                b.box(t0_, t1_, d0_, d1_, gz, z(i), 'porch', cp)
        if not conc:
            s_end = max(run, (rise - riser - 2.5) * run / riser)
            ns = stringer_count(cfg, sw)
            info['stringers'] = ns
            for k in range(ns):
                t2 = -sx + 2.0 * sx * k / (ns - 1)
                pa, pb = pt2(t2, -2.0), pt2(t2, s_end)
                b.board((pa[0], pa[1], line(-2.0) - riser - 1.5), (pb[0], pb[1], gz + 1.0),
                        1.5, 9.25, gz + 0.15, 'deck_frame', PT_FRAME)
            if cfg['skirt']:
                for sg in (-1, 1):
                    pa, pb = pt2(sg * (sx + 2.25), -2.0), pt2(sg * (sx + 2.25), s_end)
                    b.board((pa[0], pa[1], line(-2.0) - riser + 1.0), (pb[0], pb[1], gz + 2.0),
                            1.5, 11.25, gz + 0.15, 'deck', pal['fascia'])
        s_last = (n - 1) * run
        if not p.get('patio_steps'):          # Tudor walk bug 5: the patio slab is the pad
            t0_, t1_, d0_, d1_ = rect2(-sw / 2 - 6, sw / 2 + 6, s_last, s_last + 48.0)
            b.box(t0_, t1_, d0_, d1_, gz, gz + 0.5, 'porch')
        info['stair_run'] = s_last
    # ---- guards and handrails -----------------------------------------------
    roofed = p['kind'] == 'porch' and cfg['roof'] != 'none'
    zt = zL
    zf = zt - (8.0 if not conc else 0.0)
    placed = []
    cap = cfg['cap']

    def gpost(t, d, z_base=None, z_top=None):
        if any(abs(t - a) < 3.0 and abs(d - c) < 3.0 for a, c in placed):
            return
        placed.append((t, d))
        top = zt + GUARD_H if z_top is None else z_top
        b.post(t, d, 3.5, zf if z_base is None else z_base, top, 'rail')
        _cap(b, cap, t, d, top, d0)

    sides = (-1, 1) if guard else {'both': (-1, 1), 'left': (-1,), 'right': (1,), 'none': ()}[cfg['rail_side']]
    if roofed:
        for t in (tL + 2.75, tR - 2.75):
            placed.append((t, dF - 2.75))
    if guard:
        for t in (tL + 1.75, tR - 1.75):
            gpost(t, d0 + 1.75)
            gpost(t, dF - 1.75)
        for lo, hi in _split(d0 + 3.5, dF - 3.5, op_l):
            _guard_run(b, ('d', tL + 1.75), lo + (1.75 if lo > d0 + 4 else 0), hi - (1.75 if hi < dF - 4 else 0), zt)
        for lo, hi in _split(d0 + 3.5, dF - 3.5, op_r):
            _guard_run(b, ('d', tR - 1.75), lo + (1.75 if lo > d0 + 4 else 0), hi - (1.75 if hi < dF - 4 else 0), zt)
        for lo, hi in _split(tL + 3.5, tR - 3.5, op_f):
            _guard_run(b, ('t', dF - 1.75), lo + (1.75 if lo > tL + 4 else 0), hi - (1.75 if hi < tR - 4 else 0), zt)
        if n:
            for sgn in (-1, 1):
                a, c = pt2(sgn * sx, -1.75)
                gpost(a, c)
    elif hand and n:
        for sgn in sides:
            a, c = pt2(sgn * sx, -1.75)
            gpost(a, c)
    if n and hand and sides:
        run_len = (n - 1) * run + run / 2.0
        e = run_len
        style = cfg['bal']
        for sgn in sides:
            pa, pb = pt2(sgn * sx, 0.0), pt2(sgn * sx, e)
            b.board((pa[0], pa[1], zL + HAND_H), (pb[0], pb[1], line(e) + HAND_H), 2.0, 2.0, gz, 'rail')
            b.post(pb[0], pb[1], 3.5, gz, line(e) + HAND_H + 1.0, 'rail')
            _cap(b, cap, pb[0], pb[1], line(e) + HAND_H + 1.0, d0)
            if guard:
                if style == 'cable':
                    zc = 5.5
                    while zc < HAND_H - 3.0:
                        b.board((pa[0], pa[1], zL + zc), (pb[0], pb[1], line(e) + zc), 0.25, 0.25, gz,
                                'rail', pal['bal'])
                        zc += 3.0
                else:
                    for s in baluster_centers(0.0, e - 1.75, _bal_w(style)):
                        a, c = pt2(sgn * sx, s)
                        _bal_box(b, a, c, line(s) - (1.5 if not conc else 0.0), line(s) + HAND_H - 1.0)
        info['handrail_h'] = HAND_H
        info['rail_sides'] = len(sides)
    return info


def _cap(b, style, t, d, ztop, d_wall):
    """Post cap: dark pyramid, flat or none."""
    if style == 'none':
        return
    dc = d + 0.75 if d - 1.75 < d_wall + 0.5 else d             # keep off the wall side
    if style == 'flat':
        b.post(t, dc, 5.0, ztop, ztop + 0.75, 'rail', b.pal['rail'])
        return
    b.post(t, dc, 5.0, ztop, ztop + 0.75, 'rail', CAP_DARK)
    b.post(t, dc, 3.0, ztop + 0.75, ztop + 1.5, 'rail', CAP_DARK)


def _post_footing(b, kind, t, d, gz, z_top):
    """A structural 6x6 post on its footing: sonotube pad, concrete pier block or helical pile."""
    if kind == 'pier':
        b.box(t - 6, t + 6, d - 6, d + 6, gz, gz + 8.0, 'foundation')
        b.post(t, d, 5.5, gz + 8.0, z_top, 'deck_frame', PT_FRAME)
    elif kind == 'helical':
        b.post(t, d, 2.5, gz - 0.0, gz + 6.0, 'deck_frame', STEEL)
        b.box(t - 3.5, t + 3.5, d - 3.5, d + 3.5, gz + 6.0, gz + 6.6, 'deck_frame', STEEL)
        b.post(t, d, 5.5, gz + 6.6, z_top, 'deck_frame', PT_FRAME)
    else:
        b.post(t, d, 5.5, gz, z_top, 'deck_frame', PT_FRAME)
        b.box(t - 7, t + 7, d - 7, d + 7, gz, gz + 4.0, 'foundation')


EAVE_FASCIA = 9.0        # an eave's fascia and gutter hang this far under the soffit
SOFFIT_GAP = 1.0


def eave_over(b):
    """(soffit z, fascia-plane d) of a main-roof eave that overhangs this door's
    access, else None.  Read from the soffit faces already in the model."""
    p = b.p
    f0, f1 = p['foot'][0], p['foot'][1]
    best = None
    for f in b.faces:
        if f.get('m') != 'soffit':
            continue
        ts, ds, zs = [], [], []
        for x, y, z in f['v']:
            ts.append((x - b.bx) * b.ux + (y - b.by) * b.uy)
            ds.append((x - b.bx) * b.ox + (y - b.by) * b.oy)
            zs.append(z)
        if max(zs) - min(zs) > 0.5 or min(zs) < p['z_head'] + 6.0:
            continue
        if max(ts) < f0 or min(ts) > f1:
            continue
        if min(ds) > p['dw0'] + 3.0 or max(ds) < p['dw0'] + 3.0:
            continue
        cand = (min(zs), max(ds))
        if best is None or cand[0] < best[0]:
            best = cand
    return best


def _fit(pitch, ok):
    """The steepest pitch at or under ``pitch`` for which ``ok(p)`` holds."""
    q = pitch
    while q > 0.0 and not ok(q):
        q -= 0.25
    return max(q, 0.0)


def _roofs(b, info):
    """Porch roof (on posts) or the door awning; returns the numbers. A roof under
    a main-roof eave is capped so it never touches the soffit, fascia or gutter."""
    p = b.p
    cfg = p['cfg']
    z_head = p['z_head']
    dw0 = p['dw0']
    eave = eave_over(b)
    out = {'eave': eave}
    if eave:
        ze, df = eave
        cap_near, cap_far = ze - SOFFIT_GAP, ze - EAVE_FASCIA
        d_far = df - 1.0                              # fascia / gutter plane
    if p['kind'] == 'porch' and cfg['roof'] != 'none':
        detail = 'metal' if str(b.roofing) == 'metal' else 'shingles'
        style = cfg['roof']
        pitch = cfg['roof_pitch'] or cfg['pitch'] or PITCH_DEFAULT[style]
        tL, tR, dF = p['tL'], p['tR'], p['dF']
        t0, t1 = tL - 6.0, tR + 6.0
        hw = (t1 - t0) / 2.0
        d_f = dF + 8.0
        z_front = p['z_land'] + (cfg['roof_h'] or PORCH_ROOF_H)   # underside at the front beam
        zb = z_front - 7.25
        top_f = z_front + ROOF_TH
        if eave:
            if style == 'lean_to':
                pitch = _fit(pitch, lambda q: top_f + (d_f - dw0) * q / 12.0 <= cap_near
                             and top_f + (d_f - d_far) * q / 12.0 <= cap_far)
            else:
                pitch = _fit(pitch, lambda q: top_f + hw * q / 12.0 <= cap_far)
        ps = 5.5 if cfg['post'] == 6 else 3.5
        for t in (tL + 2.75, tR - 2.75):
            b.post(t, dF - 2.75, ps, p['z_land'], zb, 'deck_frame', PT_FRAME)
        b.box(tL, tR, dF - 4.5, dF - 1.0, zb, z_front, 'deck_frame', PT_FRAME)
        if style == 'gable':
            for t in (tL + 2.75, tR - 2.75):
                b.box(t - 1.75, t + 1.75, dw0, dF - 4.5, zb, z_front, 'deck_frame', PT_FRAME)
        out.update(_roof_planes(b, style, pitch, t0, t1, dw0, d_f, top_f, detail))
        if cfg['ceiling'] == 'beadboard':
            b.v._add(b.faces, [(*b.xy(t0, dw0), zb), (*b.xy(t0, d_f), zb),
                               (*b.xy(t1, d_f), zb), (*b.xy(t1, dw0), zb)], 'soffit', 1)
            for f in b.faces[-1:]:
                f['rgb'] = '#d8d2c0'
                f['detail'] = 'beadboard'
        out['roof_underside_front'] = z_front
    else:
        detail = 'metal' if (cfg['aw_roofing'] == 'metal' or str(b.roofing) == 'metal') else 'shingles'
        aw = p['aw']
        style = p['awning']
        pitch = aw['pitch']
        wa = aw['w']
        depth = aw['depth']
        d0 = dw0
        d_f = d0 + depth
        if style == 'lean_to':
            z_wall = z_head + aw['mount']
            if eave:
                z_wall = min(z_wall, cap_near, cap_far + (d_far - d0) * pitch / 12.0)
                z_wall = max(z_wall, z_head + min(aw['mount'], 7.5))
                if z_wall - (d_far - d0) * pitch / 12.0 > cap_far + 0.01:
                    d_f = max(d0 + 12.0, min(d_f, d_far - 1.0))      # stop short of the fascia
            depth = d_f - d0
            out.update(_roof_planes(b, style, pitch, -wa / 2, wa / 2, d0, d_f, z_wall, detail,
                                    z_is_wall_top=True))
            z_fr = z_wall - depth * pitch / 12.0
        else:
            z_e = z_head + aw['mount']
            if eave:
                d_f = max(d0 + 12.0, min(d_f, d_far - 1.5))         # a hood under the soffit
                pitch = min(pitch, max(0.0, (cap_near - z_e) / (wa / 2.0) * 12.0))
                depth = d_f - d0
            out.update(_roof_planes(b, style, pitch, -wa / 2, wa / 2, d0, d_f, z_e, detail))
            z_fr = z_e
        out['awning_w'] = wa
        out['awning_d'] = depth
        sup = cfg['aw_support']
        z_u = z_fr - ROOF_TH
        if sup == 'knee':               # wall to the underside of the front edge, both sides
            for t in (-wa / 2 + 3.0, wa / 2 - 3.0):
                zs0 = (out['z_wall_top'] - ROOF_TH - 22.0) if style == 'lean_to' else z_head - 14.0
                b.board((t, d0, zs0), (t, d_f - 4.0, z_u - 2.0), 1.5, 3.5, z_head - 40.0, 'rail')
        elif sup == 'brackets':         # slim steel brackets, wall to two thirds of the depth
            for t in (-wa / 2 + 4.0, wa / 2 - 4.0):
                zs0 = (out['z_wall_top'] - ROOF_TH - 14.0) if style == 'lean_to' else z_head - 6.0
                dm = d0 + depth * 0.66
                zm = z_u - (dm - d0) * (pitch / 12.0 if style == 'lean_to' else 0.0) - 1.0
                b.board((t, d0, zs0), (t, dm, zm), 0.75, 2.0, z_head - 40.0, 'rail', STEEL)
        elif sup == 'posts':            # two posts at the front corners
            platform = p['kind'] != 'none'
            for t in (-wa / 2 + 2.5, wa / 2 - 2.5):
                on = platform and p['tL'] <= t <= p['tR'] and p['d0'] <= d_f - 2.0 <= p['dF']
                zbase = p['z_land'] if on else p['grade']
                b.post(t, d_f - 2.5, 3.5, zbase, z_u - 0.5, 'deck_frame', PT_FRAME)
    out['style'] = style
    out['pitch'] = pitch
    out['depth'] = d_f - (dw0 if not (p['kind'] == 'porch' and cfg['roof'] != 'none') else dw0)
    return out


def _roof_planes(b, style, pitch, t0, t1, d_w, d_f, z_ref, detail, ceiling=False,
                 z_is_wall_top=False):
    """Roof surfaces. Lean-to: ``z_ref`` is the high edge at the wall when
    ``z_is_wall_top`` else the front top. Gable: eaves top at ``z_ref``."""
    depth = d_f - d_w
    out = {}
    if style == 'lean_to':
        rise = depth * pitch / 12.0
        z_wall = z_ref if z_is_wall_top else z_ref + rise
        z_front = z_wall - rise
        b.slab([(t0, d_w, z_wall), (t1, d_w, z_wall), (t1, d_f, z_front), (t0, d_f, z_front)],
               ROOF_TH, detail)
        out.update(z_wall_top=z_wall, z_front_top=z_front)
    else:
        hw = (t1 - t0) / 2.0
        tm = (t0 + t1) / 2.0
        z_r = z_ref + hw * pitch / 12.0
        b.slab([(t0, d_w, z_ref), (tm, d_w, z_r), (tm, d_f, z_r), (t0, d_f, z_ref)],
               ROOF_TH, detail)
        b.slab([(tm, d_w, z_r), (t1, d_w, z_ref), (t1, d_f, z_ref), (tm, d_f, z_r)],
               ROOF_TH, detail)
        zb = z_ref - ROOF_TH
        b.v._add(b.faces, [(*b.xy(t0, d_f - 0.2), zb), (*b.xy(t1, d_f - 0.2), zb),
                           (*b.xy(tm, d_f - 0.2), z_r - ROOF_TH)], 'fascia', 1)
        b.v._add(b.faces, [(*b.xy(tm, d_f - 0.2), z_r - ROOF_TH), (*b.xy(t1, d_f - 0.2), zb),
                           (*b.xy(t0, d_f - 0.2), zb)], 'fascia', 1)
        out.update(z_ridge_top=z_r, z_eave_top=z_ref)
    return out


def quantities(plan):
    """What a takeoff lists for this door's access (headline numbers)."""
    n = plan['n']
    kind = plan['kind']
    q = {}
    if kind == 'none':
        return q
    cfg = plan['cfg']
    W, D = plan['W'], plan['D']
    sw, run = plan['sw'], plan['run']
    sp = float(cfg['sp'] or 16)
    q['stringers_2x12'] = stringer_count(cfg, sw) if n else 0
    q['treads'] = 2 * (n - 1) if n > 1 else 0          # two 2x6 per tread
    q['risers'] = n
    q['joists'] = int(math.ceil(W / sp)) - 1
    q['decking_sf'] = round(W * D / 144.0, 1)
    q['posts_6x6'] = max(2, int(math.ceil(W / 96.0)) + 1) + (2 if D > 96.0 else 0)
    guard = plan['rise'] > GUARD_TRIGGER
    sides = 2 if guard else {'both': 2, 'left': 1, 'right': 1, 'none': 0}[cfg['rail_side']]
    lf = 0.0
    flight = (n * run) / 12.0 if n else 0.0
    if guard:
        edges = 2.0 * D + W                       # three open edges
        if n:
            edges -= sw if plan['dir'] == 'out' else 0.0
            edges -= (sw + 3.0) if plan['dir'] in ('left', 'right') else 0.0
        lf = max(edges, 0.0) / 12.0 + sides * flight
    elif n >= 4:
        lf = sides * flight
    q['railing_lf'] = round(lf, 1)
    if cfg['mat'] in ('concrete', 'precast'):
        q = {'concrete_cy': round((W * D * plan['rise'] / 46656.0)
                                  + sum(sw * run * (plan['rise'] - i * (plan['rise'] / max(n, 1)))
                                        for i in range(1, n)) / 46656.0, 2),
             'railing_lf': q['railing_lf']}
    return q
