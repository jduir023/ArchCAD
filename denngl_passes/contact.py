"""Screen-space contact shadows (CP task 9.1).

Runs right after ResolvePass, so T['depth_full'] already holds the scene, grass and the 'veg'
plug-ins (shrubs, props): a short march toward the sun through that depth finds the small
occluders the shadow atlas misses (post feet, shrub bases, props on a slab, window frames on
siding) and multiplies the sunlit part of the HDR down.  Tier.contact_shadows (Medium+),
Tier.contact_steps (shader define CONTACT_STEPS), Tier.contact_len_in; the look option
'contact' (frame_view.look_options) can switch it off.  Output is clamped to [0, 1] in the
shader (a NaN depth/normal gives 1 = untouched), so it can never put NaN / Inf into HDR.
"""
from __future__ import annotations

import numpy as np

from ._mgl import moderngl
from .base import Pass, set_all, bind_tex, bind_lighting

STRENGTH = 0.6            # max darkening of the sunlit part
FADE_FAR_IN = 140 * 12.0  # gone by 140 ft (the cascades resolve the far field)


class ContactShadowPass(Pass):
    name = 'contact'
    budget_ms = 0.6

    def __init__(self):
        super().__init__()
        self._fbos = {}

    def _run(self, frame):
        t = frame.tier
        T = frame.targets
        look = getattr(frame, 'look', None) or {}
        hdr, depth, nr = T.get('hdr'), T.get('depth_full') or T.get('depth'), T.get('normal_rough')
        if not getattr(t, 'contact_shadows', False) or not look.get('contact', True) \
                or hdr is None or depth is None or nr is None:
            T['contact_on'] = False
            return
        sd = np.asarray(frame.sun_dir, 'f8')
        if not np.all(np.isfinite(sd)) or sd[1] <= 0.02:      # sun below / on the horizon
            T['contact_on'] = False
            return
        view = np.asarray(frame.view, 'f8')
        sv = view[:3, :3] @ sd
        n = float(np.linalg.norm(sv))
        if not np.isfinite(n) or n < 1e-6:
            T['contact_on'] = False
            return
        ctx = self.ctx
        e = self._fbos.get(id(hdr))
        if e is None or e[0] is not hdr:
            if e is not None:
                e[1].release()
            e = self._fbos[id(hdr)] = (hdr, ctx.framebuffer([hdr]))
        p = self.prog('contact', frame)
        e[1].use()
        unit = bind_lighting(p, frame, first_unit=2)
        bind_tex(p, 'u_depth', depth, 0)
        bind_tex(p, 'u_normal_rough', nr, 1)
        inv_p = getattr(frame, 'inv_jittered_proj', None)
        if inv_p is None:
            inv_p = np.linalg.inv(np.asarray(frame.jittered_proj, 'f8')).astype('f4')
        inv_v = getattr(frame, 'inv_view', None)
        if inv_v is None:
            inv_v = np.linalg.inv(np.asarray(frame.view, 'f8')).astype('f4')
        set_all(p, {'u_proj': frame.jittered_proj, 'u_inv_proj': inv_p,
                    'u_inv_view': inv_v,
                    'u_sun_view': tuple(float(x) for x in sv / n), 'u_sun_dir': tuple(float(x) for x in sd),
                    'u_len': float(getattr(t, 'contact_len_in', 12.0)), 'u_strength': STRENGTH,
                    'u_fade_far': FADE_FAR_IN,
                    'u_frame': float(frame.frame_index % 8) if t.taa else 0.0})
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.DST_COLOR, moderngl.ZERO
        try:
            self.res.fullscreen(p)
        finally:
            ctx.disable(moderngl.BLEND)
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
        T['contact_on'] = True
        del unit

    def _release(self):
        for e in self._fbos.values():
            e[1].release()
        self._fbos.clear()
