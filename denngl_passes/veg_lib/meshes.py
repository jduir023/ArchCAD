"""Procedural plant meshes for VegPass (QB).  No mesh asset ships: trunks, limbs, palm
trunks and frond strips are generated here from fixed seeds; only the leaf/frond/bark
textures come from assets/veg/ (CC0 sources, see assets/ASSETS.md).

Plan space (inches, Z up), unit instance scale, root at the origin.
Vertex: pos (3f), normal (3f), uv (2f), wind weight (1f), ao (1f), material (1f)
        = VERT_FLOATS.  Material: 0 bark, 1 leaf card, 2 palm frond, 3 dry frond,
        4 Spanish moss (procedural strands in the shader, no texture).

QB-15x7 Florida species (ids below): every species is procedural on the same three textures
(leaf atlas, bark, frond); blooms and moss are drawn by the shaders.  Several species share a
mesh family (MESH_OF; e.g. hibiscus / firebush / Indian hawthorn are the foundation dome at
their own scale, tint and bloom), so the near pass is one instanced draw per mesh family in
view (<= N_MESHES) whatever the species mix.
Leaf-card normals are bent toward the crown centre's outward direction, so a crown of
flat cards shades like a soft volume (the standard foliage trick).
"""
from __future__ import annotations

import math

import numpy as np

FT = 12.0
VERT_FLOATS = 11

SPECIES = ('shade_tree', 'palm', 'shrub', 'sabal', 'live_oak', 'crepe_myrtle', 'hibiscus', 'coontie',
           'firebush', 'indian_hawthorn')
TREE, PALM, SHRUB = 0, 1, 2
SABAL, LIVE_OAK, CREPE, HIBISCUS, COONTIE, FIREBUSH, HAWTHORN = 3, 4, 5, 6, 7, 8, 9
SPECIES_IDS = tuple(range(len(SPECIES)))
# placement role / rule class (scatter column 8): framing tree, tall accent (palm ring), foundation
CLASS_OF = {TREE: TREE, PALM: PALM, SHRUB: SHRUB, SABAL: PALM, LIVE_OAK: TREE, CREPE: PALM,
            HIBISCUS: SHRUB, COONTIE: SHRUB, FIREBUSH: SHRUB, HAWTHORN: SHRUB}
# mesh family per species (one GPU mesh + one impostor cell each)
M_TREE, M_PALM, M_DOME, M_SABAL, M_OAK, M_CREPE, M_COONTIE = range(7)
N_MESHES = 7
MESH_NAMES = ('shade_tree', 'palm', 'dome_shrub', 'sabal', 'live_oak', 'crepe_myrtle', 'coontie')
MESH_OF = {TREE: M_TREE, PALM: M_PALM, SHRUB: M_DOME, SABAL: M_SABAL, LIVE_OAK: M_OAK, CREPE: M_CREPE,
           HIBISCUS: M_DOME, COONTIE: M_COONTIE, FIREBUSH: M_DOME, HAWTHORN: M_DOME}

# Leaf atlas regions (GL uv, v = 0 at the image bottom): broadleaf cluster, shrub
# cluster, palm frond (u along the frond, base -> tip; v across).
ATLAS_BROADLEAF = (0.0, 0.5, 0.5, 1.0)
ATLAS_SHRUB = (0.5, 0.5, 1.0, 1.0)
ATLAS_FROND = (0.0, 0.0, 1.0, 0.5)

# Nominal size at instance scale 1 (width, height), inches: impostor cards and culling.
NOMINAL_MESH = {M_TREE: (30 * FT, 30 * FT), M_PALM: (20 * FT, 27 * FT), M_DOME: (4.2 * FT, 3.2 * FT),
                M_SABAL: (15 * FT, 28 * FT), M_OAK: (46 * FT, 28 * FT), M_CREPE: (15 * FT, 20 * FT),
                M_COONTIE: (3.2 * FT, 1.8 * FT)}
NOMINAL = {sp: NOMINAL_MESH[m] for sp, m in MESH_OF.items()}


def nominal(sp):
    """(width, height) inches at instance scale 1 for a species id."""
    return NOMINAL[int(sp)]


def mesh_of(sp):
    return MESH_OF[int(sp)]


class _Builder:
    def __init__(self):
        self.v = []
        self.i = []

    def vert(self, p, n, uv, wind, ao, mat):
        self.v.append((*p, *n, *uv, wind, ao, mat))
        return len(self.v) - 1

    def tri(self, a, b, c):
        self.i += [a, b, c]

    def quad(self, a, b, c, d):
        self.i += [a, b, c, a, c, d]

    def arrays(self):
        return np.asarray(self.v, 'f4'), np.asarray(self.i, 'u4')


def _norm(v):
    v = np.asarray(v, 'f8')
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def _frame(t):
    """Two unit vectors perpendicular to the tangent t."""
    t = _norm(t)
    up = np.array([0, 0, 1.0]) if abs(t[2]) < 0.95 else np.array([1.0, 0, 0])
    a = _norm(np.cross(t, up))
    b = np.cross(t, a)
    return a, b


