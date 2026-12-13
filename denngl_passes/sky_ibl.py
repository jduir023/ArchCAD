"""HDR sky + image based lighting (CP).  Plan section 4 row 5.

SkyIBLPass bakes, only when the sky key changes (hour, sky preset, HDRI, tier):
- env: Z-up equirect RGBA16F (analytic Preetham sky tied to the sun, or a CC0 HDRI), mipmapped
- irradiance: cosine-convolved small equirect, plus 9-term SH (Low tier uses SH only)
- prefilter: GGX split-sum rows (roughness 0..1) in one atlas texture
- brdf_lut: DFG LUT (once)
moderngl has no cube-face attachments or cube mip writes, hence equirect maps.
SkyBackgroundPass draws the sky where depth == 1.

Sun direction comes from Frame.sun_dir (scene3d.sun_params, Quick frame); colour from its elevation.
Disk cache (ibl_cache.py, written on a background thread): bakes are stored as .npz under the
%LOCALAPPDATA%/DennTech/DennCad/ibl/<version-hash> (in our runs only when isolation is proven,
never the owner's), keyed by the bake inputs; loaded instead of re-baking, re-baked when
missing or corrupt.
"""
from __future__ import annotations

import math
import os

import numpy as np

from .base import Pass, set_all, bind_tex
from .frame_view import set_uniform, has_uniform

LEVELS = 6
SKY_INTENSITY = 0.55    # analytic sky radiance scale vs the sun (sun ~5x sky irradiance)


def sun_from_hour(hour: float, azimuth_deg: float = 135.0, latitude_deg: float = 38.0):
    """Dev-only solar model -> (dir toward sun in the Quick Y-up frame, linear colour).
    The app path takes Frame.sun_dir (scene3d.sun_params) instead."""
    h = (float(hour) - 12.0) * 15.0
    dec = 0.0
    lat = math.radians(latitude_deg)
    elev = math.asin(math.sin(lat) * math.sin(dec) + math.cos(lat) * math.cos(dec) * math.cos(math.radians(h)))
    az = math.radians(azimuth_deg + h)
    d = np.array([math.cos(elev) * math.cos(az), math.cos(elev) * math.sin(az), math.sin(elev)], 'f4')
    d = d / np.linalg.norm(d)
    import quick_frame as _qf
    w = np.array(_qf.to_quick(d), 'f4')          # plan -> world frame
    return w, sun_color(w[1])


def sun_color(z):
    """z = sun elevation sine (world up component).  Air-mass attenuated sun colour (linear), relative units tuned against the Preetham sky."""
    z = max(float(z), 0.0)
    am = 1.0 / max(z + 0.15 * (93.885 - math.degrees(math.acos(min(z, 1.0)))) ** -1.253, 1e-3)
    tau = np.array([0.08, 0.16, 0.32]) * 1.1
    c = np.exp(-tau * min(am, 40.0)) * 3.2 * min(1.0, z * 6.0)
    return c.astype('f4')


def sh9_project(rgb: np.ndarray):
    """Equirect (H, W, 3) radiance (rows = plan-space elevation, see common.glsl) -> 9 RGB SH coefficients (irradiance basis order of ibl.glsl)."""
    h, w, _ = rgb.shape
    v = (np.arange(h) + 0.5) / h
    u = (np.arange(w) + 0.5) / w
    theta = (1.0 - v) * math.pi            # row 0 = v ~ 0 = bottom (GL)
    phi = (u - 0.5) * 2 * math.pi
    th, ph = np.meshgrid(theta, phi, indexing='ij')
    x, y, z = np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)
    dw = (2 * math.pi / w) * (math.pi / h) * np.sin(th)
    basis = [0.282095 * np.ones_like(x), 0.488603 * y, 0.488603 * z, 0.488603 * x,
             1.092548 * x * y, 1.092548 * y * z, 0.315392 * (3 * z * z - 1), 1.092548 * x * z,
             0.546274 * (x * x - y * y)]
    return np.array([(rgb * (b * dw)[..., None]).sum((0, 1)) for b in basis], 'f4')


