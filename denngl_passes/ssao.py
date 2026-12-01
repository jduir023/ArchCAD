"""Screen-space ambient occlusion (CP).  Plan section 4 row 4.

Tier.ao_mode picks the estimator (same inputs, outputs and blur):
- 'ssao': normal-oriented hemisphere SSAO (8/12/16/32 samples by tier)
- 'gtao': horizon-based GTAO (gtao.frag, Tier.gtao_dirs x gtao_steps; High/Ultra default),
  slice rotation advanced per frame when TAA is on so TAA integrates more directions.
Half or full resolution by tier, 4x4 depth-aware blur back to full res.  <= 2 ms at 1080p.

SSGI (Tier.ssgi, High/Ultra; task 6.2): half-res one-bounce diffuse GI from the same depth /
normals plus the previous frame's HDR (OpaquePBRPass leaves it on resources().cp_prev_hdr),
normal- and depth-aware blur to full res -> frame.targets['ssgi'] (RGBA16F: E/PI estimate, hit
fraction).  pbr.frag adds albedo x gi x SSGI_GAIN.  Off (targets['ssgi'] None) when AO is off,
on the first frame, or on Low/Medium.
"""
from __future__ import annotations

from ._mgl import moderngl
import numpy as np

from .base import Pass, set_all, bind_tex, ssao_kernel
from .frame_view import site_scale

RADIUS_IN = 16.0
GTAO_RADIUS_IN = 30.0
SSGI_RADIUS_IN = 192.0       # 16 ft (task 7.3, was 12): wall rays reach more of the sunlit lawn
SSGI_THICKNESS_IN = 60.0      # + 10% of the view depth (ssgi.frag)
SSGI_MAX_LUM = 6.0
# task 8.2 height-map AO (ssao_blur.frag, from ShadowCSMPass targets['overhead']): eave = sky
# blocked by a roof close above a point just outside a wall (or above an up-facing floor);
# contact = up-facing ground next to a structure, and the bottom of a wall at the ground
OVER_EAVE = 0.45
OVER_CONTACT = 0.5


def site_radii(site):
    """(GTAO radius, SSAO radius, SSGI radius) in inches for the drawn site (task 8.3): the
    reference house keeps the tuned values; a shed gets tighter contact shading and a shorter
    bounce, a two-story / 80 x 60 ft building a longer one (bounded)."""
    s = site_scale(site)
    k = min(max(s ** 0.5, 0.8), 1.25)
    return (GTAO_RADIUS_IN * k, RADIUS_IN * k, min(max(SSGI_RADIUS_IN * s, 128.0), 288.0))


SSGI_GAIN = 2.5             # > 1: multi-bounce stand-in (was 2.0); pbr.frag soft-caps it at SSGI_CAP x ambient


