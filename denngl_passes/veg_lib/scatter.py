"""Deterministic plant placement around the house footprint (QB).

Input: a veg_common.Site (plan inches, Z up) and the veg_tier() knobs.  Output: a
float32 table, one row per plant (INST_FLOATS):
    x, y, z (plan root), yaw (rad), scale, tint r, g, b, class, seed (0..1), species,
    age (0 young / 1 mature), lean x, lean y (plan radians), width mul, height mul   (QB-15x16)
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
from .meshes import (TREE, PALM, SHRUB, NOMINAL, SABAL, LIVE_OAK, CREPE, HIBISCUS, COONTIE, FIREBUSH,
                     HAWTHORN, CLASS_OF)
from . import yard

INST_FLOATS = 16
BASE_FLOATS = 11                 # x .. species (placement); vary() adds the QB-15x16 columns
SPECIES_COL = 10
AGE_COL, LEAN_COL, WMUL_COL, HMUL_COL = 11, 12, 14, 15
TREELINE_SPECIES_FLAG = 8.0      # species column += 8 for treeline rows (card-only)
FAR_FRACTION = 0.4               # treeline rows actually placed per veg_treeline (60% cut)
PALM_RING_FT = (16.0, 28.0)
# Lot-edge (treeline) clustering (QB-15x17): oaks in stands, palms in groves; palms kept
# out of a band near the walls and preferred on the farther half of the ring.
PALM_NEAR = 40 * FT          # no treeline palms closer than this to a wall
STAND_LEN = (3, 7)           # trees per stand
# QB-15x7 species mix by role (positions and every placement rule unchanged; only the species
# and its scale are chosen per slot):
# * framing trees (shade-tree slots): a slot becomes a live oak when its crown (23 ft radius at
#   scale 1, scale <= 1.0) stays LIVE_OAK_CLEAR from every wall and 12 ft inside the lot, at
#   most half the trees (rounded up); the rest stay the rounder shade tree;
# * tall accents (palm-ring slots): sabal first (Florida's native palm), every third slot the
#   feather palm, and the side-most slot(s) a crepe myrtle (small flowering tree), <= 1 in 3;
# * foundation rows: one species per bed, so rows still match - beds facing the views get
#   Indian hawthorn (stays low under windows), the others cycle firebush / shrub / coontie; on
#   view-facing beds with >= 4 plants each row end is a hibiscus accent set a little further
#   out (HIBISCUS_OUT), its row neighbour dropped so they do not merge; drawn planting beds
#   alternate firebush / coontie.
LIVE_OAK_CLEAR = 28 * FT
LIVE_OAK_LOT_IN = 12 * FT
HIBISCUS_OUT = 30.0             # row end, inches from the wall face (row is yard.BED_ROW_OUT)
SCALE = {TREE: (0.85, 1.05), LIVE_OAK: (0.85, 1.0), PALM: (0.85, 1.1), SABAL: (0.85, 1.1),
         CREPE: (0.85, 1.1), HIBISCUS: (1.05, 1.12), SHRUB: (0.82, 0.9), FIREBUSH: (0.9, 1.0),
         HAWTHORN: (0.7, 0.78), COONTIE: (0.95, 1.1)}
END_SCALE = {SHRUB: (0.98, 1.06), FIREBUSH: (1.05, 1.12), HAWTHORN: (0.8, 0.86), COONTIE: (1.1, 1.2)}
BED_CYCLE = (FIREBUSH, SHRUB, COONTIE)
# QB-15x8 no two shrubs from different beds meeting (house corners, beds that touch): after the
# per-bed rows, beds are walked in the same view-priority order and a shrub closer than
# CROSS_BED_K x (sum of the two canopy radii) to an already kept shrub of another bed is
# shifted along its own row away from it (CROSS_BED_SHIFT steps, staying on its bed run and
# >= 0.6 pitch from its row neighbours), else dropped.  Deterministic (no RNG draw changes).
CROSS_BED_K = 1.25
ACCENT_SOLO = 10 * FT           # one hibiscus accent per house corner: a later bed's row end within
                                # this of an earlier hibiscus stays its own species
CROSS_BED_SHIFT = (6.0, 12.0, 18.0)


def canopy_r(species, scale):
    """Canopy radius (inches) of a shrub-class plant."""
    return 0.5 * NOMINAL[int(species)][0] * float(scale)


def cross_bed_min(sp_a, sc_a, sp_b, sc_b):
    return CROSS_BED_K * (canopy_r(sp_a, sc_a) + canopy_r(sp_b, sc_b))

# per-species tint ranges (multipliers on the texture albedo) - live greens with variety
_TINTS = {
    TREE: ((0.80, 0.90, 0.72), (0.98, 1.02, 0.88)),
    PALM: ((0.92, 0.95, 0.75), (1.08, 1.06, 0.90)),
    SHRUB: ((0.82, 0.92, 0.78), (0.95, 1.02, 0.88)),     # tight range: a planted, matching row
    SABAL: ((0.88, 0.95, 0.80), (1.00, 1.04, 0.90)),
    LIVE_OAK: ((0.72, 0.80, 0.66), (0.85, 0.92, 0.76)),  # darker olive, leathery
    CREPE: ((0.85, 0.95, 0.78), (0.98, 1.04, 0.88)),
    HIBISCUS: ((0.74, 0.90, 0.70), (0.84, 0.98, 0.80)),  # glossy deep green
    COONTIE: ((0.70, 0.85, 0.66), (0.82, 0.95, 0.74)),
    FIREBUSH: ((0.86, 0.86, 0.70), (0.96, 0.95, 0.80)),  # a little red-bronze
    HAWTHORN: ((0.70, 0.82, 0.74), (0.80, 0.90, 0.82)),  # dark blue-green
}


def _row(rng, x, y, z, sp, scale_rng, species=None):
    lo, hi = _TINTS[sp if species is None else species]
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
    if yard.access_dist(site, x, y) < yard.ACCESS_CLEAR + pad:
        return False                           # stairs / deck / porch at a door keep 36 in clear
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


def live_oak_ok(site, x, y):
    """A framing-tree slot that has room for a live oak's crown."""
    if yard.solid_dist(site, x, y) < LIVE_OAK_CLEAR:
        return False
    lx0, ly0, lx1, ly1 = lawn_bounds(site)
    return min(x - lx0, lx1 - x, y - ly0, ly1 - y) >= LIVE_OAK_LOT_IN