# task 6.5 haze balance: Florida haze is a pale, near-neutral humidity veil, not the horizon's
# (pre-7.1 pink / lavender) tint - keep the horizon's brightness, pull 40% of its hue toward a
# faintly blue white
HAZE_NEUTRAL = (0.97, 1.0, 1.05)
HAZE_DESAT = 0.2     # task 7.1: the sky horizon is no longer lavender, so less correction

# task 7.1 warm horizon (sky_model.glsl): low paths are mostly aerosol in-scatter of sunlight, so
# the sky near the horizon takes the sun's air-mass tint, keeping its luminance.  Blend weight
#   w = STRENGTH * exp(-max(dir_z, 0) / FALLOFF) * (BASE + TOWARD * toward_sun)
# toward_sun = max(cos(azimuth to the sun), 0); dir_z = sin(elevation).  The GLSL is fed from these
# (tiers.shader_defines -> WARM_HORIZON_* #defines) so QB's haze can import the same numbers.
WARM_HORIZON_STRENGTH = 0.4    # blend toward the sun tint right at the horizon
WARM_HORIZON_BASE = 0.7        # share of it all around the horizon ...
WARM_HORIZON_TOWARD = 0.3      # ... plus this share toward the sun's azimuth
WARM_HORIZON_FALLOFF = 0.1     # e-folding in dir_z (~6 deg up the weight is down to 1/e)


def warm_horizon_defines():
    """The WARM_HORIZON_* constants as GLSL float literals (finite, falloff > 0)."""
    def lit(v, lo):
        v = float(v)
        return repr(max(v, lo) if math.isfinite(v) else lo)
    return {'WARM_HORIZON_STRENGTH': lit(WARM_HORIZON_STRENGTH, 0.0),
            'WARM_HORIZON_BASE': lit(WARM_HORIZON_BASE, 0.0),
            'WARM_HORIZON_TOWARD': lit(WARM_HORIZON_TOWARD, 0.0),
            'WARM_HORIZON_FALLOFF': lit(WARM_HORIZON_FALLOFF, 1e-4)}


def warm_horizon_weight(dir_z, toward):
    """numpy twin of the GLSL weight (dir_z = sin(elevation), toward = cos(azimuth to sun))."""
    z = np.maximum(np.asarray(dir_z, dtype=np.float64), 0.0)
    t = np.maximum(np.asarray(toward, dtype=np.float64), 0.0)
    return WARM_HORIZON_STRENGTH * np.exp(-z / max(WARM_HORIZON_FALLOFF, 1e-4)) * (
        WARM_HORIZON_BASE + WARM_HORIZON_TOWARD * t)


def sky_zenith(sky):
    """u_sky_zenith (r, g, b, strength) from the sky preset's 'zenith' (r5 dusk); (1, 1, 1, 0) = off.
    Bad values -> off, so nothing non-finite reaches the sky shader."""
    z = (sky or {}).get('zenith')
    try:
        v = tuple(float(x) for x in z)
    except (TypeError, ValueError):
        return (1.0, 1.0, 1.0, 0.0)
    if len(v) != 4 or not all(math.isfinite(x) for x in v):
        return (1.0, 1.0, 1.0, 0.0)
    return tuple(round(min(max(x, 0.0), 1.0), 4) for x in v)


def sky_grey(sky):
    """u_sky_grey (r, g, b, strength) from the sky's 'grey' grade (r6 wet overcast; look.wet_sky_grade);
    (1, 1, 1, 0) = off.  Bad values -> off; tint clamped to 0..2, strength to 0..1."""
    z = (sky or {}).get('grey')
    try:
        v = tuple(float(x) for x in z)
    except (TypeError, ValueError):
        return (1.0, 1.0, 1.0, 0.0)
    if len(v) != 4 or not all(math.isfinite(x) for x in v):
        return (1.0, 1.0, 1.0, 0.0)
    return tuple(round(min(max(x, 0.0), 2.0), 4) for x in v[:3]) + (round(min(max(v[3], 0.0), 1.0), 4),)


