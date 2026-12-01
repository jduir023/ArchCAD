"""Practical lights (CP task 9.3): the visible lamps of the porch / wall lights placed by
look.door_lights() (any plan: beside each exterior door).  Their light on walls, slabs and the
lawn is added in pbr.frag (u_pl_*); this pass only draws the glowing fixtures, additively into
HDR with the scene depth, right after the scene / grass / veg draws.  Lit by night factor
(look.night_factor: sun elevation, 'dusk' / 'night' sky) and the look option 'lights'.
"""
from __future__ import annotations

import numpy as np

from ._mgl import moderngl
from .base import Pass, set_all

GLOW_SIZE_IN = 5.0      # r5: was 4.5
CORE_GAIN = 0.012      # core radiance = PL_INTENSITY * CORE_GAIN (bloom does the rest)


class PracticalLightPass(Pass):
    name = 'practical'
    budget_ms = 0.1

    def __init__(self):
        super().__init__()
        self._vao = None

    def _run(self, frame):
        from .look import practical_uniforms
        k = float(getattr(frame, 'lights_k', 0.0) or 0.0)
        lights = getattr(frame, 'plights', None) or []
        fbo = frame.targets.get('sky_fbo')
        if k <= 0.0 or not lights or fbo is None:
            return
        u = practical_uniforms(lights, k)
        if u['u_pl_count'] <= 0:
            return
        ctx = self.ctx
        p = self.prog('plight', frame)
        jvp = getattr(frame, 'jittered_view_proj', None)
        if jvp is None:
            jvp = (frame.jittered_proj @ frame.view).astype('f4')
        set_all(p, {'u_view_proj': jvp,
                    'u_cam_pos': tuple(float(x) for x in frame.cam_pos), 'u_pl_pos': u['u_pl_pos'],
                    'u_size': GLOW_SIZE_IN, 'u_color': u['u_pl_color'], 'u_core': CORE_GAIN})
        if self._vao is None or self._vao[0] is not p:
            if self._vao is not None:
                self._vao[1].release()
            self._vao = (p, ctx.vertex_array(p, []))
        fbo.use()
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_func = '<='
        fbo.depth_mask = False
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE
        try:
            self._vao[1].render(moderngl.TRIANGLES, vertices=6, instances=int(u['u_pl_count']))
        finally:
            ctx.disable(moderngl.BLEND)
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
            fbo.depth_mask = True
            ctx.disable(moderngl.DEPTH_TEST)

    def _release(self):
        if self._vao is not None:
            self._vao[1].release()
            self._vao = None
