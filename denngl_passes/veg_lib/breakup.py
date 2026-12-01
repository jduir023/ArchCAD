"""Grass breakup provider (QB): variation, dryness, a dirt mask and unmowed edges for CP's
grass, without touching his files.  Two ways in (PROPOSE_TO_CP.md):

1. CPU, zero GPU cost: `apply(inst, spec)` takes CP's grass instance table
   (grass_scatter.scatter_grass rows: pos 0-2, yaw 3, height 4, width 5, bend 6, tint 7-9,
   rank 10) and returns a modified copy - blades shrink to nothing on dirt patches and
   under the eave drip line, dry patches turn straw-coloured, the lawn edge grows tall and
   seedy, every clump varies a little.  One line in GrassField/CardField.__init__.
2. GPU: `MaskTexture` (RGBA8, 256^2 over the lawn bounds) published by VegPlantsPass as
   frame.targets['veg_mask'] = {'tex', 'rect'}; shaders/veg_breakup.glsl samples it
   (ground quad dirt/dry tint in pbr.frag, card tint in grass_card.frag).

Mask channels: R dirt (bare soil), G dryness, B variation (0.5 = neutral), A tall/unmowed.
Deterministic: value noise from the site's footprint seed; runtime only, never saved.
"""
from __future__ import annotations

import math

import numpy as np

from .common import FT, Site, footprint_seed, lawn_bounds

RES = 256
DRY_TINT = np.array([1.55, 1.22, 0.55], 'f4')     # straw, as a multiplier on CP's green tint
DIRT_DARK = 0.6                                   # near-dirt blades darken (shaded/trampled)


def _value_noise(rng, n, cells):
    g = rng.uniform(0, 1, (cells + 1, cells + 1))
    xs = np.linspace(0, cells, n, endpoint=False)
    i = xs.astype(int)
    f = xs - i
    f = f * f * (3 - 2 * f)
    a = g[np.ix_(i, i)] * (1 - f)[None, :] + g[np.ix_(i, i + 1)] * f[None, :]
    b = g[np.ix_(i + 1, i)] * (1 - f)[None, :] + g[np.ix_(i + 1, i + 1)] * f[None, :]
    return a * (1 - f)[:, None] + b * f[:, None]


def _fbm(rng, n, base_cells, octaves=4):
    acc, amp, tot = np.zeros((n, n)), 1.0, 0.0
    for o in range(octaves):
        acc += amp * _value_noise(rng, n, base_cells * 2 ** o)
        tot += amp
        amp *= 0.5
    return acc / tot


def _rect_dist(X, Y, r):
    dx = np.maximum(np.maximum(r[0] - X, 0), X - r[2])
    dy = np.maximum(np.maximum(r[1] - Y, 0), Y - r[3])
    return np.sqrt(dx * dx + dy * dy)


def _poly_edge_dist(X, Y, poly):
    d = np.full(X.shape, 1e9)
    P = np.asarray(poly, 'f8')
    for i in range(len(P)):
        a, b = P[i], P[(i + 1) % len(P)]
        ab = b - a
        L2 = float(ab @ ab) or 1.0
        t = np.clip(((X - a[0]) * ab[0] + (Y - a[1]) * ab[1]) / L2, 0, 1)
        d = np.minimum(d, np.hypot(X - (a[0] + t * ab[0]), Y - (a[1] + t * ab[1])))
    return d


