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
