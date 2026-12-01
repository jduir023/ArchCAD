"""Task 8.2: AO under the eaves and at the wall / ground contact from a static top-down height
map (ShadowCSMPass 'overhead' -> ssao_blur.frag).  CPU-side maths + wiring, no GL."""
import inspect
import types
from pathlib import Path

import numpy as np

from denngl_passes import shadow_csm, ssao

ROOT = Path(__file__).resolve().parents[1]


def _it(lo, hi, cast=True, ground=False):
    return types.SimpleNamespace(bmin=lo, bmax=hi, cast_shadow=cast,
                                 ground_fade=(0, 0, 100, 1.0) if ground else (0, 0, 0, 0))


def test_region_covers_casters_from_ground_up():
    items = [_it((-5000, -2, -5000), (5000, -2, 5000), cast=False, ground=True),
             _it((0, 0, 0), (480, 160, 360)), _it((-120, 0, 0), (0, 96, 120))]
    cx, cz, half, top, depth, gy = shadow_csm.overhead_region(items)
    assert gy == -2 and top == 172 and depth == 172 - (-14)
    assert (cx, cz) == (180, 180) and half == 300 + 120


def test_vp_maps_plan_to_shader_uv_and_height_to_depth():
    cx, cz, half, top, depth = 100.0, -50.0, 600.0, 300.0, 400.0
    vp = shadow_csm.overhead_vp(cx, cz, half, top, depth).astype('f8')
    for p in ((100, 200, -50), (400, 0, 250), (-200, 120, -300)):
        c = vp @ np.array([*p, 1.0])
        uv_gl = c[:2] / c[3] * 0.5 + 0.5
        d = c[2] / c[3] * 0.5 + 0.5
        uv_shader = np.array([p[0] - cx, -(p[2] - cz)]) * (0.5 / half) + 0.5    # ssao_blur over_h()
        assert np.allclose(uv_gl, uv_shader, atol=1e-5)
        assert abs((top - d * depth) - p[1]) < 1e-3                             # height back from depth


def test_wiring_and_shader_terms():
    run = inspect.getsource(shadow_csm.ShadowCSMPass._run)
    assert 'self._overhead(frame)' in run
    src = inspect.getsource(ssao.SSAOPass._run)
    assert "frame.targets.get('overhead')" in src and "'u_over_on': 0.0" in src
    fs = (ROOT / 'shaders' / 'ssao_blur.frag.glsl').read_text()
    assert 'over_ao(' in fs and 'u_over_k.x' in fs and 'u_over_k.y' in fs
    assert 0.0 < ssao.OVER_EAVE <= 0.6 and 0.0 < ssao.OVER_CONTACT <= 0.6
