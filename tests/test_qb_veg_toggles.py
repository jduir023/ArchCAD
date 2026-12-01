"""QB-15x owner switches (veg_lib.toggles): 'Foliage' and 'Yard props' in the 3D window's View
menu.  CPU-only; the app's QSettings are the isolated INI ones (tests/_iso_settings.py)."""
from __future__ import annotations

import hashlib
from types import SimpleNamespace as NS

import numpy as np
import pytest

import tests.test_cq_rend_general as G

FT = 12.0
CASES = ['gen:lshape', 'gen:house_garage', 'gen:oddangle', 'gen:twostory',
         'fixture:test_data/wren-test-house-20261127.acad']
_LOADED = {}


@pytest.fixture(autouse=True)
def _switches_on():
    from denngl_passes.veg_lib import toggles
    toggles._reset_for_tests()
    yield
    toggles.set_foliage_enabled(True, save=False)
    toggles.set_yard_props_enabled(True, save=False)
    toggles._reset_for_tests()
    from tests._qb_qt import flush_deletes
    flush_deletes()        # retired estimator rows / closed windows (QB-15x14 widget leak)


def _plan(case):
    if case not in _LOADED:
        faces, opts = G.load_plan(case)
        _LOADED[case] = (faces, opts, G.denngl_scene(faces, opts))
    return _LOADED[case]


def _sites(case):
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.breakup import site_from_spec
    _f, _o, sc = _plan(case)
    return site_from_scene(sc), site_from_spec(sc.scatter[0]), sc


