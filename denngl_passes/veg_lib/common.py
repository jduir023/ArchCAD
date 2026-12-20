"""Shared plumbing (veg_lib.common) for QB's DennGL vegetation, lot dressing and atmosphere passes (qb-rend-veg).

Everything here is CPU-only and runtime-only: it reads a scene3d.Scene (or the
Scene-shaped objects the headless checks build) and never writes to it, to the
document, to QSettings or to disk.  The .acad file never sees any of it.

* `site_from_scene(scene, scatter)` -> `Site`: plan-space (inches, Z up) ground z, the
  house footprint (tall meshes that reach the ground), exterior wall faces, paved rects
  (drive, walks, slabs), planting beds and the lawn polygon.  The seed is a CRC of the
  rounded footprint, so the same house always grows the same yard.
* `veg_tier(tier)` -> the veg/props/decal/atmos knobs for a quality tier.  It reads the
  attribute from CP's `tiers.Tier` when he adds it (the proposed keys are VEG_TIER_KEYS)
  and falls back to the table below until then, so tiers.py stays CP's.
* `PASS_SLOTS`: the slots CP's loader runs (veg_*.py / atmos_*.py export PASSES).
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field

import numpy as np

FT = 12.0
PASS_SLOTS = ('pre_opaque', 'veg', 'post_hdr')

# Proposed tier keys (CP adds them to tiers.Tier; until then this table is used).
# Plants are off on Low, reduced on Medium, full on High (Ultra = High + more).
VEG_TIER_KEYS = {
    'low': dict(
        veg_plants=False, veg_max_plants=0, veg_trees=0, veg_palms=0, veg_treeline=0,
        veg_lod_near_ft=0.0, veg_cull_ft=0.0, veg_shadows=False,
        grass_breakup=True,
        props_on=True, props_power_lines=False,
        decals_on=False, decal_max=0,
        atmos_height_fog=True, atmos_aerial=False,
        atmos_bloom=False, atmos_bloom_levels=0,
        atmos_shafts=False, atmos_shaft_samples=0),
    'medium': dict(
        veg_plants=True, veg_max_plants=60, veg_trees=1, veg_palms=2, veg_treeline=0,
        veg_lod_near_ft=60.0, veg_cull_ft=250.0, veg_shadows=False,
        grass_breakup=True,
        props_on=True, props_power_lines=True,
        decals_on=True, decal_max=8,
        atmos_height_fog=True, atmos_aerial=True,
        atmos_bloom=True, atmos_bloom_levels=4,
        atmos_shafts=False, atmos_shaft_samples=0),
    'high': dict(
        veg_plants=True, veg_max_plants=140, veg_trees=1, veg_palms=4, veg_treeline=24,
        veg_lod_near_ft=90.0, veg_cull_ft=400.0, veg_shadows=True,
        grass_breakup=True,
        props_on=True, props_power_lines=True,
        decals_on=True, decal_max=24,                  # = CP tiers.py (65567dd)
        atmos_height_fog=True, atmos_aerial=True,
        atmos_bloom=True, atmos_bloom_levels=5,
        atmos_shafts=True, atmos_shaft_samples=24),
    'ultra': dict(
        veg_plants=True, veg_max_plants=220, veg_trees=2, veg_palms=6, veg_treeline=40,
        veg_lod_near_ft=120.0, veg_cull_ft=500.0, veg_shadows=True,
        grass_breakup=True,
        props_on=True, props_power_lines=True,
        decals_on=True, decal_max=32,                  # = CP tiers.py (65567dd)
        atmos_height_fog=True, atmos_aerial=True,
        atmos_bloom=True, atmos_bloom_levels=5,
        atmos_shafts=True, atmos_shaft_samples=32),
}

# Design estimates (ms) on High at 720p, RTX 5060 class; GPU timing is still held
# (no GPU runs until CQ's isolation fix and F:\ArchCAD-gpu.lock land).
BUDGET_MS_HIGH = {
    'veg_plants': 0.60, 'props_lot': 0.15, 'decal_lot': 0.10,
    'atmos_fog': 0.15, 'atmos_shafts': 0.15, 'atmos_bloom': 0.25,
    'grass_breakup': 0.0,          # CPU at grass build; no GPU work of its own
}
BUDGET_MS_TOTAL_HIGH = 3.0


def veg_tier(tier) -> dict:
    """Veg/props/decal/atmos knobs for a tiers.Tier (or a tier name)."""
    name = tier if isinstance(tier, str) else getattr(tier, 'name', 'high')
    if name == 'auto':
        name = 'high'
    base = dict(VEG_TIER_KEYS.get(name, VEG_TIER_KEYS['high']))
    if not isinstance(tier, str):
        for k in base:
            if hasattr(tier, k):          # CP's tiers.py wins once it carries the key
                base[k] = getattr(tier, k)
    # owner switches (veg_lib.toggles; 3D window View menu): Foliage off = no plants, beds or
    # their shadow casters; Yard props off = no props / clutter / lot decals.  Grass stays.
    from .toggles import state
    fol, yp = state()
    base['foliage'], base['yard_props'] = fol, yp
    base['veg_shadows_tier'] = bool(base.get('veg_shadows'))
    if not fol:
        base.update(veg_plants=False, veg_max_plants=0, veg_trees=0, veg_palms=0, veg_treeline=0,
                    veg_shadows=False)
    if not yp:
        base.update(decals_on=False, decal_max=0)
    base['name'] = name
    return base


def _get(o, k, d=None):
    return o.get(k, d) if isinstance(o, dict) else getattr(o, k, d)


def plan_rect(m):
    """Mesh bounds (Quick frame x, y-up, -plan y) -> plan rect (x0, y0, x1, y1), z0, z1."""
    import quick_frame as _qf
    lo, hi = m.bmin, m.bmax
    return _qf.plan_rect(lo, hi), float(lo[1]), float(hi[1])


_FLAT_GROUND = ('grass', 'ground', 'lawn')
_BEDS = ('soil', 'mulch', 'bed', 'gravel')


@dataclass
class Wall:
    a: tuple          # plan start (x, y) on the outer face
    b: tuple          # plan end
    n: tuple          # outward unit normal (x, y)
    z0: float
    z1: float

    @property
    def length(self):
        return math.hypot(self.b[0] - self.a[0], self.b[1] - self.a[1])


@dataclass
class Eave:
    """Exterior wall face with the real eave / wall-top height (from wall, soffit
    or fascia meshes).  gable=True when a gable triangle sits on this face."""
    a: tuple
    b: tuple
    n: tuple
    z: float              # eave / wall-top plan z
    gable: bool = False
    z0: float = 0.0
    z1: float = 0.0
    # QB-5b drop rule: where along a->b (inches from a) a roof's low edge runs over this face
    # (eave_spans) and where a gable triangle stands on it (gable_spans), read from the roof and
    # gable meshes.  eave_spans is None when the scene carried no roof triangles (constructed
    # Sites): callers then fall back to the whole-face ``gable`` flag.
    eave_spans: tuple | None = None
    gable_spans: tuple = ()

    @property
    def length(self):
        return math.hypot(self.b[0] - self.a[0], self.b[1] - self.a[1])


def _thin_on_wall(r, a, b, n, pad=24.0, min_overlap=18.0, max_span=48.0):
    """True if plan rect r is a thin strip along wall segment a-b (outward n)."""
    a, b, n = np.asarray(a, 'f8')[:2], np.asarray(b, 'f8')[:2], np.asarray(n, 'f8')[:2]
    tng = b - a
    L = float(np.linalg.norm(tng)) or 1.0
    u = tng / L
    corners = np.array(((r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])), 'f8')
    rel = corners - a
    along = rel @ u
    out = rel @ n
    if float(out.max() - out.min()) > max_span:
        return False
    if float(np.min(np.abs(out))) > pad and not (float(out.min()) <= pad and float(out.max()) >= -pad):
        return False
    lo, hi = max(0.0, float(along.min())), min(L, float(along.max()))
    return (hi - lo) >= min_overlap


EAVE_EDGE_OUT = (-12.0, 48.0)   # a roof's low edge sits this far outside the wall face (overhang)
EAVE_EDGE_FLAT = 1.0             # horizontal-edge tolerance (in) for a roof triangle's low edge


def roof_low_edges(meshes):
    """Plan segments (p, q, z, up) where a roof plane meets its eave: the horizontal edge of a
    roof triangle whose third vertex is higher, with ``up`` the plan direction the roof rises
    toward.  Read from the roof meshes' own triangles (Quick frame x, y-up, -plan y), so it
    follows the real ridge direction on any plan.  Meshes without vertex data add nothing."""
    out = []
    for m in meshes or ():
        if str(getattr(m, 'part', '') or '').lower() != 'roof':
            continue
        vs, ix = getattr(m, 'verts', None), getattr(m, 'index', None)
        if vs is None or ix is None:
            continue
        V = np.asarray(vs, 'f8')
        I = np.asarray(ix).reshape(-1, 3)
        if V.ndim != 2 or V.shape[1] < 3 or not len(I):
            continue
        P = __import__('quick_frame').world_to_plan_np(V[:, :3])     # plan x, plan y, plan z
        for tri in I:
            t = P[tri]
            for k in range(3):
                a, b, c = t[k], t[(k + 1) % 3], t[(k + 2) % 3]
                if abs(a[2] - b[2]) > EAVE_EDGE_FLAT or c[2] < max(a[2], b[2]) + EAVE_EDGE_FLAT:
                    continue
                ab = b[:2] - a[:2]
                L = float(np.linalg.norm(ab))
                if L < 1.0:
                    continue
                u = ab / L
                rel = c[:2] - a[:2]
                up = rel - u * float(rel @ u)
                nu = float(np.linalg.norm(up))
                if nu < 1e-6:
                    continue
                out.append((a[:2].copy(), b[:2].copy(), 0.5 * float(a[2] + b[2]), up / nu))
    return out


def _merge_spans(spans, gap=2.0):
    spans = sorted((float(a), float(b)) for a, b in spans if b - a > 0.5)
    out = []
    for a, b in spans:
        if out and a <= out[-1][1] + gap:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return tuple(out)


def _eave_spans_on(edges, a, b, n, eave_z):
    """Intervals along wall a->b (inches from a) covered by a roof low edge that runs along this
    face, just outside it, at about this face's eave height, rising inward."""
    a, b, n = np.asarray(a, 'f8')[:2], np.asarray(b, 'f8')[:2], np.asarray(n, 'f8')[:2]
    L = float(np.linalg.norm(b - a)) or 1.0
    u = (b - a) / L
    spans = []
    for p, q, z, up in edges:
        if float(up @ n) > -0.7:                     # roof must rise away from this face
            continue
        if eave_z is not None and abs(z - eave_z) > 36.0:
            continue
        op, oq = float((p - a) @ n), float((q - a) @ n)
        if not (EAVE_EDGE_OUT[0] <= op <= EAVE_EDGE_OUT[1] and EAVE_EDGE_OUT[0] <= oq <= EAVE_EDGE_OUT[1]):
            continue
        s0, s1 = sorted((float((p - a) @ u), float((q - a) @ u)))
        s0, s1 = max(0.0, s0), min(L, s1)
        if s1 - s0 > 0.5:
            spans.append((s0, s1))
    return _merge_spans(spans)


