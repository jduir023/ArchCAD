"""Screen-space reflections + box-projected reflection probes (CP).  Plan section 4 row 7.

SSRPass (High/Ultra): half-res view-space march on the depth buffer for smooth
surfaces (glass, metal, wet/polished), then the composite replaces the split-sum
env specular with the SSR hit where confident.  Probes (all tiers): one
box-projected cube per building, captured on model change by ReflectionProbe.capture()
with a caller-supplied draw function; ibl.glsl blends it into env_specular.

Probe placement: Scene.center/radius (building AABB from denngl_scene when CQ exposes it).
"""
from __future__ import annotations

from ._mgl import moderngl
import numpy as np

from .base import Pass, set_all, bind_tex, bind_lighting
from .frame_view import look_at, perspective

# GL cube face order +X -X +Y -Y +Z -Z with GL's up vectors (Z-up world is fine: just directions)
CUBE_FACES = [((1, 0, 0), (0, -1, 0)), ((-1, 0, 0), (0, -1, 0)), ((0, 1, 0), (0, 0, 1)),
              ((0, -1, 0), (0, 0, -1)), ((0, 0, 1), (0, -1, 0)), ((0, 0, -1), (0, -1, 0))]


class ReflectionProbe:
    def __init__(self, ctx, bmin, bmax, pos=None, size=128):
        self.ctx = ctx
        self.min = tuple(float(x) for x in bmin)
        self.max = tuple(float(x) for x in bmax)
        self.pos = tuple(float(x) for x in (pos if pos is not None else (np.add(bmin, bmax) * 0.5)))
        self.size = size
        self.cube = ctx.texture_cube((size, size), 4, dtype='f2')
        self.cube.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)

    def capture(self, draw_fn):
        """draw_fn(view, proj, fbo, size) renders HDR radiance into fbo (RGBA16F + depth)."""
        s = self.size
        col = self.ctx.texture((s, s), 4, dtype='f2')
        dep = self.ctx.depth_renderbuffer((s, s))
        fbo = self.ctx.framebuffer([col], dep)
        proj = perspective(90.0, 1.0, 2.0, 1.0e5)
        for i, (fwd, up) in enumerate(CUBE_FACES):
            view = look_at(self.pos, np.add(self.pos, fwd), up)
            fbo.use()
            fbo.clear(0, 0, 0, 1, depth=1.0)
            draw_fn(view, proj, fbo, s)
            self.cube.write(i, fbo.read(components=4, dtype='f2'))
        self.cube.build_mipmaps()
        for o in (fbo, col, dep):
            o.release()

    def as_target(self):
        return {'cube': self.cube, 'min': self.min, 'max': self.max, 'pos': self.pos}

    def release(self):
        self.cube.release()


class SSRPass(Pass):
    name = 'ssr'
    budget_ms = 1.5

    def __init__(self):
        super().__init__()
        self.ssr = self.out = self.f_ssr = self.f_out = None

    def resize(self, w, h):
        super().resize(w, h)
        for o in (self.f_ssr, self.f_out, self.ssr, self.out):
            if o is not None:
                o.release()
        self.ssr = self.ctx.texture((max(1, w // 2), max(1, h // 2)), 4, dtype='f2')
        self.out = self.ctx.texture((w, h), 4, dtype='f2')
        for t in (self.ssr, self.out):
            t.repeat_x = t.repeat_y = False
        self.f_ssr = self.ctx.framebuffer([self.ssr])
        self.f_out = self.ctx.framebuffer([self.out])

    def _run(self, frame):
        if not frame.tier.ssr:
            return
        T = frame.targets
        proj = frame.jittered_proj
        inv_proj = getattr(frame, 'inv_jittered_proj', None)
        if inv_proj is None:
            inv_proj = np.linalg.inv(np.asarray(proj, 'f8')).astype('f4')
        p = self.prog('ssr', frame)
        self.f_ssr.use()
        bind_tex(p, 'u_depth', T['depth'], 0)
        bind_tex(p, 'u_normal_rough', T['normal_rough'], 1)
        bind_tex(p, 'u_color', T['hdr'], 2)
        set_all(p, {'u_proj': proj, 'u_inv_proj': inv_proj, 'u_max_dist': 600.0, 'u_thickness': 18.0,
                    'u_max_rough': 0.35})
        self.res.fullscreen(p)
        c = self.prog('ssr_composite', frame)
        self.f_out.use()
        bind_tex(c, 'u_color', T['hdr'], 0)
        bind_tex(c, 'u_ssr', self.ssr, 1)
        bind_tex(c, 'u_spec_weight', T['specw'], 2)
        bind_tex(c, 'u_normal_rough', T['normal_rough'], 3)
        bind_tex(c, 'u_depth', T['depth'], 4)
        bind_lighting(c, frame, first_unit=8)
        set_all(c, {'u_inv_proj': inv_proj, 'u_inv_view': getattr(frame, 'inv_view', None) if getattr(frame, 'inv_view', None) is not None else np.linalg.inv(frame.view.astype('f8')).astype('f4')})
        self.res.fullscreen(c)
        T['hdr'] = self.out
        T['ssr'] = self.ssr

    def _release(self):
        for o in (self.f_ssr, self.f_out, self.ssr, self.out):
            if o is not None:
                o.release()