class SSAOPass(Pass):
    name = 'ssao'
    budget_ms = 2.0

    def __init__(self):
        super().__init__()
        self.half = self.full = None
        self.fh = self.ff = None
        self._k = {}
        self._half_res = None
        self.gi_half = self.gi_full = self.fgh = self.fgf = None
        self._gi_size = None

    def resize(self, w, h):
        super().resize(w, h)
        self._half_res = None
        self._gi_size = None

    def _alloc_gi(self):
        w, h = self.size
        if self._gi_size == (w, h):
            return
        self._release_gi()
        self.gi_half = self.ctx.texture((max(1, w // 2), max(1, h // 2)), 4, dtype='f2')
        self.gi_full = self.ctx.texture((w, h), 4, dtype='f2')
        for t in (self.gi_half, self.gi_full):
            t.repeat_x = t.repeat_y = False
        self.fgh = self.ctx.framebuffer([self.gi_half])
        self.fgf = self.ctx.framebuffer([self.gi_full])
        self._gi_size = (w, h)

    def _release_gi(self):
        for o in (self.fgh, self.fgf, self.gi_half, self.gi_full):
            if o is not None:
                o.release()
        self.gi_half = self.gi_full = self.fgh = self.fgf = None
        self._gi_size = None

    def _ssgi(self, frame, proj, inv):
        """Half-res SSGI + blur -> targets['ssgi'] (None when off / no previous frame)."""
        t = frame.tier
        T = frame.targets
        prev = getattr(self.res, 'cp_prev_hdr', None)
        T['ssgi'] = None
        if not getattr(t, 'ssgi', False) or prev is None:
            return
        try:
            if prev.size[0] < 1:
                return
        except Exception:
            return
        self._alloc_gi()
        view = np.asarray(frame.view, 'f8')
        pvp = np.asarray(frame.prev_view_proj if frame.prev_view_proj is not None else frame.view_proj, 'f8')
        inv_view = getattr(frame, 'inv_view', None)
        if inv_view is None:
            inv_view = np.linalg.inv(view).astype('f4')
        cur_to_prev = (pvp @ np.asarray(inv_view, 'f8')).astype('f4')
        self.fgh.use()
        p = self.prog('ssgi', frame)
        bind_tex(p, 'u_depth', T['depth'], 0)
        bind_tex(p, 'u_normal', T['vnormal'], 1)
        bind_tex(p, 'u_prev_hdr', prev, 2)
        set_all(p, {'u_proj': proj, 'u_inv_proj': inv, 'u_cur_to_prev': cur_to_prev, 'u_radius': site_radii(frame.targets.get('site'))[2],
                    'u_thickness': SSGI_THICKNESS_IN, 'u_max_lum': SSGI_MAX_LUM,
                    'u_frame': float(frame.frame_index % 8) if t.taa else 0.0})
        self.res.fullscreen(p)
        b = self.prog('ssgi_blur', frame)
        self.fgf.use()
        bind_tex(b, 'u_gi', self.gi_half, 0)
        bind_tex(b, 'u_depth', T['depth'], 1)
        bind_tex(b, 'u_normal', T['vnormal'], 2)
        set_all(b, {'u_inv_proj': inv})
        self.res.fullscreen(b)
        T['ssgi'] = self.gi_full
        T['ssgi_gain'] = SSGI_GAIN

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
            frame.targets['ssgi'] = None
            return
        self._alloc(t.ssao_half_res)
        n = t.ssao_samples
        if n not in self._k:
            self._k[n] = ssao_kernel(n)
        proj = frame.jittered_proj
        inv = getattr(frame, 'inv_jittered_proj', None)
        if inv is None:
            inv = np.linalg.inv(np.asarray(proj, 'f8')).astype('f4')
        self.fh.use()
        if t.ao_mode == 'gtao':
            p = self.prog('gtao', frame)
            bind_tex(p, 'u_depth', frame.targets['depth'], 0)
            bind_tex(p, 'u_normal', frame.targets['vnormal'], 1)
            set_all(p, {'u_proj': proj, 'u_inv_proj': inv, 'u_radius': site_radii(frame.targets.get('site'))[0], 'u_power': 1.25,
                        'u_frame': float(frame.frame_index % 8) if t.taa else 0.0})
        else:
            p = self.prog('ssao', frame)
            bind_tex(p, 'u_depth', frame.targets['depth'], 0)
            bind_tex(p, 'u_normal', frame.targets['vnormal'], 1)
            set_all(p, {'u_proj': proj, 'u_inv_proj': inv, 'u_kernel': self._k[n], 'u_radius': site_radii(frame.targets.get('site'))[1],
                        'u_bias': 0.15, 'u_power': 1.6})
        self.res.fullscreen(p)
        frame.targets['ao_mode'] = t.ao_mode
        b = self.prog('ssao_blur', frame)
        self.ff.use()
        bind_tex(b, 'u_ao', self.half, 0)
        bind_tex(b, 'u_depth', frame.targets['depth'], 1)
        set_all(b, {'u_inv_proj': inv})
        ov = frame.targets.get('overhead')
        if ov is not None:
            bind_tex(b, 'u_normal', frame.targets['vnormal'], 2)
            bind_tex(b, 'u_over', ov['depth'], 3)
            set_all(b, {'u_over_on': 1.0, 'u_over_rect': tuple(float(x) for x in ov['rect']),
                        'u_over_y': tuple(float(x) for x in ov['y']), 'u_over_k': (OVER_EAVE, OVER_CONTACT),
                        'u_inv_view': getattr(frame, 'inv_view', None) if getattr(frame, 'inv_view', None) is not None else np.linalg.inv(frame.view.astype('f8')).astype('f4')})
        else:
            bind_tex(b, 'u_normal', frame.targets['vnormal'], 2)
            bind_tex(b, 'u_over', self.res.white_tex(), 3)
            set_all(b, {'u_over_on': 0.0})
        self.res.fullscreen(b)
        frame.targets['ao'] = self.full
        self._ssgi(frame, proj, inv)

    def _release(self):
        self._release_gi()
        for o in (self.fh, self.ff, self.half, self.full):
            if o is not None:
                o.release()