def tube(B, pts, radii, sides=7, wind_of=lambda p: 0.0, v_scale=48.0, ao=(0.55, 1.0)):
    """Bark tube along a polyline (capped by tapering)."""
    pts = [np.asarray(p, 'f8') for p in pts]
    rings = []
    run = 0.0
    for k, p in enumerate(pts):
        t = pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)]
        a, b = _frame(t)
        if k:
            run += float(np.linalg.norm(p - pts[k - 1]))
        ring = []
        for s in range(sides + 1):
            ang = 2 * math.pi * s / sides
            n = a * math.cos(ang) + b * math.sin(ang)
            q = p + n * radii[k]
            aok = ao[0] + (ao[1] - ao[0]) * min(1.0, k / max(len(pts) - 1, 1) + 0.3)
            ring.append(B.vert(q, n, (s / sides, run / v_scale), wind_of(q), aok, 0.0))
        rings.append(ring)
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for s in range(sides):
            B.quad(r0[s], r0[s + 1], r1[s + 1], r1[s])


def card(B, c, right, up, size, rect, nrm_of, wind, ao, mat=1.0):
    """One alpha-tested quad centred at c, spanning right/up (unit) x size (w, h)."""
    c = np.asarray(c, 'f8')
    r, u = _norm(right) * size[0] * 0.5, _norm(up) * size[1] * 0.5
    u0, v0, u1, v1 = rect
    ids = []
    for (sx, sy), uv in zip(((-1, -1), (1, -1), (1, 1), (-1, 1)), ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
        p = c + r * sx + u * sy
        ids.append(B.vert(p, nrm_of(p), uv, wind(p), ao, mat))
    B.quad(*ids)


def shade_tree(seed=3):
    """Florida shade tree (live-oak-like): short trunk, 5 spreading limbs that fork into
    ~11 leaf lobes.  Each lobe is a small cloud of leaf cards (18-22), plus dark inner fill
    cards around the forks.  The silhouette breaks up into clumps instead of one puffball, and the
    baked AO darkens the lobe interiors, the underside and the crown core (self-shadowing).
    ~30 ft wide x 28 ft tall at scale 1."""
    rng = np.random.default_rng(seed)
    B = _Builder()
    H = 28 * FT
    crown_c = np.array([0.0, 0.0, 18.0 * FT])
    crown_r = np.array([14.5 * FT, 14.5 * FT, 8.5 * FT])
    wind = lambda p: float(np.clip((p[2] - 6 * FT) / (H - 6 * FT), 0.0, 1.0)) ** 1.5
    split = np.array([0.0, 0.0, 7.5 * FT])
    tube(B, [(0, 0, -6.0), (1.5, 0.5, 3.5 * FT), split], [8.5, 7.2, 6.4], 8, wind)
    lobes = []
    for k in range(5):
        ang = 2 * math.pi * k / 5 + rng.uniform(-0.35, 0.35)
        d = np.array([math.cos(ang), math.sin(ang), 0.0])
        reach = rng.uniform(7.5, 10.0) * FT
        rise = rng.uniform(6.5, 9.0) * FT
        mid = split + d * reach * 0.45 + np.array([0, 0, rise * 0.6])
        end = split + d * reach + np.array([0, 0, rise])
        tube(B, [split, mid, end], [5.2, 3.6, 2.2], 6, wind)
        for fork in (-0.55, 0.55):              # each limb forks into two leaf lobes
            fa = ang + fork + rng.uniform(-0.15, 0.15)
            fd = np.array([math.cos(fa), math.sin(fa), 0.0])
            tip = end + fd * rng.uniform(2.5, 4.0) * FT + np.array([0, 0, rng.uniform(0.5, 2.5) * FT])
            tube(B, [end, tip], [2.2, 0.9], 5, wind)
            lobes.append((tip, rng.uniform(4.6, 6.0) * FT))
    lobes.append((crown_c + np.array([0, 0, 5.5 * FT]), 6.0 * FT))        # crown top
    for (c, r) in lobes:
        n = int(rng.integers(18, 23))
        for k in range(n):
            z = 1.0 - 1.7 * (k + rng.uniform(0.2, 0.8)) / n
            z = max(-0.7, z)
            phi = k * 2.39996 + rng.uniform(-0.3, 0.3)
            rr = math.sqrt(max(0.0, 1 - z * z))
            dirv = np.array([rr * math.cos(phi), rr * math.sin(phi), z])
            shell = rng.uniform(0.45, 1.0)
            p = c + dirv * np.array([r, r, r * 0.72]) * shell
            crown_out = _norm((p - crown_c) / crown_r)
            out = _norm(0.6 * dirv + 0.4 * crown_out)
            right = _norm(np.cross(out, np.array([0, 0, 1.0])) if abs(out[2]) < 0.97 else np.array([1.0, 0, 0]))
            right = _norm(right + rng.normal(0, 0.35, 3))
            up = _norm(np.cross(right, out))
            s = rng.uniform(4.3, 5.8) * FT
            # self-shadowing: lobe interior, underside and crown core are darker
            radial = float(np.clip(np.linalg.norm((p - crown_c) / crown_r), 0.0, 1.0))
            height = float(np.clip(0.5 + 0.5 * dirv[2], 0.0, 1.0))
            ao = 0.18 + 0.82 * (shell ** 1.6) * (0.5 + 0.5 * height) * (0.55 + 0.45 * radial)

            def nrm_of(q, out=out, c=c):
                return _norm(0.45 * out + 0.55 * _norm(q - c))
            card(B, p, right, up, (s, s * 0.9), ATLAS_BROADLEAF, nrm_of, wind, float(np.clip(ao, 0.15, 1.0)))
    for k in range(26):                         # dark inner fill: no see-through crown core
        dirv = _norm(rng.normal(0, 1, 3) * np.array([1, 1, 0.6]))
        p = crown_c + dirv * crown_r * rng.uniform(0.25, 0.6) - np.array([0, 0, 1.0 * FT])
        out = _norm(p - crown_c)
        right = _norm(np.cross(out, np.array([0, 0, 1.0])) if abs(out[2]) < 0.97 else np.array([1.0, 0, 0]))
        up = _norm(np.cross(right, out))
        s = rng.uniform(5.0, 6.5) * FT
        card(B, p, right, up, (s, s * 0.9), ATLAS_BROADLEAF, lambda q, out=out: out, wind, float(rng.uniform(0.15, 0.28)))
    return B.arrays()


def palm(seed=5):
    """Sabal-style palm: gently curved ringed trunk, 14 arching frond strips (3 dry
    hanging ones).  ~20 ft spread x 27 ft tall at scale 1."""
    rng = np.random.default_rng(seed)
    B = _Builder()
    H = 25 * FT
    lean = 2.0 * FT
    pts, radii = [], []
    for k in range(11):
        t = k / 10
        pts.append((lean * t * t, 0.0, H * t - (6.0 if k == 0 else 0.0)))
        radii.append(7.5 - 1.8 * t)
    wind_t = lambda p: float(np.clip(p[2] / H, 0.0, 1.0)) ** 2 * 0.55
    tube(B, pts, radii, 8, wind_t, v_scale=36.0, ao=(0.6, 1.0))
    top = np.asarray(pts[-1], 'f8')
    # boots / crown shaft
    tube(B, [top - (0, 0, 14.0), top + (0, 0, 10.0), top + (0, 0, 22.0)], [7.2, 8.0, 3.0], 8,
         lambda p: 0.6, v_scale=24.0, ao=(0.5, 0.8))
    n = 18
    for k in range(n):
        dry = k >= n - 3
        ang = 2 * math.pi * k / n + rng.uniform(-0.15, 0.15)
        d = np.array([math.cos(ang), math.sin(ang), 0.0])
        L = rng.uniform(8.5, 10.5) * FT * (0.85 if dry else 1.0)
        elev = math.radians(rng.uniform(-75, -55) if dry else rng.uniform(15, 62))
        droop = 0.15 if dry else rng.uniform(0.35, 0.6)
        width = rng.uniform(3.4, 4.2) * FT
        side = _norm(np.cross(np.array([0, 0, 1.0]), d))
        segs = 5
        base = top + np.array([0, 0, 14.0])
        rows = []
        for s in range(segs + 1):
            t = s / segs
            p = base + d * L * t * math.cos(elev) + np.array([0, 0, L * t * math.sin(elev) - droop * L * t * t])
            if s == 0:
                tang = d * math.cos(elev) + np.array([0, 0, math.sin(elev)])
            else:
                tang = _norm(p - prev)
            prev = p
            fold = _norm(np.cross(side, tang))           # frond "up"
            w = width * (0.25 + 0.75 * math.sin(math.pi * min(1.0, t * 1.15 + 0.05))) * 0.5
            m = 3.0 if dry else 2.0
            wind = 0.6 + 0.4 * t
            ao = 0.65 + 0.35 * t
            u = ATLAS_FROND[0] + (ATLAS_FROND[2] - ATLAS_FROND[0]) * t
            left = p - side * w - fold * w * 0.18
            right = p + side * w - fold * w * 0.18
            ia = B.vert(left, _norm(fold - side * 0.3), (u, ATLAS_FROND[1]), wind, ao, m)
            ib = B.vert(p + fold * 1.0, fold, (u, (ATLAS_FROND[1] + ATLAS_FROND[3]) * 0.5), wind, ao, m)
            ic = B.vert(right, _norm(fold + side * 0.3), (u, ATLAS_FROND[3]), wind, ao, m)
            rows.append((ia, ib, ic))
        for s in range(segs):
            a0, b0, c0 = rows[s]
            a1, b1, c1 = rows[s + 1]
            B.quad(a0, b0, b1, a1)
            B.quad(b0, c0, c1, b1)
    return B.arrays()


def shrub(seed=9):
    """Foundation shrub: 16 leaf cards on a squashed dome, ~4 ft wide x 3 ft tall."""
    rng = np.random.default_rng(seed)
    B = _Builder()
    c0 = np.array([0.0, 0.0, 1.3 * FT])
    rad = np.array([2.0 * FT, 2.0 * FT, 1.6 * FT])
    wind = lambda p: float(np.clip(p[2] / (3.0 * FT), 0.0, 1.0)) * 0.6
    n = 16
    for k in range(n):
        z = 1.0 - 1.25 * (k + 0.5) / n
        phi = k * 2.39996 + rng.uniform(-0.3, 0.3)
        rr = math.sqrt(max(0.0, 1 - z * z))
        dirv = np.array([rr * math.cos(phi), rr * math.sin(phi), z])
        shell = rng.uniform(0.55, 0.95)
        c = c0 + dirv * rad * shell
        out = _norm(dirv)
        right = _norm(np.cross(out, np.array([0, 0, 1.0])) if abs(out[2]) < 0.97 else np.array([1.0, 0, 0]))
        right = _norm(right + rng.normal(0, 0.3, 3))
        up = _norm(np.cross(right, out))
        s = rng.uniform(1.9, 2.5) * FT

        def nrm_of(p, out=out):
            return _norm(0.3 * out + 0.7 * _norm((p - c0) / rad))
        card(B, c, right, up, (s, s), ATLAS_SHRUB, nrm_of, wind, 0.5 + 0.5 * shell)
    return B.arrays()


def _leaf_cloud(B, rng, c, r, crown_c, crown_r, n, size, wind, rect=ATLAS_BROADLEAF, flat=0.72, ao0=0.18):
    """A lobe of leaf cards around c (see shade_tree)."""
    for k in range(n):
        z = max(-0.7, 1.0 - 1.7 * (k + rng.uniform(0.2, 0.8)) / n)
        phi = k * 2.39996 + rng.uniform(-0.3, 0.3)
        rr = math.sqrt(max(0.0, 1 - z * z))
        dirv = np.array([rr * math.cos(phi), rr * math.sin(phi), z])
        shell = rng.uniform(0.45, 1.0)
        p = c + dirv * np.array([r, r, r * flat]) * shell
        crown_out = _norm((p - crown_c) / crown_r)
        out = _norm(0.6 * dirv + 0.4 * crown_out)
        right = _norm(np.cross(out, np.array([0, 0, 1.0])) if abs(out[2]) < 0.97 else np.array([1.0, 0, 0]))
        right = _norm(right + rng.normal(0, 0.35, 3))
        up = _norm(np.cross(right, out))
        s = rng.uniform(*size)
        radial = float(np.clip(np.linalg.norm((p - crown_c) / crown_r), 0.0, 1.0))
        height = float(np.clip(0.5 + 0.5 * dirv[2], 0.0, 1.0))
        ao = ao0 + (1 - ao0) * (shell ** 1.6) * (0.5 + 0.5 * height) * (0.55 + 0.45 * radial)

        def nrm_of(q, out=out, c=c):
            return _norm(0.45 * out + 0.55 * _norm(q - c))
        card(B, p, right, up, (s, s * 0.9), rect, nrm_of, wind, float(np.clip(ao, 0.15, 1.0)))


def live_oak(seed=13):
    """Southern live oak: short massive trunk, 6 long sinuous near-horizontal limbs, a broad
    low dome of leaf lobes along them, and Spanish moss strands (material 4) hanging from the
    limbs.  ~46 ft wide x 28 ft tall at scale 1."""
    rng = np.random.default_rng(seed)
    B = _Builder()
    H = 30 * FT
    crown_c = np.array([0.0, 0.0, 17.0 * FT])
    crown_r = np.array([21.0 * FT, 21.0 * FT, 9.5 * FT])
    wind = lambda p: float(np.clip((p[2] - 5 * FT) / (H - 5 * FT), 0.0, 1.0)) ** 1.5 * (
        0.6 + 0.4 * min(1.0, float(np.hypot(p[0], p[1])) / (20 * FT)))
    split = np.array([0.0, 0.0, 6.0 * FT])
    tube(B, [(0, 0, -6.0), (2.0, 1.0, 3.0 * FT), split], [20.0, 16.0, 14.0], 9, wind)
    lobes, moss_at = [], []
    for k in range(6):
        ang = 2 * math.pi * k / 6 + rng.uniform(-0.3, 0.3)
        d = np.array([math.cos(ang), math.sin(ang), 0.0])
        side = np.array([-d[1], d[0], 0.0])
        reach = rng.uniform(15.0, 18.5) * FT
        pts = [split]
        for t in (0.25, 0.5, 0.75, 1.0):
            wig = math.sin(t * 5.0 + k) * 1.2 * FT
            rise = (rng.uniform(3.5, 6.0) * t - 2.5 * t * t) * FT + 4.0 * FT * t
            pts.append(split + d * reach * t + side * wig + np.array([0, 0, rise]))
        tube(B, pts, [10.0, 8.0, 6.0, 4.0, 2.2], 7, wind)
        for t_i in (2, 3, 4):
            q = pts[t_i]
            lobes.append((q + np.array([0, 0, rng.uniform(3.0, 5.0) * FT]), rng.uniform(6.0, 7.5) * FT))
            moss_at.append((pts[t_i - 1] * 0.5 + q * 0.5, d))
    lobes.append((crown_c + np.array([0, 0, 5.0 * FT]), 8.5 * FT))
    lobes.append((crown_c + np.array([0, 0, 1.0 * FT]), 9.0 * FT))
    for (c, r) in lobes:
        _leaf_cloud(B, rng, c, r, crown_c, crown_r, int(rng.integers(15, 19)), (4.6 * FT, 6.0 * FT), wind, flat=0.75)
    for k in range(20):                          # dark inner fill
        dirv = _norm(rng.normal(0, 1, 3) * np.array([1, 1, 0.5]))
        p = crown_c + dirv * crown_r * rng.uniform(0.2, 0.55) - np.array([0, 0, 1.0 * FT])
        out = _norm(p - crown_c)
        right = _norm(np.cross(out, np.array([0, 0, 1.0])) if abs(out[2]) < 0.97 else np.array([1.0, 0, 0]))
        card(B, p, right, _norm(np.cross(right, out)), (6.0 * FT, 5.4 * FT), ATLAS_BROADLEAF,
             lambda q, out=out: out, wind, float(rng.uniform(0.15, 0.26)))
    for (q, d) in moss_at:                       # Spanish moss: 2-3 strands curtains per limb span
        for m in range(int(rng.integers(2, 4))):
            top = q + np.array([rng.uniform(-1.5, 1.5) * FT, rng.uniform(-1.5, 1.5) * FT, -0.5 * FT])
            h = rng.uniform(2.5, 4.5) * FT
            w = rng.uniform(1.0, 1.8) * FT
            yaw = rng.uniform(0, math.pi)
            right = np.array([math.cos(yaw), math.sin(yaw), 0.0])
            out = np.array([-right[1], right[0], 0.0])
            c = top - np.array([0, 0, h * 0.5])
            wt = float(np.clip(wind(top), 0.3, 1.0))
            card(B, c, right, (0, 0, 1.0), (w, h), (0.0, 0.0, 1.0, 1.0), lambda p, out=out: out,
                 lambda p, wt=wt, top=top: min(1.0, wt + 0.5 * float(top[2] - p[2]) / (4.5 * FT)),
                 0.6, mat=4.0)
    return B.arrays()


def _frond(B, rng, base, d, L, elev, droop, width, dry, wind0=0.6, ao0=0.65, segs=5):
    side = _norm(np.cross(np.array([0, 0, 1.0]), d))
    rows, prev = [], None
    for s in range(segs + 1):
        t = s / segs
        p = base + d * L * t * math.cos(elev) + np.array([0, 0, L * t * math.sin(elev) - droop * L * t * t])
        tang = (d * math.cos(elev) + np.array([0, 0, math.sin(elev)])) if s == 0 else _norm(p - prev)
        prev = p
        fold = _norm(np.cross(side, tang))
        w = width * (0.25 + 0.75 * math.sin(math.pi * min(1.0, t * 1.15 + 0.05))) * 0.5
        m = 3.0 if dry else 2.0
        wind = wind0 + (1 - wind0) * t
        ao = ao0 + (1 - ao0) * t
        u = ATLAS_FROND[0] + (ATLAS_FROND[2] - ATLAS_FROND[0]) * t
        ia = B.vert(p - side * w - fold * w * 0.18, _norm(fold - side * 0.3), (u, ATLAS_FROND[1]), wind, ao, m)
        ib = B.vert(p + fold * 1.0, fold, (u, (ATLAS_FROND[1] + ATLAS_FROND[3]) * 0.5), wind, ao, m)
        ic = B.vert(p + side * w - fold * w * 0.18, _norm(fold + side * 0.3), (u, ATLAS_FROND[3]), wind, ao, m)
        rows.append((ia, ib, ic))
    for s in range(segs):
        a0, b0, c0 = rows[s]
        a1, b1, c1 = rows[s + 1]
        B.quad(a0, b0, b1, a1)
        B.quad(b0, c0, c1, b1)


FAN_SPAN = math.radians(160.0)    # sabal costapalmate blade: angular spread of the segments
FAN_SEGS = 12                      # pleats across the blade (one fold line per vertex column)
FAN_RINGS = (0.06, 0.42, 0.76, 1.0)
FAN_NOTCH = 0.80                   # every other outer vertex sits at 0.8 R: split segment tips
MAT_FAN, MAT_FAN_DRY = 5.0, 6.0    # solid procedural fan blade (veg_leaf.glsl veg_fan_alpha / FAN_RGB)


def _fan(B, hub, d, elev, R, droop, dry):
    """One costapalmate fan leaf (QB-15x9): a solid blade fanning FAN_SPAN around the leaf axis,
    the costa (midrib) running into it, V-folded down both sides of the costa, pleated (each
    vertex column alternately up / down) and split at the tips (jagged outer edge).  Material 5
    (6 dry).  uv = (across 0..1, out from the hub 0..1)."""
    f = np.array([d[0] * math.cos(elev), d[1] * math.cos(elev), math.sin(elev)])
    side = _norm(np.cross(np.array([0, 0, 1.0]), d))
    nrm = _norm(np.cross(f, side))
    m = MAT_FAN_DRY if dry else MAT_FAN
    grid = []
    for ri, t in enumerate(FAN_RINGS):
        row = []
        for j in range(FAN_SEGS + 1):
            u = j / FAN_SEGS
            a = (u - 0.5) * FAN_SPAN
            r = R * t * (FAN_NOTCH if (ri == len(FAN_RINGS) - 1 and j % 2) else 1.0)
            costa = 0.22 * R * t * math.cos(a)                       # costa runs into the blade
            pleat = (1.0 if j % 2 else -1.0) * 0.045 * r
            p = (hub + f * (r * math.cos(a) + costa) + side * r * math.sin(a)
                 + nrm * (pleat - 0.30 * r * abs(math.sin(a)))       # V fold along the costa
                 - np.array([0, 0, droop * R * t * t * (0.6 + 0.4 * math.cos(a))]))
            n = _norm(nrm + side * (0.35 * math.copysign(1.0, a) if abs(a) > 1e-6 else 0.0) * abs(math.sin(a)))
            row.append(B.vert(p, n, (u, t), 0.7 + 0.3 * t, 0.7 + 0.3 * t, m))
        grid.append(row)
    for ri in range(len(grid) - 1):
        r0, r1 = grid[ri], grid[ri + 1]
        for j in range(FAN_SEGS):
            B.quad(r0[j], r0[j + 1], r1[j + 1], r1[j])


def sabal(seed=17):
    """Sabal (cabbage) palm, Florida's state tree: straight ~23 ft trunk with leaf-base boots
    in the lower half, a round crown of 18 costapalmate fan leaves (QB-15x9: each a solid
    pleated V-folded blade with split tips, _fan, so it reads as a fan, not a feather frond,
    near and on the impostor), 4 of them dry and hanging.  ~15 ft spread x 28 ft tall at scale 1."""
    rng = np.random.default_rng(seed)
    B = _Builder()
    H = 23 * FT
    pts = [(0.6 * FT * (k / 10) ** 2, 0.0, H * k / 10 - (6.0 if k == 0 else 0.0)) for k in range(11)]
    radii = [7.0 + (1.6 if k < 5 else 0.0) * (1 if k % 2 else 0.6) - 0.6 * k / 10 for k in range(11)]
    wind_t = lambda p: float(np.clip(p[2] / H, 0.0, 1.0)) ** 2 * 0.5
    tube(B, pts, radii, 8, wind_t, v_scale=30.0, ao=(0.55, 1.0))
    top = np.asarray(pts[-1], 'f8')
    tube(B, [top - (0, 0, 16.0), top + (0, 0, 8.0), top + (0, 0, 20.0)], [7.4, 8.4, 3.5], 8,
         lambda p: 0.6, v_scale=20.0, ao=(0.45, 0.8))
    n = 18
    for k in range(n):
        dry = k >= n - 4
        ang = 2 * math.pi * k / n + rng.uniform(-0.2, 0.2)
        d = np.array([math.cos(ang), math.sin(ang), 0.0])
        elev = math.radians(rng.uniform(-80, -60) if dry else (10 + 60 * ((k * 7) % (n - 4)) / (n - 5)
                                                               + rng.uniform(-6, 6)))   # tiers -> round crown
        pet = rng.uniform(2.6, 3.4) * FT * (0.7 if dry else 1.0)          # petiole
        base = top + np.array([0, 0, 12.0])
        hub = base + d * pet * math.cos(elev) + np.array([0, 0, pet * math.sin(elev)])
        tube(B, [base, hub], [1.6, 1.0], 4, lambda p: 0.7, v_scale=24.0, ao=(0.6, 0.8))
        R = rng.uniform(3.6, 4.2) * FT * (0.8 if dry else 1.0)           # blade radius (3-4 ft fans)
        _fan(B, hub, d, elev - 0.15, R, 0.10 if dry else 0.28, dry)
    return B.arrays()


def crepe_myrtle(seed=19):
    """Crepe myrtle: 4 smooth multi-trunks splaying out of one base into a vase-shaped crown of
    small leaf lobes (blooms are drawn by the shader on the outer, upper cards).  ~15 ft wide x
    20 ft tall at scale 1."""
    rng = np.random.default_rng(seed)
    B = _Builder()
    H = 19 * FT
    crown_c = np.array([0.0, 0.0, 12.5 * FT])
    crown_r = np.array([7.0 * FT, 7.0 * FT, 5.5 * FT])
    wind = lambda p: float(np.clip((p[2] - 3 * FT) / (H - 3 * FT), 0.0, 1.0)) ** 1.5
    lobes = []
    for k in range(4):
        ang = 2 * math.pi * k / 4 + rng.uniform(-0.3, 0.3)
        d = np.array([math.cos(ang), math.sin(ang), 0.0])
        base = d * 3.0
        mid = d * 1.6 * FT + np.array([0, 0, 4.5 * FT])
        end = d * rng.uniform(3.0, 3.6) * FT + np.array([0, 0, rng.uniform(9.0, 10.5) * FT])
        tube(B, [base + np.array([0, 0, -4.0]), mid, end], [3.0, 2.3, 1.3], 6, wind)
        for f in (-0.5, 0.5):
            fd = np.array([math.cos(ang + f), math.sin(ang + f), 0.0])
            lobes.append((end + fd * 1.2 * FT + np.array([0, 0, rng.uniform(1.5, 3.5) * FT]),
                          rng.uniform(3.0, 3.6) * FT))
    lobes.append((crown_c + np.array([0, 0, 3.0 * FT]), 4.2 * FT))
    lobes.append((crown_c + np.array([0, 0, -0.5 * FT]), 4.0 * FT))
    for (c, r) in lobes:
        _leaf_cloud(B, rng, c, r, crown_c, crown_r, int(rng.integers(12, 15)), (2.4 * FT, 3.2 * FT), wind,
                    flat=0.8, ao0=0.25)
    return B.arrays()


def coontie(seed=23):
    """Coontie (Zamia integrifolia, Florida's native cycad): ~14 stiff arching fronds from the
    ground, no trunk.  ~3 ft wide x 1.8 ft tall at scale 1."""
    rng = np.random.default_rng(seed)
    B = _Builder()
    base = np.array([0.0, 0.0, 2.0])
    for k in range(14):
        ang = 2 * math.pi * k / 14 + rng.uniform(-0.2, 0.2)
        d = np.array([math.cos(ang), math.sin(ang), 0.0])
        _frond(B, rng, base, d, rng.uniform(2.2, 2.7) * FT, math.radians(rng.uniform(48, 78)),
               rng.uniform(0.25, 0.4), rng.uniform(0.7, 0.9) * FT, False, wind0=0.2, ao0=0.4, segs=4)
    return B.arrays()


CARD_CORNERS = np.array([(-1, 0.0), (1, 0.0), (1, 1.0), (-1, 1.0)], 'f4')
CARD_INDEX = np.array([0, 1, 2, 0, 2, 3], 'u4')

BUILDERS = {M_TREE: shade_tree, M_PALM: palm, M_DOME: shrub, M_SABAL: sabal, M_OAK: live_oak,
            M_CREPE: crepe_myrtle, M_COONTIE: coontie}     # keyed by mesh family
_CACHE: dict = {}


def family_mesh(m):
    """(verts float32 (n, VERT_FLOATS), index uint32) for a mesh family; cached."""
    hit = _CACHE.get(m)
    if hit is None:
        hit = _CACHE[m] = BUILDERS[m]()
    return hit


def species_mesh(sp):
    """Mesh of a species id (its family's)."""
    return family_mesh(MESH_OF[int(sp)])


# QB-15x10 impostor atlas: one aspect-fit cell per mesh family, fitted to the crown bounds of the
# baked side view (orthographic along +y: x across, z up), so the far card covers the plant and
# nothing else and has the near mesh's size.
# QB-15x16: IMPOSTOR_VIEWS azimuth views per family (view k = the mesh seen from plan direction
# rot(2 pi k / V) * (0, -1) in its own frame, i.e. the mesh turned by -2 pi k / V and baked along +y),
# one strip of V equal cells per family, so a card shows the view its instance's yaw and the camera
# give and blends the two nearest (veg_card.vert / .frag).  The cell width is the crown's RADIAL
# bound (max sqrt(x^2 + y^2)) so every view fits the same cell.  Longer side IMPOSTOR_MAX_PX,
# strips shelf-packed in family order with transparent gutters.
IMPOSTOR_VIEWS = 8
IMPOSTOR_PAD = 1.02                # 2% margin round the crown bounds
IMPOSTOR_MAX_PX = {M_DOME: 160, M_COONTIE: 160}
IMPOSTOR_MAX_DEFAULT = 320
IMPOSTOR_GUTTER = 4
IMPOSTOR_INSET = 2                 # px the card samples inside its cell (veg_card.vert u_card_inset, QB-15x11)
_ATLAS: dict = {}


def crown_bounds(m):
    """(half width, height) inches of mesh family m at instance scale 1: the radial bound about
    the root (any view) and max z."""
    v, _ = family_mesh(m)
    return float(np.hypot(v[:, 0], v[:, 1]).max()), float(v[:, 2].max())


def _cell_px(m):
    half, top = crown_bounds(m)
    w_in, h_in = 2 * half * IMPOSTOR_PAD, top * IMPOSTOR_PAD
    mx = IMPOSTOR_MAX_PX.get(m, IMPOSTOR_MAX_DEFAULT)
    if w_in >= h_in:
        return mx, max(16, 2 * int(round(mx * h_in / w_in / 2)))
    return max(16, 2 * int(round(mx * w_in / h_in / 2))), mx


def _strip_px(m):
    w, h = _cell_px(m)
    return IMPOSTOR_VIEWS * w + (IMPOSTOR_VIEWS - 1) * IMPOSTOR_GUTTER, h


def impostor_atlas():
    """{'size': (W, H), 'rects': {m: (x0, y0, w, h) px of view 0, y0 from the top}}: deterministic
    shelf pack of the per-family view strips (tallest first, ties by family id); view k of family
    m is view 0 shifted right by k * (w + IMPOSTOR_GUTTER)."""
    if 'a' in _ATLAS:
        return _ATLAS['a']
    strips = {m: _strip_px(m) for m in range(N_MESHES)}
    g = IMPOSTOR_GUTTER
    W = max(w for w, _ in strips.values()) + 2 * g
    W = (W + 3) // 4 * 4
    order = sorted(strips, key=lambda m: (-strips[m][1], m))
    rects, x, y, shelf = {}, g, g, 0
    for m in order:
        w, h = strips[m]
        if x + w + g > W:
            x, y, shelf = g, y + shelf + g, 0
        rects[m] = (x, y) + _cell_px(m)
        x += w + g
        shelf = max(shelf, h)
    H = y + shelf + g
    H = (H + 3) // 4 * 4
    _ATLAS['a'] = {'size': (W, H), 'rects': rects}
    return _ATLAS['a']


def impostor_rect_px(m, k=0):
    """(x0, y0, w, h) pixels of view k of mesh family m in veg_impostors.png (y0 from the top)."""
    x0, y0, w, h = impostor_atlas()['rects'][m]
    return x0 + (int(k) % IMPOSTOR_VIEWS) * (w + IMPOSTOR_GUTTER), y0, w, h


def impostor_uv(m, k=0):
    """(u0, v0, u1, v1) GL uv (v = 0 at the image bottom) of view k of family m (u_card_uv = view 0)."""
    (W, H), (x0, y0, w, h) = impostor_atlas()['size'], impostor_rect_px(m, k)
    return x0 / W, 1.0 - (y0 + h) / H, (x0 + w) / W, 1.0 - y0 / H


def impostor_step_u(m):
    """u offset from one view's cell to the next (u_card_step)."""
    W = impostor_atlas()['size'][0]
    return (impostor_atlas()['rects'][m][2] + IMPOSTOR_GUTTER) / W


def impostor_inset_uv():
    """u_card_inset: IMPOSTOR_INSET px as atlas uv (x, y)."""
    W, H = impostor_atlas()['size']
    return IMPOSTOR_INSET / W, IMPOSTOR_INSET / H


def impostor_extent(m):
    """(half width, height) in inches that family m's impostor cell covers (one uniform px/in
    scale, root at the bottom centre) = the crown bounds + IMPOSTOR_PAD (to within a pixel's
    rounding).  The bake and the card shader (u_card_ext) both use this, so they line up."""
    half, top = crown_bounds(m)
    _, _, w, h = impostor_rect_px(m)
    s = min(w / (2 * half * IMPOSTOR_PAD), h / (top * IMPOSTOR_PAD))
    return w / s / 2.0, h / s


def view_mesh(m, k):
    """Family m's mesh turned for impostor view k (positions and normals by -2 pi k / V about z)."""
    v, idx = family_mesh(m)
    a = -2.0 * math.pi * (int(k) % IMPOSTOR_VIEWS) / IMPOSTOR_VIEWS
    c, s_ = math.cos(a), math.sin(a)
    out = np.array(v, 'f8', copy=True)
    for o in (0, 3):
        x, y = v[:, o].astype('f8'), v[:, o + 1].astype('f8')
        out[:, o], out[:, o + 1] = c * x - s_ * y, s_ * x + c * y
    return out.astype(v.dtype), idx


def mesh_stats():
    return {MESH_NAMES[m]: {'verts': int(len(family_mesh(m)[0])), 'tris': int(len(family_mesh(m)[1]) // 3)}
            for m in BUILDERS}