def _along_span(r, a, b):
    a, b = np.asarray(a, 'f8')[:2], np.asarray(b, 'f8')[:2]
    L = float(np.linalg.norm(b - a)) or 1.0
    u = (b - a) / L
    corners = np.array(((r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])), 'f8')
    al = (corners - a) @ u
    return max(0.0, float(al.min())), min(L, float(al.max()))


def collect_eaves(meshes, walls, gz):
    """One Eave per exterior wall, z from that face's wall top and any soffit /
    fascia on the building (never a fixture constant).  Gable ends are marked, and each
    face carries the spans where a roof edge (eave) or a gable triangle actually sits on it."""
    if not walls:
        return []
    soffit_zs, items = [], []
    for m in meshes or ():
        part = str(getattr(m, 'part', '') or '').lower()
        r, z0, z1 = plan_rect(m)
        if part in ('soffit', 'fascia', 'eave'):
            soffit_zs.extend((float(z0), float(z1)))
        if part in ('wall', 'gable', 'trim'):
            items.append((part, r, float(z0), float(z1)))
    soffit = float(np.median(soffit_zs)) if soffit_zs else None
    edges = roof_low_edges(meshes)
    # roof triangles present (even a flat roof with no low edge): spans are authoritative
    has_roof = any(str(getattr(m, 'part', '') or '').lower() == 'roof' and getattr(m, 'verts', None) is not None
                   for m in meshes or ())
    out = []
    for w in walls:
        wall_top, gable, gspans = None, False, []
        if w.z1 is not None and w.z1 < 1e8 and w.z1 > gz + 12.0:
            wall_top = float(w.z1)
        for part, r, z0, z1 in items:
            if not _thin_on_wall(r, w.a, w.b, w.n, pad=72.0):
                continue
            if part == 'gable' and z1 - z0 >= 12.0:
                gable = True
                gspans.append(_along_span(r, w.a, w.b))
            if part == 'wall' and z1 - z0 >= 24.0:
                wall_top = max(wall_top or z1, z1)
        if soffit is not None and (wall_top is None or abs(soffit - wall_top) <= 24.0
                                   or wall_top <= gz + 12.0):
            eave_z = soffit
        elif wall_top is not None:
            eave_z = wall_top
        else:
            # last resort: this face's own top, never a fixture constant
            eave_z = float(w.z1) if (w.z1 is not None and w.z1 < 1e8) else float(gz)
        espans = _eave_spans_on(edges, w.a, w.b, w.n, eave_z) if has_roof else None
        out.append(Eave(a=w.a, b=w.b, n=w.n, z=float(eave_z), gable=gable,
                        z0=float(w.z0), z1=float(wall_top if wall_top is not None else w.z1),
                        eave_spans=espans, gable_spans=_merge_spans(gspans)))
    return out


