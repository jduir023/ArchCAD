"""Deterministic plant placement around the house footprint and the yard edges (QB).

Input: a veg_common.Site (plan inches, Z up) and the veg_tier() knobs.  Output: a
float32 table, one row per plant (INST_FLOATS):
    x, y, z (plan root), yaw (rad), scale, tint r, g, b, species, seed (0..1)
Same footprint -> same seed -> same yard, every run (no time, no global RNG).
Runtime only: nothing here is stored in the Scene, the document or a file.

Rules (lot scale, Florida suburban):
* foundation shrubs along exterior walls, 30 in out, ~4.5 ft apart, kept off paved
  rects (drive, walks, slabs) and out of the drive corridor; beds get them first;
* 2-6 palms near the house corners (diagonal, 9-14 ft out), never on paving;
* 1-2 shade trees in the open yard, as far from the house and the drive as possible;
* shrubs and small palms along the lawn edge (property line), gaps on the street side;
* High/Ultra: a distant treeline ring (cards only) for the horizon haze to eat.
"""
from __future__ import annotations

import math

import numpy as np

from .common import FT, point_in_rects, point_in_poly, lawn_bounds
from .meshes import TREE, PALM, SHRUB, NOMINAL

INST_FLOATS = 10
TREELINE_SPECIES_FLAG = 8.0      # species column += 8 for treeline rows (card-only)

# per-species tint ranges (multipliers on the texture albedo) - live greens with variety
_TINTS = {
    TREE: ((0.80, 0.92, 0.70), (1.05, 1.08, 0.92)),
    PALM: ((0.92, 0.95, 0.75), (1.10, 1.08, 0.90)),
    SHRUB: ((0.70, 0.85, 0.65), (1.05, 1.10, 0.95)),
}


def _row(rng, x, y, z, sp, scale_rng):
    lo, hi = _TINTS[sp]
    t = rng.uniform(lo, hi)
    return [x, y, z, rng.uniform(0, 2 * math.pi), rng.uniform(*scale_rng), t[0], t[1], t[2], float(sp),
            rng.uniform(0, 1)]


def _clear(site, x, y, pad):
    if point_in_rects(x, y, site.paved, pad):
        return False
    if point_in_rects(x, y, site.house_rects, pad):
        return False
    return point_in_poly(x, y, site.lawn)


def _far_from(pts, x, y, d):
    return all((x - px) ** 2 + (y - py) ** 2 >= d * d for px, py in pts)


