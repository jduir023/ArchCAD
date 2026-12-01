"""Restrained bloom plug-in pass (QB, qb-rend-veg).  Slot 'post_hdr', after atmos_fog.

Half-res soft-knee prefilter (only practicals, the sun and hot speculars), then a
4-6 level 13-tap down / tent up chain, added to linear HDR before exposure and ACES at
a small strength, so lit stucco never bleaches.  Writes its own RGBA16F target and
replaces targets['hdr'].

No double bloom: CP's TonemapPass still has its own small bloom while Tier.bloom is True
(medium+ at 0d4218a / 1a2affa).  This pass skips itself while that is on and records
targets['atmos_bloom'] = 'skipped: cp tonemap bloom on'; when CP sets Tier.bloom False
(PROPOSE_TO_CP.md) this one takes over.  Budget (design, High 720p): 0.25 ms.
"""
from __future__ import annotations

from ._mgl import moderngl
from .base import Pass, set_all, bind_tex
from .veg_lib.common import veg_tier, BUDGET_MS_HIGH

THRESHOLD = 2.0       # linear HDR, before exposure (CP's daylight auto exposure ~1.4)
KNEE = 0.6
STRENGTH = 0.035
MAX_LEVELS = 6
# QB-15x4 Florida haze balance: humid air forward-scatters more glow around the sun and hot
# speculars, so the bloom strength follows CP's turbidity gently (haze_scale: 1.0 at the
# default 2.6), clamped so clear presets stay crisp and overcast never bleaches stucco.
HAZE_BLOOM = (0.25, 0.85, 1.3)      # slope, min, max of the multiplier


def bloom_strength(sky) -> float:
    from .atmos_fog import haze_scale
    a, lo, hi = HAZE_BLOOM
    return float(STRENGTH * min(max(1.0 + a * (haze_scale(sky) - 1.0), lo), hi))


class AtmosBloomPass(Pass):
    name = 'atmos_bloom'
    slot = 'post_hdr'
    order = 20
    budget_ms = BUDGET_MS_HIGH['atmos_bloom']

    def __init__(self):
        super().__init__()
        self.levels, self.fbos = [], []
        self.out = self.fbo = None
        self.status = ''

    def resize(self, w, h):
        super().resize(w, h)
        self._release()
        ctx = self.ctx
        bw, bh = w, h
        for _ in range(MAX_LEVELS):
            bw, bh = max(1, bw // 2), max(1, bh // 2)
            t = ctx.texture((bw, bh), 4, dtype='f2')
            t.repeat_x = t.repeat_y = False
            self.levels.append(t)
            self.fbos.append(ctx.framebuffer([t]))
        self.out = ctx.texture((w, h), 4, dtype='f2')
        self.out.repeat_x = self.out.repeat_y = False
        self.fbo = ctx.framebuffer([self.out])

    def active(self, tier):
        vt = veg_tier(tier)
        if not vt['atmos_bloom'] or int(vt['atmos_bloom_levels'] or 0) <= 0:
            return False, 'off for tier'
        if getattr(tier, 'bloom', False):
            return False, 'skipped: cp tonemap bloom on'
        return True, 'on'

    def _run(self, frame):
        T = frame.targets
        ok, self.status = self.active(frame.tier)
        T['atmos_bloom'] = self.status
        if not ok or 'hdr' not in T:
            return
        n = min(MAX_LEVELS, int(veg_tier(frame.tier)['atmos_bloom_levels']))
        ctx = self.ctx
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.BLEND)
        d = self.res.program('fullscreen.vert', 'atmos_bloom_down.frag', None)
        src = T['hdr']
        for i in range(n):
            self.fbos[i].use()
            bind_tex(d, 'u_src', src, 0)
            set_all(d, {'u_threshold': THRESHOLD if i == 0 else 0.0, 'u_knee': KNEE})
            self.res.fullscreen(d)
            src = self.levels[i]
        u = self.res.program('fullscreen.vert', 'atmos_bloom_up.frag', None)
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE
        for i in range(n - 1, 0, -1):
            self.fbos[i - 1].use()
            bind_tex(u, 'u_src', self.levels[i], 0)
            set_all(u, {'u_radius': 1.0})
            self.res.fullscreen(u)
        ctx.disable(moderngl.BLEND)
        c = self.res.program('fullscreen.vert', 'atmos_bloom_comp.frag', None)
        self.fbo.use()
        bind_tex(c, 'u_hdr', T['hdr'], 0)
        bind_tex(c, 'u_bloom', self.levels[0], 1)
        set_all(c, {'u_strength': bloom_strength(frame.sky)})
        self.res.fullscreen(c)
        T['hdr'] = self.out

    def _release(self):
        for o in [*self.fbos, *self.levels, self.fbo, self.out]:
            if o is not None:
                o.release()
        self.levels, self.fbos = [], []
        self.out = self.fbo = None


PASSES = [AtmosBloomPass]
