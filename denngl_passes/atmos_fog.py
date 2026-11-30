"""Atmosphere plug-in pass (QB, qb-rend-veg): height fog, aerial perspective, sun shafts.

Slot 'post_hdr' (CP's plugins.py): after TAA, before TonemapPass, on linear
targets['hdr']; writes its own RGBA16F target and replaces targets['hdr'].
How it combines with CP's fog (no double counting) is in shaders/atmos_fog.frag.glsl:
height fog = only the extra ground-hugging density; aerial = per-channel extinction minus
CP's grey density; both in-scatter toward CP's horizon colour (frame.fog_color).
Shafts: quarter-res screen-space radial march (High/Ultra), not froxels.
Budget (design, High 720p RTX 5060): fog 0.15 ms + shafts 0.15 ms.  GPU timing pending.
"""
from __future__ import annotations

import math

import numpy as np

from ._mgl import moderngl
from .base import Pass, set_all, bind_tex
from .veg_lib.common import veg_tier, BUDGET_MS_HIGH, FT

# Florida haze, inches.  Height fog: ~10% extra at 300 ft along the ground, thins out by
# ~60 ft up.  Aerial: blue channel loses ~22% over 1000 ft past 60 ft from the camera.
HFOG_A = 3.0e-5
HFOG_B = 1.0 / (22 * FT)
AERIAL_K = 2.1e-5
AERIAL_RGB = (0.42, 0.68, 1.0)
AERIAL_START = 60 * FT
SKY_DIST = 3000 * FT
SUN_LOBE = 0.6
SHAFT_STRENGTH = 0.22
PROGRAMS = {
    'atmos_fog': ('fullscreen.vert', 'atmos_fog.frag'),
    'atmos_shafts': ('fullscreen.vert', 'atmos_shafts.frag'),
}


def haze_scale(sky: dict) -> float:
    """Haze multiplier from CP's sky preset turbidity (2.2 clear .. 6 overcast)."""
    t = float((sky or {}).get('turbidity', 2.6))
    return float(np.clip(t / 2.6, 0.6, 2.5))


def sun_screen(view_proj, cam_pos, sun_dir):
    """Sun position in [0,1] uv and visibility (0 when behind the camera / under the horizon)."""
    d = np.asarray(sun_dir, 'f8')
    d /= max(np.linalg.norm(d), 1e-9)
    p = np.append(np.asarray(cam_pos, 'f8') + d * 1.0e6, 1.0)
    c = np.asarray(view_proj, 'f8') @ p
    if c[3] <= 1e-6 or d[1] < 0.0:
        return (0.5, 0.5), 0.0
    ndc = c[:2] / c[3]
    uv = ndc * 0.5 + 0.5
    off = max(0.0, float(np.max(np.abs(ndc))) - 1.0)
    vis = math.exp(-off * 2.5) * min(1.0, d[1] * 8.0 + 0.2)
    return (float(uv[0]), float(uv[1])), float(vis)


class AtmosFogPass(Pass):
    name = 'atmos_fog'
    slot = 'post_hdr'
    order = 10
    budget_ms = BUDGET_MS_HIGH['atmos_fog'] + BUDGET_MS_HIGH['atmos_shafts']

    def __init__(self):
        super().__init__()
        self.out = self.fbo = self.shafts = self.f_shafts = None
        self.last = {}

    def resize(self, w, h):
        super().resize(w, h)
        self._release()
        ctx = self.ctx
        self.out = ctx.texture((w, h), 4, dtype='f2')
        self.out.repeat_x = self.out.repeat_y = False
        self.fbo = ctx.framebuffer([self.out])
        self.shafts = ctx.texture((max(1, w // 4), max(1, h // 4)), 1, dtype='f2')
        self.shafts.repeat_x = self.shafts.repeat_y = False
        self.f_shafts = ctx.framebuffer([self.shafts])

    def uniforms(self, frame, vt):
        hz = haze_scale(frame.sky)
        gy = float(frame.targets.get('veg_ground_y', 0.0))
        site = getattr(frame.targets.get('veg_pass'), '_site_cache', {}).get('site') if frame.targets.get('veg_pass') else None
        if site is not None:
            gy = float(site.ground_z)
        inv = np.linalg.inv(np.asarray(frame.view_proj, 'f8')).astype('f4')
        return {
            'u_inv_view_proj': inv, 'u_cam_pos': tuple(float(x) for x in frame.cam_pos),
            'u_sun_dir': tuple(float(x) for x in frame.sun_dir), 'u_sun_color': tuple(float(x) for x in frame.sun_color),
            'u_fog_color': tuple(float(x) for x in frame.fog_color), 'u_cp_fog': float(frame.fog_density),
            'u_hfog': (HFOG_A * hz if vt['atmos_height_fog'] else 0.0, HFOG_B, gy, SKY_DIST),
            'u_aerial': (AERIAL_K * hz, AERIAL_START, 0.0, 1.0 if vt['atmos_aerial'] else 0.0),
            'u_aerial_rgb': AERIAL_RGB, 'u_sun_lobe': SUN_LOBE,
        }

    def _run(self, frame):
        vt = veg_tier(frame.tier)
        T = frame.targets
        if not (vt['atmos_height_fog'] or vt['atmos_aerial']) or 'hdr' not in T or 'depth' not in T:
            return
        ctx = self.ctx
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.disable(moderngl.BLEND)
        hdr, depth = T['hdr'], T['depth']
        shaft = 0.0
        if vt['atmos_shafts']:
            uv, vis = sun_screen(frame.view_proj, frame.cam_pos, frame.sun_dir)
            if vis > 0.01:
                p = self.res.program('fullscreen.vert', 'atmos_shafts.frag',
                                     {'SHAFT_SAMPLES': int(vt['atmos_shaft_samples'] or 24)})
                self.f_shafts.use()
                bind_tex(p, 'u_depth', depth, 0)
                set_all(p, {'u_sun_uv': uv, 'u_sun_vis': vis, 'u_aspect': frame.width / max(frame.height, 1)})
                self.res.fullscreen(p)
                shaft = SHAFT_STRENGTH * haze_scale(frame.sky)
        p = self.res.program('fullscreen.vert', 'atmos_fog.frag', None)
        self.fbo.use()
        bind_tex(p, 'u_hdr', hdr, 0)
        bind_tex(p, 'u_depth', depth, 1)
        bind_tex(p, 'u_shafts', self.shafts, 2)
        u = self.uniforms(frame, vt)
        u['u_shaft_strength'] = shaft
        set_all(p, u)
        self.res.fullscreen(p)
        T['hdr'] = self.out
        self.last = {'shafts': shaft > 0, 'hfog_a': u['u_hfog'][0], 'aerial': bool(vt['atmos_aerial'])}
        T['atmos_fog'] = self.last

    def _release(self):
        for o in (self.fbo, self.out, self.f_shafts, self.shafts):
            if o is not None:
                o.release()
        self.out = self.fbo = self.shafts = self.f_shafts = None


PASSES = [AtmosFogPass]
