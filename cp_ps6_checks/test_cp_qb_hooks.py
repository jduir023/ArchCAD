"""CP: hooks QB's qb-rend-veg plug-ins need (bf4ed0b PROPOSE_TO_CP.md).  Offscreen, no GL."""
import inspect
import logging
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import denngl_passes as dp  # noqa: E402
from denngl_passes import tiers, plugins, base, grass, shadow_csm  # noqa: E402


class _U:
    def __init__(self):
        self.value = None


class _Prog(dict):
    """Fake moderngl Program: iterates member names, prog[name].value is settable."""
    def __init__(self, names):
        super().__init__({n: _U() for n in names})

    def __iter__(self):
        return iter(self.keys())


class _Tex:
    def __init__(self):
        self.units = []

    def use(self, location=0):
        self.units.append(location)


# -- 3. bloom is QB's --------------------------------------------------------------------
def test_cp_bloom_off_on_every_tier():
    assert all(t.bloom is False for t in tiers.TIERS.values())
    from denngl_passes.tonemap import TonemapPass
    tp = TonemapPass()
    assert tp.bloom == [] and hasattr(tp, '_bloom_chain')       # chain only built behind Tier.bloom
    src = inspect.getsource(TonemapPass._run)
    assert 'if t.bloom:' in src and "0.04 if t.bloom else 0.0" in src


# -- 4. QB's 19 tier keys ----------------------------------------------------------------
def test_veg_tier_keys_exact():
    keys = tiers.VEG_TIER_KEYS
    assert set(keys) == set(tiers.TIER_NAMES)
    assert all(len(v) == 19 and set(v) == set(keys['high']) for v in keys.values())
    for n, t in tiers.TIERS.items():
        for k, v in keys[n].items():
            assert getattr(t, k) == v, (n, k)
    lo, me, hi, ul = (tiers.TIERS[n] for n in tiers.TIER_NAMES)
    assert not lo.veg_plants and lo.veg_max_plants == 0
    assert me.veg_plants and me.veg_max_plants == 60 and not me.veg_shadows
    assert hi.veg_max_plants == 140 and hi.veg_shadows and hi.atmos_shaft_samples == 24
    assert ul.veg_max_plants == 220 and ul.atmos_shaft_samples == 32
    # QB round 7: more decals on the higher tiers (Low / Medium unchanged)
    assert (lo.decal_max, me.decal_max, hi.decal_max, ul.decal_max) == (0, 8, 24, 32)
    assert all(t.grass_breakup for t in tiers.TIERS.values())


# -- 1. grass breakup --------------------------------------------------------------------
def _inst(n=50):
    rng = np.random.default_rng(3)
    return rng.uniform(0, 1, (n, 11)).astype('f4')


@pytest.fixture
def fake_breakup(monkeypatch):
    calls = []
    lib = types.ModuleType('denngl_passes.veg_lib')
    mod = types.ModuleType('denngl_passes.veg_lib.breakup')

    def apply(inst, spec=None, site=None):
        calls.append(spec)
        out = np.array(inst, copy=True)
        out[:, 4] *= 0.5
        return out
    mod.apply = apply
    lib.breakup = mod
    monkeypatch.setitem(sys.modules, 'denngl_passes.veg_lib', lib)
    monkeypatch.setitem(sys.modules, 'denngl_passes.veg_lib.breakup', mod)
    return mod, calls


def test_breakup_hook_applies_qb_module(fake_breakup):
    mod, calls = fake_breakup
    a = _inst()
    b = grass.veg_breakup(a, 'spec', tiers.TIERS['high'])
    assert calls == ['spec'] and b.shape == a.shape and b.dtype == np.float32
    assert np.allclose(b[:, 4], a[:, 4] * 0.5) and np.array_equal(b[:, 10], a[:, 10])
    assert grass.veg_breakup(a, 'spec', tiers.with_overrides(tiers.TIERS['high'], grass_breakup=False)) is a


def test_breakup_hook_survives_bad_module(fake_breakup, caplog):
    mod, _ = fake_breakup
    a = _inst()
    mod.apply = lambda inst, spec=None: inst[:10]                 # wrong shape
    caplog.set_level(logging.ERROR, logger='denngl_passes.grass')
    assert grass.veg_breakup(a, None, tiers.TIERS['high']) is a

    def boom(inst, spec=None):
        raise RuntimeError('qb')
    mod.apply = boom
    assert grass.veg_breakup(a, None, tiers.TIERS['high']) is a


def test_breakup_hook_without_qb_module(monkeypatch):
    monkeypatch.setitem(sys.modules, 'denngl_passes.veg_lib', None)   # import fails
    a = _inst()
    assert grass.veg_breakup(a, None, tiers.TIERS['high']) is a


