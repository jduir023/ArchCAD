"""Lot dressing for DennGL (QB, qb-rend-veg): procedural props and decal placement.

Everything is derived from the plan footprint (veg_lib.common.Site) and its seed, at
runtime only; nothing is written back to the document, so .acad files stay identical.

Props (one static VBO, one draw): AC condenser against a side wall, mailbox on a post at
the road edge beside the drive, 2 roll-out trash cans on the drive by the garage face, the
concrete drive + front walk and 2-3 corner accent plants (veg_lib.hardscape), a satellite dish on a fascia bracket, a wood utility pole with street lines and a catenary
service drop (power lines gated by tier key props_power_lines), and the foundation beds'
mulch + black landscape edging (veg_lib.yard).
Prop vertex: pos (3f, plan inches, Z up), normal (3f), colour (3f linear), rough, metal.

Decals (one instanced draw, multiplicative): oil stains + cracks on the driveway, rust
streaks under the eave and a dirt-splash band along the wall base.
Decal instance: centre (3f), axis u (3f), axis v (3f), atlas cell (1f), strength (1f).
"""
from __future__ import annotations

import contextlib
import math

import numpy as np

from .common import FT
from .yard import access_dist, ACCESS_CLEAR

PROP_FLOATS = 15               # pos 3, normal 3, colour 3, (rough, metal), (wet_k, pool, film, gloss) - QB-15x15
DECAL_FLOATS = 11
OIL, CRACK, RUST, DIRT = 0, 1, 2, 3

# linear albedo
C_AC = (0.42, 0.43, 0.42)
C_AC_TOP = (0.05, 0.05, 0.05)
C_PAD = (0.35, 0.34, 0.32)
C_MAILBOX = (0.03, 0.03, 0.03)
C_POST = (0.55, 0.53, 0.5)
C_CAN = ((0.06, 0.12, 0.07), (0.07, 0.08, 0.1))
C_LID = (0.05, 0.05, 0.05)
C_DISH = (0.62, 0.62, 0.6)
C_POLE = (0.16, 0.11, 0.07)
C_WIRE = (0.02, 0.02, 0.02)
C_MULCH = (0.085, 0.048, 0.028)     # shredded hardwood mulch (linear)
C_EDGING = (0.035, 0.035, 0.035)
C_CONCRETE = (0.36, 0.35, 0.32)      # broom-finished concrete (linear)
C_JOINT = (0.12, 0.115, 0.105)       # control-joint saw cuts / slab edge shadow
C_SAGO = (0.022, 0.06, 0.018)        # sago palm (cycad) fronds, glossy dark green
C_SAGO_TRUNK = (0.16, 0.11, 0.07)
C_FOUNTAIN = (0.13, 0.035, 0.04)     # purple fountain grass blades
C_PLUME = (0.42, 0.3, 0.26)          # its seed plumes
SLAB_TOP = 4.0                       # new concrete top above grade (hides 2.5-3.4 in blades)
JOINT_FT = 10.0


# QB surfaces that take only part of wet.glsl's water-film gloss (roughness / specular floor) and no
# roof-film sky sheen: a thin, very dark porous finish (bark mulch, potting soil) or a leaf at full
# CP gloss turns into a sky mirror from above and reads BRIGHTER wet; it darkens like CP's soil,
# with a faint sheen.  (kind -> (pbr_materials kind for wet_k / pool, gloss share 0..1))
MATTE_WET = {'mulch': ('soil', 0.0), 'foliage': ('grass', 0.3)}


def wet_of(kind):
    """(wet_k, pool, film, gloss) for a finish kind.  wet_k / pool come from CP's pbr_materials
    tables (WET_KIND / WET_POOL - the u_wet_k / u_wet_pool pbr.frag gets), so QB's drive and walks
    wet exactly like CP's paving; film 1 / gloss 1 = wet.glsl unchanged (paving, wood, clay)."""
    import pbr_materials as pm
    film, gloss = 1.0, 1.0
    if kind in MATTE_WET:
        kind, gloss = MATTE_WET[kind]
        film = 0.0
    if kind is None:
        return float(pm.WET_DEFAULT), 0.0, film, gloss
    return float(pm.WET_KIND.get(kind, pm.WET_DEFAULT)), float(pm.WET_POOL.get(kind, 0.0)), film, gloss


POOL_LOW = 0.55        # pool share at a slab's high (house) end; 1 at its street end (drives drain to the street)


class _Mesh:
    def __init__(self):
        self.v = []
        self.wk = wet_of(None)

    @contextlib.contextmanager
    def wet(self, kind):
        """Vertices drawn inside get `kind`'s wetness (pbr_materials kind, e.g. 'concrete')."""
        old, self.wk = self.wk, wet_of(kind)
        try:
            yield
        finally:
            self.wk = old

    def tri(self, a, b, c, n, col, rough, metal, pools=None):
        k, pool, film, gloss = self.wk
        for i, p in enumerate((a, b, c)):
            self.v.append((*p, *n, *col, rough, metal, k, pool if pools is None else pool * pools[i], film, gloss))

    def quad(self, a, b, c, d, col, rough=0.6, metal=0.0, n=None, pools=None):
        a, b, c, d = (np.asarray(x, 'f8') for x in (a, b, c, d))
        if n is None:
            n = np.cross(b - a, d - a)
            n = n / max(np.linalg.norm(n), 1e-9)
        pa = None if pools is None else (pools[0], pools[1], pools[2])
        pb = None if pools is None else (pools[0], pools[2], pools[3])
        self.tri(a, b, c, n, col, rough, metal, pa)
        self.tri(a, c, d, n, col, rough, metal, pb)

    def box(self, c, size, yaw, col, rough=0.6, metal=0.0, top=None):
        cx, cy, z0 = c
        sx, sy, sz = (s / 2 for s in size)
        cs, sn = math.cos(yaw), math.sin(yaw)

        def P(x, y, z):
            return (cx + x * cs - y * sn, cy + x * sn + y * cs, z0 + z)
        h = sz * 2
        pts = {(i, j, k): P(i * sx, j * sy, k * h) for i in (-1, 1) for j in (-1, 1) for k in (0, 1)}
        q = self.quad
        q(pts[-1, -1, 0], pts[1, -1, 0], pts[1, -1, 1], pts[-1, -1, 1], col, rough, metal)
        q(pts[1, -1, 0], pts[1, 1, 0], pts[1, 1, 1], pts[1, -1, 1], col, rough, metal)
        q(pts[1, 1, 0], pts[-1, 1, 0], pts[-1, 1, 1], pts[1, 1, 1], col, rough, metal)
        q(pts[-1, 1, 0], pts[-1, -1, 0], pts[-1, -1, 1], pts[-1, 1, 1], col, rough, metal)
        q(pts[-1, -1, 1], pts[1, -1, 1], pts[1, 1, 1], pts[-1, 1, 1], top or col, rough, metal)

    def cyl(self, base, r0, r1, h, col, rough=0.6, metal=0.0, segs=10, cap=True, axis=None):
        base = np.asarray(base, 'f8')
        ax = np.asarray(axis if axis is not None else (0, 0, 1), 'f8')
        ax = ax / np.linalg.norm(ax)
        t = np.cross(ax, (1, 0, 0) if abs(ax[0]) < 0.9 else (0, 1, 0))
        t /= np.linalg.norm(t)
        b = np.cross(ax, t)
        top = base + ax * h
        for i in range(segs):
            a0, a1 = 2 * math.pi * i / segs, 2 * math.pi * (i + 1) / segs
            d0, d1 = t * math.cos(a0) + b * math.sin(a0), t * math.cos(a1) + b * math.sin(a1)
            p0, p1 = base + d0 * r0, base + d1 * r0
            q0, q1 = top + d0 * r1, top + d1 * r1
            nm = (d0 + d1) / np.linalg.norm(d0 + d1)
            self.tri(p0, p1, q1, nm, col, rough, metal)
            self.tri(p0, q1, q0, nm, col, rough, metal)
            if cap:
                self.tri(top, q0, q1, ax, col, rough, metal)

    def wire(self, p0, p1, sag, col, thick=0.9, segs=14):
        """Catenary-ish wire (parabola, sag inches at mid span) as two crossed ribbons."""
        p0, p1 = np.asarray(p0, 'f8'), np.asarray(p1, 'f8')
        d = p1 - p0
        side = np.cross(d, (0, 0, 1))
        side = side / max(np.linalg.norm(side), 1e-9) * thick * 0.5
        up = np.array((0, 0, thick * 0.5))
        pts = [p0 + d * (i / segs) - np.array((0, 0, 4 * sag * (i / segs) * (1 - i / segs))) for i in range(segs + 1)]
        for a, b in zip(pts[:-1], pts[1:]):
            for o in (side, up):
                self.quad(a - o, b - o, b + o, a + o, col, 0.5, 0.0, n=(0.0, 0.0, 1.0))

    def quad2(self, a, b, c, d, col, rough=0.6, metal=0.0):
        """Double-sided quad (fronds, blades)."""
        self.quad(a, b, c, d, col, rough, metal)
        self.quad(d, c, b, a, col, rough, metal)

    def array(self):
        return np.asarray(self.v, 'f4').reshape(-1, PROP_FLOATS)


# -- site helpers ---------------------------------------------------------------------

def _drive(site):
    """(rect, top z) of the drive: QB's hardscape drive (drawn slab run on to the street, or
    a 12 ft one) when there is one, else the biggest drawn paved rect."""
    hard = getattr(site, 'hard', None) or {}
    if hard.get('drive') is not None:
        z = site.ground_z + SLAB_TOP
        drawn = hard.get('drawn')
        if drawn is not None and site.paved:
            i = int(np.argmax([_overlap_area(p, drawn) for p in site.paved]))
            if _overlap_area(site.paved[i], drawn) > 0 and i < len(getattr(site, 'paved_z', []) or []):
                z = max(site.ground_z + 0.5, float(site.paved_z[i]))
        return tuple(hard['drive']), float(z)
    if not site.paved:
        return None, site.ground_z
    i = int(np.argmax([(r[2] - r[0]) * (r[3] - r[1]) for r in site.paved]))
    z = site.paved_z[i] if i < len(getattr(site, 'paved_z', []) or []) else site.ground_z
    return site.paved[i], float(z)


def _in_house(site, x, y, pad=6.0):
    """(x, y) inside any building footprint (the house rects, and the plan layout's walls /
    rooms when the Site has a hardscape plan): props there are skipped, never forced."""
    from .common import point_in_rects
    from .yard import poly_dist, house_rects_at
    if point_in_rects(x, y, house_rects_at(site, x, y), pad):
        return True
    return bool(getattr(site, 'solids', None)) and poly_dist(x, y, site.solids) < max(pad, 1e-3)


