"""Shared pass plumbing (CP).

`gpu` is the real viewer3d_denngl.GpuHandle (7d33917): .ctx, .scene (denngl_scene.GpuScene),
.tier, .settings, .view.  Shared GL helpers (program cache, fullscreen VAO, white texture) live
in frame_view.Resources, hung on the handle and refcounted here; the per-widget AdaptState too.
Targets are sized from the Frame (device px), so a resize() in logical px is only a hint."""
from __future__ import annotations

import math

import numpy as np

from . import tiers
from .frame_view import set_uniform, resources, has_uniform

MESH_ATTRS = (('in_pos', 3), ('in_nrm', 3), ('in_uv', 2), ('in_tan', 3), ('in_bin', 3))


class Pass:
    name = 'pass'
    budget_ms = 1.0

    def __init__(self):
        self.gpu = None
        self.size = (0, 0)
        self.last_ms = 0.0

    def setup(self, gpu):
        self.gpu = gpu
        self.res = resources(gpu)
        self.res.refs += 1

    def resize(self, w, h):
        self.size = (int(w), int(h))

    def run(self, frame):
        """render_api.RenderPass.run: accepts a render_api.Frame or a FrameView."""
        fv = self.view(frame)
        if (fv.width, fv.height) != tuple(self.size) and fv.width > 0 and fv.height > 0:
            self.resize(fv.width, fv.height)
        self._run(fv)

    def _run(self, fv):
        raise NotImplementedError

    def view(self, frame):
        from .frame_view import FrameView, AdaptState, adapt
        if isinstance(frame, FrameView):
            return frame
        tg = frame.targets if frame.targets is not None else {}
        fv = tg.get('_cp_view')
        if fv is not None:
            return fv
        st = getattr(self.gpu, '_cp_state', None)
        if st is None:
            st = self.gpu._cp_state = AdaptState()
        if getattr(st, 'current', None) is not None:
            st.end_frame(st.current)
        fv = adapt(frame, st, self.gpu)
        st.current = fv
        tg['_cp_view'] = fv
        frame.targets = tg
        return fv

    def release(self):
        self._release()
        res = getattr(self, 'res', None)
        if res is not None:
            res.refs -= 1
            if res.refs <= 0:
                st = getattr(self.gpu, '_cp_state', None)
                if st is not None:
                    st.release()
                    self.gpu._cp_state = None
                res.release()
            self.res = None

    def _release(self):
        pass

    # helpers --------------------------------------------------------------
    @property
    def ctx(self):
        return self.gpu.ctx

    def prog(self, key, frame_or_tier, extra=None):
        from . import PROGRAMS
        t = frame_or_tier.tier if hasattr(frame_or_tier, 'tier') else frame_or_tier
        d = tiers.shader_defines(t)
        if extra:
            d.update(extra)
        vs, fs = PROGRAMS[key]
        return self.res.program(vs, fs, d)


def mesh_vao(ctx, prog, vbo, ibo, cache):
    """VAO for a STRIDE_F=14 mesh buffer; attributes the program dropped are skipped.

    The cache entry keeps (prog, vbo, ibo) and is checked by identity: after a scene rebuild a
    new buffer can land on a freed buffer's id(), and a stale VAO would draw the old mesh."""
    key = (id(prog), id(vbo), id(ibo))
    e = cache.get(key)
    v = None
    if e is not None:
        if e[0] is prog and e[1] is vbo and e[2] is ibo:
            v = e[3]
        else:
            try:
                e[3].release()
            except Exception:
                pass
    if v is None:
        fmt, names = [], []
        for n, c in MESH_ATTRS:
            if has_uniform(prog, n):
                fmt.append(f'{c}f')
                names.append(n)
            else:
                fmt.append(f'{c * 4}x')
        v = ctx.vertex_array(prog, [(vbo, ' '.join(fmt), *names)], index_buffer=ibo, index_element_size=4)
        cache[key] = (prog, vbo, ibo, v)
    return v


def release_vaos(cache):
    """Release every VAO in a mesh_vao cache (entries are (prog, vbo, ibo, vao))."""
    for e in list(cache.values()):
        try:
            (e[3] if isinstance(e, tuple) else e).release()
        except Exception:
            pass
    cache.clear()


def set_all(prog, values: dict):
    for k, v in values.items():
        set_uniform(prog, k, v)