def build_mask(site, res=RES, flags=None):
    """-> (uint8 (res, res, 4) row 0 = min plan y, rect (x0, y0, x1, y1)).  flags = the owner
    switches (foliage, yard_props) (veg_lib.toggles.state()): with Foliage off the beds and accent
    rings are not cut out (grass grows back where the mulch was); paving cuts always stay."""
    if flags is None:
        from .toggles import state
        flags = state()
    fol = bool(flags[0])
    x0, y0, x1, y1 = lawn_bounds(site)
    xs = np.linspace(x0, x1, res)
    ys = np.linspace(y0, y1, res)
    X, Y = np.meshgrid(xs, ys)
    rng = site.rng('breakup')
    span_ft = max(x1 - x0, y1 - y0) / FT
    cells = max(2, int(span_ft / 30))                   # ~30 ft features
    patches = _fbm(rng, res, cells, 4)
    dry_n = _fbm(rng, res, max(2, int(span_ft / 45)), 3)
    var = _fbm(rng, res, max(4, int(span_ft / 6)), 2)
    # dirt: sparse noise patches + eave drip line (18 in band at 6-30 in from walls) +
    # worn strips along paving edges
    dirt = np.clip((patches - 0.68) * 5.0, 0, 1)
    for r in site.house_rects:
        d = _rect_dist(X, Y, r)
        dirt = np.maximum(dirt, np.clip(1 - np.abs(d - 18.0) / 14.0, 0, 1) * 0.85)
    for r in site.paved:
        d = _rect_dist(X, Y, r)
        dirt = np.maximum(dirt, np.clip(1 - d / 8.0, 0, 1) * 0.55)
    fbeds = (getattr(site, 'fbeds', ()) or ()) if fol else ()
    for r in (list(site.beds) if fol else []) + [b.rect for b in fbeds if not getattr(b, 'poly', None)]:
        d = _rect_dist(X, Y, r)
        dirt = np.maximum(dirt, (d < 1.0) * 1.0)      # planting beds: mulch, no blades
    for b in fbeds:
        if getattr(b, 'poly', None):                  # oriented bed (angled wall): its quad + 1 in
            dirt = np.maximum(dirt, _in_convex(X, Y, b.poly, 1.0) * 1.0)
    # dryness: sun-baked open lawn + low-frequency patches, wetter near the house shade
    dh = np.min([_rect_dist(X, Y, r) for r in site.house_rects], axis=0) if site.house_rects else np.full(X.shape, 1e9)
    dry = np.clip((dry_n - 0.45) * 2.2, 0, 1) * np.clip(dh / (25 * FT), 0.35, 1.0)
    # tall / unmowed: 3 ft band inside the lawn edge, broken up
    de = _poly_edge_dist(X, Y, site.lawn)
    tall = np.clip(1 - de / (3.5 * FT), 0, 1) * np.clip((var - 0.3) * 3.0, 0, 1)
    hard = getattr(site, 'hard', None)
    if hard:
        dirt, dry, var, tall = _hardscape(hard, X, Y, dirt, dry, var, tall, patches, accents=fol)
    # props that sit on the ground: the AC pad and the downspout splash blocks (lot.py; same
    # anchors on the scene Site and this one, both from the plan layout): bare, no blades.
    # Yard props off: no props, so no cut (the grass grows back)
    if flags[1]:
        from .lot import ac_pad
        from .clutter import ground_cuts
        pads = [P for P in [ac_pad(site)] if P] + ground_cuts(site)
        grow = 1.0 + 0.71 * max(x1 - x0, y1 - y0) / max(res - 1, 1)   # + half a texel diagonal
        for P in pads:
            cut = _in_convex(X, Y, P, grow)
            dirt = np.where(cut, 1.0, dirt)
            tall = np.where(cut, 0.0, tall)
    m = np.stack([dirt, dry, var, tall], -1)
    return (np.clip(m, 0, 1) * 255 + 0.5).astype('u1'), (x0, y0, x1, y1)