def _in_bldg(site, x, y, pad=6.0):
    """Layout-only footprint test (yard.in_layout) when the Site carries the plan layout, so the
    scene Site and the lawn-spec Site place the AC identically (its pad is cut from the grass mask
    on the spec side); _in_house otherwise."""
    lay = getattr(site, 'layout', None)
    if lay:
        from .yard import in_layout
        return in_layout(lay, x, y, pad)
    return _in_house(site, x, y, pad)


def _center(site):
    lay = getattr(site, 'layout', None)
    if lay:
        from .yard import layout_center
        c = layout_center(lay)
        if c is not None:
            return c
    return tuple(site.center)


def _street_dist(site):
    """Distance from the house centre to the lot's street edge along site.front."""
    f = np.asarray(site.front, 'f8')
    P = np.asarray(site.lawn, 'f8') - np.asarray(site.center, 'f8')
    return float(np.max(P @ f))


def _walls_by(site, sign, tol=0.3):
    f = np.asarray(site.front, 'f8')
    out = []
    for w in site.walls:
        d = float(np.dot(w.n, f))
        if (sign > 0 and d > 1 - tol) or (sign < 0 and d < -1 + tol) or (sign == 0 and abs(d) < tol):
            out.append(w)
    return sorted(out, key=lambda w: -w.length)


def _on_wall(w, t, out_in):
    a, b, n = np.asarray(w.a, 'f8'), np.asarray(w.b, 'f8'), np.asarray(w.n, 'f8')
    p = a + (b - a) * t + n * out_in
    return p, (b - a) / max(np.linalg.norm(b - a), 1e-9), n


# -- props ------------------------------------------------------------------------------

AC_OFF = 28.0          # AC unit centre from the wall face (pad edge 8 in off the wall)
CAN_OFF = 16.0         # trash can centre from the garage face
MAILBOX_CLEAR = 10 * FT  # mailbox post from every wall (street edge, never against the house)


def _side_score(site, n):
    """How 'side' a wall normal is: 1 = edge-on to the Front camera and not facing the street."""
    from .yard import view_fronts
    cam = view_fronts(site.front)[0]
    f = tuple(site.front)
    return 1.0 - max(abs(n[0] * cam[0] + n[1] * cam[1]), max(0.0, n[0] * f[0] + n[1] * f[1]))


def anchors(site):
    """Prop anchors shared by the props pass and the shrub keep-out (deterministic).
    ac: (x, y, nx, ny) against a side wall; trash: [(x, y, yaw, z)] on the drive by the
    garage face; mailbox: (x, y) at the road edge (see build_props)."""
    if site is None:
        return {}
    out = {}
    f = np.asarray(site.front, 'f8')
    beds = [b for b in (getattr(site, 'fbeds', ()) or ())]
    side_beds = sorted((b for b in beds if _side_score(site, b.n) > 0.65),
                       key=lambda b: (-round(_side_score(site, b.n), 2),
                                      -math.hypot(b.b[0] - b.a[0], b.b[1] - b.a[1]), b.rect))
    if side_beds:
        bd = side_beds[0]
        a, b = np.asarray(bd.a, 'f8'), np.asarray(bd.b, 'f8')
        t = 0.75 if np.dot(b - a, f) < 0 else 0.25           # toward the back of the house
        p = a + (b - a) * t + np.asarray(bd.n) * AC_OFF
        out['ac'] = (float(p[0]), float(p[1]), float(bd.n[0]), float(bd.n[1]))
    else:
        from .yard import layout_faces
        lay = getattr(site, 'layout', None)
        faces = layout_faces(lay) if lay else (site.walls or [])
        sides = sorted(faces, key=lambda w: (-round(_side_score(site, w.n), 2), w.a, w.b))
        if sides and _side_score(site, sides[0].n) > 0.65:
            w = sides[0]
            a, b = np.asarray(w.a, 'f8'), np.asarray(w.b, 'f8')
            t = 0.75 if np.dot(b - a, f) < 0 else 0.25
            p, _t, n = _on_wall(w, t, AC_OFF)
            out['ac'] = (float(p[0]), float(p[1]), float(n[0]), float(n[1]))
    if 'ac' in out and access_dist(site, out['ac'][0], out['ac'][1]) < AC_PAD_HALF + ACCESS_CLEAR:
        out.pop('ac', None)                                  # never in front of a door's stairs
    if 'ac' not in out or _in_bldg(site, out['ac'][0], out['ac'][1], 16.0):
        out.pop('ac', None)
        fb = _ac_fallback(site)
        if fb is not None:
            out['ac'] = fb
    drive, dz = _drive(site)
    if drive is not None:
        x0, y0, x1, y1 = drive
        dc = np.array(((x0 + x1) / 2, (y0 + y1) / 2))
        side = np.array((-f[1], f[0]))
        half_s = abs(np.dot((x1 - x0, y1 - y0), side)) / 2
        half_f = abs(np.dot((x1 - x0, y1 - y0), f)) / 2
        hb = site.house
        h_front = max(np.dot((hx, hy), f) for hx in (hb[0], hb[2]) for hy in (hb[1], hb[3]))
        d_back = float(np.dot(dc, f)) - half_f
        house_end = dc + f * (max(d_back, h_front) - float(np.dot(dc, f)))   # garage face on the drive
        s = 1.0 if (site.seed & 1) else -1.0                 # which side of the door
        yaw = math.atan2(side[1], side[0])
        out['trash'] = [(float(house_end[0] + side[0] * s * (half_s - 16.0 - k * 28.0) + f[0] * CAN_OFF),
                         float(house_end[1] + side[1] * s * (half_s - 16.0 - k * 28.0) + f[1] * CAN_OFF), yaw, float(dz))
                        for k in range(2)]
        out['trash'] = [t for t in out['trash'] if access_dist(site, t[0], t[1]) >= 14.0 + ACCESS_CLEAR]
        out['garage'] = (float(house_end[0]), float(house_end[1]))
    return out


AC_PAD_HALF = 20.0     # the 40 x 40 in condenser pad
AC_SLAB_CLEAR = 12.0   # pad edge clear of a drive / walk / sidewalk
AC_WALL_RANGE = (8.0, 60.0)   # unit centre from the nearest real wall / foundation face


def _ac_fallback(site):
    """No usable side-wall spot (no ground-floor exterior wall): the AC goes beside the nearest
    slab or pad edge instead - the floor / slab footprints and pads of the plan layout, AC_OFF out
    from an edge, outside every building, clear of drives and walks, on the lawn and within
    AC_WALL_RANGE of a real wall or foundation face.  Side faces first, then toward the back.
    None when the plan has no slab or pad, or no edge has room."""
    from .yard import poly_dist, _seg_pt_dist, rect_dist
    from .common import point_in_poly, point_in_rects
    from .hardscape import slabs
    lay = getattr(site, 'layout', None) or {}
    blockers = [tuple(r) for r in lay.get('blockers', []) or []]
    pads = sorted(set([tuple(r) for r in lay.get('rooms', []) or []] + blockers))
    if not pads:
        return None
    hard = slabs(getattr(site, 'hard', None))
    stems = [tuple(sg) for sg in lay.get('stems', []) or []]
    walls = [[tuple(p) for p in P] for P in lay.get('wall_polys', []) or []]
    f = np.asarray(site.front, 'f8')

    def face_dist(x, y):
        d = poly_dist(x, y, walls) if walls else 1e9
        return min([d] + [_seg_pt_dist(x, y, (s[0], s[1]), (s[2], s[3])) for s in stems])
    best = None
    for r in pads:
        x0, y0, x1, y1 = r
        for a, b, n in (((x0, y0), (x1, y0), (0.0, -1.0)), ((x1, y0), (x1, y1), (1.0, 0.0)),
                        ((x1, y1), (x0, y1), (0.0, 1.0)), ((x0, y1), (x0, y0), (-1.0, 0.0))):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L < 2 * AC_PAD_HALF + 12.0:
                continue
            for t in (0.25, 0.5, 0.75):
                e = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                x, y = e[0] + n[0] * AC_OFF, e[1] + n[1] * AC_OFF
                corners = [(x + sx * AC_PAD_HALF, y + sy * AC_PAD_HALF) for sx in (-1, 1) for sy in (-1, 1)]
                if _in_bldg(site, x, y, AC_PAD_HALF) or any(_in_bldg(site, cx, cy, 2.0) for cx, cy in corners):
                    continue
                if any(rect_dist(x, y, h) < AC_PAD_HALF + AC_SLAB_CLEAR for h in hard):
                    continue
                if any(point_in_rects(cx, cy, blockers, 0.5) for cx, cy in corners):
                    continue                              # not on a porch / deck / other slab
                if access_dist(site, x, y) < AC_PAD_HALF + ACCESS_CLEAR:
                    continue                              # nor in front of a door's stairs
                if not all(point_in_poly(cx, cy, site.lawn) for cx, cy in corners):
                    continue
                d = face_dist(x, y)
                if not (AC_WALL_RANGE[0] <= d <= AC_WALL_RANGE[1]):
                    continue
                c0 = _center(site)
                back = -float(np.dot((x - c0[0], y - c0[1]), f))
                key = (round(_side_score(site, n), 2), round(back / FT, 1), -r[0], -r[1], t)
                if best is None or key > best[0]:
                    best = (key, (float(x), float(y), float(n[0]), float(n[1])))
    return best[1] if best else None


