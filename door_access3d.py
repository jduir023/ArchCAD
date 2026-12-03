"""Exterior door access for the Quick 3D / finished view (t798u, t799u).

Never saved in the plan, never in a takeoff: the estimator is not touched. An
outside ground-floor door whose threshold is more than 8 in above grade gets
stairs with a landing by default; each door can instead (or also) carry a
porch (open, gable or lean-to roof), a deck with stairs, and an awning (gable
or lean-to). Dimensions follow IRC R311.3 / R311.7 / R312.

Everything is built from the host wall: ``t`` runs along the wall from the door
centre, ``d`` runs outward from the wall centre line, ``z`` is model height.
"""
from __future__ import annotations

import math

# ---- code dimensions (inches) ----------------------------------------------
RISER_MAX = 7.75            # R311.7.5.1
TREAD_RUN = 10.5            # R311.7.5.2 needs 10 min (nosing is extra)
TREAD_LIP = 1.0
STAIR_W = 43.0              # clear width, R311.7.1 needs 36 min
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
AWN_DEPTH_RANGE = (24.0, 72.0)
PITCH_DEFAULT = {'lean_to': 4.0, 'gable': 6.0}
ROOF_TH = 3.0
PT_DECK = '#a69a66'         # treated lumber look
PT_FRAME = '#8c7f55'
GAP_DARK = '#4a4330'      # shadow in the 1/8 in decking gaps
FASCIA = '#b4a778'       # the lighter 5/4x8 board wrapped round a deck's rim (site photos)
DECK_ALT = ('#a69a66', '#9c9060', '#ada26f')
BOARD_W, BOARD_GAP = 5.5, 0.125
RAIL_WOOD = '#c2b27a'     # treated-wood guards and handrails (most site photos)
CAP_DARK = '#3d2b22'      # dark square post caps (site photo, covered porch)
LATTICE = '#cfc596'
LATTICE_BACK = '#2b271c'
CONC = '#b9b5ab'            # poured concrete

KINDS = ('auto', 'none', 'stairs', 'porch', 'deck')
MATS = ('wood', 'concrete')
ROOFS = ('none', 'gable', 'lean_to')


def normalize(raw):
    """Per-door settings from the saved door keys (all optional)."""
    raw = raw or {}

    def pick(key, allowed, default):
        v = str(raw.get(key) or default).lower().replace('-', '_').replace(' ', '_')
        return v if v in allowed else default

    def num(key, lo, hi):
        try:
            x = float(raw.get(key))
        except (TypeError, ValueError):
            return None
        return max(lo, min(hi, x)) if x > 0 else None

    return {
        'kind': pick('access', KINDS, 'auto'),
        'mat': pick('access_mat', MATS, 'wood'),
        'roof': pick('access_roof', ROOFS, 'none'),
        'awning': pick('awning', ROOFS, 'none'),
        'pitch': num('awning_pitch', 1.0, 14.0),
        'depth': num('awning_depth', AWN_DEPTH_RANGE[0], AWN_DEPTH_RANGE[1]),
        'w': num('access_w', 48.0, 360.0),
        'd': num('access_d', 48.0, 240.0),
    }


DOOR_KEYS = ('access', 'access_mat', 'access_roof', 'awning', 'awning_pitch', 'awning_depth',
             'access_w', 'access_d')


def is_drawn(op_acc):
    """A stored access choice on the door (an old file's automatic stairs are not 'drawn')."""
    cfg = normalize(op_acc)
    return bool(op_acc) and (cfg['kind'] in ('stairs', 'porch', 'deck') or cfg['awning'] != 'none'
                             or cfg['roof'] != 'none')


def n_risers(rise):
    return max(1, int(math.ceil((rise - 1e-6) / RISER_MAX))) if rise > 0.5 else 0


