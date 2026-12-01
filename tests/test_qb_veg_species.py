"""QB-15x5..x11 (qb-rend-veg): vegetation realism up close - wind sway, leaf translucency,
Florida species mix, cross-bed shrub spacing, sabal fans, impostor scale.  CPU only (shader sources are checked as text; GL renders are the
QB_VEG_GL tests in test_qb_rend_veg.py)."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _src(n):
    return (ROOT / 'shaders' / n).read_text(encoding='utf-8')


# -- x5 wind -----------------------------------------------------------------------------
def test_qb_veg_wind_uniforms_present_and_bounded():
    from denngl_passes import veg_plants as VP
    from denngl_passes.veg_lib import meshes as vm
    w = _src('veg_wind.glsl')
    for u in ('uniform vec4 u_sp_wind[VEG_NSP]', 'uniform vec2 u_gust', 'uniform float u_flutter_mul',
              'uniform vec2 u_wind_dir', 'uniform float u_wind_strength'):
        assert u in w, u
    assert re.search(r'#define VEG_NSP (\d+)', w).group(1) == str(VP.NSP)
    assert 'clamp(u_wind_strength * (0.5 * sway + 0.9 * gust), -1.0, 1.0) * k.x' in w   # |tip sway| <= k.x
    assert 'fract(seed * 7.31)' in w and 'seed * 6.2831' in w           # per-instance rate and phase
    assert 'sqrt(max(scale, 0.3))' in w                                # bigger plants sway slower
    a = VP.sp_wind_array()
    assert a.shape == (VP.NSP, 4) and a.dtype == np.float32
    for sp in vm.SPECIES_IDS:
        sway, flutter, rate, wave = a[sp]
        h = vm.nominal(sp)[1]
        assert 0.0 < sway <= VP.SWAY_FRAC_MAX * h, (vm.SPECIES[sp], sway, h)
        assert 0.0 <= flutter <= VP.FLUTTER_MAX_IN
        assert 0.3 <= rate <= 3.0 and 0.0 <= wave <= 3.0
    for vs in ('veg_plant.vert.glsl', 'veg_card.vert.glsl'):
        s = _src(vs)
        assert 'in vec4 in_i2' in s and 'v_fade = in_i2.w' in s
        assert 'u_prev_time' in s                                      # velocity for TAA from the same sway
    assert 'veg_sway(in_i0.xyz, in_i2.z' in _src('veg_card.vert.glsl')     # card = mesh crown sway


def test_qb_veg_wind_shared_with_cp_grass_values():
    """targets['wind'] carries the same wind CP's grass uses today (grass.py literals, read only)."""
    from denngl_passes.veg_plants import wind_state
    # CQ int5: CP 9.8 (b7a56fc) moved the grass literals into grass.wind_uniforms(), so check
    # the values grass actually uses (unpublished defaults and the published wind).
    from types import SimpleNamespace
    from denngl_passes import grass
    w = wind_state()
    for t in ({}, {'wind': w}):
        u = grass.wind_uniforms(SimpleNamespace(targets=t))
        assert u['u_wind_dir'] == tuple(float(x) for x in w['dir']) and u['u_wind_strength'] == w['strength']
    assert w['gust_cell_in'] > 0 and w['gust_cells_per_s'] > 0
    assert '## 7. Shared yard wind' in (ROOT / 'PROPOSE_TO_CP.md').read_text(encoding='utf-8')


# -- x6 translucency ------------------------------------------------------------------------
def test_qb_veg_translucency_term():
    from denngl_passes import veg_plants as VP
    from denngl_passes.veg_lib import meshes as vm
    lib = _src('veg_leaf.glsl')
    assert 'float back = saturate(0.6 * dot(-N, L) + 0.4);' in lib
    assert 'float lobe = 0.35 + 0.65 * pow(saturate(dot(-V, L)), 4.0);' in lib
    assert 'return back * lobe * thick * u_trans_haze;' in lib
    for fs in ('veg_plant.frag.glsl', 'veg_card.frag.glsl'):
        s = _src(fs)
        assert '#include "veg_leaf.glsl"' in s and 'u_sp_leaf[v_sp].x' in s and 'veg_transmission(N, V, L, ' in s
        assert 'u_sun_color * sh' in s                   # sun colour + CSM shadow (no glow in shade)
    T = VP.transmission
    assert T(-1.0, -1.0, 1.0) == pytest.approx(1.0)       # sun straight through the leaf at the eye
    assert T(1.0, 1.0, 1.0) == 0.0                         # front-lit, sun behind the viewer: none
    assert T(-0.5, -0.9, 0.5) > T(-0.5, 0.0, 0.5) > 0.0    # forward lobe
    assert T(-1.0, -1.0, 0.0) == 0.0
    for sp in vm.SPECIES_IDS:
        assert 0.0 < VP.sp_leaf_array()[sp, 0] <= 0.8
    h = [VP.trans_haze({'turbidity': t}) for t in (2.2, 2.6, 4.0, 8.0)]
    assert h[1] == pytest.approx(1.0) and h == sorted(h, reverse=True) and 0.6 <= h[-1]
    assert VP.trans_haze({'turbidity': 2.2}) <= 1.0
    # transmitted colour: the leaf's own hue, a bit more saturated, never negative
    assert 'albedo + (albedo - vec3(y)) * 0.5' in lib and 'max(' in lib



