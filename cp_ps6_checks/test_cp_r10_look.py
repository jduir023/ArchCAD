"""CP round 10: the eye-level horizon was a flat, empty plane.  The sky pass now draws a ring of distant
tree lines / a low ridge just above the horizon (shaders/horizon.glsl, background only), lit by the sky
dome + sun and hazed toward the sky by distance (aerial perspective per sky: day / dusk / wet); the ground
quad's fog fade starts later so the lawn runs on toward it.  gen:twostory's dusk house read brighter than
by day: the dusk facade fill is now weaker on walls facing away from the low sun (look.facade_away), the
fill strength stays FACADE_FILL 3.0.  Unit checks + GL NaN guards (GL on Windows only with CP_GL_TESTS=1)."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from denngl_passes import look as LK  # noqa: E402
from denngl_passes import sky_ibl as SK  # noqa: E402

NAN = float('nan')
BAD = (NAN, float('inf'), -float('inf'), None, 'x')


def _src(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def _define(src, name):
    line = next(l for l in src.splitlines() if l.startswith('#define ' + name + ' '))
    return line.split(None, 2)[2].split('//')[0].strip()


# ---- (1) distant horizon ring + aerial perspective ---------------------------------------------

def test_r10_horizon_ring_per_sky():
    day, dusk, wet = LK.horizon_ring('', 0.0, 0.0), LK.horizon_ring('dusk', 0.0, 1.0), LK.horizon_ring('overcast', 1.0, 0.0)
    for u in (day, dusk, wet):
        assert len(u) == 4 and all(math.isfinite(x) for x in u) and u[0] == 1.0
        assert u[2] == pytest.approx(LK.HORIZON_HEIGHT) and u[3] == LK.HORIZON_SEED
    assert day[1] == pytest.approx(LK.HORIZON_HAZE)
    assert dusk[1] == pytest.approx(LK.HORIZON_HAZE_DUSK)
    assert wet[1] == pytest.approx(LK.HORIZON_HAZE_WET)
    assert day[1] < dusk[1] < wet[1]                              # thicker air at dusk, thickest after rain
    assert LK.horizon_ring('dusk', 0.0, 0.0)[1] == pytest.approx(LK.HORIZON_HAZE_DUSK)   # the dusk sky alone
    half = LK.horizon_ring('', 0.5, 0.0)[1]
    assert day[1] < half < wet[1]
    assert 1.0 <= LK.HORIZON_HEIGHT <= 4.0 and 0.0 < LK.HORIZON_HAZE < LK.HORIZON_HAZE_WET <= 1.0


def test_r10_horizon_ring_off_knobs_and_bad_inputs():
    assert LK.horizon_ring('', 0.0, 0.0, {'horizon': False}) == (0.0, 0.0, 1.0, 0.0)
    lk = LK.look_options({'look': {'horizon': 'off'}})
    assert LK.horizon_ring('', 0.0, 0.0, lk)[0] == 0.0
    assert LK.horizon_ring('', 0.0, 0.0, {'horizon_haze_k': 0.3})[1] == pytest.approx(0.3)
    assert LK.horizon_ring('', 0.0, 0.0, {'horizon_height_k': 3.0})[2] == pytest.approx(3.0)
    assert LK.horizon_ring('', 0.0, 0.0, {'horizon_height_k': 99.0})[2] == pytest.approx(4.0)
    for b in BAD:
        for u in (LK.horizon_ring(b, b, b), LK.horizon_ring('', 0.0, 0.0, {'horizon_haze_k': b, 'horizon_height_k': b})):
            assert all(math.isfinite(x) for x in u)
    lo = LK.look_options({'look': {'horizon_haze_k': 'nan', 'horizon_height_k': '-3', 'facade_away_k': '7'}})
    assert lo['horizon_haze_k'] == 0.0 and lo['horizon_height_k'] == 0.0 and lo['facade_away_k'] == 1.0


def test_r10_horizon_uniform_sanitised():
    assert SK.horizon_uniform({}) == (0.0, 0.0, 1.0, 0.0)
    assert SK.horizon_uniform(None) == (0.0, 0.0, 1.0, 0.0)
    assert SK.horizon_uniform({'horizon': LK.horizon_ring('', 0, 0)}) == LK.horizon_ring('', 0, 0)
    for z in ((NAN, 0.1, 1.0, 0.0), (1.0, float('inf'), 1.0, 0.0), (1.0, 0.1), 'abc', 5, (None, 1, 1, 1)):
        assert SK.horizon_uniform({'horizon': z}) == (0.0, 0.0, 1.0, 0.0), z
    u = SK.horizon_uniform({'horizon': (9.0, 99.0, -4.0, 1e9)})
    assert u == (1.0, 4.0, 0.0, 1000.0)


def test_r10_horizon_wired_into_the_sky_pass_only():
    sky = _src('shaders/sky.frag.glsl')
    assert '#include "horizon.glsl"' in sky and 'horizon_apply(c, dir, aa_y, ring)' in sky
    assert sky.index('fwidth(dir.y)') < sky.index('horizon_apply(')            # AA taken in uniform control flow
    assert sky.index('horizon_apply(') < sky.index('u_fog_color, saturate(')    # before the horizon haze line
    hz = _src('shaders/horizon.glsl')
    assert 'bad_v(u_horizon)' in hz and 'hdr_safe(mix(c, o, on))' in hz and 'clamp(u_horizon.y, 0.0, 4.0)' in hz
    assert 'sampler' not in hz and 'texture(' not in hz                         # procedural: no new texture / asset
    # not in the IBL bake / reflections: only sky.frag includes it
    for f in (ROOT / 'shaders').glob('*.glsl'):
        if f.name not in ('sky.frag.glsl', 'horizon.glsl'):
            assert 'horizon.glsl' not in f.read_text(encoding='utf-8'), f.name
    py = _src('denngl_passes/sky_ibl.py')
    assert "set_all(prog, {'u_horizon': horizon_uniform(sky)})" in py
    key = py[py.index('key = (t.env_size'):py.index('if key != self._key')]
    assert 'horizon' not in key                                                 # the bake key ignores it
    fv = _src('denngl_passes/frame_view.py')
    assert "horizon=horizon_ring(getattr(frame, 'sky', ''), fv.look.get('wet', 0.0), fv.night_k, fv.look)" in fv
    assert float(_define(hz, 'HORIZON_TOP')) <= 0.05 and float(_define(hz, 'HORIZON_FOG_EASE')) <= 1.0


def test_r10_assets_md_lists_the_horizon_as_procedural():
    md = _src('assets/ASSETS.md')
    assert '`proc:horizon_ring`' in md and 'no texture files' in md[md.index('proc:horizon_ring'):][:400]


def test_r10_ground_fade_starts_later_and_still_clears_the_lawn():
    pbr = _src('shaders/pbr.frag.glsl')
    st = float(_define(pbr, 'GROUND_FADE_START'))
    assert 0.45 < st < 0.95
    assert 'smoothstep(GROUND_FADE_START * u_ground_fade.z, 0.95 * u_ground_fade.z, r)' in pbr


# ---- (2) twostory dusk under day: directional facade fill --------------------------------------

def test_r10_facade_fill_stays_3_and_facade_away():
    assert LK.FACADE_FILL == 3.0 and LK.facade_fill(1.0) == pytest.approx(3.0)
    assert 0.2 <= LK.FACADE_AWAY < 1.0
    assert LK.facade_away(0.0) == 0.0                                           # daylight: no cut (fill is 0 anyway)
    assert LK.facade_away(1.0) == pytest.approx(LK.FACADE_AWAY)
    assert LK.facade_away(0.4) == pytest.approx(LK.FACADE_AWAY)
    assert LK.facade_away(1.0, {'facade_fill': False}) == 0.0
    assert LK.facade_away(1.0, {'facade_away_k': 0.8}) == pytest.approx(0.8)
    assert LK.facade_away(1.0, {'facade_away_k': 5.0}) == pytest.approx(1.0)
    for b in BAD:
        v = LK.facade_away(b)
        assert math.isfinite(v) and v == 0.0
        assert LK.facade_away(1.0, {'facade_away_k': b}) == pytest.approx(LK.FACADE_AWAY)


def test_r10_facade_away_wired():
    pbr = _src('shaders/pbr.frag.glsl')
    assert 'uniform float u_facade_away;' in pbr and '* min(u_facade_fill, 8.0) * wall * away;' in pbr
    assert 'float away = facade_away_mul(Ng, u_sun_dir, u_facade_away);' in pbr      # helper, so the r8 fill block stays brace-free
    assert 'if (!(k > 0.0) || bad_f(k)) return 1.0;' in pbr and 'bad_v(lh)) return 1.0;' in pbr
    py = _src('denngl_passes/pbr.py')
    assert "set_all(p, {'u_facade_away': facade_away(getattr(frame, 'night_k', 0.0), getattr(frame, 'look', None))})" in py


# ---- GL: shaders on a real context -------------------------------------------------------------

from test_cp_nan_guard import ctx, _set, _run, _finite, _persp, _r8_pbr, _pbr_floor, W, H  # noqa: E402,F401


def _sky(ctx):
    from denngl_passes import PROGRAMS, tiers
    from denngl_passes.frame_view import shader_source
    vs, fs = PROGRAMS['sky']
    defs = tiers.shader_defines(tiers.TIERS['high'])
    return ctx.program(vertex_shader=shader_source(vs, defs), fragment_shader=shader_source(fs, defs))


def _sky_view(ps, up=0.008, sun=(0.25, 0.64, 0.72), sunc=(3.0, 2.9, 2.7), grey=(1.0, 1.0, 1.0, 0.0), fov=8.0):
    from denngl_passes.frame_view import look_at
    P = _persp(fov=fov)
    eye = (0.0, 66.0, 0.0)
    view = look_at(eye, (1000.0, 66.0 + 1000.0 * up, 300.0)).astype('f8')
    s = np.asarray(sun, 'f8'); s = s / np.linalg.norm(s)
    _set(ps, u_inv_view_proj=np.linalg.inv(P @ view), u_cam_pos=eye, u_fog_density=1e-5, u_fog_color=(0.7, 0.75, 0.8),
         u_sky_mode=0, u_sun_dir=tuple(s), u_sun_color=sunc, u_turbidity=2.6, u_sky_intensity=0.55,
         u_sky_zenith=(1.0, 1.0, 1.0, 0.0), u_sky_grey=grey, u_sky_bg=(1.0, 0.0, 1.0, 0.0))


def test_r10_gl_horizon_ring_adds_depth_and_is_finite(ctx):
    """The ring darkens a band at the horizon with azimuth variation (silhouettes), leaves the sky well
    above it alone, wet haze lowers its contrast; hostile u_horizon / sun values stay finite."""
    ps = _sky(ctx)
    _sky_view(ps)
    _set(ps, u_horizon=(0.0, 0.0, 1.0, 0.0))
    off = _run(ctx, ps)[..., :3]
    _set(ps, u_horizon=LK.horizon_ring('', 0.0, 0.0))
    on = _run(ctx, ps)[..., :3]
    _finite(on, 0.0, 60000.0)
    lum = lambda a: a @ np.array([0.2126, 0.7152, 0.0722])
    d = lum(off) - lum(on)
    rows = np.nonzero(np.abs(d).mean(1) > 1e-4)[0]
    assert rows.size > 3                                                        # a band, not one line
    assert d[rows].mean() > 0.0                                                 # darker than the sky behind
    assert lum(on)[rows].mean(1).std() >= 0.0 and lum(on)[rows[0]:rows[-1] + 1].std(1).max() > lum(off)[rows[0]:rows[-1] + 1].std(1).max()
    # the sky high above the horizon is untouched
    _sky_view(ps, up=0.3, fov=20.0)
    _set(ps, u_horizon=(0.0, 0.0, 1.0, 0.0)); hi0 = _run(ctx, ps)[..., :3]
    _set(ps, u_horizon=LK.horizon_ring('', 0.0, 0.0)); hi1 = _run(ctx, ps)[..., :3]
    assert np.allclose(hi0, hi1, rtol=1e-5, atol=1e-6)
    # wet: thicker haze -> less contrast against the sky
    _sky_view(ps)
    _set(ps, u_horizon=LK.horizon_ring('', 1.0, 0.0)); wet = _run(ctx, ps)[..., :3]
    dw = lum(off) - lum(wet)
    assert dw[rows].mean() < d[rows].mean()
    nan, inf = float('nan'), float('inf')
    for z in ((nan, 0.1, 1.0, 0.0), (1.0, nan, 1.0, 0.0), (1.0, 0.1, inf, 0.0), (1.0, 0.1, 1.0, -inf), (1e30, 1e30, 1e30, 1e30),
              (-5.0, -5.0, -5.0, -5.0), (1.0, -1.0, 4.0, 7.0), (1.0, 0.1, 1e-30, 0.0)):
        _set(ps, u_horizon=z)
        _finite(_run(ctx, ps)[..., :3], 0.0, 60000.0)
    _set(ps, u_horizon=LK.horizon_ring('', 0.0, 0.0))
    for sd, sc in (((nan, 0.5, 0.5), (1.0, 1.0, 1.0)), ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)), ((0.2, 0.6, 0.7), (nan, inf, -inf)),
                   ((0.2, -0.6, 0.7), (1e30, 1e30, 1e30))):
        _set(ps, u_sun_dir=sd, u_sun_color=sc)
        _finite(_run(ctx, ps)[..., :3], 0.0, 60000.0)
    ps.release()


def test_r10_gl_facade_away_cuts_the_fill_on_walls_facing_away(ctx):
    """u_facade_away: the dusk facade fill on a wall facing away from the sun is cut to about that share;
    facing the sun it is unchanged; off (0) = r9; hostile values finite."""
    p, keep, wall, floor, ibo = _r8_pbr(ctx)
    _set(p, u_ibl_intensity=1.0, u_base_color=(0.83, 0.80, 0.73))

    def shot(sun, fill, away):
        _set(p, u_sun_dir=sun, u_facade_fill=fill, u_facade_away=away)
        a = _pbr_floor(ctx, p, wall, ibo)[0]
        m = a[..., 3] > 0.5
        return a[m, :3].mean()
    toward, away_s = (0.3, 0.6, 0.5), (0.3, 0.6, -0.5)                         # wall normal +z
    base_t, base_a = shot(toward, 0.0, 0.0), shot(away_s, 0.0, 0.0)
    ft_off, fa_off = shot(toward, 3.0, 0.0) - base_t, shot(away_s, 3.0, 0.0) - base_a
    ft_on, fa_on = shot(toward, 3.0, LK.FACADE_AWAY) - base_t, shot(away_s, 3.0, LK.FACADE_AWAY) - base_a
    assert ft_off > 0 and fa_off > 0
    assert ft_on == pytest.approx(ft_off, rel=0.03)                             # facing the sun: full fill
    assert fa_on == pytest.approx(fa_off * LK.FACADE_AWAY, rel=0.08)             # facing away: FACADE_AWAY of it
    for bad in (float('nan'), float('inf'), -float('inf'), 1e30, -5.0):
        _set(p, u_sun_dir=away_s, u_facade_fill=3.0, u_facade_away=bad)
        _finite(_pbr_floor(ctx, p, wall, ibo)[0][..., :3], 0.0, 60000.0)
    for sd in ((0.0, 1.0, 0.0), (float('nan'), 0.5, 0.5), (0.0, 0.0, 0.0)):
        _set(p, u_sun_dir=sd, u_facade_fill=3.0, u_facade_away=LK.FACADE_AWAY)
        _finite(_pbr_floor(ctx, p, wall, ibo)[0][..., :3], 0.0, 60000.0)
    for x in keep + [wall, floor, ibo]:
        x.release()