def place(site, vt) -> np.ndarray:
    """-> float32 (n, INST_FLOATS) plants for this site and tier knobs (may be empty)."""
    if site is None or not vt.get('veg_plants'):
        return np.zeros((0, INST_FLOATS), 'f4')
    z = site.ground_z
    rows, used = [], []
    cap = int(vt.get('veg_max_plants', 0))
    # 1. foundation shrubs along exterior walls
    rng = site.rng('foundation')
    hx0, hy0, hx1, hy1 = site.house
    for wl in sorted(site.walls, key=lambda w: (round(w.a[0]), round(w.a[1]), w.n)):
        L = wl.length
        if L < 48.0:
            continue
        dx, dy = (wl.b[0] - wl.a[0]) / L, (wl.b[1] - wl.a[1]) / L
        n = max(1, int((L - 24.0) / (4.5 * FT)))
        step = (L - 24.0) / n
        for k in range(n + 1):
            s = 12.0 + k * step + rng.uniform(-6.0, 6.0)
            off = 30.0 + rng.uniform(-4.0, 6.0)
            x = wl.a[0] + dx * s + wl.n[0] * off
            y = wl.a[1] + dy * s + wl.n[1] * off
            if not _clear(site, x, y, 20.0) or not _far_from(used, x, y, 30.0):
                continue
            if rng.uniform() < 0.12:          # natural gaps
                continue
            rows.append(_row(rng, x, y, z, SHRUB, (0.75, 1.25)))
            used.append((x, y))
    # 2. palms near the house corners (diagonals), 9-14 ft out
    rng = site.rng('palms')
    corners = [(hx0, hy0, -1, -1), (hx1, hy0, 1, -1), (hx1, hy1, 1, 1), (hx0, hy1, -1, 1)]
    order = rng.permutation(4)
    want = int(vt.get('veg_palms', 0))
    placed = 0
    for ci in list(order) * 2:
        if placed >= want:
            break
        cx, cy, sx, sy = corners[ci]
        for _try in range(6):
            r = rng.uniform(9.0, 14.0) * FT
            a = math.atan2(sy, sx) + rng.uniform(-0.45, 0.45)
            x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
            if _clear(site, x, y, 4 * FT) and _far_from(used, x, y, 6 * FT):
                rows.append(_row(rng, x, y, z, PALM, (0.8, 1.15)))
                used.append((x, y))
                placed += 1
                break
    # 3. shade trees: open yard, far from house and drive
    rng = site.rng('shade')
    lx0, ly0, lx1, ly1 = lawn_bounds(site)
    cands = []
    for gx in np.linspace(lx0 + 12 * FT, lx1 - 12 * FT, 9):
        for gy in np.linspace(ly0 + 12 * FT, ly1 - 12 * FT, 9):
            x, y = float(gx + rng.uniform(-3, 3) * FT), float(gy + rng.uniform(-3, 3) * FT)
            if not _clear(site, x, y, 10 * FT):
                continue
            dh = max(hx0 - x, 0, x - hx1) ** 2 + max(hy0 - y, 0, y - hy1) ** 2
            dh = math.sqrt(dh)
            if dh < 22 * FT:
                continue                          # crown clear of the roof
            # prefer the back yard (away from the street), moderate distance
            back = -((x - site.center[0]) * site.front[0] + (y - site.center[1]) * site.front[1])
            score = back * 0.6 - abs(dh - 32 * FT) * 0.8 + rng.uniform(0, 2 * FT)
            cands.append((score, x, y))
    cands.sort(reverse=True)
    trees = 0
    for _s, x, y in cands:
        if trees >= int(vt.get('veg_trees', 0)):
            break
        if _far_from(used, x, y, 18 * FT):
            rows.append(_row(rng, x, y, z, TREE, (0.85, 1.1)))
            used.append((x, y))
            trees += 1
    # 4. lawn edge planting (property line), gaps on the street side
    rng = site.rng('edge')
    P = list(site.lawn)
    for i in range(len(P)):
        a, b = np.asarray(P[i], 'f8'), np.asarray(P[(i + 1) % len(P)], 'f8')
        L = float(np.linalg.norm(b - a))
        if L < 10 * FT:
            continue
        t = (b - a) / L
        inward = np.array([-t[1], t[0]])
        mid = (a + b) / 2
        if point_in_poly(*(mid + inward * 24.0), site.lawn) is False:
            inward = -inward
        street = float(np.dot(-inward, site.front)) > 0.7
        s = rng.uniform(4, 9) * FT
        while s < L - 4 * FT:
            p = a + t * s + inward * rng.uniform(3.0, 6.0) * FT
            x, y = float(p[0]), float(p[1])
            if not street and _clear(site, x, y, 3 * FT) and _far_from(used, x, y, 5 * FT):
                sp = PALM if rng.uniform() < 0.08 else SHRUB
                sc = (0.55, 0.85) if sp == PALM else (0.9, 1.6)
                rows.append(_row(rng, x, y, z, sp, sc))
                used.append((x, y))
            s += rng.uniform(9, 16) * FT
    if cap and len(rows) > cap:
        # keep trees/palms, thin shrubs evenly (deterministic)
        keep = [r for r in rows if r[8] != SHRUB]
        shrubs = [r for r in rows if r[8] == SHRUB]
        room = max(0, cap - len(keep))
        if room and shrubs:
            idx = np.linspace(0, len(shrubs) - 1, room).round().astype(int)
            keep += [shrubs[i] for i in sorted(set(idx.tolist()))]
        rows = keep[:cap]
    # 5. distant treeline (cards only), High/Ultra
    nt = int(vt.get('veg_treeline', 0))
    if nt:
        rng = site.rng('treeline')
        cx, cy = (lx0 + lx1) / 2, (ly0 + ly1) / 2
        r0 = max(lx1 - lx0, ly1 - ly0) * 0.5 + 40 * FT
        for k in range(nt):
            a = 2 * math.pi * (k + rng.uniform(0.1, 0.9)) / nt
            # leave the street view open
            if math.cos(a) * site.front[0] + math.sin(a) * site.front[1] > 0.75:
                continue
            r = r0 + rng.uniform(0, 60) * FT
            sp = PALM if rng.uniform() < 0.25 else TREE
            row = _row(rng, cx + math.cos(a) * r, cy + math.sin(a) * r, z, sp, (0.8, 1.3))
            row[8] += TREELINE_SPECIES_FLAG
            rows.append(row)
    return np.asarray(rows, 'f4').reshape(-1, INST_FLOATS)


def bounds_radius(inst):
    """Bounding-sphere radius per row (inches)."""
    sp = (inst[:, 8] % TREELINE_SPECIES_FLAG).astype(int)
    w = np.array([max(NOMINAL[s]) for s in (TREE, PALM, SHRUB)], 'f4')
    return w[np.clip(sp, 0, 2)] * inst[:, 4] * 0.6


def counts(inst):
    sp = inst[:, 8]
    return {'shade_tree': int(np.sum(sp == TREE)), 'palm': int(np.sum(sp == PALM)),
            'shrub': int(np.sum(sp == SHRUB)), 'treeline': int(np.sum(sp >= TREELINE_SPECIES_FLAG))}


def lod_split(inst, cam_plan, near_in, cull_in, band=0.15):
    """LOD per row: returns (near_idx, near_fade, far_idx, far_fade).

    near mesh until near_in, alpha-card impostor after; both are drawn across the
    [1 - band, 1] x near_in hand-over band with complementary dithered fades (no pop);
    rows past cull_in are dropped (fading out over the last 10%).  Treeline rows are
    card-only."""
    if not len(inst):
        e = np.zeros(0, 'i4'), np.zeros(0, 'f4')
        return e[0], e[1], e[0], e[1]
    d = np.linalg.norm(inst[:, :2] - np.asarray(cam_plan[:2], 'f4'), axis=1)
    d = np.sqrt(d * d + (inst[:, 2] - cam_plan[2]) ** 2)
    tl = inst[:, 8] >= TREELINE_SPECIES_FLAG
    scale = np.maximum(inst[:, 4], 0.3)
    nr = near_in * np.where(inst[:, 8] % TREELINE_SPECIES_FLAG == SHRUB, 0.6, 1.0) * np.sqrt(scale)
    b0 = nr * (1.0 - band)
    k = np.clip((d - b0) / np.maximum(nr - b0, 1e-3), 0.0, 1.0)
    near_fade = np.where(tl, 0.0, 1.0 - k)
    far_fade = np.where(tl, 1.0, k)
    out = 1.0 - np.clip((d - cull_in * 0.9) / (cull_in * 0.1), 0.0, 1.0)
    far_fade = far_fade * out
    near = np.nonzero(near_fade > 1e-3)[0].astype('i4')
    far = np.nonzero(far_fade > 1e-3)[0].astype('i4')
    return near, near_fade[near].astype('f4'), far, far_fade[far].astype('f4')
