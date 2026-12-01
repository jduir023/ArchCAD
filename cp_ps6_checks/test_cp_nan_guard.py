"""CP 8.6: NaN / Inf readback test.  Each screen pass that can carry a bad value forward
(SSGI reads last frame's HDR, TAA keeps a running mean, the AO / GI blurs, sky, exposure and
tonemap) is fed textures full of NaN, +Inf, -Inf and negative values on a real GL context and
its output is read back: every texel must be finite (and in range).  A closed SSGI -> HDR ->
TAA feedback loop seeded with one NaN pixel must not grow (the 'black blocks and white glow
around the house' glitch on twostory / oddangle / slab).

GL: the box runs it on Mesa llvmpipe (EGL).  On Windows it touches the real GPU, so it only runs
with CP_GL_TESTS=1 (the scratch runner sets that while holding F:\\ArchCAD-gpu.lock).
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np
import pytest

from denngl_passes import PROGRAMS, tiers
from denngl_passes.frame_view import shader_source

W, H = 64, 48
BAD = (np.nan, np.inf, -np.inf, -5.0, 1e30)


def _ctx():
    if sys.platform.startswith('win') and os.environ.get('CP_GL_TESTS') != '1':
        pytest.skip('real GPU on Windows: run with CP_GL_TESTS=1 under the GPU lock')
    try:
        import moderngl
    except Exception:
        pytest.skip('moderngl not installed')
    for kw in ({'backend': 'egl'}, {}) if sys.platform.startswith('linux') else ({},):
        try:
            return moderngl.create_standalone_context(require=330, **kw)
        except Exception:
            continue
    pytest.skip('no GL 3.3 context')


@pytest.fixture(scope='module')
def ctx():
    c = _ctx()
    yield c
    c.release()


def _prog(ctx, key, extra=None):
    vs, fs = PROGRAMS[key]
    defs = dict(tiers.shader_defines(tiers.TIERS['high']))
    defs.update(extra or {})
    return ctx.program(vertex_shader=shader_source(vs, defs), fragment_shader=shader_source(fs, defs))


def _set(prog, **u):
    for k, v in u.items():
        if k not in prog:
            continue
        if isinstance(v, np.ndarray) and v.shape == (4, 4):
            prog[k].write(np.ascontiguousarray(v.T, 'f4').tobytes())
        else:
            prog[k].value = v


def _tex(ctx, arr, unit):
    arr = np.ascontiguousarray(arr, 'f4')
    h, w = arr.shape[:2]
    comps = 1 if arr.ndim == 2 else arr.shape[2]
    t = ctx.texture((w, h), comps, arr.tobytes(), dtype='f4')
    t.filter = (0x2600, 0x2600)          # NEAREST: bad texels are read as they are
    t.repeat_x = t.repeat_y = False
    t.use(unit)
    return t


def _run(ctx, prog, comps=4, size=(W, H)):
    out = ctx.texture(size, comps, dtype='f4')
    fbo = ctx.framebuffer([out])
    fbo.use()
    ctx.viewport = (0, 0) + size
    vao = ctx.vertex_array(prog, [])
    vao.render(vertices=3)
    a = np.frombuffer(fbo.read(components=comps, dtype='f4'), 'f4').reshape(size[1], size[0], comps)
    for o in (vao, fbo, out):
        o.release()
    return a


def _persp(fov=55.0, aspect=W / H, near=6.0, far=60000.0):
    t = 1.0 / math.tan(math.radians(fov) / 2)
    m = np.zeros((4, 4))
    m[0, 0], m[1, 1] = t / aspect, t
    m[2, 2], m[2, 3], m[3, 2] = (far + near) / (near - far), 2 * far * near / (near - far), -1.0
    return m


def _poison(a, every=3, seed=0):
    """Scatter NaN / +-Inf / negative / huge texels over a copy of a."""
    a = np.array(a, 'f4', copy=True)
    rng = np.random.default_rng(seed)
    flat = a.reshape(-1, a.shape[-1]) if a.ndim == 3 else a.reshape(-1, 1)
    idx = np.arange(0, len(flat), every)
    flat[idx, 0] = np.array(BAD, 'f4')[rng.integers(0, len(BAD), len(idx))]
    return a


def _scene_textures():
    """A floor plane + a wall in view: depth [0,1] and view normals (*0.5+0.5)."""
    P = _persp()
    ys, xs = np.mgrid[0:H, 0:W]
    depth = np.full((H, W), 0.999, 'f4')
    nrm = np.zeros((H, W, 4), 'f4')
    nrm[..., :3] = (0.5, 1.0, 0.5)                      # floor, facing up (view y)
    nrm[:, W // 2:, :3] = (0.5, 0.5, 1.0)              # right half: a wall facing the camera
    z = -np.where(xs < W // 2, 400.0 + 20.0 * (H - ys), 300.0)
    clip = P @ np.stack([np.zeros_like(z), np.zeros_like(z), z, np.ones_like(z)]).reshape(4, -1)
    depth[:] = (clip[2] / clip[3] * 0.5 + 0.5).reshape(H, W)
    nrm[:4, :4, :3] = 0.5                               # no prepass normal (zero vector)
    return P, depth, nrm


def _finite(a, lo=None, hi=None):
    assert np.isfinite(a).all(), 'non-finite texels: %d' % (~np.isfinite(a)).sum()
    if lo is not None:
        assert a.min() >= lo - 1e-6, a.min()
    if hi is not None:
        assert a.max() <= hi + 1e-6, a.max()


def test_taa_drops_bad_current_and_history(ctx):
    p = _prog(ctx, 'taa')
    cur = _poison(np.full((H, W, 4), 0.8, 'f4'), every=5)
    hist = _poison(np.full((H, W, 4), 0.7, 'f4'), every=4, seed=1)
    ts = [_tex(ctx, cur, 0), _tex(ctx, hist, 1), _tex(ctx, np.zeros((H, W, 4)), 2)]
    _set(p, u_current=0, u_history=1, u_velocity=2, u_blend=0.1, u_reset=0, u_static_px=0.5, u_static_blend=0.05)
    for still in (0.5, 0.0):
        _set(p, u_static_px=still)
        out = _run(ctx, p)
        _finite(out[..., :3], 0.0, 60000.0)
    _set(p, u_reset=1)
    _finite(_run(ctx, p)[..., :3], 0.0, 60000.0)
    for t in ts:
        t.release()


def test_ssgi_ignores_bad_last_frame_hdr(ctx):
    p = _prog(ctx, 'ssgi')
    P, depth, nrm = _scene_textures()
    prev = _poison(np.full((H, W, 4), 2.0, 'f4'), every=2)
    ts = [_tex(ctx, depth, 0), _tex(ctx, nrm, 1), _tex(ctx, prev, 2)]
    _set(p, u_depth=0, u_normal=1, u_prev_hdr=2, u_proj=P, u_inv_proj=np.linalg.inv(P),
         u_cur_to_prev=P, u_radius=192.0, u_thickness=24.0, u_max_lum=8.0, u_frame=3.0)
    out = _run(ctx, p)
    _finite(out, 0.0, 60000.0)
    assert out[..., 3].max() > 0.0               # rays still hit (the wall / floor)
    for t in ts:
        t.release()


def test_blurs_skip_bad_taps(ctx):
    P, depth, nrm = _scene_textures()
    pg = _prog(ctx, 'ssgi_blur')
    gi = _poison(np.full((H // 2, W // 2, 4), 0.3, 'f4'), every=3)
    ts = [_tex(ctx, gi, 0), _tex(ctx, depth, 1), _tex(ctx, nrm, 2)]
    _set(pg, u_gi=0, u_depth=1, u_normal=2, u_inv_proj=np.linalg.inv(P))
    _finite(_run(ctx, pg), 0.0, 60000.0)
    pa = _prog(ctx, 'ssao_blur')
    ao = _poison(np.full((H // 2, W // 2), 0.7, 'f4')[..., None], every=3)[..., 0]
    over = _poison(np.full((32, 32), 0.5, 'f4')[..., None], every=2)[..., 0]
    ts += [_tex(ctx, ao, 3), _tex(ctx, over, 4)]
    inv_view = np.eye(4)
    for rect in ((0.0, 0.0, 1.0 / 2400.0, -36.0), (0.0, 0.0, float('inf'), -36.0), (float('nan'), 0.0, 0.001, 0.0)):
        _set(pa, u_ao=3, u_depth=1, u_normal=2, u_over=4, u_inv_proj=np.linalg.inv(P), u_inv_view=inv_view,
             u_over_on=1.0, u_over_rect=rect, u_over_y=(300.0, 340.0), u_over_k=(0.45, 0.5))
        _finite(_run(ctx, pa, comps=1), 0.0, 1.0)
    for t in ts:
        t.release()


@pytest.mark.parametrize('key', ['gtao', 'ssao'])
def test_ao_zero_normal_is_finite(ctx, key):
    from denngl_passes.base import ssao_kernel
    P, depth, nrm = _scene_textures()
    p = _prog(ctx, key)
    ts = [_tex(ctx, depth, 0), _tex(ctx, nrm, 1)]
    n = int(tiers.shader_defines(tiers.TIERS['high']).get('SSAO_SAMPLES', 16))
    u = dict(u_depth=0, u_normal=1, u_proj=P, u_inv_proj=np.linalg.inv(P), u_radius=30.0, u_power=1.2,
             u_bias=0.5, u_frame=1.0)
    _set(p, **u)
    if 'u_kernel' in p:
        k = np.asarray(ssao_kernel(n), 'f4')
        p['u_kernel'].write(k[:p['u_kernel'].array_length].tobytes())
    _finite(_run(ctx, p, comps=1), 0.0, 1.0)
    for t in ts:
        t.release()


def test_sky_tonemap_exposure_are_finite(ctx):
    ps = _prog(ctx, 'sky')
    P = _persp()
    view = np.eye(4)
    view[:3, 3] = (0.0, -66.0, 0.0)
    for sun in ((0.0, 0.0, 0.0), (0.3, 0.6, -0.7), (0.0, 1.0, 0.0)):
        _set(ps, u_inv_view_proj=np.linalg.inv(P @ view), u_cam_pos=(0.0, 66.0, 0.0), u_fog_density=1e-5,
             u_fog_color=(0.6, 0.7, 0.8), u_sky_mode=0, u_sun_dir=sun, u_sun_color=(3.0, 2.9, 2.7),
             u_turbidity=3.0, u_sky_intensity=1.0)
        _finite(_run(ctx, ps)[..., :3], 0.0, 60000.0)
    pt = _prog(ctx, 'tonemap')
    hdr = _poison(np.full((H, W, 4), 1.5, 'f4'), every=2)
    bloom = _poison(np.full((H, W, 4), 0.5, 'f4'), every=3, seed=2)
    ts = [_tex(ctx, hdr, 0), _tex(ctx, bloom, 1), _tex(ctx, np.full((1, 1), np.nan), 2)]
    lut = ctx.texture3d((2, 2, 2), 4, np.full((2, 2, 2, 4), 0.5, 'f4').tobytes(), dtype='f4')
    lut.use(3)
    _set(pt, u_hdr=0, u_bloom=1, u_exposure=2, u_lut=3, u_auto=1, u_manual_exposure=1.0,
         u_bloom_strength=0.04, u_lut_mix=1.0, u_lut_size=2.0)
    _finite(_run(ctx, pt))
    pe = _prog(ctx, 'exposure_adapt')
    ts += [_tex(ctx, np.full((1, 1), np.nan), 4), _tex(ctx, np.full((1, 1), np.inf), 5)]
    _set(pe, u_lum=4, u_prev=5, u_lum_lod=0.0, u_dt=0.016, u_speed=1.5, u_key=0.2, u_ev_clamp=(0.05, 20.0), u_reset=0)
    e = _run(ctx, pe, comps=1, size=(1, 1))
    _finite(e, 0.05, 20.0)
    for t in ts + [lut]:
        t.release()


def test_one_nan_pixel_does_not_spread_through_the_gi_taa_loop(ctx):
    """Closed loop like a real frame: hdr = base + albedo * ssgi(prev) ; resolved = taa(hdr, hist)
    ; prev = resolved.  Seed one NaN pixel in the history and run 12 frames."""
    P, depth, nrm = _scene_textures()
    pg, pt = _prog(ctx, 'ssgi'), _prog(ctx, 'taa')
    base = np.full((H, W, 4), 1.0, 'f4')
    hist = base.copy()
    hist[H // 2, W // 2 + 4, :3] = np.nan
    hist[H // 2 + 2, W // 2 - 6, :3] = np.inf
    td, tn = _tex(ctx, depth, 0), _tex(ctx, nrm, 1)
    tv = _tex(ctx, np.zeros((H, W, 4)), 5)
    for frame in range(12):
        tp = _tex(ctx, hist, 2)
        _set(pg, u_depth=0, u_normal=1, u_prev_hdr=2, u_proj=P, u_inv_proj=np.linalg.inv(P),
             u_cur_to_prev=P, u_radius=192.0, u_thickness=24.0, u_max_lum=8.0, u_frame=float(frame))
        gi = _run(ctx, pg)
        hdr = base.copy()
        hdr[..., :3] += 0.6 * gi[..., :3]                     # pbr adds albedo * gi (sanitised there too)
        tc, th = _tex(ctx, hdr, 3), _tex(ctx, hist, 4)
        _set(pt, u_current=3, u_history=4, u_velocity=5, u_blend=0.1, u_reset=0, u_static_px=0.5, u_static_blend=0.05)
        hist = _run(ctx, pt)
        for t in (tp, tc, th):
            t.release()
        assert np.isfinite(hist[..., :3]).all(), 'frame %d: %d bad pixels' % (frame, (~np.isfinite(hist[..., :3])).any(-1).sum())
    for t in (td, tn, tv):
        t.release()


# ---- round 4 (task 9.x): every new pass is NaN-guarded too ----------------------------------

def _shadow_dummy(ctx, unit):
    d = ctx.depth_texture((4, 4))
    d.compare_func = '<='
    d.use(unit)
    return d


def _contact_scene():
    """Floor + wall (_scene_textures) with a 'post' standing on the floor: a strip of nearer depth."""
    P, depth, nrm = _scene_textures()
    z = -380.0
    c = P @ np.array([0.0, 0.0, z, 1.0])
    depth[H // 3:, W // 4 - 2:W // 4 + 2] = c[2] / c[3] * 0.5 + 0.5
    nrm[H // 3:, W // 4 - 2:W // 4 + 2, :3] = (0.5, 0.5, 1.0)
    return P, depth, nrm


def _contact_uniforms(P, **kw):
    u = dict(u_depth=0, u_normal_rough=1, u_shadow=6, u_shadow_raw=7, u_shadow_strength=0.0, u_cascades=0,
             u_proj=P, u_inv_proj=np.linalg.inv(P), u_inv_view=np.eye(4), u_sun_view=(0.6, 0.55, 0.58),
             u_sun_dir=(0.6, 0.55, 0.58), u_len=14.0, u_strength=0.6, u_frame=2.0, u_fade_far=1680.0)
    u.update(kw)
    return u


def test_contact_shadows_finite_and_in_unit_range(ctx):
    p = _prog(ctx, 'contact')
    P, depth, nrm = _contact_scene()
    sd = _shadow_dummy(ctx, 6)
    clean = [_tex(ctx, depth, 0), _tex(ctx, nrm, 1)]
    _set(p, **_contact_uniforms(P))
    out = _run(ctx, p)
    _finite(out, 0.0, 1.0)
    for t in clean:
        t.release()
    bad = [_tex(ctx, _poison(depth[..., None], every=3)[..., 0], 0), _tex(ctx, _poison(nrm, every=2, seed=4), 1)]
    for sun in ((0.6, 0.55, 0.58), (0.0, 0.0, 0.0), (float('nan'), 1.0, 0.0), (0.0, -1.0, 0.0)):
        _set(p, **_contact_uniforms(P, u_sun_view=sun, u_sun_dir=sun))
        _finite(_run(ctx, p), 0.0, 1.0)
    for t in bad + [sd]:
        t.release()


def test_contact_shadows_darken_at_a_contact(ctx):
    """The post casts a short contact shadow toward the camera-side floor; the open floor stays 1."""
    p = _prog(ctx, 'contact')
    P, depth, nrm = _contact_scene()
    sd = _shadow_dummy(ctx, 6)
    ts = [_tex(ctx, depth, 0), _tex(ctx, nrm, 1)]
    # sun low behind the post (toward -z in view, i.e. away from the camera) and to the left
    _set(p, **_contact_uniforms(P, u_sun_view=tuple(np.array((-0.5, 0.35, -0.8)) / np.linalg.norm((-0.5, 0.35, -0.8))),
                                u_len=40.0, u_strength=1.0, u_frame=0.0))
    out = _run(ctx, p)[..., 0]
    _finite(out, 0.0, 1.0)
    assert out.min() < 0.9, out.min()                    # some contact darkening
    assert np.median(out) > 0.99                         # most of the frame untouched
    for t in ts + [sd]:
        t.release()


def _tonemap_setup(ctx, hdr_val=0.18, poison=True):
    pt = _prog(ctx, 'tonemap')
    hdr = np.full((H, W, 4), hdr_val, 'f4')
    if poison:
        hdr = _poison(hdr, every=2)
    ts = [_tex(ctx, hdr, 0), _tex(ctx, np.zeros((H, W, 4)), 1), _tex(ctx, np.full((1, 1), 1.0), 2)]
    lut = ctx.texture3d((2, 2, 2), 4, np.full((2, 2, 2, 4), 0.5, 'f4').tobytes(), dtype='f4')
    lut.use(3)
    _set(pt, u_hdr=0, u_bloom=1, u_exposure=2, u_lut=3, u_auto=1, u_manual_exposure=1.0,
         u_bloom_strength=0.0, u_lut_mix=0.0, u_lut_size=2.0)
    return pt, ts + [lut]


def test_tonemap_film_exposure_is_finite(ctx):
    """Task 9.2: exposure compensation, grain and vignette never produce NaN / out-of-range LDR."""
    pt, ts = _tonemap_setup(ctx)
    for ev in (1.0, 0.0, -1.0, float('nan'), float('inf'), 1e30):
        for grain, vig in ((0.014, 0.15), (float('nan'), float('nan')), (1e9, 5.0)):
            _set(pt, u_ev_comp=ev, u_grain=grain, u_vignette=vig, u_grain_seed=7.0)
            _finite(_run(ctx, pt), 0.0, 1.0)
    for t in ts:
        t.release()


def test_vignette_darkens_corners_and_grain_animates(ctx):
    pt, ts = _tonemap_setup(ctx, poison=False)
    _set(pt, u_ev_comp=1.0, u_grain=0.0, u_vignette=0.15, u_grain_seed=0.0)
    a = _run(ctx, pt)[..., 1]
    assert a[0, 0] < a[H // 2, W // 2] - 0.02          # corner darker than centre
    _set(pt, u_vignette=0.0)
    flat = _run(ctx, pt)[..., 1]
    assert abs(float(flat[0, 0]) - float(flat[H // 2, W // 2])) < 0.01
    _set(pt, u_grain=0.014, u_grain_seed=1.0)
    g1 = _run(ctx, pt)[..., 1]
    _set(pt, u_grain_seed=2.0)
    g2 = _run(ctx, pt)[..., 1]
    assert 0.002 < float(np.std(g1 - flat)) < 0.03     # subtle
    assert float(np.abs(g1 - g2).mean()) > 0.001         # changes frame to frame
    for t in ts:
        t.release()


def _bind_samplers(ctx, prog, frag_key, value=0.5):
    """Give every sampler of the program its own unit and a small texture of the right type."""
    import re
    vs, fs = PROGRAMS[frag_key]
    src = shader_source(fs, tiers.shader_defines(tiers.TIERS['high']))
    keep, unit = [], 0
    for typ, name in re.findall(r'uniform\s+(sampler\w+)\s+(\w+)', src):
        if name not in prog:
            continue
        if typ == 'sampler2DShadow':
            t = ctx.depth_texture((4, 4))
            t.compare_func = '<='
        elif typ == 'samplerCube':
            t = ctx.texture_cube((2, 2), 4, np.full((6, 2, 2, 4), value, 'f4').tobytes(), dtype='f4')
        else:
            t = ctx.texture((2, 2), 4, np.full((2, 2, 4), value, 'f4').tobytes(), dtype='f4')
        t.use(unit)
        prog[name].value = unit
        keep.append(t)
        unit += 1
    return keep


def _quad_mesh(ctx):
    """Floor (y = 0, 400 in square) + a wall (z = -60, facing +z), STRIDE_F 14 rows."""
    def quad(p0, du, dv, n):
        t = np.asarray(du, 'f4') / np.linalg.norm(du)
        b = np.asarray(dv, 'f4') / np.linalg.norm(dv)
        rows = []
        for a, c in ((0, 0), (1, 0), (1, 1), (0, 1)):
            p = np.asarray(p0, 'f4') + a * np.asarray(du, 'f4') + c * np.asarray(dv, 'f4')
            rows.append(np.concatenate([p, n, (a * 8.0, c * 8.0), t, b]))
        return rows
    rows = quad((-200, 0, 200), (400, 0, 0), (0, 0, -400), (0, 1, 0)) + \
        quad((-200, 0, -60), (400, 0, 0), (0, 160, 0), (0, 0, 1))
    v = np.asarray(rows, 'f4')
    idx = np.array([0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7], 'u4')
    return ctx.buffer(v.tobytes()), ctx.buffer(idx.tobytes())


def _draw_mesh(ctx, prog, vbo, ibo, n_out):
    from denngl_passes.base import mesh_vao
    outs = [ctx.texture((W, H), 4, dtype='f4') for _ in range(n_out)]
    depth = ctx.depth_renderbuffer((W, H))
    fbo = ctx.framebuffer(outs, depth)
    fbo.use()
    ctx.viewport = (0, 0, W, H)
    fbo.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
    ctx.enable(0x0B71)                                 # DEPTH_TEST
    cache = {}
    mesh_vao(ctx, prog, vbo, ibo, cache).render(4)     # TRIANGLES
    ctx.disable(0x0B71)
    a = np.frombuffer(outs[0].read(), 'f4').reshape(H, W, 4)
    for e in cache.values():
        e[3].release()
    for o in outs + [depth, fbo]:
        o.release()
    return a


def _cam_uniforms():
    from denngl_passes.frame_view import look_at
    P = _persp()
    V = look_at((0.0, 70.0, 180.0), (0.0, 20.0, 0.0))
    vp = P @ V
    return dict(u_model=np.eye(4), u_view=V, u_view_proj=vp, u_cur_view_proj=vp, u_prev_view_proj=vp,
                u_cam_pos=(0.0, 70.0, 180.0), u_screen=(float(W), float(H)), u_sun_dir=(0.3, 0.6, 0.5),
                u_sun_color=(0.0, 0.0, 0.0), u_shadow_strength=0.0, u_cascades=0, u_ibl_intensity=0.0,
                u_prefilter_levels=1, u_use_sh=1, u_var=(0.0, 0.0, 1.0, 1.0))


def _pl_arrays(prog, pos, dirs):
    prog['u_pl_pos'].write(np.asarray(pos, 'f4').tobytes())
    prog['u_pl_dir'].write(np.asarray(dirs, 'f4').tobytes())


def test_pbr_practical_lights_and_wet_are_finite(ctx):
    """Task 9.3/9.4: the porch-light loop (light on the surface, NaN position, zero range, count
    past the array) and the wet terms never put NaN / Inf into HDR; a light brightens the wall."""
    from denngl_passes.look import practical_uniforms, PL_COLOR, PL_INTENSITY
    p = _prog(ctx, 'pbr')
    keep = _bind_samplers(ctx, p, 'pbr')
    vbo, ibo = _quad_mesh(ctx)
    _set(p, **_cam_uniforms())
    _set(p, u_base_color=(0.6, 0.6, 0.6), u_roughness=0.7, u_metalness=0.0, u_specular=0.5, u_normal_strength=1.0,
         u_uv_scale=(1.0, 1.0), u_has_maps=0, u_opacity=1.0, u_emissive=(0.0, 0.0, 0.0), u_tint_ref=1.0)
    _set(p, u_pl_count=0)
    dark = _draw_mesh(ctx, p, vbo, ibo, 4)
    _finite(dark[..., :3], 0.0, 60000.0)
    u = practical_uniforms([((0.0, 66.0, -56.0), (0.0, 0.0, 1.0))], 1.0)
    _set(p, u_pl_count=u['u_pl_count'], u_pl_color=u['u_pl_color'])
    _pl_arrays(p, u['u_pl_pos'], u['u_pl_dir'])
    lit = _draw_mesh(ctx, p, vbo, ibo, 4)
    _finite(lit[..., :3], 0.0, 60000.0)
    assert lit[..., :3].sum() > dark[..., :3].sum() + 1.0          # the wall / floor got light
    nan = float('nan')
    pos = [(0.0, 0.0, 0.0, 300.0), (0.0, 0.0, -60.0, 300.0), (nan, 0.0, 0.0, 300.0), (0.0, 50.0, 0.0, 0.0),
           (0.0, 50.0, 0.0, nan), (1e30, 0.0, 0.0, 1e30), (0.0, 1.0, -60.0, 1e19), (0.0, 30.0, 0.0, 300.0)]
    dirs = [(0.0, 0.0, 1.0, 0.0), (nan, 0.0, 0.0, 0.0)] + [(0.0, 0.0, 0.0, 0.0)] * 6
    _pl_arrays(p, pos, dirs)
    for count, colr in ((8, (PL_INTENSITY,) * 3), (99, (nan, 1e30, PL_INTENSITY * PL_COLOR[2]))):
        _set(p, u_pl_count=count, u_pl_color=colr)
        for wet in (0.0, 1.0, nan, 1e9):
            for pool in (0.0, 1.0, nan, -3.0, 1e30):        # r5 puddle amount
                _set(p, u_wet=wet, u_wet_k=1.0, u_wet_pool=pool)
                _finite(_draw_mesh(ctx, p, vbo, ibo, 4)[..., :3], 0.0, 60000.0)
    for t in keep + [vbo, ibo]:
        t.release()


def test_glass_window_glow_and_lamp_glow_are_finite(ctx):
    pg = _prog(ctx, 'glass')
    keep = _bind_samplers(ctx, pg, 'glass')
    vbo, ibo = _quad_mesh(ctx)
    _set(pg, **_cam_uniforms())
    _set(pg, u_base_color=(0.9, 0.95, 0.95), u_roughness=0.03, u_ior=1.52, u_thickness=0.25, u_transmission=0.9,
         u_refract_px=6.0)
    for glow in ((0.0, 0.0, 0.0), (0.12, 0.08, 0.04), (float('nan'),) * 3, (1e30,) * 3):
        _set(pg, u_window_glow=glow)
        _finite(_draw_mesh(ctx, pg, vbo, ibo, 1)[..., :3], 0.0, 60000.0)
    pl = _prog(ctx, 'plight')
    cam = _cam_uniforms()
    _set(pl, u_view_proj=cam['u_view_proj'], u_cam_pos=cam['u_cam_pos'], u_size=40.0, u_core=0.06)   # r5: core-scaled halo, a core > 1 px
    pos = np.array([(0.0, 66.0, -56.0, 300.0), (0.0, 70.0, 180.0, 300.0), (float('nan'), 0.0, 0.0, 0.0)] + [(0.0,) * 4] * 5, 'f4')
    pl['u_pl_pos'].write(pos.tobytes())
    for colr in ((900.0, 640.0, 380.0), (float('nan'), 1e30, -5.0)):
        _set(pl, u_color=colr)
        out = ctx.texture((W, H), 4, dtype='f4')
        fbo = ctx.framebuffer([out])
        fbo.use()
        fbo.clear()
        vao = ctx.vertex_array(pl, [])
        vao.render(4, vertices=6, instances=3)
        a = np.frombuffer(out.read(), 'f4').reshape(H, W, 4)
        _finite(a[..., :3], 0.0, 60000.0)
        if colr[0] == 900.0:
            assert a[..., 0].max() > 1.0                 # the lamp is visible and hot
        for o in (vao, fbo, out):
            o.release()
    for t in keep + [vbo, ibo]:
        t.release()


def test_wet_darkens_and_glosses_paving(ctx):
    """Task 9.4: wet concrete (u_wet_k 1) gets darker and glossier; output stays finite."""
    from denngl_passes.base import mesh_vao
    p = _prog(ctx, 'pbr')
    keep = _bind_samplers(ctx, p, 'pbr', value=0.0)
    vbo, ibo = _quad_mesh(ctx)
    _set(p, **_cam_uniforms())
    _set(p, u_sun_color=(3.0, 3.0, 3.0), u_base_color=(0.6, 0.6, 0.6), u_roughness=0.8, u_rough_min=0.6,
         u_specular=0.5, u_normal_strength=1.0, u_uv_scale=(1.0, 1.0), u_opacity=1.0, u_pl_count=0, u_wet_k=1.0,
         u_wet_pool=1.0)

    def draw(wet):
        _set(p, u_wet=wet)
        outs = [ctx.texture((W, H), 4, dtype='f4') for _ in range(4)]
        depth = ctx.depth_renderbuffer((W, H))
        fbo = ctx.framebuffer(outs, depth)
        fbo.use()
        ctx.viewport = (0, 0, W, H)
        fbo.clear(depth=1.0)
        ctx.enable(0x0B71)
        cache = {}
        mesh_vao(ctx, p, vbo, ibo, cache).render(4)
        ctx.disable(0x0B71)
        hdr = np.frombuffer(outs[0].read(), 'f4').reshape(H, W, 4)
        nr = np.frombuffer(outs[1].read(), 'f4').reshape(H, W, 4)
        for e in cache.values():
            e[3].release()
        for o in outs + [depth, fbo]:
            o.release()
        return hdr, nr
    dry, dnr = draw(0.0)
    wet, wnr = draw(1.0)
    _finite(wet[..., :3], 0.0, 60000.0)
    floor = slice(0, 8)                                  # first rows read back = bottom of the image: the floor
    assert wnr[floor, :, 3].mean() < dnr[floor, :, 3].mean() - 0.2      # glossier
    assert wnr[floor, :, 3].min() < 0.1                                  # puddles
    assert np.isfinite(wnr).all()
    assert wet[floor, :, :3].mean() < dry[floor, :, :3].mean()             # r5: darker
    _set(p, u_wet_pool=0.0)                                              # r5: no pool amount, no puddles
    _, npnr = draw(1.0)
    assert npnr[floor, :, 3].min() > 0.008          # (a = roughness^2): wet but no mirror (r6 glossier film: ~0.014; puddle ~0.0004)
    for t in keep + [vbo, ibo]:
        t.release()


def _sky_img(ctx, defs, sun=(0.5, 0.25, -0.8)):
    vs, fs = PROGRAMS['sky']
    ps = ctx.program(vertex_shader=shader_source(vs, defs), fragment_shader=shader_source(fs, defs))
    P = _persp()
    view = np.eye(4)
    view[:3, 3] = (0.0, -66.0, 0.0)
    _set(ps, u_inv_view_proj=np.linalg.inv(P @ view), u_cam_pos=(0.0, 66.0, 0.0), u_fog_density=0.0,
         u_fog_color=(0.6, 0.7, 0.8), u_sky_mode=0, u_sun_dir=sun, u_sun_color=(3.0, 2.9, 2.7),
         u_turbidity=3.0, u_sky_intensity=1.0)
    a = _run(ctx, ps)[..., :3]
    ps.release()
    return a


def test_warm_horizon_fed_from_python_and_finite(ctx):
    """CP 9.7: sky_model's warm horizon reads sky_ibl.WARM_HORIZON_* through the tier defines; the
    GLSL fallbacks equal them; hostile values (zero falloff, huge strength) stay finite."""
    from denngl_passes import sky_ibl
    defs = dict(tiers.shader_defines(tiers.TIERS['high']))
    bare = {k: v for k, v in defs.items() if not k.startswith('WARM_HORIZON_')}
    fed, fallback = _sky_img(ctx, defs), _sky_img(ctx, bare)
    _finite(fed, 0.0, 60000.0)
    assert np.allclose(fed, fallback, rtol=1e-5, atol=1e-6)        # GLSL defaults == Python constants
    off = _sky_img(ctx, dict(defs, WARM_HORIZON_STRENGTH='0.0'))
    diff = np.abs(fed - off).sum(-1)
    assert diff.max() > 1e-3                                        # the define really drives it
    for bad in (dict(WARM_HORIZON_FALLOFF='0.0'), dict(WARM_HORIZON_STRENGTH='1e30'),
                dict(WARM_HORIZON_FALLOFF='-1.0', WARM_HORIZON_TOWARD='-3.0')):
        _finite(_sky_img(ctx, dict(defs, **bad)), 0.0, None)
    assert sky_ibl.WARM_HORIZON_STRENGTH == 0.4


def test_r5_sky_zenith_grade_darkens_up_and_stays_finite(ctx):
    """CP r5 dusk: u_sky_zenith darkens the sky toward the zenith; hostile values stay finite."""
    vs, fs = PROGRAMS['sky']
    defs = tiers.shader_defines(tiers.TIERS['high'])
    ps = ctx.program(vertex_shader=shader_source(vs, defs), fragment_shader=shader_source(fs, defs))
    P = _persp(fov=120.0)
    from denngl_passes.frame_view import look_at
    view = look_at((0.0, 66.0, 0.0), (0.0, 1066.0, 400.0)).astype('f8')              # looking up
    base = dict(u_inv_view_proj=np.linalg.inv(P @ view), u_cam_pos=(0.0, 66.0, 0.0), u_fog_density=0.0,
                u_fog_color=(0.6, 0.7, 0.8), u_sky_mode=0, u_sun_dir=(-0.93, 0.11, 0.35),
                u_sun_color=(1.2, 0.6, 0.25), u_turbidity=3.0, u_sky_intensity=1.0)
    _set(ps, **base, u_sky_zenith=(1.0, 1.0, 1.0, 0.0))
    off = _run(ctx, ps)[..., :3]
    _set(ps, u_sky_zenith=(0.30, 0.36, 0.62, 1.0))
    on = _run(ctx, ps)[..., :3]
    _finite(on, 0.0, 60000.0)
    assert on.mean() < off.mean() * 0.8
    nan = float('nan')
    for z in ((nan, 0.3, 0.3, 1.0), (0.3, 0.3, 0.3, nan), (1e30, -1e30, 0.0, 1e30), (-5.0, 9.0, 0.0, -2.0)):
        _set(ps, u_sky_zenith=z)
        _finite(_run(ctx, ps)[..., :3], 0.0, 60000.0)
    ps.release()


def test_r5_lawn_macro_ground_is_finite_and_varies(ctx):
    """CP r5 lawn: the ground lawn path (macro tint + meandering, fading stripes) stays finite."""
    p = _prog(ctx, 'pbr')
    keep = _bind_samplers(ctx, p, 'pbr', value=0.5)
    vbo, ibo = _quad_mesh(ctx)
    _set(p, **_cam_uniforms())
    _set(p, u_base_color=(0.3, 0.5, 0.2), u_roughness=0.9, u_metalness=0.0, u_specular=0.5, u_normal_strength=1.0,
         u_uv_scale=(1.0, 1.0), u_has_maps=0, u_opacity=1.0, u_emissive=(0.0, 0.0, 0.0), u_tint_ref=1.0,
         u_pl_count=0, u_wet=0.0, u_lawn_on=1.0)
    nan = float('nan')
    for mow in ((42.0, 0.05), (0.0, 0.05), (nan, 0.05), (42.0, nan), (1e-30, 1e30)):
        _set(p, u_mow=mow)
        _finite(_draw_mesh(ctx, p, vbo, ibo, 4)[..., :3], 0.0, 60000.0)
    for t in keep + [vbo, ibo]:
        t.release()


def test_r6_wet_sky_grey_grade_desaturates_and_stays_finite(ctx):
    """CP r6 wet: u_sky_grey turns the clear sky into a grey overcast (same order of luminance, far
    less blue, no sun disk); hostile values stay finite."""
    vs, fs = PROGRAMS['sky']
    defs = tiers.shader_defines(tiers.TIERS['high'])
    ps = ctx.program(vertex_shader=shader_source(vs, defs), fragment_shader=shader_source(fs, defs))
    P = _persp(fov=90.0)
    from denngl_passes.frame_view import look_at
    from denngl_passes.look import wet_sky_grade
    view = look_at((0.0, 66.0, 0.0), (0.0, 466.0, 1000.0)).astype('f8')
    _set(ps, u_inv_view_proj=np.linalg.inv(P @ view), u_cam_pos=(0.0, 66.0, 0.0), u_fog_density=0.0,
         u_fog_color=(0.6, 0.7, 0.8), u_sky_mode=0, u_sun_dir=(0.3, 0.6, 0.7), u_sun_color=(3.0, 2.9, 2.7),
         u_turbidity=3.0, u_sky_intensity=1.0, u_sky_zenith=(1.0, 1.0, 1.0, 0.0))
    _set(ps, u_sky_grey=(1.0, 1.0, 1.0, 0.0))
    clear = _run(ctx, ps)[..., :3]
    _set(ps, u_sky_grey=wet_sky_grade(1.0))
    wet = _run(ctx, ps)[..., :3]
    _finite(wet, 0.0, 60000.0)

    def blue(a):
        return float((a[..., 2] - a[..., 0]).mean() / max(a.mean(), 1e-6))
    assert blue(clear) > 0.2 and blue(wet) < 0.35 * blue(clear)
    assert 0.9 * clear.mean() < wet.mean() < 2.0 * clear.mean()     # a brighter overcast (gain ~1.37)
    nan = float('nan')
    for g in ((nan, 1.0, 1.0, 1.0), (1.0, 1.0, 1.0, nan), (1e30, -1e30, 0.0, 1e30), (-5.0, 9.0, 0.0, -2.0)):
        _set(ps, u_sky_grey=g)
        _finite(_run(ctx, ps)[..., :3], 0.0, 60000.0)
    ps.release()


def _pbr_floor(ctx, p, vbo, ibo):
    from denngl_passes.base import mesh_vao
    outs = [ctx.texture((W, H), 4, dtype='f4') for _ in range(4)]
    depth = ctx.depth_renderbuffer((W, H))
    fbo = ctx.framebuffer(outs, depth)
    fbo.use()
    ctx.viewport = (0, 0, W, H)
    fbo.clear(depth=1.0)
    ctx.enable(0x0B71)
    cache = {}
    mesh_vao(ctx, p, vbo, ibo, cache).render(4)
    ctx.disable(0x0B71)
    res = [np.frombuffer(o.read(), 'f4').reshape(H, W, 4) for o in outs]
    for e in cache.values():
        e[3].release()
    for o in outs + [depth, fbo]:
        o.release()
    return res


def test_r6_wet_ground_is_darker_and_more_saturated(ctx):
    """CP r6: wet porous ground (no puddles) is darker and richer in colour, not just darker."""
    p = _prog(ctx, 'pbr')
    keep = _bind_samplers(ctx, p, 'pbr', value=0.0)
    vbo, ibo = _quad_mesh(ctx)
    _set(p, **_cam_uniforms())
    _set(p, u_sun_color=(3.0, 3.0, 3.0), u_base_color=(0.55, 0.38, 0.2), u_roughness=0.9, u_rough_min=0.6,
         u_specular=0.5, u_normal_strength=1.0, u_uv_scale=(1.0, 1.0), u_opacity=1.0, u_pl_count=0, u_wet_k=0.85,
         u_wet_pool=0.0)
    floor = slice(0, 8)

    def chroma(a):
        c = a[floor, :, :3].reshape(-1, 3)
        return float(((c.max(1) - c.min(1)) / np.maximum(c.max(1), 1e-6)).mean())
    _set(p, u_wet=0.0)
    dry = _pbr_floor(ctx, p, vbo, ibo)[0]
    _set(p, u_wet=1.0)
    wet = _pbr_floor(ctx, p, vbo, ibo)[0]
    _finite(wet[..., :3], 0.0, 60000.0)
    assert wet[floor, :, :3].mean() < 0.75 * dry[floor, :, :3].mean()
    assert chroma(wet) > chroma(dry) + 0.03
    for t in keep + [vbo, ibo]:
        t.release()


def test_r6_wet_grass_programs_compile_with_u_wet(ctx):
    """CP r6: grass blades and tuft cards take u_wet (wet blades); both programs build."""
    for key in ('grass', 'grass_card'):
        p = _prog(ctx, key)
        assert 'u_wet' in p
        for w in (0.0, 1.0, float('nan'), 1e30):
            p['u_wet'].value = w
        p.release()


def test_r6_puddles_mirror_the_sky_brighter_than_dry_paving(ctx):
    """CP r6: puddles reflect sky_ibl at the reflected view with Schlick Fresnel: at eye level (grazing)
    the puddle pixels are brighter than the same dry paving; from above they are lighter than the wet
    paving around them (never dark patches); puddle_refl off drops it; hostile u_puddle stays finite."""
    from denngl_passes.frame_view import look_at
    from denngl_passes.look import puddle_uniforms
    p = _prog(ctx, 'pbr')
    keep = _bind_samplers(ctx, p, 'pbr', value=1.0)          # uniform bright (overcast) sky, AO open
    lut = ctx.texture((2, 2), 4, np.tile(np.array([1.0, 0.0, 0.0, 1.0], 'f4'), 4).tobytes(), dtype='f4')
    lut.use(15)                                               # split-sum LUT: spec weight = F0 (no grazing bias)
    p['u_brdf_lut'].value = 15
    keep.append(lut)
    vbo, ibo = _quad_mesh(ctx)
    cam = _cam_uniforms()
    P = _persp()

    def view(eye, at):
        V = look_at(eye, at)
        vp = P @ V
        _set(p, u_view=V, u_view_proj=vp, u_cur_view_proj=vp, u_prev_view_proj=vp, u_cam_pos=eye)
    _set(p, **cam)
    _set(p, u_sun_color=(0.0, 0.0, 0.0), u_ibl_intensity=1.0, u_base_color=(0.35, 0.35, 0.33), u_roughness=0.8,
         u_rough_min=0.6, u_metalness=0.0, u_specular=0.5, u_normal_strength=1.0, u_uv_scale=(1.0, 1.0),
         u_has_maps=0, u_opacity=1.0, u_emissive=(0.0, 0.0, 0.0), u_tint_ref=1.0, u_pl_count=0, u_wet_k=1.0,
         u_lawn_on=0.0, u_dirt_on=0.0, u_weather=0.0, u_ssgi_gain=0.0, u_ground_fade=(0.0, 0.0, 0.0, 0.0),
         u_fog_density=0.0)
    _set(p, **puddle_uniforms())

    def shot(wet, pool):
        _set(p, u_wet=wet, u_wet_pool=pool)
        hdr, nr = _pbr_floor(ctx, p, vbo, ibo)[:2]
        return hdr[..., :3], nr
    view((0.0, 30.0, 200.0), (0.0, 0.0, -60.0))              # eye level over the paving, grazing far rows
    dry, dnr = shot(0.0, 1.0)
    wet, wnr = shot(1.0, 1.0)
    _finite(wet, 0.0, 60000.0)
    pud = wnr[..., 3] < 0.001                                 # puddle pixels (a = roughness^2 ~0.0004)
    rows = np.nonzero(pud.any(1))[0]
    assert len(rows) > 4, len(rows)
    floor = pud & (np.arange(H)[:, None] >= np.median(rows))  # the farther half (N.V ~0.1-0.25, as from 5.5 ft)
    assert floor.sum() > 20, floor.sum()
    assert wet[floor].mean() > 1.05 * dry[floor].mean(), (wet[floor].mean(), dry[floor].mean())
    view((0.0, 260.0, 120.0), (0.0, 0.0, 40.0))              # from above
    wp, wpn = shot(1.0, 1.0)
    pud = wpn[..., 3] < 0.001
    film = (wpn[..., 3] > 0.008) & (wpn[..., 3] < 0.05)
    assert pud.sum() > 20 and film.sum() > 20, (pud.sum(), film.sum())
    assert wp[pud].mean() > 1.1 * wp[film].mean()            # lighter than the wet paving around (not dark)
    _set(p, **puddle_uniforms({'puddle_refl': False}))
    wo, _ = shot(1.0, 1.0)
    assert wo[pud].mean() < wp[pud].mean()
    nan = float('nan')
    for pu in ((nan, 0.16, 1.0, 1.0), (0.02, nan, 1.0, 1.0), (1e30, -1e30, 1e30, 1.0), (-5.0, 9.0, -2.0, 1.0), (0.02, 0.16, 1.0, nan)):
        _set(p, u_puddle=pu)
        for wet in (1.0, nan, 1e9):
            _set(p, u_wet=wet)
            _finite(_pbr_floor(ctx, p, vbo, ibo)[0][..., :3], 0.0, 60000.0)
    for t in keep + [vbo, ibo]:
        t.release()


def test_r6_wet_roof_slope_sheen_brighter_and_finite(ctx):
    """CP r6: a wet roof slope (N.y ~0.8) shows the water-film sky sheen (brighter than with the wet
    reflections switched off); hostile u_puddle / u_wet stay finite."""
    from denngl_passes.look import puddle_uniforms
    p = _prog(ctx, 'pbr')
    keep = _bind_samplers(ctx, p, 'pbr', value=1.0)
    lut = ctx.texture((2, 2), 4, np.tile(np.array([1.0, 0.0, 0.0, 1.0], 'f4'), 4).tobytes(), dtype='f4')
    lut.use(15)
    p['u_brdf_lut'].value = 15
    keep.append(lut)
    n = np.array([0.0, 0.8, 0.6], 'f4')                       # slope facing the camera (+z), 37 deg pitch
    du, dv = np.array([400.0, 0.0, 0.0], 'f4'), np.array([0.0, 240.0, -320.0], 'f4')
    t, b = du / np.linalg.norm(du), dv / np.linalg.norm(dv)
    p0 = np.array([-200.0, 0.0, 160.0], 'f4')
    rows = [np.concatenate([p0 + a * du + c * dv, n, (a * 8.0, c * 8.0), t, b]) for a, c in ((0, 0), (1, 0), (1, 1), (0, 1))]
    vbo = ctx.buffer(np.asarray(rows, 'f4').tobytes())
    ibo = ctx.buffer(np.array([0, 1, 2, 0, 2, 3], 'u4').tobytes())
    _set(p, **_cam_uniforms())
    _set(p, u_sun_color=(0.0, 0.0, 0.0), u_ibl_intensity=1.0, u_base_color=(0.08, 0.09, 0.1), u_roughness=0.8,
         u_rough_min=0.6, u_metalness=0.0, u_specular=0.5, u_normal_strength=1.0, u_uv_scale=(1.0, 1.0),
         u_has_maps=0, u_opacity=1.0, u_emissive=(0.0, 0.0, 0.0), u_tint_ref=1.0, u_pl_count=0, u_wet_k=0.95,
         u_wet_pool=0.0, u_lawn_on=0.0, u_dirt_on=0.0, u_weather=0.0, u_ssgi_gain=0.0,
         u_ground_fade=(0.0, 0.0, 0.0, 0.0), u_fog_density=0.0, u_wet=1.0)
    _set(p, **puddle_uniforms())
    on = _pbr_floor(ctx, p, vbo, ibo)[0]
    _set(p, **puddle_uniforms({'puddle_refl': False}))
    off = _pbr_floor(ctx, p, vbo, ibo)[0]
    m = on[..., 3] > 0.5
    assert m.sum() > 50
    _finite(on[..., :3], 0.0, 60000.0)
    assert on[m, :3].mean() > 1.3 * off[m, :3].mean(), (on[m, :3].mean(), off[m, :3].mean())
    nan = float('nan')
    for pu in ((nan, 0.2, 1.0, 1.0), (0.02, 1e30, -1e30, 1.0), (-5.0, -9.0, 2.0, 1.0)):
        _set(p, u_puddle=pu)
        for wet in (1.0, nan):
            _set(p, u_wet=wet)
            _finite(_pbr_floor(ctx, p, vbo, ibo)[0][..., :3], 0.0, 60000.0)
    for x in keep + [vbo, ibo]:
        x.release()


def _wet_probe(ctx, body):
    """CP r7: a fullscreen probe that includes wet.glsl (no IBL) and writes one vec4 per pixel."""
    from denngl_passes.frame_view import shader_source
    fs = shader_source('wet', {}) + '\nout vec4 o_v;\n' + body
    return ctx.program(vertex_shader=shader_source('fullscreen.vert', {}), fragment_shader=fs)


def test_r7_wet_pool_fg_film_gloss_scales_and_hostile_inputs(ctx):
    """CP r7 (QB ask 1): cp_wet_pool_fg's gloss share mixes roughness / spec back to dry, film_scale
    scales the roof film, (1, 1) == cp_wet_pool_m, and NaN / Inf scales fall back to 1 (finite)."""
    body = """uniform float u_fs; uniform float u_g; uniform float u_m;