# -- x7 Florida species ---------------------------------------------------------------------
import tests.test_qb_veg_clutter as C        # noqa: E402  (case loader + ALL: CQ plans + QB synthetic sweep)

_SPECIES_SEEN = {}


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


def _bed_of(site, x, y):
    from denngl_passes.veg_lib.common import point_in_rects
    for k, bd in enumerate(site.fbeds or ()):
        if point_in_rects(x, y, [bd.rect], 0.5):
            return k, bd
    return None, None


@pytest.mark.parametrize('case', C.ALL)
def test_qb_veg_species_mix_rules(case):
    from denngl_passes.veg_lib import meshes as vm, scatter as S, yard
    from denngl_passes.veg_lib.common import veg_tier, FT
    site, _ss, _sc, _spec, _f = C._sites(case)
    if site is None:
        return
    fronts = yard.view_fronts(site.front)
    for tier in ('medium', 'high', 'ultra'):
        vt = veg_tier(tier)
        inst = S.place(site, vt)
        if not len(inst):
            continue
        cls = inst[:, 8]
        spc = inst[:, S.SPECIES_COL].astype(int)
        near = cls < S.TREELINE_SPECIES_FLAG
        _SPECIES_SEEN.setdefault(case, set()).update(spc[near].tolist())
        for c, s_ in zip(cls, spc):                                   # species <-> role class
            assert vm.CLASS_OF[int(s_)] == int(c % S.TREELINE_SPECIES_FLAG), (case, tier, c, s_)
        tl = ~near
        assert set(spc[tl].tolist()) <= {vm.TREE, vm.LIVE_OAK, vm.PALM, vm.SABAL}      # far treeline
        # framing trees: live oaks only where the crown has room, <= half (rounded up)
        trees = near & (cls == vm.TREE)
        oaks = trees & (spc == vm.LIVE_OAK)
        assert oaks.sum() <= (int(vt['veg_trees']) + 1) // 2
        for row in inst[oaks]:
            x, y, scale = float(row[0]), float(row[1]), float(row[4])
            assert S.live_oak_ok(site, x, y), (case, tier, 'oak without room', x, y)
            crown = vm.nominal(vm.LIVE_OAK)[0] / 2 * scale
            assert yard.solid_dist(site, x, y) >= crown + 4 * FT, (case, tier, 'oak crown over a wall')
            assert scale <= S.SCALE[vm.LIVE_OAK][1] + 1e-6
        # tall accents: sabal / feather palm / crepe myrtle; crepe <= 1 in 3, sabal leads
        tall = near & (cls == vm.PALM)
        ts = spc[tall]
        assert set(ts.tolist()) <= {vm.PALM, vm.SABAL, vm.CREPE}
        assert (ts == vm.CREPE).sum() <= len(ts) // 3
        assert (ts == vm.SABAL).sum() >= (ts == vm.PALM).sum()
        # foundation rows: one species per bed (+ hibiscus row ends on view-facing beds only)
        hibs = inst[near & (spc == vm.HIBISCUS)][:, :2]
        for i in range(len(hibs)):                                    # x8: one accent per corner
            for j in range(i + 1, len(hibs)):
                assert np.hypot(*(hibs[i] - hibs[j])) >= S.ACCENT_SOLO - 1e-3, (case, tier, 'two hibiscus at one corner')
        per_bed = {}
        for row, s_ in zip(inst[near & (cls == vm.SHRUB)], spc[near & (cls == vm.SHRUB)]):
            k, bd = _bed_of(site, float(row[0]), float(row[1]))
            if bd is None:                                            # drawn planting bed grid
                assert s_ in (vm.FIREBUSH, vm.COONTIE), (case, tier, 'bed grid species', s_)
                continue
            viewed = max(bd.n[0] * e[0] + bd.n[1] * e[1] for e in fronts) > 0.5
            if s_ in (vm.HIBISCUS, vm.HAWTHORN):
                assert viewed, (case, tier, vm.SPECIES[s_], 'on a bed facing away from the views')
            if s_ == vm.HIBISCUS:
                ends = bd.row()
                o = S.HIBISCUS_OUT - yard.BED_ROW_OUT
                sh_max = max(S.CROSS_BED_SHIFT) + 0.5                  # x8: may shift along its row
                assert any(abs(float(row[0]) - (px + bd.n[0] * o)) < sh_max and abs(float(row[1]) - (py + bd.n[1] * o)) < sh_max
                           for px, py in (ends[0], ends[-1])), (case, tier, 'hibiscus not at a row end')
                continue
            per_bed.setdefault(k, set()).add(int(s_))
        for k, ss in per_bed.items():
            assert len(ss) == 1, (case, tier, 'mixed row', [vm.SPECIES[s] for s in ss])


