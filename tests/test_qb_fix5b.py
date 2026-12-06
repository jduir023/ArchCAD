"""QB Batch 5, second set (assessment 2026-12-06 P2/P3 rows and the owner's
roof / siding material rule). Each rule runs over generated plans and every
building type, never one fixture."""
import numpy as np
import pytest

import viewer3d as v3
from scene3d import build_scene, shingle_drip_edges, gable_snaps, gable_roof_clips
from tests._general_plans import plan_items

PLANS = ('shed', 'lshape', 'ushape', 'twostory', 'house_garage')
CAM = {'az': 0.85, 'el': 0.58, 'center': np.zeros(3)}


def _faces(plan, metal_walls=False, **kw):
    items = []
    for d in plan_items(plan):
        d = dict(d)
        if metal_walls and d.get('type') == 'wall':
            d['cladding'] = 'metal'
            d['color'] = '#7a2a22'
        items.append(d)
    kw.setdefault('rich', True)
    try:
        return v3.build_model(items, stories=2 if plan == 'twostory' else 1, **kw)
    finally:
        v3._RICH = False


def _scene(faces, **filters):
    f = {'stage': 'furnished', 'style': 'shaded', 'framing': True, 'fixtures': True}
    f.update(filters)
    return build_scene(faces, CAM, 'exterior', f)


TYPES = [('stick', None), ('pole', {'wall_cladding': 'metal'}), ('pole', {'wall_cladding': 'board_batten'})]


@pytest.mark.parametrize('roofing', ['shingles', 'metal'])
@pytest.mark.parametrize('structure,pole', TYPES)
@pytest.mark.parametrize('plan', PLANS)
def test_owner_rule_roof_material_and_no_metal_trim_on_shingles(plan, structure, pole, roofing):
    sc = _scene(_faces(plan, roofing=roofing, structure=structure, pole=pole, roof_style='gable'))
    ridge = [m.material for m in sc.meshes if m.part in ('ridge', 'ridge_cap')]
    roofk = {m.material.split(':')[0] for m in sc.meshes if m.part == 'roof'}
    drips = [m for m in sc.meshes if m.part == 'drip_edge']
    if roofing == 'shingles':
        assert roofk == {'shingle'}, roofk
        assert ridge and all(k.startswith('shingle:') for k in ridge), ridge
        assert not any(m.part == 'ridge_cap' for m in sc.meshes)
        assert drips, 'a shingled roof gets drip edge'
    else:
        assert roofk <= {'metalroof', 'macdroof'} and roofk, roofk
        assert all(k.split(':')[0] in ('metalroof', 'macdroof') for k in ridge), ridge
        assert not drips
    assert not any(k.startswith('trimpaint') for k in ridge)


@pytest.mark.parametrize('style', ['gable', 'hip'])
@pytest.mark.parametrize('plan', PLANS)
def test_drip_edge_only_on_outer_eaves_and_rakes(plan, style):
    faces = _faces(plan, roofing='shingles', roof_style=style)
    roofs = []
    for f in faces:
        if f['m'] == 'roof':
            n = np.cross(np.subtract(f['v'][1], f['v'][0]), np.subtract(f['v'][2], f['v'][0]))
            ln = np.linalg.norm(n)
            if ln > 1e-9:
                n = n / ln
                roofs.append((f['v'], tuple(n if n[2] >= 0 else -n)))
    quads = shingle_drip_edges(roofs)
    assert quads
    eave_z = min(p[2] for vs, _n in roofs for p in vs)
    peaks = [max(p[2] for p in vs) for vs, _n in roofs]
    for poly, _n in quads:
        zs = [p[2] for p in poly]
        # Never along a ridge or hip top: the highest drip point is a rake
        # running up to the peak, so its lowest point is near an eave or rake.
        assert min(zs) < max(peaks) - 1.0
        assert min(zs) >= eave_z - v3_drip() - 0.5


def v3_drip():
    from scene3d import DRIP_DROP_IN
    return DRIP_DROP_IN


@pytest.mark.parametrize('plan', PLANS)
def test_gable_end_follows_the_wall_cladding_on_a_house(plan):
    sc = _scene(_faces(plan, metal_walls=True, roofing='metal', roof_style='gable'))
    gk = {m.material.split(':')[0] for m in sc.meshes if m.part == 'gable'}
    assert gk and gk <= {'metalwall', 'macdroof'}, gk
    sc2 = _scene(_faces(plan, roofing='shingles', roof_style='gable'))
    gk2 = {m.material.split(':')[0] for m in sc2.meshes if m.part == 'gable'}
    assert gk2 == {'siding'}, gk2


