"""CP round 8: dusk eye-level sky darker than day (sky background gain + exposure cap), facade fill
tinted by the siding's own colour, dusk ground / lawn / grass sky fill, lap siding reads as horizontal
laps (no stochastic offsets on directional siding, courses matched to the exposure, u_lap shadow lines
along world up, run-off streaks cut)  (no GL)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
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


# ---- (1) dusk exposure cap + sky background --------------------------------------------------

def test_r8_exposure_clamp_caps_dusk_only_and_is_guarded():
    assert LK.LOOK_DEFAULTS['dusk_ev_cap'] is True
    day = (LK.EXPOSURE_MIN, LK.EXPOSURE_MAX)
    assert LK.exposure_clamp(0.0) == day
    lo, hi = LK.exposure_clamp(1.0)
    assert lo == pytest.approx(LK.DUSK_EXPOSURE_MIN) and hi == pytest.approx(LK.DUSK_EXPOSURE_MAX)   # r9 floor
    assert LK.DUSK_EXPOSURE_MAX < LK.EXPOSURE_MAX / 2
    mid = LK.exposure_clamp(0.5)[1]
    assert LK.DUSK_EXPOSURE_MAX < mid < LK.EXPOSURE_MAX
    assert mid == pytest.approx(math.sqrt(LK.DUSK_EXPOSURE_MAX * LK.EXPOSURE_MAX))      # log-space ease
    assert LK.exposure_clamp(9.0) == LK.exposure_clamp(1.0) and LK.exposure_clamp(-2.0) == day
    for bad in BAD:
        assert LK.exposure_clamp(bad) == day
    off = LK.look_options({'look': {'dusk_ev_cap': 'off'}})
    assert LK.exposure_clamp(1.0, off) == day
    kn = LK.look_options({'look': {'dusk_exposure_max': '2.5'}})
    assert LK.exposure_clamp(1.0, kn)[1] == pytest.approx(2.5)
    for v in ('nan', 'inf', '-3', 1e9):
        lk = LK.look_options({'look': {'dusk_exposure_max': v}})
        lo, hi = LK.exposure_clamp(1.0, lk)
        assert math.isfinite(hi) and LK.EXPOSURE_MIN < hi <= LK.EXPOSURE_MAX
    py = _src('denngl_passes/tonemap.py')
    assert "exposure_clamp(getattr(frame, 'night_k', 0.0), getattr(frame, 'look', None))" in py
    assert "'u_ev_clamp': evc" in py and "'u_ev_clamp': (0.05, 8.0)" not in py


def test_r8_dusk_sky_background_gain_switch_and_guards():
    assert LK.LOOK_DEFAULTS['dusk_sky_bg'] is True
    off = (1.0, 0.0, 1.0, 0.0)
    for name in ('', 'day', 'overcast', 'night', None, 7):
        assert LK.sky_bg(name) == off
    g, lo, hi, on = LK.sky_bg('dusk')
    assert on == 1.0 and (g, lo, hi) == LK.DUSK_SKY_BG and 0.2 <= g <= 0.7 and 0.0 <= lo < hi <= 0.5
    assert LK.sky_bg('DUSK') == LK.sky_bg('dusk')
    assert LK.sky_bg('dusk', LK.look_options({'look': {'dusk_sky_bg': 'off'}})) == off
    assert LK.sky_bg('dusk', LK.look_options({'look': {'dusk_sky_gain': 0.3}}))[0] == pytest.approx(0.3)
    for v in ('nan', 'inf', -1, 'x', 1e9):
        g = LK.sky_bg('dusk', LK.look_options({'look': {'dusk_sky_gain': v}}))[0]
        assert math.isfinite(g) and 0.05 <= g <= 1.0
    from denngl_passes.sky_ibl import sky_bg_uniform
    assert sky_bg_uniform({}) == off and sky_bg_uniform({'bg': LK.sky_bg('dusk')}) == LK.sky_bg('dusk')
    for bad in ((NAN, 0, 1, 1), (1, 2), 'x', None, (1e30, -1e30, 5, 1)):
        u = sky_bg_uniform({'bg': bad})
        assert all(math.isfinite(x) for x in u) and 0.0 <= u[0] <= 1.0
    sk = _src('shaders/sky.frag.glsl')
    assert 'uniform vec4 u_sky_bg;' in sk and 'u_sky_bg.w > 0.5 && !bad_f(u_sky_bg.x + u_sky_bg.y + u_sky_bg.z)' in sk
    assert 'clamp(u_sky_bg.x, 0.0, 1.0)' in sk
    assert sk.index('sky_radiance(dir, true)') < sk.index('u_sky_bg.w') < sk.index('o_color = vec4')
    assert 'u_sky_bg' not in _src('shaders/sky_model.glsl')            # background only, not the IBL bake
    fv = _src('denngl_passes/frame_view.py')
    assert "fv.sky = dict(fv.sky, bg=sky_bg('dusk', fv.look))" in fv
    assert "has_uniform(prog, 'u_sky_bg')" in _src('denngl_passes/sky_ibl.py')


def test_r8_facade_fill_tinted_by_albedo():
    p = _src('shaders/pbr.frag.glsl')
    assert 1.2 <= _define(p, 'FACADE_FILL_SAT') <= 3.0
    assert 'vec3 ftint = max(mix(vec3(luminance(s.albedo)), s.albedo, FACADE_FILL_SAT), vec3(0.0));' in p
    blk = p.split('u_facade_fill > 0.0 && !bad_f(u_facade_fill)')[1].split('}')[0]
    assert 'hdr_safe(dome) * ftint' in blk and 's.albedo * (1.0 - s.metal)' not in blk
    assert LK.WINDOW_GLOW == (1.0, 0.50, 0.17) and LK.DUSK_SUN_TINT == (1.0, 0.52, 0.22)   # amber + low warm sun kept


# ---- (2) ground fill -------------------------------------------------------------------------

def test_r8_ground_fill_keyed_by_night_and_switch():
    assert LK.LOOK_DEFAULTS['ground_fill'] is True and 1.0 <= LK.GROUND_FILL <= 6.0
    assert LK.ground_fill(0.0) == 0.0 and LK.ground_fill(1.0) == LK.GROUND_FILL
    assert LK.ground_fill(5.0) == LK.GROUND_FILL and 0.0 < LK.ground_fill(0.5) < LK.GROUND_FILL
    for bad in BAD + (-2.0,):
        assert LK.ground_fill(bad) == 0.0
    assert LK.ground_fill(1.0, LK.look_options({'look': {'ground_fill': 'off'}})) == 0.0
    p = _src('shaders/pbr.frag.glsl')
    assert 'uniform float u_ground_fill;' in p and 'u_ground_fill > 0.0 && !bad_f(u_ground_fill)' in p
    assert 'smoothstep(0.75, 0.95, Ng.y)' in p and 'min(u_ground_fill, 8.0)' in p
    for f in ('shaders/grass.frag.glsl', 'shaders/grass_card.frag.glsl'):
        g = _src(f)
        assert 'uniform float u_ground_fill;' in g and 'u_ground_fill > 0.0 && !bad_f(u_ground_fill)' in g
        assert 'min(u_ground_fill, 8.0)' in g
    py = _src('denngl_passes/pbr.py')
    assert "has_uniform(p, 'u_ground_fill')" in py and "ground_fill(getattr(frame, 'night_k', 0.0)" in py
    gp = _src('denngl_passes/grass.py')
    assert gp.count("'u_ground_fill': gfill") == 2


# ---- (3) lap siding --------------------------------------------------------------------------

def _siding(alb, tile, base='#dfe7ee'):
    return {'key': 'siding:vinyl:' + base, 'base': base, 'albedo': alb, 'normal': alb, 'roughness_map': alb,
            'tile': tile, 'normal_strength': 2.1, 'roughness': 0.62, 'specular': 0.28}


def test_r8_lap_params_and_resolve():
    import pbr_materials as pm
    assert pm.lap_params('lap:4:bottom', (48.0, 48.0)) == (12.0, pm.LAP_SHADOW, pm.LAP_TILT, 1.0)
    assert pm.lap_params('lap:7:bottom', (48.0, 49.0))[0] == pytest.approx(7.0)
    assert pm.lap_params('shake:7', (48.0, 42.0))[0] == pytest.approx(6.0)
    for bad in (('batten:12:2.5', (48, 48)), ('brick', (32, 32)), ('stucco', (60, 60)), ('lap:x:y', (48, 48)),
                ('lap:nan:b', (48, 48)), ('lap:0:b', (48, 48)), ('lap:4:b', (48, NAN)), ('lap:4:b', None), (None, (48, 48))):
        assert pm.lap_params(*bad) is None
    m = pm.resolve(_siding('lap:4:bottom', (48.0, 48.0)))
    # r9: lap siding is procedural vinyl (no WoodSiding008 grain / nails / seams); shake keeps the set
    assert m['set'] == 'proc:vinyl_lap' and m['stochastic'] is False and m['maps'] == {}
    assert m['lap'] == (12.0, pm.LAP_SHADOW, pm.LAP_TILT, 1.0)
    assert m['uv_scale'] == pytest.approx((1.0, 1.0))
    sh = pm.resolve(_siding('shake:7', (48.0, 42.0)))
    assert sh['set'] == 'WoodSiding008' and sh['stochastic'] is False
    # WoodSiding008's 24 laps per image land on the shake courses: 1 uv v = 6 courses = 0.25 image
    assert sh['uv_scale'][1] * pm.LAP_TEX_COURSES == pytest.approx(sh['lap'][0])
    b = pm.resolve(_siding('batten:12:2.5', (48.0, 48.0)))
    assert b['stochastic'] is False and b['lap'] == (0.0, 0.0, 0.0, 0.0)
    br = pm.resolve(_siding('brick', (32.0, 32.0), '#ffffff'))
    assert br['stochastic'] is True and br['lap'] == (0.0, 0.0, 0.0, 0.0)
    assert pm.resolve({'key': 'concrete:#888888', 'base': '#888888', 'tile': (72, 72)})['lap'] == (0.0, 0.0, 0.0, 0.0)
    from denngl_passes.base import MaterialBinder
    class _T:
        stochastic_tiling = True
    u = MaterialBinder.uniforms(m, _T(), 0)
    assert u['u_lap'] == m['lap'] and u['u_stochastic'] == 0.0
    assert MaterialBinder.uniforms(br, _T(), 0)['u_lap'] == (0.0, 0.0, 0.0, 0.0)


def test_r8_pbr_lap_shader_wired_and_streaks_cut():
    import pbr_materials as pm
    p = _src('shaders/pbr.frag.glsl')
    assert 'uniform vec4 u_lap;' in p and 'u_lap.w > 0.5 && u_lap.x > 0.0 && !bad_f(u_lap.x + u_lap.y + u_lap.z)' in p
    assert 'float c = v_uv.y * min(u_lap.x, 4096.0);' in p          # courses along v = world up
    assert 'v_uv.x * min(u_lap.x' not in p
    assert _define(p, 'LAP_STREAK') == pytest.approx(pm.LAP_STREAK) and 0.0 <= pm.LAP_STREAK <= 0.4
    assert 'mix(1.0, LAP_STREAK, lap_k)' in p
    assert p.index('float lap_k = 0.0;') < p.index('if (u_weather > 0.0)')
    assert 0.05 <= _define(p, 'LAP_SHADOW_W') <= 0.3


def _wall_rows(q, mat='wall_ext', tile=(48.0, 48.0)):
    import scene3d
    n = scene3d._normal(q)
    b = scene3d._Bucket()
    scene3d._emit(b, q, n, tile, mat)
    return np.asarray(b.rows, 'f8')


def _walls():
    """N / S / E / W walls, a 30 deg wall, and both gable ends of a 6/12 roof (model space, z up)."""
    out = {}
    L, Hh = 240.0, 216.0
    out['south'] = [(0, 0, 0), (L, 0, 0), (L, 0, Hh), (0, 0, Hh)]
    out['north'] = [(L, 180, 0), (0, 180, 0), (0, 180, Hh), (L, 180, Hh)]
    out['east'] = [(L, 0, 0), (L, 180, 0), (L, 180, Hh), (L, 0, Hh)]
    out['west'] = [(0, 180, 0), (0, 0, 0), (0, 0, Hh), (0, 180, Hh)]
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    out['30deg'] = [(0, 0, 0), (L * c, L * s, 0), (L * c, L * s, Hh), (0, 0, Hh)]
    out['gable_e'] = [(L, 0, Hh), (L, 180, Hh), (L, 90, Hh + 45)]
    out['gable_w'] = [(0, 180, Hh), (0, 0, Hh), (0, 90, Hh + 45)]
    return out


@pytest.mark.parametrize('name', sorted(_walls()))
@pytest.mark.parametrize('mat', ['wall_ext', 'gable'])
def test_r8_lap_courses_run_along_world_up_on_every_wall(name, mat):
    """The lap pattern (u_lap course c = v * courses) varies along world up only: on every wall
    orientation and gable end, v grows with height (1 / tile[1] per inch, both faces) and u has
    no up component, so laps are horizontal and never turn into vertical stripes."""
    import pbr_materials as pm
    tile = (48.0, 48.0)
    rows = _wall_rows(_walls()[name], mat, tile)
    n_courses = pm.lap_params('lap:4:bottom', tile)[0]
    up = rows[:, 1]                                     # Quick frame: y = model z = up
    for r in rows:
        assert abs(r[9]) < 1e-9                         # tangent (u) has no up component
        # binormal (v) is world up on a vertical face, i.e. along +v (normal-map v axis); the
        # reflected plan -> world map makes (n, t, b) left-handed, which the shader's sign test carries
        assert r[12] > 0.999
        assert abs(np.dot(np.cross(r[3:6], r[8:11]), r[11:14])) > 0.999
    # v is an affine function of height alone: dv/dup = 1 / tile[1]
    A = np.c_[up, np.ones_like(up)]
    coef, res, *_ = np.linalg.lstsq(A, rows[:, 7], rcond=None)
    assert coef[0] == pytest.approx(1.0 / tile[1], rel=1e-9)
    assert np.allclose(A @ coef, rows[:, 7], atol=1e-9)
    # one course per exposure (4 in) of height, on the front and the back face
    c = rows[:, 7] * n_courses
    assert np.ptp(c) == pytest.approx(np.ptp(up) / 4.0, rel=1e-9)
    # moving along the wall (constant height) never changes the course
    lo = rows[np.isclose(up, up.min())]
    assert np.ptp(lo[:, 7]) < 1e-9


def test_r8_lap_material_on_real_siding_spec():
    """The app's own siding spec (scene3d.MaterialResolver) resolves to aligned laps."""
    import scene3d
    import viewer3d as v3
    mr = scene3d.MaterialResolver({})
    sid = v3.SIDING_BY_ID[v3.DEFAULT_SIDING]
    key = 'siding:%s:#dfe7ee' % sid['id']
    import pbr_materials as pm
    m = pm.resolve(mr.spec(key))
    if (sid.get('kind') or 'lap') in pm.LAP_SIDING:
        assert m['lap'][3] == 1.0 and m['stochastic'] is False
        e = float(sid.get('exposure', 4.0) or 4.0)
        assert m['lap'][0] * e == pytest.approx(mr.spec(key).tile[1], rel=1e-6)   # r9: one course per exposure