def _h(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def _snapshot(case, tier='high'):
    from denngl_passes.veg_lib.common import veg_tier
    from denngl_passes.veg_lib.scatter import place
    from denngl_passes.veg_lib.lot import build_props, place_decals
    from denngl_passes.veg_lib import breakup
    site, spec_site, _sc = _sites(case)
    vt = veg_tier(tier)
    inst = place(site, vt) if vt['veg_plants'] else np.zeros((0, 9), 'f4')
    verts, where = build_props(site, vt)
    mask, rect = breakup.mask_for(spec_site)
    dec = place_decals(site, vt)
    return {'inst': _h(inst), 'n_inst': len(inst), 'props': _h(verts), 'where': sorted(where),
            'decals': _h(dec), 'n_decals': len(dec), 'mask': _h(mask), 'mask_arr': mask, 'rect': rect}


def test_qb_veg_toggles_default_on_api_and_generation():
    from denngl_passes.veg_lib import toggles
    from denngl_passes.veg_lib.common import veg_tier
    assert toggles.foliage_enabled() and toggles.yard_props_enabled()
    assert toggles.state() == (True, True)
    g0 = toggles.generation()
    assert toggles.set_foliage_enabled(False, save=False) is False
    assert toggles.generation() == g0 + 1
    toggles.set_foliage_enabled(False, save=False)            # no change: no bump
    assert toggles.generation() == g0 + 1
    vt = veg_tier('ultra')
    assert not vt['veg_plants'] and vt['veg_max_plants'] == 0 and not vt['veg_shadows']
    assert vt['veg_shadows_tier'] and vt['decals_on'] and vt['grass_breakup']
    toggles.set_yard_props_enabled(False, save=False)
    vt = veg_tier('ultra')
    assert not vt['decals_on'] and vt['decal_max'] == 0 and vt['props_on']
    assert vt['atmos_height_fog'] and vt['grass_breakup']     # fog / grass never switched


def test_qb_veg_toggles_persist_in_isolated_qsettings_not_acad():
    from PySide6.QtCore import QSettings
    from denngl_passes.veg_lib import toggles
    G._app()
    assert QSettings().format() == QSettings.Format.IniFormat        # isolated INI, never HKCU
    toggles.set_foliage_enabled(False)
    toggles.set_yard_props_enabled(False)
    assert QSettings().value(toggles.KEYS['foliage']) in (False, 'false')
    toggles._reset_for_tests()                                 # a new session reads them back
    assert toggles.state() == (False, False)
    toggles.set_foliage_enabled(True)
    toggles.set_yard_props_enabled(True)
    toggles._reset_for_tests()
    assert toggles.state() == (True, True)
    QSettings().remove(toggles.KEYS['foliage'])
    QSettings().remove(toggles.KEYS['yard_props'])
    toggles._reset_for_tests()
    assert toggles.state() == (True, True)                     # missing keys: default ON


@pytest.mark.parametrize('case', CASES)
def test_qb_veg_toggles_on_off_on_is_identical(case):
    from denngl_passes.veg_lib import toggles
    on = _snapshot(case)
    assert on['n_inst'] > 0
    toggles.set_foliage_enabled(False, save=False)
    off = _snapshot(case)
    assert off['n_inst'] == 0 and 'beds' not in off['where'] and 'accents' not in off['where']
    assert ('drive' in on['where']) == ('drive' in off['where'])      # paving stays
    for k in ('ac', 'mailbox', 'trash', 'dish'):
        assert (k in on['where']) == (k in off['where'])              # props stay
    if 'beds' in on['where']:
        assert off['mask'] != on['mask']
        # grass grows back where the mulch was: less bare dirt
        assert off['mask_arr'][..., 0].astype(int).sum() < on['mask_arr'][..., 0].astype(int).sum()
    toggles.set_foliage_enabled(True, save=False)
    toggles.set_yard_props_enabled(False, save=False)
    yp = _snapshot(case)
    assert yp['inst'] == on['inst']                                    # plants unchanged
    assert not {'ac', 'mailbox', 'trash', 'dish', 'pole', 'service_drop'} & set(yp['where'])
    assert yp['n_decals'] == 0 and ('beds' in yp['where']) == ('beds' in on['where'])
    toggles.set_yard_props_enabled(True, save=False)
    back = _snapshot(case)
    for k in ('inst', 'props', 'where', 'decals', 'mask', 'rect'):
        assert back[k] == on[k], k


def test_qb_veg_toggles_grass_blades_regrow_in_beds_and_restore():
    from denngl_passes.veg_lib import toggles, breakup
    from denngl_passes.grass_scatter import scatter_grass
    from denngl_passes import frame_view
    _s, _ss, sc = _sites('gen:lshape')
    spec = sc.scatter[0]
    g, _ch = scatter_grass(spec, density_scale=0.25)
    k_on = frame_view._veg_switches()
    a = breakup.apply(g, spec)
    toggles.set_foliage_enabled(False, save=False)
    assert frame_view._veg_switches() != k_on                         # CP's grass field re-keys
    b = breakup.apply(g, spec)
    assert (b[:, 4] > 0).sum() > (a[:, 4] > 0).sum()                  # blades back in the beds
    toggles.set_foliage_enabled(True, save=False)
    assert frame_view._veg_switches() == k_on
    assert np.array_equal(breakup.apply(g, spec), a)


def _plants_pass():
    from denngl_passes.veg_plants import VegPlantsPass, VegPrePass
    p = VegPlantsPass.__new__(VegPlantsPass)
    p._inst_key_raw = None
    p._publish_mask = lambda frame: None
    pre = VegPrePass.__new__(VegPrePass)
    pre.res = NS(_qb_veg_plants=p)
    return p, pre


def test_qb_veg_toggles_off_zero_draws_zero_casters_and_shadow_rekey():
    from denngl_passes.veg_lib import toggles
    from denngl_passes.shadow_csm import ShadowCSMPass
    p, pre = _plants_pass()
    calls = []
    p.instances = lambda frame: calls.append(1) or (None, None, np.zeros((0, 9), 'f4'))
    sh = ShadowCSMPass.__new__(ShadowCSMPass)
    sh._extra, sh._extra_bad = [], set()
    T = {'shadow_casters_extra': sh._extra}
    frame = NS(tier='high', targets=T)
    pre._run(frame)
    assert any(getattr(c, '__self__', None) is p for c in sh._extra)
    _cbs, rev_on = sh._extra_casters(T)
    toggles.set_foliage_enabled(False, save=False)
    calls.clear()
    pre._run(frame)                                                    # still registered (0-cost)
    cbs, rev_off = sh._extra_casters(T)
    assert rev_off != rev_on                                           # shadow cache invalidated now
    assert cbs and sum(int(cb(frame, np.eye(4)) or 0) for cb in cbs) == 0      # zero extra casters
    p._run(frame)
    assert T['veg_drawn'] == {'near': 0, 'far': 0, 'draws': 0} and not calls   # zero veg draws, no CPU
    toggles.set_foliage_enabled(True, save=False)
    pre._run(frame)
    _cbs, rev_back = sh._extra_casters(T)
    assert rev_back != rev_off


def test_qb_veg_toggles_pick_and_takeoff_unaffected():
    from scene3d import cpu_pick
    from estimator import EstimatorSettings, MaterialEstimator
    from tests._general_plans import plan_items
    from denngl_passes.veg_lib import toggles
    _f, _o, sc = _plan('gen:lshape')
    lo = np.min([m.bmin for m in sc.meshes], 0)
    hi = np.max([m.bmax for m in sc.meshes], 0)
    c = (lo + hi) / 2
    cam = {'az': 0.85, 'el': 0.36, 'center': np.array([c[0], -c[2], 60.0]), 'scale': 0.7,
           'dist': 1500.0, 'panx': 0.0, 'pany': 0.0, 'proj': 'persp', 'fov': 1.0}

    def picks():
        out = []
        for x in range(20, 640, 60):
            for y in range(20, 360, 60):
                r = cpu_pick(sc, cam, 640, 360, x, y) or {}
                out.append((r.get('hit'), r.get('uid'), r.get('part'), r.get('material')))
        return out

    def takeoff():
        return repr(MaterialEstimator().run([dict(i) for i in plan_items('lshape')], EstimatorSettings()))
    p0, t0 = picks(), takeoff()
    assert any(h for h, *_r in p0)
    toggles.set_foliage_enabled(False, save=False)
    toggles.set_yard_props_enabled(False, save=False)
    assert picks() == p0 and takeoff() == t0
    toggles.set_foliage_enabled(True, save=False)
    toggles.set_yard_props_enabled(True, save=False)
    assert picks() == p0 and takeoff() == t0


def test_qb_veg_toggles_view_menu_items():
    """Viewer3DDialog's View menu carries 'Foliage' and 'Yard props' (checkable, live state)."""
    import inspect
    import viewer3d
    src = inspect.getsource(viewer3d.Viewer3DDialog._build_menu)
    assert "'Foliage'" in src and "'Yard props'" in src
    assert 'set_foliage_enabled' in src and 'set_yard_props_enabled' in src