void main() {
    vec3 a = vec3(0.3, 0.25, 0.2); float r = 0.9, s = 0.5, pm, fm; vec3 N = normalize(vec3(0.0, 0.8, 0.6));
    if (u_m > 0.5) cp_wet_pool_m(a, r, N, s, 0.0, N, vec3(10.0, 0.0, 20.0), 1.0, 0.85, 0.0, pm, fm);
    else cp_wet_pool_fg(a, r, N, s, 0.0, N, vec3(10.0, 0.0, 20.0), 1.0, 0.85, 0.0, u_fs, u_g, pm, fm);
    o_v = vec4(luminance(a), r, s, fm);
}"""
    p = _wet_probe(ctx, body)

    def val(fs, g, m=0.0):
        p['u_fs'].value, p['u_g'].value, p['u_m'].value = fs, g, m
        return _run(ctx, p)[0, 0]
    ref = val(0.0, 0.0, 1.0)
    full = val(1.0, 1.0)
    assert np.allclose(full, ref, atol=1e-6)
    matte = val(0.0, 0.0)
    assert math.isclose(float(matte[1]), 0.9, abs_tol=1e-5) and math.isclose(float(matte[2]), 0.5, abs_tol=1e-5)
    assert matte[3] == 0.0 and full[3] > 0.0 and math.isclose(float(matte[0]), float(full[0]), rel_tol=1e-5)
    part = val(1.0, 0.3)
    assert full[1] < part[1] < matte[1]
    for fs, g in ((np.nan, np.nan), (np.inf, -np.inf), (1e30, -1e30), (-5.0, 9.0)):
        v = val(fs, g)
        assert np.isfinite(v).all()
        if not np.isfinite(fs) and not np.isfinite(g):
            assert np.allclose(v, ref, atol=1e-6)
    p.release()


def test_r7_pool_grade_glsl_matches_python_and_is_finite(ctx):
    """CP r7 (QB ask 2): wet.glsl cp_pool_grade == pbr_materials.pool_grade; hostile inputs -> 1."""
    import pbr_materials as pm
    body = """uniform vec4 u_rect; uniform vec2 u_front; uniform vec2 u_p; uniform float u_low;
