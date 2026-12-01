"""CP round 4 (tasks 9.1-9.4): look options, tier toggles and pass order (no GL)."""
from __future__ import annotations

import math

from denngl_passes import PASS_ORDER, PROGRAMS, tiers
from denngl_passes.look import LOOK_DEFAULTS, look_options


class _V:
    pass


def _gpu(d):
    v = _V()
    v._denngl_look = d
    g = _V()
    g.view = v
    return g


def test_contact_tier_toggle():
    assert not tiers.TIERS['low'].contact_shadows
    for n in ('medium', 'high', 'ultra'):
        t = tiers.TIERS[n]
        assert t.contact_shadows and t.contact_steps >= 8 and t.contact_len_in > 0
        assert tiers.shader_defines(t)['CONTACT_STEPS'] == t.contact_steps
    assert tiers.shader_defines(tiers.TIERS['low'])['CONTACT_STEPS'] >= 1   # still compiles


def test_contact_pass_after_resolve_before_ssr():
    names = [c.__name__ for c in PASS_ORDER]
    i = names.index('ContactShadowPass')
    assert names[i - 1] == 'ResolvePass' or names.index('ResolvePass') < i
    assert i < names.index('SSRPass') and i < names.index('GlassPass')
    assert 'contact' in PROGRAMS


def test_look_options_defaults_and_priority():
    assert look_options() == LOOK_DEFAULTS
    o = look_options({'look': {'contact': 'off', 'bogus': 1}}, _gpu({'contact': True}))
    assert o['contact'] is False and 'bogus' not in o
    o = look_options({}, _gpu({'contact': 0}))
    assert o['contact'] is False


def test_film_tier_toggle_off_on_low():
    assert tiers.TIERS['low'].film_grain == 0.0 and tiers.TIERS['low'].vignette == 0.0
    for n in ('medium', 'high', 'ultra'):
        t = tiers.TIERS[n]
        assert 0.0 < t.film_grain <= 0.02 and 0.0 < t.vignette <= 0.2      # subtle


def test_exposure_compensation_is_clamped():
    assert look_options({'look': {'ev': 9}})['ev'] == 4.0
    assert look_options({'look': {'ev': '-12'}})['ev'] == -4.0
    assert look_options({'look': {'ev': float('nan')}})['ev'] == 0.0
    assert look_options({'look': {'ev': 'junk'}})['ev'] == 0.0
    assert look_options({'look': {'film': 'off'}})['film'] is False


# ---- task 9.3: practical lights from the plan's doors -------------------------------------------
import numpy as np  # noqa: E402

from denngl_passes import look as LK  # noqa: E402


class _M:
    def __init__(self, part, material, uid, lo, hi, verts=None, index=None):
        self.part, self.material, self.uid = part, material, uid
        self.bmin, self.bmax = tuple(lo), tuple(hi)
        self.verts = verts if verts is not None else np.zeros((0, 14), 'f4')
        self.index = index if index is not None else np.zeros(0, 'u4')
        self.pick_only = False


class _S:
    def __init__(self, meshes):
        self.meshes = meshes
        self.ground = {'z': -36.0}


def _floor(x0, z0, x1, z1, y=0.0):
    v = np.zeros((4, 14), 'f4')
    v[:, :3] = [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]
    v[:, 4] = 1.0
    return _M('floor', 'floorwood:#b9926a', -1, (x0, y, z0), (x1, y, z1), v, np.array([0, 1, 2, 0, 2, 3], 'u4'))


