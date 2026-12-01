"""Deterministic plant placement around the house footprint (QB).

Input: a veg_common.Site (plan inches, Z up) and the veg_tier() knobs.  Output: a
float32 table, one row per plant (INST_FLOATS):
    x, y, z (plan root), yaw (rad), scale, tint r, g, b, class, seed (0..1), species
class = placement role / rule class (TREE framing tree, PALM tall accent, SHRUB foundation;
+ TREELINE_SPECIES_FLAG for the card-only treeline), species = veg_lib.meshes species id.
Same footprint -> same seed -> same yard, every run (no time, no global RNG).
Runtime only: nothing here is stored in the Scene, the document or a file.

Rules (CQ realism critique 6:09 PM CT; geometry in veg_lib.yard):
* shrubs are foundation plantings only: one tidy row per mulch bed (Site.fbeds, along the
  exterior walls) plus a grid in drawn planting beds (Site.beds); none out in the lawn;
* trees and palms never in the front yard as seen from the default views (Front,
  Corner) or the street, and never within 15 ft of a wall (shade tree 22 ft): they go
  behind and beside the house to frame it;
* palms 16-28 ft out from the house, back / side quadrants first;
* High/Ultra: a sparse distant treeline (FAR_FRACTION = 40% of veg_treeline, i.e. 60%
  fewer far trees than the tier key) behind and beside the lot, cards only.
"""
from __future__ import annotations

import math

import numpy as np

from .common import FT, point_in_rects, point_in_poly, lawn_bounds
from .meshes import TREE, PALM, SHRUB, NOMINAL
from . import yard

INST_FLOATS = 11
SPECIES_COL = 10
TREELINE_SPECIES_FLAG = 8.0      # species column += 8 for treeline rows (card-only)
FAR_FRACTION = 0.4               # treeline rows actually placed per veg_treeline (60% cut)
PALM_RING_FT = (16.0, 28.0)

# per-species tint ranges (multipliers on the texture albedo) - live greens with variety
_TINTS = {
    TREE: ((0.80, 0.90, 0.72), (0.98, 1.02, 0.88)),
    PALM: ((0.92, 0.95, 0.75), (1.08, 1.06, 0.90)),
    SHRUB: ((0.82, 0.92, 0.78), (0.95, 1.02, 0.88)),     # tight range: a planted, matching row
}


def _row(rng, x, y, z, sp, scale_rng, species=None):
    lo, hi = _TINTS[sp]
    t = rng.uniform(lo, hi)
    return [x, y, z, rng.uniform(0, 2 * math.pi), rng.uniform(*scale_rng), t[0], t[1], t[2], float(sp),
            rng.uniform(0, 1), float(sp if species is None else species)]


def _clear(site, x, y, pad):
    if point_in_rects(x, y, site.paved, pad):
        return False
    if point_in_rects(x, y, site.house_rects, pad):
        return False
    if point_in_rects(x, y, getattr(site, 'fp_rects', ()) or (), pad):
        return False
    return point_in_poly(x, y, site.lawn)


def _far_from(pts, x, y, d):
    return all((x - px) ** 2 + (y - py) ** 2 >= d * d for px, py in pts)


def tall_ok(site, x, y, wall_clear=yard.TREE_WALL_CLEAR):
    """Trees / palms: outside the front-yard keep-out and clear of every wall."""
    if yard.in_front(site.house, x, y, yard.view_fronts(site.front)):
        return False
    rects = list(site.house_rects) + list(getattr(site, 'fp_rects', ()) or ())
    if yard.solid_dist(site, x, y) < wall_clear:         # every building, any floor height
        return False
    if any(yard.rect_dist(x, y, b.rect) < 4 * FT for b in getattr(site, 'fbeds', ()) or ()):
        return False
    return _clear(site, x, y, 4 * FT) and not point_in_rects(x, y, rects, 4 * FT)


def _shrubs(site, keep_out=()):
    """Foundation rows (beds facing the views first) + drawn-bed grids."""
    rng = site.rng('foundation')
    fronts = yard.view_fronts(site.front)

    def pri(b):
        return -max(b.n[0] * e[0] + b.n[1] * e[1] for e in fronts)
    rows = []
    for bed in sorted(getattr(site, 'fbeds', ()) or (), key=lambda b: (round(pri(b), 3), b.rect)):
        pts = bed.row()
        for i, (x, y) in enumerate(pts):
            if any((x - kx) ** 2 + (y - ky) ** 2 < kr * kr for kx, ky, kr in keep_out):
                continue
            end = i in (0, len(pts) - 1) and len(pts) >= 3
            rows.append(_row(rng, x, y, site.ground_z, SHRUB, (0.98, 1.06) if end else (0.82, 0.9)))
    for r in site.beds:
        x0, y0, x1, y1 = r
        for gx in np.arange(x0 + 15.0, x1 - 14.0, 30.0):
            for gy in np.arange(y0 + 15.0, y1 - 14.0, 30.0):
                rows.append(_row(rng, float(gx), float(gy), site.ground_z, SHRUB, (0.7, 0.85)))
    return rows