# -- QB-A16 selection tint ------------------------------------------------------------------

def test_a16_selection_tint_contrasts_in_hue():
    from scene3d import SEL_EMISSIVE
    r, g, b = SEL_EMISSIVE
    assert r >= 0.1 and r > g > b, SEL_EMISSIVE       # warm, not the roof's own blue
    assert 0.2126 * r + 0.7152 * g + 0.0722 * b >= 0.06


@pytest.mark.parametrize('plan', ['shed', 'lshape', 'twostory'])
def test_a16_selected_floor_shows_at_framing(plan):
    faces = _faces(plan, roofing='shingles', roof_style='gable', foundation='crawl')
    sel = tuple(v3.sel_tint_for('floor')) if hasattr(v3, 'sel_tint_for') else ('m:floor',)
    sc = _scene(faces, stage='framing', sel_mats=sel)
    tinted = [m for m in sc.meshes if m.material.endswith('|sel')]
    assert any(m.part == 'floor' or m.material.startswith('floorwood') for m in tinted), \
        sorted({(m.part, m.material) for m in tinted})[:8]


# -- QB-A17 stage timing follows a real build ------------------------------------------------

def test_a17_stage_spans_follow_a_real_build():
    S, Q = v3._STAGE_SPAN, v3._SEQ_SPAN
    roofing = [k for _l, k in v3.BUILD_SEQUENCE].index('seq_roofing')
    walls = [k for _l, k in v3.BUILD_SEQUENCE].index('seq_walls')
    assert S['floor'][0] == 0                                  # decked before the walls
    assert S['beam'] == S['post'] and Q['beam'][1] >= Q['post'][1]
    for m in v3._UPPER_FLOOR_FRAMING:
        assert Q[m][1] >= Q['stud'][1] >= walls               # joists stay through wall framing
    assert Q['fascia'][0] <= roofing and Q['soffit'][0] <= roofing
    assert Q['ridge'][0] == roofing


@pytest.mark.parametrize('plan', PLANS)
def test_a17_posts_never_stand_without_their_beam(plan):
    faces = _faces(plan, roofing='shingles', foundation='piers')
    mats = {v3.stage_mat(f) for f in faces}
    if not ({'post', 'beam'} <= mats):
        pytest.skip('no post-and-beam floor on this plan')
    for _lab, key in list(v3.BUILD_STAGES) + list(v3.BUILD_SEQUENCE):
        r = v3._STAGE_RANK.get(key, 4)
        if v3._stage_allows('post', r):
            assert v3._stage_allows('beam', r), key


# -- CQ-10 one ordered renderer chain: DennGL -> Quick 3D -> Classic 3D ----------------------

def _standin_quick(monkeypatch, ok=True):
    from PySide6.QtCore import Signal
    import viewer3d_quick as vq

    class StandInQuick(v3.Viewer3DWidget):
        failed = Signal(str)
        renderer_name = 'quick'

        def __init__(self, parent=None, load_qml=True):
            super().__init__(parent)
            self._standin_internal = 'quick-only'

    monkeypatch.setattr(vq, 'QuickViewer3DWidget', StandInQuick)
    monkeypatch.setattr(vq, 'quick_available', lambda: (ok, '' if ok else 'stand-in: no Quick'))
    return StandInQuick


def _dialog(plan='shed'):
    from tests._offscreen import app
    app()
    return v3.Viewer3DDialog(_faces(plan, rich=False), renderer='classic')


def test_cq10_denngl_failure_goes_to_quick_then_classic(monkeypatch):
    StandIn = _standin_quick(monkeypatch, ok=True)
    dlg = _dialog()
    try:
        old = dlg._view
        old._cam['az'] = 1.234
        old._denngl_only = 'gl'
        dlg.renderer_kind = 'denngl'                   # as if DennGL had started
        dlg._quick_failed('GL 3.3 context lost')
        q = dlg._view
        assert type(q) is StandIn and dlg.renderer_kind == 'quick'
        assert q._cam['az'] == 1.234                   # shared view state carried over
        assert not hasattr(q, '_denngl_only')          # renderer internals do not cross
        assert q._standin_internal == 'quick-only'
        q.failed.emit('scene graph: device lost')      # Quick fails too
        assert type(dlg._view) is v3.Viewer3DWidget and dlg.renderer_kind == 'classic'
        assert [k for k, _r in dlg.renderer_log] == ['denngl', 'quick']
        assert 'DennGL unavailable' in dlg._hint.text() and 'Quick 3D unavailable' in dlg._hint.text()
    finally:
        dlg.close()