def test_qb_veg_species_sweep_covers_every_species():
    from denngl_passes.veg_lib import meshes as vm
    if len(_SPECIES_SEEN) < len(C.ALL) // 2:
        pytest.skip('run with test_qb_veg_species_mix_rules')
    seen = set().union(*_SPECIES_SEEN.values())
    missing = [vm.SPECIES[s] for s in vm.SPECIES_IDS if s not in seen]
    assert not missing, missing


def test_qb_veg_species_meshes_and_draws_bounded():
    import struct
    from denngl_passes import veg_plants as VP
    from denngl_passes.veg_lib import meshes as vm
    assert len(vm.SPECIES) == 10 and vm.N_MESHES == 7 and set(vm.MESH_OF) == set(vm.SPECIES_IDS)
    assert set(vm.MESH_OF.values()) == set(range(vm.N_MESHES)) == set(vm.BUILDERS)
    st = vm.mesh_stats()
    assert all(v['tris'] <= 2000 for v in st.values()), st
    for m in range(vm.N_MESHES):
        v, i = vm.family_mesh(m)
        assert v.shape[1] == vm.VERT_FLOATS and i.max() < len(v) and np.all(np.isfinite(v))
        w, h = vm.NOMINAL_MESH[m]
        r = np.percentile(np.hypot(v[:, 0], v[:, 1]), 95) * 2
        assert 0.8 * w <= r <= 1.2 * w and 0.85 * h <= v[:, 2].max() <= 1.15 * h, (vm.MESH_NAMES[m], r / 12, w / 12)
        assert set(np.unique(v[:, 10]).tolist()) <= {0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0}
    assert (vm.family_mesh(vm.M_OAK)[0][:, 10] == 4.0).any()               # Spanish moss on the live oak
    head = (ROOT / 'assets' / 'veg' / 'veg_impostors.png').read_bytes()[:24]   # PNG IHDR (no Pillow in the app venv)
    assert head[:8] == b'\x89PNG\r\n\x1a\n' and head[12:16] == b'IHDR'
    assert struct.unpack('>II', head[16:24]) == vm.impostor_atlas()['size']
    card = _src('veg_card.vert.glsl')
    n_ext = int(re.search(r'u_card_ext\[(\d+)\]', card).group(1))
    assert n_ext >= vm.N_MESHES and 'u_sp_leaf[spc].w' in card
    a = VP.sp_leaf_array()
    for sp in vm.SPECIES_IDS:
        assert int(a[sp, 3]) == vm.MESH_OF[sp]
    # draws: one per mesh family in view + one card draw, whatever the species mix
    inst = np.zeros((len(vm.SPECIES_IDS) * 3, 11), 'f4')
    inst[:, 10] = np.repeat(vm.SPECIES_IDS, 3)
    assert len(set(VP.family_col(inst).tolist())) + 1 <= vm.N_MESHES + 1 == 8


