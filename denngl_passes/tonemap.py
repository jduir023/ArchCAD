"""HDR -> display (CP).  Plan section 4 row 6.

Auto exposure (log-luminance mip chain + temporal adaptation, Medium+), legacy small bloom
(13-tap down / tent up) only behind Tier.bloom, which is False on every tier: bloom belongs to
QB's atmos_bloom plug-in (post_hdr), so there is no double bloom.  ACES fitted (Hill RRT+ODT; Narkowicz on Low), one sRGB
encode with dither, then the Florida grade LUT (grade.py, task 6.5).  Output: RGBA8 'ldr' (luma in alpha for FXAA) and 'output' fbo.
"""
from __future__ import annotations

import math

from ._mgl import moderngl

from .base import Pass, set_all, bind_tex
from . import grade

BLOOM_LEVELS = 5
KEY = 0.20          # task 6.5: a touch brighter for Florida sun (was 0.18)


class TonemapPass(Pass):
    name = 'tonemap'
    budget_ms = 0.5

    def __init__(self):
        super().__init__()
        self.ldr = self.f_ldr = None
        self.lum = self.f_lum = None
        self.exp = [None, None]
        self.f_exp = [None, None]
        self.ei = 0
        self.bloom = []
        self.f_bloom = []
        self.first = True
        self.lut = None
        self.manual_exposure = 1.55  # Low tier (no auto exposure): typical daylight value of the auto loop

    def resize(self, w, h):
        super().resize(w, h)
        self._release()
        ctx = self.ctx
        self.ldr = ctx.texture((w, h), 4)
        self.ldr.repeat_x = self.ldr.repeat_y = False
        self.f_ldr = ctx.framebuffer([self.ldr])
        self.lum = ctx.texture((256, 128), 1, dtype='f4')
        self.f_lum = ctx.framebuffer([self.lum])
        for k in range(2):
            self.exp[k] = ctx.texture((1, 1), 1, dtype='f4')
            self.f_exp[k] = ctx.framebuffer([self.exp[k]])
        self.bloom, self.f_bloom = [], []     # allocated on first use (Tier.bloom; off on every tier)
        self.first = True

    def _bloom_chain(self):
        """Legacy CP bloom mip chain, only built when a tier turns Tier.bloom on.  Bloom belongs
        to QB's atmos_bloom (post_hdr plug-in), so Tier.bloom is False on every tier."""
        if self.bloom:
            return
        bw, bh = self.size
        for i in range(BLOOM_LEVELS):
            bw, bh = max(1, bw // 2), max(1, bh // 2)
            t = self.ctx.texture((bw, bh), 4, dtype='f2')
            t.repeat_x = t.repeat_y = False
            self.bloom.append(t)
            self.f_bloom.append(self.ctx.framebuffer([t]))

    def _run(self, frame):
        t = frame.tier
        T = frame.targets
        hdr = T['hdr']
        ctx = self.ctx
        if t.auto_exposure:
            p = self.prog('lum_log', frame)
            self.f_lum.use()
            bind_tex(p, 'u_hdr', hdr, 0)
            self.res.fullscreen(p)
            self.lum.build_mipmaps()
            self.lum.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            a = self.prog('exposure_adapt', frame)
            dst, src = self.ei, 1 - self.ei
            self.f_exp[dst].use()
            bind_tex(a, 'u_lum', self.lum, 0)
            bind_tex(a, 'u_prev', self.exp[src], 1)
            from .look import exposure_clamp           # r8: dusk may not be exposed back up past the cap
            evc = exposure_clamp(getattr(frame, 'night_k', 0.0), getattr(frame, 'look', None))
            set_all(a, {'u_lum_lod': float(int(math.log2(256))), 'u_dt': float(frame.dt), 'u_speed': 1.5,
                        'u_key': KEY, 'u_ev_clamp': evc, 'u_reset': 1 if self.first else 0})
            self.res.fullscreen(a)
            exp_tex = self.exp[dst]
            self.ei = src
            self.first = False
        else:
            exp_tex = self.res.white_tex()
        bloom_tex = self.res.white_tex()
        if t.bloom:
            self._bloom_chain()
            d = self.prog('bloom_down', frame)
            src_tex = hdr
            for i in range(BLOOM_LEVELS):
                self.f_bloom[i].use()
                bind_tex(d, 'u_src', src_tex, 0)
                set_all(d, {'u_threshold': 1.0 if i == 0 else 0.0})
                self.res.fullscreen(d)
                src_tex = self.bloom[i]
            u = self.prog('bloom_up', frame)
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.ONE, moderngl.ONE
            for i in range(BLOOM_LEVELS - 1, 0, -1):
                self.f_bloom[i - 1].use()
                bind_tex(u, 'u_src', self.bloom[i], 0)
                set_all(u, {'u_radius': 1.0})
                self.res.fullscreen(u)
            ctx.disable(moderngl.BLEND)
            bloom_tex = self.bloom[0]
        p = self.prog('tonemap', frame)
        self.f_ldr.use()
        bind_tex(p, 'u_hdr', hdr, 0)
        bind_tex(p, 'u_bloom', bloom_tex, 1)
        bind_tex(p, 'u_exposure', exp_tex, 2)
        gmix = float((frame.sky or {}).get('grade', grade.GRADE_STRENGTH))
        if self.lut is None:            # always bound: a sampler3D left on unit 0 would clash with u_hdr
            n = grade.LUT_SIZE
            self.lut = ctx.texture3d((n, n, n), 4, grade.bake_lut(n).tobytes(), dtype='f2')
            self.lut.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.lut.repeat_x = self.lut.repeat_y = self.lut.repeat_z = False
        bind_tex(p, 'u_lut', self.lut, 3)
        look = getattr(frame, 'look', None) or {}
        film = bool(look.get('film', True))
        ev = float(look.get('ev', 0.0))
        from .look import ev_bias, wet_ev_bias
        ev += ev_bias(getattr(frame, 'night_k', 0.0))       # r5: dusk / night keyed darker
        ev += wet_ev_bias(look.get('wet', 0.0))             # r5.6: wet keyed darker too
        set_all(p, {'u_ev_comp': float(2.0 ** max(min(ev, 4.0), -4.0)) if math.isfinite(ev) else 1.0,
                    'u_grain': float(getattr(t, 'film_grain', 0.0)) if film else 0.0,
                    'u_vignette': float(getattr(t, 'vignette', 0.0)) if film else 0.0,
                    'u_grain_seed': float(frame.frame_index % 64)})
        set_all(p, {'u_lut_mix': gmix, 'u_lut_size': float(grade.LUT_SIZE),
                    'u_auto': 1 if t.auto_exposure else 0, 'u_manual_exposure': float(self.manual_exposure),
                    'u_bloom_strength': 0.04 if t.bloom else 0.0})
        self.res.fullscreen(p)
        T['ldr'] = self.ldr
        T['output'] = self.f_ldr
        T['output_tex'] = self.ldr

    def _release(self):
        objs = [getattr(self, 'lut', None), self.f_ldr, self.ldr, self.f_lum, self.lum, *self.f_exp, *self.exp, *self.f_bloom, *self.bloom]
        for o in objs:
            if o is not None:
                o.release()
        self.lut = None
        self.bloom, self.f_bloom = [], []
        self.exp, self.f_exp = [None, None], [None, None]