def _house(dx=0.0, dz=0.0, swap=False):
    """30 x 20 ft box (x 0..360, z -240..0), front wall z = 0 (outside +z), with a front door, a
    window right of it, an interior door, a 16 ft garage door on the east wall (x = 360)."""
    def P(x, y, z):
        if swap:
            x, z = -z, x
        return (x + dx, y, z + dz)

    def box(part, mat, uid, lo, hi):
        a, b = P(*lo), P(*hi)
        return _M(part, mat, uid, np.minimum(a, b), np.maximum(a, b))
    ms = []
    fl = _floor(0, -240, 360, 0)
    if swap or dx or dz:
        v = fl.verts.copy()
        v[:, :3] = [P(*q) for q in v[:, :3]]
        fl = _M('floor', fl.material, -1, v[:, :3].min(0), v[:, :3].max(0), v, fl.index)
    ms.append(fl)
    ms += [box('wall', 'siding:lap:#eeeeee', 1, (0, 0, -4), (360, 96, 4)),
           box('wall', 'siding:lap:#eeeeee', 2, (0, 0, -244), (360, 96, -236)),
           box('wall', 'siding:lap:#eeeeee', 3, (-4, 0, -240), (4, 96, 0)),
           box('wall', 'siding:lap:#eeeeee', 4, (356, 0, -240), (364, 96, 0)),
           box('wall', 'drywall:#dddddd', 5, (178, 0, -240), (182, 96, -4))]
    ms += [box('opening', 'doorpaint:#5b3a29', 10, (60, 0, -4), (96, 82, 4)),          # front door
           box('opening', 'hardware:#222222', 10, (88, 36, 2), (90, 40, 5)),
           box('opening', 'glass', 11, (106, 30, -2), (150, 80, 2)),                    # window right of it
           box('opening', 'trimpaint:#ffffff', 11, (104, 28, -4), (152, 82, 4)),
           box('opening', 'doorpaint:#ffffff', 12, (176, 0, -120), (184, 80, -88)),     # interior door
           box('opening', 'doorpaint:#ffffff', 13, (356, 0, -200), (364, 96, -8))]      # 16 ft garage door
    return _S(ms)


def _check_outside(sc, lights):
    ft = LK._floor_tris(sc)
    for p, n in lights:
        assert LK._inside_count(ft, [(p[0], p[2])], 0.0) == 0, (p, 'light inside the house')
        probe = (p[0] + 30 * n[0], p[2] + 30 * n[2])
        assert LK._inside_count(ft, [probe], 0.0) == 0, (p, n, 'normal points inside')


def test_door_lights_box_house():
    sc = _house()
    L = LK.door_lights(sc)
    _check_outside(sc, L)
    front = [p for p, n in L if n == (0.0, 0.0, 1.0)]
    east = [p for p, n in L if n == (1.0, 0.0, 0.0)]
    assert len(front) == 1 and len(east) == 2 and len(L) == 3      # no light for the interior door
    fx = front[0][0]
    assert not 104 - 4 <= fx <= 152 + 4                              # not on the window
    assert abs(fx - 78) <= 18 + 10 and 60 <= front[0][1] <= 76       # beside the door, ~5-6 ft up
    assert all(-210 <= p[2] <= 2 for p in east) and abs(east[0][2] - east[1][2]) > 192


def test_door_lights_follow_any_plan_position_and_rotation():
    base = LK.door_lights(_house())
    for dx, dz, swap in ((1200.0, -800.0, False), (0.0, 0.0, True), (-333.0, 517.0, True)):
        sc = _house(dx, dz, swap)
        L = LK.door_lights(sc)
        assert len(L) == len(base)
        _check_outside(sc, L)


def test_door_lights_cached_capped_and_fallback():
    sc = _house()
    a = LK.door_lights(sc)
    assert LK.door_lights(sc) is a                                   # cached on the scene
    many = _S([_floor(0, -240, 4000, 0)] + [
        _M('opening', 'doorpaint:#333333', 100 + i, (40 + i * 120, 0, -4), (76 + i * 120, 82, 4)) for i in range(20)])
    L = LK.door_lights(many)
    assert len(L) == LK.MAX_PLIGHTS
    nofloor = _S([m for m in _house().meshes if m.part != 'floor'])
    L = LK.door_lights(nofloor)                                      # falls back to the site centre
    assert L and all(math.isfinite(x) for p, n in L for x in p + n)
    assert LK.door_lights(None) == [] and LK.door_lights(_S([])) == []


def test_night_factor_and_modes():
    assert LK.night_factor((0.0, 0.8, 0.6)) == 0.0
    assert LK.night_factor((0.0, -0.2, 0.98)) == 1.0
    assert 0.0 < LK.night_factor((0.0, 0.09, 0.99)) < 1.0
    assert LK.night_factor((0.0, 0.8, 0.6), 'dusk') >= 0.8 and LK.night_factor((0.0, 0.8, 0.6), 'night') == 1.0
    assert LK.night_factor((float('nan'),) * 3) == 0.0
    assert LK._mode_k('off', 1.0) == 0.0 and LK._mode_k('on', 0.0) == 1.0 and LK._mode_k('auto', 0.3) == 0.3
    o = look_options()
    assert o['lights'] == 'auto' and o['window_glow'] == 'auto'