def _shrubs(site, keep_out=()):
    """Foundation rows (beds facing the views first) + drawn-bed grids."""
    rng = site.rng('foundation')
    fronts = yard.view_fronts(site.front)

    def pri(b):
        return -max(b.n[0] * e[0] + b.n[1] * e[1] for e in fronts)
    rows = []
    beds = sorted(getattr(site, 'fbeds', ()) or (), key=lambda b: (round(pri(b), 3), b.rect))
    k_other = 0
    owner = []                                       # (bed key, bed or None, its row points, row index)
    hib = []                                         # hibiscus accents placed so far
    for kb, bed in enumerate(beds):
        viewed = pri(bed) < -0.5                       # faces a default view / the street
        if viewed:
            sp = HAWTHORN
        else:
            sp = BED_CYCLE[k_other % len(BED_CYCLE)]
            k_other += 1
        pts = bed.row()
        accent = viewed and len(pts) >= 4
        drop = {1, len(pts) - 2} if accent and len(pts) >= 5 else set()
        for i, (x, y) in enumerate(pts):
            end = i in (0, len(pts) - 1) and len(pts) >= 3
            this, sc = sp, END_SCALE[sp] if end else SCALE[sp]
            o = HIBISCUS_OUT - yard.BED_ROW_OUT
            if accent and end and not any(math.hypot(x + bed.n[0] * o - hx, y + bed.n[1] * o - hy) < ACCENT_SOLO
                                          for hx, hy in hib):
                x, y = x + bed.n[0] * o, y + bed.n[1] * o
                this, sc = HIBISCUS, SCALE[HIBISCUS]
                hib.append((x, y))
            elif i in drop:
                continue
            if any((x - k[0]) ** 2 + (y - k[1]) ** 2
                   < (k[2] + (canopy_r(this, sc[1]) if len(k) > 3 and k[3] else 0.0)) ** 2
                   for k in keep_out):
                continue
            rows.append(_row(rng, x, y, site.ground_z, SHRUB, sc, this))
            owner.append((('f', kb), bed, [None if j in drop else q for j, q in enumerate(pts)], i))
    for k, r in enumerate(site.beds):
        x0, y0, x1, y1 = r
        sp = (FIREBUSH, COONTIE)[k % 2]
        for gx in np.arange(x0 + 15.0, x1 - 14.0, 30.0):
            for gy in np.arange(y0 + 15.0, y1 - 14.0, 30.0):
                rows.append(_row(rng, float(gx), float(gy), site.ground_z, SHRUB, (0.7, 0.85), sp))
                owner.append((('g', k), None, (), -1))
    return _space_across_beds(rows, owner)


