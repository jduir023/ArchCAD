"""CP round 9: lap siding reads as real vinyl (procedural flat satin colour: no wood grain, nails or
panel seams; crisp courses with a soft shadow under each butt), daylight walls keep their own colour
(no blue sky cast / green lawn bounce on the lap edges), dusk facade fill 3.0, dusk ground fill 4.5 (x2 in the
sun's shadow), a dusk exposure floor, tuning knobs for the dusk facade / ground fills / floor  (no GL; the GL NaN checks are in test_cp_nan_guard.py, test_r9_*)."""
from __future__ import annotations

import math
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import look as LK  # noqa: E402

NAN = float('nan')
BAD = (NAN, float('inf'), -float('inf'), None, 'x')


def _src(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def _define(src, name):
    line = next(l for l in src.splitlines() if l.startswith('#define ' + name + ' '))
    return float(line.split()[2])


def _siding(alb, tile, base='#ece8de', rough=0.62):
    return {'key': 'siding:lap4:' + base, 'base': base, 'albedo': alb, 'normal': alb, 'roughness_map': alb,
            'tile': tile, 'normal_strength': 2.1, 'roughness': rough, 'specular': 0.28}


# ---- (1) vinyl lap siding ----------------------------------------------------------------------

def test_r9_lap_siding_resolves_to_procedural_vinyl():
    import pbr_materials as pm
    assert pm.SIDING_SET['lap'][0] == 'proc:vinyl_lap' and pm.PROC_SETS['proc:vinyl_lap'][0] == 2
    m = pm.resolve(_siding('lap:4:bottom', (48.0, 48.0)))
    assert m['set'] == 'proc:vinyl_lap' and m['proc'] == 2 and m['maps'] == {}      # no grain / nails / seams
    assert m['stochastic'] is False and m['uv_scale'] == pytest.approx((1.0, 1.0))
    assert m['lap'] == (12.0, pm.LAP_SHADOW, pm.LAP_TILT, 1.0)
    assert m['weather'] == pm.VINYL_WEATHER and 0.0 <= pm.VINYL_WEATHER <= 0.5
    assert 0.3 <= pm.LAP_SHADOW <= 0.6
    assert m['base'] == pm.hex_to_linear('#ece8de')                                  # the user's colour, as is
    for r, want in ((0.1, pm.VINYL_ROUGH[0]), (0.62, 0.62), (0.95, pm.VINYL_ROUGH[1])):
        assert pm.resolve(_siding('lap:4:bottom', (48.0, 48.0), rough=r))['roughness'] == pytest.approx(want)
    # bad exposure / tile: still vinyl, no laps (never NaN courses)
    for alb, tile in (('lap:x:y', (48, 48)), ('lap:nan:b', (48, 48)), ('lap:0:b', (48, 48)), ('lap:4:b', (48, NAN))):
        b = pm.resolve(_siding(alb, tile))
        assert b['set'] == 'proc:vinyl_lap' and b['lap'] == (0.0, 0.0, 0.0, 0.0)
    # shake / batten / brick unchanged
    assert pm.resolve(_siding('shake:7', (48.0, 42.0)))['set'] == 'WoodSiding008'
    assert pm.resolve(_siding('batten:12:2.5', (48.0, 48.0)))['set'] is None  # vertical procedural batten
    assert pm.resolve(_siding('brick', (32.0, 32.0), '#ffffff'))['set'] == 'Bricks076C'
    # asphalt shingles still proc 1 with no laps
    sh = pm.resolve({'key': 'shingle:#333333', 'base': '#333333', 'tile': (36.0, 33.75)})
    assert sh['proc'] == 1 and sh['lap'] == (0.0, 0.0, 0.0, 0.0)


def test_r9_app_siding_spec_is_vinyl_and_binds():
    import scene3d
    import viewer3d as v3
    import pbr_materials as pm
    from denngl_passes.base import MaterialBinder
    mr = scene3d.MaterialResolver({})
    sid = v3.SIDING_BY_ID[v3.DEFAULT_SIDING]
    if (sid.get('kind') or 'lap') != 'lap':
        pytest.skip('default siding is not lap')
    m = pm.resolve(mr.spec('siding:%s:%s' % (sid['id'], mr.pal['wall_ext'])))
    assert m['set'] == 'proc:vinyl_lap' and m['lap'][3] == 1.0

    class _T:
        stochastic_tiling = True
    u = MaterialBinder.uniforms(m, _T(), 0)
    assert u['u_proc'] == 2 and u['u_has_maps'] == 0 and u['u_lap'] == m['lap'] and u['u_stochastic'] == 0.0


def test_r9_vinyl_shader_is_flat_and_wired():
    mat = _src('shaders/material.glsl')
    assert 'if (u_proc == 2) proc_vinyl(Nn, s);' in mat
    assert mat.index('if (u_proc == 1) proc_asphalt') < mat.index('if (u_proc == 2) proc_vinyl')
    body = mat.split('void proc_vinyl(vec3 Nn, inout Surface s) {')[1].split('\n}\n')[0]
    assert 'texture' not in body and 'noise' not in body and 'hash' not in body     # uniform colour, no grain
    assert 's.albedo = max(u_base_color, vec3(0.0));' in body and 's.N = Nn;' in body and 's.ao = 1.0;' in body
    assert 'clamp(u_roughness, 0.45, 0.75)' in body
    p = _src('shaders/pbr.frag.glsl')
    assert 0.15 <= _define(p, 'LAP_SHADOW_W') <= 0.35
    blk = p.split('float lap_k = 0.0;')[1].split('float dirt_m')[0]
    assert 'sh *= sh;' in blk and blk.index('float sh = smoothstep') < blk.index('sh *= sh;') < blk.index('float ks')


def test_r9_assets_md_lists_vinyl_as_procedural():
    a = _src('assets/ASSETS.md')
    assert 'proc:vinyl_lap' in a and 'no texture files' in a


# ---- (1b) daylight walls keep their own colour --------------------------------------------------

def test_r9_wall_neutral_keyed_by_daylight_switch_knob_and_guards():
    assert LK.LOOK_DEFAULTS['wall_neutral'] is True and 0.3 <= LK.WALL_NEUTRAL <= 1.0
    assert LK.wall_neutral(0.0) == pytest.approx(LK.WALL_NEUTRAL)
    assert LK.wall_neutral(1.0) == 0.0 and LK.wall_neutral(7.0) == 0.0
    assert 0.0 < LK.wall_neutral(0.5) < LK.WALL_NEUTRAL
    assert LK.wall_neutral(-3.0) == pytest.approx(LK.WALL_NEUTRAL)
    for bad in BAD:
        assert LK.wall_neutral(bad) == 0.0
    assert LK.wall_neutral(0.0, LK.look_options({'look': {'wall_neutral': 'off'}})) == 0.0
    assert LK.wall_neutral(0.0, LK.look_options({'look': {'wall_neutral_k': 0.4}})) == pytest.approx(0.4)
    for v in ('nan', 'inf', '-1', 'x', 1e9, None):
        w = LK.wall_neutral(0.0, LK.look_options({'look': {'wall_neutral_k': v}}))
        assert math.isfinite(w) and 0.0 <= w <= 1.0
        w = LK.wall_neutral(0.0, {'wall_neutral_k': v})                   # raw dict, not coerced
        assert math.isfinite(w) and 0.0 <= w <= 1.0


def test_r9_wall_neutral_shader_and_binding():
    p = _src('shaders/pbr.frag.glsl')
    assert 'uniform float u_wall_neutral;' in p and 'u_wall_neutral > 0.0 && !bad_f(u_wall_neutral)' in p
    assert 'min(u_wall_neutral, 1.0) * (1.0 - smoothstep(0.35, 0.75, abs(Ng.y))) * (1.0 - s.metal)' in p
    assert 'vec3 a_hue = s.albedo / max(luminance(s.albedo), 1e-3) * WALL_NEUTRAL_TINT;' in p
    assert 'amb = hdr_safe(mix(amb, a_hue * luminance(amb), wall_n));' in p
    assert 'gi = hdr_safe(mix(gi, a_hue * luminance(gi), wall_n));' in p
    t = re.search(r'#define WALL_NEUTRAL_TINT vec3\(([\d.]+), ([\d.]+), ([\d.]+)\)', p)
    r, g, b = (float(x) for x in t.groups())
    assert r >= g >= b and r - b <= 0.1                                    # a hair warm, never blue
    assert p.index('vec3 amb = ibl_ambient') < p.index('float wall_n = 0.0;') < p.index('if (u_ssgi_gain > 0.0)')
    py = _src('denngl_passes/pbr.py')
    assert "has_uniform(p, 'u_wall_neutral')" in py
    assert "wall_neutral(getattr(frame, 'night_k', 0.0), getattr(frame, 'look', None))" in py


# ---- (2) / (3) dusk facade + ground fill ---------------------------------------------------------

def test_r9_facade_fill_3p0_and_knob():
    assert LK.FACADE_FILL == pytest.approx(3.0)
    assert LK.facade_fill(1.0) == pytest.approx(3.0) and LK.facade_fill(0.0) == 0.0
    assert LK.facade_fill(1.0, LK.look_options({'look': {'facade_fill_k': 3.1}})) == pytest.approx(3.1)
    assert LK.facade_fill(0.5, LK.look_options({'look': {'facade_fill_k': 3.0}})) == pytest.approx(1.5)
    assert LK.facade_fill(1.0, LK.look_options({'look': {'facade_fill': 'off', 'facade_fill_k': 3.0}})) == 0.0
    for v in ('nan', 'inf', '-1', 'x', 1e9, None):
        for lk in (LK.look_options({'look': {'facade_fill_k': v}}), {'facade_fill_k': v}):
            f = LK.facade_fill(1.0, lk)
            assert math.isfinite(f) and 0.0 < f <= 6.0


def test_r9_ground_fill_knob():
    assert LK.ground_fill(1.0) == pytest.approx(LK.GROUND_FILL) and 1.0 <= LK.GROUND_FILL <= 8.0
    assert LK.ground_fill(1.0, LK.look_options({'look': {'ground_fill_k': 5.0}})) == pytest.approx(5.0)
    assert LK.ground_fill(0.0, LK.look_options({'look': {'ground_fill_k': 5.0}})) == 0.0
    assert LK.ground_fill(1.0, LK.look_options({'look': {'ground_fill': 'off', 'ground_fill_k': 5.0}})) == 0.0
    for v in ('nan', 'inf', '-1', 'x', 1e9, None):
        for lk in (LK.look_options({'look': {'ground_fill_k': v}}), {'ground_fill_k': v}):
            f = LK.ground_fill(1.0, lk)
            assert math.isfinite(f) and 0.0 < f <= 8.0
    for bad in BAD:
        assert LK.ground_fill(bad, {'ground_fill_k': 5.0}) == 0.0


def test_r9_look_options_clamp_the_new_knobs():
    lk = LK.look_options({'look': {'wall_neutral_k': 9, 'facade_fill_k': 99, 'ground_fill_k': -4}})
    assert lk['wall_neutral_k'] == 1.0 and lk['facade_fill_k'] == 6.0 and lk['ground_fill_k'] == 0.0
    for k in ('wall_neutral_k', 'facade_fill_k', 'ground_fill_k'):
        assert LK.LOOK_DEFAULTS[k] == 0.0
        assert LK.look_options({'look': {k: 'nan'}})[k] == 0.0


def test_r9_ground_fill_4p5_and_more_in_the_sun_shadow():
    assert LK.GROUND_FILL == pytest.approx(4.5)
    for f in ('shaders/pbr.frag.glsl', 'shaders/grass.frag.glsl', 'shaders/grass_card.frag.glsl'):
        s = _src(f)
        assert 1.0 <= _define(s, 'GROUND_FILL_SHADE') <= 3.0
        assert 'mix(GROUND_FILL_SHADE, 1.0, unit_safe(sh, 1.0))' in s            # NaN shadow -> lit (x1)
        assert s.index('float sh = csm_shadow') < s.index('mix(GROUND_FILL_SHADE')


# ---- dusk exposure floor -------------------------------------------------------------------------

def test_r9_dusk_exposure_floor():
    assert LK.EXPOSURE_MIN < LK.DUSK_EXPOSURE_MIN < LK.DUSK_EXPOSURE_MAX and 0.5 <= LK.DUSK_FLOOR_K <= 1.0
    assert LK.exposure_clamp(0.0) == (LK.EXPOSURE_MIN, LK.EXPOSURE_MAX)                # daylight unchanged
    for k in (LK.DUSK_FLOOR_K, 0.9, 1.0, 5.0):
        lo, hi = LK.exposure_clamp(k)
        assert lo == pytest.approx(LK.DUSK_EXPOSURE_MIN) and lo <= hi
    lo4 = LK.exposure_clamp(0.4)[0]
    assert LK.EXPOSURE_MIN < lo4 < LK.DUSK_EXPOSURE_MIN
    assert lo4 == pytest.approx(math.sqrt(LK.EXPOSURE_MIN * LK.DUSK_EXPOSURE_MIN))    # log-space ease
    off = LK.look_options({'look': {'dusk_ev_cap': 'off'}})
    assert LK.exposure_clamp(1.0, off) == (LK.EXPOSURE_MIN, LK.EXPOSURE_MAX)
    assert LK.exposure_clamp(1.0, LK.look_options({'look': {'dusk_exposure_min': 0.6}}))[0] == pytest.approx(0.6)
    # the floor never passes the cap
    lk = LK.look_options({'look': {'dusk_exposure_min': 5.0, 'dusk_exposure_max': 0.8}})
    lo, hi = LK.exposure_clamp(1.0, lk)
    assert lo <= hi == pytest.approx(0.8)
    for v in ('nan', 'inf', '-1', 'x', 1e9, None):
        for lk in (LK.look_options({'look': {'dusk_exposure_min': v}}), {'dusk_exposure_min': v}):
            lo, hi = LK.exposure_clamp(1.0, lk)
            assert math.isfinite(lo) and math.isfinite(hi) and LK.EXPOSURE_MIN <= lo <= hi <= LK.EXPOSURE_MAX
    for bad in BAD:
        assert LK.exposure_clamp(bad) == (LK.EXPOSURE_MIN, LK.EXPOSURE_MAX)