def test_qb_veg_blooms_and_moss_shaders():
    from denngl_passes import veg_plants as VP
    from denngl_passes.veg_lib import meshes as vm
    lib = _src('veg_leaf.glsl')
    assert 'float veg_moss_alpha(vec2 uv)' in lib and 'float veg_bloom(vec2 uv, int sp, float seed, float outer)' in lib
    assert 'veg_moss_alpha(v_uv)' in _src('veg_plant.frag.glsl') and 'veg_moss_alpha(v_uv)' in _src('veg_shadow.frag.glsl')
    assert 'veg_bloom(' in _src('veg_plant.frag.glsl') and 'veg_bloom(' in _src('veg_card.frag.glsl')
    a, b = VP.sp_leaf_array(), VP.sp_bloom_array()
    for sp in vm.SPECIES_IDS:
        if sp in VP.SP_BLOOM:
            assert 0.0 < a[sp, 1] <= VP.BLOOM_MAX and 3.0 <= a[sp, 2] <= 16.0
            assert np.all((b[sp] > 0.0) & (b[sp] <= 1.0))
        else:
            assert a[sp, 1] == 0.0 and not b[sp].any()
    assert b[vm.HIBISCUS][0] > b[vm.HIBISCUS][1] and b[vm.CREPE][0] > b[vm.CREPE][1]        # red / pink


@pytest.mark.parametrize('case', ['gen:house_garage', 'gen:large', 'syn:angled'])
def test_qb_veg_foliage_off_zeroes_every_species(case):
    from denngl_passes.veg_lib import toggles, scatter as S
    from denngl_passes.veg_lib.common import veg_tier
    site, *_ = C._sites(case)
    if site is None:
        return
    on = S.place(site, veg_tier('ultra'))
    assert len(on) and len(set(on[:, S.SPECIES_COL].tolist())) >= 3
    toggles.set_foliage_enabled(False, save=False)
    vt = veg_tier('ultra')
    assert not vt['veg_plants'] and vt['veg_max_plants'] == 0
    assert len(S.place(site, vt)) == 0
    toggles.set_foliage_enabled(True, save=False)
    assert np.array_equal(S.place(site, veg_tier('ultra')), on)


# -- x8 cross-bed shrub spacing -------------------------------------------------------------
@pytest.mark.parametrize('case', C.ALL)
def test_qb_veg_shrubs_min_spacing_across_beds(case):
    from denngl_passes.veg_lib import meshes as vm, scatter as S
    from denngl_passes.veg_lib.common import veg_tier
    site, *_ = C._sites(case)
    if site is None:
        return
    for tier in ('medium', 'ultra'):
        inst = S.place(site, veg_tier(tier))
        sh = inst[(inst[:, 8] == vm.SHRUB)] if len(inst) else inst
        if len(sh) < 2:
            continue
        keys = S.shrub_beds(site, sh)
        assert all(k is not None for k in keys), (case, tier, 'shrub off every bed row')
        for i in range(len(sh)):
            for j in range(i + 1, len(sh)):
                if keys[i] == keys[j]:
                    continue
                d = float(np.hypot(*(sh[i, :2] - sh[j, :2])))
                need = S.cross_bed_min(sh[i, 10], sh[i, 4], sh[j, 10], sh[j, 4])
                assert d >= need - 1e-3, (case, tier, 'shrubs of two beds meet', keys[i], keys[j], round(d, 1), round(need, 1))


def test_qb_veg_shrubs_spacing_shift_then_drop_deterministic():
    """Two beds meeting at a corner: the later bed's end shrub shifts along its own row when
    there is room, else it is dropped; the more viewed bed always keeps its shrub."""
    from types import SimpleNamespace as NS
    from denngl_passes.veg_lib import meshes as vm, scatter as S
    a = NS(a=(0.0, 0.0), b=(240.0, 0.0), n=(0.0, -1.0))
    b = NS(a=(0.0, 0.0), b=(0.0, 240.0), n=(-1.0, 0.0))
    row = lambda x, y: [x, y, 0, 0, 1.0, 1, 1, 1, vm.SHRUB, 0.5, vm.HIBISCUS]
    rows = [row(10.0, -30.0), row(-30.0, 10.0)]
    own_a, own_b = [(10.0, -30.0), (46.0, -30.0)], [(-30.0, 10.0), (-30.0, 90.0)]
    out = S._space_across_beds(rows, [(('f', 0), a, own_a, 0), (('f', 1), b, own_b, 0)])
    assert out[0][:2] == [10.0, -30.0] and len(out) == 2 and out[1][0] == -30.0 and out[1][1] == 22.0   # shifted along b
    need = S.cross_bed_min(vm.HIBISCUS, 1.0, vm.HIBISCUS, 1.0)
    assert np.hypot(out[1][0] - 10.0, out[1][1] + 30.0) >= need
    own_b2 = [(-30.0, 10.0), (-30.0, 40.0)]                                         # no room: dropped
    out2 = S._space_across_beds([row(10.0, -30.0), row(-30.0, 10.0)], [(('f', 0), a, own_a, 0), (('f', 1), b, own_b2, 0)])
    assert len(out2) == 1 and out2[0][:2] == [10.0, -30.0]
    assert S._space_across_beds(rows, [(('f', 0), a, own_a, 0), (('f', 1), b, own_b, 0)]) == out