def _space_across_beds(rows, owner):
    """QB-15x8 cross-bed minimum spacing (see CROSS_BED_K): keep / shift / drop, in order."""
    kept, keep_own = [], []
    for row, (key, bed, own, idx) in zip(rows, owner):
        x, y = float(row[0]), float(row[1])

        def clash(px, py):
            return next(((kx, ky) for k2, kx, ky, ksp, ksc in keep_own if k2 != key
                         and (px - kx) ** 2 + (py - ky) ** 2 < cross_bed_min(row[10], row[4], ksp, ksc) ** 2), None)
        hit = clash(x, y)
        if hit is not None and bed is not None:
            L = math.hypot(bed.b[0] - bed.a[0], bed.b[1] - bed.a[1])
            tx, ty = (bed.b[0] - bed.a[0]) / max(L, 1e-9), (bed.b[1] - bed.a[1]) / max(L, 1e-9)
            sgn = 1.0 if (x - hit[0]) * tx + (y - hit[1]) * ty >= 0 else -1.0
            for st in CROSS_BED_SHIFT:
                px, py = x + tx * st * sgn, y + ty * st * sgn
                s_ = (px - bed.a[0]) * tx + (py - bed.a[1]) * ty
                if not (yard.BED_TRIM <= s_ <= L - yard.BED_TRIM):
                    break
                # along-row distance to the row neighbours (the row points of the same bed)
                if any(abs(s_ - ((ox - bed.a[0]) * tx + (oy - bed.a[1]) * ty)) < 0.6 * yard.BED_PITCH
                       for j, (ox, oy) in ((j, q) for j, q in enumerate(own) if q is not None) if j != idx):
                    break
                if clash(px, py) is None:
                    row = list(row)
                    row[0], row[1] = px, py
                    hit = None
                    break
        if hit is not None:
            continue                                   # dropped: the earlier (more viewed) bed keeps its shrub
        kept.append(row)
        keep_own.append((key, float(row[0]), float(row[1]), row[10], row[4]))
    return kept


def shrub_beds(site, inst):
    """Bed key per shrub-class row of a place() table (tests): ('f', k) for the k-th
    foundation bed (view-priority order, as in _shrubs) whose row line it sits on, ('g', k)
    for drawn planting bed k, None otherwise."""
    fronts = yard.view_fronts(site.front)
    beds = sorted(getattr(site, 'fbeds', ()) or (), key=lambda b: (round(-max(b.n[0] * e[0] + b.n[1] * e[1]
                                                                             for e in fronts), 3), b.rect))
    out = []
    for row in inst:
        x, y = float(row[0]), float(row[1])
        key = None
        for kb, bd in enumerate(beds):
            L = math.hypot(bd.b[0] - bd.a[0], bd.b[1] - bd.a[1])
            tx, ty = (bd.b[0] - bd.a[0]) / max(L, 1e-9), (bd.b[1] - bd.a[1]) / max(L, 1e-9)
            s_ = (x - bd.a[0]) * tx + (y - bd.a[1]) * ty
            o = (x - bd.a[0]) * bd.n[0] + (y - bd.a[1]) * bd.n[1]
            if -0.5 <= s_ <= L + 0.5 and min(abs(o - yard.BED_ROW_OUT), abs(o - HIBISCUS_OUT)) < 0.5:
                key = ('f', kb)
                break
        if key is None:
            key = next((('g', k) for k, r in enumerate(site.beds) if r[0] <= x <= r[2] and r[1] <= y <= r[3]), None)
        out.append(key)
    return out