void main() { o_v = vec4(cp_pool_grade(u_rect, u_front, u_p, u_low)); }"""
    p = _wet_probe(ctx, body)
    rect, f = (-100.0, 50.0, 300.0, 90.0), (0.6, 0.8)
    g = pm.pool_grade(rect, f)
    p['u_rect'].value, p['u_front'].value, p['u_low'].value = rect, f, pm.POOL_LOW
    for xy in ((0.0, 60.0), (-100.0, 50.0), (300.0, 90.0), (120.0, 70.0), (900.0, -40.0)):
        p['u_p'].value = xy
        assert math.isclose(float(_run(ctx, p)[0, 0, 0]), g(*xy), abs_tol=1e-4)
    for bad in (dict(u_rect=(np.nan, 0.0, 1.0, 1.0)), dict(u_front=(np.inf, 0.0)), dict(u_p=(np.nan, 1.0)), dict(u_low=np.nan)):
        for k, v in bad.items():
            p[k].value = v
        assert float(_run(ctx, p)[0, 0, 0]) == 1.0
        p['u_rect'].value, p['u_front'].value, p['u_low'].value, p['u_p'].value = rect, f, pm.POOL_LOW, (0.0, 60.0)
    p.release()


def test_r7_facade_fill_lifts_walls_not_floors_and_is_finite(ctx):
    """CP r7: u_facade_fill adds dusk sky-dome fill on a vertical wall only (a floor is unchanged);
    hostile u_facade_fill (NaN / Inf / huge / negative) stays finite."""
    p = _prog(ctx, 'pbr')
    keep = _bind_samplers(ctx, p, 'pbr', value=1.0)

    def mesh(p0, du, dv, n):
        t, b = du / np.linalg.norm(du), dv / np.linalg.norm(dv)
        rows = [np.concatenate([p0 + a * du + c * dv, n, (a * 8.0, c * 8.0), t, b]) for a, c in ((0, 0), (1, 0), (1, 1), (0, 1))]
        return ctx.buffer(np.asarray(rows, 'f4').tobytes())
    ibo = ctx.buffer(np.array([0, 1, 2, 0, 2, 3], 'u4').tobytes())
    wall = mesh(np.array([-300.0, -50.0, 0.0], 'f4'), np.array([600.0, 0.0, 0.0], 'f4'), np.array([0.0, 250.0, 0.0], 'f4'),
                np.array([0.0, 0.0, 1.0], 'f4'))
    floor = mesh(np.array([-300.0, 0.0, 170.0], 'f4'), np.array([600.0, 0.0, 0.0], 'f4'), np.array([0.0, 0.0, -170.0], 'f4'),
                 np.array([0.0, 1.0, 0.0], 'f4'))
    _set(p, **_cam_uniforms())
    _set(p, u_sun_color=(0.0, 0.0, 0.0), u_ibl_intensity=1.0, u_use_sh=0, u_base_color=(0.6, 0.6, 0.58), u_roughness=0.8,
         u_rough_min=0.6, u_metalness=0.0, u_specular=0.5, u_normal_strength=1.0, u_uv_scale=(1.0, 1.0),
         u_has_maps=0, u_opacity=1.0, u_emissive=(0.0, 0.0, 0.0), u_tint_ref=1.0, u_pl_count=0, u_wet_k=0.0,
         u_wet_pool=0.0, u_lawn_on=0.0, u_dirt_on=0.0, u_weather=0.0, u_ssgi_gain=0.0,
         u_ground_fade=(0.0, 0.0, 0.0, 0.0), u_fog_density=0.0, u_wet=0.0)

    def shot(vbo, f):
        _set(p, u_facade_fill=f)
        return _pbr_floor(ctx, p, vbo, ibo)[0]
    w0, w2 = shot(wall, 0.0), shot(wall, 2.0)
    m = w0[..., 3] > 0.5
    assert m.sum() > 50
    assert w2[m, :3].mean() > 1.5 * w0[m, :3].mean(), (w2[m, :3].mean(), w0[m, :3].mean())
    f0, f2 = shot(floor, 0.0), shot(floor, 2.0)
    mf = f0[..., 3] > 0.5
    assert mf.sum() > 50 and np.allclose(f0[mf, :3], f2[mf, :3], rtol=1e-4, atol=1e-5)
    for bad in (float('nan'), float('inf'), -float('inf'), 1e30, -5.0):
        _finite(shot(wall, bad)[..., :3], 0.0, 60000.0)
    for x in keep + [wall, floor, ibo]:
        x.release()


def _r8_pbr(ctx, value=1.0):
    p = _prog(ctx, 'pbr')
    keep = _bind_samplers(ctx, p, 'pbr', value=value)

    def mesh(p0, du, dv, n, uvs=8.0):
        t, b = du / np.linalg.norm(du), dv / np.linalg.norm(dv)
        rows = [np.concatenate([p0 + a * du + c * dv, n, (a * uvs, c * uvs), t, b]) for a, c in ((0, 0), (1, 0), (1, 1), (0, 1))]
        return ctx.buffer(np.asarray(rows, 'f4').tobytes())
    ibo = ctx.buffer(np.array([0, 1, 2, 0, 2, 3], 'u4').tobytes())
    wall = mesh(np.array([-300.0, -50.0, 0.0], 'f4'), np.array([600.0, 0.0, 0.0], 'f4'), np.array([0.0, 250.0, 0.0], 'f4'),
                np.array([0.0, 0.0, 1.0], 'f4'))
    floor = mesh(np.array([-300.0, 0.0, 170.0], 'f4'), np.array([600.0, 0.0, 0.0], 'f4'), np.array([0.0, 0.0, -170.0], 'f4'),
                 np.array([0.0, 1.0, 0.0], 'f4'))
    _set(p, **_cam_uniforms())
    _set(p, u_sun_color=(0.0, 0.0, 0.0), u_ibl_intensity=1.0, u_use_sh=0, u_base_color=(0.45, 0.55, 0.7), u_roughness=0.8,
         u_rough_min=0.6, u_metalness=0.0, u_specular=0.5, u_normal_strength=1.0, u_uv_scale=(1.0, 1.0),
         u_has_maps=0, u_opacity=1.0, u_emissive=(0.0, 0.0, 0.0), u_tint_ref=1.0, u_pl_count=0, u_wet_k=0.0,
         u_wet_pool=0.0, u_lawn_on=0.0, u_dirt_on=0.0, u_weather=0.0, u_ssgi_gain=0.0,
         u_ground_fade=(0.0, 0.0, 0.0, 0.0), u_fog_density=0.0, u_wet=0.0, u_facade_fill=0.0, u_ground_fill=0.0,
         u_lap=(0.0, 0.0, 0.0, 0.0))
    return p, keep, wall, floor, ibo


def test_r8_ground_fill_lifts_floors_not_walls_and_is_finite(ctx):
    """CP r8: u_ground_fill adds dusk sky fill on up-facing ground only (a wall is unchanged); hostile
    values stay finite."""
    p, keep, wall, floor, ibo = _r8_pbr(ctx)

    def shot(vbo, f):
        _set(p, u_ground_fill=f)
        return _pbr_floor(ctx, p, vbo, ibo)[0]
    f0, f3 = shot(floor, 0.0), shot(floor, 3.0)
    m = f0[..., 3] > 0.5
    assert m.sum() > 50 and f3[m, :3].mean() > 1.5 * f0[m, :3].mean()
    w0, w3 = shot(wall, 0.0), shot(wall, 3.0)
    mw = w0[..., 3] > 0.5
    assert mw.sum() > 50 and np.allclose(w0[mw, :3], w3[mw, :3], rtol=1e-4, atol=1e-5)
    for bad in (float('nan'), float('inf'), -float('inf'), 1e30, -5.0):
        _finite(shot(floor, bad)[..., :3], 0.0, 60000.0)
    for x in keep + [wall, floor, ibo]:
        x.release()


def test_r8_facade_fill_keeps_the_siding_colour(ctx):
    """CP r8: the dusk facade fill is tinted by the albedo (chroma boosted), so a blue siding wall stays blue."""
    p, keep, wall, floor, ibo = _r8_pbr(ctx)
    _set(p, u_facade_fill=2.3)
    a = _pbr_floor(ctx, p, wall, ibo)[0]
    m = a[..., 3] > 0.5
    rgb = a[m, :3].mean(0)
    assert rgb[2] > rgb[0] * 1.2, rgb                 # albedo (0.45, 0.55, 0.7): fill keeps it blue
    for x in keep + [wall, floor, ibo]:
        x.release()


def test_r8_lap_shading_varies_along_world_up_not_along_the_wall(ctx):
    """CP r8: u_lap course shadow lines follow v (world up on walls): on a wall facing the camera the
    on/off difference changes row to row (horizontal laps) and hardly within a row; hostile u_lap values
    stay finite; floors (not vertical) are untouched."""
    p, keep, wall, floor, ibo = _r8_pbr(ctx)

    def shot(vbo, lap):
        _set(p, u_lap=lap)
        return _pbr_floor(ctx, p, vbo, ibo)[0]
    off = shot(wall, (0.0, 0.0, 0.0, 0.0))
    on = shot(wall, (0.5, 0.38, 0.1, 1.0))           # 4 courses over the 250 in wall (uv v 0..8)
    m = off[..., 3] > 0.5
    rows = [r for r in range(H) if m[r].sum() > W * 0.5]
    assert len(rows) > 10
    d = (on[..., :3].mean(2) - off[..., :3].mean(2))
    row_mean = np.array([d[r, m[r]].mean() for r in rows])
    within = np.array([d[r, m[r]].std() for r in rows])
    assert np.abs(d[m]).max() > 1e-3                 # the laps show
    assert row_mean.std() > 4.0 * within.mean(), (row_mean.std(), within.mean())
    f0, f1 = shot(floor, (0.0, 0.0, 0.0, 0.0)), shot(floor, (0.5, 0.38, 0.1, 1.0))
    mf = f0[..., 3] > 0.5
    assert np.allclose(f0[mf, :3], f1[mf, :3], rtol=1e-4, atol=1e-5)
    nan, inf = float('nan'), float('inf')
    for bad in ((nan, 0.4, 0.1, 1.0), (0.5, nan, 0.1, 1.0), (0.5, 0.4, inf, 1.0), (1e30, 1e30, -1e30, 1.0),
                (-3.0, 0.4, 0.1, 1.0), (0.5, -9.0, 9.0, nan), (1e-30, 0.4, 0.1, 1.0)):
        _finite(shot(wall, bad)[..., :3], 0.0, 60000.0)
    _set(p, u_weather=1.0, u_ground_y=-50.0)       # streak gate with weathering on
    _finite(shot(wall, (0.5, 0.38, 0.1, 1.0))[..., :3], 0.0, 60000.0)
    for x in keep + [wall, floor, ibo]:
        x.release()


def test_r8_dusk_sky_background_darkens_up_and_is_finite(ctx):
    """CP r8: u_sky_bg darkens the sky above the horizon glow; off = unchanged; hostile values finite."""
    from denngl_passes.look import sky_bg
    from denngl_passes.frame_view import look_at
    vs, fs = PROGRAMS['sky']
    defs = tiers.shader_defines(tiers.TIERS['high'])
    ps = ctx.program(vertex_shader=shader_source(vs, defs), fragment_shader=shader_source(fs, defs))
    P = _persp(fov=70.0)
    view = look_at((0.0, 66.0, 0.0), (0.0, 466.0, 1000.0)).astype('f8')              # ~22 deg up
    _set(ps, u_inv_view_proj=np.linalg.inv(P @ view), u_cam_pos=(0.0, 66.0, 0.0), u_fog_density=0.0,
         u_fog_color=(0.6, 0.7, 0.8), u_sky_mode=0, u_sun_dir=(-0.93, 0.15, 0.35), u_sun_color=(1.2, 0.6, 0.25),
         u_turbidity=3.0, u_sky_intensity=1.0, u_sky_zenith=(1.0, 1.0, 1.0, 0.0), u_sky_grey=(1.0, 1.0, 1.0, 0.0))
    _set(ps, u_sky_bg=(1.0, 0.0, 1.0, 0.0))
    off = _run(ctx, ps)[..., :3]
    _set(ps, u_sky_bg=sky_bg('dusk'))
    on = _run(ctx, ps)[..., :3]
    _finite(on, 0.0, 60000.0)
    assert on.mean() < off.mean() * 0.75
    nan = float('nan')
    for z in ((nan, 0.0, 0.3, 1.0), (0.3, nan, nan, 1.0), (1e30, -1e30, 1e30, 1.0), (-5.0, 0.3, 0.3, 1.0), (0.3, 0.3, 0.3, 1.0)):
        _set(ps, u_sky_bg=z)
        _finite(_run(ctx, ps)[..., :3], 0.0, 60000.0)
    ps.release()


def test_r8_exposure_adapt_respects_the_dusk_cap(ctx):
    """CP r8: a dark dusk frame is not exposed up past look.exposure_clamp's dusk cap."""
    from denngl_passes.look import exposure_clamp
    pe = _prog(ctx, 'exposure_adapt')
    lo, hi = exposure_clamp(1.0)
    ts = [_tex(ctx, np.full((1, 1), math.log(1e-3)), 4), _tex(ctx, np.full((1, 1), 0.0), 5)]
    _set(pe, u_lum=4, u_prev=5, u_lum_lod=0.0, u_dt=0.016, u_speed=1.5, u_key=0.2, u_ev_clamp=(lo, hi), u_reset=1)
    e = _run(ctx, pe, comps=1, size=(1, 1))
    _finite(e, lo, hi)
    assert e.max() == pytest.approx(hi, rel=1e-4)
    _set(pe, u_ev_clamp=exposure_clamp(0.0))
    assert _run(ctx, pe, comps=1, size=(1, 1)).max() > hi * 2
    for t in ts:
        t.release()


