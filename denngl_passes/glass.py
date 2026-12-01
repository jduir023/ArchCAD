"""Glass (CP).  Plan section 4 row 7: Fresnel (dielectric IOR), thin-pane transmission of the
opaque scene behind (refraction offset, Beer-Lambert tint), env/probe reflection + sun glint.
Panes are sorted back to front and composited onto a copy of the opaque HDR frame.

Limit (documented): a pane behind another pane is seen through the opaque copy only, not
through the nearer pane's result (fine for house windows; revisit for glass railings).
"""
from __future__ import annotations

from ._mgl import moderngl
import numpy as np

from .base import Pass, mesh_vao, set_all, camera_uniforms, bind_lighting, bind_tex, release_vaos


class GlassPass(Pass):
    name = 'glass'
    budget_ms = 0.6

    def __init__(self):
        super().__init__()
        self.copy = self.f_copy = self.out = None
        self._fbos = {}
        self._vaos = {}

    def resize(self, w, h):
        super().resize(w, h)
        for o in (self.f_copy, self.copy):
            if o is not None:
                o.release()
        self.copy = self.ctx.texture((w, h), 4, dtype='f2')
        self.copy.repeat_x = self.copy.repeat_y = False
        self.f_copy = self.ctx.framebuffer([self.copy])
        for f in self._fbos.values():
            f[2].release()
        self._fbos.clear()

    def _run(self, frame):
        if not frame.glass:
            return
        ctx = self.ctx
        T = frame.targets
        hdr = T['hdr']
        key = (id(hdr), id(T['depth']))
        e = self._fbos.get(key)
        fbo = e[2] if (e is not None and e[0] is hdr and e[1] is T['depth']) else None
        if fbo is None:                     # identity-checked: a resized target can reuse an id()
            if e is not None:
                e[2].release()
            fbo = ctx.framebuffer([hdr], T['depth'])
            self._fbos[key] = (hdr, T['depth'], fbo)
        src = ctx.framebuffer([hdr])
        ctx.copy_framebuffer(self.f_copy, src)
        src.release()
        cam = np.asarray(frame.cam_pos, 'f8')
        items = sorted(frame.glass, key=lambda it: -float(np.linalg.norm(
            (np.asarray(it.bmin) + np.asarray(it.bmax)) * 0.5 - cam)))
        fbo.use()
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_func = '<='
        fbo.depth_mask = False
        p = self.prog('glass', frame)
        set_all(p, camera_uniforms(frame))
        unit = bind_lighting(p, frame, first_unit=8)
        bind_tex(p, 'u_scene', self.copy, unit)
        from .look import WINDOW_GLOW, WINDOW_GLOW_GAIN, glass_interior
        gk = float(getattr(frame, 'glow_k', 0.0) or 0.0)
        set_all(p, {'u_window_glow': tuple(float(c * WINDOW_GLOW_GAIN * gk) for c in WINDOW_GLOW)})
        set_all(p, {'u_interior_dim': glass_interior(getattr(frame, 'look', None))})   # r11: rooms darker than outdoors
        from pbr_materials import resolve
        for it in items:
            m = it.material if isinstance(it.material, dict) and 'kind' in it.material else resolve(it.material)
            set_all(p, {'u_model': it.model, 'u_base_color': tuple(m['base']), 'u_roughness': m['roughness'],
                        'u_ior': m.get('ior', 1.52), 'u_thickness': m.get('thickness', 0.25),
                        'u_transmission': m.get('transmission', 0.9), 'u_refract_px': 6.0})
            mesh_vao(ctx, p, it.vbo, it.ibo, self._vaos).render(moderngl.TRIANGLES)
        fbo.depth_mask = True
        ctx.disable(moderngl.DEPTH_TEST)

    def _release(self):
        release_vaos(self._vaos)
        for f in self._fbos.values():
            f[2].release()
        for o in (self.f_copy, self.copy):
            if o is not None:
                o.release()