def place(site, vt, keep_out=()) -> np.ndarray:
    """-> float32 (n, INST_FLOATS) plants for this site and tier knobs (may be empty).
    keep_out: (x, y, r) circles left free for props (AC pad); (x, y, r, True) also keeps the
    shrub's canopy outside r (QB-A23: AC service clearance)."""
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
    n_trees = int(vt.get('veg_trees', 0))
    oaks = 0
    for _s, x, y in cands:
        if sum(1 for r in tall if r[8] == TREE) >= n_trees:
            break
        if _far_from(used, x, y, 24 * FT):
            sp = TREE
            if oaks < (n_trees + 1) // 2 and live_oak_ok(site, x, y):
                sp, oaks = LIVE_OAK, oaks + 1
            tall.append(_row(rng, x, y, z, TREE, SCALE[sp], sp))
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
    picked = []
    for _s, x, y in pc:
        if len(picked) >= want:
            break
        if _far_from(used, x, y, 12 * FT):
            picked.append((x, y))
            used.append((x, y))
    # side-most slots (least behind the house) -> crepe myrtle, <= 1 in 3; the rest sabal /
    # feather palm (every third)
    n_crepe = len(picked) // 3
    side = sorted(range(len(picked)), key=lambda i: backness(*picked[i]))[:n_crepe]
    k_palm = 0
    for i, (x, y) in enumerate(picked):
        if i in side:
            sp = CREPE
        else:
            sp = PALM if k_palm % 3 == 2 else SABAL
            k_palm += 1
        tall.append(_row(rng, x, y, z, PALM, SCALE[sp], sp))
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
            species = (SABAL if rng.uniform() < 0.7 else PALM) if sp == PALM else (LIVE_OAK if rng.uniform() < 0.5 else TREE)
            row = _row(rng, x, y, z, sp, (0.8, 1.2), species)
            row[8] += TREELINE_SPECIES_FLAG
            rows.append(row)
            placed += 1
        # species only (positions / yaw / scale already drawn, so the placement RNG
        # stream and every spacing rule stay what they were)
        if placed:
            _cluster_treeline(rows[-placed:], site)
    regional(rows, getattr(site, 'region', None))
    return vary(np.asarray(rows, 'f4').reshape(-1, BASE_FLOATS), site)


def regional(rows, region):
    """QB-5b A23 palms by region: swap each placed row's species (and its class / tint) to the
    one used in `region` (veg_lib.region.SWAP), in place.  Positions, yaw, scale and every RNG
    draw are untouched; the tint keeps its place inside the new species' range.  Subtropical /
    None (no hints) leaves the rows exactly as placed."""
    from .region import swap_species, DEFAULT_REGION
    if (region or DEFAULT_REGION) == 'subtropical':
        return rows
    for row in rows:
        tl = row[8] >= TREELINE_SPECIES_FLAG
        old = int(row[10])
        new = swap_species(old, region, treeline=tl)
        if new == old:
            continue
        (lo0, hi0), (lo1, hi1) = _TINTS[old], _TINTS[new]
        for c in range(3):
            span = float(hi0[c] - lo0[c])
            f = (float(row[5 + c]) - float(lo0[c])) / span if abs(span) > 1e-9 else 0.5
            row[5 + c] = float(lo1[c]) + min(1.0, max(0.0, f)) * float(hi1[c] - lo1[c])
        row[10] = float(new)
        row[8] = float(CLASS_OF[new]) + (TREELINE_SPECIES_FLAG if tl else 0.0)
    return rows


# -- plan-drawn plants (owner t803u: no stacked-prism shrubs) ---------------------------------------
# A tree / shrub fixture the user drew in the plan is drawn with the same veg assets as the yard's
# own planting (dome shrub / hawthorn / firebush, shade tree / live oak, sabal / palm), at the
# fixture's footprint, rooted on the real ground.  Hedge rows get one plant per footprint width.
PLAN_SHRUBS = (SHRUB, HAWTHORN, FIREBUSH)
PLAN_CANOPY = 0.92              # canopy diameter / fixture footprint (the 36 in door clearance keeps)


