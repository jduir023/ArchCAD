"""Cascaded shadow maps (CP).  Plan section 4 row 3.

2-4 cascades packed into one depth atlas (GL 3.3 has no depth texture arrays in
moderngl), practical split scheme, bounding-sphere fit + texel snapping (no
shimmer when the camera moves), PCF 3x3/5x5 with hardware compare, PCSS-lite on
High/Ultra, normal-offset bias in the receiver (csm.glsl), polygon offset in
the caster.  Grass blades cast into cascades 0-1 on High/Ultra.

Static-scene cache (Phase 2 gate, fps >= 55 on High): the scene does not move, so a
cascade is re-rendered only when its fit changes, or when the casters (scene rebuild), the
sun or the tier change.  A fit is the frustum slice's bounding sphere grown by FIT_MARGIN,
with the radius quantised to quarter octaves and the centre snapped to whole shadow texels;
it is kept while the slice's sphere stays inside it and is at least REFIT_SHRINK of it, so
ordinary orbit/zoom steps reuse the maps (no shimmer: a kept fit never moves) and only big
camera moves refit, one cascade at a time.  Grass shadows are drawn when cascade 0 is
(re)rendered, so their wind sway is frozen in the cached map.
Per-cascade caster culling uses each batch's AABB, all batches in one matmul
(casters_in_cascade, CQ 014b896 CPU cut; corners cached per item list).

Extra casters (QB plug-ins, qb-rend-veg PROPOSE_TO_CP.md sec. 2): callables in
frame.targets['shadow_casters_extra'] are called as cb(frame, cascade_view_proj) per
re-rendered cascade, after the meshes and grass, with the cascade FBO + viewport bound
(depth-only).  The pass puts its own persistent list there every frame, so a plug-in that
appends from a later slot (veg) is drawn from the next frame on; duplicates are dropped and a
caster that raises is logged once and dropped.  The cache key includes the casters and their
revision (owner._inst_key, owner.shadow_rev or targets['shadow_casters_rev']), so a veg
re-placement or tier change redraws the maps; their wind sway is frozen like the grass.
"""
from __future__ import annotations

import logging

import math

import numpy as np

from .base import Pass, mesh_vao, set_all, release_vaos
from .frame_view import look_at, ortho, set_uniform, gen_of, SITE_SKIP_KINDS

SPLIT_LAMBDA = 0.6
LOG = logging.getLogger('denngl_passes.shadow_csm')


def _extra_near_in(tier):
    """Plug-in casters (QB veg) draw only plants inside their near LOD ring around the camera, so
    a cascade whose slice starts past that ring gets nothing from them: skip the call (task 8.1,
    each call re-culls and re-uploads its instances on the CPU).  The ring is a 3-D distance to the
    plant base and a slice start is a view depth (<= 3-D distance), so ring + 50 ft (largest plant)
    is a safe bound; 130 ft if the plug-in tier table is not there."""
    try:
        from .veg_lib.common import veg_tier
        ft = float(veg_tier(tier).get('veg_lod_near_ft', 0.0) or 0.0)
    except Exception:
        ft = 0.0
    return (ft + 50.0) * 12.0 if ft > 0.0 else 130.0 * 12.0


def _cb_key(cb):
    """Identity of a caster callable (bound methods are new objects on every attribute access)."""
    owner = getattr(cb, '__self__', None)
    return (id(owner), getattr(cb, '__name__', '')) if owner is not None else id(cb)


SHADOW_FAR_MAX_X = 2.5      # task 8.3: the cascades may reach this x the tier's shadow_far


LONG_SHADOW_MAX_IN = 3600.0  # r5: a low (dusk) sun's shadows may reach up to 300 ft past the site
LONG_SHADOW_MIN_TAN = 0.06   # elevation tangent floor (~3.4 deg) for the shadow length


