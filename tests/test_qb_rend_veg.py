"""QB-15 (qb-rend-veg): DennGL vegetation, grass breakup, lot props/decals, atmosphere.

CPU-only by default (no GL context, no window).  The optional GL block compiles every QB
shader and runs the plug-in passes in a standalone context; it only runs with
QB_VEG_GL=1 (box llvmpipe / offscreen), never in the default suite.
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
FT = 12.0


# -- synthetic lot (Quick frame meshes: world = (x, z, -y) of plan) -------------------

def _mesh(part, material, x0, y0, x1, y1, z0, z1):
    return NS(part=part, material=material, pick_only=False,
              bmin=(x0, z0, -y1), bmax=(x1, z1, -y0))


def _scene(dx=0.0, garage=True):
    m = [_mesh('wall', 'stucco', -360 + dx, -240, 360 + dx, -234, 0, 108),
         _mesh('wall', 'stucco', -360 + dx, 234, 360 + dx, 240, 0, 108),
         _mesh('wall', 'stucco', -360 + dx, -240, -354 + dx, 240, 0, 108),
         _mesh('wall', 'stucco', 354 + dx, -240, 360 + dx, 240, 0, 108),
         _mesh('slab', 'concrete', -100 + dx, -720, 100 + dx, -240, 0, 4)]
    if garage:
        m.append(_mesh('wall', 'stucco', 360 + dx, -240, 600 + dx, 0, 0, 108))
    poly = [(-900 + dx, -900), (900 + dx, -900), (900 + dx, 900), (-900 + dx, 900)]
    grass = {'kind': 'grass', 'ground_poly': poly, 'z': 0.0, 'density_per_ft2': 30.0, 'params': {}}
    return NS(meshes=m, scatter=[grass], ground=None)


def _vt(name):
    from denngl_passes.veg_lib.common import veg_tier
    return veg_tier(name)


# -- tier keys --------------------------------------------------------------------------

def test_qb_veg_tier_keys_gate_low_medium_high():
    from denngl_passes.veg_lib.common import VEG_TIER_KEYS, veg_tier
    assert set(VEG_TIER_KEYS) >= {'low', 'medium', 'high', 'ultra'}
    keys = set(VEG_TIER_KEYS['high'])
    assert all(set(v) == keys for v in VEG_TIER_KEYS.values())
    lo, me, hi = veg_tier('low'), veg_tier('medium'), veg_tier('high')
    assert not lo['veg_plants'] and lo['veg_max_plants'] == 0 and not lo['atmos_shafts']
    assert me['veg_plants'] and 0 < me['veg_max_plants'] < hi['veg_max_plants']
    assert not me['atmos_shafts'] and hi['atmos_shafts']            # volumetric shafts: High+ only
    assert hi['veg_cull_ft'] > hi['veg_lod_near_ft'] > 0


def test_qb_veg_tier_prefers_cp_tier_fields():
    from denngl_passes import tiers
    from denngl_passes.veg_lib.common import veg_tier
    t = tiers.tier('high') if hasattr(tiers, 'tier') else tiers.TIERS['high']
    assert veg_tier(t)['veg_max_plants'] == 140
    fake = NS(name='high', veg_max_plants=7)
    assert veg_tier(fake)['veg_max_plants'] == 7


def test_qb_veg_budget_within_3ms_high():
    from denngl_passes.veg_lib.common import BUDGET_MS_HIGH, BUDGET_MS_TOTAL_HIGH
    assert BUDGET_MS_TOTAL_HIGH == 3.0
    assert sum(BUDGET_MS_HIGH.values()) <= BUDGET_MS_TOTAL_HIGH


# -- site + placement -------------------------------------------------------------------

def test_qb_veg_site_from_scene_walls_front_and_seed():
    from denngl_passes.veg_lib.common import site_from_scene
    s = site_from_scene(_scene())
    assert s is not None and s.walls and s.paved
    assert s.front == (0.0, -1.0)                       # the drive runs toward -y
    assert s.paved_z and abs(s.paved_z[0] - 4.0) < 1e-6
    assert site_from_scene(_scene()).seed == s.seed
    assert site_from_scene(_scene(dx=48.0)).seed != s.seed
    assert site_from_scene(NS(meshes=[], scatter=[], ground=None)) is None


def test_qb_veg_placement_deterministic_counts_and_clear_of_house():
    from denngl_passes.veg_lib.common import site_from_scene, point_in_rects
    from denngl_passes.veg_lib.scatter import place, counts, INST_FLOATS
    s = site_from_scene(_scene())
    a, b = place(s, _vt('high')), place(site_from_scene(_scene()), _vt('high'))
    assert a.dtype == np.float32 and a.shape[1] == INST_FLOATS
    assert np.array_equal(a, b)
    assert 0 < len(a) <= _vt('high')['veg_max_plants']
    c = counts(a)
    assert c.get('palm', 0) >= 1 and c.get('shade_tree', 0) >= 1 and c.get('shrub', 0) >= 4, c
    assert not any(point_in_rects(float(x), float(y), s.house_rects) for x, y in a[:, :2])
    assert not any(point_in_rects(float(x), float(y), s.paved) for x, y in a[:, :2])
    assert len(place(s, _vt('low'))) == 0
    assert len(place(s, _vt('medium'))) <= _vt('medium')['veg_max_plants']
    assert len(place(None, _vt('high'))) == 0


def test_qb_veg_lod_split_near_far_cull():
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.scatter import place, lod_split
    inst = place(site_from_scene(_scene()), _vt('high'))
    cam = np.array((0.0, -3000.0, 66.0))
    near_in, cull_in = 90 * FT, 400 * FT
    near, nf, far, ff = lod_split(inst, cam, near_in, cull_in)
    d = np.hypot(inst[:, 0] - cam[0], inst[:, 1] - cam[1])
    assert np.all(d[near] <= near_in * 1.15 + 1)
    assert np.all(d[far] >= near_in * 0.85 - 1) and np.all(d[far] <= cull_in + 1)
    assert not np.any(d[np.setdiff1d(np.arange(len(inst)), np.union1d(near, far))] < near_in * 0.85)
    assert np.all((nf > 0) & (nf <= 1)) and np.all((ff > 0) & (ff <= 1))


def test_qb_veg_meshes_small_and_atlas_regions():
    from denngl_passes.veg_lib import meshes as vm
    st = vm.mesh_stats()
    for sp in vm.BUILDERS:
        v, i = vm.species_mesh(sp)
        assert v.shape[1] == vm.VERT_FLOATS and i.max() < len(v)
    assert sum(s['tris'] for s in st.values()) < 6000, st


# -- grass breakup ----------------------------------------------------------------------

def _grass_rows():
    from denngl_passes import demo_scene
    from denngl_passes.grass_scatter import scatter_grass
    g = demo_scene.build()['grass']
    inst, _chunks = scatter_grass(g, density_override=2.0)
    return g, inst


def test_qb_veg_breakup_keeps_row_order_and_is_deterministic():
    from denngl_passes.veg_lib import breakup
    spec, inst = _grass_rows()
    a, b = breakup.apply(inst, spec), breakup.apply(inst.copy(), spec)
    assert a.shape == inst.shape and a.dtype == inst.dtype
    assert np.array_equal(a, b)
    assert np.array_equal(a[:, :4], inst[:, :4]) and np.array_equal(a[:, 10], inst[:, 10])   # pos, yaw, rank kept
    assert not np.array_equal(a[:, 4], inst[:, 4])                  # heights vary
    assert np.any(a[:, 4] < inst[:, 4] * 0.2)                       # dirt patches
    assert np.array_equal(breakup.apply(inst[:0], spec), inst[:0])


def test_qb_veg_breakup_mask_channels():
    from denngl_passes.veg_lib import breakup
    from denngl_passes.veg_lib.common import site_from_scene
    s = site_from_scene(_scene())
    m, rect = breakup.mask_for(s)
    assert m.shape == (breakup.RES, breakup.RES, 4) and m.dtype == np.uint8
    m2, _ = breakup.build_mask(s)
    assert np.array_equal(m, m2)


# -- props + decals -----------------------------------------------------------------------

def test_qb_veg_props_and_decals_deterministic_and_gated():
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.lot import build_props, place_decals, PROP_FLOATS, DECAL_FLOATS
    s = site_from_scene(_scene())
    v, where = build_props(s, _vt('high'))
    v2, _ = build_props(site_from_scene(_scene()), _vt('high'))
    assert v.shape[1] == PROP_FLOATS and np.array_equal(v, v2) and len(v) % 3 == 0
    assert {'ac', 'mailbox', 'trash', 'dish', 'pole', 'service_drop'} <= set(where)
    vl, wl = build_props(s, _vt('low'))
    assert 'pole' not in wl and 0 < len(vl) < len(v)                # no power lines on Low
    assert len(v) // 3 < 20000
    d = place_decals(s, _vt('high'))
    assert d.shape[1] == DECAL_FLOATS and 0 < len(d) <= _vt('high')['decal_max']
    assert set(np.unique(d[:, 9]).astype(int)) <= {0, 1, 2, 3}
    assert len(place_decals(s, _vt('medium'))) <= _vt('medium')['decal_max']
    assert len(place_decals(s, _vt('low'))) == 0


# -- plug-in contract (CP's loader) -----------------------------------------------------

def test_qb_veg_plugins_discovered_in_slots():
    from denngl_passes import plugins
    st = []
    found = plugins.discover(status=st)
    by = {cls.name: (slot, order) for slot, order, _m, cls in found}
    assert by.get('veg_plants') == ('veg', 10)
    assert by.get('props_lot') == ('veg', 20) and by.get('decal_lot') == ('veg', 30)
    assert by.get('atmos_fog') == ('post_hdr', 10) and by.get('atmos_bloom') == ('post_hdr', 20)
    mods = {r['module']: r for r in st}
    for m in ('veg_plants', 'veg_lot', 'atmos_fog', 'atmos_bloom'):
        assert mods[m]['ok'], mods[m]
    assert not any(r['module'].startswith(('veg_lib', 'props_lot', 'decal_lot')) for r in st)


def test_qb_veg_plugins_off_switch(monkeypatch):
    from denngl_passes import plugins
    monkeypatch.setenv('DENNCAD_DENNGL_PLUGINS', '0')
    assert plugins.discover(status=[]) == []


def test_qb_veg_bloom_skips_while_cp_bloom_on():
    from denngl_passes.atmos_bloom import AtmosBloomPass
    p = AtmosBloomPass.__new__(AtmosBloomPass)
    assert p.active(NS(name='high', bloom=True)) == (False, 'skipped: cp tonemap bloom on')
    assert p.active(NS(name='high', bloom=False)) == (True, 'on')
    assert p.active(NS(name='low', bloom=False))[0] is False


def test_qb_veg_sun_screen_and_haze():
    from denngl_passes.atmos_fog import sun_screen, haze_scale
    vp = np.eye(4)
    uv, vis = sun_screen(vp, (0, 0, 0), (0, 0.5, 0.0001))
    assert vis == 0.0 or 0.0 <= uv[0] <= 1.0
    uv, vis = sun_screen(vp, (0, 0, 0), (0, -1, 0))
    assert vis == 0.0
    assert haze_scale({'turbidity': 2.6}) == pytest.approx(1.0)
    assert haze_scale({'turbidity': 6.0}) > haze_scale({'turbidity': 2.2})


# -- shaders: text contract ---------------------------------------------------------------

QB_SHADERS = ['veg_plant.vert', 'veg_plant.frag', 'veg_shadow.frag', 'veg_card.vert', 'veg_card.frag',
              'veg_wind.glsl', 'veg_breakup.glsl', 'atmos_fog.frag', 'atmos_shafts.frag',
              'atmos_bloom_down.frag', 'atmos_bloom_up.frag', 'atmos_bloom_comp.frag',
              'props_lot.vert', 'props_lot.frag', 'decal_lot.vert', 'decal_lot.frag']


def _shader(n):
    p = ROOT / 'shaders' / (n if n.endswith('.glsl') else n + '.glsl')
    return p.read_text(encoding='utf-8')


def test_qb_veg_shader_contract():
    for n in QB_SHADERS:
        src = _shader(n)
        for inc in re.findall(r'#include "([^"]+)"', src):
            assert (ROOT / 'shaders' / inc).exists(), (n, inc)
    for n in ('veg_plant.frag', 'props_lot.frag', 'decal_lot.frag'):
        src = _shader(n)
        for k in range(4):
            assert f'layout(location = {k})' in src, (n, k)          # CP's MRT layout
    assert 'u_fog_density' in _shader('veg_plant.frag')              # CP's exp fog, same as pbr
    fog = _shader('atmos_fog.frag')
    assert 'u_cp_fog' in fog and 'u_fog_color' in fog                # complements CP's fog
    assert 'SHAFT_SAMPLES' in _shader('atmos_shafts.frag')


# -- assets + licences ----------------------------------------------------------------------

VEG_ASSETS = ['veg_leaf_atlas.png', 'veg_bark.jpg', 'veg_impostors.png', 'decal_atlas.png']


def test_qb_veg_assets_present_small_and_listed_with_sha256():
    text = (ROOT / 'assets' / 'ASSETS.md').read_text(encoding='utf-8')
    total = 0
    for fn in VEG_ASSETS:
        p = ROOT / 'assets' / 'veg' / fn
        data = p.read_bytes()
        total += len(data)
        h = hashlib.sha256(data).hexdigest()
        assert f'`veg/{fn}`' in text and h in text, fn
        assert f'{len(data):,}' in text, fn
    assert total < 1_500_000
    assert 'CC0' in text and 'https://docs.ambientcg.com/license/' in text


# -- .acad stays byte-identical ------------------------------------------------------------

def _sample():
    for p in (ROOT / 'test_data' / 'wren-test-house-20261127.acad', ROOT / 'samples' / 'house.acad'):
        if p.exists():
            return p
    pytest.skip('no sample .acad')


def test_qb_veg_acad_byte_identical(tmp_path):
    from tests._offscreen import app
    app()
    from mainwindow import MainWindow
    import scene3d
    import viewer3d_denngl as vd
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.scatter import place
    from denngl_passes.veg_lib.lot import build_props, place_decals
    from denngl_passes.veg_lib import breakup
    from denngl_passes.grass_scatter import scatter_grass
    src = _sample()
    before = src.read_bytes()
    win = MainWindow()
    try:
        assert win._canvas.open_project(str(src))
        a, b = tmp_path / 'a.acad', tmp_path / 'b.acad'
        win._canvas.project_path = str(a)
        assert win._canvas.save_project()
        faces = win._build_3d_faces('gable', rich=True)[0]
        sc = scene3d.build_scene(faces)
        sc.scatter = vd._ground_scatter(sc)
        site = site_from_scene(sc)
        assert site is not None
        for t in ('low', 'medium', 'high', 'ultra'):
            vt = _vt(t)
            place(site, vt)
            build_props(site, vt)
            place_decals(site, vt)
        g = next(s for s in sc.scatter if (s.get('kind') if isinstance(s, dict) else getattr(s, 'kind', 'grass')) == 'grass')
        inst, _ = scatter_grass(g, density_override=1.0)
        breakup.apply(inst, g)
        win._canvas.project_path = str(b)
        assert win._canvas.save_project()
        assert a.read_bytes() == b.read_bytes()
        for k in (b'veg', b'decal', b'props_lot', b'atmos'):
            assert k not in b.read_bytes() or k in a.read_bytes()
    finally:
        win.close()
        win.deleteLater()
    assert src.read_bytes() == before


# -- optional GL: compile + run in a standalone context ---------------------------------------

GL = os.environ.get('QB_VEG_GL') == '1'


@pytest.mark.skipif(not GL, reason='QB_VEG_GL=1 runs the standalone-context GL check')
def test_qb_veg_gl_passes_render_headless():
    import moderngl
    from denngl_passes._headless import HeadlessRenderer
    kw = {'backend': 'egl'} if os.name != 'nt' else {}
    ctx = moderngl.create_standalone_context(require=330, **kw)
    r = HeadlessRenderer(ctx, 320, 180, tier='high')
    r.load_demo()
    f = r.make_frame(eye=(-660.0, -840.0, 108.0), target=(0.0, 0.0, 96.0), hour=16.5, t=0.0)
    r.render(f)
    names = [p.name for p in r.passes]
    for n in ('veg_plants', 'props_lot', 'decal_lot', 'atmos_fog', 'atmos_bloom'):
        assert n in names, names
        p = next(p for p in r.passes if p.name == n)
        assert not getattr(p, '_cp_plugin_failed', None), (n, p._cp_plugin_failed)
    assert names.index('veg_plants') > names.index('grass')
    assert names.index('taa') < names.index('atmos_fog') < names.index('tonemap')
    T = f.targets
    assert T['veg_drawn']['near'] + T['veg_drawn']['far'] > 0
    assert T['props_lot']['verts'] > 0 and T['decal_lot'] > 0
    img = r.read_rgb()
    assert img.std() > 5
