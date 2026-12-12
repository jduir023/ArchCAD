"""Lot clutter (QB-15x, GTA gap #9): hose reel at a side wall, doormat + 1-2 potted plants at the
entry door, precast splash blocks under the downspouts at real outside corners.  Procedural
geometry only (no asset files), drawn into the props mesh (one draw call; lot.build_props).

Placement reads only what the scene Site and the lawn-spec Site share - the plan layout
(yard.plan_layout: wall polygons, rooms, blockers, doors + sill heights, downspout feet), the
hardscape plan, the lawn polygon and the AC anchor - so the grass mask (breakup.build_mask)
cuts exactly the clutter the props pass draws.  Anything that does not fit is skipped:
nothing inside a building, on a drive / walk / sidewalk, on a porch or deck it does not belong
on, off the lawn, or on the AC pad.
"""
from __future__ import annotations

import math

import numpy as np

from .common import FT, point_in_poly

MAT = (30.0, 20.0, 0.6)          # coir doormat (in), sits outside the door
POT_R = (6.0, 8.0, 14.0)         # terracotta pot: base radius, rim radius, height
POT_SIDE = 14.0                  # pot centre past the door leaf edge
RAISED_SILL = 10.0               # a door sill higher than this above grade needs a porch / stoop
PORCH_MAX_SQIN = 120.0 * 144.0   # a raised platform bigger than this is a deck, not a porch / stoop
SPLASH = (24.0, 11.0, 2.2)       # precast splash block: length (out from the wall), width, height
SPLASH_WALL_MAX = 30.0           # the downspout foot is at most this far from a wall / pier at grade
HOSE_OFF = 8.0                   # reel drum centre out from the wall face
HOSE_Z = 30.0                    # reel drum centre above grade
HOSE_CART_OFF = 16.0             # reel cart centre out from a raised wall line
HOSE_AC_CLEAR = 5 * FT
CLEAR_SLAB = 6.0                 # clutter edge clear of a drive / walk / sidewalk

C_COIR = (0.16, 0.1, 0.045)
C_COIR_EDGE = (0.05, 0.04, 0.03)
C_POT = (0.36, 0.12, 0.05)       # terracotta (linear)
C_SOIL = (0.05, 0.035, 0.025)
C_POT_LEAF = ((0.03, 0.08, 0.025), (0.05, 0.11, 0.03))
C_SPLASH = (0.3, 0.29, 0.27)
C_REEL = (0.03, 0.035, 0.035)
C_HOSE = (0.02, 0.07, 0.025)


def _slabs(site):
    from .hardscape import slabs
    return slabs(getattr(site, 'hard', None))


def _clear_of_slabs(site, x, y, r):
    from .yard import rect_dist
    return all(rect_dist(x, y, h) >= r + CLEAR_SLAB for h in _slabs(site))


def _on_lawn(site, pts):
    return all(point_in_poly(px, py, site.lawn) for px, py in pts)


