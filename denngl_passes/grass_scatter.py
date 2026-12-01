"""Grass blade instancing data from a ScatterSpec (CP; plan section 4 row 9).

Input: `scene3d.ScatterSpec(kind, ground_poly, exclude_polys, z, density_per_ft2, seed, params)`
(Phase 0, 8d28faf; Scene.scatter / Frame.scatter).  params may carry 'height_in' and
'width_in' (min, max) ranges.  Any object/dict with those fields works (LocalScatterSpec
is the test double).  Instances stay in plan space (Z up); grass.vert maps to the Quick frame.

Deterministic: jittered-grid (blue-noise-like) per 10 ft chunk, seeded by (seed, chunk), so
the same site always grows the same blades. Polygons are in model inches (XY), Z = ground z.
Per instance: pos (3f), param (yaw, height, width, bend) (4f), tint (rgb, lod rank) (4f).

Lawn look (task 5b): blades vary in height (clumps + rare tall tufts), lean (most upright, some
flopped) and colour (mid / yellow / blue-green and a few dry straw blades).  params
'dirt_margin_in' > 0 turns on a worn-dirt strip around every exclude rect / poly (building
footprints, slabs, drives, paths): `lawn_dirt_mask(spec)` bakes it (plan raster, noisy edge,
deterministic) for the ground shader, and the scatter thins / dries blades by the same mask.

Mown lawn (task 6.1, params['mown']): ~3 in, fine and upright blades with no random tall tufts;
optional mow stripes (params['mow_stripe_in'] stripe width, ['mow_stripe_amp'] brightness) as
alternating plan-x bands whose blades lean the same way and are a little lighter / darker (the
ground shader draws the same bands).  Longer grass only along the lawn border: edge_band()
(QB's breakup 'tall' channel does this when it runs; edge_band() is the fallback).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

CHUNK_IN = 120.0          # 10 ft
INST_FLOATS = 11


@dataclass
class LocalScatterSpec:
    """Test double with the scene3d.ScatterSpec field names (+ legacy ground_z)."""
    kind: str = 'grass'
    ground_poly: list = field(default_factory=list)        # [(x, y), ...] inches
    exclude_polys: list = field(default_factory=list)      # footprints, drives, decks
    density_per_ft2: float = 30.0
    seed: int = 1
    z: float = 0.0
    params: dict = field(default_factory=dict)


def _get(o, k, d=None):
    return o.get(k, d) if isinstance(o, dict) else getattr(o, k, d)


def points_in_poly(x, y, poly):
    """Vectorised even-odd test."""
    poly = np.asarray(poly, 'f8')
    inside = np.zeros(x.shape, bool)
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        cond = ((yi > y) != (yj > y)) & (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi)
        inside ^= cond
        j = i
    return inside


def poly_area_ft2(poly):
    P = np.asarray(poly, 'f8')
    if len(P) < 3:
        return 0.0
    x, y = P[:, 0], P[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) * 0.5 / 144.0


# Blade colour families (rgb multipliers of the shader's root/tip albedo) and their weights.
TINTS = np.array([[1.00, 1.00, 0.90],      # mid lawn green
                  [1.16, 1.06, 0.62],      # yellow-green
                  [0.84, 0.98, 1.02],      # blue-green
                  [0.92, 0.86, 0.70]], 'f8')  # darker olive
TINT_W = np.array([0.46, 0.22, 0.20, 0.12])
DRY = np.array([1.65, 1.38, 0.78])         # straw (dry blade)


def _lattice_noise(x, y, cell, seed):
    """Bilinear value noise in [0, 1] on a `cell`-inch lattice (vectorised, deterministic)."""
    gx, gy = x / cell, y / cell
    ix, iy = np.floor(gx).astype(np.int64), np.floor(gy).astype(np.int64)
    fx, fy = gx - ix, gy - iy
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)

    def h(a, b):
        v = (a * 374761393 + b * 668265263 + seed * 2654435761) & 0xFFFFFFFF
        v = ((v ^ (v >> 13)) * 1274126177) & 0xFFFFFFFF
        return (v & 0xFFFF) / 65535.0
    a, b = h(ix, iy), h(ix + 1, iy)
    c, d = h(ix, iy + 1), h(ix + 1, iy + 1)
    return (a + (b - a) * fx) + ((c + (d - c) * fx) - (a + (b - a) * fx)) * fy


def edge_noise(x, y, seed=0):
    """3-octave value noise in [0, 1] for the dirt edge (plan inches)."""
    return (0.55 * _lattice_noise(x, y, 46.0, seed) + 0.3 * _lattice_noise(x, y, 17.0, seed + 1)
            + 0.15 * _lattice_noise(x, y, 6.5, seed + 2))


DIRT_RES = 512


def lawn_dirt_mask(spec, res: int = DIRT_RES):
    """-> (mask float32 (res, res) in [0, 1], plan rect (x0, y0, x1, y1)) or None.

    Row j / column i = plan (x0 + (i + .5) * dx, y0 + (j + .5) * dy).  1 = bare dirt (under and
    right around footprints / paths), 0 = lawn.  Strip width params['dirt_margin_in'] varied by
    edge noise (0.35..1.65 x).  None when the margin is 0 or there is nothing to wear.  Memoised in
    params['_dirt'] (same spec -> same array)."""
    params = _get(spec, 'params', None)
    if not isinstance(params, dict):
        return None
    margin = float(params.get('dirt_margin_in', 0.0) or 0.0)
    if margin <= 0.0:
        return None
    key = (int(res), margin)
    memo = params.get('_dirt')
    if memo is not None and memo[0] == key:
        return memo[1]
    poly = _get(spec, 'ground_poly') or []
    rects = np.asarray(params.get('exclude_rects', np.zeros((0, 4))), 'f8').reshape(-1, 4)
    excl = [e for e in (_get(spec, 'exclude_polys') or []) if len(e) >= 3]
    out = None
    if len(poly) >= 3 and (len(rects) or excl):
        P = np.asarray(poly, 'f8')
        x0, y0 = P.min(0)
        x1, y1 = P.max(0)
        dx, dy = (x1 - x0) / res, (y1 - y0) / res
        xs = x0 + (np.arange(res) + 0.5) * dx
        ys = y0 + (np.arange(res) + 0.5) * dy
        X, Y = np.meshgrid(xs, ys)
        d = np.full(X.shape, np.inf)
        reach = 1.7 * margin                     # past the widest strip the mask is 0 anyway
        for r in rects:                          # exact distance to each box (0 inside), in its window only
            i0 = max(int((r[0] - reach - x0) / dx), 0)
            i1 = min(int((r[2] + reach - x0) / dx) + 2, res)
            j0 = max(int((r[1] - reach - y0) / dy), 0)
            j1 = min(int((r[3] + reach - y0) / dy) + 2, res)
            if i0 >= i1 or j0 >= j1:
                continue
            xs_, ys_ = xs[i0:i1][None, :], ys[j0:j1][:, None]
            ex = np.maximum(np.maximum(r[0] - xs_, xs_ - r[2]), 0.0)
            ey = np.maximum(np.maximum(r[1] - ys_, ys_ - r[3]), 0.0)
            sub = d[j0:j1, i0:i1]
            np.minimum(sub, np.hypot(ex, ey), out=sub)
        if excl:                                 # paths: inside raster + chessboard dilation
            inside = np.zeros(X.shape, bool)
            for e in excl:
                inside |= points_in_poly(X, Y, e)
            step = min(dx, dy)
            dd = np.where(inside, 0.0, np.inf)
            cur = inside.copy()
            for k in range(1, int(math.ceil(1.5 * margin / step)) + 1):
                g = cur.copy()
                g[1:] |= cur[:-1]; g[:-1] |= cur[1:]
                g[:, 1:] |= cur[:, :-1]; g[:, :-1] |= cur[:, 1:]
                dd[g & ~cur] = k * step
                cur = g
            np.minimum(d, dd, out=d)
        n = edge_noise(X, Y, int(_get(spec, 'seed', 1) or 0))
        w = margin * (0.35 + 1.3 * n)
        t = np.clip((d - 0.45 * w) / np.maximum(0.55 * w, 1e-6), 0.0, 1.0)
        m = 1.0 - t * t * (3.0 - 2.0 * t)
        out = (m.astype('f4'), (float(x0), float(y0), float(x1), float(y1)))
    params['_dirt'] = (key, out)
    return out


def sample_mask(mask_rect, x, y):
    """Bilinear sample of a lawn_dirt_mask result at plan points (0 outside the raster)."""
    if mask_rect is None:
        return np.zeros(np.shape(x), 'f8')
    m, (x0, y0, x1, y1) = mask_rect
    hgt, wid = m.shape
    u = (np.asarray(x, 'f8') - x0) / (x1 - x0) * wid - 0.5
    v = (np.asarray(y, 'f8') - y0) / (y1 - y0) * hgt - 0.5
    ok = (u > -0.5) & (u < wid - 0.5) & (v > -0.5) & (v < hgt - 0.5)
    u, v = np.clip(u, 0, wid - 1.001), np.clip(v, 0, hgt - 1.001)
    i, j = u.astype(np.int64), v.astype(np.int64)
    fu, fv = u - i, v - j
    a = m[j, i] * (1 - fu) + m[j, i + 1] * fu
    b = m[j + 1, i] * (1 - fu) + m[j + 1, i + 1] * fu
    return np.where(ok, a * (1 - fv) + b * fv, 0.0)


def mow_stripe(x, width):
    """+1 / -1 alternating plan-x mow bands of `width` inches (soft 0 at the seams)."""
    return np.clip(np.sin(np.asarray(x, 'f8') * (math.pi / float(width))) * 6.0, -1.0, 1.0)


def lawn_macro(x, y):
    """CP round 5: low-frequency world-space lawn variation, identical to shaders/lawn_macro.glsl
    cp_lawn_macro (sums of incommensurate long sines): (stripe warp in, stripe strength 0.3..1,
    hue 0..1, value) for plan points x, y (inches)."""
    x = np.asarray(x, 'f8')
    y = np.asarray(y, 'f8')
    warp = 36.0 * np.sin(y / 530.0 + 0.6) + 18.0 * np.sin(y / 211.0 + x / 977.0 + 2.3)
    k = np.clip(0.62 + 0.5 * np.sin(x / 640.0 + 1.1) * np.sin(y / 415.0 + 0.4) + 0.25 * np.sin((x + y) / 287.0 + 2.7), 0.3, 1.0)
    hue = np.clip(0.5 + 0.32 * np.sin(x / 913.0 + y / 1290.0 + 0.9) + 0.22 * np.sin(x / 377.0 - y / 505.0 + 4.1), 0.0, 1.0)
    val = 1.0 + 0.07 * np.sin(x / 611.0 - 1.7) * np.sin(y / 733.0 + 2.2) + 0.05 * np.sin((x - y) / 251.0 + 0.5)
    return warp, k, hue, val


def lawn_macro_tint(hue, val):
    """(n, 3) albedo multiplier, = cp_lawn_macro_tint."""
    a, b = np.array([0.94, 1.0, 0.93]), np.array([1.06, 1.0, 0.86])
    h = np.asarray(hue, 'f8')[..., None]
    return (a + (b - a) * h) * np.asarray(val, 'f8')[..., None]


def mow_stripe_macro(x, y, width):
    """r5: mow bands that meander (warp) and fade in and out (strength): (+1 / -1 band sign, strength)."""
    warp, k, _h, _v = lawn_macro(x, y)
    return mow_stripe(np.asarray(x, 'f8') + warp, width), k


EDGE_TALL_IN = 36.0       # unmown border band inside the lawn edge (fallback when QB's breakup is off)


def edge_band(inst, spec, band_in: float = EDGE_TALL_IN):
    """Copy of `inst` with blades along the lawn border grown 1.4..2.1 x (broken up by noise).

    Same shape / row order (chunk starts and the rank-sorted LOD prefix stay valid).  Only for a
    mown lawn; QB's breakup.apply does the same with its 'tall' channel when it runs."""
    params = _get(spec, 'params', None) or {}
    poly = _get(spec, 'ground_poly') or []
    if not len(inst) or not params.get('mown') or len(poly) < 3:
        return inst
    band_in = float(params.get('edge_band_in', band_in) or band_in)   # task 8.3: lawn-size scaled
    x, y = inst[:, 0].astype('f8'), inst[:, 1].astype('f8')
    P = np.asarray(poly, 'f8')
    d = np.full(x.shape, np.inf)
    for i in range(len(P)):
        a, b = P[i], P[(i + 1) % len(P)]
        ab = b - a
        t = np.clip(((x - a[0]) * ab[0] + (y - a[1]) * ab[1]) / max(float(ab @ ab), 1e-9), 0.0, 1.0)
        d = np.minimum(d, np.hypot(x - (a[0] + t * ab[0]), y - (a[1] + t * ab[1])))
    n = edge_noise(x, y, int(_get(spec, 'seed', 1) or 0) + 31)
    k = np.clip(1.0 - d / band_in, 0.0, 1.0) * np.clip((n - 0.25) * 2.5, 0.0, 1.0)
    out = inst.copy()
    out[:, 4] *= (1.0 + 1.1 * k).astype('f4')
    out[:, 6] = np.clip(out[:, 6] + 0.35 * k, 0.0, 1.3)
    return out


