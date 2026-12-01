"""QB-15x5..x7 (qb-rend-veg): vegetation realism up close - wind sway, leaf translucency,
Florida species mix.  CPU only (shader sources are checked as text; GL renders are the
QB_VEG_GL tests in test_qb_rend_veg.py)."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _src(n):
    return (ROOT / 'shaders' / n).read_text(encoding='utf-8')


# -- x5 wind -----------------------------------------------------------------------------
def test_qb_veg_wind_uniforms_present_and_bounded():
    from denngl_passes import veg_plants as VP
    from denngl_passes.veg_lib import meshes as vm
    w = _src('veg_wind.glsl')
    for u in ('uniform vec4 u_sp_wind[VEG_NSP]', 'uniform vec2 u_gust', 'uniform float u_flutter_mul',
              'uniform vec2 u_wind_dir', 'uniform float u_wind_strength'):
        assert u in w, u
    assert re.search(r'#define VEG_NSP (\d+)', w).group(1) == str(VP.NSP)
    assert 'clamp(u_wind_strength * (0.5 * sway + 0.9 * gust), -1.0, 1.0) * k.x' in w   # |tip sway| <= k.x
    assert 'fract(seed * 7.31)' in w and 'seed * 6.2831' in w           # per-instance rate and phase
    assert 'sqrt(max(scale, 0.3))' in w                                # bigger plants sway slower
    a = VP.sp_wind_array()
    assert a.shape == (VP.NSP, 4) and a.dtype == np.float32
    for sp in vm.SPECIES_IDS:
        sway, flutter, rate, wave = a[sp]
        h = vm.nominal(sp)[1]
        assert 0.0 < sway <= VP.SWAY_FRAC_MAX * h, (vm.SPECIES[sp], sway, h)
        assert 0.0 <= flutter <= VP.FLUTTER_MAX_IN
        assert 0.3 <= rate <= 3.0 and 0.0 <= wave <= 3.0
    for vs in ('veg_plant.vert.glsl', 'veg_card.vert.glsl'):
        s = _src(vs)
        assert 'in vec4 in_i2' in s and 'v_fade = in_i2.w' in s
        assert 'u_prev_time' in s                                      # velocity for TAA from the same sway
    assert 'veg_sway(in_i0.xyz, in_i2.z' in _src('veg_card.vert.glsl')     # card = mesh crown sway


def test_qb_veg_wind_shared_with_cp_grass_values():
    """targets['wind'] carries the same wind CP's grass uses today (grass.py literals, read only)."""
    from denngl_passes.veg_plants import wind_state
    g = (ROOT / 'denngl_passes' / 'grass.py').read_text(encoding='utf-8')
    w = wind_state()
    assert f"'u_wind_dir': {tuple(w['dir'])}" in g and f"'u_wind_strength': {w['strength']}" in g
    assert w['gust_cell_in'] > 0 and w['gust_cells_per_s'] > 0
    assert '## 7. Shared yard wind' in (ROOT / 'PROPOSE_TO_CP.md').read_text(encoding='utf-8')


# -- x6 translucency ------------------------------------------------------------------------
def test_qb_veg_translucency_term():
    from denngl_passes import veg_plants as VP
    from denngl_passes.veg_lib import meshes as vm
    lib = _src('veg_leaf.glsl')
    assert 'float back = saturate(0.6 * dot(-N, L) + 0.4);' in lib
    assert 'float lobe = 0.35 + 0.65 * pow(saturate(dot(-V, L)), 4.0);' in lib
    assert 'return back * lobe * thick * u_trans_haze;' in lib
    for fs in ('veg_plant.frag.glsl', 'veg_card.frag.glsl'):
        s = _src(fs)
        assert '#include "veg_leaf.glsl"' in s and 'veg_transmission(N, V, L, u_sp_leaf[v_sp].x)' in s
        assert 'u_sun_color * sh' in s                   # sun colour + CSM shadow (no glow in shade)
    T = VP.transmission
    assert T(-1.0, -1.0, 1.0) == pytest.approx(1.0)       # sun straight through the leaf at the eye
    assert T(1.0, 1.0, 1.0) == 0.0                         # front-lit, sun behind the viewer: none
    assert T(-0.5, -0.9, 0.5) > T(-0.5, 0.0, 0.5) > 0.0    # forward lobe
    assert T(-1.0, -1.0, 0.0) == 0.0
    for sp in vm.SPECIES_IDS:
        assert 0.0 < VP.sp_leaf_array()[sp, 0] <= 0.8
    h = [VP.trans_haze({'turbidity': t}) for t in (2.2, 2.6, 4.0, 8.0)]
    assert h[1] == pytest.approx(1.0) and h == sorted(h, reverse=True) and 0.6 <= h[-1]
    assert VP.trans_haze({'turbidity': 2.2}) <= 1.0
    # transmitted colour: the leaf's own hue, a bit more saturated, never negative
    assert 'albedo + (albedo - vec3(y)) * 0.5' in lib and 'max(' in lib
