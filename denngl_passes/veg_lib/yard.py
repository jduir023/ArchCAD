"""Yard layout rules (QB, qb-rend-veg): foundation beds, tree keep-outs, view fronts.

Pure CPU and runtime only, and no RNG: the bed layout is plain geometry from the lawn's
footprint rects (CP's lawn ScatterSpec params['exclude_rects'], or the same rects
derived from the scene meshes the way frame_view._lawn does). So the grass-breakup
mask (built from the spec alone inside CP's GrassField) and the shrubs and mulch (built
from the scene) always agree on where the beds are.

Rules (CQ realism critique, 6:09 PM CT):
* Beds: 42 in deep mulch strips along every exterior wall run with open ground in front
  of it. Every 2 ft, an 8 ft probe must not hit the drive, a slab, a deck or a wall, and a
  120 ft ray must not meet another wall (otherwise the face is interior). Runs shorter than 6 ft are dropped. Each bed gets one tidy row of shrubs 20 in out
  at a 36 in pitch.
* Keep-out for trees and palms: nothing in front of the house as seen from the default
  views (Front az 0, Corner az 0.85, the viewer3d convention) or from the street side
  (Site.front). Nothing within 15 ft of a wall.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

FT = 12.0
BED_DEPTH = 42.0            # wall face -> mulch edge
BED_ROW_OUT = 20.0          # shrub row, from the wall face
BED_PITCH = 36.0            # shrub spacing along the row
BED_TRIM = 6.0              # bed ends stop short of corners / gaps
BED_MIN = 6 * FT
SEG = 24.0                  # wall probe step
PROBE = 8 * FT              # open ground in front of a wall face (no drive / slab / deck / wall)
OUTSIDE = 120 * FT          # an exterior face sees no other wall along this ray (interior faces do)
TREE_WALL_CLEAR = 15 * FT   # trees and palms: trunk at least this far from any wall
SHADE_WALL_CLEAR = 22 * FT  # shade tree crown clear of the roof
# default camera azimuths (viewer3d CAMERA_VIEWS 'Front' = 0.0, DennGL fits 'Corner' at 0.85):
# camera forward in plan = (sin az, cos az), so the camera stands at -(sin az, cos az).
DEFAULT_VIEW_AZ = (0.0, 0.85)


@dataclass
class YWall:
    a: tuple
    b: tuple
    n: tuple
    open: tuple             # per SEG segment: open lawn in front

    @property
    def length(self):
        return math.hypot(self.b[0] - self.a[0], self.b[1] - self.a[1])


@dataclass
class Bed:
    rect: tuple             # x0, y0, x1, y1 (plan in)
    a: tuple                # run start on the wall face
    b: tuple                # run end
    n: tuple                # outward normal (away from the wall)
    poly: tuple | None = None   # oriented bed (angled wall): 4 plan corners; rect is its AABB

    def row(self, pitch=BED_PITCH, out=BED_ROW_OUT):
        """Shrub points along the bed, centred, evenly pitched."""
        L = math.hypot(self.b[0] - self.a[0], self.b[1] - self.a[1])
        k = max(1, int((L - 12.0) // pitch) + 1)
        span = (k - 1) * pitch
        s0 = (L - span) / 2
        t = ((self.b[0] - self.a[0]) / max(L, 1e-9), (self.b[1] - self.a[1]) / max(L, 1e-9))
        return [(self.a[0] + t[0] * (s0 + i * pitch) + self.n[0] * out,
                 self.a[1] + t[1] * (s0 + i * pitch) + self.n[1] * out) for i in range(k)]


def _seg_hits_rect(p, q, r, pad=0.0):
    x0, y0, x1, y1 = r[0] - pad, r[1] - pad, r[2] + pad, r[3] + pad
    t0, t1 = 0.0, 1.0
    d = (q[0] - p[0], q[1] - p[1])
    for k, (lo, hi) in enumerate(((x0, x1), (y0, y1))):
        if abs(d[k]) < 1e-9:
            if p[k] < lo or p[k] > hi:
                return False
            continue
        a, b = (lo - p[k]) / d[k], (hi - p[k]) / d[k]
        if a > b:
            a, b = b, a
        t0, t1 = max(t0, a), min(t1, b)
        if t0 > t1:
            return False
    return True


GROUND_SLAB = 100 * FT          # flat meshes wider than this both ways are ground, not a footprint
DOOR_MIN_H = 70.0               # a door leaf (doorpaint opening) is at least this tall
PAVED_MAX = 12.0                # a blocker within this of grade (top and thickness) is paving
SOLID_MIN = 96.0                # a house block at least 8 ft both ways = four exterior walls


ACCESS_PARTS = ('door_access', 'door_awning')   # stairs / landing / deck / porch / awning at a door
ACCESS_CLEAR = 36.0                             # props, plants and the meter keep this far off them


def access_rects(meshes):
    """Plan rects of each door's stairs / deck / porch / awning (scene parts door_access and
    door_awning): the vertices of those meshes, joined when within ~60 in, one bbox per cluster."""
    pts = []
    for m in meshes or []:
        if getattr(m, 'pick_only', False) or str(getattr(m, 'part', '') or '').lower() not in ACCESS_PARTS:
            continue
        v = np.asarray(m.verts, 'f8')[:, :3]
        if not len(v):
            continue
        p2 = np.column_stack((v[:, 0], __import__('quick_frame').plan_y_np(v[:, 2])))
        pts.append(p2)
        idx = np.asarray(getattr(m, 'index', None) if getattr(m, 'index', None) is not None else [], 'i8')
        idx = idx[:len(idx) // 3 * 3].reshape(-1, 3) if len(idx) else np.zeros((0, 3), 'i8')
        for ia, ib, ic in idx:                 # fill each triangle so a big deck is one cluster
            a, b, c = p2[ia], p2[ib], p2[ic]
            n = int(min(12, math.ceil(max(np.hypot(*(b - a)), np.hypot(*(c - b)), np.hypot(*(a - c))) / 30.0)))
            if n > 1:
                for i in range(n + 1):
                    for j in range(n + 1 - i):
                        pts.append((a + (b - a) * i / n + (c - a) * j / n)[None, :])
    if not pts:
        return []
    P = np.vstack(pts)
    cell = 60.0
    keys = np.floor(P / cell).astype(int)
    cells = {}
    for i, (kx, ky) in enumerate(map(tuple, keys)):
        cells.setdefault((kx, ky), []).append(i)
    parent = {c: c for c in cells}

    def find(c):
        while parent[c] != c:
            parent[c] = parent[parent[c]]
            c = parent[c]
        return c
    for (kx, ky) in list(cells):
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                n = (kx + dx, ky + dy)
                if n in cells:
                    parent[find(n)] = find((kx, ky))
    groups = {}
    for c, idx in cells.items():
        groups.setdefault(find(c), []).extend(idx)
    out = []
    for idx in groups.values():
        q = P[idx]
        out.append((float(q[:, 0].min()), float(q[:, 1].min()), float(q[:, 0].max()), float(q[:, 1].max())))
    return sorted(out)


def site_access(site):
    a = getattr(site, 'access', None)
    if a:
        return [tuple(r) for r in a]
    lay = getattr(site, 'layout', None) or {}
    return [tuple(r) for r in lay.get('access') or []]


def access_dist(site, x, y):
    """Distance from a plan point to the nearest door access (1e9 when there is none)."""
    return min([rect_dist(x, y, r) for r in site_access(site)] or [1e9])


def access_keepouts(site, clear=ACCESS_CLEAR, step=24.0):
    """[(x, y, radius)] circles that tile every door access grown by ``clear``: the shrub
    scatter keeps off them."""
    out = []
    for x0, y0, x1, y1 in site_access(site):
        x0, y0, x1, y1 = x0 - clear, y0 - clear, x1 + clear, y1 + clear
        nx = max(1, int(math.ceil((x1 - x0) / step)))
        ny = max(1, int(math.ceil((y1 - y0) / step)))
        for i in range(nx + 1):
            for j in range(ny + 1):
                out.append((x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny, step * 0.75))
    return out


def footprint_rects(spec=None, meshes=None, ground_z=0.0):
    """Plan rects of everything that reaches the lawn: the lawn spec's exclude_rects, else
    the scene meshes (bounds + 2 in, like CP's frame_view._lawn)."""
    if spec is not None:
        params = (spec.get('params') if isinstance(spec, dict) else getattr(spec, 'params', None)) or {}
        ex = params.get('exclude_rects') if isinstance(params, dict) else None
        if ex is not None and len(np.asarray(ex).reshape(-1)):
            return [tuple(float(v) for v in r) for r in np.asarray(ex, 'f8').reshape(-1, 4)]
    out = []
    for m in meshes or []:
        if getattr(m, 'pick_only', False):
            continue
        lo, hi = m.bmin, m.bmax
        if float(lo[1]) > ground_z + 30.0:
            continue
        if (float(hi[1]) - float(lo[1]) < 24.0 and float(hi[0]) - float(lo[0]) > GROUND_SLAB
                and float(hi[2]) - float(lo[2]) > GROUND_SLAB):
            continue                                  # a ground slab / terrain quad, not a footprint
        out.append(__import__('quick_frame').plan_rect(lo, hi, 2.0))
    return out


def _thin_faces(rects):
    """Both faces of every thin rect (a wall item), colinear touching runs merged."""
    faces = {}
    for r in rects:
        w, d = r[2] - r[0], r[3] - r[1]
        if not _thin(r):
            continue
        if w >= d:
            for s, y in ((-1.0, r[1]), (1.0, r[3])):
                faces.setdefault(('y', s, round(y)), []).append((r[0], r[2]))
        else:
            for s, x in ((-1.0, r[0]), (1.0, r[2])):
                faces.setdefault(('x', s, round(x)), []).append((r[1], r[3]))
    out = []
    for (ax, s, c), spans in sorted(faces.items()):
        spans.sort()
        cur = list(spans[0])
        merged = []
        for lo, hi in spans[1:]:
            if lo <= cur[1] + 4.0:
                cur[1] = max(cur[1], hi)
            else:
                merged.append(cur)
                cur = [lo, hi]
        merged.append(cur)
        for lo, hi in merged:
            if ax == 'y':
                out.append(((lo, float(c)), (hi, float(c)), (0.0, s)))
            else:
                out.append(((float(c), lo), (float(c), hi), (s, 0.0)))
    return out


def _thin(r):
    w, d = r[2] - r[0], r[3] - r[1]
    return min(w, d) < 16.0 and max(w, d) >= 48.0


def yard_walls(rects, polys=()):
    """Exterior wall faces (open lawn in front), with a per-segment open flag.  `polys` =
    angled wall polygons: they close the probe and the outside ray like the thin walls."""
    walls = [r for r in rects if _thin(r)]
    out = []
    for a, b, n in _thin_faces(rects):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        k = max(1, int(L // SEG))
        flags = []
        for i in range(k):
            t = (i + 0.5) / k
            m = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            p = (m[0] + n[0] * 3.0, m[1] + n[1] * 3.0)
            q = (m[0] + n[0] * PROBE, m[1] + n[1] * PROBE)
            far = (m[0] + n[0] * OUTSIDE, m[1] + n[1] * OUTSIDE)
            flags.append(not any(_seg_hits_rect(p, q, r, pad=-0.5) for r in rects)
                         and not any(_seg_hits_rect(p, far, r, pad=-0.5) for r in walls)
                         and not any(_ray_hits_poly(p, far, P) for P in polys))
        if any(flags):
            out.append(YWall(a, b, n, tuple(flags)))
    return out


def solid_walls(solids, rects, own=False, polys=(), backing=None):
    """Exterior faces of solid house blocks (massing boxes, not wall items): the four sides of
    every rect >= SOLID_MIN both ways, open where the first PROBE of lawn is clear of the
    other footprints (a drive or slab on that side closes it)."""
    out = []
    for h in solids:
        if min(h[2] - h[0], h[3] - h[1]) < SOLID_MIN:
            continue
        x0, y0, x1, y1 = (float(v) for v in h[:4])
        for a, b, n in (((x0, y0), (x1, y0), (0.0, -1.0)), ((x1, y0), (x1, y1), (1.0, 0.0)),
                        ((x1, y1), (x0, y1), (0.0, 1.0)), ((x0, y1), (x0, y0), (-1.0, 0.0))):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            k = max(1, int(L // SEG))
            flags = []
            for i in range(k):
                t = (i + 0.5) / k
                m = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                p = (m[0] + n[0] * 6.0, m[1] + n[1] * 6.0)   # past a flush slab lip (+2 in pad)
                q = (m[0] + n[0] * PROBE, m[1] + n[1] * PROBE)
                far = (m[0] + n[0] * OUTSIDE, m[1] + n[1] * OUTSIDE)
                flags.append(not any(_seg_hits_rect(p, q, r, pad=-0.5) for r in rects
                                     if not (own and tuple(r[:4]) == (x0, y0, x1, y1)))
                             and not any(_ray_hits_poly(p, far, P) for P in polys)
                             and (backing is None or backing(m)))
            if any(flags):
                out.append(YWall(a, b, n, tuple(flags)))
    return out


def _in_poly(x, y, poly):
    inside, j = False, len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def foundation_beds(rects, lawn=None, solids=()):
    """Mulch beds along the open runs of every exterior wall (see the module doc); `solids` =
    solid house blocks whose sides count as walls too (see solid_walls).  Mesh-bounds
    fallback for scenes without plan items (see layout_beds)."""
    return _beds_from(yard_walls(rects) + solid_walls(solids, rects), lawn)


def _beds_from(walls, lawn=None):
    beds = []
    for w in walls:
        L = w.length
        k = len(w.open)
        seg = L / k
        t = ((w.b[0] - w.a[0]) / L, (w.b[1] - w.a[1]) / L)
        i = 0
        while i < k:
            if not w.open[i]:
                i += 1
                continue
            j = i
            while j + 1 < k and w.open[j + 1]:
                j += 1
            s0, s1 = i * seg + BED_TRIM, (j + 1) * seg - BED_TRIM
            i = j + 1
            if s1 - s0 < BED_MIN:
                continue
            a = (w.a[0] + t[0] * s0, w.a[1] + t[1] * s0)
            b = (w.a[0] + t[0] * s1, w.a[1] + t[1] * s1)
            o = (w.n[0] * BED_DEPTH, w.n[1] * BED_DEPTH)
            xs = (a[0], b[0], a[0] + o[0], b[0] + o[0])
            ys = (a[1], b[1], a[1] + o[1], b[1] + o[1])
            rect = (min(xs), min(ys), max(xs), max(ys))
            if lawn is not None and len(lawn) >= 3 and not all(
                    _in_poly(x, y, lawn) for x, y in ((rect[0], rect[1]), (rect[2], rect[1]), (rect[2], rect[3]), (rect[0], rect[3]))):
                continue
            if any(_overlap(rect, o.rect) > 0.4 for o in beds):
                continue                              # same run seen as a wall item and a solid side
            beds.append(Bed(rect, a, b, w.n))
    return beds


def _overlap(r, o):
    """Intersection area / the smaller rect's area."""
    w = min(r[2], o[2]) - max(r[0], o[0])
    h = min(r[3], o[3]) - max(r[1], o[1])
    if w <= 0 or h <= 0:
        return 0.0
    small = min((r[2] - r[0]) * (r[3] - r[1]), (o[2] - o[0]) * (o[3] - o[1])) or 1.0
    return w * h / small


def view_fronts(site_front=(0.0, -1.0)):
    """Unit plan vectors from the house toward each default camera, plus the street."""
    out = [(-math.sin(az), -math.cos(az)) for az in DEFAULT_VIEW_AZ]
    f = tuple(float(v) for v in site_front)
    if all(abs(f[0] - e[0]) + abs(f[1] - e[1]) > 1e-6 for e in out):
        out.append(f)
    return out


def in_front(house, x, y, fronts, margin=0.0):
    """True when (x, y) lies ahead of the house's front-most extent toward any default
    camera or the street (the front-yard keep-out for trees and palms)."""
    cx, cy = (house[0] + house[2]) / 2, (house[1] + house[3]) / 2
    hw, hh = (house[2] - house[0]) / 2, (house[3] - house[1]) / 2
    for ex, ey in fronts:
        if (x - cx) * ex + (y - cy) * ey > abs(ex) * hw + abs(ey) * hh - margin:
            return True
    return False


def rect_dist(x, y, r):
    dx = max(r[0] - x, 0.0, x - r[2])
    dy = max(r[1] - y, 0.0, y - r[3])
    return math.hypot(dx, dy)


def wall_dist(x, y, rects):
    return min((rect_dist(x, y, r) for r in rects), default=1e9)


def _seg_pt_dist(x, y, a, b):
    abx, aby = b[0] - a[0], b[1] - a[1]
    L = abx * abx + aby * aby
    t = 0.0 if L <= 0 else min(1.0, max(0.0, ((x - a[0]) * abx + (y - a[1]) * aby) / L))
    return math.hypot(x - (a[0] + abx * t), y - (a[1] + aby * t))


def poly_dist(x, y, polys):
    """Distance from (x, y) to the nearest of the plan polygons (0 inside one)."""
    best = 1e9
    for P in polys or ():
        n = len(P)
        if n < 3:
            continue
        if _in_poly(x, y, P):
            return 0.0
        for i in range(n):
            best = min(best, _seg_pt_dist(x, y, P[i], P[(i + 1) % n]))
    return best


def solid_dist(site, x, y):
    """Distance from (x, y) to the nearest building: the Site's house rects and its real wall /
    room polygons (Site.solids: every wall item at any floor height, outbuildings too)."""
    return min(wall_dist(x, y, house_rects_at(site, x, y)), poly_dist(x, y, getattr(site, 'solids', ()) or ()))


def enclosed(x, y, polys, reach=OUTSIDE):
    """(x, y) has a wall polygon on all four sides (inside a walled outline)."""
    for d in ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)):
        q = (x + d[0] * reach, y + d[1] * reach)
        if not any(_ray_hits_poly((x, y), q, P) for P in polys):
            return False
    return True


def house_rects_at(site, x, y):
    """Site.house_rects for a point test at (x, y).  A house rect that holds angled walls is
    only their mesh bounding box: for a point outside every building polygon and not walled in
    on all sides it is skipped (the real wall polygons decide).  Axis-aligned houses: as is."""
    rects = list(site.house_rects or [])
    polys = getattr(site, 'solids', None) or []
    angled = [P for P in polys if not _is_rect_poly(P)]
    if not angled:
        return rects
    out = []
    for r in rects:
        holds = any(_overlap(_poly_rect(P), r) > 0.5 for P in angled)
        if holds and r[0] <= x <= r[2] and r[1] <= y <= r[3] and poly_dist(x, y, polys) > 0.0 \
                and not enclosed(x, y, polys):
            continue
        out.append(r)
    return out


def _ray_hits_poly(p, q, P):
    """Segment p-q crosses an edge of polygon P."""
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    n = len(P)
    for i in range(n):
        a, b = P[i], P[(i + 1) % n]
        d1, d2 = cross(p, q, a), cross(p, q, b)
        d3, d4 = cross(a, b, p), cross(a, b, q)
        if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
            return True
    return False


def _hull(pts):
    """Convex hull (monotone chain) of plan points -> [(x, y), ...] counter-clockwise."""
    pts = sorted(set((round(float(x), 2), round(float(y), 2)) for x, y in pts))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]


def _area(P):
    return abs(sum(P[i][0] * P[(i + 1) % len(P)][1] - P[(i + 1) % len(P)][0] * P[i][1]
                   for i in range(len(P)))) / 2.0


def _poly_rect(P):
    return (min(p[0] for p in P), min(p[1] for p in P), max(p[0] for p in P), max(p[1] for p in P))


def _rect_poly(r):
    return [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]


ANGLED_FILL = 0.6           # a wall body filling less of its plan AABB than this is angled
SOLID_FILL = 0.9            # a solid wall body the first-floor tiles fill less than this is open


def _cover_frac(r, tiles):
    """Share of rect r covered by the (non-overlapping) floor tiles."""
    a = max((r[2] - r[0]) * (r[3] - r[1]), 1e-6)
    c = 0.0
    for t in tiles:
        w = min(r[2], t[2]) - max(r[0], t[0])
        h = min(r[3], t[3]) - max(r[1], t[1])
        if w > 0 and h > 0:
            c += w * h
    return c / a


# -- plan layout (walls + rooms from the plan items, not mesh bounds) --------------------

PLAN_KEY = 'qb_yard'          # lawn ScatterSpec params key (CP's frame_view._lawn hook)


def _r4(r):
    return tuple(round(float(v), 2) for v in r[:4])


def _floor_tiles(m):
    """Plan rects of a floor mesh's quads (scene3d floors are 48 in tiles; Quick frame
    verts (x, y-up, -plan y), 14 floats each)."""
    v = np.asarray(getattr(m, 'verts', np.zeros((0, 14))), 'f4').reshape(-1, 14)
    i = np.asarray(getattr(m, 'index', np.zeros(0)), 'i8').reshape(-1, 3)
    if not len(v) or not len(i):
        return []
    xs, ys = v[:, 0], __import__('quick_frame').plan_y_np(v[:, 2])
    tri = np.stack([np.minimum.reduce([xs[i[:, k]] for k in range(3)]),
                    np.minimum.reduce([ys[i[:, k]] for k in range(3)]),
                    np.maximum.reduce([xs[i[:, k]] for k in range(3)]),
                    np.maximum.reduce([ys[i[:, k]] for k in range(3)])], 1)
    out = sorted({_r4(r) for r in tri if r[2] - r[0] > 1.0 and r[3] - r[1] > 1.0})
    return _merge_tiles(out)


def _merge_tiles(rects):
    """Merge touching equal-height tiles into row runs, then equal runs into blocks."""
    rows = {}
    for r in rects:
        rows.setdefault((r[1], r[3]), []).append(r)
    runs = []
    for (y0, y1), rs in rows.items():
        rs.sort()
        cur = list(rs[0])
        for r in rs[1:]:
            if r[0] <= cur[2] + 0.5:
                cur[2] = max(cur[2], r[2])
            else:
                runs.append(tuple(cur))
                cur = list(r)
        runs.append(tuple(cur))
    cols = {}
    for r in runs:
        cols.setdefault((r[0], r[2]), []).append(r)
    out = []
    for (x0, x1), rs in cols.items():
        rs.sort(key=lambda r: r[1])
        cur = list(rs[0])
        for r in rs[1:]:
            if r[1] <= cur[3] + 0.5:
                cur[3] = max(cur[3], r[3])
            else:
                out.append(tuple(cur))
                cur = list(r)
        out.append(tuple(cur))
    return sorted(out)


def plan_layout(scene, ground_z):
    """Yard input from the plan items in a scene3d.Scene (read only, plain floats, so a lawn
    spec can carry it): {'walls': first-storey wall-item rects (scene3d part 'wall', one per
    item uid), 'rooms': floor rects of the first storey (merged 48 in tiles), 'blockers':
    ground-reaching footprints outside the house (drives, walks, slabs, decks, sheds),
    'paved': the blockers that are flat at grade (drives, walks, patio slabs)}.
    None when the plan has neither walls nor rooms (a mesh-only scene: callers fall back to
    mesh bounds)."""
    from .common import plan_rect
    meshes = [m for m in (getattr(scene, 'meshes', None) or []) if not getattr(m, 'pick_only', False)]
    walls = {}
    floors = []
    garage_slabs = []
    doors = []
    gutters = []
    for m in meshes:
        part = str(getattr(m, 'part', '') or '').lower()
        key = str(getattr(m, 'material', '') or '').lower()
        r, z0, z1 = plan_rect(m)
        if part == 'wall':
            uid = getattr(m, 'uid', None)
            k = uid if uid is not None and int(uid) >= 0 else ('r',) + _r4(r)
            walls.setdefault(k, []).append((r, z0, z1, m))
        elif part == 'floor' or key.startswith('floor'):
            floors.append((z0, m))
        elif part == 'garage_slab':
            garage_slabs.append((r, z0))
        elif (part == 'opening' and key.startswith(('doorpaint', 'garage:'))
              and z1 - z0 >= DOOR_MIN_H):
            # Colonial walk bug 9: the overhead (garage) door counts too, so the front is
            # the garage side and the drive lands in front of it.
            doors.append((r, z0))
        elif part == 'gutter':
            gutters.append(m)
    body = {}
    for k, parts in walls.items():
        # the wall body spans the item's full height; shutters, trim caps and sills do not
        top = max(z1 - z0 for _r, z0, z1, _m in parts)
        rs = [(r, z0, m) for r, z0, z1, m in parts if z1 - z0 >= 0.9 * top and top >= 24.0]
        if rs:
            ur = _union([r for r, _z, _m in rs])
            body[k] = (ur, min(z for _r, z, _m in rs), _body_poly(ur, [m for _r, _z, m in rs]))
    rooms = []
    wpolys = []
    if body:
        base = min(z0 for _r, z0, _p in body.values())
        first = [(r, P) for r, z0, P in body.values() if z0 <= base + 24.0]
        # an angled wall item (its real plan polygon fills little of its AABB) is neither a thin
        # axis wall nor a solid block: only its polygon counts (clearances, interior probes)
        square = [r for r, P in first if _area(P) >= ANGLED_FILL * max((r[2] - r[0]) * (r[3] - r[1]), 1e-6)]
        wl = sorted({_r4(r) for r in square if _thin(r)})
        # a wall item that is not thin is a solid block (massing / bump-out): a room footprint
        rooms = [_r4(r) for r in square if not _thin(r) and min(r[2] - r[0], r[3] - r[1]) >= SOLID_MIN]
        wpolys = sorted({tuple((round(x, 2), round(y, 2)) for x, y in P) for _r, P in first})
    else:
        wl = []
    solids = sorted(set(rooms))
    if floors:
        fz = min(z for z, _m in floors)
        tiles = []
        for z, m in floors:
            if z <= fz + 6.0:
                ft = _floor_tiles(m)
                if not ft:                     # a floor without tile quads: its plan rect
                    r, _z0, _z1 = plan_rect(m)
                    ft = [_r4(r)] if r[2] - r[0] > 1.0 and r[3] - r[1] > 1.0 else []
                tiles.extend(ft)
        merged = _merge_tiles(sorted(set(tiles)))
        if solids and merged:
            # Duplex walk bug 2: one merged wall mesh round a U / courtyard / L plan (Room-tool
            # walls carry no item uid) is not a solid block: its box covered the courtyard and
            # put the house face at the bays, so the entry doors behind them were on no face
            # and a rear deck won the street side.  A body the first-floor tiles do not fill
            # gives way to the tiles.
            keep = [r for r in solids if _cover_frac(r, merged) >= SOLID_FILL]
            if len(keep) != len(solids):
                rooms = [r for r in rooms if r in keep]
                solids = sorted(set(keep))
        rooms = rooms + merged
    for gr, _gz in garage_slabs:
        if gr[2] - gr[0] > 1.0 and gr[3] - gr[1] > 1.0:
            rooms.append(_r4(gr))
    rooms = sorted(set(rooms))
    if not wl and not rooms and not wpolys:
        return None
    stems = _stem_segments([m for m in meshes if str(getattr(m, 'part', '') or '').lower() == 'foundation'
                            and plan_rect(m)[1] <= ground_z + 30.0])
    hb = _union(wl + rooms + [_poly_rect(P) for P in wpolys])
    blockers = []
    auto_site = []                             # Quick 3D auto aprons / walks (part 'site')
    flat = {}                                  # blocker rect -> every part flat at grade
    for m in meshes:
        part = str(getattr(m, 'part', '') or '').lower()
        key = str(getattr(m, 'material', '') or '').lower()
        r, z0, z1 = plan_rect(m)
        if part in ('wall', 'floor', 'garage_slab', 'gutter', 'eave', 'roof', 'gable', 'fascia', 'soffit') or z0 > ground_z + 30.0:
            continue
        if part in ACCESS_PARTS:
            continue                           # door access is a keep-out of its own (access_rects)
        if key.startswith(('grass', 'ground', 'lawn')) or (r[2] - r[0] > GROUND_SLAB and r[3] - r[1] > GROUND_SLAB):
            continue
        if _inside(r, hb, 8.0) or _overlap(r, hb) > 0.5:
            continue                           # foundation / slab under the house (merged buckets too)
        b = _r4((r[0] - 2.0, r[1] - 2.0, r[2] + 2.0, r[3] + 2.0))
        blockers.append(b)
        if part == 'site':
            auto_site.append(b)
        flat[b] = flat.get(b, True) and (z1 <= ground_z + PAVED_MAX and z1 - z0 < PAVED_MAX)
    # paved: blockers whose parts all stay within 12 in of grade (drive, walk, patio slab);
    # a raised porch / deck is a blocker but not paving (veg_lib.hardscape's drawn drive)
    paved = [b for b in sorted(set(blockers)) if flat.get(b)]
    paved = [b for b in paved if not any(o != b and _overlap(b, o) > 0.5 and not flat.get(o) for o in flat)]
    # door leaves near the first floor (entry and garage doors); hardscape keeps the ones on the
    # front face
    fl = min([z0 for _r, z0, _p in body.values()] + [z for z, _m in floors]) if (body or floors) else ground_z
    dl = sorted({_r4(r) for r, z0 in doors if z0 <= max(fl, 0.0) + 24.0})
    dz = {}
    for r, z0 in doors:
        if _r4(r) in dl:
            dz[_r4(r)] = min(dz.get(_r4(r), z0), z0)
    base_z = min([z0 for _r, z0, _p in body.values()]) if body else fl
    # BL-1: plan rects of what stands at grade (first-storey walls, piers, foundation
    # walls / slabs): a splash block goes only under a downspout foot near one of these.
    grade = set()
    for m in meshes:
        part = str(getattr(m, 'part', '') or '').lower()
        r, z0, z1 = plan_rect(m)
        if part in ('pier', 'foundation', 'foundation_wall') or (
                part == 'wall' and z0 <= 24.0 and z1 - z0 >= 24.0):
            grade.add(_r4(r))
    return {'door_z': [round(float(dz[d]), 2) for d in dl], 'wall_base': round(float(base_z), 2),
            'floor_z': round(float(fl), 2), 'spouts': [list(p) for p in _spout_feet(gutters, ground_z)],
            'walls': [list(r) for r in wl], 'rooms': [list(r) for r in rooms],
            'blockers': [list(r) for r in sorted(set(blockers))], 'paved': [list(r) for r in paved],
            'auto_site': [list(r) for r in sorted(set(auto_site))],
            'doors': [list(r) for r in dl], 'solids': [list(r) for r in solids],
            'access': [list(r) for r in access_rects(meshes)],
            'wall_polys': [[list(p) for p in P] for P in wpolys],
            'stems': [list(sg) for sg in stems],
            'grade': [list(r) for r in sorted(grade)],
            # H-plan walk bug 1: the plan's street side from its front entry (or None)
            'front': _front_hint(scene)}


def _front_hint(scene):
    h = getattr(scene, 'front_hint', None)
    try:
        if h is not None and len(h) == 2 and abs(float(h[0])) + abs(float(h[1])) > 0.5:
            return [float(h[0]), float(h[1])]
    except (TypeError, ValueError):
        pass
    return None


SPOUT_FOOT = 2.0       # downspout verts within this of grade are its foot


def _spout_feet(meshes, ground_z):
    """Plan points where the scene's downspouts (scene3d gutter part: the only gutter prisms
    that run down to grade) meet the ground, one per spout (verts clustered within 6 in)."""
    pts = []
    for m in meshes:
        v = np.asarray(getattr(m, 'verts', np.zeros((0, 14))), 'f4')
        if not v.size or v.size % 14:
            continue
        v = v.reshape(-1, 14)
        # b9c3ab1 (owner t792u): downspouts stop at grade z=0, not at the lawn mesh
        # which sits below it (ground_z -36..-40), so the foot level is max(ground_z, 0).
        low = v[v[:, 1] <= max(float(ground_z), 0.0) + SPOUT_FOOT]
        pts.extend(zip(low[:, 0].tolist(), __import__('quick_frame').plan_y_np(low[:, 2]).tolist()))
    feet = []
    for x, y in sorted(pts):
        for c in feet:
            if abs(c[0] / c[2] - x) < 6.0 and abs(c[1] / c[2] - y) < 6.0:
                c[0] += x
                c[1] += y
                c[2] += 1
                break
        else:
            feet.append([x, y, 1])
    return sorted((round(c[0] / c[2], 2), round(c[1] / c[2], 2)) for c in feet)


STEM_MIN_H = 12.0           # a vertical foundation face at least this tall is a stem wall
BACK_TOL = 8.0              # a room side is backed by a real wall face within this


def _stem_segments(meshes):
    """Plan segments [x0, y0, x1, y1] of the vertical foundation faces (stem walls): every
    triangle at least STEM_MIN_H tall whose plan projection is a line."""
    segs = set()
    for m in meshes:
        v = np.asarray(getattr(m, 'verts', np.zeros((0, 14))), 'f4')
        i = np.asarray(getattr(m, 'index', np.zeros(0)), 'i8')
        if not v.size or v.size % 14 or not i.size or i.size % 3:
            from .common import plan_rect               # no triangles: a solid foundation block,
            r, z0, z1 = plan_rect(m)                     # its plan rect sides are the stem walls
            if z1 - z0 >= STEM_MIN_H:
                for P in _rect_edges(r):
                    segs.add(P)
            continue
        v, i = v.reshape(-1, 14), i.reshape(-1, 3)
        x, h, y = v[:, 0][i], v[:, 1][i], __import__('quick_frame').plan_y_np(v[:, 2])[i]
        tall = (h.max(1) - h.min(1)) >= STEM_MIN_H
        for k in np.nonzero(tall)[0]:
            P = np.stack([x[k], y[k]], 1).astype('f8')
            d = np.linalg.norm(P[:, None] - P[None], axis=2)
            a, b = np.unravel_index(int(np.argmax(d)), d.shape)
            if d[a, b] < 1.0:
                continue
            pa, pb = tuple(np.round(P[a], 1)), tuple(np.round(P[b], 1))
            segs.add(pa + pb if pa <= pb else pb + pa)
    return sorted(segs)


def _rect_edges(r):
    x0, y0, x1, y1 = (round(float(v), 1) for v in r[:4])
    return [(x0, y0, x1, y0), (x1, y0, x1, y1), (x0, y1, x1, y1), (x0, y0, x0, y1)]


def _backed(m, polys, stems, tol=BACK_TOL):
    """A face point has a real wall face (wall polygon edge or stem wall) within tol."""
    if poly_dist(m[0], m[1], polys) <= tol:
        return True
    return any(_seg_pt_dist(m[0], m[1], (s[0], s[1]), (s[2], s[3])) <= tol for s in stems)


def _body_poly(r, meshes):
    """Real plan polygon of a wall item: the convex hull of its body meshes' verts (Quick frame
    (x, y-up, -plan y), 14 floats); its plan rect when the meshes carry no verts."""
    pts = []
    for m in meshes:
        v = np.asarray(getattr(m, 'verts', np.zeros((0, 14))), 'f4')
        if v.size and v.size % 14 == 0:
            v = v.reshape(-1, 14)
            pts.extend(zip(v[:, 0].tolist(), __import__('quick_frame').plan_y_np(v[:, 2]).tolist()))
    P = _hull(pts) if len(pts) >= 3 else []
    if len(P) < 3 or _area(P) < 1.0:
        return [tuple(p) for p in _rect_poly(r)]
    return P


def _union(rects):
    return (min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects))


def _inside(r, o, pad=0.0):
    return r[0] >= o[0] - pad and r[1] >= o[1] - pad and r[2] <= o[2] + pad and r[3] <= o[3] + pad


def layout_house(layout):
    """Plan footprint rects of the house (walls + rooms)."""
    if not layout:
        return []
    return [tuple(r) for r in layout.get('walls', [])] + [tuple(r) for r in layout.get('rooms', [])]


def bed_poly(bd):
    """Plan corners of a bed: its oriented quad (angled wall), else its rect."""
    return tuple(bd.poly) if getattr(bd, 'poly', None) else tuple(_rect_poly(bd.rect))


def _sat_overlap(P, Q, eps=0.5):
    """Convex polygons P and Q overlap by more than eps (separating axis test)."""
    for R in (P, Q):
        n = len(R)
        for i in range(n):
            ex, ey = R[(i + 1) % n][0] - R[i][0], R[(i + 1) % n][1] - R[i][1]
            L = math.hypot(ex, ey)
            if L < 1e-9:
                continue
            ax, ay = -ey / L, ex / L
            pa = [x * ax + y * ay for x, y in P]
            qa = [x * ax + y * ay for x, y in Q]
            if min(max(pa), max(qa)) - max(min(pa), min(qa)) <= eps:
                return False
    return True


def _oriented_frame(P):
    """(origin, u, v, s0, s1, o0, o1) of a wall polygon: u along its longest edge."""
    n = len(P)
    i = max(range(n), key=lambda k: math.hypot(P[(k + 1) % n][0] - P[k][0], P[(k + 1) % n][1] - P[k][1]))
    ex, ey = P[(i + 1) % n][0] - P[i][0], P[(i + 1) % n][1] - P[i][1]
    L = math.hypot(ex, ey) or 1.0
    u, v = (ex / L, ey / L), (-ey / L, ex / L)
    ss = [x * u[0] + y * u[1] for x, y in P]
    oo = [x * v[0] + y * v[1] for x, y in P]
    return u, v, min(ss), max(ss), min(oo), max(oo)


ANGLED_DOOR_GAP = 12.0      # an angled bed stops this far from a door leaf on its wall


def angled_beds(angled, rects, walls, others=(), doors=(), lawn=None, existing=(), stems=()):
    """Oriented foundation beds along the exterior faces of angled wall items (polygons from
    plan_layout's wall_polys): the same open-lawn probe and outside ray as yard_walls, the face
    itself is the real wall behind the bed, runs stop at door leaves and at foundation faces in
    front of the wall (piers, a footing outside the wall line), stay in the lawn and never
    overlap another bed (an overlapping end is trimmed back)."""
    out = []
    taken = [bed_poly(b) for b in existing]
    for P in angled:
        u, v, s0, s1, o0, o1 = _oriented_frame(P)
        if o1 - o0 >= 16.0 or s1 - s0 < 48.0:
            continue                                  # not a thin wall
        rest = [Q for Q in list(angled) + list(others) if Q is not P]
        for o, sgn in ((o0, -1.0), (o1, 1.0)):
            n = (v[0] * sgn, v[1] * sgn)
            # foundation faces in front of this face: (s, out) of each stem segment's ends
            front = []
            for sg in stems:
                for x, y in ((sg[0], sg[1]), (sg[2], sg[3]), ((sg[0] + sg[2]) / 2, (sg[1] + sg[3]) / 2)):
                    d_out = (x * v[0] + y * v[1] - o) * sgn
                    if 2.0 < d_out < BED_DEPTH + 6.0:
                        front.append(x * u[0] + y * u[1])
            pt = lambda s: (u[0] * s + v[0] * o, u[1] * s + v[1] * o)
            L = s1 - s0
            k = max(1, int(L // SEG))
            flags = []
            for i in range(k):
                m = pt(s0 + L * (i + 0.5) / k)
                p = (m[0] + n[0] * 3.0, m[1] + n[1] * 3.0)
                q = (m[0] + n[0] * PROBE, m[1] + n[1] * PROBE)
                far = (m[0] + n[0] * OUTSIDE, m[1] + n[1] * OUTSIDE)
                ok = (not any(_seg_hits_rect(p, q, r, pad=-0.5) for r in rects)
                      and not any(_seg_hits_rect(p, far, r, pad=-0.5) for r in walls)
                      and not any(_ray_hits_poly(p, far, Q) for Q in rest)
                      and not any(rect_dist(m[0], m[1], d) < ANGLED_DOOR_GAP for d in doors)
                      and not any(abs(fs - (s0 + L * (i + 0.5) / k)) < L / k / 2 + BED_TRIM for fs in front))
                flags.append(ok)
            seg = L / k
            i = 0
            while i < k:
                if not flags[i]:
                    i += 1
                    continue
                j = i
                while j + 1 < k and flags[j + 1]:
                    j += 1
                a_s, b_s = s0 + i * seg + BED_TRIM, s0 + (j + 1) * seg - BED_TRIM
                i = j + 1
                while b_s - a_s >= BED_MIN:
                    a, b = pt(a_s), pt(b_s)
                    quad = (a, b, (b[0] + n[0] * BED_DEPTH, b[1] + n[1] * BED_DEPTH),
                            (a[0] + n[0] * BED_DEPTH, a[1] + n[1] * BED_DEPTH))
                    hit = [T for T in taken if _sat_overlap(quad, T)]
                    if not hit:
                        break
                    # trim the end nearer the overlapping bed
                    c = [sum(x for x, _y in T) / len(T) for T in hit[:1]] + [sum(y for _x, y in T) / len(T) for T in hit[:1]]
                    if math.hypot(c[0] - a[0], c[1] - a[1]) < math.hypot(c[0] - b[0], c[1] - b[1]):
                        a_s += SEG / 2
                    else:
                        b_s -= SEG / 2
                if b_s - a_s < BED_MIN:
                    continue
                if lawn is not None and len(lawn) >= 3 and not all(_in_poly(x, y, lawn) for x, y in quad):
                    continue
                xs, ys = [x for x, _y in quad], [y for _x, y in quad]
                bd = Bed((min(xs), min(ys), max(xs), max(ys)), a, b, n, tuple(quad))
                out.append(bd)
                taken.append(bd.poly)
    return out


def layout_solids(layout):
    """Plan polygons of every building in the layout: the real wall polygons (angled walls,
    walls on raised floors, outbuildings) and the room / solid-block rects."""
    if not layout:
        return []
    out = [[tuple(p) for p in P] for P in layout.get('wall_polys', []) or []]
    out += [_rect_poly(tuple(r)) for r in layout.get('rooms', []) or []]
    return out


def layout_beds(layout, lawn=None):
    """Foundation beds from a plan layout (same result for the scene Site and the lawn-spec
    Site: both read the same layout).  Wall items give the exterior faces (thin-wall rule,
    rooms reject faces that open into a room); room sides with no drawn wall count too (a
    rooms-only outline or a solid-block house).  Blockers (drives, slabs, decks) close a run."""
    walls = [tuple(r) for r in layout.get('walls', [])]
    blockers = [tuple(r) for r in layout.get('blockers', [])]
    polys = [[tuple(p) for p in P] for P in layout.get('wall_polys', []) or []]
    angled = [P for P in polys if not _is_rect_poly(P)]
    stems = [tuple(sg) for sg in layout.get('stems', []) or []]
    beds = _beds_from(layout_faces(layout), lawn)
    doors = [tuple(d) for d in layout.get('doors', []) or []]
    return beds + angled_beds(angled, walls + blockers, walls, (), doors, lawn, beds, stems)


def layout_faces(layout):
    """Exterior wall faces of a plan layout (YWall, open flags): thin wall items that do not
    open into a room, plus room / solid-block sides backed by a real wall face.  The same list
    for the scene Site and the lawn-spec Site (both read the layout)."""
    if not layout:
        return []
    walls = [tuple(r) for r in layout.get('walls', [])]
    rooms = [tuple(r) for r in layout.get('rooms', [])]
    blockers = [tuple(r) for r in layout.get('blockers', [])]
    polys = [[tuple(p) for p in P] for P in layout.get('wall_polys', []) or []]
    angled = [P for P in polys if not _is_rect_poly(P)]
    stems = [tuple(sg) for sg in layout.get('stems', []) or []]
    cand = [w for w in yard_walls(walls + blockers + rooms, angled) if not _opens_into(w, rooms)] if walls else []
    # room sides with no thin wall drawn on them (solid blocks, floor outlines over a stem wall);
    # a side that faces into the walled house is interior, and only the stretches backed by a
    # real wall face count (a floor edge beside a porch or deck, or a bare slab edge, is not a
    # wall).  Overlapping runs are deduped in _beds_from, walls first.
    inner = rooms + ([_union(walls)] if walls else [])
    back = None if 'wall_polys' not in layout else (lambda m: _backed(m, polys, stems))
    cand += [w for w in solid_walls(rooms, rooms + walls + blockers, own=True, polys=angled, backing=back)
             if not _opens_into(w, inner)]
    return cand


def layout_center(layout):
    """Plan centre of the house in a layout (walls, rooms, wall polygons); None when empty."""
    rs = [tuple(r) for r in (layout or {}).get('walls', []) or []] + [tuple(r) for r in (layout or {}).get('rooms', []) or []]
    rs += [_poly_rect(P) for P in (layout or {}).get('wall_polys', []) or []]
    if not rs:
        return None
    u = _union(rs)
    return ((u[0] + u[2]) / 2, (u[1] + u[3]) / 2)


def in_layout(layout, x, y, pad=0.0, porches=True):
    """(x, y) within `pad` of a building in the plan layout: wall polygons, rooms and solid blocks
    (layout_solids), and (porches=True) the raised blockers that are not paving (porch, deck,
    stoop).  Layout-only, so the scene Site and the lawn-spec Site agree."""
    if not layout:
        return False
    if poly_dist(x, y, layout_solids(layout)) < max(pad, 1e-3):
        return True
    if porches:
        paved = {tuple(r) for r in layout.get('paved', []) or []}
        for r in layout.get('blockers', []) or []:
            if tuple(r) not in paved and r[0] - pad < x < r[2] + pad and r[1] - pad < y < r[3] + pad:
                return True
    return False


STEM_MIN = 24.0         # a foundation face this long is a stem wall (piers are ~8-16 in)


def stem_under(layout, x, y, tol=6.0):
    """A foundation stem wall (not a pier) runs to grade within tol of plan point (x, y)."""
    for g in (layout or {}).get('stems', []) or []:
        if math.hypot(g[2] - g[0], g[3] - g[1]) >= STEM_MIN and _seg_pt_dist(x, y, (g[0], g[1]), (g[2], g[3])) <= tol:
            return True
    return False


class Face:
    """A plan wall face for decals: a, b, outward n, length, base z."""
    __slots__ = ('a', 'b', 'n', 'length', 'z0', 'z1')

    def __init__(self, a, b, n, z0, z1=None):
        self.a, self.b, self.n = tuple(a), tuple(b), tuple(n)
        self.length = math.hypot(b[0] - a[0], b[1] - a[1])
        self.z0 = float(z0)
        self.z1 = float(z1) if z1 is not None else 1e9      # Site.house_top caps it


def grime_faces(layout, ground_z, grade_only=True):
    """Exterior wall faces where dirt splashes up from the ground: the open runs of
    layout_faces (axis walls / room sides) and the exterior edges of angled wall polygons.
    Base z = grade where a foundation stem wall (or the wall itself) reaches the ground; a
    wall on piers / a raised floor with no stem wall under it gets none (no splash-back)."""
    if not layout:
        return []
    base = float(layout.get('wall_base', ground_z))
    S = layout_solids(layout)
    polys_all = [[tuple(p) for p in P] for P in layout.get('wall_polys', []) or []]

    def at_grade(m):
        return not grade_only or base <= ground_z + 24.0 or stem_under(layout, m[0], m[1])
    out = []
    for w in layout_faces(layout):
        k = len(w.open) or 1
        a, b = np.asarray(w.a, 'f8'), np.asarray(w.b, 'f8')
        i = 0
        while i < k:
            if not w.open[i]:
                i += 1
                continue
            j = i
            while j + 1 < k and w.open[j + 1]:
                j += 1
            p, q = a + (b - a) * (i / k), a + (b - a) * ((j + 1) / k)
            m = (p + q) / 2
            out_pt = m + np.asarray(w.n, 'f8') * 2.0
            if poly_dist(out_pt[0], out_pt[1], polys_all) <= 1e-3:
                i = j + 1                              # a face behind another wall body (stud face)
                continue
            if at_grade(m):
                out.append(Face(p, q, w.n, ground_z))
            i = j + 1
    polys = [[tuple(p) for p in P] for P in layout.get('wall_polys', []) or []]
    for P in polys:
        if _is_rect_poly(P):
            continue
        n_ = len(P)
        for e in range(n_):
            p, q = np.asarray(P[e], 'f8'), np.asarray(P[(e + 1) % n_], 'f8')
            L = float(np.linalg.norm(q - p))
            if L < 24.0:
                continue
            t = (q - p) / L
            nn = np.array((t[1], -t[0]))
            m = (p + q) / 2
            if poly_dist(*(m + nn * 3.0), [P]) < poly_dist(*(m - nn * 3.0), [P]):
                nn = -nn
            probe = m + nn * 12.0
            if poly_dist(probe[0], probe[1], S) <= 1e-3 or enclosed(probe[0], probe[1], polys):
                continue
            if at_grade(m):
                out.append(Face(p, q, nn, ground_z))
    return out


CORNER_R = 30.0        # probe circle for the outside-corner test
CORNER_MAX = 0.38      # inside share of that circle: ~0.25 at an outside corner, 0.5 a straight wall


def outside_normal(layout, x, y, eps=4.0):
    """Unit plan direction away from the nearest building (finite difference of poly_dist)."""
    S = layout_solids(layout)
    gx = poly_dist(x + eps, y, S) - poly_dist(x - eps, y, S)
    gy = poly_dist(x, y + eps, S) - poly_dist(x, y - eps, S)
    h = math.hypot(gx, gy)
    return None if h < 1e-6 else (gx / h, gy / h)


def outside_corner(layout, x, y, r=CORNER_R, n=24):
    """True when (x, y) sits at a real outside (convex) corner of the building: less than
    CORNER_MAX of a circle around it falls inside the layout's footprints (a straight wall is
    ~half, an inside corner ~three quarters)."""
    S = layout_solids(layout)
    if not S:
        return False
    inside = sum(poly_dist(x + r * math.cos(2 * math.pi * k / n), y + r * math.sin(2 * math.pi * k / n), S) <= 1e-3
                 for k in range(n))
    return 0 < inside / n < CORNER_MAX


def _is_rect_poly(P):
    """An axis-aligned rectangle (a straight square wall item)."""
    if len(P) != 4:
        return False
    xs, ys = [p[0] for p in P], [p[1] for p in P]
    return _area(P) >= 0.98 * (max(xs) - min(xs)) * (max(ys) - min(ys))


def _opens_into(w, rooms):
    """True when the face's outward probe lands inside a room (an interior face)."""
    if not rooms:
        return False
    m = ((w.a[0] + w.b[0]) / 2 + w.n[0] * 12.0, (w.a[1] + w.b[1]) / 2 + w.n[1] * 12.0)
    return any(r[0] < m[0] < r[2] and r[1] < m[1] < r[3] for r in rooms)