def _hardscape(hard, X, Y, dirt, dry, var, tall, noise, accents=True):
    """QB-15t lawn edges: no blades under the concrete drive / walk (worn 6 in lip), a mulch
    ring under each accent plant, a sandy road shoulder at the street edge and the yard's
    ground patches (sandy thin / lush / weedy unmowed) with noisy edges."""
    from .hardscape import slabs
    for r in slabs(hard):
        d = _rect_dist(X, Y, r)
        dirt = np.maximum(dirt, np.where(d < 1.0, 1.0, np.clip(1 - d / 6.0, 0, 1) * 0.5))
    for x, y, _k in (hard.get('accents') or ()) if accents else ():
        dirt = np.maximum(dirt, (np.hypot(X - x, Y - y) < 22.0) * 1.0)
    f = hard.get('front') or (0.0, -1.0)
    u = X * f[0] + Y * f[1] - float(hard.get('street', 1e9))
    shoulder = np.clip(1 - np.abs(u - 1.0 * FT) / (1.5 * FT), 0, 1) * (0.6 + 0.4 * noise)
    dirt = np.maximum(dirt, shoulder * 0.55)
    dry = np.maximum(dry, shoulder * 0.8)
    for x, y, r, kind in hard.get('patches') or ():
        w = np.clip(1 - np.hypot(X - x, Y - y) / r + (noise - 0.5) * 0.8, 0, 1)
        w = np.clip(w * 2.5, 0, 1)
        if kind == 'sandy':
            dirt = np.maximum(dirt, w * 0.6)
            dry = np.maximum(dry, w * 0.75)
        elif kind == 'lush':
            dry = dry * (1 - w)
            var = var * (1 - 0.8 * w)
        else:                                          # weedy: unmowed, seedy
            tall = np.maximum(tall, w * 0.85)
            dry = np.maximum(dry, w * 0.35)
    return dirt, dry, var, tall


def _in_convex(X, Y, P, pad=0.0):
    """Boolean grid: inside the convex polygon P grown by pad (any winding)."""
    n = len(P)
    area = sum(P[i][0] * P[(i + 1) % n][1] - P[(i + 1) % n][0] * P[i][1] for i in range(n))
    sgn = 1.0 if area >= 0 else -1.0
    inside = np.ones(X.shape, bool)
    for i in range(n):
        (x0, y0), (x1, y1) = P[i], P[(i + 1) % n]
        ex, ey = x1 - x0, y1 - y0
        L = math.hypot(ex, ey) or 1.0
        inside &= (sgn * (ex * (Y - y0) - ey * (X - x0)) / L) >= -pad
    return inside


def sample(mask, rect, x, y):
    """Nearest sample of the mask at plan points -> float (n, 4) 0..1."""
    res = mask.shape[0]
    u = np.clip(((np.asarray(x) - rect[0]) / max(rect[2] - rect[0], 1e-6) * (res - 1)).round().astype(int), 0, res - 1)
    v = np.clip(((np.asarray(y) - rect[1]) / max(rect[3] - rect[1], 1e-6) * (res - 1)).round().astype(int), 0, res - 1)
    return mask[v, u].astype('f4') / 255.0


def site_from_spec(spec):
    """A Site from CP's lawn ScatterSpec alone (ground_poly + params['exclude_rects']):
    every exclude rect counts as a footprint (drip line / worn edge).  Foundation beds come
    from params['qb_yard'] (the plan layout, yard.plan_layout) when present, so they match
    the scene Site's; mesh-bounds fallback otherwise."""
    g = (lambda k, d=None: spec.get(k, d)) if isinstance(spec, dict) else (lambda k, d=None: getattr(spec, k, d))
    poly = [tuple(map(float, p)) for p in (g('ground_poly') or [])]
    params = g('params') or {}
    rects = [tuple(map(float, r)) for r in np.asarray(params.get('exclude_rects', np.zeros((0, 4))), 'f8').reshape(-1, 4)]
    for ex in g('exclude_polys') or []:
        P = np.asarray(ex, 'f8')
        if len(P) >= 3:
            rects.append((float(P[:, 0].min()), float(P[:, 1].min()), float(P[:, 0].max()), float(P[:, 1].max())))
    if len(poly) < 3:
        return None
    P = np.asarray(poly)
    c = (float(P[:, 0].mean()), float(P[:, 1].mean()))
    hb = (min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects)) if rects else (c[0], c[1], c[0], c[1])
    from .yard import foundation_beds, layout_beds, layout_solids, PLAN_KEY
    layout = params.get(PLAN_KEY) if isinstance(params, dict) else None
    fbeds = layout_beds(layout, poly) if layout else foundation_beds(rects, poly)
    from .hardscape import plan as hard_plan, split_beds
    hard = hard_plan(layout, poly) if layout else None
    return Site(ground_z=float(g('z', 0.0) or 0.0), center=c, house=hb, house_rects=rects, lawn=poly,
                seed=footprint_seed(rects, []) ^ int(g('seed', 0) or 0), fp_rects=rects,
                fbeds=split_beds(fbeds, hard), hard=hard,
                front=tuple(hard['front']) if hard else (0.0, -1.0), solids=layout_solids(layout),
                layout=layout or None)