@dataclass
class Site:
    ground_z: float
    center: tuple                       # plan (x, y)
    house: tuple                        # union rect of the footprint (x0, y0, x1, y1)
    house_rects: list = field(default_factory=list)
    house_top: float = 108.0            # plan z of the tallest wall top (eave line estimate)
    walls: list = field(default_factory=list)       # exterior Wall faces
    paved: list = field(default_factory=list)       # rects
    paved_z: list = field(default_factory=list)     # plan z of each paved rect's top
    beds: list = field(default_factory=list)        # rects
    lawn: list = field(default_factory=list)        # plan polygon [(x, y), ...]
    front: tuple = (0.0, -1.0)          # unit vector toward the street (drive side)
    seed: int = 1
    fp_rects: list = field(default_factory=list)    # lawn footprint rects (CP exclude_rects)
    fbeds: list = field(default_factory=list)       # yard.Bed foundation beds (mulch + shrub rows)
    hard: dict | None = None            # hardscape.plan(): drive, walks, accents, ground patches
    solids: list = field(default_factory=list)      # plan polygons of every building (yard.layout_solids)
    layout: dict | None = None          # yard.plan_layout (read only; both Sites)
    eaves: list = field(default_factory=list)       # Eave faces (real eave z, gable flag)
    access: list = field(default_factory=list)      # rects of each door's stairs / deck / porch / awning
    plants: list = field(default_factory=list)      # plan-drawn trees / shrubs (scene3d.Scene.plants)
    region: str | None = None           # QB-5b A23 planting region (veg_lib.region; None = default)
    deck_tris: object = None            # (N, 3, 2) plan triangles of decks / porches / rails / deck stairs (service-drop keep-out)
    ext_wall_runs: list = field(default_factory=list)   # merged plan runs of the exterior wall cladding faces (mast on-wall check)
    drop_openings: list = field(default_factory=list)   # plan rects of door / window openings (mast keep-off)
    drop_shutters: list = field(default_factory=list)   # plan rects of window shutters (mast keep-off)
    parapet: bool = False               # flat / parapet roof: shutter clearance applies to the mast

    def rng(self, salt: str):
        return np.random.default_rng((self.seed ^ zlib.crc32(salt.encode())) & 0xFFFFFFFF)