def ac_pad(site, grow=2.0):
    """Plan corners of the AC condenser pad (40 x 40 in, + grow), None without an AC: the grass
    mask cuts it (breakup.build_mask) so no blade pokes through the pad on either path."""
    ac = anchors(site).get('ac') if site is not None else None
    if not ac:
        return None
    x, y, nx, ny = ac
    h = AC_PAD_HALF + grow
    t = (-ny, nx)
    return [(x + nx * a * h + t[0] * b * h, y + ny * a * h + t[1] * b * h)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _beds(m, site):
    """Mulch top (12 in cells, jittered tone) + 1.5 x 3.5 in black edging on the open sides."""
    beds = list(getattr(site, 'fbeds', ()) or ())
    if not beds:
        return 0
    rng = np.random.default_rng((site.seed ^ 0x5EED) & 0xFFFFFFFF)
    leaf_rng = np.random.default_rng((site.seed ^ 0x1EAF) & 0xFFFFFFFF)
    gz = site.ground_z
    from .clutter import litter
    for k, bd in enumerate(beds):
        z = gz + 1.0 + 0.02 * (k % 8)
        litter(m, bd, z, leaf_rng)                   # leaf litter on the mulch (Foliage)
        if getattr(bd, 'poly', None):
            _bed_oriented(m, bd, z, gz, rng)
            continue
        x0, y0, x1, y1 = bd.rect
        nx = max(1, int((x1 - x0) // 12.0))
        ny = max(1, int((y1 - y0) // 12.0))
        xs, ys = np.linspace(x0, x1, nx + 1), np.linspace(y0, y1, ny + 1)
        for i in range(nx):
            for j in range(ny):
                c = np.array(C_MULCH) * rng.uniform(0.8, 1.2) * np.array((1.0, rng.uniform(0.92, 1.05), 1.0))
                m.quad((xs[i], ys[j], z), (xs[i + 1], ys[j], z), (xs[i + 1], ys[j + 1], z), (xs[i], ys[j + 1], z),
                       tuple(c), 0.95, 0.0, n=(0.0, 0.0, 1.0))
        # edging on the three sides away from the wall
        n = bd.n
        sides = []
        if abs(n[1]) > 0.5:
            yo = y1 if n[1] > 0 else y0
            sides += [((x0 + x1) / 2, yo, x1 - x0, 1.5), (x0, (y0 + y1) / 2, 1.5, y1 - y0), (x1, (y0 + y1) / 2, 1.5, y1 - y0)]
        else:
            xo = x1 if n[0] > 0 else x0
            sides += [(xo, (y0 + y1) / 2, 1.5, y1 - y0), ((x0 + x1) / 2, y0, x1 - x0, 1.5), ((x0 + x1) / 2, y1, x1 - x0, 1.5)]
        for cx, cy, sx, sy in sides:
            m.box((cx, cy, gz - 1.0), (sx, sy, 4.5), 0.0, C_EDGING, 0.55, 0.0)
    return len(beds)


def _bed_oriented(m, bd, z, gz, rng):
    """An angled-wall bed: 12 in mulch cells laid along the wall, black edging on the outer
    edge and both ends (boxes yawed to the wall), same look as the axis-aligned beds."""
    a, b, n = np.asarray(bd.a, 'f8'), np.asarray(bd.b, 'f8'), np.asarray(bd.n, 'f8')
    L = float(np.linalg.norm(b - a))
    if L < 1e-6:
        return
    u = (b - a) / L
    D = max(abs(float(np.dot(np.asarray(p, 'f8') - a, n))) for p in bd.poly)
    ns, no = max(1, int(L // 12.0)), max(1, int(D // 12.0))
    ss, oo = np.linspace(0.0, L, ns + 1), np.linspace(0.0, D, no + 1)
    P = lambda s_, o_: tuple(a + u * s_ + n * o_) + (z,)
    for i in range(ns):
        for j in range(no):
            c = np.array(C_MULCH) * rng.uniform(0.8, 1.2) * np.array((1.0, rng.uniform(0.92, 1.05), 1.0))
            m.quad(P(ss[i], oo[j]), P(ss[i + 1], oo[j]), P(ss[i + 1], oo[j + 1]), P(ss[i], oo[j + 1]),
                   tuple(c), 0.95, 0.0, n=(0.0, 0.0, 1.0))
    yaw = math.atan2(u[1], u[0])
    for c, size in ((a + u * (L / 2) + n * D, (L, 1.5, 4.5)), (a + n * (D / 2), (1.5, D, 4.5)),
                    (b + n * (D / 2), (1.5, D, 4.5))):
        m.box((float(c[0]), float(c[1]), gz - 1.0), size, yaw, C_EDGING, 0.55, 0.0)


def _slab(m, r, z0, top, rng, f):
    """Concrete slab over plan rect r: panels on a ~10 ft joint grid (tone jitter per panel),
    dark joints between them, and the exposed edge faces."""
    x0, y0, x1, y1 = r
    if x1 - x0 < 6.0 or y1 - y0 < 6.0:
        return 0
    with m.wet('concrete'):
        return _slab_body(m, r, z0, top, rng, f)


def _slab_grade(r, f):
    """Pool share (POOL_LOW .. 1) at a plan point: the slab drains toward the street (+f), so its
    street end is the low end where water stands.  From the plan rect only, any structure."""
    x0, y0, x1, y1 = r
    ds = [x * f[0] + y * f[1] for x in (x0, x1) for y in (y0, y1)]
    lo, hi = min(ds), max(ds)

    def g(x, y):
        t = (x * f[0] + y * f[1] - lo) / (hi - lo) if hi - lo > 1e-6 else 1.0
        return POOL_LOW + (1.0 - POOL_LOW) * min(max(t, 0.0), 1.0)
    return g


def _slab_body(m, r, z0, top, rng, f):
    x0, y0, x1, y1 = r
    grade = _slab_grade(r, f)
    n0 = len(m.v)
    m.box(((x0 + x1) / 2, (y0 + y1) / 2, z0), (x1 - x0, y1 - y0, top - z0 - 0.15), 0.0, C_JOINT, 0.9)
    m.v[n0:] = [(*v[:12], v[12] * grade(v[0], v[1]), *v[13:]) for v in m.v[n0:]]   # joints: same grade
    nx = max(1, int(round((x1 - x0) / (JOINT_FT * FT))))
    ny = max(1, int(round((y1 - y0) / (JOINT_FT * FT))))
    xs, ys = np.linspace(x0, x1, nx + 1), np.linspace(y0, y1, ny + 1)
    g = 0.35                                    # half joint width (in)
    for i in range(nx):
        for j in range(ny):
            c = tuple(np.array(C_CONCRETE) * float(rng.uniform(0.9, 1.08)))
            a0, a1 = xs[i] + (g if i else 0.0), xs[i + 1] - (g if i < nx - 1 else 0.0)
            b0, b1 = ys[j] + (g if j else 0.0), ys[j + 1] - (g if j < ny - 1 else 0.0)
            m.quad((a0, b0, top), (a1, b0, top), (a1, b1, top), (a0, b1, top), c, 0.82, 0.0, n=(0.0, 0.0, 1.0),
                   pools=(grade(a0, b0), grade(a1, b0), grade(a1, b1), grade(a0, b1)))
    return nx * ny


def _sago(m, x, y, gz, rng):
    """Sago palm (cycad): stubby trunk + ~16 arching, tapering fronds (~3 ft spread)."""
    th = float(rng.uniform(6, 12))
    m.cyl((x, y, gz), 5.0, 4.0, th, C_SAGO_TRUNK, 0.9, 0.0, segs=8)
    n = 16
    for k in range(n):
        az = 2 * math.pi * k / n + float(rng.uniform(-0.12, 0.12))
        L = float(rng.uniform(26, 36))
        rise = float(rng.uniform(0.5, 0.9))
        d = np.array((math.cos(az), math.sin(az), 0.0))
        side = np.array((-d[1], d[0], 0.0))
        pts, wid = [], []
        for i in range(6):
            t = i / 5
            pts.append(np.array((x, y, gz + th)) + d * L * t + np.array((0, 0, L * (rise * t - 0.75 * t * t))))
            wid.append(3.8 * (1 - t) + 0.6)
        col = tuple(np.array(C_SAGO) * float(rng.uniform(0.85, 1.2)))
        for i in range(5):
            a, b = pts[i], pts[i + 1]
            m.quad2(a - side * wid[i], b - side * wid[i + 1], b + side * wid[i + 1], a + side * wid[i], col, 0.45, 0.0)


def _fountain(m, x, y, gz, rng):
    """Purple fountain grass clump: ~40 arching blades + tan seed plumes (~3 ft)."""
    for k in range(40):
        az = float(rng.uniform(0, 2 * math.pi))
        L = float(rng.uniform(22, 34))
        lean = float(rng.uniform(0.25, 0.7))
        d = np.array((math.cos(az), math.sin(az), 0.0))
        side = np.array((-d[1], d[0], 0.0)) * 0.45
        base = np.array((x, y, gz)) + d * float(rng.uniform(0, 5))
        pts = [base + d * L * lean * t * t + np.array((0, 0, L * t * (1 - 0.35 * t))) for t in (0.0, 0.35, 0.7, 1.0)]
        col = tuple(np.array(C_FOUNTAIN) * float(rng.uniform(0.8, 1.25)))
        for i in range(3):
            w0, w1 = 1.0 - i * 0.3, 1.0 - (i + 1) * 0.3
            m.quad2(pts[i] - side * w0, pts[i + 1] - side * w1, pts[i + 1] + side * w1, pts[i] + side * w0, col, 0.7, 0.0)
        if k % 3 == 0:                                   # plume: a tan spike off the blade tip
            tip = pts[-1]
            up = np.array((d[0] * 0.4, d[1] * 0.4, 1.0))
            up /= np.linalg.norm(up)
            m.quad2(tip - side * 1.6, tip + up * 9 - side * 0.4, tip + up * 9 + side * 0.4, tip + side * 1.6, C_PLUME, 0.8, 0.0)


def _hardscape(m, site, rng, accents=True):
    """QB-15t: concrete drive (only the part beyond a drawn slab) + walk, accent plants in
    mulch rings.  Returns placements for `where`."""
    hard = getattr(site, 'hard', None)
    if not hard:
        return {}
    gz = site.ground_z
    f = np.asarray(hard.get('front') or site.front, 'f8')
    out = {}
    drive = hard.get('drive')
    if drive is not None:
        r, top = _drive(site)
        drawn = hard.get('drawn')
        if hard.get('drive_drawn') and drawn is not None:
            r = _beyond(r, drawn, f)
        if r is not None and _slab(m, r, gz - 1.0, top, rng, f):
            out['drive'] = [round(v, 1) for v in r]
    walks = [w for w in hard.get('walks') or () if _slab(m, tuple(w), gz - 1.0, gz + SLAB_TOP - 1.0, rng, f)]
    if walks:
        out['walks'] = len(walks)
    sw = hard.get('sidewalk')
    if sw is not None:
        d = tuple(drive) if drive is not None else None
        for piece in _minus(tuple(sw), d):          # the drive runs through it at its own level
            _slab(m, piece, gz - 1.0, gz + SLAB_TOP - 0.5, rng, f)
        out['sidewalk'] = True
    acc = []
    for x, y, kind in (hard.get('accents') or ()) if accents else ():
        ring = 22.0
        segs = 14
        with m.wet('mulch'):                                 # mulch: darkens like CP soil, faint sheen
            for k in range(segs):
                a0, a1 = 2 * math.pi * k / segs, 2 * math.pi * (k + 1) / segs
                m.tri((x, y, gz + 1.2), (x + ring * math.cos(a0), y + ring * math.sin(a0), gz + 1.2),
                      (x + ring * math.cos(a1), y + ring * math.sin(a1), gz + 1.2), (0.0, 0.0, 1.0), C_MULCH, 0.95, 0.0)
        with m.wet('foliage'):                               # leaves (no puddles, no roof film)
            (_sago if kind == 'sago' else _fountain)(m, x, y, gz + 1.2, rng)
        acc.append(kind)
    if acc:
        out['accents'] = acc
    return out


def _minus(r, cut):
    """Rect r minus the cross rect `cut` (pieces left and right / above and below)."""
    if cut is None or _overlap_area(r, cut) <= 0:
        return [r]
    x0, y0, x1, y1 = r
    if (x1 - x0) >= (y1 - y0):
        return [p for p in ((x0, y0, cut[0], y1), (cut[2], y0, x1, y1)) if p[2] - p[0] > 6.0]
    return [p for p in ((x0, y0, x1, cut[1]), (x0, cut[3], x1, y1)) if p[3] - p[1] > 6.0]


def _overlap_area(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(w, 0.0) * max(h, 0.0)


def _beyond(r, drawn, f):
    """The part of drive rect r past the drawn slab along f (None when nothing is left)."""
    x0, y0, x1, y1 = r
    if f[0] > 0.5:
        x0 = max(x0, drawn[2])
    elif f[0] < -0.5:
        x1 = min(x1, drawn[0])
    elif f[1] > 0.5:
        y0 = max(y0, drawn[3])
    else:
        y1 = min(y1, drawn[1])
    return (x0, y0, x1, y1) if x1 - x0 > 6.0 and y1 - y0 > 6.0 else None


# -- service drop -----------------------------------------------------------------
# The wire runs from the pole to a weatherhead 1-2 ft below the eave of the
# pole-facing EAVE-SIDE wall (not a gable end, so the span never runs in front
# of a gable face), then a riser down that wall to the meter at 5.5 ft.  Eave
# height comes from that wall's own top / soffit / fascia in the plan meshes,
# never a fixture constant.  A 12 ft minimum mast still applies on low / flat
# roofs.  The wire must never cross or pass through a wall or roof.
POLE_H = 34 * FT
EAVE_OUT = 16.0          # weatherhead just past the wall face (roof-edge line)
CORNER_IN = 36.0         # keep the mast off the exact corner
METER_H = 66.0           # meter centre above grade
EAVE_BELOW = (12.0, 24.0)  # weatherhead 1-2 ft below the eave
MIN_DROP_H = 12 * FT     # minimum attachment height above grade (low / flat roofs)
DROP_WALL_THICK = 8.0    # wall-volume half-thickness for the geometric test
DROP_END = 18.0          # last inches at the weatherhead may reach the roof edge
GABLE_INSET = 36.0       # drop may graze a gable's corner, not its face
GABLE_EDGE = 6.0         # keep the weatherhead this far off a gable triangle's end on a mixed face


def pole_xy(site):
    """Plan (x, y) of the utility pole: just behind the street edge, on a side lot line."""
    f = np.asarray(site.front, 'f8')
    side = np.array((-f[1], f[0]))
    P = np.asarray(site.lawn, 'f8') - np.asarray(site.center, 'f8')
    edge = float(np.max(P @ -side))
    return np.asarray(site.center, 'f8') + f * (_street_dist(site) + 5 * FT) - side * max(edge, 25 * FT)


def _closest_on_seg(p, a, b):
    ab = np.asarray(b, 'f8')[:2] - np.asarray(a, 'f8')[:2]
    p = np.asarray(p, 'f8')[:2]
    L2 = float(np.dot(ab, ab)) or 1e-12
    t = float(np.clip(np.dot(p - np.asarray(a, 'f8')[:2], ab) / L2, 0.0, 1.0))
    return t, np.asarray(a, 'f8')[:2] + ab * t


def _edges(site):
    """Eave faces when the Site was built from plan meshes; otherwise the walls,
    with stacked-face tops merged so a constructed two-story still works."""
    ev = list(getattr(site, 'eaves', None) or ())
    if ev:
        return ev
    from .common import Eave
    out = []
    for w in site.walls:
        z = _eave_z(site, w, ((np.asarray(w.a, 'f8') + np.asarray(w.b, 'f8')) / 2)[:2])
        out.append(Eave(a=w.a, b=w.b, n=w.n, z=z, gable=bool(getattr(w, 'gable', False)),
                        z0=float(w.z0), z1=float(w.z1) if w.z1 is not None else z))
    return out


def _eave_z(site, w, p):
    """Eave height at p: Eave.z when present, else the tallest stacked wall face."""
    if getattr(w, 'z', None) is not None and float(w.z) < 1e8:
        z = float(w.z)
        if math.isfinite(z) and z > -1e6:
            return z
    n = np.asarray(w.n, 'f8')[:2]
    n = n / max(float(np.linalg.norm(n)), 1e-9)
    z = float(w.z1) if (w.z1 is not None and w.z1 < 1e8) else float(site.house_top)
    for u in list(getattr(site, 'eaves', None) or ()) + list(site.walls):
        un = np.asarray(u.n, 'f8')[:2]
        if float(np.dot(un, n)) < 0.85:
            continue
        _t, q = _closest_on_seg(p, u.a, u.b)
        uz = getattr(u, 'z', None)
        uz = float(uz) if uz is not None else (float(u.z1) if u.z1 is not None and u.z1 < 1e8 else None)
        if np.linalg.norm(q - np.asarray(p, 'f8')[:2]) < 8.0 and uz is not None and uz < 1e8:
            z = max(z, float(uz))
    if not math.isfinite(z) or z > 1e7:
        z = float(site.house_top)
    return z


def _weatherhead_z(eave_z, gz):
    """1-2 ft below the eave, but never under the 12 ft minimum (mast on low roofs)."""
    lo, hi = eave_z - EAVE_BELOW[1], eave_z - EAVE_BELOW[0]
    return max(0.5 * (lo + hi), gz + MIN_DROP_H)


def drop_pts(p0, p1, sag, segs=16):
    """Catenary-ish polyline (parabola, sag inches at mid-span), same shape as _Mesh.wire."""
    p0, p1 = np.asarray(p0, 'f8'), np.asarray(p1, 'f8')
    d = p1 - p0
    u = np.linspace(0.0, 1.0, segs + 1)
    return p0 + d * u[:, None] - np.column_stack((np.zeros(len(u)), np.zeros(len(u)), 4 * sag * u * (1 - u)))


def _slide_clear(site, a, ab, L, t, lo, hi):
    """The mast and meter point nearest ``t`` along the wall that is at least 36 in from every
    door's stairs, landing, deck, porch and awning (None when the wall has no such spot)."""
    from .yard import access_dist, ACCESS_CLEAR

    def ok(tt):
        p = a + ab * tt
        return access_dist(site, float(p[0]), float(p[1])) >= ACCESS_CLEAR
    if ok(t):
        return t
    cands = sorted(np.linspace(lo, hi, max(3, int(L / 6.0))), key=lambda c: abs(c - t))
    for c in cands:
        if ok(float(c)):
            return float(c)
    return None


def eave_intervals(e, L=None):
    """Where along face ``e`` (inches from e.a) a weatherhead may go: under a real roof eave and
    off every gable triangle, from the roof geometry (Eave.eave_spans / gable_spans).  Faces built
    without roof triangles (eave_spans None) fall back to the whole-face gable flag: the whole
    face when it is not a gable, else nothing."""
    if L is None:
        L = float(np.linalg.norm(np.asarray(e.b, 'f8')[:2] - np.asarray(e.a, 'f8')[:2]))
    es = getattr(e, 'eave_spans', None)
    if es is None:
        return [] if getattr(e, 'gable', False) else [(0.0, L)]
    out = []
    for s0, s1 in es:
        segs = [(max(0.0, float(s0)), min(L, float(s1)))]
        for g0, g1 in getattr(e, 'gable_spans', ()) or ():
            g0, g1 = float(g0) - GABLE_EDGE, float(g1) + GABLE_EDGE
            nxt = []
            for a, b in segs:
                if g1 <= a or g0 >= b:
                    nxt.append((a, b))
                    continue
                if g0 > a:
                    nxt.append((a, g0))
                if g1 < b:
                    nxt.append((g1, b))
            segs = nxt
        out.extend((a, b) for a, b in segs if b - a >= 12.0)
    return out


def drop_on_eave(site, drop):
    """True if the drop's weatherhead face point lies under a roof eave of its wall (and off its
    gable triangles), judged from the roof geometry the Site was built from."""
    if site is None or drop is None:
        return False
    w = drop['wall']
    a = np.asarray(w.a, 'f8')[:2]
    ab = np.asarray(w.b, 'f8')[:2] - a
    L = float(np.linalg.norm(ab)) or 1.0
    s = float((np.asarray(drop['face'][:2], 'f8') - a) @ (ab / L))
    return any(s0 - 0.5 <= s <= s1 + 0.5 for s0, s1 in eave_intervals(w, L))


def _drop_pick(site, pole, items):
    """Best (key, wall, point, normal) over (wall, s0, s1) spans: nearest to the pole, facing it."""
    best = None
    for w, s0, s1 in items:
        a, b = np.asarray(w.a, 'f8')[:2], np.asarray(w.b, 'f8')[:2]
        ab = b - a
        L = float(np.linalg.norm(ab))
        if L < 24.0:
            continue
        n = np.asarray(w.n, 'f8')[:2]
        n = n / max(float(np.linalg.norm(n)), 1e-9)
        if s0 <= 0.0 and s1 >= L:
            lo, hi = (CORNER_IN / L, 1.0 - CORNER_IN / L) if L > 2 * CORNER_IN + 1.0 else (0.15, 0.85)
        else:
            lo, hi = max(s0, CORNER_IN) / L, min(s1, L - CORNER_IN) / L
            if hi - lo < 6.0 / L:
                lo = hi = 0.5 * (s0 + s1) / L           # short eave run near a corner: its middle
        t = float(np.clip(np.dot(pole - a, ab) / (L * L), lo, hi))
        t = _slide_clear(site, a, ab, L, t, lo, hi)
        if t is None:
            continue                                  # no spot on this span clear of every stair / awning
        pnt = a + ab * t
        outward = float(np.dot(pole - pnt, n))
        if outward <= 6.0:
            continue
        d = float(np.linalg.norm(pole - pnt))
        key = (d, -outward / max(d, 1e-9))
        if best is None or key < best[0]:
            best = (key, w, pnt, n)
    return best



# -- CQ Walk #34: service mast / meter off decks, porches and their railings ---------------
# The site's wall list is built from plan rects of every ground-reaching mesh, so a deck or
# porch railing (or the bounding box of an L-shaped deck) can become an "exterior wall" and
# the mast / meter then stands on the railing or inside the deck (Modern A-Frame Cabin:
# front 28' x 6' deck).  When the normal pick lands within DECK_DROP_CLEAR of deck / porch /
# rail geometry, pick again keeping every candidate that far off decks and within
# WALL_NEAR_SOLID of the building itself.
DECK_DROP_CLEAR = 6.0     # mast / meter wall point this far (plan inches) off any deck / porch / rail
DECK_DROP_TRIGGER = 4.5   # re-pick only when the normal pick is this close (railing outer faces sit ~1-4 in off)
WALL_NEAR_SOLID = 12.0    # ... and no farther than this from the building outline
DROP_OPENING_CLEAR = 12.0 # prefer a spot this far from doors / windows on the same wall


def deck_dist(site, x, y):
    """Plan distance from (x, y) to the nearest deck / porch / rail triangle (1e9 when none)."""
    T = getattr(site, 'deck_tris', None)
    if T is None:
        return 1e9
    T = np.asarray(T, 'f8')
    if not len(T):
        return 1e9
    p = np.array((float(x), float(y)))
    a, b, c = T[:, 0], T[:, 1], T[:, 2]
    best = np.full(len(T), np.inf)
    for u, v in ((a, b), (b, c), (c, a)):
        d = v - u
        L2 = (d * d).sum(1)
        t = np.clip(((p - u) * d).sum(1) / np.maximum(L2, 1e-12), 0.0, 1.0)
        t[L2 < 1e-12] = 0.0
        best = np.minimum(best, np.hypot(*(p - (u + d * t[:, None])).T))
    cr = lambda u, v: (v[:, 0] - u[:, 0]) * (p[1] - u[:, 1]) - (v[:, 1] - u[:, 1]) * (p[0] - u[:, 0])
    c1, c2, c3 = cr(a, b), cr(b, c), cr(c, a)
    area2 = np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1]))
    inside = (((c1 >= 0) & (c2 >= 0) & (c3 >= 0)) | ((c1 <= 0) & (c2 <= 0) & (c3 <= 0))) & (area2 > 1.0)
    best[inside] = 0.0
    return float(best.min())


def _solid_dist(site, x, y):
    from .yard import poly_dist
    S = list(getattr(site, 'solids', None) or ())
    if not S:
        return 0.0
    return float(poly_dist(float(x), float(y), S))


def _opening_dist(site, x, y):
    best = 1e9
    for r in getattr(site, 'drop_openings', None) or ():
        dx = max(r[0] - x, 0.0, x - r[2])
        dy = max(r[1] - y, 0.0, y - r[3])
        best = min(best, math.hypot(dx, dy))
    return best


def drop_on_deck(site, drop):
    """True if the service drop's wall point sits on / within DECK_DROP_CLEAR of a deck, porch or railing."""
    if site is None or drop is None:
        return False
    f = drop['face']
    return deck_dist(site, f[0], f[1]) <= DECK_DROP_TRIGGER


def _drop_pick_clear(site, pole, items, openings=True, facing=True):
    """Like _drop_pick, but every candidate must be DECK_DROP_CLEAR off decks / porches / rails and
    within WALL_NEAR_SOLID of the building; with openings also DROP_OPENING_CLEAR off doors /
    windows; with facing False a wall that does not face the pole may be used."""
    from .yard import access_dist, ACCESS_CLEAR
    best = None
    for w, s0, s1 in items:
        a, b = np.asarray(w.a, 'f8')[:2], np.asarray(w.b, 'f8')[:2]
        ab = b - a
        Lw = float(np.linalg.norm(ab))
        if Lw < 24.0:
            continue
        n = np.asarray(w.n, 'f8')[:2]
        n = n / max(float(np.linalg.norm(n)), 1e-9)
        if s0 <= 0.0 and s1 >= Lw:
            lo, hi = (CORNER_IN / Lw, 1.0 - CORNER_IN / Lw) if Lw > 2 * CORNER_IN + 1.0 else (0.15, 0.85)
        else:
            lo, hi = max(s0, CORNER_IN) / Lw, min(s1, Lw - CORNER_IN) / Lw
            if hi - lo < 6.0 / Lw:
                lo = hi = 0.5 * (s0 + s1) / Lw
        t = float(np.clip(np.dot(pole - a, ab) / (Lw * Lw), lo, hi))
        cands = sorted(set([t] + [float(c) for c in np.linspace(lo, hi, max(3, int(Lw / 6.0)))]),
                       key=lambda c: abs(c - t))
        for c in cands:
            pnt = a + ab * c
            x, y = float(pnt[0]), float(pnt[1])
            if access_dist(site, x, y) < ACCESS_CLEAR:
                continue
            if deck_dist(site, x, y) <= DECK_DROP_CLEAR:
                continue
            if _solid_dist(site, x, y) > WALL_NEAR_SOLID:
                continue
            if openings and _opening_dist(site, x, y) < DROP_OPENING_CLEAR:
                continue
            outward = float(np.dot(pole - pnt, n))
            if facing and outward <= 6.0:
                continue
            d = float(np.linalg.norm(pole - pnt))
            key = (d, -outward / max(d, 1e-9))
            if best is None or key < best[0]:
                best = (key, w, pnt, n)
            break
    return best

def service_drop(site):
    """Route the drop from the pole to a weatherhead on the roof edge of the wall
    facing the pole, then a riser down that wall to the meter.  None when the site
    has no usable wall or the pole sits in a footprint.  Dict keys: pole (x, y),
    low, attach, meter (each a 3-vector), eave_z, sag, wall, pts (N, 3), face
    (x, y, nx, ny) of the wall point under the weatherhead.

    The weatherhead goes under an EAVE: the spans of each face where a roof's low edge runs
    (from the roof triangles, so it follows the ridge whichever way the roof is framed) minus
    the gable triangles.  Only when no eave span faces the pole does it fall back to any wall."""
    if site is None or not site.walls:
        return None
    pole = pole_xy(site)
    if _in_house(site, float(pole[0]), float(pole[1]), 24.0):
        return None
    gz = float(site.ground_z)
    edges = _edges(site)
    eave_items = [(w, s0, s1) for w in edges for s0, s1 in eave_intervals(w)]
    any_items = [(w, 0.0, float(np.linalg.norm(np.asarray(w.b, 'f8')[:2] - np.asarray(w.a, 'f8')[:2])))
                 for w in edges]
    best = _drop_pick(site, pole, eave_items) or _drop_pick(site, pole, any_items)
    if best is None:
        return None
    _dt = getattr(site, 'deck_tris', None)
    if _dt is not None and len(_dt) and deck_dist(site, float(best[2][0]), float(best[2][1])) <= DECK_DROP_TRIGGER:
        # CQ Walk #34: the normal pick landed on a deck / porch / railing -> re-pick on the building
        for _op, _fc in ((True, True), (False, True), (True, False), (False, False)):
            alt = (_drop_pick_clear(site, pole, eave_items, _op, _fc)
                   or _drop_pick_clear(site, pole, any_items, _op, _fc))
            if alt is not None:
                best = alt
                break
    _key, w, p, n = best
    if getattr(site, 'ext_wall_runs', None) and \
            (ext_wall_dist(site, float(p[0]), float(p[1])) > EXT_WALL_NEAR
             or _opening_dist(site, float(p[0]), float(p[1])) < DROP_ON_OPENING):
        # not on a real exterior wall face / past its corner: pick on the real walls
        alt = _pick_on_ext_walls(site, pole)
        if alt is not None:
            w, p, n = alt
    # Pueblo Revival Adobe: the mast sat beside a window shutter and the drop ran past the
    # window.  Only when the kept pick is beside a shutter, move it to a real wall face
    # clear of shutters, openings, decks and porches.
    if getattr(site, 'parapet', False) and getattr(site, 'drop_shutters', None) and \
            SHUTTER_NEAR < _shutter_dist(site, float(p[0]), float(p[1])) < SHUTTER_CLEAR:
        alt = _pick_clear_of_shutters(site, pole)
        if alt is not None:
            w, p, n = alt
    return _make_drop(site, pole, w, p, n)


SHUTTER_CLEAR = 36.0   # mast wall point this far (plan inches) from any shutter
SHUTTER_NEAR = 18.0    # a mast already on a shutter (closer than this) is left to the opening checks


def _shutter_dist(site, x, y):
    best = 1e9
    for r in getattr(site, 'drop_shutters', None) or ():
        dx = max(r[0] - x, 0.0, x - r[2])
        dy = max(r[1] - y, 0.0, y - r[3])
        best = min(best, math.hypot(dx, dy))
    return best


def _pick_clear_of_shutters(site, pole):
    """Best real-wall spot at least SHUTTER_CLEAR from shutters and DROP_OPENING_CLEAR from
    openings, whose wire does not cross the building or a gable.  None if none qualifies."""
    for _key, w, p, n in _ext_wall_candidates(site, pole)[:400]:
        x, y = float(p[0]), float(p[1])
        if _shutter_dist(site, x, y) < SHUTTER_CLEAR:
            continue
        if _opening_dist(site, x, y) < DROP_OPENING_CLEAR:
            continue
        d = _make_drop(site, pole, w, p, n)
        if not drop_hits_building(site, d) and not drop_crosses_gable(site, d):
            return w, p, n
    return None



# -- service mast on a real exterior wall, between its corners ---------------------------
# The site's wall list is built from plan rects, so a foundation / porch bounding box or
# the lawn mesh can stretch an "exterior wall" past the house corners (American Foursquare:
# mast at (-208, -176), on the rear wall line but 37 in past the NW corner).  When the
# picked wall point is not within EXT_WALL_NEAR of a real exterior wall face and inside
# that face's span, pick again on the real exterior wall runs (site.ext_wall_runs),
# between the run ends, clear of decks / porches / porch roofs / railings, doors and
# windows, and off door access areas.  A pick that already sits on a real wall is kept.
EXT_WALL_NEAR = 6.0       # mast wall point this close (plan inches) to a real exterior wall face
EXT_WALL_INSET = 12.0     # keep the mast this far from the ends (corners) of a wall run
DROP_ON_OPENING = 6.0     # re-pick when the mast wall point is on (this close to) a door / window leaf


def _seg_proj(p, a, b):
    """(distance, along-distance from a, length) of plan point p to segment a-b."""
    a = np.asarray(a, 'f8')[:2]
    b = np.asarray(b, 'f8')[:2]
    p = np.asarray(p, 'f8')[:2]
    ab = b - a
    Ln = float(np.linalg.norm(ab))
    if Ln < 1e-9:
        return float(np.linalg.norm(p - a)), 0.0, 0.0
    s = float(np.dot(p - a, ab)) / Ln
    q = a + ab * (min(max(s, 0.0), Ln) / Ln)
    return float(np.linalg.norm(p - q)), s, Ln


def ext_wall_dist(site, x, y):
    """Plan distance from (x, y) to the nearest real exterior wall face, clamped to the
    face's ends (1e9 when the site has no cladding runs)."""
    runs = getattr(site, 'ext_wall_runs', None) or ()
    if not runs:
        return 1e9
    return min(_seg_proj((x, y), r[:2], r[2:])[0] for r in runs)


def drop_on_ext_wall(site, drop):
    """True when the drop's wall point is within EXT_WALL_NEAR of a real exterior wall
    face and within that face's span (or the site carries no cladding runs)."""
    if drop is None or not (getattr(site, 'ext_wall_runs', None) or ()):
        return True
    f = drop['face']
    return ext_wall_dist(site, f[0], f[1]) <= EXT_WALL_NEAR


def _seg_cross(p0, p1, a, b):
    r = np.asarray(p1, 'f8') - np.asarray(p0, 'f8')
    s = np.asarray(b, 'f8') - np.asarray(a, 'f8')
    den = float(r[0] * s[1] - r[1] * s[0])
    if abs(den) < 1e-9:
        return False
    c = np.asarray(a, 'f8') - np.asarray(p0, 'f8')
    t = float(c[0] * s[1] - c[1] * s[0]) / den
    u = float(c[0] * r[1] - c[1] * r[0]) / den
    return 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0


def _face_exposed(runs, p, n, reach=72.0):
    """No other wall face stands in front of p along n within reach (exterior side)."""
    q0 = p + n * 1.5
    q1 = p + n * reach
    for r in runs:
        if _seg_cross(q0, q1, r[:2], r[2:]):
            return False
    return True


def _ext_wall_candidates(site, pole):
    """Candidate (key, wall, point, normal) spots on the real exterior wall runs, best first:
    facing the pole and 12 in off doors / windows first, then without those preferences."""
    from .yard import access_dist, ACCESS_CLEAR
    from .common import Eave
    runs = [tuple(float(v) for v in r) for r in (getattr(site, 'ext_wall_runs', None) or ())]
    pole = np.asarray(pole, 'f8')[:2]
    out = []
    seen = set()
    for pass_i in range(4):
        facing = pass_i < 2
        openings = pass_i % 2 == 0
        found = []
        for r in runs:
            a = np.array(r[:2], 'f8')
            b = np.array(r[2:], 'f8')
            ab = b - a
            Ln = float(np.linalg.norm(ab))
            if Ln < 24.0:
                continue
            u = ab / Ln
            inset = min(EXT_WALL_INSET, 0.25 * Ln)
            lo, hi = inset, Ln - inset
            ss = [float(c) for c in np.linspace(lo, hi, max(2, int((hi - lo) / 6.0) + 1))]
            for n in (np.array((-u[1], u[0])), np.array((u[1], -u[0]))):
                for s in ss:
                    p = a + u * s
                    x, y = float(p[0]), float(p[1])
                    outward = float(np.dot(pole - p, n))
                    if facing and outward <= 6.0:
                        continue
                    if not _face_exposed(runs, p, n):
                        continue
                    if deck_dist(site, x, y) <= DECK_DROP_CLEAR:
                        continue
                    if openings and _opening_dist(site, x, y) < DROP_OPENING_CLEAR:
                        continue
                    if access_dist(site, x, y) < ACCESS_CLEAR:
                        continue
                    d = float(np.linalg.norm(pole - p))
                    key = (d, -outward / max(d, 1e-9))
                    w = Eave(a=(float(a[0]), float(a[1])), b=(float(b[0]), float(b[1])),
                             n=(float(n[0]), float(n[1])), z=None, z0=float(site.ground_z),
                             z1=float(site.house_top))
                    found.append((key, w, p, n))
        found.sort(key=lambda c: c[0])
        for c in found:
            k = (round(float(c[2][0]), 1), round(float(c[2][1]), 1),
                 round(float(c[3][0]), 1), round(float(c[3][1]), 1))
            if k in seen:
                continue
            seen.add(k)
            out.append(c)
    return out


def _make_drop(site, pole, w, p, n):
    gz = float(site.ground_z)
    pole = np.asarray(pole, 'f8')[:2]
    eave_z = _eave_z(site, w, p)
    att = np.array((p[0] + n[0] * EAVE_OUT, p[1] + n[1] * EAVE_OUT,
                    _weatherhead_z(eave_z, gz)))
    meter = np.array((p[0] + n[0] * 3.0, p[1] + n[1] * 3.0, gz + METER_H))
    low = np.array((pole[0], pole[1], gz + POLE_H - 84.0))
    span = float(np.linalg.norm(att - low))
    sag = float(min(max(0.045 * span, 16.0), 60.0))
    return {'pole': (float(pole[0]), float(pole[1])), 'low': low, 'attach': att,
            'meter': meter, 'eave_z': float(eave_z), 'sag': sag, 'wall': w,
            'pts': drop_pts(low, att, sag),
            'face': (float(p[0]), float(p[1]), float(n[0]), float(n[1]))}


def _pick_on_ext_walls(site, pole):
    """Best real-wall spot whose service wire does not cross the building or a gable face
    (falls back to the best real-wall spot, then None)."""
    first = None
    for _key, w, p, n in _ext_wall_candidates(site, pole)[:400]:
        if first is None:
            first = (w, p, n)
        d = _make_drop(site, pole, w, p, n)
        if not drop_hits_building(site, d) and not drop_crosses_gable(site, d):
            return w, p, n
    return first

def drop_crosses_gable(site, drop, inset=GABLE_INSET, end_in=DROP_END):
    """True if the drop span runs in front of a gable face (not just past a corner)."""
    if site is None or drop is None:
        return False
    pts = np.asarray(drop['pts'], 'f8')
    att = np.asarray(drop['attach'], 'f8')
    for e in _edges(site):
        if not getattr(e, 'gable', False):
            continue
        a, b = np.asarray(e.a, 'f8')[:2], np.asarray(e.b, 'f8')[:2]
        n = np.asarray(e.n, 'f8')[:2]
        n = n / max(float(np.linalg.norm(n)), 1e-9)
        L = float(np.linalg.norm(b - a)) or 1.0
        gs = tuple(getattr(e, 'gable_spans', ()) or ())
        if getattr(e, 'eave_spans', None) is not None and gs:
            # mixed face (an eave run and a gable on one wall line): only the gable triangles count
            wins = [((g0 + min(inset, 0.25 * (g1 - g0))) / L, (g1 - min(inset, 0.25 * (g1 - g0))) / L)
                    for g0, g1 in gs]
        else:
            wins = [(inset / L, 1.0 - inset / L) if L > 2 * inset else (0.2, 0.8)]
        for p in list(pts) + [0.5 * (u + v) for u, v in zip(pts[:-1], pts[1:])]:
            p = np.asarray(p, 'f8')
            if np.linalg.norm(p[:2] - att[:2]) <= end_in:
                continue
            t, q = _closest_on_seg(p[:2], a, b)
            out = float(np.dot(p[:2] - q, n))
            if out > 2.0 and any(lo < t < hi for lo, hi in wins):
                return True
    return False


def drop_hits_building(site, drop, end_in=DROP_END):
    """True if the drop polyline crosses a building footprint or wall volume.
    The last `end_in` inches at the weatherhead may reach the roof edge."""
    if site is None or drop is None:
        return False
    pts = np.asarray(drop['pts'], 'f8')
    att = np.asarray(drop['attach'], 'f8')
    for p in list(pts) + [0.5 * (a + b) for a, b in zip(pts[:-1], pts[1:])]:
        p = np.asarray(p, 'f8')
        if np.linalg.norm(p[:2] - att[:2]) <= end_in:
            continue
        if _in_house(site, float(p[0]), float(p[1]), 2.0):
            return True
        if _in_wall_volume(site, float(p[0]), float(p[1]), float(p[2])):
            return True
    return False


def _in_wall_volume(site, x, y, z):
    p = np.array((x, y), 'f8')
    for w in site.walls:
        _t, q = _closest_on_seg(p, w.a, w.b)
        if np.linalg.norm(p - q) > DROP_WALL_THICK:
            continue
        z0 = float(w.z0)
        z1 = float(w.z1) if (w.z1 is not None and w.z1 < 1e8) else float(site.house_top)
        if z0 - 1.0 <= z <= z1 + 1.0:
            return True
    return False



def _meter_wall_extras(m, site, drop, rng, ac=None):
    """Hose bib, dryer vent, and AC lineset on the meter wall.  Seeded from the
    plan position.  If a condenser is already on the lot, the lineset runs
    toward it; otherwise a short stub at the wall.  A handful of boxes and
    short cylinders (kept under the 0.02 ms per-frame budget)."""
    gz = float(site.ground_z)
    w = drop['wall']
    a, b = np.asarray(w.a, 'f8')[:2], np.asarray(w.b, 'f8')[:2]
    fx, fy, nx, ny = drop['face']
    n = np.array((nx, ny), 'f8')
    n = n / max(float(np.linalg.norm(n)), 1e-9)
    n3 = np.array((n[0], n[1], 0.0), 'f8')
    tang = b - a
    L = float(np.linalg.norm(tang))
    if L < 24.0:
        return {}
    u = tang / L
    u3 = np.array((u[0], u[1], 0.0), 'f8')
    s0 = float(np.dot(np.array((fx, fy), 'f8') - a, u))
    smin, smax = 12.0, L - 12.0
    if smax <= smin + 8.0:
        return {}
    sign = 1.0 if (smax - s0) >= (s0 - smin) else -1.0

    def clamp(s):
        return float(min(max(s, smin), smax))

    def at(s, out, z):
        q = a + u * clamp(s) + n * out
        return np.array((q[0], q[1], z), 'f8')

    yaw = math.atan2(nx, -ny)   # flush to the wall (same as the meter box)
    where = {}
    # hose bib ~2.5-4 ft from the meter, 18 in above grade (brass sillcock)
    hs = s0 + sign * (30.0 + 18.0 * float(rng.random()))
    hb = at(hs, 2.0, gz + 18.0)
    C_BRASS = (0.72, 0.52, 0.18)
    m.box((hb[0] - n[0] * 0.5, hb[1] - n[1] * 0.5, hb[2] - 2.5), (3.5, 1.2, 5.0), yaw, C_BRASS, 0.35, 0.8)
    m.cyl(hb, 0.7, 0.7, 3.0, C_BRASS, 0.3, 0.85, 6, True, axis=(n[0], n[1], 0.0))
    spout = hb + n3 * 3.0
    m.cyl(spout, 0.45, 0.45, 2.2, C_BRASS, 0.3, 0.85, 6, True, axis=(n[0], n[1], 0.0))
    m.cyl(spout + n3 * 2.0, 0.4, 0.4, 1.8, C_BRASS, 0.3, 0.85, 6, True, axis=(0.0, 0.0, -1.0))
    where['hose_bib'] = (round(float(hb[0]), 1), round(float(hb[1]), 1))
    # dryer vent hood ~6-8 ft from the meter, 42 in above grade
    ds = s0 + sign * (72.0 + 24.0 * float(rng.random()))
    if abs(clamp(ds) - clamp(hs)) < 16.0:
        ds = s0 + sign * 96.0
    dv = at(ds, 3.0, gz + 42.0)
    C_VENT = (0.82, 0.82, 0.78)
    m.cyl(dv - n3 * 2.0, 3.2, 3.2, 4.0, C_VENT, 0.55, 0.15, 8, True, axis=(n[0], n[1], 0.0))
    m.box((dv[0] + n[0] * 2.5, dv[1] + n[1] * 2.5, dv[2] - 3.5), (8.0, 5.5, 7.0), yaw, C_VENT, 0.55, 0.1)
    where['dryer_vent'] = (round(float(dv[0]), 1), round(float(dv[1]), 1))
    # AC lineset: two insulated runs out of the wall, then toward the existing
    # condenser if one is already on the lot, else a short stub
    ls = s0 + sign * 16.0
    if abs(clamp(ls) - clamp(hs)) < 10.0:
        ls = s0 - sign * 16.0
    z_exit = gz + 36.0
    p0 = at(ls, 2.0, z_exit)
    C_INS = (0.14, 0.14, 0.13)
    C_CU = (0.72, 0.42, 0.18)
    where['lineset'] = (round(float(p0[0]), 1), round(float(p0[1]), 1))
    # two pipes, 2 in apart along the wall
    ends = []
    for k, r, col in ((-1, 0.7, C_INS), (1, 0.45, C_CU)):
        base = p0 + u3 * (k * 1.2)
        m.cyl(base, r, r, 5.0, col, 0.6, 0.05 if k < 0 else 0.7, 6, True, axis=(n[0], n[1], 0.0))
        ends.append(base + n3 * 5.0)
    dest = None
    if ac is not None:
        ax = float(ac[0] if not isinstance(ac, dict) else ac.get('x', ac[0]))
        ay = float(ac[1] if not isinstance(ac, dict) else ac.get('y', ac[1]))
        dest = np.array((ax, ay, gz + 20.0), 'f8')
        # only run on this wall if the unit sits near this face
        off = float(np.dot(dest[:2] - a, n))
        along = float(np.dot(dest[:2] - a, u))
        if -24.0 <= off <= 80.0 and 0.0 <= along <= L:
            dest = np.array((*(a + u * clamp(along) + n * 6.0), gz + 20.0))
        else:
            dest = None
    if dest is not None:
        for e in ends:
            mid = np.array((e[0], e[1], dest[2]))
            m.cyl(e, 0.6, 0.6, max(float(e[2] - dest[2]), 4.0), C_INS, 0.65, 0.05, 6, True,
                  axis=(0.0, 0.0, -1.0))
            run = dest[:2] - e[:2]
            run_l = float(np.linalg.norm(run))
            if run_l > 4.0:
                m.cyl(mid, 0.6, 0.6, run_l, C_INS, 0.65, 0.05, 6, True,
                      axis=(run[0] / run_l, run[1] / run_l, 0.0))
        where['lineset_to_ac'] = True
    else:
        # short stub: out, then down 18 in, capped
        for e in ends:
            m.cyl(e, 0.55, 0.55, 18.0, C_INS, 0.65, 0.05, 6, True, axis=(0.0, 0.0, -1.0))
        where['lineset_stub'] = True
    return where



DISH_DECK_CLEAR = 12.0
DISH_SHUTTER_CLEAR = 20.0   # bracket / dish centre to any shutter (plan in)


def _dish_spot_ok(site, p, n) -> bool:
    '''True when a satellite dish bracket at p (dish center at p + 10*n) clears
    all decks/porches/awnings/railings and sits against the building exterior.'''
    cx, cy = float(p[0] + n[0] * 10.0), float(p[1] + n[1] * 10.0)
    px, py = float(p[0]), float(p[1])
    if deck_dist(site, px, py) < DISH_DECK_CLEAR or deck_dist(site, cx, cy) < DISH_DECK_CLEAR:
        return False
    if _solid_dist(site, px, py) > WALL_NEAR_SOLID:
        return False
    if _in_house(site, cx, cy, 2.0):
        return False
    # Walk #44 (Greek Revival) bug 2: the 30 in dish also has to clear window
    # shutters (bracket and dish centre), like the utility mast keep-off.
    for qx, qy in ((px, py), (cx, cy)):
        if _shutter_dist(site, qx, qy) < DISH_SHUTTER_CLEAR:
            return False
    return True


def _pick_dish_spot(site, backs, sides, fronts, u0: float):
    '''Pick a wall-mounted satellite dish position (p, n) clear of decks/porches/awnings.
    Preserves the default (backs[0], u0) placement whenever it is already clear.'''
    p0, _t0, n0 = _on_wall(backs[0], u0, 4.0)
    if _dish_spot_ok(site, p0, n0):
        return p0, n0
    seen = set()
    cands = []
    for w in list(backs) + list(sides) + list(fronts):
        key = (round(w.a[0], 1), round(w.a[1], 1), round(w.b[0], 1), round(w.b[1], 1))
        if key not in seen:
            seen.add(key)
            cands.append(w)
    # Also consider real exterior wall runs when site.walls includes deck cover frames
    cx0, cy0 = site.center
    from .common import Wall as _Wall
    for seg in (getattr(site, 'ext_wall_runs', None) or ()):
        x1, y1, x2, y2 = seg
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        if L < 24.0:
            continue
        nx, ny = -dy / L, dx / L
        mx, my = (x1 + x2) * 0.5, (y1 + y2) * 0.5
        if (mx - cx0) * nx + (my - cy0) * ny < 0:
            nx, ny = -nx, -ny
        cands.append(_Wall((x1, y1), (x2, y2), (nx, ny), site.ground_z, site.house_top))
    for w in cands:
        L = math.hypot(w.b[0] - w.a[0], w.b[1] - w.a[1])
        if L < 24.0:
            continue
        for u in (u0, 0.5, 0.35, 0.65, 0.25, 0.75, 0.2, 0.8, 0.15, 0.85):
            p, _t, n = _on_wall(w, u, 4.0)
            if _dish_spot_ok(site, p, n):
                return p, n
    return None


def build_props(site, vt) -> tuple[np.ndarray, dict]:
    """(vertices (n, PROP_FLOATS) float32, placements) for the lot; empty when off/None."""
    if site is None or not vt.get('props_on'):
        return np.zeros((0, PROP_FLOATS), 'f4'), {}
    rng = site.rng('props')
    m = _Mesh()
    gz = site.ground_z
    fol = bool(vt.get('foliage', True))         # veg_lib.toggles: Foliage switch
    yp = bool(vt.get('yard_props', True))       # veg_lib.toggles: Yard props switch
    f = np.asarray(site.front, 'f8')
    side = np.array((-f[1], f[0]))
    where = {}
    sides = _walls_by(site, 0) or list(site.walls)
    backs = _walls_by(site, -1) or sides
    fronts = _walls_by(site, 1) or sides
    anc = anchors(site) if yp else {}
    # AC condenser on its pad, against a side wall (in the side bed when there is one)
    if anc.get('ac'):                     # anchors() already kept it out of every building
        x, y, nx, ny = anc['ac']
        p, n = np.array((x, y)), np.array((nx, ny))
        yaw = math.atan2(nx, -ny)
        with m.wet('concrete'):
            m.box((p[0], p[1], gz), (40, 40, 4), yaw, C_PAD, 0.9)
        m.box((p[0], p[1], gz + 4), (30, 30, 30), yaw, C_AC, 0.45, 0.6, top=C_AC_TOP)
        m.cyl((p[0], p[1], gz + 34), 11.0, 11.0, 1.0, C_AC_TOP, 0.6, 0.3, segs=12)
        # refrigerant line set from the unit into the wall
        m.cyl((p[0] - n[0] * 15, p[1] - n[1] * 15, gz + 20), 0.6, 0.6, AC_OFF - 15.0 + 2.0, (0.55, 0.35, 0.2), 0.4, 1.0, 6,
              False, axis=(-n[0], -n[1], 0.0))
        where['ac'] = (float(p[0]), float(p[1]))
    # mailbox at the street edge, beside the drive
    drive, dz = _drive(site)
    sd = _street_dist(site) - 2 * FT
    if drive is not None:
        dc = np.array(((drive[0] + drive[2]) / 2, (drive[1] + drive[3]) / 2))
        half = abs(np.dot((drive[2] - drive[0], drive[3] - drive[1]), side)) / 2
        base = np.asarray(site.center) + f * sd
        base = base + side * (np.dot(dc - base, side) + half + 30.0)
    else:
        base = np.asarray(site.center) + f * sd + side * 8 * FT
    yaw = math.atan2(f[1], f[0])
    # at least MAILBOX_CLEAR from every wall: slide toward the street, else skip (a plan that
    # fills its lawn has no room for one)
    from .yard import solid_dist
    from .common import point_in_poly
    for _k in range(8):
        if solid_dist(site, base[0], base[1]) >= MAILBOX_CLEAR or not point_in_poly(*(base + f * FT), site.lawn):
            break
        base = base + f * FT
    if yp and solid_dist(site, base[0], base[1]) >= MAILBOX_CLEAR and not _in_house(site, base[0], base[1], 12.0):
        m.box((base[0], base[1], gz), (4, 4, 42), yaw, C_POST, 0.8)
        m.box((base[0] + f[0] * 4, base[1] + f[1] * 4, gz + 42), (20, 7, 9), yaw, C_MAILBOX, 0.4, 0.8)
        where['mailbox'] = (float(base[0]), float(base[1]))
    # trash cans by the garage: on the drive, against the garage face, beside the door
    anc['trash'] = [t for t in anc.get('trash', ()) if not _in_house(site, t[0], t[1], 12.0)]
    for k, (x, y, yaw2, cz) in enumerate(anc.get('trash', ())):
        col = C_CAN[k % 2]
        yaw2 += float(rng.normal(0, 0.08))
        m.box((x, y, cz), (24, 27, 40), yaw2, col, 0.55)
        m.box((x, y, cz + 40), (25, 29, 3), yaw2, C_LID, 0.5)
    if anc.get('trash'):
        where['trash'] = len(anc['trash'])
    # lot clutter (GTA gap #9): hose reel, doormat + pots, splash blocks (veg_lib.clutter)
    if yp:
        from . import clutter
        where.update(clutter.draw(m, site, site.rng('clutter')))
    # concrete drive + walk, corner accent plants (QB-15t lawn edges)
    where.update(_hardscape(m, site, site.rng('hardscape'), accents=fol))
    # mulch beds with black landscape edging (foundation plantings)
    with m.wet('mulch'):                            # bed mulch + edging: darken like CP's soil, faint sheen
        nb = _beds(m, site) if fol else 0
    if nb:
        where['beds'] = nb
    # satellite dish on a fascia bracket, back wall near the eave, facing south-ish
    # (Walk #43 bug 2: keep the dish & bracket clear of decks, porches, railings and awnings)
    if backs and yp:
        _u0 = float(rng.uniform(0.2, 0.8))
        _spot = _pick_dish_spot(site, backs, sides, fronts, _u0)
        if _spot is not None:
            p, n = _spot
            z = site.house_top - 10.0
            m.box((p[0], p[1], z - 4), (3, 3, 14), 0.0, C_DISH, 0.5, 0.8)
            aim = np.array((0.25, -0.6, 0.76))            # plan: south-ish (-y) at ~50 deg up (Florida)
            aim /= np.linalg.norm(aim)
            c = np.array((p[0] + n[0] * 10, p[1] + n[1] * 10, z + 10))
            m.cyl(c - aim * 4, 15.0, 1.0, 5.0, C_DISH, 0.45, 0.6, segs=14, cap=False, axis=aim)
            m.cyl(c - aim * 4, 15.0, 1.0, 5.0, C_DISH, 0.45, 0.6, segs=14, cap=False, axis=-aim)
            m.cyl(c, 0.6, 0.6, 14.0, C_DISH, 0.5, 0.8, 6, False, axis=aim)
            m.box((c[0] + aim[0] * 14, c[1] + aim[1] * 14, c[2] + aim[2] * 14 - 2), (4, 3, 4), 0.0, C_AC_TOP, 0.5)
            m.cyl((p[0], p[1], z), 0.8, 0.8, 12.0, C_DISH, 0.5, 0.8, 6, False, axis=(n[0], n[1], 0.25))
            where['dish'] = (float(p[0]), float(p[1]))
    # utility pole + street lines + service drop
    if vt.get('props_power_lines') and yp:
        # at a side lot line (shared with the neighbour), just behind the street edge
        P = np.asarray(site.lawn, 'f8') - np.asarray(site.center, 'f8')
        edge = float(np.max(P @ -side))
        pole = np.asarray(site.center) + f * (_street_dist(site) + 5 * FT) - side * max(edge, 25 * FT)
        H = 34 * FT
    if vt.get('props_power_lines') and yp and not _in_house(site, pole[0], pole[1], 24.0):
        with m.wet('lumber'):                         # treated wood pole + cross arm
            m.cyl((pole[0], pole[1], gz), 6.0, 4.5, H, C_POLE, 0.85, 0.0, segs=10)
            arm_z = H - 18.0
            m.box((pole[0], pole[1], gz + arm_z), (6, 8 * FT, 5), math.atan2(f[1], f[0]), C_POLE, 0.85)
        m.cyl((pole[0] - side[0] * 2, pole[1] - side[1] * 2, gz + H - 70), 14.0, 14.0, 40.0, (0.36, 0.37, 0.36), 0.5, 0.7)
        span = 140 * FT
        for o in (-3.6 * FT, 0.0, 3.6 * FT):
            tip = np.array((pole[0] + side[0] * 0 + f[0] * o, pole[1] + f[1] * o, gz + arm_z + 5))
            for s in (-1, 1):
                m.wire(tip, tip + np.array((side[0], side[1], 0.0)) * span * s, 40.0, C_WIRE, 0.9, 18)
        low = np.array((pole[0], pole[1], gz + H - 84))
        for s in (-1, 1):
            m.wire(low, low + np.array((side[0], side[1], 0.0)) * span * s, 50.0, C_WIRE, 1.1, 18)
        # service drop: pole -> weatherhead on the roof edge of the wall facing the
        # pole, then a riser down that wall to the meter (never across a wall / roof)
        drop = service_drop(site)
        if drop:
            att, meter, face = drop['attach'], drop['meter'], drop['face']
            fx, fy, nx, ny = face
            yaw = math.atan2(nx, -ny)   # meter box flush to the wall (along-face tangent)
            # weatherhead 1-2 ft below the eave (or a short mast if the eave is low),
            # riser down the wall to the meter at 5.5 ft
            eave_z, wh = float(drop['eave_z']), float(att[2])
            if wh >= eave_z - 1.0:
                m.cyl((att[0], att[1], eave_z - 4.0), 1.4, 1.4, max(wh - (eave_z - 4.0), 8.0),
                      (0.5, 0.5, 0.5), 0.35, 0.9, 8)
            else:
                m.cyl((att[0], att[1], wh - 8.0), 1.6, 1.2, 12.0, (0.5, 0.5, 0.5), 0.35, 0.9, 8)
            m.cyl((fx + nx * 3.0, fy + ny * 3.0, meter[2]), 1.1, 1.1, max(wh - meter[2], 8.0),
                  (0.42, 0.42, 0.42), 0.4, 0.85, 8)
            m.box((meter[0], meter[1], meter[2] - 8.0), (10, 6, 16), yaw, (0.45, 0.46, 0.45), 0.5, 0.7)
            m.wire(drop['low'], att, drop['sag'], C_WIRE, 1.0, 16)
            where['service_drop'] = True
            where['drop'] = drop
            ac = where.get('ac') or (anc.get('ac') if anc else None)
            where.update(_meter_wall_extras(m, site, drop, site.rng('meter_wall'), ac))
        where['pole'] = (float(pole[0]), float(pole[1]))
    return m.array(), where


# -- decals -----------------------------------------------------------------------------

def place_decals(site, vt) -> np.ndarray:
    """(n, DECAL_FLOATS) float32 decal quads, at most vt['decal_max']."""
    cap = int(vt.get('decal_max') or 0) if vt.get('decals_on') else 0
    if site is None or cap <= 0:
        return np.zeros((0, DECAL_FLOATS), 'f4')
    rng = site.rng('decals')
    f = np.asarray(site.front, 'f8')
    rows = []

    def flat(c, size, yaw, cell, k):
        u = np.array((math.cos(yaw), math.sin(yaw), 0.0)) * size[0] / 2
        v = np.array((-math.sin(yaw), math.cos(yaw), 0.0)) * size[1] / 2
        rows.append((*c, *u, *v, cell, k))

    def wall(w, t, width, z0, height, cell, k):
        p, tt, n = _on_wall(w, t, 0.25)
        u = np.array((tt[0], tt[1], 0.0)) * width / 2
        v = np.array((0.0, 0.0, height / 2))
        rows.append((p[0], p[1], z0 + height / 2, *u, *v, cell, k))

    drive, dz = _drive(site)
    if drive is not None:
        x0, y0, x1, y1 = drive
        dc = np.array(((x0 + x1) / 2, (y0 + y1) / 2))
        ext = np.array((x1 - x0, y1 - y0)) / 2
        along = abs(np.dot(ext, f))
        # oil where cars park: house end of the drive
        for k in range(2):
            p = dc - f * along * float(rng.uniform(0.35, 0.65)) + np.array((-f[1], f[0])) * float(rng.uniform(-0.4, 0.4)) * abs(np.dot(ext, (-f[1], f[0])))
            s = float(rng.uniform(2.2, 3.6)) * FT
            flat((p[0], p[1], dz + 0.15), (s, s * float(rng.uniform(0.7, 1.0))), float(rng.uniform(0, math.pi)), OIL, float(rng.uniform(0.6, 0.9)))
        # tire tracks: two faint dark strips where the wheels run, toward the house end
        side = np.array((-f[1], f[0]))
        wide = abs(np.dot(ext, side))
        if along >= 7 * FT and wide >= 4 * FT:
            yaw = math.atan2(f[1], f[0])
            mid = dc - f * along * 0.35
            L = min(2 * along * 0.6, 12 * FT)
            for sgn in (-1.0, 1.0):
                p = mid + side * sgn * min(31.0, wide - 10.0)
                flat((p[0], p[1], dz + 0.14), (L, 9.0), yaw, OIL, float(rng.uniform(0.28, 0.38)))
        for k in range(3):
            p = dc + (rng.uniform(-0.8, 0.8, 2) * ext)
            s = float(rng.uniform(4, 7)) * FT
            flat((p[0], p[1], dz + 0.16), (s, s * 0.6), float(rng.uniform(0, math.pi)), CRACK, float(rng.uniform(0.6, 1.0)))
    walls = sorted(site.walls, key=lambda w: -w.length)
    lay = getattr(site, 'layout', None)
    grime = walls
    if lay:
        # plan-layout faces (real wall lines, angled walls too); the mesh-rect faces that float
        # off an angled / outlying wall (> 3 in from every building) carry no rust streak
        from .yard import grime_faces, layout_solids, poly_dist
        walls = sorted(grime_faces(lay, site.ground_z, grade_only=False), key=lambda w: (-w.length, w.a))
        grime = sorted(grime_faces(lay, site.ground_z), key=lambda w: (-w.length, w.a))
    # dirt splash band along the base of each exterior wall (12 ft segments)
    for w in grime:
        nseg = max(1, int(w.length // (12 * FT)))
        for i in range(nseg):
            t = (i + 0.5) / nseg
            wall(w, t, w.length / nseg, w.z0, 18.0, DIRT, float(rng.uniform(0.45, 0.75)))
    # rust streaks below the eave (fasteners, gutter straps): on a wall item's body (not over a
    # door / garage opening or a bare floor edge) when the Site carries the plan layout
    def on_body(w, t):
        if not lay:
            return True
        from .yard import poly_dist
        a, b, n = np.asarray(w.a, 'f8'), np.asarray(w.b, 'f8'), np.asarray(w.n, 'f8')
        p = a + (b - a) * t - n * 1.0
        polys = [[tuple(q) for q in P] for P in lay.get('wall_polys', []) or []]
        if not polys or poly_dist(p[0], p[1], polys) > 2.0:
            return False
        q = p + n * 3.0                               # outermost surface (not a stud face behind siding)
        if poly_dist(q[0], q[1], polys) <= 1e-3:
            return False
        return not any(d[0] - 12 < p[0] < d[2] + 12 and d[1] - 12 < p[1] < d[3] + 12 for d in lay.get('doors', []) or [])
    for w in walls[:4]:
        t = float(rng.uniform(0.15, 0.85))
        for _try in range(6):
            if on_body(w, t):
                break
            t = float(rng.uniform(0.1, 0.9))
        else:
            continue
        hgt = float(rng.uniform(3.5, 6.0)) * FT
        wall(w, t, float(rng.uniform(1.4, 2.2)) * FT, min(w.z1, site.house_top) - hgt - 2.0, hgt, RUST, float(rng.uniform(0.35, 0.6)))
    # cap: drive decals first, then alternate rust / dirt so small caps still show both
    out = np.asarray(rows, 'f4').reshape(-1, DECAL_FLOATS)
    pri = np.argsort(np.where(out[:, 9] <= CRACK, 0, np.where(out[:, 9] == RUST, 1, 2)), kind='stable')
    return np.ascontiguousarray(out[pri][:cap])