def plan_door_access(v, walls, bb, grade_z, structure='stick'):
    """One plan per door that needs, or was asked for, access."""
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
            z_thr = float(op['z0'])
            raised = z_thr - grade_z > RAISED_MIN
            kind = cfg['kind']
            if kind == 'auto':
                kind = 'stairs' if raised and structure != 'pole' else 'none'
            awning = cfg['awning']
            if kind == 'none' and awning == 'none':
                continue
            dw = float(op['s1']) - float(op['s0'])
            s_c = (float(op['s0']) + float(op['s1'])) / 2.0
            half = float(wall.get('t') or 4.0) / 2.0
            d0 = half + 1.25
            out_swing = op.get('direction') == 'out'
            land_d = max(LAND_MIN_D, dw + 3.0) if out_swing else LAND_MIN_D
            if kind == 'stairs':
                w, dep = max(LAND_MIN_W, dw + 12.0), land_d
            elif kind == 'porch':
                w = max(cfg['w'] or PORCH_DEFAULT[0], dw + 36.0)
                dep = max(cfg['d'] or PORCH_DEFAULT[1], land_d)
            elif kind == 'deck':
                w = max(cfg['w'] or DECK_DEFAULT[0], dw + 36.0)
                dep = max(cfg['d'] or DECK_DEFAULT[1], land_d)
            else:
                w = dep = 0.0
            z_land = z_thr - LANDING_DROP
            rise = z_land - grade_z
            n = n_risers(rise) if kind != 'none' else 0
            plan = {
                'wall': wall, 'ext': ext, 's_c': s_c, 'dw': dw, 'd0': d0,
                'u': (ux, uy), 'o': (ext * nx, ext * ny),
                'base': v._wall_xy(wall, s_c, 0.0),
                'kind': kind, 'cfg': cfg, 'awning': awning,
                'z_thr': z_thr, 'z_head': float(op['z1']), 'z_land': z_land,
                'grade': grade_z, 'rise': rise, 'n': n,
                'W': w, 'D': dep, 'raised': raised,
                'door_h': float(op['z1']) - z_thr,
                'drawn': is_drawn(op.get('acc')),
            }
            if kind == 'porch' and cfg['roof'] != 'none':
                plan['awning'] = 'none'          # the porch roof already covers the door
            plan['foot'] = _footprint(plan)
            plans.append(plan)
    return plans


def _footprint(p):
    """(t0, t1, d0, d1) in local inches, with the room stairs and roofs use."""
    t_ext = max(p['W'] / 2.0 + 6.0, 0.0)
    d1 = p['d0'] + p['D']
    if p['kind'] != 'none' and p['n']:
        d1 += p['n'] * TREAD_RUN + TREAD_LIP + 42.0
    if p['kind'] == 'none':
        t_ext = 0.0
    if p['awning'] != 'none':
        wa = p['dw'] + 24.0
        t_ext = max(t_ext, wa / 2.0)
        d1 = max(d1, p['d0'] + (p['cfg']['depth'] or AWN_DEPTH_DEFAULT))
    return (-t_ext, t_ext, p['d0'], d1)