def footprint_seed(house_rects, paved) -> int:
    a = np.round(np.asarray(list(house_rects) + list(paved) or [(0, 0, 0, 0)], 'f8')).astype('<i4')
    return int(zlib.crc32(a.tobytes()) or 1)


def _rect_union(rects):
    r = np.asarray(rects, 'f8')
    return (float(r[:, 0].min()), float(r[:, 1].min()), float(r[:, 2].max()), float(r[:, 3].max()))


def _seg_hits_rect(p, q, r, pad=0.0):
    """Does segment p->q cross rect r (x0, y0, x1, y1)? (slab test)"""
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


def point_in_rects(x, y, rects, pad=0.0):
    for r in rects:
        if r[0] - pad <= x <= r[2] + pad and r[1] - pad <= y <= r[3] + pad:
            return True
    return False


def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def _walls_from_rects(rects, z0s, z1s, center):
    """Thin rects are wall items; thick ones (merged meshes) give their 4 sides.
    Only faces with open ground in front (exterior) are kept."""
    cands = []
    for r, z0, z1 in zip(rects, z0s, z1s):
        w, d = r[2] - r[0], r[3] - r[1]
        if min(w, d) < 14.0 and max(w, d) >= 24.0:
            if w >= d:      # runs along x; outer face is the side away from the centre
                ym = (r[1] + r[3]) / 2
                s = 1.0 if ym >= center[1] else -1.0
                y = r[3] if s > 0 else r[1]
                cands.append(Wall((r[0], y), (r[2], y), (0.0, s), z0, z1))
            else:
                xm = (r[0] + r[2]) / 2
                s = 1.0 if xm >= center[0] else -1.0
                x = r[2] if s > 0 else r[0]
                cands.append(Wall((x, r[1]), (x, r[3]), (s, 0.0), z0, z1))
        elif min(w, d) >= 14.0:
            cands += [Wall((r[0], r[1]), (r[2], r[1]), (0.0, -1.0), z0, z1),
                      Wall((r[0], r[3]), (r[2], r[3]), (0.0, 1.0), z0, z1),
                      Wall((r[0], r[1]), (r[0], r[3]), (-1.0, 0.0), z0, z1),
                      Wall((r[2], r[1]), (r[2], r[3]), (1.0, 0.0), z0, z1)]
    out = []
    for wl in cands:
        mx, my = (wl.a[0] + wl.b[0]) / 2, (wl.a[1] + wl.b[1]) / 2
        p = (mx + wl.n[0] * 3.0, my + wl.n[1] * 3.0)
        q = (mx + wl.n[0] * 40 * FT, my + wl.n[1] * 40 * FT)
        blocked = False
        for r in rects:
            if _seg_hits_rect(p, q, r, pad=-0.5):
                blocked = True
                break
        if not blocked:
            out.append(wl)
    return out



