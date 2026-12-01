"""Procedural plant meshes for VegPass (QB).  No mesh asset ships: trunks, limbs, palm
trunks and frond strips are generated here from fixed seeds; only the leaf/frond/bark
textures come from assets/veg/ (CC0 sources, see assets/ASSETS.md).

Plan space (inches, Z up), unit instance scale, root at the origin.
Vertex: pos (3f), normal (3f), uv (2f), wind weight (1f), ao (1f), material (1f)
        = VERT_FLOATS.  Material: 0 bark, 1 leaf card, 2 palm frond, 3 dry frond.
Leaf-card normals are bent toward the crown centre's outward direction, so a crown of
flat cards shades like a soft volume (the standard foliage trick).
"""
from __future__ import annotations

import math

import numpy as np

FT = 12.0
VERT_FLOATS = 11

SPECIES = ('shade_tree', 'palm', 'shrub')
TREE, PALM, SHRUB = 0, 1, 2
SPECIES_IDS = (TREE, PALM, SHRUB)

# Leaf atlas regions (GL uv, v = 0 at the image bottom): broadleaf cluster, shrub
# cluster, palm frond (u along the frond, base -> tip; v across).
ATLAS_BROADLEAF = (0.0, 0.5, 0.5, 1.0)
ATLAS_SHRUB = (0.5, 0.5, 1.0, 1.0)
ATLAS_FROND = (0.0, 0.0, 1.0, 0.5)

# Nominal size at instance scale 1 (width, height), inches: impostor cards and culling.
NOMINAL = {TREE: (30 * FT, 30 * FT), PALM: (20 * FT, 27 * FT), SHRUB: (4.2 * FT, 3.2 * FT)}


def nominal(sp):
    """(width, height) inches at instance scale 1 for a species id."""
    return NOMINAL[int(sp)]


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


CARD_CORNERS = np.array([(-1, 0.0), (1, 0.0), (1, 1.0), (-1, 1.0)], 'f4')
CARD_INDEX = np.array([0, 1, 2, 0, 2, 3], 'u4')

BUILDERS = {TREE: shade_tree, PALM: palm, SHRUB: shrub}
_CACHE: dict = {}


def species_mesh(sp):
    """(verts float32 (n, VERT_FLOATS), index uint32) for a species id; cached."""
    m = _CACHE.get(sp)
    if m is None:
        m = _CACHE[sp] = BUILDERS[sp]()
    return m


IMPOSTOR_CELL = (256, 512)      # px per species cell in veg_impostors.png (3 cells, one row)


def impostor_extent(sp, cell=IMPOSTOR_CELL):
    """(half width, height) in inches that the impostor cell covers (uniform scale, root at
    the bottom centre).  The bake and the card shader both use this, so they line up."""
    v, _ = species_mesh(sp)
    half = float(np.abs(v[:, [0, 1]]).max()) * 1.02
    top = float(v[:, 2].max()) * 1.02
    s = min(cell[0] / (2 * half), cell[1] / top)
    return cell[0] / s / 2.0, cell[1] / s


def mesh_stats():
    return {SPECIES[s]: {'verts': int(len(species_mesh(s)[0])), 'tris': int(len(species_mesh(s)[1]) // 3)}
            for s in BUILDERS}
