"""CP 9.9: cached FrameView matrices match the previous per-access formulas; practical
uniforms allocate nothing when lights are off.  Offscreen, no GL."""
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import tiers
from denngl_passes.base import camera_uniforms, bounce_uniform
from denngl_passes.frame_view import FrameView, perspective
from denngl_passes.look import practical_uniforms, MAX_PLIGHTS, PL_INTENSITY, PL_COLOR


def _fv(jitter=(0.012, -0.007)):
    view = np.eye(4, dtype='f4')
    view[:3, 3] = (12.0, -80.0, 40.0)
    proj = perspective(55.0, 16 / 9, 6.0, 60000.0)
    fv = FrameView(1920, 1080, view, proj, np.array([12.0, 80.0, -40.0], 'f4'),
                   6.0, 60000.0, np.array([0.25, 0.64, 0.72], 'f4'),
                   np.array([3.0, 2.9, 2.7], 'f4'), tiers.TIERS['high'])
    fv.jitter = jitter
    fv.fog_density = 0.0004
    fv.fog_color = (0.6, 0.7, 0.8)
    return fv


def _old_view_proj(fv):
    return (fv.proj @ fv.view).astype('f4')


def _old_jittered_proj(fv):
    p = fv.proj.copy()
    col = 3 if abs(p[3, 3] - 1.0) < 1e-6 else 2
    sgn = 1.0 if col == 3 else -1.0
    p[0, col] += sgn * fv.jitter[0]
    p[1, col] += sgn * fv.jitter[1]
    return p.astype('f4')


def test_cached_mats_match_previous_formulas():
    fv = _fv()
    jp = _old_jittered_proj(fv)
    vp = _old_view_proj(fv)
    jvp = (jp @ fv.view).astype('f4')
    assert np.allclose(fv.view_proj, vp, rtol=0, atol=0)
    assert np.allclose(fv.jittered_proj, jp, rtol=0, atol=0)
    assert np.allclose(fv.jittered_view_proj, jvp, rtol=0, atol=0)
    assert np.allclose(fv.inv_view, np.linalg.inv(np.asarray(fv.view, 'f8')).astype('f4'), rtol=1e-5, atol=1e-6)
    assert np.allclose(fv.inv_jittered_proj, np.linalg.inv(np.asarray(jp, 'f8')).astype('f4'), rtol=1e-5, atol=1e-6)
    assert np.allclose(fv.inv_jittered_view_proj,
                       np.linalg.inv(np.asarray(jp, 'f8') @ np.asarray(fv.view, 'f8')).astype('f4'),
                       rtol=1e-5, atol=1e-6)
    assert fv.view_proj is fv.view_proj
    assert fv.jittered_view_proj is fv.jittered_view_proj


def test_camera_uniforms_use_cached_jvp():
    fv = _fv()
    u = camera_uniforms(fv)
    assert u is fv._camera_uniforms
    assert u['u_view_proj'] is fv.jittered_view_proj
    assert u['u_cur_view_proj'] is fv.view_proj
    assert u['u_cam_pos'] == (12.0, 80.0, -40.0)
    assert u['u_screen'] == (1920.0, 1080.0)


def test_cache_invalidates_when_jitter_changes():
    fv = _fv((0.0, 0.0))
    a = fv.jittered_proj.copy()
    fv.jitter = (0.02, -0.01)
    b = fv.jittered_proj
    assert not np.allclose(a, b)
    assert np.allclose(b, _old_jittered_proj(fv), rtol=0, atol=0)


def test_practical_uniforms_off_is_shared_zeros():
    a = practical_uniforms([], 0.0)
    b = practical_uniforms((), 0.0)
    c = practical_uniforms([((0.0, 1.0, 0.0), (0.0, 0.0, 1.0))], 0.0)
    assert a is b is c
    assert a['u_pl_count'] == 0
    assert a['u_pl_color'] == (0.0, 0.0, 0.0)
    assert a['u_pl_pos'].shape == (MAX_PLIGHTS, 4)
    on = practical_uniforms([((1.0, 2.0, 3.0), (0.0, 0.0, 1.0))], 0.8)
    assert on['u_pl_count'] == 1
    assert on is not a
    assert on['u_pl_pos'][0, 3] > 0
    assert math.isclose(on['u_pl_color'][0], PL_COLOR[0] * PL_INTENSITY * 0.8)


def test_bounce_uniform_caches_per_ibl():
    fv = _fv()
    fv.targets = {}
    a = bounce_uniform(fv, None)
    b = bounce_uniform(fv, None)
    assert a == (0.0, 0.0, 0.0, 0.0) and a is b


def test_camera_uniforms_refresh_fog_after_cache():
    """SkyIBLPass publishes haze_color onto frame.fog_color after adapt(); the cached
    uniform dict must pick up the new horizon colour (was frozen default 0.7,0.75,0.8)."""
    fv = _fv()
    u0 = camera_uniforms(fv)
    assert u0['u_fog_color'] == (0.6, 0.7, 0.8)
    fv.fog_color = (0.51, 0.62, 0.44)
    fv.fog_density = 0.0012
    u1 = camera_uniforms(fv)
    assert u1 is u0
    assert u1['u_fog_color'] == (0.51, 0.62, 0.44)
    assert u1['u_fog_density'] == 0.0012



def test_gl_mat_cache_hits_and_invalidates():
    """Same matrix object reuses bytes; an in-place write and a new object do not."""
    from denngl_passes.frame_view import gl_mat, ndarray_upload_bytes, clear_gl_upload_cache
    clear_gl_upload_cache()
    m = np.eye(4, dtype='f4')
    a = gl_mat(m)
    b = gl_mat(m)
    assert a == b and a is b
    fresh = np.ascontiguousarray(m.T).tobytes()
    assert a == fresh
    m[0, 3] = 7.0
    c = gl_mat(m)
    assert c != a
    assert c == np.ascontiguousarray(m.T).tobytes()
    n = np.eye(4, dtype='f4')
    assert gl_mat(n) != c
    arr = np.arange(8, dtype='f4')
    x = ndarray_upload_bytes(arr)
    y = ndarray_upload_bytes(arr)
    assert x is y and x == arr.astype('f4').tobytes()
    arr[-1] = 99.0
    z = ndarray_upload_bytes(arr)
    assert z != x
    clear_gl_upload_cache()