def bind_tex(prog, name, tex, unit):
    if has_uniform(prog, name):
        tex.use(location=unit)
        prog[name].value = unit


def _refresh_camera_env(frame, u):
    """SkyIBLPass writes frame.fog_color = haze_color(horizon) after adapt(); sun / lod
    can also change.  Matrices stay cached; these cheap fields are read live."""
    u['u_fog_density'] = float(frame.fog_density)
    u['u_fog_color'] = tuple(float(x) for x in frame.fog_color)
    u['u_sun_dir'] = tuple(float(x) for x in frame.sun_dir)
    u['u_sun_color'] = tuple(float(x) for x in frame.sun_color)
    u['u_lod_bias'] = float(getattr(frame, 'lod_bias', 0.0))
    prev = frame.prev_view_proj if frame.prev_view_proj is not None else u.get('u_cur_view_proj')
    if prev is not None:
        u['u_prev_view_proj'] = prev
    return u


def camera_uniforms(frame):
    # Matrices are cached on FrameView by _cache_mats() (once per adapt).
    u = getattr(frame, '_camera_uniforms', None)
    if u is not None:
        return _refresh_camera_env(frame, u)
    getattr(frame, '_ensure_mats', lambda: None)()
    u = getattr(frame, '_camera_uniforms', None)
    if u is not None:
        return _refresh_camera_env(frame, u)
    vp = frame.view_proj
    prev = frame.prev_view_proj if frame.prev_view_proj is not None else vp
    jvp = getattr(frame, 'jittered_view_proj', None)
    if jvp is None:
        jvp = (frame.jittered_proj @ frame.view).astype('f4')
    return {
        'u_view': frame.view, 'u_view_proj': jvp, 'u_cur_view_proj': vp, 'u_prev_view_proj': prev,
        'u_cam_pos': tuple(float(x) for x in frame.cam_pos), 'u_screen': (float(frame.width), float(frame.height)),
        'u_fog_density': float(frame.fog_density), 'u_fog_color': tuple(frame.fog_color),
        'u_sun_dir': tuple(float(x) for x in frame.sun_dir), 'u_sun_color': tuple(float(x) for x in frame.sun_color),
        'u_lod_bias': float(getattr(frame, 'lod_bias', 0.0)),
    }


def bind_veg_mask(prog, frame, unit, on=True):
    """QB's grass-breakup mask (frame.targets['veg_mask'] = {'tex', 'rect'}, PROPOSE_TO_CP sec. 1)
    on texture `unit`; sets u_veg_mask_on.  Returns True when bound.  Neutral (on = 0) when
    nothing is published or `on` is False."""
    if not has_uniform(prog, 'u_veg_mask_on'):
        return False
    vm = frame.targets.get('veg_mask') if on else None
    tex = vm.get('tex') if isinstance(vm, dict) else None
    if tex is None or vm.get('rect') is None:
        set_uniform(prog, 'u_veg_mask_on', 0.0)
        return False
    bind_tex(prog, 'u_veg_mask', tex, unit)
    set_all(prog, {'u_veg_mask_rect': tuple(float(x) for x in vm['rect']), 'u_veg_mask_on': 1.0})
    return True


# Sky / ground bounce probe (task 6.2).  Linear ground albedo: the mown lawn (Grass004 photo
# mean x the lawn tints) or a neutral paved / soil ground; 0.85 of the ground is sunlit.
BOUNCE_LAWN_ALBEDO = (0.085, 0.125, 0.045)
BOUNCE_GROUND_ALBEDO = (0.22, 0.21, 0.19)
BOUNCE_SUNLIT = 0.85
BOUNCE_GAIN = 1.0