_MASKS: dict = {}


def mask_for(site):
    from .toggles import state
    flags = state()
    k = (site.seed, tuple(np.round(lawn_bounds(site), 1)), flags)
    m = _MASKS.get(k)
    if m is None:
        if len(_MASKS) > 8:
            _MASKS.clear()
        m = _MASKS[k] = build_mask(site, flags=flags)
    return m


def apply(inst, spec=None, site=None):
    """CP grass instance table (n, 11) -> breakup copy (same shape/dtype, same row order,
    so his chunk starts/counts and rank-sorted LOD stay valid)."""
    inst = np.asarray(inst)
    if not len(inst):
        return inst.copy()
    site = site or (site_from_spec(spec) if spec is not None else None)
    if site is None:
        return inst.copy()
    mask, rect = mask_for(site)
    m = sample(mask, rect, inst[:, 0], inst[:, 1])
    dirt, dry, var, tall = m[:, 0], m[:, 1], m[:, 2], m[:, 3]
    out = inst.astype('f4', copy=True)
    keep = 1.0 - np.clip((dirt - 0.45) / 0.3, 0, 1)                # bare soil: no blade
    out[:, 4] *= keep * (0.82 + 0.36 * var) * (1.0 + 1.1 * tall)
    out[:, 6] = np.clip(out[:, 6] + 0.35 * tall + 0.2 * dry, 0, 1)
    tint = out[:, 7:10]
    tint *= (1.0 + (DRY_TINT[None, :] - 1.0) * (0.85 * dry)[:, None])
    tint *= (1.0 - DIRT_DARK * 0.5 * np.clip(dirt * 2.0, 0, 1))[:, None]
    tint *= (0.92 + 0.16 * var)[:, None]
    out[:, 7:10] = np.clip(tint, 0.05, 2.5)
    return out


def stats(before, after):
    h0, h1 = before[:, 4], after[:, 4]
    return {'blades': int(len(before)), 'bare': int(np.sum(h1 < 1e-3)), 'tall': int(np.sum(h1 > h0 * 1.4)),
            'dry': int(np.sum(after[:, 9] < before[:, 9] * 0.8))}


class MaskTexture:
    """GPU copy of the mask (lazy moderngl via the passed ctx)."""

    def __init__(self, ctx, site):
        from .toggles import state
        self.flags = state()
        mask, rect = mask_for(site)
        self.seed = site.seed
        self.rect = rect
        self.tex = ctx.texture((mask.shape[1], mask.shape[0]), 4, np.ascontiguousarray(mask).tobytes())
        self.tex.repeat_x = self.tex.repeat_y = False

    def as_target(self):
        x0, y0, x1, y1 = self.rect
        return {'tex': self.tex, 'rect': (x0, y0, 1.0 / max(x1 - x0, 1e-6), 1.0 / max(y1 - y0, 1e-6))}

    def release(self):
        if self.tex is not None:
            self.tex.release()
            self.tex = None