def clear_landscaping(v, items, plans, clear=18.0, clear_out=36.0):
    """Slide shrubs and trees that stand in the way straight out past the steps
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
            # slide it sideways (the walk leaves the bottom step straight out, so never out along it)
            # until 36 in clear of the whole run, to the side its centre is already on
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

    def xy(self, t, d):
        return (self.bx + self.ux * t + self.ox * d, self.by + self.uy * t + self.oy * d)

    def rect(self, t0, t1, d0, d1):
        return [self.xy(t0, d0), self.xy(t1, d0), self.xy(t1, d1), self.xy(t0, d1)]

    def box(self, t0, t1, d0, d1, z0, z1, m, rgb=None):
        if z1 - z0 < 0.2 or t1 - t0 < 0.1 or d1 - d0 < 0.1:
            return
        n0 = len(self.faces)
        if m == 'rail' and rgb is None and self.p['cfg']['mat'] == 'wood':
            rgb = RAIL_WOOD
        if m in ('porch', 'foundation') and rgb is None:
            rgb = CONC
        self.v._prism(self.faces, self.rect(t0, t1, d0, d1), z0, z1, m, 1, rgb=rgb)
        return n0

    def post(self, t, d, size, z0, z1, m, rgb=None):
        h = size / 2.0
        self.box(t - h, t + h, d - h, d + h, z0, z1, m, rgb)

    def board(self, a, b, width, depth, zfloor, m, rgb=None):
        """Sloped member between two (t, d, z) points."""
        if m == 'rail' and rgb is None and self.p['cfg']['mat'] == 'wood':
            rgb = RAIL_WOOD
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


def _guard_run_d(b, t, da, db, z, wood_post=False):
    """Guard along d (a side), posts at the ends are placed by the caller."""
    _guard_run(b, ('d', t), da, db, z)


def _guard_run(b, axis, a0, a1, z):
    """36 in guard between two posts: cap, bottom rail, balusters (< 4 in gaps)."""
    if a1 - a0 < 3.0:
        return
    zt = z + GUARD_H
    if axis[0] == 'd':
        t = axis[1]
        b.box(t - 2.75, t + 2.75, a0, a1, zt - 1.5, zt, 'rail')
        b.box(t - 0.75, t + 0.75, a0, a1, z + 2.0, z + 3.5, 'rail')
    else:
        d = axis[1]
        b.box(a0, a1, d - 2.75, d + 2.75, zt - 1.5, zt, 'rail')
        b.box(a0, a1, d - 0.75, d + 0.75, z + 2.0, z + 3.5, 'rail')
    for c in baluster_centers(a0, a1):
        if axis[0] == 'd':
            b.box(axis[1] - 0.75, axis[1] + 0.75, c - 0.75, c + 0.75, z + 3.5, zt - 1.5, 'rail')
        else:
            b.box(c - 0.75, c + 0.75, axis[1] - 0.75, axis[1] + 0.75, z + 3.5, zt - 1.5, 'rail')


def baluster_centers(a0, a1):
    """Baluster centres between two posts' inner faces: every clear gap, the
    end gaps included, is at most BAL_CLEAR_MAX (< 4 in)."""
    span = a1 - a0
    m = max(1, int(math.ceil((span - BAL_CLEAR_MAX) / (BAL_W + BAL_CLEAR_MAX))))
    gap = (span - m * BAL_W) / (m + 1)
    return [a0 + gap * (i + 1) + BAL_W * (i + 0.5) for i in range(m)]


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
    """Square lattice skirting (1x1.5 slats on 4.5 in centres over a dark back) between two points."""
    if a1 - a0 < 6.0 or z1 - z0 < 6.0:
        return
    def bx(s0, s1, f0, f1, za, zb, rgb):
        if axis == 't':
            b.box(s0, s1, f0, f1, za, zb, 'deck_frame', rgb)
        else:
            b.box(f0, f1, s0, s1, za, zb, 'deck_frame', rgb)
    bx(a0, a1, fixed, fixed + 0.25, z0, z1, LATTICE_BACK)
    n = int((a1 - a0) / 4.5)
    for i in range(n + 1):
        c = a0 + 0.75 + (a1 - a0 - 1.5) * i / max(n, 1)
        bx(c - 0.375, c + 0.375, fixed + 0.25, fixed + 1.0, z0, z1, LATTICE)
    m = int((z1 - z0) / 4.5)
    for j in range(m + 1):
        z = z0 + 0.75 + (z1 - z0 - 1.5) * j / max(m, 1)
        bx(a0, a1, fixed + 0.25, fixed + 1.0, z - 0.375, z + 0.375, LATTICE)


def _platform_and_stairs(b):
    p = b.p
    v = b.v
    wood = p['cfg']['mat'] == 'wood'
    gz, zL = p['grade'], p['z_land']
    W, D, d0 = p['W'], p['D'], p['d0']
    hw = W / 2.0
    dF = d0 + D
    n = p['n']
    rise = zL - gz
    riser = rise / n if n else 0.0
    guard = rise > GUARD_TRIGGER
    hand = n >= 4 or guard
    run, lip, sw = TREAD_RUN, TREAD_LIP, STAIR_W
    sx = sw / 2.0 + 0.75                       # stair side rail line (t)
    info = {'riser': riser, 'run': run, 'stair_w': sw, 'landing_w': W,
            'landing_d': D, 'landing_top': zL, 'guard': guard,
            'handrail': hand, 'concrete': not wood, 'walk_above_grade': rise}
    # ---- platform ----------------------------------------------------------
    if wood:
        ft = 8.75
        d_end = dF + 0.75
        b.box(-hw, hw, d0, d_end, zL - 1.5, zL - 0.75, 'deck_frame', GAP_DARK)      # gap shadow
        nb = max(1, int((d_end - d0 + BOARD_GAP) / (BOARD_W + BOARD_GAP)))
        pitch = (d_end - d0 - BOARD_W) / max(nb - 1, 1) if nb > 1 else 0.0
        for i in range(nb):                   # 5/4x6 boards run along the wall, 1/8 in gaps
            da_ = d0 + i * pitch
            b.box(-hw, hw, da_, da_ + BOARD_W, zL - 0.75, zL, 'deck', DECK_ALT[i % 3])
        b.box(-hw, hw, d0, d0 + 1.5, zL - ft, zL - 1.5, 'deck_frame', PT_FRAME)       # ledger
        b.box(-hw, hw, dF - 1.5, dF, zL - ft, zL - 1.5, 'deck_frame', PT_FRAME)       # rim
        b.box(-hw, -hw + 1.5, d0, dF, zL - ft, zL - 1.5, 'deck_frame', PT_FRAME)
        b.box(hw - 1.5, hw, d0, dF, zL - ft, zL - 1.5, 'deck_frame', PT_FRAME)
        nj = int(math.ceil(W / 16.0)) - 1
        for i in range(1, nj + 1):
            t = -hw + W * i / (nj + 1)
            b.box(t - 0.75, t + 0.75, d0 + 1.5, dF - 1.5, zL - ft, zL - 1.5, 'deck_frame', PT_FRAME)
        # rim fascia: a lighter board wrapped round the outside of the rim, open at the stair
        zf0 = zL - ft - 0.5
        b.box(-hw - 0.75, -hw, d0, d_end + 0.75, zf0, zL, 'deck_frame', FASCIA)
        b.box(hw, hw + 0.75, d0, d_end + 0.75, zf0, zL, 'deck_frame', FASCIA)
        if n:
            b.box(-hw - 0.75, -sw / 2 - 1.5, d_end, d_end + 0.75, zf0, zL, 'deck_frame', FASCIA)
            b.box(sw / 2 + 1.5, hw + 0.75, d_end, d_end + 0.75, zf0, zL, 'deck_frame', FASCIA)
        else:
            b.box(-hw - 0.75, hw + 0.75, d_end, d_end + 0.75, zf0, zL, 'deck_frame', FASCIA)
        if zL - gz > 30.0:                    # lattice skirting under a raised deck, open at the stairs
            zb = gz + 0.5
            zt_ = zL - ft - 0.5
            _lattice(b, 'd', d0 + 3.0, dF - 5.0, -hw + 6.0, zb, zt_)
            _lattice(b, 'd', d0 + 3.0, dF - 5.0, hw - 7.0, zb, zt_)
            if n:
                _lattice(b, 't', -hw + 6.0, -sw / 2 - 4.0, dF - 4.0, zb, zt_)
                _lattice(b, 't', sw / 2 + 4.0, hw - 6.0, dF - 4.0, zb, zt_)
            else:
                _lattice(b, 't', -hw + 6.0, hw - 6.0, dF - 4.0, zb, zt_)
        # structural posts: corners, then at most 96 in apart on the front rim
        fronts = max(2, int(math.ceil(W / 96.0)) + 1)
        for i in range(fronts):
            t = -hw + 2.75 + (W - 5.5) * i / (fronts - 1)
            b.post(t, dF - 2.75, 5.5, gz, zL - ft, 'deck_frame', PT_FRAME)
            b.box(t - 7, t + 7, dF - 2.75 - 7, dF - 2.75 + 7, gz, gz + 4.0, 'foundation')
        if D > 96.0:
            for t in (-hw + 2.75, hw - 2.75):
                b.post(t, (d0 + dF) / 2.0, 5.5, gz, zL - ft, 'deck_frame', PT_FRAME)
                b.box(t - 7, t + 7, (d0 + dF) / 2.0 - 7, (d0 + dF) / 2.0 + 7, gz, gz + 4.0, 'foundation')
    else:
        b.box(-hw, hw, d0, dF, gz - 2.0, zL, 'porch')
    # ---- flight ------------------------------------------------------------
    if n:
        z = lambda i: zL - i * riser
        line = lambda d: zL - (d - dF) * riser / run
        for i in range(1, n + 1):
            d_i = dF + (i - 1) * run
            if wood:
                if i < n:
                    b.box(-sw / 2, sw / 2, d_i, d_i + run + lip, z(i) - 1.5, z(i), 'deck', PT_DECK)
                b.box(-sw / 2, sw / 2, d_i, d_i + 0.75, z(i) + (0 if i < n else 0.75),
                      z(i - 1) - 1.5, 'deck_frame', PT_FRAME)
            elif i < n:
                b.box(-sw / 2 - 1.0, sw / 2 + 1.0, d_i, d_i + run, gz - 2.0, z(i), 'porch')
        if wood:
            d_end = dF + max(run, (rise - riser - 2.5) * run / riser)
            for t in (-sx, 0.0, sx):
                b.board((t, dF - 2.0, line(dF - 2.0) - riser - 1.5), (t, d_end, gz + 1.0),
                        1.5, 9.25, gz + 0.15, 'deck_frame', PT_FRAME)
        d_last = dF + (n - 1) * run
        b.box(-sw / 2 - 6, sw / 2 + 6, d_last, d_last + 48.0, gz - 2.0, gz + 0.5, 'porch')
        info['stair_run'] = (n - 1) * run
    # ---- guards and handrails -----------------------------------------------
    roofed = p['kind'] == 'porch' and p['cfg']['roof'] != 'none'
    zt = zL
    zf = zt - (8.0 if wood else 0.0)
    placed = []

    def gpost(t, d):
        if any(abs(t - a) < 3.0 and abs(d - c) < 3.0 for a, c in placed):
            return
        placed.append((t, d))
        b.post(t, d, 3.5, zf, zt + GUARD_H, 'rail')
        dc = d + 0.75 if d - 1.75 < d0 + 0.5 else d                       # keep off the wall side
        b.post(t, dc, 5.0, zt + GUARD_H, zt + GUARD_H + 0.75, 'rail', CAP_DARK)       # post cap
        b.post(t, dc, 3.0, zt + GUARD_H + 0.75, zt + GUARD_H + 1.5, 'rail', CAP_DARK)

    if roofed:
        for t in (-(hw - 2.75), hw - 2.75):
            placed.append((t, dF - 2.75))
    if guard:
        for t in (-hw + 1.75, hw - 1.75):
            gpost(t, d0 + 1.75)
            gpost(t, dF - 1.75)
            _guard_run(b, ('d', t), d0 + 3.5, dF - 3.5, zt)
        if n:
            for t in (-sx, sx):
                gpost(t, dF - 1.75)
            for sgn in (-1, 1):
                lo, hi = (sx + 1.75, hw - 3.5) if sgn > 0 else (-hw + 3.5, -sx - 1.75)
                if hi - lo >= 6.0:
                    _guard_run(b, ('t', dF - 1.75), lo, hi, zt)
        else:
            _guard_run(b, ('t', dF - 1.75), -hw + 3.5, hw - 3.5, zt)
    elif hand and n:
        for t in (-sx, sx):
            gpost(t, dF - 1.75)
    if n and hand:
        run_len = (n - 1) * run + run / 2.0
        d_e = dF + run_len
        for t in (-sx, sx):
            b.board((t, dF, zL + HAND_H), (t, d_e, line(d_e) + HAND_H), 2.0, 2.0, gz, 'rail')
            b.post(t, d_e, 3.5, gz, line(d_e) + HAND_H + 1.0, 'rail')
            if guard:
                for d in baluster_centers(dF, d_e - 1.75):
                    b.box(t - 0.75, t + 0.75, d - 0.75, d + 0.75,
                          line(d) - (1.5 if wood else 0.0), line(d) + HAND_H - 1.0, 'rail')
        info['handrail_h'] = HAND_H
    return info


EAVE_FASCIA = 9.0        # an eave's fascia and gutter hang this far under the soffit
SOFFIT_GAP = 1.0


def eave_over(b):
    """(soffit z, fascia-plane d) of a main-roof eave that overhangs this door's
    access, else None.  Read from the soffit faces already in the model."""
    p = b.p
    t_lim = max(p['W'] / 2.0, p['dw'] / 2.0 + 12.0) + 6.0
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
        if max(ts) < -t_lim or min(ts) > t_lim:
            continue
        if min(ds) > p['d0'] + 3.0 or max(ds) < p['d0'] + 3.0:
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
    d0 = p['d0']
    detail = 'metal' if str(b.roofing) == 'metal' else 'shingles'
    eave = eave_over(b)
    out = {'eave': eave}
    if eave:
        ze, df = eave
        cap_near, cap_far = ze - SOFFIT_GAP, ze - EAVE_FASCIA
        d_far = df - 1.0                              # fascia / gutter plane
    if p['kind'] == 'porch' and cfg['roof'] != 'none':
        style = cfg['roof']
        pitch = cfg['pitch'] or PITCH_DEFAULT[style]
        hw = p['W'] / 2.0 + 6.0
        d_f = d0 + p['D'] + 8.0
        z_front = p['z_land'] + 83.0                    # underside at the front beam
        zb = z_front - 7.25
        top_f = z_front + ROOF_TH
        if eave:
            if style == 'lean_to':
                pitch = _fit(pitch, lambda q: top_f + (d_f - d0) * q / 12.0 <= cap_near
                             and top_f + (d_f - d_far) * q / 12.0 <= cap_far)
            else:
                pitch = _fit(pitch, lambda q: top_f + hw * q / 12.0 <= cap_far)
        for t in (-(p['W'] / 2.0 - 2.75), p['W'] / 2.0 - 2.75):
            b.post(t, d0 + p['D'] - 2.75, 5.5, p['z_land'], zb, 'deck_frame', PT_FRAME)
        b.box(-(p['W'] / 2.0), p['W'] / 2.0, d0 + p['D'] - 4.5, d0 + p['D'] - 1.0,
              zb, z_front, 'deck_frame', PT_FRAME)
        if style == 'gable':
            for t in (-(p['W'] / 2.0 - 2.75), p['W'] / 2.0 - 2.75):
                b.box(t - 1.75, t + 1.75, d0, d0 + p['D'] - 4.5, zb, z_front, 'deck_frame', PT_FRAME)
        out.update(_roof_planes(b, style, pitch, -hw, hw, d0, d_f, top_f, detail,
                                ceiling=True))
        out['roof_underside_front'] = z_front
    else:
        style = p['awning']
        pitch = cfg['pitch'] or PITCH_DEFAULT[style]
        wa = p['dw'] + 24.0
        depth = cfg['depth'] or AWN_DEPTH_DEFAULT
        d_f = d0 + depth
        if style == 'lean_to':
            z_wall = z_head + 8.0
            if eave:
                z_wall = min(z_wall, cap_near, cap_far + (d_far - d0) * pitch / 12.0)
                z_wall = max(z_wall, z_head + 7.5)
                if z_wall - (d_far - d0) * pitch / 12.0 > cap_far + 0.01:
                    d_f = max(d0 + 12.0, min(d_f, d_far - 1.0))      # stop short of the fascia
            depth = d_f - d0
            out.update(_roof_planes(b, style, pitch, -wa / 2, wa / 2, d0, d_f, z_wall, detail,
                                    z_is_wall_top=True))
            z_fr = z_wall - depth * pitch / 12.0
        else:
            z_e = z_head + 4.0 + ROOF_TH
            if eave:
                d_f = max(d0 + 12.0, min(d_f, d_far - 1.5))         # a hood under the soffit
                pitch = min(pitch, max(0.0, (cap_near - z_e) / (wa / 2.0) * 12.0))
                depth = d_f - d0
            out.update(_roof_planes(b, style, pitch, -wa / 2, wa / 2, d0, d_f, z_e, detail))
            z_fr = z_e
        out['awning_w'] = wa
        out['awning_d'] = depth
        # knee braces: wall to the underside of the front edge, both sides
        for t in (-wa / 2 + 3.0, wa / 2 - 3.0):
            zs0 = (out['z_wall_top'] - ROOF_TH - 22.0) if style == 'lean_to' else z_head - 14.0
            b.board((t, d0, zs0), (t, d_f - 4.0, z_fr - ROOF_TH - 2.0),
                    1.5, 3.5, z_head - 40.0, 'rail')
    out['style'] = style
    out['pitch'] = pitch
    out['depth'] = d_f - d0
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
        if ceiling:
            pass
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
        if ceiling:
            b.v._add(b.faces, [(*b.xy(t0, d_w), zb), (*b.xy(t0, d_f), zb),
                               (*b.xy(t1, d_f), zb), (*b.xy(t1, d_w), zb)], 'soffit', 1)
        out.update(z_ridge_top=z_r, z_eave_top=z_ref)
    return out


def quantities(plan):
    """What a takeoff would list for this door's access (reported, never added)."""
    n = plan['n']
    kind = plan['kind']
    q = {}
    if kind == 'none':
        return q
    W, D = plan['W'], plan['D']
    q['stringers_2x12'] = 3 if n else 0
    q['treads'] = 2 * (n - 1) if n > 1 else 0          # two 2x6 per tread
    q['risers'] = n
    q['joists'] = int(math.ceil(W / 16.0)) - 1
    q['decking_sf'] = round(W * D / 144.0, 1)
    q['posts_6x6'] = max(2, int(math.ceil(W / 96.0)) + 1) + (2 if D > 96.0 else 0)
    guard = plan['rise'] > GUARD_TRIGGER
    lf = 0.0
    if guard:
        lf = 2.0 * D / 12.0 + max(0.0, (W - 2 * (STAIR_W / 2 + 0.75)) / 12.0 if n else W / 12.0)
        if n:
            lf += 2.0 * (n * TREAD_RUN) / 12.0
    elif n >= 4:
        lf = 2.0 * (n * TREAD_RUN) / 12.0
    q['railing_lf'] = round(lf, 1)
    if plan['cfg']['mat'] == 'concrete':
        q = {'concrete_cy': round((W * D * plan['rise'] / 46656.0)
                                  + sum(STAIR_W * TREAD_RUN * (plan['rise'] - i * (plan['rise'] / max(n, 1)))
                                        for i in range(1, n)) / 46656.0, 2),
             'railing_lf': q['railing_lf']}
    return q