def plan_plant_rows(site, vt=None):
    """(n, INST_FLOATS) rows for site.plants (empty when none / foliage off)."""
    recs = list(getattr(site, 'plants', None) or []) if site is not None else []
    if not recs or (vt is not None and not vt.get('veg_plants', True)):
        return np.zeros((0, INST_FLOATS), 'f4')
    rows = []
    for rec in recs:
        p = rec['pts']
        c0, c1, c3 = np.asarray(p[0], 'f8'), np.asarray(p[1], 'f8'), np.asarray(p[3], 'f8')
        eu, ev = c1 - c0, c3 - c0
        w, h = float(rec['w']), float(rec['h'])
        ctr = c0 + 0.5 * eu + 0.5 * ev
        z = float(site.ground_z) if int(rec.get('story', 1)) <= 1 else float(rec.get('z', 0.0))
        kind = rec.get('kind', 'shrub')
        u = float(pos_hash(ctr[0], ctr[1], 0x91A7))
        blob = str(rec.get('blob', ''))
        if kind == 'palm':
            sp = SABAL if u < 0.6 else PALM
            reach = max(w, h)
            spots = [(0.5, 0.5, reach)]
            lo_s, hi_s = 0.3, 1.25
        elif kind == 'tree':
            sp = LIVE_OAK if (u < 0.35 and max(w, h) > 18 * FT) else TREE
            spots = [(0.5, 0.5, max(w, h))]
            lo_s, hi_s = 0.3, 1.3
        else:
            sp = COONTIE if ('grass' in blob or 'vine' in blob) else PLAN_SHRUBS[int(u * 3) % 3]
            short, long_ = min(w, h), max(w, h)
            spots = []
            if long_ > short * 2.2:
                n = max(2, min(8, int(long_ / max(short, 18.0))))
                for i in range(n):
                    t = (i + 0.5) / n
                    spots.append((t, 0.5, short) if w >= h else (0.5, t, short))
            else:
                spots = [(0.5, 0.5, long_ if long_ < short * 1.3 else short)]
            lo_s, hi_s = 0.3, 2.6
        nom = NOMINAL[sp][0]
        rng = site.rng('plan%d' % (int(ctr[0] * 8) ^ int(ctr[1] * 8)))
        for fu, fv, size in spots:
            q = c0 + fu * eu + fv * ev
            d = float(size) * (PLAN_CANOPY if kind == 'shrub' else 1.0)
            scale = min(hi_s, max(lo_s, d / nom))
            rows.append(_row(rng, float(q[0]), float(q[1]), z, CLASS_OF[sp], (scale, scale), sp))
    if not rows:
        return np.zeros((0, INST_FLOATS), 'f4')
    return vary(np.asarray(rows, 'f4').reshape(-1, BASE_FLOATS), site)


# -- QB-15x16 per-instance variation ---------------------------------------------------------
# Trees looked uniform.  Every plant now gets its own age, proportions, lean and hue on top of
# the placement's yaw / scale / tint.  All of it is a hash of the instance's plan position
# (no draw from the placement RNG streams, so positions, species and every R0-R6 rule are
# exactly what they were) and of the house rects (lean direction), so frames and tests are
# stable and it works on any structure.  Ranges (tests read these tables):
# * age mix (trees, palms, crepe, treeline): YOUNG_FRAC of each group by hash rank is young,
#   at least one young and one mature in any group of 2+; young plants are AGE_SCALE smaller
#   and slimmer (YOUNG_W / YOUNG_H), mature ones MATURE_W / MATURE_H (width <= 1: a crown never
#   gets wider than the placement rules sized it for);
# * lean (radians, top tilts away from the house +- LEAN_SPREAD): LEAN[kind];
# * hue: rotation about grey by +- HUE_DEG[kind] degrees, then the age tone (young fresher
#   yellow-green, mature deeper), channels clamped to TINT_CLAMP;
# * foundation shrubs: hue only (a planted row stays matched; scale and spacing untouched).
YOUNG_FRAC = 0.35
AGE_SCALE = (0.55, 0.75)
YOUNG_W, YOUNG_H = (0.80, 0.90), (1.00, 1.10)
MATURE_W, MATURE_H = (0.92, 1.00), (0.95, 1.06)
LEAN = {'tree': (0.0, math.radians(4.0)), 'palm': (math.radians(2.0), math.radians(10.0)),
        'crepe': (0.0, math.radians(5.0)), 'shrub': (0.0, 0.0)}
LEAN_SPREAD = math.radians(50.0)
HUE_DEG = {'tree': 10.0, 'palm': 8.0, 'crepe': 8.0, 'shrub': 4.0}
AGE_TONE = {0: (1.06, 1.08, 0.94), 1: (0.96, 0.97, 1.0)}
TINT_CLAMP = (0.45, 1.3)
_KIND = {TREE: 'tree', LIVE_OAK: 'tree', PALM: 'palm', SABAL: 'palm', CREPE: 'crepe'}