DECK_PROP_PARTS = ('deck', 'deck_frame', 'porch', 'rail', 'stair', 'stairs', 'deck_stair', 'door_access',
                   'cover_frame')   # cover_frame: porch / deck roof framing + posts (Foursquare walk #36 bug 2)


def deck_triangles(meshes):
    """(N, 3, 2) plan triangles of every deck / porch / railing / deck-stair mesh (CQ Walk #34:
    the service mast / meter must not stand on a deck, porch or its railing)."""
    out = []
    for m in meshes or ():
        if getattr(m, 'pick_only', False):
            continue
        if str(getattr(m, 'part', '') or '').lower() not in DECK_PROP_PARTS:
            continue
        v = np.asarray(getattr(m, 'verts', None) if getattr(m, 'verts', None) is not None else [], 'f8')
        if not len(v):
            continue
        import quick_frame as _qf
        p2 = _qf.world_to_plan_np(v[:, :3])[:, :2]
        idx = getattr(m, 'index', None)
        idx = np.asarray(idx if idx is not None else [], 'i8')
        idx = idx[:len(idx) // 3 * 3].reshape(-1, 3)
        if len(idx):
            out.append(p2[idx])
    return np.concatenate(out) if out else np.zeros((0, 3, 2))

# -- service mast on a real exterior wall (Foursquare follow-up) --------------------------
# site.walls comes from plan rects of ground-reaching meshes, so a foundation / porch
# bounding box (or the lawn mesh) can stretch a "wall" past the house corners.  The real
# exterior wall faces are the vertical triangles of the cladding meshes; their plan
# segments, merged into collinear runs, are stored on the Site for the mast check.
EXT_WALL_CLADDING = (('wall', 'siding'), ('wall', 'macdroof'), ('wall', 'stucco'), ('wall', 'brick'),
                     ('wall', 'stone'), ('wall', 'log'), ('wall', 'metal'), ('wainscot', ''),
                     ('foundation_wall', ''), ('lower_stone', ''))


def exterior_wall_runs(meshes):
    """Merged plan runs [(ax, ay, bx, by), ...] of the exterior wall cladding faces."""
    import quick_frame as _qf
    groups = {}
    for m in meshes or ():
        if getattr(m, 'pick_only', False):
            continue
        part = str(getattr(m, 'part', '') or '').lower()
        mat = str(getattr(m, 'material', '') or '').lower()
        if not any(part == p and mat.startswith(mm) for p, mm in EXT_WALL_CLADDING):
            continue
        v = getattr(m, 'verts', None)
        if v is None or not len(v):
            continue
        v = np.asarray(v, 'f8')
        if v.ndim == 1:
            if len(v) % 3:
                continue
            v = v.reshape(-1, 3)
        if v.shape[1] < 3:
            continue
        p = _qf.world_to_plan_np(np.asarray(v, 'f8')[:, :3])
        idx = np.asarray(getattr(m, 'index', None) if getattr(m, 'index', None) is not None else [], 'i8')
        idx = idx[:len(idx) // 3 * 3].reshape(-1, 3)
        for tri in idx:
            t = p[tri]
            if t[:, 2].max() - t[:, 2].min() < 1.0:
                continue                      # horizontal face: top / bottom, not a wall face
            xy = t[:, :2]
            d = [float(np.linalg.norm(xy[i] - xy[j])) for i, j in ((0, 1), (1, 2), (2, 0))]
            k = int(np.argmax(d))
            if d[k] < 0.5:
                continue
            i, j = ((0, 1), (1, 2), (2, 0))[k]
            a, b = xy[i], xy[j]
            u = (b - a) / d[k]
            if u[0] < -1e-9 or (abs(u[0]) <= 1e-9 and u[1] < 0):
                u = -u
            n = np.array((-u[1], u[0]))
            off = float(n @ a)
            key = (round(float(math.atan2(u[1], u[0])), 2), round(off, 0))
            groups.setdefault(key, (u, n, off, []))[3].append(sorted((float(u @ a), float(u @ b))))
    runs = []
    for u, n, off, iv in groups.values():
        merged = []
        for lo, hi in sorted(iv):
            if merged and lo <= merged[-1][1] + 2.0:
                merged[-1][1] = max(merged[-1][1], hi)
            else:
                merged.append([lo, hi])
        for lo, hi in merged:
            if hi - lo < 12.0:
                continue
            a = u * lo + n * off
            b = u * hi + n * off
            runs.append((float(a[0]), float(a[1]), float(b[0]), float(b[1])))
    return runs


# door / window / garage leaves (trim, hardware and thresholds are left out)
OPENING_LEAF_MATS = ('glass', 'door', 'garage', 'alu')


def opening_plan_rects(meshes):
    """Plan rects of door / window / garage door leaves (service mast keep-off)."""
    out = []
    for m in meshes or ():
        if getattr(m, 'pick_only', False):
            continue
        if str(getattr(m, 'part', '') or '').lower() == 'opening' and \
                str(getattr(m, 'material', '') or '').lower().startswith(OPENING_LEAF_MATS):
            r = plan_rect(m)[0]
            out.append(tuple(float(v) for v in r))
    return out



def shutter_plan_rects(meshes):
    """Plan rects of window shutters (service mast keep-off).  Shutters are merged into the
    dark wall-trim mesh, so the rects come from its vertical triangles, merged when they touch."""
    boxes = []
    for m in meshes or ():
        if getattr(m, 'pick_only', False):
            continue
        mat = str(getattr(m, 'material', '') or '').lower()
        part = str(getattr(m, 'part', '') or '').lower()
        if part != 'wall' or '2a3138' not in mat:
            continue
        v = getattr(m, 'verts', None)
        if v is None or not len(v):
            continue
        v = np.asarray(v, 'f8')
        v = v.reshape(-1, 3) if v.ndim == 1 else v[:, :3]
        p = _qf_world(v)
        idx = np.asarray(getattr(m, 'index', None) if getattr(m, 'index', None) is not None else [], 'i8')
        idx = idx[:len(idx) // 3 * 3].reshape(-1, 3)
        for t in idx:
            q = p[t]
            if q[:, 2].max() < 1.0:
                continue
            boxes.append([float(q[:, 0].min()), float(q[:, 1].min()), float(q[:, 0].max()), float(q[:, 1].max())])
    merged = []
    for b in boxes:
        hit = True
        while hit:
            hit = False
            rest = []
            for o in merged:
                if b[0] <= o[2] + 0.5 and o[0] <= b[2] + 0.5 and b[1] <= o[3] + 0.5 and o[1] <= b[3] + 0.5:
                    b = [min(b[0], o[0]), min(b[1], o[1]), max(b[2], o[2]), max(b[3], o[3])]
                    hit = True
                else:
                    rest.append(o)
            merged = rest
        merged.append(b)
    # a shutter is a narrow panel; merged runs wider than 80 in are something else
    return [tuple(b) for b in merged if max(b[2] - b[0], b[3] - b[1]) < 80.0]


def _qf_world(v):
    import quick_frame as _qf
    return _qf.world_to_plan_np(np.asarray(v, 'f8')[:, :3])


def site_from_scene(scene, scatter=None) -> Site | None:
    """Plan-space site summary for a scene3d.Scene (read only).  None when the scene
    has no ground-reaching geometry."""
    if scene is None:
        return None
    meshes = [m for m in (getattr(scene, 'meshes', None) or []) if not getattr(m, 'pick_only', False)]
    specs = list(scatter or []) or list(getattr(scene, 'scatter', None) or [])
    grass = next((s for s in specs if _get(s, 'kind', 'grass') == 'grass'), None)
    gnd = getattr(scene, 'ground', None)
    if gnd:
        gz = float(_get(gnd, 'z', 0.0))
    elif grass is not None:
        gz = float(_get(grass, 'z', _get(grass, 'ground_z', 0.0)) or 0.0)
    elif meshes:
        gz = min(float(m.bmin[1]) for m in meshes)
    else:
        return None
    house, z0s, z1s, paved, paved_z, beds = [], [], [], [], [], []
    from .yard import ACCESS_PARTS
    for m in meshes:
        r, z0, z1 = plan_rect(m)
        key = str(getattr(m, 'material', '') or '').lower()
        part = str(getattr(m, 'part', '') or '').lower()
        if part in ACCESS_PARTS:
            continue                           # stairs / deck / awning at a door: not a wall, not paving
        if z0 > gz + 30.0:
            continue
        span = max(r[2] - r[0], r[3] - r[1])
        if z1 - z0 < 12.0:
            if key.startswith(_FLAT_GROUND) or span > 150 * FT:
                continue
            if key.startswith(_BEDS):
                beds.append(r)
            else:
                paved.append(r)
                paved_z.append(float(z1))
            continue
        if part in ('gutter',) or z1 - z0 < 36.0:
            continue
        house.append(r)
        z0s.append(z0)
        z1s.append(z1)
    if not house:
        return None
    hb = _rect_union(house)
    center = ((hb[0] + hb[2]) / 2, (hb[1] + hb[3]) / 2)
    walls = _walls_from_rects(house, z0s, z1s, center)
    # tallest wall top under the roof: the most common high z among wall items
    tops = sorted(z1s)
    top = float(tops[len(tops) // 2]) if tops else gz + 108.0
    lawn = list(_get(grass, 'ground_poly', ()) or []) if grass is not None else []
    if len(lawn) < 3:
        h = max(60 * FT, max(hb[2] - hb[0], hb[3] - hb[1]) * 0.5 + 35 * FT)
        lawn = [(center[0] - h, center[1] - h), (center[0] + h, center[1] - h),
                (center[0] + h, center[1] + h), (center[0] - h, center[1] + h)]
    lawn = [(float(x), float(y)) for x, y in lawn]
    # street side: the biggest paved rect that touches the house points away from it
    front = (0.0, -1.0)
    if paved:
        big = max(paved, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
        dx, dy = (big[0] + big[2]) / 2 - center[0], (big[1] + big[3]) / 2 - center[1]
        if abs(dx) > abs(dy):
            front = (1.0 if dx > 0 else -1.0, 0.0)
        else:
            front = (0.0, 1.0 if dy > 0 else -1.0)
    from . import yard
    fp = yard.footprint_rects(grass, meshes, gz)
    gparams = _get(grass, 'params', None) if grass is not None else None
    layout = gparams.get(yard.PLAN_KEY) if isinstance(gparams, dict) else None
    if not layout:
        layout = yard.plan_layout(scene, gz)
    fbeds = yard.layout_beds(layout, lawn) if layout else yard.foundation_beds(fp, lawn, solids=house)
    from . import hardscape
    hard = hardscape.plan(layout, lawn) if layout else None      # same input as the spec Site
    fbeds = hardscape.split_beds(fbeds, hard)
    if hard:
        front = tuple(hard['front'])            # one street side for slabs, props and trees
    return Site(ground_z=gz, center=center, house=hb, house_rects=house, house_top=top, walls=walls,
                paved=paved, paved_z=paved_z, beds=beds, lawn=lawn, front=front, seed=footprint_seed(house, paved),
                fp_rects=fp, fbeds=fbeds, hard=hard, solids=yard.layout_solids(layout),
                layout=layout or None, eaves=collect_eaves(meshes, walls, gz),
                access=[tuple(r) for r in ((layout or {}).get('access') if layout and 'access' in layout
                                            else yard.access_rects(meshes)) or []],
                plants=list(getattr(scene, 'plants', None) or []),
                region=_region_of(scene),
                deck_tris=deck_triangles(meshes),
                ext_wall_runs=exterior_wall_runs(meshes), drop_openings=opening_plan_rects(meshes),
                drop_shutters=shutter_plan_rects(meshes),
                parapet=any(str(getattr(m, 'part', '') or '').lower() == 'parapet' for m in meshes))


def _region_of(scene):
    """QB-5b A23: planting region from the scene's read-only site hints (None = default)."""
    from .region import region_from_hints
    return region_from_hints(getattr(scene, 'site_hints', None))


def lawn_bounds(site):
    P = np.asarray(site.lawn, 'f8')
    return (float(P[:, 0].min()), float(P[:, 1].min()), float(P[:, 0].max()), float(P[:, 1].max()))


def site_for_gpu(gpu, frame=None, cache=None):
    """Site for the GpuHandle's uploaded scene (cached on `cache` dict by scene id)."""
    gscene = getattr(gpu, 'scene', None) if gpu is not None else None
    sc = getattr(gscene, 'scene', None) if gscene is not None else None
    if sc is None and frame is not None:
        sc = getattr(frame, 'scene', None)
    if sc is None:
        return None
    key = id(sc)
    if cache is not None and cache.get('key') == key:
        return cache.get('site')
    scatter = getattr(frame, 'scatter', None) if frame is not None else None
    s = site_from_scene(sc, scatter)
    if cache is not None:
        cache['key'], cache['site'] = key, s
    return s


# -- shared GL helpers (lazy moderngl) -----------------------------------------

def frustum_planes(vp):
    m = np.asarray(vp, 'f8')
    planes = [m[3] + m[0], m[3] - m[0], m[3] + m[1], m[3] - m[1], m[3] + m[2], m[3] - m[2]]
    return np.asarray([p / np.linalg.norm(p[:3]) for p in planes])


def spheres_visible(planes, centers, radii):
    """Vectorised sphere-vs-frustum: centers (n, 3) world, radii (n,) -> bool (n,)."""
    c = np.asarray(centers, 'f8')
    d = c @ planes[:, :3].T + planes[:, 3]
    return np.all(d >= -np.asarray(radii, 'f8')[:, None], axis=1)


def plan_to_world(p):
    return __import__('quick_frame').plan_to_world_np(p)


def world_to_plan(q):
    return __import__('quick_frame').world_to_plan_np(q)


def asset_path(*parts):
    import os
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, 'assets', 'veg', *parts)


def discover_passes():
    """{slot: [pass classes]} for QB's plug-ins, through CP's denngl_passes.plugins.discover
    (the same loader the widget uses); used by the QB tests and the box previews."""
    from denngl_passes import plugins
    out = {s: [] for s in PASS_SLOTS}
    for slot, order, mod, cls in sorted(plugins.discover(status=[]), key=lambda t: (t[0], t[1], t[2])):
        out.setdefault(slot, []).append(cls)
    return out