def test_breakup_hook_after_scatter_in_both_fields():
    for cls in (grass.GrassField, grass.CardField):
        src = inspect.getsource(cls.__init__)
        lines = [ln.strip() for ln in src.splitlines()]
        i = next(k for k, ln in enumerate(lines) if ln.startswith('inst, chunks = scatter_grass('))
        assert lines[i + 1] == 'inst = veg_breakup(inst, spec, tier)', cls


def test_veg_mask_binding():
    p = _Prog(['u_veg_mask', 'u_veg_mask_rect', 'u_veg_mask_on'])
    tex = _Tex()
    f = NS(targets={'veg_mask': {'tex': tex, 'rect': (1, 2, 0.5, 0.25)}})
    assert base.bind_veg_mask(p, f, 15) is True
    assert tex.units == [15] and p['u_veg_mask'].value == 15
    assert p['u_veg_mask_on'].value == 1.0 and p['u_veg_mask_rect'].value == (1.0, 2.0, 0.5, 0.25)
    assert base.bind_veg_mask(p, NS(targets={}), 15) is False and p['u_veg_mask_on'].value == 0.0
    assert base.bind_veg_mask(p, f, 15, on=False) is False and p['u_veg_mask_on'].value == 0.0
    assert base.bind_veg_mask(_Prog(['u_other']), f, 15) is False


def test_shaders_sample_the_mask():
    sh = ROOT / 'shaders'
    inc = (sh / 'veg_mask.glsl').read_text()
    for u in ('uniform sampler2D u_veg_mask;', 'uniform vec4 u_veg_mask_rect;', 'uniform float u_veg_mask_on;'):
        assert u in inc
    pbr = (sh / 'pbr.frag.glsl').read_text()
    assert '#include "veg_mask.glsl"' in pbr and 'cp_veg_ground_tint(' in pbr
    card = (sh / 'grass_card.vert.glsl').read_text()
    assert '#include "veg_mask.glsl"' in card and 'cp_veg_grass_scale(vm)' in card and 'cp_veg_tint(' in card
    for f in sh.glob('*.glsl'):                          # CP never includes QB's file
        assert '"veg_breakup.glsl"' not in f.read_text(), f.name


def test_pre_opaque_slot():
    assert plugins.SLOTS == ('pre_opaque', 'veg', 'post_hdr')
    assert dp.PLUGIN_ANCHORS['pre_opaque'] == (dp.OpaquePBRPass, 'before')


# -- 2. shadow casters -------------------------------------------------------------------
class _Veg:
    def __init__(self):
        self._inst_key = (1, 'high')
        self.calls = 0

    def shadow_casters(self, frame, vp):
        self.calls += 1
        return 3


def test_shadow_casters_registry_and_cache_key():
    sp = shadow_csm.ShadowCSMPass()
    T = {}
    out, rev0 = sp._extra_casters(T)
    assert out == [] and T['shadow_casters_extra'] is sp._extra
    v = _Veg()
    T['shadow_casters_extra'].append(v.shadow_casters)          # QB registers from its veg run
    T['shadow_casters_extra'].append(v.shadow_casters)          # twice: deduped
    T2 = {}
    out, rev1 = sp._extra_casters(T2)
    assert len(out) == 1 and out[0].__self__ is v and rev1 != rev0
    assert T2['shadow_casters_extra'] is sp._extra and sp._extra == []
    sp._extra.append(v.shadow_casters)
    out, rev2 = sp._extra_casters({})
    assert rev2 == rev1                                          # same veg revision: cache kept
    v._inst_key = (1, 'ultra')                                   # re-placement / tier change
    sp._extra.append(v.shadow_casters)
    out, rev3 = sp._extra_casters({})
    assert rev3 != rev2
    sp._extra_bad.add(shadow_csm._cb_key(v.shadow_casters))      # a caster that raised
    sp._extra.append(v.shadow_casters)
    assert sp._extra_casters({})[0] == []
    other = {'shadow_casters_extra': [lambda f, vp: 0]}           # a list someone else put there
    assert len(sp._extra_casters(other)[0]) == 1
    src = inspect.getsource(shadow_csm.ShadowCSMPass._run)
    assert 'extra_rev)' in src and 'for cb in (extra if starts[i] < extra_near else ()):' in src and 'gen_of(grass)' in src


# -- 5. Ultra depth ----------------------------------------------------------------------
def test_resolve_publishes_full_depth():
    from denngl_passes.pbr import ResolvePass, OpaquePBRPass
    d = object()
    called = []
    T = {'resolve': lambda: called.append(1), 'depth': d}
    ResolvePass()._run(NS(targets=T))
    assert called == [1] and T['depth_full'] is d
    src = inspect.getsource(OpaquePBRPass._alloc) + inspect.getsource(OpaquePBRPass.resolve)
    assert "self.ms['src_hdr_depth'] = ctx.framebuffer([self.ms['hdr']], self.ms['depth'])" in src
    assert "self.ctx.copy_framebuffer(rd[1], self.ms['src_hdr_depth'])" in src
    names = [c.__name__ for c in dp.CORE_PASS_ORDER]
    assert names.index('GrassPass') < names.index('ResolvePass')   # veg slot sits between them