def _quad(c, u, v, hu, hv):
    """Plan corners of a rect centred c, half sizes hu along u and hv along v."""
    return [(c[0] + u[0] * a * hu + v[0] * b * hv, c[1] + u[1] * a * hu + v[1] * b * hv)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _porch_at(lay, x, y):
    """The raised non-paved blocker (porch / stoop / deck) under (x, y), or None."""
    paved = {tuple(r) for r in lay.get('paved', []) or []}
    for r in lay.get('blockers', []) or []:
        if tuple(r) not in paved and r[0] < x < r[2] and r[1] < y < r[3]:
            return tuple(r)
    return None


def _ac(site):
    from .lot import anchors
    return anchors(site).get('ac')


# -- placement ---------------------------------------------------------------------------

def entry(site):
    """Front entry -> {'mat': (centre, u, v, z, quad) or None, 'pots': [(x, y, z)], 'door': rect
    or None, 'porch': rect or None}, or None.  The entry is the front-face door narrower than a
    garage door that the walk serves (else the widest, most central one); a plan without door
    items uses the front walk's start.  The mat needs a footing at the sill: a porch / stoop
    under it, or a door at grade (on the walk / ground).  Pots stand beside the mat on the same
    porch, else at grade beside the walk start (a raised door's steps are not modelled).  A
    platform bigger than PORCH_MAX_SQIN is a deck and a building footprint: nothing stands on it."""
    from .hardscape import front_doors, _face, _span, GARAGE_DOOR_W, WALK_GAP
    from .yard import in_layout
    lay = getattr(site, 'layout', None) or {}
    hard = getattr(site, 'hard', None) or {}
    if not hard:
        return None
    f = tuple(hard.get('front') or site.front)
    s = (-f[1], f[0])
    rects = [tuple(map(float, r)) for r in list(lay.get('walls') or []) + list(lay.get('rooms') or [])]
    if not rects:
        return None
    doors = [tuple(map(float, d)) for d in lay.get('doors', []) or []]
    dz = list(lay.get('door_z', []) or [])
    walks = [tuple(w) for w in hard.get('walks') or ()]
    w_s = w_half = None
    if walks:
        a, b = _span(walks[0], s)
        w_s, w_half = (a + b) / 2, (b - a) / 2
    hs = _span(_union(rects), s)
    cands = []
    for d, z in zip(doors, dz if len(dz) == len(doors) else [None] * len(doors)):
        fd = front_doors(rects, [d], f)
        if z is None or not fd or fd[0][2] >= GARAGE_DOOR_W:
            continue
        s0, s1, w = fd[0]
        sc = (s0 + s1) / 2
        key = (abs(sc - w_s) if w_s is not None else 0.0, -w, abs(sc - (hs[0] + hs[1]) / 2))
        cands.append((key, s0, s1, float(z), d))
    gz = site.ground_z
    if cands:
        _k, s0, s1, z, d = min(cands)
    elif w_s is not None:
        s0, s1, z, d = w_s - w_half, w_s + w_half, None, None
    else:
        return None
    sc = (s0 + s1) / 2
    face = _face(rects, f, s0, s1, None)
    if face is None:
        return None
    F, S = np.asarray(f, 'f8'), np.asarray(s, 'f8')

    def P(u, v):
        p = F * u + S * v
        return (float(p[0]), float(p[1]))
    out = {'door': d, 'mat': None, 'pots': [], 'porch': None}
    mc = P(face + 2.0 + MAT[1] / 2, sc)
    porch = _porch_at(lay, *mc)
    if porch is not None and (porch[2] - porch[0]) * (porch[3] - porch[1]) > PORCH_MAX_SQIN:
        # A deck is a building footprint, not a doorstep: the mat and pots stay off it (a
        # raised door with no porch gets no mat; grade pots still skip every blocker below).
        porch = None
    out['porch'] = porch
    if d is not None:
        zt = None
        if porch is not None:
            zt = z
        elif z <= gz + RAISED_SILL:
            on_walk = any(w[0] <= mc[0] <= w[2] and w[1] <= mc[1] <= w[3] for w in walks)
            if on_walk:
                mc = P(face + WALK_GAP + 1.0 + MAT[1] / 2, sc)
            from .lot import SLAB_TOP
            zt = gz + (SLAB_TOP - 1.0 if on_walk else 0.0)
        quad = _quad(mc, s, f, MAT[0] / 2, MAT[1] / 2)
        if zt is not None and not any(in_layout(lay, qx, qy, 0.5, porches=False) for qx, qy in quad) \
                and (porch is not None or _on_lawn(site, quad)):
            out['mat'] = (mc, s, f, float(zt), quad)
    ac = _ac(site)
    half = max((s1 - s0) / 2, w_half or 0.0)
    for side in (-1.0, 1.0):
        if porch is not None:
            v = sc + side * ((s1 - s0) / 2 + POT_SIDE)
            x, y = P(face + POT_R[1] + 3.0, v)
            if _porch_at(lay, x, y) != porch:        # same porch as the mat, else none
                continue
            zp = float(z)
        else:
            v = sc + side * (half + POT_R[1] + CLEAR_SLAB + 1.0)
            x, y = P(face + WALK_GAP + POT_R[1] + 4.0, v)
            if _porch_at(lay, x, y) is not None or not _clear_of_slabs(site, x, y, POT_R[1]) \
                    or not _on_lawn(site, [(x, y)]):
                continue
            zp = float(gz)
        if in_layout(lay, x, y, POT_R[1] + 0.5, porches=False):
            continue
        if ac and math.hypot(x - ac[0], y - ac[1]) < 40.0:
            continue
        out['pots'].append((x, y, zp))
    if out['mat'] is None and not out['pots']:
        return None
    return out


def _union(rects):
    return (min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects))


