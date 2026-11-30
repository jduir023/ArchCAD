"""Screen-space ambient occlusion (CP).  Plan section 4 row 4.

Tier.ao_mode picks the estimator (same inputs, outputs and blur):
- 'ssao': normal-oriented hemisphere SSAO (8/12/16/32 samples by tier)
- 'gtao': horizon-based GTAO (gtao.frag, Tier.gtao_dirs x gtao_steps; High/Ultra default),
  slice rotation advanced per frame when TAA is on so TAA integrates more directions.
Half or full resolution by tier, 4x4 depth-aware blur back to full res.  <= 2 ms at 1080p.
"""
from __future__ import annotations

from ._mgl import moderngl
import numpy as np

from .base import Pass, set_all, bind_tex, ssao_kernel

RADIUS_IN = 16.0
GTAO_RADIUS_IN = 30.0


class SSAOPass(Pass):
    name = 'ssao'
    budget_ms = 2.0

    def __init__(self):
        super().__init__()
        self.half = self.full = None
        self.fh = self.ff = None
        self._k = {}
        self._half_res = None

    def resize(self, w, h):
        super().resize(w, h)
        self._half_res = None

    def _alloc(self, half):
        if self._half_res == half:
            return
        for o in (self.fh, self.ff, self.half, self.full):
            if o is not None:
                o.release()
        w, h = self.size
        hw, hh = (max(1, w // 2), max(1, h // 2)) if half else (w, h)
        self.half = self.ctx.texture((hw, hh), 1, dtype='f1')
        self.full = self.ctx.texture((w, h), 1, dtype='f1')
        for t in (self.half, self.full):
            t.repeat_x = t.repeat_y = False
        self.fh = self.ctx.framebuffer([self.half])
        self.ff = self.ctx.framebuffer([self.full])
        self._half_res = half

    def _run(self, frame):
        t = frame.tier
        if not t.ssao:
            frame.targets['ao'] = None
            return
        self._alloc(t.ssao_half_res)
        n = t.ssao_samples
        if n not in self._k:
            self._k[n] = ssao_kernel(n)
        proj = frame.jittered_proj
        inv = np.linalg.inv(proj.astype('f8')).astype('f4')
        self.fh.use()
        if t.ao_mode == 'gtao':
            p = self.prog('gtao', frame)
            bind_tex(p, 'u_depth', frame.targets['depth'], 0)
            bind_tex(p, 'u_normal', frame.targets['vnormal'], 1)
            set_all(p, {'u_proj': proj, 'u_inv_proj': inv, 'u_radius': GTAO_RADIUS_IN, 'u_power': 1.25,
                        'u_frame': float(frame.frame_index % 8) if t.taa else 0.0})
        else:
            p = self.prog('ssao', frame)
            bind_tex(p, 'u_depth', frame.targets['depth'], 0)
            bind_tex(p, 'u_normal', frame.targets['vnormal'], 1)
            set_all(p, {'u_proj': proj, 'u_inv_proj': inv, 'u_kernel': self._k[n], 'u_radius': RADIUS_IN,
                        'u_bias': 0.15, 'u_power': 1.6})
        self.res.fullscreen(p)
        frame.targets['ao_mode'] = t.ao_mode
        b = self.prog('ssao_blur', frame)
        self.ff.use()
        bind_tex(b, 'u_ao', self.half, 0)
        bind_tex(b, 'u_depth', frame.targets['depth'], 1)
        set_all(b, {'u_inv_proj': inv})
        self.res.fullscreen(b)
        frame.targets['ao'] = self.full

    def _release(self):
        for o in (self.fh, self.ff, self.half, self.full):
            if o is not None:
                o.release()
