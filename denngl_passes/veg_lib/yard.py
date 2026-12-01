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
        out.append((float(lo[0]) - 2.0, -float(hi[2]) - 2.0, float(hi[0]) + 2.0, -float(lo[2]) + 2.0))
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


def yard_walls(rects):
    """Exterior wall faces (open lawn in front), with a per-segment open flag."""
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
                         and not any(_seg_hits_rect(p, far, r, pad=-0.5) for r in walls))
        if any(flags):
            out.append(YWall(a, b, n, tuple(flags)))
    return out


def solid_walls(solids, rects, own=False):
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
                flags.append(not any(_seg_hits_rect(p, q, r, pad=-0.5) for r in rects
                                     if not (own and tuple(r[:4]) == (x0, y0, x1, y1))))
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
    xs, ys = v[:, 0], -v[:, 2]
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
    doors = []
    for m in meshes:
        part = str(getattr(m, 'part', '') or '').lower()
        key = str(getattr(m, 'material', '') or '').lower()
        r, z0, z1 = plan_rect(m)
        if part == 'wall':
            uid = getattr(m, 'uid', None)
            k = uid if uid is not None and int(uid) >= 0 else ('r',) + _r4(r)
            walls.setdefault(k, []).append((r, z0, z1))
        elif part == 'floor' or key.startswith('floor'):
            floors.append((z0, m))
        elif part == 'opening' and key.startswith('doorpaint') and z1 - z0 >= DOOR_MIN_H:
            doors.append((r, z0))
    body = {}
    for k, parts in walls.items():
        # the wall body spans the item's full height; shutters, trim caps and sills do not
        top = max(z1 - z0 for _r, z0, z1 in parts)
        rs = [(r, z0) for r, z0, z1 in parts if z1 - z0 >= 0.9 * top and top >= 24.0]
        if rs:
            body[k] = (_union([r for r, _z in rs]), min(z for _r, z in rs))
    rooms = []
    if body:
        base = min(z0 for _r, z0 in body.values())
        first = [r for r, z0 in body.values() if z0 <= base + 24.0]
        wl = sorted({_r4(r) for r in first if _thin(r)})
        # a wall item that is not thin is a solid block (massing / bump-out): a room footprint
        rooms = [_r4(r) for r in first if not _thin(r) and min(r[2] - r[0], r[3] - r[1]) >= SOLID_MIN]
    else:
        wl = []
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
        rooms = rooms + _merge_tiles(sorted(set(tiles)))
    rooms = sorted(set(rooms))
    if not wl and not rooms:
        return None
    hb = _union(wl + rooms)
    blockers = []
    flat = {}                                  # blocker rect -> every part flat at grade
    for m in meshes:
        part = str(getattr(m, 'part', '') or '').lower()
        key = str(getattr(m, 'material', '') or '').lower()
        r, z0, z1 = plan_rect(m)
        if part in ('wall', 'floor', 'gutter', 'eave', 'roof', 'gable', 'fascia', 'soffit') or z0 > ground_z + 30.0:
            continue
        if key.startswith(('grass', 'ground', 'lawn')) or (r[2] - r[0] > GROUND_SLAB and r[3] - r[1] > GROUND_SLAB):
            continue
        if _inside(r, hb, 8.0) or _overlap(r, hb) > 0.5:
            continue                           # foundation / slab under the house (merged buckets too)
        b = _r4((r[0] - 2.0, r[1] - 2.0, r[2] + 2.0, r[3] + 2.0))
        blockers.append(b)
        flat[b] = flat.get(b, True) and (z1 <= ground_z + PAVED_MAX and z1 - z0 < PAVED_MAX)
    # paved: blockers whose parts all stay within 12 in of grade (drive, walk, patio slab);
    # a raised porch / deck is a blocker but not paving (veg_lib.hardscape's drawn drive)
    paved = [b for b in sorted(set(blockers)) if flat.get(b)]
    paved = [b for b in paved if not any(o != b and _overlap(b, o) > 0.5 and not flat.get(o) for o in flat)]
    # door leaves near the first floor (entry and garage doors); hardscape keeps the ones on the
    # front face
    fl = min([z0 for _r, z0 in body.values()] + [z for z, _m in floors]) if (body or floors) else ground_z
    dl = sorted({_r4(r) for r, z0 in doors if z0 <= fl + 24.0})
    return {'walls': [list(r) for r in wl], 'rooms': [list(r) for r in rooms],
            'blockers': [list(r) for r in sorted(set(blockers))], 'paved': [list(r) for r in paved],
            'doors': [list(r) for r in dl]}


def _union(rects):
    return (min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects))


def _inside(r, o, pad=0.0):
    return r[0] >= o[0] - pad and r[1] >= o[1] - pad and r[2] <= o[2] + pad and r[3] <= o[3] + pad


def layout_house(layout):
    """Plan footprint rects of the house (walls + rooms)."""
    if not layout:
        return []
    return [tuple(r) for r in layout.get('walls', [])] + [tuple(r) for r in layout.get('rooms', [])]


def layout_beds(layout, lawn=None):
    """Foundation beds from a plan layout (same result for the scene Site and the lawn-spec
    Site: both read the same layout).  Wall items give the exterior faces (thin-wall rule,
    rooms reject faces that open into a room); room sides with no drawn wall count too (a
    rooms-only outline or a solid-block house).  Blockers (drives, slabs, decks) close a run."""
    walls = [tuple(r) for r in layout.get('walls', [])]
    rooms = [tuple(r) for r in layout.get('rooms', [])]
    blockers = [tuple(r) for r in layout.get('blockers', [])]
    cand = [w for w in yard_walls(walls + blockers + rooms) if not _opens_into(w, rooms)] if walls else []
    # room sides with no drawn wall (rooms-only outlines, solid blocks); a side that faces into
    # the walled house is interior.  Overlapping runs are deduped in _beds_from, walls first.
    inner = rooms + ([_union(walls)] if walls else [])
    cand += [w for w in solid_walls(rooms, rooms + walls + blockers, own=True) if not _opens_into(w, inner)]
    return _beds_from(cand, lawn)


def _opens_into(w, rooms):
    """True when the face's outward probe lands inside a room (an interior face)."""
    if not rooms:
        return False
    m = ((w.a[0] + w.b[0]) / 2 + w.n[0] * 12.0, (w.a[1] + w.b[1]) / 2 + w.n[1] * 12.0)
    return any(r[0] < m[0] < r[2] and r[1] < m[1] < r[3] for r in rooms)
