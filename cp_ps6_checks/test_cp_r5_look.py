"""CP round 5: dusk (low warm sun, long-shadow reach, zenith grade, exposure bias, brighter
practicals), wet (puddles on flat paving / deck) and lawn macro variation (no GL)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import look as LK  # noqa: E402
from denngl_passes import frame_view as fv  # noqa: E402
from denngl_passes import shadow_csm, sky_ibl  # noqa: E402

NAN = float('nan')


def _el(d):
    return math.degrees(math.asin(d[1] / math.sqrt(sum(x * x for x in d))))


def test_dusk_sun_is_low_keeps_azimuth_and_only_at_dusk():
    lo, hi = LK.DUSK_SUN_EL_DEG
    assert 3.0 <= lo < hi <= 12.0
    for d in ((-0.433, 0.736, 0.52), (-0.928, 0.114, 0.355), (0.2, 0.02, 0.98), (0.0, 1.0, 0.0), (0.5, -0.3, 0.4)):
        s = LK.dusk_sun(d, 'dusk')
        assert lo - 1e-6 <= _el(s) <= hi + 1e-6
        assert abs(math.sqrt(sum(x * x for x in s)) - 1.0) < 1e-6
        if math.hypot(d[0], d[2]) > 1e-6:                 # same azimuth
            assert abs(math.atan2(s[0], s[2]) - math.atan2(d[0], d[2])) < 1e-6
    d = (-0.433, 0.736, 0.52)
    for sky in ('', 'day', 'overcast', 'night', None):
        assert LK.dusk_sun(d, sky) == d
    assert all(math.isfinite(x) for x in LK.dusk_sun((NAN, NAN, NAN), 'dusk'))
    # deterministic (shadow / IBL caches keep their key frame to frame)
    assert LK.dusk_sun(d, 'dusk') == LK.dusk_sun(d, 'dusk')


def test_dusk_sun_colour_is_warm_and_strong():
    from denngl_passes.sky_ibl import sun_color
    s = LK.dusk_sun((-0.928, 0.114, 0.355), 'dusk')
    base = tuple(float(x) * 1.05 / 1.65 for x in sun_color(s[1]))
    c = LK.dusk_sun_color(base, 'dusk')
    assert c[0] > c[1] > c[2] > 0.0                      # warm
    lum = lambda v: 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    assert lum(c) > 1.5 * lum(base)                       # direct light still beats the dusk sky
    assert LK.dusk_sun_color(base, '') == base
    assert all(math.isfinite(x) and x >= 0.0 for x in LK.dusk_sun_color((NAN, 1e30, -1.0), 'dusk'))


def test_dusk_preset_darkens_toward_zenith_and_keys_the_bake():
    d = fv.sky_dict('dusk')
    assert d['hdri_intensity'] < 1.0
    z = sky_ibl.sky_zenith(d)
    assert z[3] > 0.5 and max(z[:3]) < 0.8 and z[2] > z[0]       # deep blue-violet, darker
    assert sky_ibl.sky_zenith(fv.sky_dict('')) == (1.0, 1.0, 1.0, 0.0)
    for bad in ((NAN, 0, 0, 1), (1, 2), 'x', None, (1e30, -4, 0.5, 9)):
        v = sky_ibl.sky_zenith({'zenith': bad})
        assert len(v) == 4 and all(math.isfinite(x) and 0.0 <= x <= 1.0 for x in v)
    src = (ROOT / 'shaders' / 'sky_model.glsl').read_text()
    assert 'uniform vec4 u_sky_zenith' in src and 'bad_f(u_sky_zenith.w)' in src
    py = (ROOT / 'denngl_passes' / 'sky_ibl.py').read_text()
    assert "'u_sky_zenith': sky_zenith(sky)" in py and "sky_zenith(sky), sky_grey(sky))" in py   # uniform + bake key (r6: + wet grey)


def test_night_exposure_bias():
    assert LK.ev_bias(0.0) == 0.0
    assert math.isclose(LK.ev_bias(1.0), -LK.NIGHT_EV_BIAS)
    assert LK.ev_bias(5.0) == LK.ev_bias(1.0) and LK.ev_bias(-1.0) == 0.0
    for bad in (NAN, None, 'x', float('inf')):
        assert LK.ev_bias(bad) == 0.0
    assert 0.3 <= LK.NIGHT_EV_BIAS <= 1.5
    assert 'ev_bias(getattr(frame, ' in (ROOT / 'denngl_passes' / 'tonemap.py').read_text()


def test_practicals_brighter_for_dusk():
    assert LK.WINDOW_GLOW_GAIN >= 0.3 and LK.PL_INTENSITY >= 4000.0
    u = LK.practical_uniforms([((0.0, 66.0, -56.0), (0.0, 0.0, 1.0))], 0.8)
    assert u['u_pl_count'] == 1 and all(math.isfinite(x) for x in u['u_pl_color'])


SITE = {'cx': 0.0, 'cz': 0.0, 'hx': 240.0, 'hz': 180.0, 'radius': 300.0, 'height': 240.0}


def test_long_shadow_reach_at_a_low_sun():
    low = LK.dusk_sun((-0.928, 0.114, 0.355), 'dusk')
    L = shadow_csm.shadow_length_in(SITE, low)
    tan = low[1] / math.hypot(low[0], low[2])
    assert math.isclose(L, min(240.0 / tan, shadow_csm.LONG_SHADOW_MAX_IN), rel_tol=1e-6)
    assert L > 6.0 * 240.0                                   # long dusk shadows
    noon = shadow_csm.shadow_length_in(SITE, (0.0, 1.0, 0.0))
    assert noon < 1.0
    assert shadow_csm.shadow_length_in(SITE, (0.3, -0.2, 0.9)) == 0.0
    assert shadow_csm.shadow_length_in(None, low) == 0.0
    assert shadow_csm.shadow_length_in(SITE, (NAN, 0.1, 0.0)) == 0.0
    tf = 3000.0
    cam = (900.0, 600.0, 900.0)
    day = shadow_csm.site_shadow_far(tf, cam, SITE, (-0.433, 0.736, 0.52))
    dusk = shadow_csm.site_shadow_far(tf, cam, SITE, low)
    assert dusk > day
    d = math.hypot(cam[0], cam[2])
    assert dusk >= min(d + SITE['radius'] * 1.1 + 120.0 + L, tf * shadow_csm.SHADOW_FAR_MAX_X) - 1e-6
    assert shadow_csm.site_shadow_far(tf, cam, SITE) == shadow_csm.site_shadow_far(tf, cam, SITE, None)


def test_low_sun_orbit_keeps_one_far_and_cascade_depth_covers_the_house():
    low = LK.dusk_sun((-0.928, 0.114, 0.355), 'dusk')
    fars = {shadow_csm.site_shadow_far(3000.0, (math.sin(a) * 1500.0, 500.0, math.cos(a) * 1500.0), SITE, low)
            for a in np.linspace(0.0, 2.0 * math.pi, 24, endpoint=False)}
    assert len(fars) == 1                                    # static cache: orbiting keeps the splits
    # a cascade fit around a slice near the house: every house corner is inside the light depth range
    corners = np.array([(x, y, z) for x in (-400, 400) for y in (0, 300) for z in (-400, 400)], 'f8')
    vp, texel, c, r = shadow_csm.fit_cascade(corners, low, 2048, scene_radius=900.0)
    house = np.array([(x, y, z, 1.0) for x in (-240, 240) for y in (0, 240) for z in (-180, 180)])
    p = house @ np.asarray(vp, 'f8').T
    zc = p[:, 2] / p[:, 3]
    assert np.all(zc > -1.0) and np.all(zc < 1.0)


# ---- r5.3 wet ---------------------------------------------------------------------------------
def test_wet_pool_table_and_material_uniform():
    import pbr_materials as pm
    from denngl_passes.base import MaterialBinder
    assert pm.WET_POOL['concrete'] == 1.0 and 0.3 <= pm.WET_POOL['deckwood'] < 1.0
    assert 'shingle' not in pm.WET_POOL and 'grass' not in pm.WET_POOL     # no puddles on roofs / lawn
    assert pm.WET_KIND['shingle'] >= 0.9 and pm.WET_KIND['deckwood'] >= 0.85  # darker / glossier roof + deck
    for k in ('concrete', 'deckwood', 'shingle', 'stucco'):
        m = pm.resolve({'key': k + ':x', 'base': '#888888'})
        assert m['wet_pool'] == pm.WET_POOL.get(k, 0.0)
    m = pm.resolve({'key': 'concrete:x', 'base': '#888888'})
    from denngl_passes import tiers
    u = MaterialBinder.uniforms(m, tiers.TIERS['high'], 0)
    assert u['u_wet_pool'] == 1.0 and u['u_wet_k'] == 1.0


def test_wet_shader_pools_by_material_and_keeps_the_old_entry():
    src = (ROOT / 'shaders' / 'wet.glsl').read_text()
    assert 'void cp_wet_pool(' in src and 'void cp_wet(' in src and 'bad_f(pool)' in src
    pbr = (ROOT / 'shaders' / 'pbr.frag.glsl').read_text()
    assert 'uniform float u_wet_pool;' in pbr and 'cp_wet_pool_m(s.albedo, s.rough, s.N, s.spec' in pbr   # r6: + puddle / film out


def test_wet_dims_the_sun():
    assert 0.0 < LK.WET_SUN_DIM < 0.8
    assert 'WET_SUN_DIM' in (ROOT / 'denngl_passes' / 'frame_view.py').read_text()


# ---- r5.4 lawn macro variation ---------------------------------------------------------------
def _nums(src):
    import re
    return sorted(float(m) for m in re.findall(r'(?<![\w.])(\d+\.\d+)', src))


def test_lawn_macro_python_and_glsl_are_the_same_function():
    import inspect
    from denngl_passes import grass_scatter as gs
    g = (ROOT / 'shaders' / 'lawn_macro.glsl').read_text()
    body = g[g.index('vec4 cp_lawn_macro('):g.index('vec3 cp_lawn_macro_tint(')]
    py = inspect.getsource(gs.lawn_macro)
    py = py[py.index('warp ='):]
    assert _nums(body) == _nums(py)
    tint = g[g.index('vec3 cp_lawn_macro_tint('):]
    assert _nums(tint) == _nums(inspect.getsource(gs.lawn_macro_tint))
    pbr = (ROOT / 'shaders' / 'pbr.frag.glsl').read_text()
    assert '#include "lawn_macro.glsl"' in pbr and 'cp_lawn_macro(pl)' in pbr and 'mac.y * fade' in pbr


def test_lawn_macro_bounded_low_frequency_and_not_periodic():
    from denngl_passes import grass_scatter as gs
    x, y = np.meshgrid(np.linspace(-6000, 6000, 241), np.linspace(-6000, 6000, 241))
    warp, k, hue, val = gs.lawn_macro(x, y)
    assert np.all(np.abs(warp) <= 54.0 + 1e-9)
    assert k.min() >= 0.3 - 1e-9 and k.max() <= 1.0 + 1e-9 and k.std() > 0.1   # bands fade in and out
    assert hue.min() >= 0.0 and hue.max() <= 1.0 and hue.std() > 0.1
    assert 0.85 < val.min() and val.max() < 1.15
    t = gs.lawn_macro_tint(hue, val)
    assert t.shape == x.shape + (3,) and np.isfinite(t).all()
    # low frequency: neighbours 1 ft apart barely differ ...
    a = gs.lawn_macro(np.array([1000.0]), np.array([500.0]))
    b = gs.lawn_macro(np.array([1012.0]), np.array([500.0]))
    assert all(abs(float(p[0]) - float(q[0])) < 0.05 * max(1.0, abs(float(p[0]))) for p, q in zip(a[1:], b[1:]))
    # ... and nothing repeats with the 42 in mow band or the 60 in texture tile
    for step in (42.0, 60.0, 84.0, 120.0):
        s0 = gs.lawn_macro(x, y)
        s1 = gs.lawn_macro(x + 40 * step, y)
        assert np.abs(s0[2] - s1[2]).mean() > 0.02


def test_mow_stripes_meander_and_fade():
    from denngl_passes import grass_scatter as gs
    y = np.linspace(-4000, 4000, 400)
    x = np.zeros_like(y) + 21.0 * 0.5                       # centre of a plain band
    plain = gs.mow_stripe(x, 42.0)
    sgn, k = gs.mow_stripe_macro(x, y, 42.0)
    assert np.all(plain == plain[0])                        # straight bands: one sign all the way
    assert len(np.unique(np.sign(np.round(sgn, 3)))) >= 2   # r5: the band meanders across x
    assert k.min() < 0.6 < k.max()


def test_wet_ev_bias_and_wider_puddles():
    """r5.6: rain keys auto exposure lower (finite, clamped) and tonemap applies it; puddles wider."""
    from denngl_passes import look as LK
    assert LK.wet_ev_bias(0.0) == 0.0 and LK.wet_ev_bias(-2.0) == 0.0
    assert math.isclose(LK.wet_ev_bias(1.0), -LK.WET_EV_BIAS) and LK.wet_ev_bias(9.0) == LK.wet_ev_bias(1.0)
    assert 0.3 <= LK.WET_EV_BIAS <= 1.0
    for bad in (float('nan'), float('inf'), None, 'x'):
        assert LK.wet_ev_bias(bad) == 0.0
    assert "wet_ev_bias(look.get('wet', 0.0))" in (ROOT / 'denngl_passes' / 'tonemap.py').read_text()
    src = (ROOT / 'shaders' / 'wet.glsl').read_text()
    assert 'float t = PUDDLE_T - 0.16 * saturate(pool);' in src and 'define PUDDLE_T 0.58' in src and 'define WET_DARKEN 0.72' in src   # r6: named