def test_cq10_denngl_failure_skips_an_unavailable_quick(monkeypatch):
    _standin_quick(monkeypatch, ok=False)
    dlg = _dialog()
    try:
        dlg.renderer_kind = 'denngl'
        dlg._quick_failed('GL 3.3 context lost')
        assert type(dlg._view) is v3.Viewer3DWidget and dlg.renderer_kind == 'classic'
        assert [k for k, _r in dlg.renderer_log] == ['denngl', 'quick']
    finally:
        dlg.close()


# -- CQ-22 Interior / Cutaway: the cut is rebuilt once per orbit drag, on release ------------

@pytest.mark.parametrize('mode,cutaway', [('interior', False), ('exterior', True)])
def test_cq22_cut_views_hold_the_scene_key_during_a_drag(mode, cutaway):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from tests._offscreen import app
    import viewer3d_denngl as vd
    import viewer3d_quick as vq
    app()
    w = v3.Viewer3DWidget()
    try:
        w.set_model(_faces('lshape', rich=False))
        w._mode = mode
        w._cutaway = cutaway
        keys = {}
        for name, cls in (('quick', vq.QuickViewer3DWidget), ('denngl', vd.DennGLWidget)):
            keys[name] = lambda cls=cls: cls._geometry_key(w)
        k0 = {n: f() for n, f in keys.items()}
        L, NB, NM = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier
        c = QPointF(200, 200)
        w.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, c, c, L, L, NM))
        for i in range(1, 30):
            p = QPointF(200 + 8 * i, 200)
            v3.Viewer3DWidget.mouseMoveEvent(w, QMouseEvent(QEvent.Type.MouseMove, p, p, NB, L, NM))
            assert {n: f() for n, f in keys.items()} == k0      # no rebuild mid-drag
        w.mouseReleaseEvent(QMouseEvent(QEvent.Type.MouseButtonRelease, p, p, L, NB, NM))
        k1 = {n: f() for n, f in keys.items()}
        assert all(k1[n] != k0[n] for n in k1)                  # one rebuild after release
    finally:
        w.deleteLater()


# -- QB-A20 US 3-tab shingle: 36 in strip, 5 in exposure -------------------------------------

def test_a20_shingle_courses_are_us_five_inch():
    from pathlib import Path
    import scene3d
    spec = scene3d.MaterialResolver({}).spec('shingle:#3a3d42')
    assert spec.tile == (36.0, 30.0)                      # six 5 in courses, three 12 in tabs
    glsl = (Path(scene3d.__file__).parent / 'shaders' / 'material.glsl').read_text()
    body = glsl.split('void proc_asphalt')[1].split('\n}\n')[0]
    assert 'SHINGLE_EXPOSURE_IN = 5.0' in glsl and '5.625' not in body
    assert 'inch.y / SHINGLE_EXPOSURE_IN' in body and 'inch.x / 12.0' in body


# -- QB-A19 OSB sheathing shows 4x8 panel joints ---------------------------------------------

def test_a19_osb_panel_joints_on_a_staggered_4x8_grid():
    import scene3d
    import pbr_materials as pm
    spec = scene3d.MaterialResolver({}).spec('osb')
    assert spec.tile == (96.0, 96.0)
    m = pm.resolve(spec)
    assert m['set'] == 'Chipboard005' and m['panel'] == (1.0, 0.5, 0.5, 1.0)
    assert m['uv_scale'] == (96.0 / 36.0, 96.0 / 36.0)         # chips stay at true size
    _h, alb = scene3d.texture_maps('osb', 256)[:2]
    lum = np.asarray(alb, float).mean(axis=2) if np.ndim(alb) == 3 else np.asarray(alb, float)
    field = float(np.median(lum))
    assert lum[0, 60:200].mean() < 0.7 * field                   # course joint (48 in rows)
    assert lum[128, 60:200].mean() < 0.7 * field
    assert lum[20:110, 0].mean() < 0.7 * field                   # end joint, lower course at u = 0
    assert lum[150:240, 128].mean() < 0.7 * field                # upper course staggered 48 in
    assert lum[150:240, 0].mean() > 0.85 * field                 # ...and not at u = 0
    from pathlib import Path
    glsl = (Path(scene3d.__file__).parent / 'shaders' / 'material.glsl').read_text()
    assert 'panel_joints(uv_tile, s)' in glsl
    base = (Path(scene3d.__file__).parent / 'denngl_passes' / 'base.py').read_text()
    assert "'u_panel'" in base