def place(site, vt, keep_out=()) -> np.ndarray:
    """-> float32 (n, INST_FLOATS) plants for this site and tier knobs (may be empty).
    keep_out: (x, y, r) circles left free for props (AC pad)."""
    if site is None or not vt.get('veg_plants'):
        return np.zeros((0, INST_FLOATS), 'f4')
    z = site.ground_z
    cap = int(vt.get('veg_max_plants', 0))
    hx0, hy0, hx1, hy1 = site.house
    cx, cy = (hx0 + hx1) / 2, (hy0 + hy1) / 2
    fronts = yard.view_fronts(site.front)
    tall, used = [], []

    def backness(x, y):     # larger = further behind the house from every view
        return -max((x - cx) * e[0] + (y - cy) * e[1] for e in fronts)
    # 1. shade trees: back yard, crown clear of the roof
    rng = site.rng('shade')
    lx0, ly0, lx1, ly1 = lawn_bounds(site)
    cands = []
    for gx in np.linspace(lx0 + 12 * FT, lx1 - 12 * FT, 11):
        for gy in np.linspace(ly0 + 12 * FT, ly1 - 12 * FT, 11):
            x, y = float(gx + rng.uniform(-3, 3) * FT), float(gy + rng.uniform(-3, 3) * FT)
            if not tall_ok(site, x, y, yard.SHADE_WALL_CLEAR):
                continue
            dh = yard.solid_dist(site, x, y)
            score = backness(x, y) * 0.5 - abs(dh - 30 * FT) * 0.8 + rng.uniform(0, 2 * FT)
            cands.append((score, x, y))
    cands.sort(reverse=True)
    for _s, x, y in cands:
        if sum(1 for r in tall if r[8] == TREE) >= int(vt.get('veg_trees', 0)):
            break
        if _far_from(used, x, y, 24 * FT):
            tall.append(_row(rng, x, y, z, TREE, (0.85, 1.05)))
            used.append((x, y))
    # 2. palms: ring 16-28 ft out, back / side first, spaced
    rng = site.rng('palms')
    want = int(vt.get('veg_palms', 0))
    pc = []
    for k in range(48):
        a = 2 * math.pi * (k + rng.uniform(0.2, 0.8)) / 48
        ex, ey = math.cos(a), math.sin(a)
        # distance from the house box edge along the ray
        tx = (hx1 - cx) / abs(ex) if abs(ex) > 1e-6 else 1e9
        ty = (hy1 - cy) / abs(ey) if abs(ey) > 1e-6 else 1e9
        r = min(tx, ty) + rng.uniform(*PALM_RING_FT) * FT
        x, y = cx + ex * r, cy + ey * r
        if tall_ok(site, x, y):
            pc.append((backness(x, y) + rng.uniform(0, 6 * FT), x, y))
    pc.sort(reverse=True)
    for _s, x, y in pc:
        if sum(1 for r in tall if r[8] == PALM) >= want:
            break
        if _far_from(used, x, y, 12 * FT):
            tall.append(_row(rng, x, y, z, PALM, (0.85, 1.1)))
            used.append((x, y))
    # 3. foundation shrubs (rows), thinned evenly per bed order if over the cap
    shrubs = _shrubs(site, keep_out)
    room = max(0, cap - len(tall)) if cap else len(shrubs)
    if len(shrubs) > room:
        shrubs = shrubs[:room]                 # beds facing the views keep their full rows
    rows = tall + shrubs
    # 4. sparse distant treeline (cards only), High/Ultra, behind and beside the lot
    nt = int(round(int(vt.get('veg_treeline', 0)) * FAR_FRACTION))
    if nt:
        rng = site.rng('treeline')
        tcx, tcy = (lx0 + lx1) / 2, (ly0 + ly1) / 2
        r0 = max(lx1 - lx0, ly1 - ly0) * 0.5 + 40 * FT
        placed, k = 0, 0
        while placed < nt and k < nt * 6:
            a = 2 * math.pi * (k * 0.618034 % 1.0) + rng.uniform(-0.05, 0.05)
            k += 1
            r = r0 + rng.uniform(0, 60) * FT
            x, y = tcx + math.cos(a) * r, tcy + math.sin(a) * r
            if yard.in_front(site.house, x, y, fronts, margin=-20 * FT):
                continue
            sp = PALM if rng.uniform() < 0.25 else TREE
            row = _row(rng, x, y, z, sp, (0.8, 1.2))
            row[8] += TREELINE_SPECIES_FLAG
            rows.append(row)
            placed += 1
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
