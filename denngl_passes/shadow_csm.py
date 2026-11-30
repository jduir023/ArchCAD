"""Cascaded shadow maps (CP).  Plan section 4 row 3.

2-4 cascades packed into one depth atlas (GL 3.3 has no depth texture arrays in
moderngl), practical split scheme, bounding-sphere fit + texel snapping (no
shimmer when the camera moves), PCF 3x3/5x5 with hardware compare, PCSS-lite on
High/Ultra, normal-offset bias in the receiver (csm.glsl), polygon offset in
the caster.  Grass blades cast into cascades 0-1 on High/Ultra.

Open: per-cascade caster culling should use denngl_scene's AABB arrays (CQ);
today every DrawItem is drawn into every cascade.
"""
from __future__ import annotations

import math

import numpy as np

from .base import Pass, mesh_vao, set_all
from .frame_view import look_at, ortho, set_uniform

SPLIT_LAMBDA = 0.6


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


def fit_cascade(corners, light_dir, res, scene_radius):
    c = corners.mean(0)
    r = float(np.max(np.linalg.norm(corners - c, axis=1)))
    r = math.ceil(r * 16.0) / 16.0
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
    return (proj @ view).astype('f4'), texel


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
        self._cc = None          # (items, n, corners, zero) caster AABB cache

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
        self._grid = (cols, rows)

    def _run(self, frame):
        import moderngl
        t = frame.tier
        n, res = t.shadow_cascades, t.shadow_res
        if n <= 0 or frame.sun_dir[1] <= 0.0:
            frame.targets.pop('shadow', None)
            return
        self._alloc(n, res)
        cols, rows = self._grid
        ctx = self.ctx
        far = min(frame.far, t.shadow_far)
        splits = cascade_splits(max(frame.near, 1.0), far, n)
        scene_r = float(frame.targets.get('scene_radius', far))
        vps = np.zeros((4, 4, 4), 'f4')
        fars = np.full(4, 1e9, 'f4')
        rects = np.zeros((4, 4), 'f4')
        texels = np.ones(4, 'f4')
        self.fbo.use()
        self.fbo.clear(depth=1.0)
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_func = '<'
        ctx.disable(moderngl.CULL_FACE)
        try:
            ctx.polygon_offset = (1.5, 2.0)
        except AttributeError:
            pass
        prog = self.prog('shadow_depth', frame)
        gprog = self.prog('grass_shadow', frame) if (t.grass_shadows and frame.grass is not None) else None
        d0 = max(frame.near, 1.0)
        items = frame.opaque
        if self._cc is None or self._cc[0] is not items or self._cc[1] != len(items):
            self._cc = (items, len(items)) + caster_corners(items)
        cc, cz = self._cc[2], self._cc[3]
        for i in range(n):
            corners = frustum_slice_corners(frame.view, frame.proj, d0, splits[i])
            vp, texel = fit_cascade(corners, frame.sun_dir, res, scene_r)
            vps[i], fars[i], texels[i] = vp, splits[i], texel
            cx, cy = i % cols, i // cols
            rects[i] = (cx / cols, cy / rows, 1.0 / cols, 1.0 / rows)
            self.fbo.viewport = (cx * res, cy * res, res, res)
            set_uniform(prog, 'u_light_vp', vp)
            inside = casters_in_cascade(vp, cc, cz)
            for k, item in enumerate(items):
                if not item.cast_shadow or not inside[k]:
                    continue
                set_uniform(prog, 'u_model', item.model)
                mesh_vao(ctx, prog, item.vbo, item.ibo, self._vaos).render(moderngl.TRIANGLES)
            if gprog is not None and i == 0:     # blades self-shadow in the nearest cascade only
                frame.grass.draw(gprog, frame, view_proj=vp, shadow=True, max_instances=GRASS_SHADOW_BUDGET)
            d0 = splits[i]
        try:
            ctx.polygon_offset = (0.0, 0.0)
        except AttributeError:
            pass
        ctx.disable(moderngl.DEPTH_TEST)
        frame.targets['shadow'] = {'depth': self.atlas, 'raw_sampler': self.raw, 'vp': vps, 'far': fars,
                                   'rect': rects, 'texel': texels, 'n': n}

    def _release(self):
        for v in self._vaos.values():
            v.release()
        for o in (self.fbo, self.atlas, self.raw):
            if o is not None:
                o.release()