@pytest.mark.parametrize('plan', PLANS)
@pytest.mark.parametrize('structure,pole', TYPES)
def test_a22_gable_sheets_sit_on_the_wall_face(plan, structure, pole):
    """QB-A22: the gable triangle is drawn on the outer wall face, so there is no
    3 in step (dark band) level with the eaves. Houses are already flush."""
    faces = _faces(plan, structure=structure, pole=pole, roof_style='gable', roofing='metal')
    mv = gable_snaps(faces)
    gables = [f for f in faces if f.get('m') == 'gable']
    assert gables
    walls = [f for f in faces if f.get('m') == 'wall_ext' and f.get('side') in ('ext', None)]
    for g in gables:
        d = np.asarray(mv.get(id(g), (0.0, 0.0, 0.0)))
        G = np.asarray(g['v'], float) + d
        n = np.cross(G[1] - G[0], G[2] - G[0]); n = n / np.linalg.norm(n)
        if abs(n[2]) > 0.2:
            continue
        gz = G[:, 2].min()
        t = np.array([-n[1], n[0], 0.0])
        span = float((G @ t).max() - (G @ t).min())
        cover = {}
        for w in walls:
            W = np.asarray(w['v'], float)
            if abs(W[:, 2].max() - gz) > 3.0:
                continue
            wn = np.cross(W[1] - W[0], W[2] - W[0])
            if np.linalg.norm(wn) < 1e-9:
                continue
            wn = wn / np.linalg.norm(wn)
            if abs(np.dot(wn, n)) < 0.98:
                continue
            ov = min((G @ t).max(), (W @ t).max()) - max((G @ t).min(), (W @ t).min())
            if ov > 1.0:
                k = round(float(np.dot(W.mean(axis=0) - G.mean(axis=0), wn)), 1)
                if abs(k) > 14.0:
                    continue
                cover[k] = cover.get(k, 0.0) + ov
        main = max(cover.items(), key=lambda kv: kv[1]) if cover else None
        if main is None or main[1] < 0.5 * span:
            continue                      # no wall under this gable (open end)
        assert abs(main[0]) <= 0.3, (plan, structure, g['v'], d, cover)
    if structure == 'stick':
        assert not mv
    else:
        assert mv
    _scene(faces)


def _roof_planes(faces):
    out = []
    for f in faces:
        if f.get('m') != 'roof':
            continue
        P = np.asarray(f['v'], float)
        n = np.cross(P[1] - P[0], P[2] - P[0])
        if np.linalg.norm(n) < 1e-9:
            continue
        n = n / np.linalg.norm(n)
        if abs(n[2]) < 0.2 or abs(n[2]) > 0.995:
            continue
        out.append((n, float(np.dot(n, P[0])), P))
    return out


@pytest.mark.parametrize('roofing', ['shingles', 'metal'])
@pytest.mark.parametrize('plan', PLANS)
@pytest.mark.parametrize('structure,pole', TYPES)
def test_rake_line_no_gable_siding_above_the_roof(plan, structure, pole, roofing):
    """P3 rake line after A01: no gable corner sticks up through the roof, so no
    light sliver of siding shows along the rakes. Every type, both roofings."""
    faces = _faces(plan, structure=structure, pole=pole, roof_style='gable', roofing=roofing)
    mv = gable_snaps(faces)
    cut = gable_roof_clips(faces, mv)
    roofs = _roof_planes(faces)
    poked = 0
    for g in (f for f in faces if f.get('m') == 'gable'):
        d = np.asarray(mv.get(id(g), (0.0, 0.0, 0.0)))
        raw = np.asarray(g['v'], float) + d
        vs = np.asarray(cut[id(g)], float) if id(g) in cut else raw
        for n, dd, P in roofs:
            x0, x1, y0, y1 = P[:, 0].min(), P[:, 0].max(), P[:, 1].min(), P[:, 1].max()
            for q in raw:
                h = (np.dot(n, q) - dd) / n[2]
                if x0 - 0.5 <= q[0] <= x1 + 0.5 and y0 - 0.5 <= q[1] <= y1 + 0.5 and 0.02 < h <= 3.0:
                    poked += 1
            for q in vs:
                h = (np.dot(n, q) - dd) / n[2]
                if x0 - 0.5 <= q[0] <= x1 + 0.5 and y0 - 0.5 <= q[1] <= y1 + 0.5:
                    assert not (0.03 < h <= 3.0), (plan, structure, tuple(q), h)
    if structure == 'stick':
        assert poked and cut, 'house gables should have needed the trim (base had the sliver)'
    _scene(faces)