def bounce_uniform(frame, ibl=None):
    """u_bounce for ibl.glsl: (radiance leaving the ground / ibl intensity, in the irradiance map's
    units (irradiance / PI), on).  Ground = albedo x (sun x cos x sunlit / PI + sky irradiance
    from above (SH)).  (0, 0, 0, 0) when there is no IBL yet."""
    ibl = ibl if ibl is not None else frame.targets.get('ibl')
    hit = getattr(frame, '_bounce', None)
    if hit is not None and hit[0] is ibl:
        return hit[1]
    if ibl is None:
        val = (0.0, 0.0, 0.0, 0.0)
        try:
            frame._bounce = (ibl, val)
        except Exception:
            pass
        return val
    sh = np.asarray(ibl.get('sh', np.zeros((9, 3))), 'f8').reshape(-1, 3)
    if sh.shape[0] < 9:
        return (0.0, 0.0, 0.0, 0.0)
    # sh_irradiance(up): plan Z-up n = (0, 0, 1)
    sky_up = np.maximum(sh[0] * 0.886227 + sh[2] * 1.023328 + sh[6] * 0.247708 * 2.0, 0.0) / math.pi
    inten = max(float(ibl.get('intensity', 1.0)), 1e-3)
    sd = np.asarray(frame.sun_dir, 'f8')
    cos = max(float(sd[1]) / max(float(np.linalg.norm(sd)), 1e-9), 0.0)     # world Y up
    sun = np.asarray(frame.sun_color, 'f8') * cos * BOUNCE_SUNLIT / math.pi
    alb = np.asarray(BOUNCE_LAWN_ALBEDO if getattr(frame, 'lawn', None) is not None else BOUNCE_GROUND_ALBEDO)
    rad = alb * (sun / inten + sky_up) * BOUNCE_GAIN
    val = (float(rad[0]), float(rad[1]), float(rad[2]), 1.0)
    try:
        frame._bounce = (ibl, val)
    except Exception:
        pass
    return val


def bind_lighting(prog, frame, first_unit=8):
    """Shadow atlas + IBL textures published by ShadowCSMPass / SkyIBLPass."""
    t = frame.targets
    u = first_unit
    sh = t.get('shadow')
    if sh is not None:
        if has_uniform(prog, 'u_shadow'):
            sh['depth'].use(location=u)
            prog['u_shadow'].value = u
        if has_uniform(prog, 'u_shadow_raw'):
            sh['raw_sampler'].use(location=u + 1)
            prog['u_shadow_raw'].value = u + 1
        set_all(prog, {'u_cascade_vp': sh['vp'], 'u_cascade_far': sh['far'], 'u_cascade_rect': sh['rect'],
                       'u_shadow_texel': sh['texel'], 'u_cascades': sh['n'], 'u_shadow_strength': 1.0})
    else:
        set_uniform(prog, 'u_shadow_strength', 0.0)
        set_uniform(prog, 'u_cascades', 0)
    ibl = t.get('ibl')
    if ibl is not None:
        bind_tex(prog, 'u_irradiance', ibl['irradiance'], u + 2)
        bind_tex(prog, 'u_prefilter', ibl['prefilter'], u + 3)
        bind_tex(prog, 'u_brdf_lut', ibl['brdf_lut'], u + 4)
        set_all(prog, {'u_prefilter_levels': ibl['levels'], 'u_ibl_intensity': ibl['intensity'],
                       'u_use_sh': 1 if ibl['use_sh'] else 0, 'u_ambient_sh': ibl['sh']})
        if has_uniform(prog, 'u_bounce'):
            set_uniform(prog, 'u_bounce', bounce_uniform(frame, ibl))
    pr = t.get('probe')
    if pr is not None:
        bind_tex(prog, 'u_probe', pr['cube'], u + 5)
        set_all(prog, {'u_probe_on': 1, 'u_probe_min': pr['min'], 'u_probe_max': pr['max'], 'u_probe_pos': pr['pos']})
    else:
        set_uniform(prog, 'u_probe_on', 0)
        if has_uniform(prog, 'u_probe') and ibl is not None:
            ibl['dummy_cube'].use(location=u + 5)
            prog['u_probe'].value = u + 5
    return u + 6


