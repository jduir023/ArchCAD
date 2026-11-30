"""Real grass blades (CP).  Plan section 4 row 9.

GPU-instanced 7-vertex curved blade strips.  Per-instance data from
grass_scatter.scatter_grass(ScatterSpec) (deterministic seed).  Wind sway + gusts in
the vertex shader.  LOD: 10 ft chunks, CPU frustum + distance cull per chunk; each
chunk's instances are rank-sorted so drawing a prefix is a density level, and the
vertex shader fades blades out by rank (no popping).  Shading: wrapped diffuse,
back-light translucency, CSM shadow, IBL irradiance, root AO / clump tint.

Not yet: the textured grass-card ring past grass_lod_far (Tier.grass_cards) and the
optional GL 4.3 compute cull - Phase 4 items.
Input: scene3d.ScatterSpec from Frame.scatter / Scene.scatter (FrameView.grass, built by _local_api.adapt).
"""
from __future__ import annotations

import math

from ._mgl import moderngl
import numpy as np

from .base import Pass, set_all, camera_uniforms, bind_lighting
from .grass_scatter import scatter_grass, INST_FLOATS

# 7-vertex strip: (side, t) pairs root -> tip
BLADE = np.array([(-1, 0.0), (1, 0.0), (-1, 0.3), (1, 0.3), (-1, 0.62), (1, 0.62), (0, 1.0)], 'f4')
GRASS_ROOT = (0.035, 0.06, 0.018)
GRASS_TIP = (0.16, 0.27, 0.06)


def frustum_planes(vp):
    m = np.asarray(vp, 'f8')
    planes = [m[3] + m[0], m[3] - m[0], m[3] + m[1], m[3] - m[1], m[3] + m[2], m[3] - m[2]]
    return [p / np.linalg.norm(p[:3]) for p in planes]


def aabb_visible(planes, bmin, bmax):
    for p in planes:
        x = bmax[0] if p[0] >= 0 else bmin[0]
        y = bmax[1] if p[1] >= 0 else bmin[1]
        z = bmax[2] if p[2] >= 0 else bmin[2]
        if p[0] * x + p[1] * y + p[2] * z + p[3] < 0:
            return False
    return True


class GrassField:
    def __init__(self, ctx, spec, tier):
        self.ctx = ctx
        # Tier density wins (the LOD budget is per tier); ScatterSpec density scales it (30 = nominal).
        sd = spec.get('density_per_ft2', 0.0) if isinstance(spec, dict) else getattr(spec, 'density_per_ft2', 0.0)
        inst, chunks = scatter_grass(spec, density_override=tier.grass_density_ft2 * ((float(sd) / 30.0) if sd else 1.0))
        self.count = len(inst)
        self.blade = ctx.buffer(BLADE.tobytes())
        self.chunks = []
        for pmin, pmax, start, n in chunks:
            # plan (x, y, z) box -> Quick-frame box (x, z, -y)
            bmin = (pmin[0], pmin[2], -pmax[1])
            bmax = (pmax[0], pmax[2], -pmin[1])
            buf = ctx.buffer(np.ascontiguousarray(inst[start:start + n]).tobytes())
            self.chunks.append({'bmin': bmin, 'bmax': bmax, 'n': n, 'buf': buf})
        self._vaos = {}
        self.drawn = 0
        self.tier = tier

    def _vao(self, prog, i):
        k = (id(prog), i)
        v = self._vaos.get(k)
        if v is None:
            c = self.chunks[i]
            v = self.ctx.vertex_array(prog, [(self.blade, '2f', 'in_blade'),
                                            (c['buf'], '3f 4f 4f/i', 'in_ipos', 'in_iparam', 'in_itint')])
            self._vaos[k] = v
        return v

    def density_at(self, d):
        t = self.tier
        k = min(max((d - t.grass_lod_near) / max(t.grass_lod_far - t.grass_lod_near, 1.0), 0.0), 1.0)
        return 1.0 + (t.grass_lod_min_density - 1.0) * (k * k * (3 - 2 * k))

    def draw(self, prog, frame, view_proj=None, shadow=False):
        t = frame.tier
        vp = view_proj if view_proj is not None else frame.view_proj
        planes = frustum_planes(vp)
        cam = np.asarray(frame.cam_pos, 'f8')
        set_all(prog, {
            'u_view_proj': vp if shadow else (frame.jittered_proj @ frame.view).astype('f4'),
            'u_cur_view_proj': frame.view_proj, 'u_prev_view_proj': frame.prev_view_proj if frame.prev_view_proj is not None else frame.view_proj,
            'u_cam_pos': tuple(float(x) for x in cam), 'u_time': float(frame.time),
            'u_prev_time': float(frame.time - frame.dt), 'u_wind_dir': (0.8, 0.6), 'u_wind_strength': 0.35,
            'u_wind_gust_scale': 90.0, 'u_lod_dist': (t.grass_lod_near, t.grass_lod_far),
            'u_lod_min_density': t.grass_lod_min_density, 'u_lod_fade': 0.06,
        })
        budget = t.grass_max_instances
        drawn = 0
        order = []
        for i, c in enumerate(self.chunks):
            if not aabb_visible(planes, c['bmin'], c['bmax']):
                continue
            centre = (np.asarray(c['bmin']) + np.asarray(c['bmax'])) * 0.5
            dmin = max(0.0, float(np.linalg.norm(centre - cam)) - 0.71 * 120.0)
            order.append((dmin, i))
        order.sort()
        for dmin, i in order:
            c = self.chunks[i]
            n = min(c['n'], int(math.ceil(c['n'] * min(1.0, self.density_at(dmin) + 0.06))))
            if drawn + n > budget:
                n = max(0, budget - drawn)
            if n <= 0:
                break
            self._vao(prog, i).render(moderngl.TRIANGLE_STRIP, vertices=7, instances=n)
            drawn += n
        if not shadow:
            self.drawn = drawn
        return drawn

    def release(self):
        for v in self._vaos.values():
            v.release()
        for c in self.chunks:
            c['buf'].release()
        self.blade.release()


class GrassPass(Pass):
    name = 'grass'
    budget_ms = 2.5

    def _run(self, frame):
        g = frame.grass
        if g is None or not frame.tier.grass_blades:
            return
        ctx = self.ctx
        fbo = frame.targets['main_fbo']
        fbo.use()
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_func = '<='
        ctx.disable(moderngl.CULL_FACE)
        p = self.prog('grass', frame)
        set_all(p, camera_uniforms(frame))
        bind_lighting(p, frame, first_unit=8)
        set_all(p, {'u_grass_root': GRASS_ROOT, 'u_grass_tip': GRASS_TIP, 'u_translucency': 0.6})
        g.draw(p, frame)
        ctx.disable(moderngl.DEPTH_TEST)
        frame.targets['grass_drawn'] = g.drawn