def scatter_grass(spec, density_scale: float = 1.0, max_instances: int | None = None,
                  density_override: float | None = None, poly=None, chunk_in: float = CHUNK_IN):
    """-> (instances float32 (n, 11), chunks list of (bmin, bmax, start, count)).

    `poly` overrides spec.ground_poly (the card ring uses params['card_poly']);
    params['exclude_rects'] (n, 4) plan (x0, y0, x1, y1) boxes are removed like exclude_polys."""
    CHUNK_IN = float(chunk_in)
    poly = poly if poly is not None else (_get(spec, 'ground_poly') or [])
    if len(poly) < 3:
        return np.zeros((0, INST_FLOATS), 'f4'), []
    dens = float(density_override if density_override else (_get(spec, 'density_per_ft2', 0.0) or 30.0)) * density_scale
    seed = int(_get(spec, 'seed', 1) or 0)
    gz = float(_get(spec, 'z', _get(spec, 'ground_z', 0.0)) or 0.0)
    params = _get(spec, 'params', None) or {}
    hmin, hmax = params.get('height_in', (2.5, 4.5))
    dirt = lawn_dirt_mask(spec)
    wmin, wmax = params.get('width_in', (0.12, 0.22))
    mown = bool(params.get('mown', False))
    stripe_w = float(params.get('mow_stripe_in', 0.0) or 0.0)
    stripe_a = float(params.get('mow_stripe_amp', 0.0) or 0.0)
    excl = _get(spec, 'exclude_polys') or []
    rects = np.asarray(params.get('exclude_rects', np.zeros((0, 4))), 'f8').reshape(-1, 4)
    P = np.asarray(poly, 'f8')
    lo, hi = P.min(0), P.max(0)
    per_chunk = dens * (CHUNK_IN / 12.0) ** 2
    side = max(1, int(math.sqrt(per_chunk)))
    cell = CHUNK_IN / side
    out, chunks = [], []
    start = 0
    for cy in range(int(math.floor(lo[1] / CHUNK_IN)), int(math.ceil(hi[1] / CHUNK_IN))):
        for cx in range(int(math.floor(lo[0] / CHUNK_IN)), int(math.ceil(hi[0] / CHUNK_IN))):
            rng = np.random.default_rng(((seed * 73856093) ^ (cx * 19349663) ^ (cy * 83492791)) & 0xFFFFFFFF)
            gx, gy = np.meshgrid(np.arange(side), np.arange(side))
            x = cx * CHUNK_IN + (gx.ravel() + rng.uniform(0.05, 0.95, side * side)) * cell
            y = cy * CHUNK_IN + (gy.ravel() + rng.uniform(0.05, 0.95, side * side)) * cell
            m = points_in_poly(x, y, poly)
            for e in excl:
                if len(e) >= 3:
                    m &= ~points_in_poly(x, y, e)
            if len(rects):
                c0, c1 = cx * CHUNK_IN, (cx + 1) * CHUNK_IN
                r0, r1 = cy * CHUNK_IN, (cy + 1) * CHUNK_IN
                rr = rects[(rects[:, 2] >= c0) & (rects[:, 0] <= c1) & (rects[:, 3] >= r0) & (rects[:, 1] <= r1)]
                if len(rr):
                    m &= ~((x[:, None] >= rr[:, 0]) & (x[:, None] <= rr[:, 2])
                           & (y[:, None] >= rr[:, 1]) & (y[:, None] <= rr[:, 3])).any(1)
            k = int(m.sum())
            if k == 0:
                continue
            x, y = x[m], y[m]
            # worn dirt: drop blades by the dirt mask (draws stay identical when there is none)
            wear = sample_mask(dirt, x, y) if dirt is not None else np.zeros(k)
            if dirt is not None:
                keep = rng.uniform(0, 1, k) >= wear ** 0.8
                x, y, wear = x[keep], y[keep], wear[keep]
                k = len(x)
                if k == 0:
                    continue
            # clumping: low-frequency patches vary height and tint
            clump = 0.5 + 0.5 * np.sin(x * 0.031 + seed) * np.cos(y * 0.027 - seed)
            patch = edge_noise(x, y, seed + 7)            # broad colour / height patches
            inst = np.empty((k, INST_FLOATS), 'f4')
            inst[:, 0], inst[:, 1], inst[:, 2] = x, y, gz
            inst[:, 3] = rng.uniform(0, 2 * math.pi, k)
            if mown:
                # mown: tight height spread, upright, no random tall tufts (borders: edge_band / QB)
                hgt = rng.uniform(hmin, hmax, k) * (0.88 + 0.24 * clump) * (0.92 + 0.16 * patch)
                inst[:, 4] = hgt * (1.0 - 0.45 * wear)
                inst[:, 5] = rng.uniform(wmin, wmax, k)
                lean = rng.beta(2.0, 4.0, k) * 0.55 + 0.05
                flop = rng.uniform(0, 1, k) < 0.02
                lean[flop] = rng.uniform(0.7, 1.0, int(flop.sum()))
            else:
                hgt = rng.uniform(hmin, hmax, k) * (0.7 + 0.6 * clump) * (0.85 + 0.3 * patch)
                tall = rng.uniform(0, 1, k) < 0.04                       # seed-head tufts
                hgt[tall] *= rng.uniform(1.4, 1.9, int(tall.sum()))
                inst[:, 4] = hgt * (1.0 - 0.45 * wear)                   # trampled near the dirt
                inst[:, 5] = rng.uniform(wmin, wmax, k)
                lean = rng.beta(1.6, 2.6, k) * 0.95 + 0.08               # mostly upright, a tail of flopped
                flop = rng.uniform(0, 1, k) < 0.07
                lean[flop] = rng.uniform(0.95, 1.3, int(flop.sum()))
            inst[:, 6] = lean
            fam = np.searchsorted(np.cumsum(TINT_W), rng.uniform(0, 1, k) * TINT_W.sum())
            fam = np.minimum(fam, len(TINTS) - 1)
            base = TINTS[fam] * (0.86 + 0.26 * clump[:, None]) * (0.9 + 0.2 * patch[:, None])
            base *= rng.uniform(0.92, 1.08, (k, 3))
            dry = rng.uniform(0, 1, k) < ((0.02 if mown else 0.035) + 0.35 * wear)
            base[dry] = DRY * rng.uniform(0.85, 1.1, (int(dry.sum()), 1))
            if mown:                                      # r5: same macro hue / value as the ground
                _w, _k, mh, mv = lawn_macro(x, y)
                base *= lawn_macro_tint(mh, mv)
            if stripe_w > 0.0 and stripe_a > 0.0:
                sgn, sk = mow_stripe_macro(x, y, stripe_w)
                base *= (1.0 + stripe_a * sgn * sk)[:, None]
                # most blades in a band lean the way the mower went (+y / -y): the stripe reads
                # from both directions like a real mown lawn
                go = (rng.uniform(0, 1, k) < 0.7) & (np.abs(sgn) > 0.5)
                inst[go, 3] = np.where(sgn[go] > 0, 0.5 * math.pi, 1.5 * math.pi) + rng.normal(0, 0.45, int(go.sum()))
                inst[go, 6] = np.maximum(inst[go, 6], 0.3)
            inst[:, 7:10] = base
            inst[:, 10] = rng.uniform(0, 1, k)             # LOD rank
            inst = inst[np.argsort(inst[:, 10], kind='stable')]   # rank-sorted: a prefix is a LOD level
            out.append(inst)
            chunks.append(((x.min(), y.min(), gz), (x.max(), y.max(), gz + float(inst[:, 4].max()) * 1.05), start, k))
            start += k
    if not out:
        return np.zeros((0, INST_FLOATS), 'f4'), []
    inst = np.concatenate(out)
    if max_instances and len(inst) > max_instances * 4:
        keep = inst[:, 10] < (max_instances * 4) / len(inst)
        inst = inst[keep]
        chunks = [((inst[:, 0].min(), inst[:, 1].min(), gz), (inst[:, 0].max(), inst[:, 1].max(), gz + float(inst[:, 4].max()) * 1.05), 0, len(inst))]
    return inst, chunks
