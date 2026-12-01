"""CP round 7: dusk facade fill, QB wet API (mulch / foliage kinds, film / gloss scale, pool grade),
wet paving darker at grazing angles (specular-weight cap, puddle Fresnel ceiling)  (no GL)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import look as LK  # noqa: E402,F401

NAN = float('nan')


def _src(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def _define(src, name):
    line = next(l for l in src.splitlines() if l.startswith('#define ' + name + ' '))
    return float(line.split()[2])


def test_r7_wet_paving_specw_cap_wired():
    ibl = _src('shaders/ibl.glsl')
    assert 'float cp_specw_cap = 1.0;' in ibl                       # default off for every other shader
    assert 'bad_f(cp_specw_cap) ? 1.0 : clamp(cp_specw_cap, 0.0, 1.0)' in ibl
    assert 'spec_weight = min(spec_weight, vec3(cap));' in ibl
    assert ibl.index('spec_weight = min(spec_weight, vec3(cap));') < ibl.index('vec3 specular = env_specular(')
    w = _src('shaders/wet.glsl')
    assert 0.02 <= _define(w, 'WET_REFL_CAP') <= 0.2 and 0.0 < _define(w, 'WET_DARKEN_PAVE') <= 0.3
    assert 'cp_specw_cap = min(cp_specw_cap, mix(1.0, WET_REFL_CAP, pave));' in w
    assert '(1.0 - pm)' in w.split('float pave =')[1].split(';')[0]   # puddles keep their mirror
    assert 0.3 <= _define(w, 'PUDDLE_F_MAX') <= 0.6 and 'min(F, PUDDLE_F_MAX)' in w


def test_r7_qb_wet_kinds_film_gloss_tables():
    import pbr_materials as pm
    assert pm.WET_KIND['mulch'] == pm.WET_KIND['soil'] and pm.WET_KIND['foliage'] == pm.WET_KIND['grass']
    assert pm.wet_params('mulch') == (pm.WET_KIND['soil'], 0.0, 0.0, 0.0)
    k, pool, film, gloss = pm.wet_params('foliage')
    assert (k, pool, film) == (pm.WET_KIND['grass'], 0.0, 0.0) and 0.0 < gloss < 1.0
    assert pm.wet_params('concrete') == (pm.WET_KIND['concrete'], pm.WET_POOL['concrete'], 1.0, 1.0)
    for bad in (None, 'nope', NAN, 7):
        assert pm.wet_params(bad) == (pm.WET_DEFAULT, 0.0, 1.0, 1.0)
    w = _src('shaders/wet.glsl')
    assert 'void cp_wet_pool_fg(' in w and 'float film_scale, float gloss,' in w
    assert 'cp_wet_pool_fg(albedo, rough, N, spec, metal, Ng, world, wet, k, pool, 1.0, 1.0, puddle, film);' in w
    assert 'bad_f(gloss) ? 1.0 : saturate(gloss)' in w and 'bad_f(film_scale) ? 1.0 : saturate(film_scale)' in w
    assert 'rough = mix(r0, rough, g);' in w and 'spec = mix(s0, spec, g);' in w and 'film *= fs;' in w
    # puddles are applied after the gloss share (a matte finish with a pool still mirrors)
    assert w.index('rough = mix(r0, rough, g);') < w.index('rough = mix(rough, 0.02, pm);')


def test_r7_pool_grade_matches_qb_slab_grade_and_is_guarded():
    import pbr_materials as pm
    from denngl_passes.veg_lib import lot              # QB's current grade (read only): same numbers
    assert pm.POOL_LOW == lot.POOL_LOW
    for rect, f in (((0, 0, 240, 480), (0.0, -1.0)), ((-100, 50, 300, 90), (0.6, 0.8)), ((10, 10, 10, 200), (1.0, 0.0))):
        g, q = pm.pool_grade(rect, f), lot._slab_grade(rect, f)
        for x in (-50.0, 0.0, 37.5, 120.0, 240.0, 400.0):
            for y in (-20.0, 0.0, 90.0, 333.0, 480.0):
                assert math.isclose(g(x, y), q(x, y), abs_tol=1e-12)
                assert pm.POOL_LOW - 1e-12 <= g(x, y) <= 1.0 + 1e-12
    g = pm.pool_grade((0, 0, 100, 100), (0.0, 1.0), low=0.3)
    assert math.isclose(g(50, 0), 0.3) and math.isclose(g(50, 100), 1.0) and math.isclose(g(50, 50), 0.65)
    for bad in (((NAN, 0, 1, 1), (0, 1)), ((0, 0, 1, 1), (NAN, 1)), ((0, 0, 1), (0, 1)), (None, (0, 1)), ((0, 0, 1, 1), 'x')):
        assert pm.pool_grade(*bad)(0.5, 0.5) == 1.0
    assert pm.pool_grade((0, 0, 1, 1), (0, 1), low=NAN)(0.5, 0.5) == 1.0
    assert pm.pool_grade((0, 0, 1, 1), (0, 1))(NAN, 0.5) == 1.0
    assert pm.pool_grade((0, 0, 1, 1), (0, 1))('x', 0.5) == 1.0
    w = _src('shaders/wet.glsl')
    assert 'float cp_pool_grade(vec4 rect, vec2 front, vec2 p, float low)' in w


def test_r7_facade_fill_keyed_by_night_and_switch():
    assert LK.LOOK_DEFAULTS['facade_fill'] is True and 1.0 <= LK.FACADE_FILL <= 4.0
    assert LK.facade_fill(0.0) == 0.0 and LK.facade_fill(1.0) == LK.FACADE_FILL
    assert LK.facade_fill(7.0) == LK.FACADE_FILL and 0.0 < LK.facade_fill(0.5) < LK.FACADE_FILL
    for bad in (NAN, float('inf'), None, 'x', -3.0):
        v = LK.facade_fill(bad)
        assert v == 0.0
    off = LK.look_options({'look': {'facade_fill': 'off'}})
    assert off['facade_fill'] is False and LK.facade_fill(1.0, off) == 0.0
    assert LK.facade_fill(1.0, LK.look_options()) == LK.FACADE_FILL
    p = _src('shaders/pbr.frag.glsl')
    assert 'uniform float u_facade_fill;' in p and 'u_facade_fill > 0.0 && !bad_f(u_facade_fill)' in p
    assert '1.0 - smoothstep(0.35, 0.75, abs(Ng.y))' in p and 'min(u_facade_fill, 8.0)' in p
    assert p.index('col += amb;') < p.index('u_facade_fill > 0.0')
    py = _src('denngl_passes/pbr.py')
    assert "has_uniform(p, 'u_facade_fill')" in py and "facade_fill(getattr(frame, 'night_k', 0.0)" in py
    assert LK.DUSK_FILL >= 1.0 and LK.WINDOW_GLOW == (1.0, 0.50, 0.17)        # r6 fill + amber glow kept