def test_r9_wall_neutral_keeps_wall_hue_and_strength_and_is_finite(ctx):
    """CP r9: u_wall_neutral swaps the ambient's hue on walls for the albedo's own (a hair warm) and keeps
    its strength; floors untouched; hostile values stay finite."""
    p, keep, wall, floor, ibo = _r8_pbr(ctx)
    alb = (0.83, 0.80, 0.73)                         # cream vinyl, linear
    _set(p, u_base_color=alb, u_ibl_intensity=1.0)

    def shot(vbo, k):
        _set(p, u_wall_neutral=k)
        return _pbr_floor(ctx, p, vbo, ibo)[0]
    w0, w1 = shot(wall, 0.0), shot(wall, 1.0)
    m = w0[..., 3] > 0.5
    assert m.sum() > 50
    a0, a1 = w0[m, :3].mean(0), w1[m, :3].mean(0)
    lum = lambda c: 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    assert lum(a1) == pytest.approx(lum(a0), rel=0.06)
    assert a1[2] / a1[0] == pytest.approx(alb[2] / alb[0] * 0.97 / 1.02, rel=0.03), (a1, alb)
    f0, f1 = shot(floor, 0.0), shot(floor, 1.0)
    mf = f0[..., 3] > 0.5
    assert mf.sum() > 50 and np.allclose(f0[mf, :3], f1[mf, :3], rtol=1e-4, atol=1e-5)
    for bad in (float('nan'), float('inf'), -float('inf'), 1e30, -5.0):
        _finite(shot(wall, bad)[..., :3], 0.0, 60000.0)
    _set(p, u_base_color=(0.0, 0.0, 0.0))            # black albedo: no divide blow-up
    _finite(shot(wall, 1.0)[..., :3], 0.0, 60000.0)
    for x in keep + [wall, floor, ibo]:
        x.release()