def kind_of(species):
    return _KIND.get(int(species), 'shrub')         # species column (the treeline flag is on class)


def pos_hash(x, y, salt):
    """Uniform [0, 1) per plan position (1/8 in grid) and salt: splitmix64 of the quantized
    coordinates.  Vectorized; the same plant gets the same numbers on every run."""
    qx = np.round(np.asarray(x, 'f8') * 8.0).astype(np.int64).astype(np.uint64)
    qy = np.round(np.asarray(y, 'f8') * 8.0).astype(np.int64).astype(np.uint64)
    with np.errstate(over='ignore'):
        h = qx * np.uint64(0x9E3779B97F4A7C15) ^ (qy + np.uint64(0x632BE59BD9B4E019)) * np.uint64(0xBF58476D1CE4E5B9)
        h ^= np.uint64(int(salt) & 0xFFFFFFFF) * np.uint64(0x94D049BB133111EB)
        h ^= h >> np.uint64(30)
        h *= np.uint64(0xBF58476D1CE4E5B9)
        h ^= h >> np.uint64(27)
        h *= np.uint64(0x94D049BB133111EB)
        h ^= h >> np.uint64(31)
    return (h >> np.uint64(11)).astype('f8') / float(1 << 53)


def _hue_rotate(rgb, deg):
    """Rotate tints about the grey axis (luminance-neutral hue shift), rows of rgb."""
    a = np.radians(deg)[:, None]
    k = np.full(3, 1.0 / math.sqrt(3.0))
    c, s = np.cos(a), np.sin(a)
    return rgb * c + np.cross(k, rgb) * s + k * (rgb @ k)[:, None] * (1.0 - c)


