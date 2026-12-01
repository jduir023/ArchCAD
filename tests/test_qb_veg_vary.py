"""QB-15x16 per-instance tree variation: age mix (young / mature), proportions, lean, hue, on top
of the placement's yaw / scale / tint; impostor cards that follow it (8 azimuth views, lean,
proportions, tint); shadows and sway that follow the instance transform; CQ's yard rules R0-R6
(tests/test_cq_rend_general.py) with the variation active.

GL check (near meshes vs far cards for the same plants) runs with QB_VEG_GL=1."""
from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
GL = os.environ.get('QB_VEG_GL') == '1'
CASES = ['gen:house_garage', 'gen:lshape', 'gen:oddangle', 'gen:twostory', 'gen:large', 'preset:30x40x12 + Shop/Office',
         'fixture:test_data/wren-test-house-20261127.acad']
_SITES = {}


def _site(case):
    if case not in _SITES:
        import tests.test_cq_rend_general as G
        from denngl_passes.veg_lib.common import site_from_scene
        try:
            faces, opts = G.load_plan(case)
        except AssertionError:
            pytest.skip(case + ' not available')
        _SITES[case] = (site_from_scene(G.denngl_scene(faces, opts)), faces, opts)
    return _SITES[case]


def _place(site, tier='high'):
    from denngl_passes.veg_lib.scatter import place
    from denngl_passes.veg_lib.common import veg_tier
    from denngl_passes import tiers
    return place(site, veg_tier(tiers.TIERS[tier]))