def test_r9_vinyl_proc_ignores_maps_and_is_finite(ctx):
    """CP r9: u_proc 2 (vinyl lap) is one flat colour: bound maps (grain / nails / seams) change nothing;
    with u_lap the courses still show; hostile base / lap values stay finite."""
    p, keep, wall, floor, ibo = _r8_pbr(ctx, value=0.3)
    _set(p, u_proc=2, u_base_color=(0.83, 0.80, 0.73), u_roughness=0.62)

    def shot(maps, lap=(0.0, 0.0, 0.0, 0.0)):
        _set(p, u_has_maps=maps, u_lap=lap)
        return _pbr_floor(ctx, p, wall, ibo)[0]
    a, b = shot(0), shot(0b101111)
    m = a[..., 3] > 0.5
    assert m.sum() > 50 and np.allclose(a[m, :3], b[m, :3], rtol=1e-4, atol=1e-5)
    on = shot(0, (0.5, 0.45, 0.1, 1.0))
    assert np.abs(on[m, :3] - a[m, :3]).max() > 1e-3
    nan, inf = float('nan'), float('inf')
    for base in ((nan, 0.5, 0.5), (inf, inf, inf), (-1.0, -1.0, -1.0), (1e30, 0.0, 0.0)):
        _set(p, u_base_color=base)
        _finite(shot(0b101111, (0.5, 0.45, 0.1, 1.0))[..., :3], 0.0, 60000.0)
    for x in keep + [wall, floor, ibo]:
        x.release()