def splash_blocks(site):
    """[((x, y, nx, ny), plan quad)] - one precast splash block under each downspout foot that
    stands at a real outside corner of the building (yard.outside_corner), pointing away from
    the wall; none on paving, porches or off the lawn."""
    from .yard import outside_normal, outside_corner, in_layout, rect_dist
    lay = getattr(site, 'layout', None) or {}
    out = []
    ac = _ac(site)
    for fx, fy in lay.get('spouts', []) or []:
        if not outside_corner(lay, fx, fy):
            continue
        # BL-1: an outside corner of a raised floor / roof edge with no wall or pier at
        # grade under it (upper-storey walls on posts) gets no splash block.
        grade = lay.get('grade')
        if grade is not None and min((rect_dist(fx, fy, r) for r in grade), default=0.0) > SPLASH_WALL_MAX:
            continue
        n = outside_normal(lay, fx, fy)
        if n is None:
            continue
        L, W, _H = SPLASH
        c = (fx + n[0] * (L / 2 + 1.0), fy + n[1] * (L / 2 + 1.0))
        t = (-n[1], n[0])
        quad = _quad(c, n, t, L / 2, W / 2)
        if any(in_layout(lay, qx, qy, 0.25) for qx, qy in quad):
            continue
        if not _clear_of_slabs(site, c[0], c[1], L / 2) or not _on_lawn(site, quad):
            continue
        if ac and math.hypot(c[0] - ac[0], c[1] - ac[1]) < 34.0:
            continue
        out.append(((float(c[0]), float(c[1]), float(n[0]), float(n[1])), quad))
    return out


def hose(site):
    """(x, y, nx, ny, kind) of a hose reel at a side wall (side score > 0.65) toward the front
    end, >= HOSE_AC_CLEAR from the AC, clear of doors / paving / porches, on the lawn; None.
    kind 'wall': mounted on the wall (wall base at grade, or a foundation stem wall under it);
    'cart': a free-standing reel cart on the ground beside a raised wall (house on piers)."""
    from .yard import layout_faces, in_layout
    from .lot import _side_score
    from .yard import stem_under
    lay = getattr(site, 'layout', None) or {}
    if not lay:
        return None
    raised = float(lay.get('wall_base', site.ground_z)) > site.ground_z + 24.0
    f = np.asarray(site.front, 'f8')
    faces = [w for w in layout_faces(lay) if _side_score(site, w.n) > 0.65
             and math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]) >= 6 * FT]
    faces.sort(key=lambda w: (-round(_side_score(site, w.n), 2), -math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1]), w.a, w.b))
    ac = _ac(site)
    doors = [tuple(d) for d in lay.get('doors', []) or []]
    for w in faces:
        a, b, n = np.asarray(w.a, 'f8'), np.asarray(w.b, 'f8'), np.asarray(w.n, 'f8')
        for t in ((0.2, 0.35) if np.dot(b - a, f) < 0 else (0.8, 0.65)):    # front end first
            k = int(t * len(w.open)) if getattr(w, 'open', None) else 0
            if getattr(w, 'open', None) and not w.open[min(k, len(w.open) - 1)]:
                continue
            p = a + (b - a) * t
            kind = 'cart' if raised and not stem_under(lay, p[0], p[1]) else 'wall'
            x, y = p + n * (HOSE_OFF if kind == 'wall' else HOSE_CART_OFF)
            probe = p + n * 16.0
            if in_layout(lay, x, y, 2.0) or in_layout(lay, probe[0], probe[1], 2.0):
                continue
            if not _clear_of_slabs(site, probe[0], probe[1], 12.0) or not _on_lawn(site, [tuple(probe)]):
                continue
            if ac and math.hypot(x - ac[0], y - ac[1]) < HOSE_AC_CLEAR:
                continue
            if any(d[0] - 18 < x < d[2] + 18 and d[1] - 18 < y < d[3] + 18 for d in doors):
                continue
            return (float(x), float(y), float(n[0]), float(n[1]), kind)
    return None