def shadow_length_in(site, sun_dir):
    """Plan length of the tallest structure's shadow for this sun (r5 dusk), 0 without a site / a
    sun below the horizon; capped at LONG_SHADOW_MAX_IN."""
    if not site or sun_dir is None:
        return 0.0
    try:
        x, y, z = (float(v) for v in tuple(sun_dir)[:3])
        h = float(site.get('height', 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if not all(math.isfinite(v) for v in (x, y, z, h)) or y <= 0.0 or h <= 0.0:
        return 0.0
    tan = y / max(math.hypot(x, z), 1e-6)
    return float(min(h / max(tan, LONG_SHADOW_MIN_TAN), LONG_SHADOW_MAX_IN))


def site_shadow_far(tier_far, cam_pos, site, sun_dir=None):
    """Cascade far distance covering the whole drawn site from this camera (task 8.3): never
    below the tier's shadow_far (lot / tree shadows), grown to the far edge of the site + 10 ft,
    capped at SHADOW_FAR_MAX_X x, and quantised to quarter octaves so orbiting at a fixed distance
    (or small zooms) keeps the same splits and the static cache."""
    if not site:
        return float(tier_far)
    d = math.hypot(float(cam_pos[0]) - site['cx'], float(cam_pos[2]) - site['cz'])
    need = d + float(site['radius']) * 1.1 + 120.0
    # r5: long shadows of a low sun land past the site; the cascades reach them too (still
    # quantised, and the sun is fixed for a view, so orbits keep the static cache)
    need += shadow_length_in(site, sun_dir)
    if need <= tier_far:
        return float(tier_far)
    q = 2.0 ** (math.ceil(math.log2(need) * 4.0) / 4.0)
    return float(min(q, tier_far * SHADOW_FAR_MAX_X))


def cascade_splits(near, far, n, lam=SPLIT_LAMBDA):
    out = []
    for i in range(1, n + 1):
        f = i / n
        log = near * (far / near) ** f
        lin = near + (far - near) * f
        out.append(lam * log + (1 - lam) * lin)
    return out


def frustum_slice_corners(view, proj, d0, d1):
    """World-space corners of the view frustum between view distances d0..d1."""
    inv = np.linalg.inv(view.astype('f8'))
    if abs(proj[3, 3] - 1.0) < 1e-6:                      # ortho camera
        tx, ty = 1.0 / proj[0, 0], 1.0 / proj[1, 1]
        pts = [(sx * tx, sy * ty, -d) for d in (d0, d1) for sx in (-1, 1) for sy in (-1, 1)]
    else:
        tx, ty = 1.0 / proj[0, 0], 1.0 / proj[1, 1]
        pts = [(sx * tx * d, sy * ty * d, -d) for d in (d0, d1) for sx in (-1, 1) for sy in (-1, 1)]
    p = np.c_[np.asarray(pts), np.ones(8)] @ inv.T
    return p[:, :3]


GRASS_SHADOW_BUDGET = 60_000   # blades drawn into cascade 0 (nearest first)


def caster_in_cascade(vp, bmin, bmax):
    """False when the caster's AABB lies wholly outside the cascade's x or y range (light clip
    space).  Depth is not tested: casters behind the cascade still shadow it.  Zero boxes pass."""
    lo, hi = np.asarray(bmin, 'f8'), np.asarray(bmax, 'f8')
    if not np.any(hi - lo):
        return True
    c = np.array([[x, y, z, 1.0] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    p = c @ np.asarray(vp, 'f8').T
    xy = p[:, :2] / p[:, 3:4]
    return not (np.all(xy[:, 0] < -1) or np.all(xy[:, 0] > 1) or np.all(xy[:, 1] < -1) or np.all(xy[:, 1] > 1))


def caster_corners(items):
    """(N, 8, 4) AABB corners + zero-box flags for DrawItems (built once per item list)."""
    lo = np.array([np.asarray(it.bmin, 'f8') for it in items], 'f8').reshape(-1, 3)
    hi = np.array([np.asarray(it.bmax, 'f8') for it in items], 'f8').reshape(-1, 3)
    sel = np.array([[i & 1, (i >> 1) & 1, (i >> 2) & 1] for i in range(8)], bool)
    c = np.where(sel[None, :, :], hi[:, None, :], lo[:, None, :])
    c = np.concatenate([c, np.ones(c.shape[:2] + (1,))], axis=2)
    zero = ~np.any(hi - lo, axis=1)
    return c, zero


def casters_in_cascade(vp, corners, zero):
    """caster_in_cascade for every item at once (same test, one matmul)."""
    if not len(zero):
        return zero.copy()
    p = corners @ np.asarray(vp, 'f8').T
    xy = p[..., :2] / p[..., 3:4]
    out = (np.all(xy[..., 0] < -1, axis=1) | np.all(xy[..., 0] > 1, axis=1)
           | np.all(xy[..., 1] < -1, axis=1) | np.all(xy[..., 1] > 1, axis=1))
    return zero | ~out


OVERHEAD_RES = 2048        # task 8.2: top-down height map for eave / ground-contact AO
OVERHEAD_MAX_HALF_IN = 2400.0   # covers up to 400 x 400 ft around the buildings (~2.3 in texels)


def _item_kind(it):
    sp = getattr(it, 'spec', None)
    k = sp.get('key', '') if isinstance(sp, dict) else getattr(sp, 'key', '')
    return str(k or '').partition(':')[0]


def overhead_region(items):
    """(cx, cz, half, y_top, depth_range, ground_y) of the top-down height map: the casters'
    plan box (+10 ft, square, half clamped) from the ground item up to the highest caster."""
    gy = None
    lo, hi = np.full(3, 1e18), np.full(3, -1e18)
    for it in items:
        if tuple(getattr(it, 'ground_fade', (0.0, 0.0, 0.0, 0.0)))[3] > 0.5:
            gy = float(it.bmin[1])
            continue
        if not it.cast_shadow or _item_kind(it) in SITE_SKIP_KINDS:   # trees far out: not the site
            continue
        a, b = np.asarray(it.bmin, 'f8'), np.asarray(it.bmax, 'f8')
        if not np.any(b - a):
            continue
        lo, hi = np.minimum(lo, a), np.maximum(hi, b)
    if hi[0] < lo[0]:
        return None
    if gy is None:
        gy = float(lo[1])
    cx, cz = float(lo[0] + hi[0]) * 0.5, float(lo[2] + hi[2]) * 0.5
    half = min(max(float(hi[0] - lo[0]), float(hi[2] - lo[2])) * 0.5 + 120.0, OVERHEAD_MAX_HALF_IN)
    top = float(max(hi[1], gy)) + 12.0
    return cx, cz, half, top, top - (gy - 12.0), gy


def overhead_vp(cx, cz, half, top, depth):
    """Orthographic straight-down view-proj: plan (x, -z) -> uv, depth = (top - y) / depth."""
    view = look_at((cx, top, cz), (cx, top - 1.0, cz)).astype('f8')
    return (ortho(-half, half, -half, half, 0.0, depth).astype('f8') @ view).astype('f4')


FIT_MARGIN = 1.35       # fit sphere = slice sphere x this (room to move before a refit)
REFIT_SHRINK = 0.55     # refit when the slice sphere shrinks below this share (zoom in)


def _quantise_radius(r):
    """Quarter-octave steps: a kept radius (texel size) only changes on a refit."""
    return float(2.0 ** (math.ceil(math.log2(max(r, 1e-3)) * 4.0) / 4.0))


def fit_cascade(corners, light_dir, res, scene_radius, radius=None):
    """(light view-proj, texel size, centre, radius) for a frustum slice.  ``radius`` forces the
    fit radius (cache: FIT_MARGIN + quantisation); default = the slice sphere, 1/16 in steps."""
    c = corners.mean(0)
    r = float(np.max(np.linalg.norm(corners - c, axis=1)))
    r = float(radius) if radius is not None else math.ceil(r * 16.0) / 16.0
    L = np.asarray(light_dir, 'f8') / np.linalg.norm(light_dir)
    back = r + scene_radius
    view = look_at(c + L * back, c).astype('f8')
    # texel snapping: move the light-space origin in whole texels
    texel = 2.0 * r / res
    o = view @ np.array([0, 0, 0, 1.0])
    snap = np.array([math.floor(o[0] / texel) * texel - o[0], math.floor(o[1] / texel) * texel - o[1]])
    view[0, 3] += snap[0]
    view[1, 3] += snap[1]
    proj = ortho(-r, r, -r, r, 0.0, 2.0 * back).astype('f8')
    return (proj @ view).astype('f4'), texel, c, r


def fit_holds(fit, corners):
    """True while a kept fit still covers the slice (no refit needed)."""
    if fit is None:
        return False
    c = corners.mean(0)
    r = float(np.max(np.linalg.norm(corners - c, axis=1)))
    d = float(np.linalg.norm(c - fit['c']))
    return d + r <= fit['r'] and r >= REFIT_SHRINK * fit['r'] / FIT_MARGIN


class ShadowCSMPass(Pass):
    name = 'shadow_csm'
    budget_ms = 2.0

    def __init__(self):
        super().__init__()
        self.atlas = None
        self.fbo = None
        self.raw = None
        self._cfg = None
        self._vaos = {}
        self._cc = None          # (items, n, corners, zero) caster AABB cache (CQ)
        self._fits = [None] * 4        # kept cascade fits (see module doc)
        self._content = None           # (casters, sun, tier, ...) the cached maps were drawn for
        self.renders = 0               # cascades drawn
        self.reuses = 0                # cascades served from the cache
        self._shadow_pack = None        # last packed targets['shadow'] (reused on a full hit)
        self._shadow_pack_key = None
        self.refits = 0
        self._extra = []               # shadow_casters_extra registry handed to the plug-ins
        self._extra_bad = set()        # id() of casters that raised (dropped)
        self.extra_drawn = 0
        self.over = self.over_fbo = None   # task 8.2 top-down height map (static, per item list)
        self._over_key = None
        self._over_info = None
        self.over_renders = 0

    def _alloc(self, n, res):
        import moderngl
        if self._cfg == (n, res):
            return
        for o in (self.fbo, self.atlas, self.raw):
            if o is not None:
                o.release()
        cols = 1 if n == 1 else 2
        rows = (n + 1) // 2
        self.atlas = self.ctx.depth_texture((cols * res, rows * res))
        self.atlas.compare_func = '<='
        self.atlas.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.atlas.repeat_x = self.atlas.repeat_y = False
        self.raw = self.ctx.sampler(texture=self.atlas, filter=(moderngl.NEAREST, moderngl.NEAREST),
                                    compare_func='', repeat_x=False, repeat_y=False)
        self.fbo = self.ctx.framebuffer(depth_attachment=self.atlas)
        self._cfg = (n, res)
        self.invalidate()
        self._grid = (cols, rows)

    def invalidate(self):
        self._fits = [None] * 4
        self._content = None
        self._shadow_pack = None
        self._shadow_pack_key = None

    def _overhead(self, frame):
        """Top-down depth of the opaque casters -> targets['overhead'] (SSAOPass: AO under the
        eaves and at the wall / ground contact).  Drawn once per item list (static scene)."""
        import moderngl
        items = frame.opaque
        if not frame.tier.ssao or not items:
            frame.targets.pop('overhead', None)
            return
        key = (id(items), len(items), getattr(frame, 'scene_gen', None))
        if key != self._over_key:
            reg = overhead_region(items)
            self._over_key = key
            self._over_info = None
            if reg is not None:
                if self.over is None:
                    self.over = self.ctx.depth_texture((OVERHEAD_RES, OVERHEAD_RES))
                    self.over.compare_func = ''
                    self.over.filter = (moderngl.LINEAR, moderngl.LINEAR)
                    self.over.repeat_x = self.over.repeat_y = False
                    self.over_fbo = self.ctx.framebuffer(depth_attachment=self.over)
                cx, cz, half, top, depth, gy = reg
                vp = overhead_vp(cx, cz, half, top, depth)
                ctx = self.ctx
                self.over_fbo.use()
                self.over_fbo.viewport = (0, 0, OVERHEAD_RES, OVERHEAD_RES)
                self.over_fbo.clear(depth=1.0)
                ctx.enable(moderngl.DEPTH_TEST)
                ctx.depth_func = '<'
                ctx.disable(moderngl.CULL_FACE)
                prog = self.prog('shadow_depth', frame)
                set_uniform(prog, 'u_light_vp', vp)
                for it in items:
                    if it.cast_shadow:
                        set_uniform(prog, 'u_model', it.model)
                        mesh_vao(ctx, prog, it.vbo, it.ibo, self._vaos).render(moderngl.TRIANGLES)
                ctx.disable(moderngl.DEPTH_TEST)
                self.over_renders += 1
                self._over_info = {'depth': self.over, 'rect': (cx, cz, 0.5 / half, gy), 'y': (top, depth)}
        if self._over_info is None:
            frame.targets.pop('overhead', None)
        else:
            frame.targets['overhead'] = self._over_info

    def _run(self, frame):
        import moderngl
        self._overhead(frame)
        t = frame.tier
        n, res = t.shadow_cascades, t.shadow_res
        if n <= 0 or frame.sun_dir[1] <= 0.0:
            frame.targets.pop('shadow', None)
            return
        self._alloc(n, res)
        cols, rows = self._grid
        ctx = self.ctx
        far = min(frame.far, site_shadow_far(t.shadow_far, frame.cam_pos, frame.targets.get('site'), frame.sun_dir))
        splits = cascade_splits(max(frame.near, 1.0), far, n)
        scene_r = float(frame.targets.get('scene_radius', far))
        grass = frame.grass if (t.grass_shadows and frame.grass is not None) else None
        extra, extra_rev = self._extra_casters(frame.targets)
        extra_near = _extra_near_in(t) if extra else 0.0
        content = (getattr(frame, 'scene_gen', None), len(frame.opaque), n, res, t.name,
                   tuple(round(float(x), 4) for x in frame.sun_dir), round(scene_r, 1),
                   None if grass is None else gen_of(grass), tuple(round(x, 2) for x in splits), extra_rev)
        if content != self._content:
            self._fits = [None] * 4
            self._content = content
        todo = []
        d0 = max(frame.near, 1.0)
        starts = []
        for i in range(n):
            starts.append(d0)
            corners = frustum_slice_corners(frame.view, frame.proj, d0, splits[i])
            if not fit_holds(self._fits[i], corners):
                cc = corners.mean(0)
                rr = float(np.max(np.linalg.norm(corners - cc, axis=1)))
                vp, texel, c, r = fit_cascade(corners, frame.sun_dir, res, scene_r,
                                              radius=_quantise_radius(rr * FIT_MARGIN))
                self._fits[i] = {'vp': vp, 'texel': texel, 'c': c, 'r': r}
                self.refits += 1
                todo.append(i)
            d0 = splits[i]
        if todo:
            ctx.enable(moderngl.DEPTH_TEST)
            ctx.depth_func = '<'
            ctx.disable(moderngl.CULL_FACE)
            try:
                ctx.polygon_offset = (1.5, 2.0)
            except AttributeError:
                pass
            self.fbo.use()
            prog = self.prog('shadow_depth', frame)
            gprog = self.prog('grass_shadow', frame) if grass is not None else None
            items = frame.opaque
            if self._cc is None or self._cc[0] is not items or self._cc[1] != len(items):
                self._cc = (items, len(items)) + caster_corners(items)
            cc, cz = self._cc[2], self._cc[3]
            for i in todo:
                vp = self._fits[i]['vp']
                cx, cy = i % cols, i // cols
                vpr = (cx * res, cy * res, res, res)
                self.fbo.viewport = vpr
                self.fbo.clear(depth=1.0, viewport=vpr)
                set_uniform(prog, 'u_light_vp', vp)
                inside = casters_in_cascade(vp, cc, cz)
                for k, item in enumerate(items):
                    if not item.cast_shadow or not inside[k]:
                        continue
                    set_uniform(prog, 'u_model', item.model)
                    mesh_vao(ctx, prog, item.vbo, item.ibo, self._vaos).render(moderngl.TRIANGLES)
                if gprog is not None and i == 0:     # blades self-shadow in the nearest cascade only
                    grass.draw(gprog, frame, view_proj=vp, shadow=True, max_instances=GRASS_SHADOW_BUDGET)
                for cb in (extra if starts[i] < extra_near else ()):   # plug-in casters (QB veg), same FBO + viewport
                    try:
                        r = cb(frame, vp)
                        self.extra_drawn += int(r or 0) if isinstance(r, (int, np.integer)) else 0
                    except Exception as exc:
                        self._extra_bad.add(_cb_key(cb))
                        LOG.exception('shadow caster %r failed; dropped: %s', cb, exc)
                    self.fbo.use()
                    self.fbo.viewport = vpr
                    ctx.enable(moderngl.DEPTH_TEST)
                    ctx.depth_func = '<'
            try:
                ctx.polygon_offset = (0.0, 0.0)
            except AttributeError:
                pass
            ctx.disable(moderngl.DEPTH_TEST)
            self.renders += len(todo)
        self.reuses += n - len(todo)
        pack_key = (None if not self._fits or self._fits[0] is None else id(self._fits[0]['vp']),
                    n, cols, rows, tuple(float(x) for x in splits), id(self.atlas))
        if not todo and self._shadow_pack is not None and self._shadow_pack_key == pack_key:
            frame.targets['shadow'] = self._shadow_pack
            frame.targets['shadow_drawn'] = 0
        else:
            vps = np.zeros((4, 4, 4), 'f4')
            fars = np.full(4, 1e9, 'f4')
            rects = np.zeros((4, 4), 'f4')
            texels = np.ones(4, 'f4')
            for i in range(n):
                f = self._fits[i]
                cx, cy = i % cols, i // cols
                vps[i], fars[i], texels[i] = f['vp'], splits[i], f['texel']
                rects[i] = (cx / cols, cy / rows, 1.0 / cols, 1.0 / rows)
            pack = {'depth': self.atlas, 'raw_sampler': self.raw, 'vp': vps, 'far': fars,
                    'rect': rects, 'texel': texels, 'n': n}
            self._shadow_pack = pack
            self._shadow_pack_key = pack_key
            frame.targets['shadow'] = pack
            frame.targets['shadow_drawn'] = len(todo)

    def _extra_casters(self, T):
        """-> (callables to draw this frame, cache-key revision); re-arms the registry."""
        seen, out = set(), []
        cur = T.get('shadow_casters_extra')
        pool = list(self._extra) + (list(cur) if isinstance(cur, (list, tuple)) and cur is not self._extra else [])
        for cb in pool:
            if not callable(cb):
                continue
            k = _cb_key(cb)
            if k in seen or k in self._extra_bad:
                continue
            seen.add(k)
            out.append(cb)
        self._extra.clear()
        T['shadow_casters_extra'] = self._extra     # plug-ins append here (picked up next frame)
        rev = []
        for cb in out:
            owner = getattr(cb, '__self__', None)
            r = getattr(owner, '_inst_key', None)
            if r is None:
                r = getattr(owner, 'shadow_rev', None)
            rev.append((getattr(cb, '__qualname__', repr(cb)), None if owner is None else gen_of(owner), repr(r)))
        rev.append(repr(T.get('shadow_casters_rev')))
        return out, hash(tuple(rev))

    def _release(self):
        release_vaos(self._vaos)
        for o in (self.fbo, self.atlas, self.raw, self.over_fbo, self.over):
            if o is not None:
                o.release()
        self.over = self.over_fbo = None
        self._over_key = self._over_info = None