def sky_bg_uniform(sky):
    """r8: sky.frag u_sky_bg (gain, lo, hi, on) from the frame sky's 'bg' (look.sky_bg, set by frame_view at
    dusk); (1, 0, 1, 0) = off.  Bad values -> off; gain clamped 0..1."""
    z = (sky or {}).get('bg')
    try:
        v = tuple(float(x) for x in z)
    except (TypeError, ValueError):
        return (1.0, 0.0, 1.0, 0.0)
    if len(v) != 4 or not all(math.isfinite(x) for x in v):
        return (1.0, 0.0, 1.0, 0.0)
    return (min(max(v[0], 0.0), 1.0), min(max(v[1], -1.0), 1.0), min(max(v[2], -1.0), 1.0), 1.0 if v[3] > 0.5 else 0.0)


def horizon_uniform(sky):
    """r10: sky.frag u_horizon (strength, haze per mile, height scale, seed) from the frame sky's 'horizon'
    (look.horizon_ring, set by frame_view); (0, 0, 1, 0) = off.  Bad values -> off; clamped like the shader."""
    z = (sky or {}).get('horizon')
    try:
        v = tuple(float(x) for x in z)
    except (TypeError, ValueError):
        return (0.0, 0.0, 1.0, 0.0)
    if len(v) != 4 or not all(math.isfinite(x) for x in v):
        return (0.0, 0.0, 1.0, 0.0)
    return (min(max(v[0], 0.0), 1.0), min(max(v[1], 0.0), 4.0), min(max(v[2], 0.0), 4.0), min(max(v[3], 0.0), 1000.0))


def haze_color(horizon):
    h = np.asarray(horizon, dtype=np.float64) * 0.9
    y = float(h @ np.array([0.2126, 0.7152, 0.0722]))
    n = y * np.asarray(HAZE_NEUTRAL) / (np.asarray(HAZE_NEUTRAL) @ np.array([0.2126, 0.7152, 0.0722]))
    return tuple(float(x) for x in h * (1.0 - HAZE_DESAT) + n * HAZE_DESAT)


