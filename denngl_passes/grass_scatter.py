"""Grass blade instancing data from a ScatterSpec (CP; plan section 4 row 9).

Input: `scene3d.ScatterSpec(kind, ground_poly, exclude_polys, z, density_per_ft2, seed, params)`
(Phase 0, 8d28faf; Scene.scatter / Frame.scatter).  params may carry 'height_in' and
'width_in' (min, max) ranges.  Any object/dict with those fields works (LocalScatterSpec
is the test double).  Instances stay in plan space (Z up); grass.vert maps to the Quick frame.

Deterministic: jittered-grid (blue-noise-like) per 10 ft chunk, seeded by (seed, chunk), so
the same site always grows the same blades. Polygons are in model inches (XY), Z = ground z.
Per instance: pos (3f), param (yaw, height, width, bend) (4f), tint (rgb, lod rank) (4f).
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
    wmin, wmax = params.get('width_in', (0.12, 0.22))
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
            # clumping: low-frequency patches vary height and tint
            clump = 0.5 + 0.5 * np.sin(x * 0.031 + seed) * np.cos(y * 0.027 - seed)
            inst = np.empty((k, INST_FLOATS), 'f4')
            inst[:, 0], inst[:, 1], inst[:, 2] = x, y, gz
            inst[:, 3] = rng.uniform(0, 2 * math.pi, k)
            inst[:, 4] = rng.uniform(hmin, hmax, k) * (0.75 + 0.5 * clump)
            inst[:, 5] = rng.uniform(wmin, wmax, k)
            inst[:, 6] = rng.uniform(0.15, 0.75, k)
            tint = 0.82 + 0.3 * clump[:, None] * rng.uniform(0.8, 1.2, (k, 1))
            inst[:, 7:10] = tint * np.array([1.0, 1.0, 0.9]) * rng.uniform(0.9, 1.1, (k, 3))
            inst[:, 10] = rng.uniform(0, 1, k)             # LOD rank
            inst = inst[np.argsort(inst[:, 10], kind='stable')]   # rank-sorted: a prefix is a LOD level
            out.append(inst)
            chunks.append(((x.min(), y.min(), gz), (x.max(), y.max(), gz + hmax * 1.3), start, k))
            start += k
    if not out:
        return np.zeros((0, INST_FLOATS), 'f4'), []
    inst = np.concatenate(out)
    if max_instances and len(inst) > max_instances * 4:
        keep = inst[:, 10] < (max_instances * 4) / len(inst)
        inst = inst[keep]
        chunks = [((inst[:, 0].min(), inst[:, 1].min(), gz), (inst[:, 0].max(), inst[:, 1].max(), gz + hmax), 0, len(inst))]
    return inst, chunks