def _cluster_treeline(rows, site):
    """Overwrite treeline species with plan-seeded stands (oaks together, palms
    together).  Positions, yaw and scale are left alone.  Palms are kept out of
    PALM_NEAR of any wall and off the nearer half of the ring."""
    n = len(rows)
    if n == 0:
        return
    P = np.array([[r[0], r[1]] for r in rows], 'f8')
    cx, cy = float(P[:, 0].mean()), float(P[:, 1].mean())
    order = np.argsort(np.arctan2(P[:, 1] - cy, P[:, 0] - cx), kind='stable')
    dist = np.array([yard.solid_dist(site, float(x), float(y)) for x, y in P], 'f8')
    far_cut = float(np.median(dist)) if n else 0.0
    # walk the ring, start a new stand every STAND_LEN trees (length hashed from
    # the first member's position + the plan seed, so any structure is stable)
    typ = np.empty(n, 'i4')   # 0 oak, 1 shade, 2 palm grove; indexed in `order` space
    i = 0
    while i < n:
        oi = int(order[i])
        u = float(pos_hash(P[oi, 0], P[oi, 1], 0xC1A5 ^ (site.seed & 0xFFFFFFFF)))
        lo, hi = STAND_LEN
        length = lo + int(u * (hi - lo + 1))
        left = n - i
        if left - length < lo:
            length = left
        length = max(1, min(length, left))
        v = float(pos_hash(P[oi, 0], P[oi, 1], 0x5EED ^ (site.seed & 0xFFFFFFFF)))
        kind = int(v * 3)                                        # 0, 1 or 2
        # palms only on the farther half and outside PALM_NEAR; otherwise a tree stand
        stand_d = float(np.median(dist[order[i:i + length]]))
        if kind == 2 and (stand_d < far_cut or stand_d < PALM_NEAR):
            kind = 0 if v < 0.5 else 1
        typ[i:i + length] = kind
        i += length
    # treeline oaks sit outside the lot, so live_oak_ok (which wants 12 ft of
    # lawn inside the lot line) does not apply; they already have the room.
    def _stands():
        s = [0] + [k for k in range(1, n) if typ[k] != typ[k - 1]]
        s.append(n)
        return list(zip(s[:-1], s[1:]))

    def _paint(kind, prefer_far):
        """Flip one existing stand (or a far/near third of a single stand)."""
        lo, hi = STAND_LEN
        blocks = _stands()
        if len(blocks) == 1:
            a, b = 0, n
            ranked = np.argsort((-1 if prefer_far else 1) * dist[order], kind='stable')
            start = int(ranked[0])
            length = min(hi, max(lo, n // 3))
            typ[(start + np.arange(length)) % n] = kind
            return
        key = lambda ab: float(np.median(dist[order[ab[0]:ab[1]]])) * (1 if prefer_far else -1)
        # do not wipe the only stand of the other reserved kind
        reserved = 2 if kind == 0 else 0
        choices = [ab for ab in blocks if typ[ab[0]] != reserved or
                   sum(1 for u, v in blocks if typ[u] == reserved) > 1]
        a, b = max(choices or blocks, key=key)
        typ[a:b] = kind

    if n >= 6 and not np.any(typ == 2):
        _paint(2, True)
    if n >= 6 and not np.any(typ == 0):
        _paint(0, False)
    for k, oi in enumerate(order):
        r = rows[int(oi)]
        x, y = float(r[0]), float(r[1])
        kind = int(typ[k])
        if kind == 2 and dist[int(oi)] < PALM_NEAR:
            kind = 0
        if kind == 2:
            sp, cls = (PALM if float(pos_hash(x, y, 0x5ABA)) < 0.3 else SABAL), PALM
        elif kind == 0:
            sp, cls = LIVE_OAK, TREE
        else:
            sp, cls = TREE, TREE
        r[8] = float(cls) + TREELINE_SPECIES_FLAG
        r[10] = float(sp)
        lo, hi = _TINTS[sp]
        r[5] = lo[0] + (hi[0] - lo[0]) * float(pos_hash(x, y, 0x71))
        r[6] = lo[1] + (hi[1] - lo[1]) * float(pos_hash(x, y, 0x72))
        r[7] = lo[2] + (hi[2] - lo[2]) * float(pos_hash(x, y, 0x73))


def cluster_stats(inst, site=None):
    """Stand counts and neighbour agreement for the far treeline (report / tests)."""
    if inst is None or len(inst) == 0:
        return {'n': 0, 'stands': 0, 'agree': 1.0, 'palm_near': 0, 'kinds': {}}
    from .meshes import SPECIES
    tl = inst[:, 8] >= TREELINE_SPECIES_FLAG
    rows = inst[tl]
    n = len(rows)
    if n == 0:
        return {'n': 0, 'stands': 0, 'agree': 1.0, 'palm_near': 0, 'kinds': {}}
    P = rows[:, :2].astype('f8')
    kind = np.array([kind_of(s) for s in rows[:, SPECIES_COL]])  # tree / palm / ...
    # map live oak vs shade tree separately for stand counts
    sp = rows[:, SPECIES_COL].astype(int)
    label = np.where(sp == LIVE_OAK, 'oak', np.where(np.isin(sp, (PALM, SABAL)), 'palm', 'tree'))
    cx, cy = float(P[:, 0].mean()), float(P[:, 1].mean())
    order = np.argsort(np.arctan2(P[:, 1] - cy, P[:, 0] - cx), kind='stable')
    lab = label[order]
    stands = 1 + int(np.sum(lab[1:] != lab[:-1]))
    if n > 1 and lab[0] == lab[-1] and stands > 1:
        stands -= 1
    agree = 1.0 if n < 2 else float(np.mean(lab[np.r_[0:n]] == lab[np.r_[1:n, 0]]))
    palm_near = 0
    if site is not None:
        palm_near = int(sum(yard.solid_dist(site, float(r[0]), float(r[1])) < PALM_NEAR
                            for r in rows[np.isin(sp, (PALM, SABAL))]))
    kinds = {k: int(np.sum(label == k)) for k in ('oak', 'tree', 'palm')}
    return {'n': n, 'stands': stands, 'agree': agree, 'palm_near': palm_near, 'kinds': kinds}


def vary(base, site=None):
    """(n, BASE_FLOATS) placement rows -> (n, INST_FLOATS) with the QB-15x16 variation."""
    n = len(base)
    out = np.zeros((n, INST_FLOATS), 'f4')
    out[:, :BASE_FLOATS] = base
    out[:, AGE_COL] = 1.0
    out[:, WMUL_COL] = out[:, HMUL_COL] = 1.0
    if not n:
        return out
    x, y = base[:, 0].astype('f8'), base[:, 1].astype('f8')
    kinds = np.array([kind_of(s) for s in base[:, SPECIES_COL]])
    tl = base[:, 8] >= TREELINE_SPECIES_FLAG
    u = {k: pos_hash(x, y, i + 1) for i, k in enumerate(('age', 's', 'w', 'h', 'la', 'ld', 'hue'))}
    tall = kinds != 'shrub'
    # age mix by hash rank, per group (near tall plants, treeline): >= 1 young and >= 1 mature
    for grp in (tall & ~tl, tall & tl):
        idx = np.nonzero(grp)[0]
        if len(idx) < 2:
            continue
        ny = min(max(int(round(YOUNG_FRAC * len(idx))), 1), len(idx) - 1)
        young = idx[np.argsort(u['age'][idx], kind='stable')[:ny]]
        out[young, AGE_COL] = 0.0
    yg = tall & (out[:, AGE_COL] < 0.5)
    mt = tall & ~yg
    lerp = lambda r, t: r[0] + (r[1] - r[0]) * t
    out[yg, 4] *= lerp(AGE_SCALE, u['s'][yg])
    out[yg, WMUL_COL] = lerp(YOUNG_W, u['w'][yg])
    out[yg, HMUL_COL] = lerp(YOUNG_H, u['h'][yg])
    out[mt, WMUL_COL] = lerp(MATURE_W, u['w'][mt])
    out[mt, HMUL_COL] = lerp(MATURE_H, u['h'][mt])
    # lean: away from the house centre (plan geometry) +- LEAN_SPREAD
    if site is not None and getattr(site, 'house', None):
        hx0, hy0, hx1, hy1 = site.house
        cx, cy = (hx0 + hx1) / 2.0, (hy0 + hy1) / 2.0
    else:
        cx, cy = float(x.mean()), float(y.mean())
    away = np.arctan2(y - cy, x - cx) + (u['ld'] * 2.0 - 1.0) * LEAN_SPREAD
    lo = np.array([LEAN[k][0] for k in kinds])
    hi = np.array([LEAN[k][1] for k in kinds])
    amt = lo + (hi - lo) * u['la']
    out[:, LEAN_COL] = np.cos(away) * amt
    out[:, LEAN_COL + 1] = np.sin(away) * amt
    # hue + age tone on the tint
    hue = np.array([HUE_DEG[k] for k in kinds]) * (u['hue'] * 2.0 - 1.0)
    rgb = _hue_rotate(base[:, 5:8].astype('f8'), hue)
    tone = np.where(tall[:, None], np.where(yg[:, None], AGE_TONE[0], AGE_TONE[1]), 1.0)
    out[:, 5:8] = np.clip(rgb * tone, *TINT_CLAMP)
    return out


def full(inst):
    """Rows with fewer than INST_FLOATS columns (older callers / hand-built tables) padded with
    the neutral variation (mature, upright, unit proportions)."""
    inst = np.asarray(inst, 'f4')
    if inst.ndim == 2 and inst.shape[1] >= INST_FLOATS:
        return inst
    out = np.zeros((len(inst), INST_FLOATS), 'f4')
    out[:, :inst.shape[1]] = inst
    out[:, AGE_COL] = 1.0
    out[:, WMUL_COL] = out[:, HMUL_COL] = 1.0
    return out


def bounds_radius(inst):
    """Bounding-sphere radius per row (inches), proportions and lean included."""
    inst = full(inst)
    sp = inst[:, SPECIES_COL].astype(int)
    w = np.array([max(NOMINAL[s]) for s in sorted(NOMINAL)], 'f4')
    prop = np.maximum(inst[:, WMUL_COL], inst[:, HMUL_COL])
    lean = 1.0 + np.hypot(inst[:, LEAN_COL], inst[:, LEAN_COL + 1])
    return w[np.clip(sp, 0, len(w) - 1) % len(w)] * inst[:, 4] * 0.6 * prop * lean


def counts(inst):
    from .meshes import SPECIES
    sp = inst[:, 8]
    near = sp < TREELINE_SPECIES_FLAG
    out = {'shade_tree': int(np.sum(sp == TREE)), 'palm': int(np.sum(sp == PALM)),
           'shrub': int(np.sum(sp == SHRUB)), 'treeline': int(np.sum(~near))}
    # by species (near plants only; 'shade_tree' / 'palm' / 'shrub' above are the role classes)
    out['species'] = {SPECIES[int(s)]: int(np.sum(near & (inst[:, SPECIES_COL] == s)))
                      for s in sorted(set(inst[near, SPECIES_COL].astype(int).tolist()))} if len(inst) else {}
    return out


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