def ground_cuts(site):
    """Plan quads the grass mask cuts for clutter on the ground (splash blocks, a doormat on the
    lawn, pots on the lawn)."""
    cuts = [q for _c, q in splash_blocks(site)]
    e = entry(site)
    if e:
        if e['mat'] is not None and e['porch'] is None:
            cuts.append(e['mat'][4])
        for x, y, _z in e['pots']:
            if e['porch'] is None:
                r = POT_R[0] + 1.0
                cuts.append([(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)])
    return cuts


def keepouts(site):
    """[(x, y, radius)] for the shrub scatter: no shrub through a pot, splash block or reel."""
    out = []
    e = entry(site)
    if e:
        out += [(x, y, POT_R[1] + 10.0) for x, y, _z in e['pots']]
    out += [(c[0], c[1], SPLASH[0] / 2 + 8.0) for c, _q in splash_blocks(site)]
    h = hose(site)
    if h:
        out.append((h[0], h[1], 20.0))
    return out


# -- drawing -----------------------------------------------------------------------------

def draw(m, site, rng):
    """Draw the clutter into lot._Mesh m -> placements for `where`."""
    where = {}
    gz = site.ground_z
    e = entry(site)
    if e:
        if e['mat'] is not None:
            c, u, v, z, _q = e['mat']
            yaw = math.atan2(u[1], u[0])
            with m.wet('lumber'):                     # coir fibre: plant fibre ~ untreated wood (QB-15x15)
                m.box((c[0], c[1], z), (MAT[0], MAT[1], MAT[2]), yaw, C_COIR_EDGE, 0.95)
                m.box((c[0], c[1], z + MAT[2]), (MAT[0] - 3.0, MAT[1] - 3.0, 0.15), yaw, C_COIR, 0.98)
            where['doormat'] = (round(c[0], 1), round(c[1], 1))
        for x, y, z in e['pots']:
            r0, r1, h = POT_R
            with m.wet('clay'):
                m.cyl((x, y, z), r0, r1, h, C_POT, 0.8, 0.0, segs=12, cap=False)
            with m.wet('mulch'):                      # potting soil: matte like bed mulch
                m.cyl((x, y, z + h - 1.5), r1 - 0.6, r1 - 0.6, 0.3, C_SOIL, 0.95, 0.0, segs=12)
            col = C_POT_LEAF[int(rng.integers(0, 2))]
            for k in range(9):                    # a clump of strap leaves (cast-iron plant / dracaena)
                a = 2 * math.pi * k / 9 + float(rng.uniform(-0.2, 0.2))
                L = float(rng.uniform(12, 20))
                lean = float(rng.uniform(0.3, 0.6))
                base = np.array((x, y, z + h - 1.0))
                d = np.array((math.cos(a) * lean, math.sin(a) * lean, 1.0))
                d /= np.linalg.norm(d)
                side = np.array((-math.sin(a), math.cos(a), 0.0)) * 1.3
                tip = base + d * L
                with m.wet('foliage'):
                    m.quad2(base - side * 0.4, base + side * 0.4, tip + side, tip - side, col, 0.55)
        if e['pots']:
            where['pots'] = len(e['pots'])
    sb = splash_blocks(site)
    for (x, y, nx, ny), _q in sb:
        L, W, H = SPLASH
        yaw = math.atan2(ny, nx)
        with m.wet('concrete'):                        # precast concrete splash block
            m.box((x, y, gz - 0.5), (L, W, 1.4), yaw, C_SPLASH, 0.9)
            t = (-ny, nx)
            for sgn in (-1, 1):
                m.box((x + t[0] * sgn * (W / 2 - 0.6), y + t[1] * sgn * (W / 2 - 0.6), gz - 0.5), (L, 1.2, H), yaw, C_SPLASH, 0.9)
            m.box((x - nx * (L / 2 - 0.6), y - ny * (L / 2 - 0.6), gz - 0.5), (1.2, W, H + 1.0), yaw, C_SPLASH, 0.9)
    if sb:
        where['splash_blocks'] = len(sb)
    h = hose(site)
    if h:
        x, y, nx, ny, kind = h
        n = np.array((nx, ny, 0.0))
        t = np.array((-ny, nx, 0.0))
        yaw = math.atan2(ny, nx)
        if kind == 'wall':
            wall = np.array((x, y, gz)) - n * HOSE_OFF
            m.box((wall[0] + nx * 1.0, wall[1] + ny * 1.0, gz + HOSE_Z - 9.0), (2.0, 10.0, 18.0), yaw, C_REEL, 0.5, 0.3)
            c = np.array((x, y, gz + HOSE_Z))
        else:                                     # reel cart: two A-frame legs + a base bar
            c = np.array((x, y, gz + 17.0))
            for sgn in (-1, 1):
                leg = c + t * sgn * 5.5
                m.box((leg[0], leg[1], gz), (12.0, 1.2, 17.0), yaw, C_REEL, 0.5, 0.3)
            m.box((x, y, gz), (2.0, 12.0, 1.5), yaw, C_REEL, 0.5, 0.3)
        m.cyl(c - t * 4.0, 8.0, 8.0, 8.0, C_REEL, 0.5, 0.2, segs=14, axis=t)          # reel drum + flanges
        m.cyl(c - t * 3.0, 7.0, 7.0, 6.0, C_HOSE, 0.6, 0.0, segs=14, cap=False, axis=t)  # wound hose
        m.box((c[0] + t[0] * 5.0, c[1] + t[1] * 5.0, c[2] - 1.0), (1.5, 1.5, 6.0), 0.0, C_REEL, 0.5, 0.4)  # crank
        # hose off the reel down to the ground, then a loose run along the wall
        drop = c - n * 0.0 + np.array((0.0, 0.0, -7.0))
        foot = np.array((x + nx * 6.0, y + ny * 6.0, gz + 0.7))
        m.wire(drop, foot, 2.0, C_HOSE, 0.9, 6)
        p = foot
        for k in range(4):
            q = p + t * float(rng.uniform(10, 16)) * (1 if k % 2 == 0 else 0.6) + n * float(rng.uniform(-4, 6))
            q[2] = gz + 0.7
            m.wire(p, q, 0.0, C_HOSE, 0.9, 4)
            p = q
        where['hose'] = (round(x, 1), round(y, 1), kind)
    return where