def test_practical_uniforms():
    L = LK.door_lights(_house())
    off = LK.practical_uniforms(L, 0.0)
    assert off['u_pl_count'] == 0 and off['u_pl_pos'].shape == (LK.MAX_PLIGHTS, 4)
    on = LK.practical_uniforms(L + [((float('nan'), 0.0, 0.0), (0.0, 0.0, 1.0))], 1.0)
    assert on['u_pl_count'] == len(L)                                # the NaN light is dropped
    assert np.isfinite(on['u_pl_pos']).all() and all(math.isfinite(c) and c > 0 for c in on['u_pl_color'])


def test_practical_pass_and_program_registered():
    names = [c.__name__ for c in PASS_ORDER]
    assert names.index('GrassPass') < names.index('PracticalLightPass') < names.index('SkyBackgroundPass')
    assert 'plight' in PROGRAMS


# ---- task 9.4: wetness ----------------------------------------------------------------------------
def test_wet_option_and_material_classes():
    import pbr_materials as pm
    from denngl_passes.base import MaterialBinder
    assert look_options()['wet'] == 0.0                              # off by default
    assert look_options({'look': {'wet': 3}})['wet'] == 1.0
    assert look_options({'look': {'wet': float('nan')}})['wet'] == 0.0
    drive = pm.resolve({'key': 'concrete:#9a9a9a', 'base': '#9a9a9a'})
    roof = pm.resolve({'key': 'shingle:#555555', 'base': '#555555'})
    wall = pm.resolve({'key': 'siding:lap4:#eeeeee', 'base': '#eeeeee', 'albedo': 'lap:x'})
    assert drive['wet'] >= 0.9 and 0.5 <= roof['wet'] and wall['wet'] < roof['wet']
    assert drive['wet_pool'] == 1.0 and roof['wet_pool'] == 0.0 and wall['wet_pool'] == 0.0   # r5: puddles by pool amount
    u = MaterialBinder.uniforms(drive, tiers.TIERS['high'], 0)
    assert u['u_wet_k'] == drive['wet']


# ---- QB round-7 asks ----------------------------------------------------------------------------
def test_qb_veg_switches_hook_in_grass_keys():
    """QB bb2a2b5: the owner's Foliage / Yard props switches are part of the grass / card keys."""
    import inspect
    from denngl_passes import frame_view as fvm
    s = fvm._veg_switches()
    assert s is None or isinstance(s, (tuple, dict, frozenset, str, int, bool))
    src = inspect.getsource(fvm.adapt)
    assert 'tier.name, _veg_switches())' in src and src.count('_veg_switches()') == 2


def test_warm_horizon_constants_named_and_fed(monkeypatch):
    """QB round 7: sky_ibl owns the warm-horizon numbers (QB's haze imports them); the GLSL takes
    them as WARM_HORIZON_* defines and the IBL bake hash follows them."""
    import os
    from denngl_passes import sky_ibl, ibl_cache
    from denngl_passes.frame_view import SHADER_DIR
    assert (sky_ibl.WARM_HORIZON_STRENGTH, sky_ibl.WARM_HORIZON_BASE, sky_ibl.WARM_HORIZON_TOWARD,
            sky_ibl.WARM_HORIZON_FALLOFF) == (0.4, 0.7, 0.3, 0.1)
    for t in tiers.TIERS.values():
        d = tiers.shader_defines(t)
        assert d['WARM_HORIZON_STRENGTH'] == '0.4' and d['WARM_HORIZON_FALLOFF'] == '0.1'
        assert d['WARM_HORIZON_BASE'] == '0.7' and d['WARM_HORIZON_TOWARD'] == '0.3'
    src = open(os.path.join(SHADER_DIR, 'sky_model.glsl'), encoding='utf-8').read()
    assert 'WARM_HORIZON_STRENGTH * exp(' in src and '0.4 * exp(' not in src
    # numpy twin: full strength at the horizon toward the sun, 1/e one falloff up
    assert abs(sky_ibl.warm_horizon_weight(0.0, 1.0) - 0.4) < 1e-12
    assert abs(sky_ibl.warm_horizon_weight(0.1, 0.0) - 0.4 * 0.7 / np.e) < 1e-12
    assert sky_ibl.warm_horizon_weight(-1.0, -1.0) == 0.4 * 0.7
    h0 = ibl_cache.version_hash()
    monkeypatch.setattr(sky_ibl, 'WARM_HORIZON_STRENGTH', 0.5)
    assert ibl_cache.version_hash() != h0                       # a retune never reads an old bake
    monkeypatch.setattr(sky_ibl, 'WARM_HORIZON_FALLOFF', float('nan'))
    assert sky_ibl.warm_horizon_defines()['WARM_HORIZON_FALLOFF'] == repr(1e-4)
