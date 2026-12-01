"""CP round 6: wet reads at eye level (overcast sky, darker / saturated ground, roof and deck
specular, puddles that mirror the sky) and dusk fill + amber window glow (no GL)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import look as LK  # noqa: E402
from denngl_passes import frame_view as fv  # noqa: E402
from denngl_passes import sky_ibl  # noqa: E402

NAN = float('nan')


def _src(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def test_r6_wet_sky_grade_is_grey_finite_and_keyed():
    assert LK.wet_sky_grade(0.0) == (1.0, 1.0, 1.0, 0.0)
    for bad in (NAN, float('inf'), None, 'x', -1.0):
        assert LK.wet_sky_grade(bad) == (1.0, 1.0, 1.0, 0.0)
    g = LK.wet_sky_grade(1.0)
    assert len(g) == 4 and 0.6 <= g[3] <= 1.0 and g == LK.wet_sky_grade(7.0)
    assert max(g[:3]) / min(g[:3]) < 1.2                     # near-neutral grey, not blue
    assert 1.1 <= 0.2126 * g[0] + 0.7152 * g[1] + 0.0722 * g[2] <= 2.0   # brighter than the clear sky
    assert 0.45 <= LK.WET_SUN_DIM <= 0.8                       # the overcast is the main light
    assert LK.wet_sky_grade(0.5)[3] < g[3]
    assert sky_ibl.sky_grey({'grey': g}) == g
    assert sky_ibl.sky_grey(fv.sky_dict('overcast')) == (1.0, 1.0, 1.0, 0.0)
    for bad in ((NAN, 0, 0, 1), (1, 2), 'x', None, (1e30, -4, 0.5, 9)):
        v = sky_ibl.sky_grey({'grey': bad})
        assert len(v) == 4 and all(math.isfinite(x) for x in v) and 0.0 <= v[3] <= 1.0
    src = _src('shaders/sky_model.glsl')
    assert 'uniform vec4 u_sky_grey' in src and 'bad_f(u_sky_grey.w)' in src and '(1.0 - grey)' in src
    py = _src('denngl_passes/sky_ibl.py')
    assert "'u_sky_grey': sky_grey(sky)" in py and 'sky_zenith(sky), sky_grey(sky))' in py   # uniform + bake key
    assert 'grey=wet_sky_grade(' in _src('denngl_passes/frame_view.py')


def test_r6_wet_ground_darker_saturated_and_blades_wet():
    import pbr_materials as pm
    assert pm.WET_KIND['grass'] >= 0.4 and pm.WET_KIND['soil'] >= 0.8 and pm.WET_KIND['concrete'] == 1.0
    wet = _src('shaders/wet.glsl')
    assert 'define WET_SATURATE' in wet and '1.0 + WET_SATURATE * porous' in wet and 'define WET_SOIL_K' in wet
    pbr = _src('shaders/pbr.frag.glsl')
    assert 'max(u_wet_k, WET_SOIL_K * dirt_m)' in pbr
    for f in ('shaders/grass.frag.glsl', 'shaders/grass_card.frag.glsl'):
        s = _src(f)
        assert 'uniform float u_wet;' in s and '!bad_f(u_wet)' in s and 'GRASS_WET_SHEEN * wet' in s
    g = _src('denngl_passes/grass.py')
    assert g.count("'u_wet': wet") == 2                        # blades and cards


def test_r6_wet_roof_deck_glossier():
    s = _src('shaders/wet.glsl')
    vals = {}
    for k in ('WET_ROUGH_SLOPE', 'WET_ROUGH_FLAT', 'WET_SPEC'):
        line = next(l for l in s.splitlines() if l.startswith('#define ' + k + ' '))
        vals[k] = float(line.split()[2])
    assert vals['WET_ROUGH_SLOPE'] <= 0.2 and vals['WET_ROUGH_FLAT'] <= 0.08 and vals['WET_SPEC'] >= 0.8
    assert 'mix(WET_ROUGH_SLOPE, WET_ROUGH_FLAT, up)' in s


def test_r6_puddle_uniforms_and_switch():
    assert LK.LOOK_DEFAULTS['puddle_refl'] is True
    u = LK.puddle_uniforms(LK.look_options())['u_puddle']
    assert len(u) == 4 and u[3] == 1.0 and math.isclose(u[0], 0.02) and 0.05 <= u[1] <= 0.4 and u[2] > 0.0
    assert all(math.isfinite(x) for x in u)
    off = LK.look_options({'look': {'puddle_refl': 'off'}})
    assert off['puddle_refl'] is False and LK.puddle_uniforms(off)['u_puddle'][3] == 0.0
    assert LK.puddle_uniforms(None)['u_puddle'][3] == 1.0
    w = _src('shaders/wet.glsl')
    assert 'uniform vec4 u_puddle;' in w and 'env_prefilter(reflect(-V, Ng), 0.0)' in w and 'pow(1.0 - saturate(NoV), 5.0)' in w
    assert 'spec_w = spec_w * (1.0 - F) + vec3(F);' in w           # SSR composite blends by the same weight
    p = _src('shaders/pbr.frag.glsl')
    assert 'cp_puddle_reflect(col, specw, V, Ng, puddle, u_ibl_intensity);' in p
    assert 'puddle_uniforms(' in _src('denngl_passes/pbr.py')
    assert 'smoothstep(-0.05, 0.2, dot(normalize(Nh), -R))' in _src('shaders/ssr.frag.glsl')


def test_r6_dusk_fill_and_amber_window_glow():
    assert LK.LOOK_DEFAULTS['dusk_fill'] is True
    assert LK.dusk_fill(0.0) == 1.0 and math.isclose(LK.dusk_fill(1.0), LK.DUSK_FILL)
    assert 1.2 <= LK.DUSK_FILL <= 2.5 and LK.dusk_fill(0.5) < LK.DUSK_FILL
    for bad in (NAN, None, 'x', float('inf'), -3.0):
        v = LK.dusk_fill(bad)
        assert math.isfinite(v) and v == 1.0
    assert LK.dusk_fill(5.0) == LK.dusk_fill(1.0)
    assert LK.dusk_fill(1.0, {'dusk_fill': False}) == 1.0
    assert LK.look_options({'look': {'dusk_fill': 'off'}})['dusk_fill'] is False
    src = _src('denngl_passes/frame_view.py')
    assert 'dusk_fill(fv.night_k, fv.look)' in src and 'ibl_intensity=' in src
    r, g, b = LK.WINDOW_GLOW
    assert r == 1.0 and 0.4 <= g <= 0.6 and b <= 0.25 and r > g > b    # amber, not near-white
    assert LK.WINDOW_GLOW_GAIN > 0.3


def test_r6_wet_roof_film_sheen_wired():
    w = _src('shaders/wet.glsl')
    assert 'void cp_film_reflect(' in w and 'u_puddle.y * WET_FILM_FLOOR' in w and 'define WET_FILM_FLOOR' in w
    assert 'smoothstep(0.3, 0.6, Ng.y) * (1.0 - smoothstep(0.95, 0.99, Ng.y))' in w   # roof slopes only
    assert 'cp_film_reflect(col, specw, V, s.N, film, s.rough, u_ibl_intensity);' in _src('shaders/pbr.frag.glsl')