# -- x9 sabal costapalmate fans ----------------------------------------------------------
def _png_rgba(path):
    """PNG -> (H, W, 4) uint8, row 0 = top, decoded like the app (textures.load_rgba8: PySide6's
    QImage, no Pillow).  QB-15x16: the atlas is a palette PNG with alpha."""
    from denngl_passes.textures import load_rgba8
    return load_rgba8(str(path))[::-1].copy()


_IMP: dict = {}


def _imp_cell(m):
    """Alpha mask (rows top -> bottom) of mesh family m's impostor cell."""
    from denngl_passes.veg_lib import meshes as vm
    if 'a' not in _IMP:
        _IMP['a'] = _png_rgba(ROOT / 'assets' / 'veg' / 'veg_impostors.png')
    x0, y0, w, h = vm.impostor_rect_px(m)
    return _IMP['a'][y0:y0 + h, x0:x0 + w, 3] > 127


def _crown_fill(mask, rows=0.2):
    """Solid fraction of the crown's bounding box (top `rows` of the cell height below the
    silhouette top): fan heads are solid, feather fronds are mostly gaps."""
    y0 = int(np.nonzero(mask.any(1))[0][0])
    cr = mask[y0:y0 + int(rows * mask.shape[0])]
    xs = np.nonzero(cr.any(0))[0]
    return float(cr[:, xs[0]:xs[-1] + 1].mean())