@pytest.mark.parametrize('kind', ['deckwood', 'deckpt', 'deckcedar', 'deckcompg', 'deckcomps'])
def test_a08_deck_boards_are_textured_in_denngl(kind):
    """QB-A08: DennGL bound no maps for decking (flat tan slab); it now binds the
    procedural board maps, 5.5 in boards with 1/8 in gaps."""
    import scene3d
    import pbr_materials as pm
    spec = scene3d.MaterialResolver({}).spec('%s:#b08a5a' % kind)
    assert spec.tile == (50.625, 50.625) == scene3d.DECK_TILE
    assert abs(spec.tile[0] / scene3d.DECK_BOARDS - 5.625) < 1e-9
    m = pm.resolve(spec)
    assert m['maps'].get('albedo') and m['maps'].get('normal'), m
    assert m['tint_mode'] == 1 and m['stochastic'] is False and m['uv_scale'] == (1.0, 1.0)


def test_a08_board_gaps_are_an_eighth_inch():
    import scene3d
    alb = np.asarray(scene3d.texture_maps('boards', 1024)[1], float)
    lum = alb[..., :3].mean(axis=2) if alb.ndim == 3 else alb
    row = lum[lum.shape[0] // 2]
    frac = float((row < 0.5 * np.median(row)).mean())
    want = scene3d.DECK_GAP_FRAC
    assert 0.5 * want <= frac <= 1.8 * want, (frac, want)


@pytest.mark.parametrize('dx,dy', [(240.0, 120.0), (120.0, 240.0)])
def test_a08_boards_run_the_long_way_across_the_joists(dx, dy):
    """Boards run along v of the board map; v follows the deck's long side, which the
    joists cross (viewer3d._add_drawn_deck spans joists the short way)."""
    import scene3d
    face = {'m': 'deck', 'uid': 7, 'v': [(0, 0, 30), (dx, 0, 30), (dx, dy, 30), (0, dy, 30)]}
    sc = build_scene([face], CAM, 'exterior', {'stage': 'furnished', 'style': 'shaded'})
    m = [m for m in sc.meshes if m.part == 'deck'][0]
    V = np.asarray(m.verts, float)
    V = V[: len(V) // 2]                  # front side (the back side mirrors u)
    tu, tv = scene3d.DECK_TILE
    assert abs(np.ptp(V[:, 7]) * tv - max(dx, dy)) < 1e-3
    assert abs(np.ptp(V[:, 6]) * tu - min(dx, dy)) < 1e-3


def test_a28_grass_blade_highlight_is_capped():
    """QB-A28: no white sparkle on blade tips; the GGX lobe is rougher and capped."""
    import math
    import re
    from pathlib import Path
    src = (Path(v3.__file__).resolve().parent / 'shaders' / 'grass.frag.glsl').read_text(encoding='utf-8')
    d = {k: float(v) for k, v in re.findall(r'#define (GRASS_SPEC_\w+) ([0-9.]+)', src)}
    assert 'spec = min(spec, GRASS_SPEC_MAX);' in src
    assert d['GRASS_SPEC_MAX'] <= 0.08 and d['GRASS_SPEC_ROUGH'] >= 0.35 and d['GRASS_SPEC_ROUGH_WET'] >= 0.2
    peak = 1.0 / (math.pi * d['GRASS_SPEC_ROUGH'] ** 2) * 0.04       # D_GGX peak x F0 (dry)
    assert min(peak, d['GRASS_SPEC_MAX']) <= 0.08


@pytest.mark.parametrize('dx', [0.0, 48.0, -96.0])
def test_a23_shrub_canopies_clear_the_ac_unit(dx):
    """QB-A23: shrubs no longer sit hard against the condenser; every shrub canopy stays
    AC_SHRUB_CLEAR (12-24 in) off the pad corners."""
    import math
    from tests.test_qb_rend_veg import _scene as veg_scene
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.lot import anchors, AC_PAD_HALF
    from denngl_passes.veg_lib import scatter
    from denngl_passes import veg_plants
    assert 12.0 <= veg_plants.AC_SHRUB_CLEAR <= 24.0
    site = site_from_scene(veg_scene(dx=dx))
    ac = anchors(site).get('ac')
    if not ac:
        pytest.skip('no AC on this site')
    r = AC_PAD_HALF * math.sqrt(2.0) + veg_plants.AC_SHRUB_CLEAR
    rows = scatter._shrubs(site, [(ac[0], ac[1], r, True)])
    assert len(rows)
    for row in rows:
        sp = int(row[scatter.SPECIES_COL])
        need = r + scatter.canopy_r(sp, row[4])
        assert math.hypot(row[0] - ac[0], row[1] - ac[1]) >= need - 1e-6 or row[0] is None