# -- 7. shared yard wind (QB-15x5) -------------------------------------------------------
def test_wind_uniforms_unset_matches_today():
    """No published wind: dir/strength stay (0.8, 0.6) / 0.35 and u_gust2 is (0, 0)."""
    u = grass.wind_uniforms(NS(targets={}))
    assert u['u_wind_dir'] == (0.8, 0.6) and u['u_wind_strength'] == 0.35
    assert u['u_gust2'] == (0.0, 0.0)
    u2 = grass.wind_uniforms(NS(targets={'wind': None}))
    assert u2 == u
    u3 = grass.wind_uniforms(NS(targets={'wind': {}}))
    assert u3 == u


def test_wind_uniforms_reads_published_gust():
    w = {'dir': (0.8, 0.6), 'strength': 0.35, 'gust_cell_in': 900.0, 'gust_cells_per_s': 0.5}
    u = grass.wind_uniforms(NS(targets={'wind': w}))
    assert u['u_wind_dir'] == (0.8, 0.6) and u['u_wind_strength'] == 0.35
    assert u['u_gust2'] == (900.0, 0.5)
    u2 = grass.wind_uniforms(NS(targets={'wind': {'dir': (1, 0), 'strength': 0.7}}))
    assert u2['u_wind_dir'] == (1.0, 0.0) and u2['u_wind_strength'] == 0.7
    assert u2['u_gust2'] == (900.0, 0.5)          # published wind, default cell / rate


def test_draw_passes_wind_and_unset_gust_is_off():
    """Both fields bind wind_uniforms; an unset gust does not change today's wind literals."""
    for cls in (grass.GrassField, grass.CardField):
        src = inspect.getsource(cls.draw)
        assert '**wind_uniforms(frame)' in src, cls
        assert "'u_wind_dir': (0.8, 0.6)" not in src, cls
    names = ['u_view_proj', 'u_cur_view_proj', 'u_prev_view_proj', 'u_cam_pos', 'u_time',
             'u_prev_time', 'u_wind_dir', 'u_wind_strength', 'u_gust2', 'u_wind_gust_scale',
             'u_lod_dist', 'u_lod_min_density', 'u_lod_fade', 'u_ring', 'u_card_size',
             'u_outside_fade']
    captured = []

    def fake_set_all(prog, values):
        captured.append(dict(values))

    import denngl_passes.grass as gmod
    # Avoid GL: empty chunk list, stub set_all, no VAO render.
    field = object.__new__(grass.GrassField)
    field.tier = tiers.TIERS['high']
    field.chunks = []
    field._arr = None
    field.drawn = 0
    orig = gmod.set_all
    gmod.set_all = fake_set_all
    try:
        frame = NS(tier=tiers.TIERS['high'], view_proj=np.eye(4, dtype='f4'),
                   prev_view_proj=None, jittered_proj=np.eye(4, dtype='f4'),
                   view=np.eye(4, dtype='f4'), cam_pos=(0.0, 60.0, 0.0),
                   time=1.25, dt=0.016, targets={})
        prog = _Prog(names)
        field.draw(prog, frame)
        assert captured and captured[0]['u_gust2'] == (0.0, 0.0)
        assert captured[0]['u_wind_dir'] == (0.8, 0.6) and captured[0]['u_wind_strength'] == 0.35
        captured.clear()
        frame.targets = {'wind': {'dir': (0.8, 0.6), 'strength': 0.35,
                                  'gust_cell_in': 900.0, 'gust_cells_per_s': 0.5}}
        field.draw(prog, frame)
        assert captured[0]['u_gust2'] == (900.0, 0.5)
        card = object.__new__(grass.CardField)
        card.tier = tiers.TIERS['high']
        card.chunks = []
        card._arr = None
        card.drawn = 0
        captured.clear()
        frame.targets = {}
        card.draw(prog, frame)
        assert captured[0]['u_gust2'] == (0.0, 0.0)
        assert captured[0]['u_wind_dir'] == (0.8, 0.6)
    finally:
        gmod.set_all = orig


def test_shaders_have_shared_gust_term():
    sh = ROOT / 'shaders'
    blade = (sh / 'grass.vert.glsl').read_text()
    card = (sh / 'grass_card.vert.glsl').read_text()
    for src in (blade, card):
        assert 'uniform vec2 u_gust2;' in src
        assert 'u_gust2.x > 0.0 ? value_noise(' in src
    assert '0.35 * sway + 1.1 * gust + 0.6 * big' in blade
    assert 'sway += u_wind_strength * 0.6 * big * h;' in card