class MaterialBinder:
    """Uploads a pbr_materials.resolve() dict as uniforms + texture units 0..5."""
    ROLES = (('albedo', 'u_albedo_map', 0), ('normal', 'u_normal_map', 1), ('roughness', 'u_rough_map', 2),
             ('ao', 'u_ao_map', 3), ('height', 'u_height_map', 4), ('metalness', 'u_metal_map', 5))

    def __init__(self, res, tex_cache):
        self.res = res
        self.tex = tex_cache
        self._last = None          # (prog, m, tier) of the last bind inside a begin()/end() run
        self._run = False
        self._vals = {}            # (id(prog), id(m), tier name) -> (prog, m, [(uniform, value)], maps)
        self.binds = self.skips = 0

    def begin(self):
        """Start a draw loop: consecutive items with the same material skip the re-bind
        (texture units 0..5 and the material uniforms are owned by this loop until end())."""
        self._last, self._run = None, True

    def end(self):
        self._last, self._run = None, False

    def bind(self, prog, m, tier):
        if self._run and self._last is not None and self._last[0] is prog and self._last[1] is m \
                and self._last[2] is tier:
            self.skips += 1
            return
        self.binds += 1
        k = (id(prog), id(m), tier.name)
        e = self._vals.get(k)
        if e is None or e[0] is not prog or e[1] is not m:
            if len(self._vals) > 8192:
                self._vals.clear()
            e = self._vals[k] = (prog, m) + self._prepare(prog, m, tier)
        for unit, path, size in e[3]:
            if path:
                self.tex.get(path, size).use(location=unit)
            else:
                self.res.white_tex().use(location=unit)
        for u, v in e[2]:
            u.value = v
        self._last = (prog, m, tier) if self._run else None

    def _prepare(self, prog, m, tier):
        """-> ([(uniform, value)] incl. sampler units, [(unit, path or None, size)]): computed once
        per (program, material, tier); the per-item cost is then the GL writes only (task 8.1)."""
        mask, maps, vals = 0, [], []
        for role, uname, unit in self.ROLES:
            path = m.get('maps', {}).get(role)
            if role == 'height' and tier.pom_steps == 0:
                path = None
            if path:
                mask |= 1 << unit
            maps.append((unit, path, min(tier.texture_res, m.get('max_size', 2048))))
            if has_uniform(prog, uname):
                vals.append((prog[uname], unit))
        for k, v in self.uniforms(m, tier, mask).items():
            if has_uniform(prog, k):
                vals.append((prog[k], v))
        return vals, maps

    @staticmethod
    def uniforms(m, tier, mask):
        return {
            'u_has_maps': mask, 'u_base_color': tuple(m['base']), 'u_roughness': m['roughness'],
            'u_metalness': m['metalness'], 'u_rough_min': float(m.get('rough_min', 0.0)), 'u_specular': m['specular'], 'u_normal_strength': m['normal_strength'],
            'u_uv_scale': tuple(m['uv_scale']), 'u_tint_mode': m['tint_mode'], 'u_tint_ref': m['tint_ref'],
            'u_stochastic': 1.0 if (tier.stochastic_tiling and m.get('stochastic', True)) else 0.0,
            'u_pom_scale': m['pom_scale'], 'u_weather': float(m.get('weather', 0.0)),
            'u_var': tuple(m.get('var', (0.0, 0.0, 1.0, 1.0))), 'u_proc': int(m.get('proc', 0)),
            'u_emissive': tuple(float(x) for x in m['emissive']), 'u_opacity': m['opacity'],
            'u_wet_k': float(m.get('wet', 0.0)), 'u_wet_pool': float(m.get('wet_pool', 0.0)),
            'u_hue_neutral': float(m.get('hue_neutral', 0.0)),
            'u_lap': tuple(float(x) for x in (m.get('lap') or (0.0, 0.0, 0.0, 0.0))),   # r8 lap siding
            'u_frame': tuple(float(x) for x in (m.get('frame') or (0.0, 0.0, 0.0, 0.0))),   # r12 framing members
            'u_panel': tuple(float(x) for x in (m.get('panel') or (0.0, 0.0, 0.0, 0.0))),   # QB-A19 OSB joints
        }


def halton(i, b):
    f, r = 1.0, 0.0
    while i > 0:
        f /= b
        r += f * (i % b)
        i //= b
    return r


def taa_jitter(frame_index, w, h, n=8):
    """Halton(2,3) sub-pixel jitter in NDC units for the projection matrix."""
    k = frame_index % n + 1
    return ((halton(k, 2) - 0.5) * 2.0 / w, (halton(k, 3) - 0.5) * 2.0 / h)


def ssao_kernel(n, seed=7):
    rng = np.random.default_rng(seed)
    k = []
    for i in range(n):
        v = rng.uniform(-1, 1, 3)
        v[2] = abs(v[2]) * 0.9 + 0.1
        v /= np.linalg.norm(v)
        s = i / n
        v *= rng.uniform(0.2, 1.0) * (0.1 + 0.9 * s * s)
        k.append(v)
    return np.asarray(k, 'f4')