def test_qb_veg_sabal_fans_are_costapalmate_blades():
    """Mesh: every sabal leaf is a solid fan blade (material 5 / 6) spanning >= 140 degrees and
    wider than it is long, no feather-frond strips (2 / 3); >= 12 green fans."""
    from denngl_passes.veg_lib import meshes as vm
    v, i = vm.family_mesh(vm.M_SABAL)
    mats = set(np.unique(v[:, 10]).tolist())
    assert not mats & {2.0, 3.0} and {5.0, 6.0} <= mats, mats
    assert np.degrees(vm.FAN_SPAN) >= 140.0
    per = len(vm.FAN_RINGS) * (vm.FAN_SEGS + 1)
    fan_idx = np.nonzero(v[:, 10] >= 5.0)[0]
    assert len(fan_idx) % per == 0
    blocks = fan_idx.reshape(-1, per)
    assert np.all(np.diff(blocks, axis=1) == 1)                    # one contiguous grid per leaf
    green = sum(1 for b in blocks if v[b[0], 10] == 5.0)
    assert green >= 12 and len(blocks) - green >= 2, (green, len(blocks))
    for b in blocks:
        g = v[b, :3].reshape(len(vm.FAN_RINGS), vm.FAN_SEGS + 1, 3)
        hub = g[0].mean(0)
        chord = np.linalg.norm(g[-1, 0] - g[-1, -1])
        length = np.linalg.norm(g[-1, vm.FAN_SEGS // 2] - hub)
        assert chord >= 1.2 * length, (chord, length)               # a fan, not a strip
        out_r = np.linalg.norm(g[-1] - hub, axis=1)
        assert np.all(out_r[1::2] < out_r[0::2].mean())              # split tips: jagged outer edge
    # solid blade: the fan triangles cover >= 60% of the blade sector they span
    tri = i.reshape(-1, 3)
    ft = tri[v[tri[:, 0], 10] >= 5.0]
    p = v[:, :3]
    area = 0.5 * np.linalg.norm(np.cross(p[ft[:, 1]] - p[ft[:, 0]], p[ft[:, 2]] - p[ft[:, 0]]), axis=1).sum()
    sector = sum(0.5 * vm.FAN_SPAN * np.linalg.norm(v[b[-(vm.FAN_SEGS // 2) - 1], :3] - v[b[:vm.FAN_SEGS + 1], :3].mean(0)) ** 2
                 for b in blocks)
    assert area >= 0.6 * sector, (area, sector)
    assert len(i) // 3 <= 2000


def test_qb_veg_sabal_impostor_reads_as_fans():
    """Impostor: the sabal crown is a solid fan head (>= 0.45 filled, >= 2.5x the feather palm's
    crown fill) and as wide as the near mesh crown; the fan shaders share the bake's colour."""
    from denngl_passes.veg_lib import bake
    from denngl_passes.veg_lib import meshes as vm
    sab, palm = _crown_fill(_imp_cell(vm.M_SABAL)), _crown_fill(_imp_cell(vm.M_PALM))
    assert sab >= 0.45 and sab >= 2.5 * palm, (sab, palm)
    lib = _src('veg_leaf.glsl')
    rgb = re.search(r'const vec3 FAN_RGB = vec3\(([^)]*)\)', lib).group(1)
    assert tuple(round(float(x) * 255) for x in rgb.split(',')) == bake.FAN_RGB
    assert 'float veg_fan_alpha(vec2 uv)' in lib
    assert 'veg_fan_alpha(v_uv)' in _src('veg_shadow.frag.glsl') and 'veg_fan_rgb(v_uv)' in _src('veg_plant.frag.glsl')
    assert 'v_mat > 3.5 && v_mat < 4.5' in _src('veg_plant.frag.glsl')    # moss only on material 4
    assert '|| mat > 4.5' in _src('veg_wind.glsl')                         # fans get the frond wave


# -- x10 impostor scale: aspect-fit cells on the crown bounds ------------------------------
def test_qb_veg_impostor_extent_matches_mesh_bounds():
    """Each family's card extent (u_card_ext) is its baked view's crown bounds (+2% pad, within a
    pixel's rounding) on both axes, so a far card is the near mesh's size; cells are aspect-fit,
    disjoint, inside the atlas with gutters, and u_card_uv addresses them."""
    from denngl_passes.veg_lib import meshes as vm
    W, H = vm.impostor_atlas()['size']
    rects = [vm.impostor_rect_px(m) for m in range(vm.N_MESHES)]
    cells = [(m, k, vm.impostor_rect_px(m, k)) for m in range(vm.N_MESHES) for k in range(vm.IMPOSTOR_VIEWS)]
    for i, (m, k, (x0, y0, w, h)) in enumerate(cells):            # QB-15x16: every view's cell
        g = vm.IMPOSTOR_GUTTER
        assert (w, h) == rects[m][2:] and x0 >= g and y0 >= g and x0 + w + g <= W and y0 + h + g <= H
        assert np.allclose(vm.impostor_uv(m, k), np.array(vm.impostor_uv(m)) + (k * vm.impostor_step_u(m), 0, k * vm.impostor_step_u(m), 0))
        for (n, j, (a0, b0, a1, b1)) in cells[:i]:
            assert (x0 + w + g <= a0 or a0 + a1 + g <= x0 or y0 + h + g <= b0 or b0 + b1 + g <= y0), (m, k, n, j)
    for m, (x0, y0, w, h) in enumerate(rects):
        half, top = vm.crown_bounds(m)
        eh, et = vm.impostor_extent(m)
        assert 1.0 <= eh / half <= 1.05 and 1.0 <= et / top <= 1.05, (vm.MESH_NAMES[m], eh / half, et / top)
        assert abs((2 * eh) / et - w / h) < 1e-6                        # one px/in scale on both axes
        assert max(w, h) == vm.IMPOSTOR_MAX_PX.get(m, vm.IMPOSTOR_MAX_DEFAULT)
        g = vm.IMPOSTOR_GUTTER
        assert x0 >= g and y0 >= g and x0 + w + g <= W and y0 + h + g <= H
        u0, v0, u1, v1 = vm.impostor_uv(m)
        assert np.allclose((u0 * W, (1 - v1) * H, (u1 - u0) * W, (v1 - v0) * H), (x0, y0, w, h))
        for n in range(m):
            a0, b0, a1, b1 = rects[n]
            assert (x0 + w + g <= a0 or a0 + a1 + g <= x0 or y0 + h + g <= b0 or b0 + b1 + g <= y0), (m, n)
    oh, ot = vm.impostor_extent(vm.M_OAK)
    ow, oht = vm.NOMINAL_MESH[vm.M_OAK]
    assert 0.9 <= 2 * oh / ow <= 1.15 and 0.9 <= ot / oht <= 1.15               # live oak card ~ 46 x 28 ft
    card = _src('veg_card.vert.glsl')
    assert 'uniform vec4 u_card_uv[8]' in card and 'uniform float u_card_step[8]' in card and 'u_cells' not in card
    assert 'mix(ra.xy + u_card_inset, ra.zw - u_card_inset, v_luv)' in card and 'mix(rb.xy + u_card_inset, rb.zw - u_card_inset, v_luv)' in card
    assert 'u_cells' not in _src('veg_card.frag.glsl') and 'v_luv' in _src('veg_card.frag.glsl')
    vp = (ROOT / 'denngl_passes' / 'veg_plants.py').read_text(encoding='utf-8')
    assert "'u_card_uv': uv" in vp and 'vm.impostor_uv(m)' in vp and "'u_card_step': step" in vp


def test_qb_veg_impostor_bake_fills_its_cell_at_mesh_scale():
    """The shipped bake is the mesh at the cell's px/in scale: each cell's visible (alpha) bbox lies
    inside the projected mesh bounds (vertex x range, top) and covers >= 75% across / 80% up of them
    (the rest is the transparent corners of leaf cards, the same on the near mesh); trunked
    families stand on the cell bottom; the live oak fills >= 90% of its cell."""
    from denngl_passes.veg_lib import meshes as vm
    if 'a' not in _IMP:
        _IMP['a'] = _png_rgba(ROOT / 'assets' / 'veg' / 'veg_impostors.png')
    for m in range(vm.N_MESHES):
        best = 0.0
        for k in range(vm.IMPOSTOR_VIEWS):                          # QB-15x16: every azimuth view
            x0, y0, w, h = vm.impostor_rect_px(m, k)
            ys, xs = np.nonzero(_IMP['a'][y0:y0 + h, x0:x0 + w, 3] > 0)
            half, top = vm.impostor_extent(m)
            v, _ = vm.view_mesh(m, k)
            lo, hi = (v[:, 0].min() / half * 0.5 + 0.5) * (w - 1), (v[:, 0].max() / half * 0.5 + 0.5) * (w - 1)
            zt = (1.0 - v[:, 2].max() / top) * (h - 1)
            nm = (vm.MESH_NAMES[m], k)
            assert xs.min() >= lo - 2 and xs.max() <= hi + 2 and ys.min() >= zt - 2, nm
            assert xs.max() - xs.min() >= 0.75 * (hi - lo), (nm, xs.min(), xs.max(), lo, hi)   # leaf-card corners
            assert h - 1 - ys.min() >= 0.8 * (h - 1 - zt), (nm, ys.min(), zt)
            if (v[:, 10] == 0.0).any():
                assert ys.max() >= h - 1 - max(4.0, 0.03 * h), nm             # rooted at the cell bottom
            best = max(best, (xs.max() - xs.min() + 1) / w)
            if m == vm.M_OAK:
                assert (ys.max() - ys.min() + 1) >= 0.9 * h, nm
        if m == vm.M_OAK:                       # the radial cell: the oak's widest view fills >= 90%
            assert best >= 0.9, best


def test_qb_veg_impostor_bake_deterministic(tmp_path):
    """Re-baking from the two shipped derived files gives the shipped veg_impostors.png
    byte for byte (dev-only: needs Pillow)."""
    import hashlib
    pytest.importorskip('PIL')
    from denngl_passes.veg_lib import bake
    d = ROOT / 'assets' / 'veg'
    out = tmp_path / 'veg_impostors.png'
    bake.impostors(str(d / 'veg_leaf_atlas.png'), str(d / 'veg_bark.jpg'), str(out))
    assert hashlib.sha256(out.read_bytes()).hexdigest() == hashlib.sha256((d / 'veg_impostors.png').read_bytes()).hexdigest()


# -- x11 impostor artifacts: moss blocks, cross-cell mips, dark fringes --------------------
def test_qb_veg_impostor_moss_is_strands_not_blocks():
    """The gray blocks in the far tree line (v6 dusk shot) were the live oak impostor's Spanish
    moss baked as solid alpha-150 veils (opaque after the card's alpha test).  The bake now draws
    the shader's strands: moss texels in the oak cell are thin (<= 30% have a full 3x3 moss
    neighbourhood; the veils were 82%) and no texel is a half-opaque veil."""
    from denngl_passes.veg_lib import bake
    from denngl_passes.veg_lib import meshes as vm
    if 'a' not in _IMP:
        _IMP['a'] = _png_rgba(ROOT / 'assets' / 'veg' / 'veg_impostors.png')
    x0, y0, w, h = vm.impostor_rect_px(vm.M_OAK)
    c = _IMP['a'][y0:y0 + h, x0:x0 + w].astype('f8')
    mr, mg, mb = bake.MOSS_RGB
    g1 = np.maximum(c[..., 1], 1.0)
    m = (c[..., 3] > 127) & (np.abs(c[..., 0] / g1 - mr / mg) < 0.05) & (np.abs(c[..., 2] / g1 - mb / mg) < 0.05)
    assert m.sum() > 500 * (w * h) / (512 * 302)                      # the moss is still there (per cell area, QB-15x16 320 px)
    inner = m[1:-1, 1:-1].copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            inner &= m[1 + dy:h - 1 + dy, 1 + dx:w - 1 + dx]
    assert inner.sum() <= 0.3 * m.sum(), (int(inner.sum()), int(m.sum()))
    veil = (c[..., 3] >= 145) & (c[..., 3] <= 155) & m
    assert veil.sum() <= 0.05 * m.sum()
    src = (ROOT / 'denngl_passes' / 'veg_lib' / 'bake.py').read_text(encoding='utf-8')
    assert '+ (150,)' not in src and 'src = moss_tex' in src


def test_qb_veg_moss_alpha_twin_matches_shader():
    """bake.moss_alpha is the numpy twin of veg_leaf.glsl veg_moss_alpha (same constants)."""
    from denngl_passes.veg_lib import bake
    lib = _src('veg_leaf.glsl')
    for frag in ('uv.x * 7.0 + 0.18 * sin(uv.y * 17.0 + uv.x * 3.0)', '0.45 + 0.55 * veg_hash(vec2(id, 7.0))',
                 '0.32 * (1.0 - 0.6 * down / len)', 'vec2(127.1, 311.7)', '43758.5453'):
        assert frag in lib, frag
    u, v = np.meshgrid(np.linspace(0.01, 0.99, 64), np.linspace(0.01, 0.99, 64))
    a = bake.moss_alpha(u, v)
    assert set(np.unique(a).tolist()) <= {0.0, 1.0} and 0.2 < a.mean() < 0.7
    assert a[v > 0.97].mean() > a[v < 0.1].mean()                     # strands hang from the top


def test_qb_veg_card_mips_stay_in_cell_and_unweight_alpha():
    """Card sampling: derivatives taken before any discard, footprint capped at the 4 px gutter
    (textureGrad), uv inset IMPOSTOR_INSET px inside the cell with the quad shrunk by the same
    fraction (scale unchanged), filtered rgb un-weighted by alpha (transparent texels are 0)."""
    from denngl_passes.veg_lib import meshes as vm
    frag = _src('veg_card.frag.glsl')
    body = frag[frag.index('void main()'):]
    assert body.index('dFdx(v_uv)') < body.index(') discard;')
    assert re.search(r'#define IMP_GUTTER_TEXELS (\d+(\.\d*)?)', frag).group(1).startswith(str(vm.IMPOSTOR_GUTTER))
    assert 'textureGrad(u_impostors, v_uv, dx * kf, dy * kf)' in frag and 'texture(u_impostors' not in frag
    assert 'textureGrad(u_impostors, v_uv2, dx * kf, dy * kf)' in frag and 'mix(ta, tb, v_vw)' in frag
    assert 'tx.rgb /= max(tx.a, 1e-3);' in frag
    vert = _src('veg_card.vert.glsl')
    assert 'uniform vec2 u_card_inset' in vert and 'mix(ra.xy + u_card_inset, ra.zw - u_card_inset, v_luv)' in vert
    assert '(1.0 - 2.0 * fr.x)' in vert and '(fr.y + in_corner.y * (1.0 - 2.0 * fr.y))' in vert
    vp = (ROOT / 'denngl_passes' / 'veg_plants.py').read_text(encoding='utf-8')
    assert "'u_card_inset': vm.impostor_inset_uv()" in vp
    # a mip-2 tap (4 px texel blocks, bilinear) from IMPOSTOR_INSET px inside never reaches the neighbour
    assert vm.IMPOSTOR_INSET >= 2 and vm.IMPOSTOR_INSET + 2 <= vm.IMPOSTOR_GUTTER + 2 and vm.IMPOSTOR_GUTTER >= 4
    W, H = vm.impostor_atlas()['size']
    assert np.allclose(vm.impostor_inset_uv(), (vm.IMPOSTOR_INSET / W, vm.IMPOSTOR_INSET / H))
    if 'a' not in _IMP:
        _IMP['a'] = _png_rgba(ROOT / 'assets' / 'veg' / 'veg_impostors.png')
    a = _IMP['a']
    assert not a[a[..., 3] == 0][:, :3].any()                         # premise of the un-weighting