def _src(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


@pytest.mark.parametrize('case', CASES)
def test_qb_vary_deterministic_and_order_free(case):
    """Same plan -> same variation, every run; the variation of a plant depends on its position
    only (shuffling the rows shuffles the result), not on a draw order or a global RNG."""
    from denngl_passes.veg_lib import scatter as S
    site = _site(case)[0]
    if site is None:
        pytest.skip('no site')
    a, b = _place(site), _place(site)
    assert np.array_equal(a, b) and a.shape[1] == S.INST_FLOATS
    base = a[:, :S.BASE_FLOATS].copy()
    # rebuild the placement columns (vary changes scale only for young plants, and the tint)
    v1 = S.vary(base, site)
    perm = np.random.default_rng(0).permutation(len(base))
    v2 = S.vary(base[perm], site)
    assert np.array_equal(v1[perm], v2)
    for c in (0, 1, 2, 3, 8, 9, 10):                     # position, yaw, class, seed, species untouched
        assert np.array_equal(v1[:, c], base[:, c])


@pytest.mark.parametrize('case', CASES)
def test_qb_vary_inside_bounds_and_age_mix_present(case):
    from denngl_passes.veg_lib import scatter as S
    from denngl_passes.veg_lib.meshes import SHRUB
    site = _site(case)[0]
    if site is None:
        pytest.skip('no site')
    inst = _place(site)
    base = inst[:, :S.BASE_FLOATS].copy()
    base[:, 4] = np.where(inst[:, S.AGE_COL] < 0.5, np.nan, inst[:, 4])   # mature scale = placement scale
    kinds = np.array([S.kind_of(s) for s in inst[:, S.SPECIES_COL]])
    tall = kinds != 'shrub'
    tl = inst[:, 8] >= S.TREELINE_SPECIES_FLAG
    assert set(np.unique(inst[:, S.AGE_COL])) <= {0.0, 1.0}
    yg = tall & (inst[:, S.AGE_COL] == 0.0)
    for grp in (tall & ~tl, tall & tl):
        n = int(grp.sum())
        if n >= 2:                                         # the mix is there in every group of 2+
            ny = int((grp & yg).sum())
            assert 1 <= ny <= n - 1, (case, n, ny)
            assert ny == min(max(int(round(S.YOUNG_FRAC * n)), 1), n - 1)
    # young plants: AGE_SCALE of a placement scale, slimmer and taller in proportion
    from denngl_passes.veg_lib.scatter import SCALE
    for i in np.nonzero(yg)[0]:
        sp = int(inst[i, S.SPECIES_COL])
        lo, hi = SCALE.get(sp, (0.8, 1.2)) if not tl[i] else (0.8, 1.2)
        assert lo * S.AGE_SCALE[0] - 1e-5 <= inst[i, 4] <= hi * S.AGE_SCALE[1] + 1e-5, (case, i)
        assert S.YOUNG_W[0] - 1e-6 <= inst[i, S.WMUL_COL] <= S.YOUNG_W[1] + 1e-6
        assert S.YOUNG_H[0] - 1e-6 <= inst[i, S.HMUL_COL] <= S.YOUNG_H[1] + 1e-6
    mt = tall & ~yg
    assert (inst[mt, S.WMUL_COL] >= S.MATURE_W[0] - 1e-6).all() and (inst[mt, S.WMUL_COL] <= 1.0 + 1e-6).all()
    assert (inst[mt, S.HMUL_COL] >= S.MATURE_H[0] - 1e-6).all() and (inst[mt, S.HMUL_COL] <= S.MATURE_H[1] + 1e-6).all()
    # lean: inside its kind's range, the top away from the house (+- LEAN_SPREAD)
    hx0, hy0, hx1, hy1 = site.house
    cx, cy = (hx0 + hx1) / 2, (hy0 + hy1) / 2
    for i in range(len(inst)):
        lx, ly = float(inst[i, S.LEAN_COL]), float(inst[i, S.LEAN_COL + 1])
        a = math.hypot(lx, ly)
        lo, hi = S.LEAN[kinds[i]]
        assert lo - 1e-5 <= a <= hi + 1e-5, (case, kinds[i], a)
        if a > 1e-4:
            away = math.atan2(inst[i, 1] - cy, inst[i, 0] - cx)
            d = (math.atan2(ly, lx) - away + math.pi) % (2 * math.pi) - math.pi
            assert abs(d) <= S.LEAN_SPREAD + 1e-4
    # tint: clamped, and the hue turn keeps the tint's grey level (only the age tone moves it)
    assert (inst[:, 5:8] >= S.TINT_CLAMP[0] - 1e-6).all() and (inst[:, 5:8] <= S.TINT_CLAMP[1] + 1e-6).all()
    # shrubs: a planted row stays matched - no age, lean or proportion change, scale untouched
    sh = inst[:, 8] == SHRUB
    assert (inst[sh, S.AGE_COL] == 1).all() and not inst[sh, S.LEAN_COL:S.LEAN_COL + 2].any()
    assert (inst[sh, S.WMUL_COL] == 1).all() and (inst[sh, S.HMUL_COL] == 1).all()


def test_qb_vary_spread_is_visible_and_hue_is_luminance_neutral():
    """Across the test plans the trees are no longer uniform: height (scale x height mul) spans
    >= 1.8x, lean reaches >= 6 deg on palms, hue turns by both signs; the hue rotation alone keeps
    the mean channel within 1%."""
    from denngl_passes.veg_lib import scatter as S
    h, lean_palm, rows = [], [], []
    for case in CASES:
        site = _site(case)[0]
        if site is None:
            continue
        inst = _place(site)
        kinds = np.array([S.kind_of(s) for s in inst[:, S.SPECIES_COL]])
        t = kinds != 'shrub'
        h.extend((inst[t, 4] * inst[t, S.HMUL_COL]).tolist())
        lean_palm.extend(np.hypot(inst[kinds == 'palm', S.LEAN_COL], inst[kinds == 'palm', S.LEAN_COL + 1]).tolist())
        rows.append(inst)
    assert max(h) / min(h) >= 1.8, (min(h), max(h))
    assert max(lean_palm) >= math.radians(6.0)
    rgb = np.array([[0.85, 0.95, 0.75]] * 7)
    out = S._hue_rotate(rgb, np.array([-10, -5, -1, 0, 1, 5, 10], 'f8'))
    assert np.allclose(out.mean(1), rgb.mean(1), atol=0.01 * rgb.mean())
    assert not np.allclose(out[0], out[-1])


def test_qb_vary_crowns_stay_inside_the_placement_sizes():
    """No plant gets wider than the placement rules sized it for (the cross-bed spacing, live-oak
    crown clearance and tree-wall clearance assume the placement scale): scale x width mul <=
    the species' placement maximum; shrub scales are exactly the placement's."""
    from denngl_passes.veg_lib import scatter as S
    for case in CASES:
        site = _site(case)[0]
        if site is None:
            continue
        inst = _place(site)
        near = inst[:, 8] < S.TREELINE_SPECIES_FLAG
        for row in inst[near]:
            sp = int(row[S.SPECIES_COL])
            hi = max(S.SCALE.get(sp, (1.0, 1.2))[1], S.END_SCALE.get(sp, (0, 0))[1])
            assert row[4] * row[S.WMUL_COL] <= hi + 1e-5, (case, sp, row[4], row[S.WMUL_COL])


def test_qb_vary_cross_bed_spacing_kept():
    """QB-15x8 cross-bed rule still holds with the variation: shrubs of different beds stay
    CROSS_BED_K x (canopy radii) apart."""
    from denngl_passes.veg_lib import scatter as S
    from denngl_passes.veg_lib.meshes import SHRUB
    for case in CASES:
        site = _site(case)[0]
        if site is None or not getattr(site, 'fbeds', None):
            continue
        inst = _place(site)
        sh = inst[inst[:, 8] == SHRUB]
        from denngl_passes.veg_lib.yard import rect_dist
        own = [min(range(len(site.fbeds)), key=lambda b: rect_dist(r[0], r[1], site.fbeds[b].rect)) for r in sh]
        for i in range(len(sh)):
            for j in range(i):
                if own[i] == own[j]:
                    continue
                d = math.hypot(sh[i, 0] - sh[j, 0], sh[i, 1] - sh[j, 1])
                need = S.cross_bed_min(sh[i, S.SPECIES_COL], sh[i, 4], sh[j, S.SPECIES_COL], sh[j, 4])
                assert d >= need - 0.5, (case, d, need)


@pytest.mark.parametrize('case', CASES)
def test_qb_vary_r0_r6_hold_with_variation(case):
    """CQ's yard rules R0-R6 (test_cq_rend_general.check, the real faces) on each plan with the
    variation active (placement table has the QB-15x16 columns)."""
    import tests.test_cq_rend_general as G
    from denngl_passes.veg_lib import scatter as S
    site, faces, opts = _site(case)
    fails, info = G.check(faces, opts, tier='high')
    assert fails == [], (case, fails[:4])
    if site is not None and info.get('plants'):
        assert _place(site).shape[1] == S.INST_FLOATS


def test_qb_vary_gpu_rows_carry_the_transform():
    """Draw rows (main, cards, shadow casters) = i0 (x, y, z, yaw), i1 (scale, tint), i2 (class,
    seed, species, fade), i3 (lean x, lean y, width mul, height mul); 11-column tables still work."""
    from denngl_passes.veg_plants import draw_rows, DRAW_FLOATS
    from denngl_passes.veg_lib import scatter as S
    inst = np.arange(S.INST_FLOATS * 3, dtype='f4').reshape(3, S.INST_FLOATS)
    r = draw_rows(inst, np.array([0.25, 0.5, 0.75], 'f4'))
    assert r.shape == (3, DRAW_FLOATS) == (3, 16)
    assert np.array_equal(r[:, :11], inst[:, :11]) and np.allclose(r[:, 11], (0.25, 0.5, 0.75))
    assert np.array_equal(r[:, 12:16], inst[:, S.LEAN_COL:S.LEAN_COL + 4])
    old = np.ones((2, 11), 'f4')
    r2 = draw_rows(old)
    assert np.array_equal(r2[:, 12:16], np.tile([0, 0, 1, 1], (2, 1))) and (r2[:, 11] == 1).all()
    vp = _src('denngl_passes/veg_plants.py')
    assert vp.count("'4f 4f 4f 4f/i', ('in_i0', 'in_i1', 'in_i2', 'in_i3')") == 3   # near, card, shadow
    assert "'veg_shadow': ('veg_plant.vert', 'veg_shadow.frag')" in vp            # shadows: same transform


def test_qb_vary_shaders_share_one_transform_and_sway_with_height():
    wind = _src('shaders/veg_wind.glsl')
    for fn in ('vec3 veg_lean(vec3 q, vec2 lean)', 'vec3 veg_xform(vec3 p, vec4 i0, float scale, vec4 i3)',
               'vec3 veg_xform_n(vec3 n, vec4 i0, vec4 i3)'):
        assert fn in wind
    vert = _src('shaders/veg_plant.vert.glsl')
    assert 'in vec4 in_i3;' in vert and 'veg_xform(in_pos, in_i0, scale, in_i3)' in vert
    assert 'veg_xform_n(in_nrm, in_i0, in_i3)' in vert and 'float sh = scale * in_i3.w;' in vert
    assert vert.count(', sh, u_time) * sh;') == 1 and vert.count(', sh, u_prev_time) * sh;') == 1
    card = _src('shaders/veg_card.vert.glsl')
    assert 'in vec4 in_i3;' in card and 'u_card_ext[sp] * in_i1.x * in_i3.zw' in card
    assert 'veg_lean(o, in_i3.xy)' in card and 'float sh = in_i1.x * in_i3.w;' in card
    assert 'veg_rotate(vec3(c, 0.0), -in_i0.w)' in card and 'flip' not in card                # yaw picks the view
    from denngl_passes.veg_lib import meshes as vm
    assert '#define VEG_VIEWS %d' % vm.IMPOSTOR_VIEWS in card


def _lean_np(q, lean):
    a = float(np.hypot(*lean))
    if a < 1e-5:
        return q
    k = np.array([-lean[1], lean[0], 0.0]) / a
    return q * math.cos(a) + np.cross(k, q) * math.sin(a) + k * np.dot(k, q) * (1 - math.cos(a))


def test_qb_vary_lean_tilts_the_top_away_and_keeps_length():
    """Python mirror of veg_lean: the top moves along the lean vector by h sin(a), length kept,
    the root stays put."""
    q = np.array([0.0, 0.0, 300.0])
    for lean in ((0.1, 0.0), (0.0, -0.05), (0.06, 0.08)):
        t = _lean_np(q, lean)
        a = math.hypot(*lean)
        assert abs(np.linalg.norm(t) - 300.0) < 1e-6
        assert np.allclose(t[:2], np.array(lean) / a * 300.0 * math.sin(a))
    assert np.allclose(_lean_np(np.zeros(3), (0.1, 0.1)), 0.0)


def test_qb_vary_card_view_matches_the_bake_convention():
    """Python mirror of veg_card.vert's view pick: a plant turned by yaw, seen from plan direction
    c, shows bake view k where meshes.view_mesh(m, k) is the mesh turned so that c (in the plant's
    frame) maps to the bake direction (0, -1)."""
    from denngl_passes.veg_lib import meshes as vm
    V = vm.IMPOSTOR_VIEWS
    for yaw in (0.0, 0.7, 2.9, -1.3):
        for k in range(V):
            ang = -math.pi / 2 + 2 * math.pi * k / V + yaw        # camera direction in plan
            c = np.array([math.cos(ang), math.sin(ang)])
            cy, sy = math.cos(-yaw), math.sin(-yaw)
            cl = np.array([cy * c[0] - sy * c[1], sy * c[0] + cy * c[1]])
            f = ((math.atan2(cl[1], cl[0]) + 0.5 * math.pi) / (2 * math.pi) * V) % V
            assert abs(((f + 0.5) % V) - 0.5 - k) < 1e-6 or abs(f - k) < 1e-6 or abs(f - V) < 1e-6 and k == 0
    v0, _ = vm.view_mesh(vm.M_OAK, 0)
    v2, _ = vm.view_mesh(vm.M_OAK, 2)                               # quarter turn: x -> -y ... (rotation -90)
    raw, _ = vm.family_mesh(vm.M_OAK)
    assert np.allclose(v0[:, :6], raw[:, :6])
    assert np.allclose(v2[:, 0], raw[:, 1], atol=1e-3) and np.allclose(v2[:, 1], -raw[:, 0], atol=1e-3)


@pytest.mark.skipif(not GL, reason='QB_VEG_GL=1 runs the standalone-context GL check')
def test_qb_vary_gl_far_cards_match_near_meshes():
    """Same plants, same camera: forced near meshes vs forced far cards (plant shadows off), masks
    against a no-plant frame; the three tallest plants of gen:house_garage from 4 azimuths at
    70 ft: silhouette IoU >= 0.78 each, >= 0.84 on average (shot to shot noise is the leaf
    flutter / transmission the card does not have)."""
    import moderngl
    from tests._offscreen import app
    from tests._qb_qt import close_and_delete
    from mainwindow import MainWindow
    import scene3d
    import viewer3d_denngl as vd
    from denngl_passes._headless import HeadlessRenderer
    from tests._general_plans import plan_items
    app()
    win = MainWindow()
    try:
        win._canvas.new_project()
        win._canvas.paste_items(plan_items('house_garage'), 0.0, 0.0)
        app().processEvents()
        faces = win._build_3d_faces('gable', rich=True)[0]
    finally:
        close_and_delete(win)
    sc = scene3d.build_scene(faces)
    sc.scatter = vd._ground_scatter(sc)
    W, H = 640, 360
    kw = {'backend': 'egl'} if os.name != 'nt' else {}
    ctx = moderngl.create_standalone_context(require=330, **kw)
    r = HeadlessRenderer(ctx, W, H, tier='high')
    try:
        r.load_scene(sc)
        pl = next(p for p in r.passes if p.name == 'veg_plants')
        orig = pl._vt
        mode = {'m': None}

        def vt(frame):
            v = dict(orig(frame))
            v['veg_shadows'] = False
            if mode['m'] == 'near':
                v['veg_lod_near_ft'] = 1e5
            elif mode['m'] == 'far':
                v['veg_lod_near_ft'] = 0.01
            elif mode['m'] == 'none':
                v['veg_plants'] = False
            return v
        pl._vt = vt

        def shot(m, eye, tgt):
            mode['m'] = m
            pl._draw_memo = pl._lod_memo = None
            for _ in range(5):
                fr = r.make_frame(eye=eye, target=tgt, hour=13.0, t=0.0)
                fr.frame_index = 0
                r.render(fr)
            return np.asarray(r.read_rgb()).astype('f8')
        shot('near', (0, -2000, 1500), (0, 0, 0))
        inst = pl.inst
        tall = inst[(inst[:, 8] < 8) & (inst[:, 8] != 2)]
        assert len(tall) >= 3
        ious = []
        for t in tall[np.argsort(-tall[:, 4])[:3]]:
            hgt = 30 * 12.0 * float(t[4]) * float(t[15])
            for az in (0.3, 1.9, 3.4, 5.0):
                eye = (float(t[0] + math.cos(az) * 840), float(t[1] + math.sin(az) * 840), float(t[2] + 0.45 * hgt))
                tgt = (float(t[0]), float(t[1]), float(t[2] + 0.45 * hgt))
                bg, nr, fa = shot('none', eye, tgt), shot('near', eye, tgt), shot('far', eye, tgt)
                mn, mf = np.abs(nr - bg).max(-1) > 12, np.abs(fa - bg).max(-1) > 12
                ious.append((mn & mf).sum() / max((mn | mf).sum(), 1))
        assert min(ious) >= 0.78 and np.mean(ious) >= 0.84, np.round(ious, 3)
    finally:
        r.release()
        ctx.release()