LITTER_PER_FT2 = 1.0 / 3.0
LITTER_MAX = 24
C_LITTER = ((0.2, 0.11, 0.045), (0.28, 0.16, 0.055), (0.15, 0.11, 0.05), (0.34, 0.2, 0.07), (0.12, 0.09, 0.04))


def litter(m, bd, z, rng):
    """Leaf litter on a mulch bed: a few dozen 2.5-4 in leaves (flat quads, autumn browns) inside
    the bed's quad / rect, just above the mulch top z.  Returns the count."""
    P = getattr(bd, 'poly', None)
    if P:
        P = np.asarray(P, 'f8')
        area = 0.5 * abs(sum(P[i, 0] * P[(i + 1) % 4, 1] - P[(i + 1) % 4, 0] * P[i, 1] for i in range(4)))
    else:
        x0, y0, x1, y1 = bd.rect
        area = (x1 - x0) * (y1 - y0)
    n = min(LITTER_MAX, int(area / (FT * FT) * LITTER_PER_FT2))
    for _k in range(n):
        a, b = float(rng.uniform(0.05, 0.95)), float(rng.uniform(0.05, 0.95))
        if P is not None:
            p = (P[0] * (1 - a) + P[1] * a) * (1 - b) + (P[3] * (1 - a) + P[2] * a) * b
        else:
            p = np.array((x0 + (x1 - x0) * a, y0 + (y1 - y0) * b))
        s = float(rng.uniform(2.5, 4.0))
        yaw = float(rng.uniform(0, math.pi))
        u = np.array((math.cos(yaw), math.sin(yaw))) * s / 2
        v = np.array((-math.sin(yaw), math.cos(yaw))) * s * 0.3
        col = tuple(np.array(C_LITTER[int(rng.integers(0, len(C_LITTER)))]) * float(rng.uniform(0.85, 1.15)))
        zz = z + 0.12 + float(rng.uniform(0, 0.08))
        m.quad((p[0] - u[0] - v[0], p[1] - u[1] - v[1], zz), (p[0] + u[0] - v[0], p[1] + u[1] - v[1], zz),
               (p[0] + u[0] + v[0], p[1] + u[1] + v[1], zz), (p[0] - u[0] + v[0], p[1] - u[1] + v[1], zz),
               col, 0.9, 0.0, n=(0.0, 0.0, 1.0))
    return n