class SkyIBLPass(Pass):
    name = 'sky_ibl'
    budget_ms = 0.1   # steady state (bake only on change)

    def __init__(self):
        super().__init__()
        self._key = None
        self.env = self.irr = self.pref = self.lut = None
        self._hdri_tex = {}
        self.sh = np.zeros((9, 3), 'f4')
        self.dummy_cube = None
        self.bakes = 0
        self.cache_hits = 0
        self.cache_writes = 0

    def setup(self, gpu):
        super().setup(gpu)
        ctx = self.ctx
        import moderngl
        self.lut = ctx.texture((128, 128), 2, dtype='f2')
        self.lut.repeat_x = self.lut.repeat_y = False
        fbo = ctx.framebuffer([self.lut])
        fbo.use()
        fbo.viewport = (0, 0, 128, 128)
        from . import tiers
        self.res.fullscreen(self.prog('brdf_lut', tiers.TIERS['low']))
        fbo.release()
        self.dummy_cube = ctx.texture_cube((1, 1), 4, b'\x00' * 4 * 6)

    def _hdri(self, path):
        t = self._hdri_tex.get(path)
        if t is None:
            from .hdr_io import read_hdr
            img = read_hdr(path)[::-1]
            t = self.ctx.texture((img.shape[1], img.shape[0]), 3, np.ascontiguousarray(img, 'f4').tobytes(), dtype='f4')
            import moderngl
            t.filter = (moderngl.LINEAR, moderngl.LINEAR)
            t.repeat_y = False
            self._hdri_tex[path] = t
        return t

    def sky_uniforms(self, prog, frame):
        sky = frame.sky or {}
        mode = 1 if sky.get('hdri') and frame.tier.hdri else 0
        set_all(prog, {
            'u_sky_mode': mode, 'u_hdri_rot': float(sky.get('rotation', 0.0)),
            'u_hdri_intensity': float(sky.get('hdri_intensity', 1.0)),
            'u_turbidity': float(sky.get('turbidity', 2.6)), 'u_sky_intensity': float(sky.get('intensity', SKY_INTENSITY)),
            'u_sun_dir': tuple(float(x) for x in frame.sun_dir), 'u_sun_color': tuple(float(x) for x in frame.sun_color),
            'u_sky_zenith': sky_zenith(sky), 'u_sky_grey': sky_grey(sky),
        })
        if has_uniform(prog, 'u_sky_bg'):     # r8: dusk background darker above the horizon glow (sky.frag only)
            set_all(prog, {'u_sky_bg': sky_bg_uniform(sky)})
        if has_uniform(prog, 'u_horizon'):    # r10: distant tree lines / ridge (sky.frag only, not the IBL bake)
            set_all(prog, {'u_horizon': horizon_uniform(sky)})
        if has_uniform(prog, 'u_hdri'):
            tex = self._hdri(sky['hdri']) if mode else self.res.white_tex()
            bind_tex(prog, 'u_hdri', tex, 7)

    def _run(self, frame):
        t = frame.tier
        sky = frame.sky or {}
        key = (t.env_size, t.prefilter_size, t.irradiance_size, t.prefilter_samples, t.ibl, t.hdri,
               sky.get('hdri') if t.hdri else None, round(float(sky.get('rotation', 0.0)), 3),
               round(float(sky.get('turbidity', 2.6)), 2), round(float(sky.get('intensity', SKY_INTENSITY)), 3),
               tuple(round(float(x), 3) for x in frame.sun_dir),
               round(float(sky.get('hdri_intensity', 1.0)), 3), sky_zenith(sky), sky_grey(sky))
        if key != self._key:
            self._bake(frame, key)
            self._key = key
        frame.targets['ibl'] = {'irradiance': self.irr, 'prefilter': self.pref, 'brdf_lut': self.lut,
                                'levels': LEVELS, 'intensity': float(sky.get('ibl_intensity', 1.0)),
                                'use_sh': t.ibl == 'sh', 'sh': self.sh, 'env': self.env,
                                'dummy_cube': self.dummy_cube}
        frame.targets['sky_pass'] = self
        if sky.get('auto_fog', True) and getattr(self, 'horizon', None) is not None:
            frame.fog_color = haze_color(self.horizon)

    def _bake(self, frame, key=None):
        import time
        from . import ibl_cache
        t0 = time.perf_counter()
        ck = ibl_cache.cache_key(key) if key is not None else None
        data = ibl_cache.load(ck) if ck else None
        if data is not None:
            try:
                self._from_arrays(data)
                self.cache_hits += 1
                self.last_load_ms = (time.perf_counter() - t0) * 1000.0
                return
            except Exception:
                pass
        self._bake_gpu(frame)
        self.ctx.finish()
        self.last_bake_ms = (time.perf_counter() - t0) * 1000.0
        if ck and ibl_cache.cache_dir():
            if ibl_cache.save_async(ck, self._to_arrays()):
                self.cache_writes += 1

    def _to_arrays(self):
        es = self.env.size
        return {'env': np.frombuffer(self.env.read(), 'f2').reshape(es[1], es[0], 4),
                'irr': np.frombuffer(self.irr.read(), 'f2').reshape(self.irr.size[1], self.irr.size[0], 4),
                'pref': np.frombuffer(self.pref.read(), 'f2').reshape(self.pref.size[1], self.pref.size[0], 4),
                'sh': np.asarray(self.sh, 'f4'), 'horizon': np.asarray(self.horizon, 'f4')}

    def _from_arrays(self, d):
        import moderngl
        ctx = self.ctx
        for tex in (self.env, self.irr, self.pref):
            if tex is not None:
                tex.release()
        self.env = self.irr = self.pref = None
        env, irr, pref = (np.ascontiguousarray(d[k], 'f2') for k in ('env', 'irr', 'pref'))
        self.env = ctx.texture((env.shape[1], env.shape[0]), 4, env.tobytes(), dtype='f2')
        self.env.build_mipmaps()
        self.env.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.env.repeat_y = False
        self.irr = ctx.texture((irr.shape[1], irr.shape[0]), 4, irr.tobytes(), dtype='f2')
        self.irr.repeat_y = False
        self.pref = ctx.texture((pref.shape[1], pref.shape[0]), 4, pref.tobytes(), dtype='f2')
        self.pref.repeat_y = False
        self.sh = np.asarray(d['sh'], 'f4').reshape(9, 3)
        self.horizon = np.asarray(d['horizon'], 'f4').reshape(3)

    def _bake_gpu(self, frame):
        import moderngl
        ctx, t = self.ctx, frame.tier
        for tex in (self.env, self.irr, self.pref):
            if tex is not None:
                tex.release()
        es = t.env_size
        self.env = ctx.texture((es, es // 2), 4, dtype='f2')
        fbo = ctx.framebuffer([self.env])
        fbo.use()
        fbo.viewport = (0, 0, es, es // 2)
        p = self.prog('ibl_env', frame)
        self.sky_uniforms(p, frame)
        self.res.fullscreen(p)
        fbo.release()
        self.env.build_mipmaps()
        self.env.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        self.env.repeat_y = False
        # SH from a small mip (CPU)
        lvl = max(0, int(math.log2(es)) - 6)
        small = np.frombuffer(self.env.read(level=lvl), 'f2').astype('f4')
        sw = max(1, es >> lvl)
        small = small.reshape(-1, sw, 4)[..., :3]
        self.sh = sh9_project(small)
        hrow = small.shape[0] // 2
        self.horizon = small[max(0, hrow - 1):hrow + 2].reshape(-1, 3).mean(0)
        # irradiance map
        isz = t.irradiance_size
        self.irr = ctx.texture((isz * 2, isz), 4, dtype='f2')
        self.irr.repeat_y = False
        fbo = ctx.framebuffer([self.irr])
        fbo.use()
        fbo.viewport = (0, 0, isz * 2, isz)
        p = self.prog('ibl_irradiance', frame)
        bind_tex(p, 'u_env', self.env, 0)
        set_uniform(p, 'u_env_lod', float(max(0, int(math.log2(es)) - 5)))
        self.res.fullscreen(p)
        fbo.release()
        # prefilter atlas
        ps = t.prefilter_size
        rh = ps // 2
        self.pref = ctx.texture((ps, rh * LEVELS), 4, dtype='f2')
        self.pref.repeat_y = False
        fbo = ctx.framebuffer([self.pref])
        fbo.use()
        p = self.prog('ibl_prefilter', frame)
        bind_tex(p, 'u_env', self.env, 0)
        for i in range(LEVELS):
            fbo.viewport = (0, rh * i, ps, rh)
            set_all(p, {'u_roughness': i / (LEVELS - 1), 'u_env_width': float(es),
                        'u_samples': int(t.prefilter_samples)})
            self.res.fullscreen(p)
        fbo.release()
        self.bakes += 1

    def _release(self):
        for tex in [self.env, self.irr, self.pref, self.lut, self.dummy_cube, *self._hdri_tex.values()]:
            if tex is not None:
                tex.release()


class SkyBackgroundPass(Pass):
    name = 'sky'
    budget_ms = 0.3

    def _run(self, frame):
        import moderngl
        fbo = frame.targets['sky_fbo']
        fbo.use()
        ctx = self.ctx
        ctx.enable(moderngl.DEPTH_TEST)
        ctx.depth_func = '<='
        fbo.depth_mask = False
        p = self.prog('sky', frame)
        frame.targets['sky_pass'].sky_uniforms(p, frame)
        inv = getattr(frame, 'inv_jittered_view_proj', None)
        if inv is None:
            inv = np.linalg.inv(frame.jittered_proj.astype('f8') @ frame.view.astype('f8')).astype('f4')
        set_all(p, {'u_inv_view_proj': inv, 'u_cam_pos': tuple(float(x) for x in frame.cam_pos),
                    'u_fog_density': float(frame.fog_density), 'u_fog_color': tuple(frame.fog_color)})
        self.res.fullscreen(p)
        fbo.depth_mask = True
        ctx.disable(moderngl.DEPTH_TEST)
