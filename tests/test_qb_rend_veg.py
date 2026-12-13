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
import quick_frame as _qf  # noqa: E402
import pytest

ROOT = Path(__file__).resolve().parents[1]
FT = 12.0


# -- synthetic lot (Quick frame meshes: world = quick_frame.to_quick(plan)) -------------------

def _mesh(part, material, x0, y0, x1, y1, z0, z1):
    return NS(part=part, material=material, pick_only=False,
              bmin=_qf.to_quick((x0, min(y0, y1), z0)), bmax=_qf.to_quick((x1, max(y0, y1), z1)))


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


# -- realism rules (round 2): keep-out, wall clearance, foundation rows, far density ------

def _tall(inst, which):
    from denngl_passes.veg_lib.scatter import TREE, PALM, TREELINE_SPECIES_FLAG
    sp = inst[:, 8]
    sel = {'shade_tree': sp == TREE, 'palm': sp == PALM, 'treeline': sp >= TREELINE_SPECIES_FLAG}[which]
    return inst[sel]


@pytest.mark.parametrize('dx', [0.0, 48.0])
def test_qb_veg_front_yard_keep_out(dx):
    """No tree, palm or far tree between the house and the Front / Corner default cameras
    or the street: trees go behind and to the sides."""
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.scatter import place
    from denngl_passes.veg_lib.yard import view_fronts, in_front, DEFAULT_VIEW_AZ
    assert DEFAULT_VIEW_AZ == (0.0, 0.85)                 # viewer3d Front / Corner (LOW_VIEWS)
    s = site_from_scene(_scene(dx=dx))
    inst = place(s, _vt('high'))
    fr = view_fronts(s.front)
    for which in ('shade_tree', 'palm'):
        for x, y in _tall(inst, which)[:, :2]:
            assert not in_front(s.house, float(x), float(y), fr), (which, x, y)
    for x, y in _tall(inst, 'treeline')[:, :2]:
        assert not in_front(s.house, float(x), float(y), fr, margin=-20 * FT), (x, y)
    # the rule itself: straight out the front door toward the Front camera is "in front"
    cx = (s.house[0] + s.house[2]) / 2
    assert in_front(s.house, cx, s.house[1] - 30 * FT, fr)
    assert not in_front(s.house, cx, s.house[3] + 30 * FT, fr)


def test_qb_veg_trees_15ft_wall_clearance():
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.scatter import place
    from denngl_passes.veg_lib.yard import wall_dist, TREE_WALL_CLEAR, SHADE_WALL_CLEAR
    assert TREE_WALL_CLEAR >= 15 * FT and SHADE_WALL_CLEAR >= TREE_WALL_CLEAR
    s = site_from_scene(_scene())
    inst = place(s, _vt('high'))
    walls = list(s.house_rects) + list(s.fp_rects or [])
    for which, clear in (('palm', TREE_WALL_CLEAR), ('shade_tree', SHADE_WALL_CLEAR), ('treeline', TREE_WALL_CLEAR)):
        for x, y in _tall(inst, which)[:, :2]:
            d = wall_dist(float(x), float(y), s.house_rects)
            assert d >= clear - 1e-3, (which, x, y, d / FT)
            assert wall_dist(float(x), float(y), walls) >= 4 * FT


def test_qb_veg_shrubs_are_foundation_rows_in_mulch_beds():
    """Every shrub sits on a bed row point along an exterior wall; none in open lawn,
    none on the drive; rows evenly pitched; the breakup mask marks the beds as mulch."""
    from denngl_passes.veg_lib.common import site_from_scene, point_in_rects
    from denngl_passes.veg_lib.scatter import place, SHRUB
    from denngl_passes.veg_lib import breakup, yard
    s = site_from_scene(_scene())
    assert s.fbeds, 'no foundation beds'
    for bd in s.fbeds:
        assert not point_in_rects((bd.rect[0] + bd.rect[2]) / 2, (bd.rect[1] + bd.rect[3]) / 2, s.paved)
        depth = min(bd.rect[2] - bd.rect[0], bd.rect[3] - bd.rect[1])
        assert abs(depth - yard.BED_DEPTH) < 1.0
        assert yard.wall_dist((bd.a[0] + bd.b[0]) / 2, (bd.a[1] + bd.b[1]) / 2, s.house_rects) < 6.0
    inst = place(s, _vt('high'))
    sh = inst[inst[:, 8] == SHRUB][:, :2]
    assert len(sh) >= 4
    rows = [p for bd in s.fbeds for p in bd.row(yard.BED_PITCH, yard.BED_ROW_OUT)]
    from denngl_passes.veg_lib.scatter import HIBISCUS_OUT          # QB-15x7: hibiscus row-end accents
    o = HIBISCUS_OUT - yard.BED_ROW_OUT
    rows += [(p[0] + bd.n[0] * o, p[1] + bd.n[1] * o) for bd in s.fbeds for p in bd.row(yard.BED_PITCH, yard.BED_ROW_OUT)[::max(1, len(bd.row()) - 1)]]
    from denngl_passes.veg_lib.scatter import CROSS_BED_SHIFT, shrub_beds       # x8: corner shrubs may shift
    keys = shrub_beds(s, inst[inst[:, 8] == SHRUB])
    for (x, y), key in zip(sh, keys):
        assert key is not None and any(np.hypot(x - px, y - py) <= max(CROSS_BED_SHIFT) + 0.5 for px, py in rows), (x, y)
        assert any(point_in_rects(float(x), float(y), [bd.rect], 0.5) for bd in s.fbeds)
    for bd in s.fbeds:
        pts = bd.row(yard.BED_PITCH, yard.BED_ROW_OUT)
        if len(pts) > 2:
            gaps = np.hypot(*np.diff(np.asarray(pts), axis=0).T)
            assert np.ptp(gaps) < 1e-6                     # even pitch: a tidy row
    mask, rect = breakup.mask_for(s)
    cx = np.array([(bd.rect[0] + bd.rect[2]) / 2 for bd in s.fbeds])
    cy = np.array([(bd.rect[1] + bd.rect[3]) / 2 for bd in s.fbeds])
    assert np.all(breakup.sample(mask, rect, cx, cy)[:, 0] > 0.9)     # mulch: no blades


def test_qb_veg_spec_site_beds_match_scene_site():
    """CP's GrassField breakup uses the lawn-spec Site; the spec CP's _lawn builds carries the
    plan layout (params['qb_yard']), so its beds are the scene Site's (blades and ground tint
    agree).  Without the layout the spec Site falls back to mesh bounds."""
    from denngl_passes import frame_view as fv
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib import breakup, yard
    for garage in (False, True):
        sc = _scene(garage=garage)
        spec = fv._lawn(sc, {'cx': 0.0, 'y': 0.0, 'cz': 0.0, 'size': 8000.0}, None)
        assert yard.PLAN_KEY in spec.params
        sc.scatter = [spec]
        a = site_from_scene(sc)
        b = breakup.site_from_spec(spec)
        assert [bd.rect for bd in a.fbeds] == [bd.rect for bd in b.fbeds] and a.fbeds


def _floor_mesh(x0, y0, x1, y1, z, tile=48.0):
    """scene3d-like floor bucket: 48 in quads, Quick-frame verts (quick_frame.to_quick), 14 floats."""
    vs, ix = [], []
    xs = np.arange(x0, x1, tile)
    ys = np.arange(y0, y1, tile)
    for ax in xs:
        for ay in ys:
            bx, by = min(ax + tile, x1), min(ay + tile, y1)
            k = len(vs)
            for px, py in ((ax, ay), (bx, ay), (bx, by), (ax, by)):
                vs.append(list(_qf.to_quick((px, py, z))) + [0.0] * 11)
            ix += [*_qf.tri_order(k, k + 1, k + 2), *_qf.tri_order(k, k + 2, k + 3)]
    v = np.asarray(vs, 'f4')
    lo, hi = v[:, :3].min(0), v[:, :3].max(0)
    return NS(part='floor', material='floorwood:#b9926a', pick_only=False, uid=-1,
              bmin=tuple(lo), bmax=tuple(hi), verts=v, index=np.asarray(ix, 'u4'))


def _plan_scene(walls=True):
    """Real-app layout (house.acad): ground 36 in below the floor, so only the merged foundation
    block, the merged gutter bucket and site slabs reach the lawn; the plan's wall items and
    room floors sit above it.  Drive on the -y side."""
    gz, fz = -36.0, 0.0
    W, D = 288.0, 480.0                                       # 24 x 40 ft
    m = [_mesh('foundation', 'concrete:#7a756e', -4, -4, W + 4, D + 4, gz, fz),
         _mesh('gutter', 'gutter:#ffffff', -29, 0, W + 29, D, gz, fz + 87),
         _mesh('drive', 'concrete:#9a9a9a', 40, -400, 248, -4, gz, gz + 4),
         _floor_mesh(0, 0, W, D, fz)]
    if walls:
        for uid, (a, b, c, d) in enumerate([(-3, -3, W + 3, 3), (-3, D - 3, W + 3, D + 3),
                                            (-3, -3, 3, D + 3), (W - 3, -3, W + 3, D + 3),
                                            (-3, 200, W + 3, 204)]):            # + one interior wall
            for mat in ('siding:lap4:#ece8de', 'drywall:#dcd6c8'):
                w = _mesh('wall', mat, a, b, c, d, fz, fz + 96)
                w.uid = uid + 1
                m.append(w)
        sh = _mesh('wall', 'shutter', -5, 60, -3.2, 120, fz + 32, fz + 80)  # shutter: not the wall body
        sh.uid = 3
        m.append(sh)
    for x in m:
        x.uid = getattr(x, 'uid', -1)
    return NS(meshes=m, scatter=[], ground={'z': gz}, radius=300.0, materials={}, center=_qf.to_quick((W / 2, D / 2, gz))), gz


def _plan_lawn(sc, gz):
    from denngl_passes import frame_view as fv
    return fv._lawn(sc, {'cx': 144.0, 'y': gz, 'cz': _qf.world_z(240.0), 'size': 8000.0}, None)


@pytest.mark.parametrize('walls', [True, False])
def test_qb_veg_plan_footprints_solid_block_house(walls):
    """House footprints come from the plan's wall items and room floors (not mesh bounds):
    CP's lawn spec carries the layout (params['qb_yard']), so the spec Site (CP's GrassField
    blade breakup) and the scene Site (GPU mask, shrubs) get the same beds, also for a house
    whose only ground-reaching mesh is a solid foundation block, and for a rooms-only plan."""
    from denngl_passes.veg_lib.common import site_from_scene, point_in_rects
    from denngl_passes.veg_lib import breakup, yard
    sc, gz = _plan_scene(walls)
    lawn = _plan_lawn(sc, gz)
    lay = lawn.params[yard.PLAN_KEY]
    assert lay == yard.plan_layout(sc, gz)
    assert len(lay['walls']) == (5 if walls else 0)
    assert lay['rooms'] == [[0.0, 0.0, 288.0, 480.0]]                 # tiles merged into the room
    assert len(lay['blockers']) == 1                                  # the drive; not the foundation/gutter
    sc.scatter = [lawn]
    a, b = site_from_scene(sc), breakup.site_from_spec(lawn)
    ra, rb = [bd.rect for bd in a.fbeds], [bd.rect for bd in b.fbeds]
    assert ra == rb and len(ra) >= 3, (ra, rb)
    drive = [(40.0, -400.0, 248.0, -4.0)]
    for r in ra:
        assert not (r[0] < drive[0][2] and r[2] > drive[0][0] and r[1] < drive[0][3] + 1 and r[3] > drive[0][1]), r
        assert r[0] >= -yard.BED_DEPTH - 8 and r[2] <= 288 + yard.BED_DEPTH + 8   # along the house, not the gutter box
    sides = {(round(bd.n[0]), round(bd.n[1])) for bd in a.fbeds}
    assert {(-1, 0), (1, 0), (0, 1)} <= sides                         # front (-y) is the drive side
    mask, rect = breakup.mask_for(b)
    cx = np.array([(r[0] + r[2]) / 2 for r in rb])
    cy = np.array([(r[1] + r[3]) / 2 for r in rb])
    assert np.all(breakup.sample(mask, rect, cx, cy)[:, 0] > 0.9)     # blades agree: mulch


def test_qb_veg_plan_layout_none_without_plan_items():
    from denngl_passes.veg_lib import yard
    assert yard.plan_layout(_scene(), 0.0) is not None                # synthetic thin walls count
    assert yard.plan_layout(NS(meshes=[_mesh('box', 'stucco', 0, 0, 200, 200, 0, 108)]), 0.0) is None


# -- per-frame CPU: no re-uploads, one program lookup, complementary LOD dither -------------

class _Buf:
    def __init__(self, size=4096):
        self.size, self.writes = size, 0

    def write(self, data):
        self.writes += 1

    def orphan(self, n):
        self.size = n


def test_qb_veg_instance_upload_skips_identical_rows():
    from denngl_passes.veg_plants import VegPlantsPass
    p = VegPlantsPass()
    p._gl = {'ibuf': {0: _Buf()}, 'sbuf': {0: _Buf()}, 'card_ibuf': _Buf()}
    rows = np.ones((5, 12), 'f4')
    for _ in range(3):
        p._upload('near', 0, rows)
        p._upload('shadow', 0, rows)
        p._upload('far', 0, rows)
    assert [p._gl['ibuf'][0].writes, p._gl['sbuf'][0].writes, p._gl['card_ibuf'].writes] == [1, 1, 1]
    rows[0, 0] = 2.0
    p._upload('near', 0, rows)
    assert p._gl['ibuf'][0].writes == 2 and p.uploads == 4


def test_qb_veg_program_cached_per_tier():
    from denngl_passes.veg_plants import VegPlantsPass
    from denngl_passes import tiers
    calls = []
    p = VegPlantsPass()
    p.res = NS(program=lambda vs, fs, d: calls.append((vs, fs)) or object())
    t = tiers.tier('high') if hasattr(tiers, 'tier') else tiers.TIERS['high']
    fr = NS(tier=t)
    a = [p.program('veg_plant', fr) for _ in range(5)]
    assert len(calls) == 1 and all(x is a[0] for x in a)
    p.program('veg_card', fr)
    assert len(calls) == 2


def test_qb_veg_lod_dither_complementary():
    """Mesh keeps hash < fade, card keeps hash >= 1 - fade (veg_card.frag): with the
    complementary fades from lod_split every pixel in the hand-over band shows exactly one LOD
    (the old shared test left see-through holes at mid-band)."""
    from denngl_passes.veg_lib.scatter import lod_split
    card = _shader('veg_card.frag.glsl')
    plant = _shader('veg_plant.frag.glsl')
    assert 'v_fade <= 1.0 - hash12(gl_FragCoord.xy)) discard' in card
    assert 'v_fade <= hash12(gl_FragCoord.xy)) discard' in plant
    inst = np.zeros((60, 12), 'f4')
    inst[:, 0] = np.linspace(70 * FT, 95 * FT, 60)
    inst[:, 4] = 1.0
    near, nf, far, ff = lod_split(inst, np.zeros(3), 90 * FT, 400 * FT)
    both = np.intersect1d(near, far)
    assert len(both) > 5
    h = np.random.default_rng(1).uniform(0, 1, 4000)
    for i in both:
        fn, fc = nf[near == i][0], ff[far == i][0]
        keep_mesh = ~((fn < 0.999) & (fn <= h))
        keep_card = ~((fc < 0.999) & (fc <= 1.0 - h))
        assert np.mean(keep_mesh ^ keep_card) > 0.99                  # exactly one LOD per pixel


def test_qb_veg_far_tree_density_cut_60pct():
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.scatter import place, counts, FAR_FRACTION
    assert abs(FAR_FRACTION - 0.4) < 1e-9
    s = site_from_scene(_scene())
    for t in ('medium', 'high', 'ultra'):
        vt = _vt(t)
        c = counts(place(s, vt))
        assert c['treeline'] == round(vt['veg_treeline'] * FAR_FRACTION), (t, c)


def test_qb_veg_props_anchored_to_the_house():
    """AC on a side wall (pad against it), trash cans on the drive at the garage face,
    mailbox at the road edge beside the drive."""
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.lot import anchors, build_props, AC_OFF, _side_score, _drive
    from denngl_passes.veg_lib.yard import wall_dist
    s = site_from_scene(_scene())
    an = anchors(s)
    x, y, nx, ny = an['ac']
    assert _side_score(s, (nx, ny)) > 0.65
    assert abs(wall_dist(x, y, s.house_rects) - AC_OFF) < 8.0, wall_dist(x, y, s.house_rects)
    drive, dz = _drive(s)
    f = np.asarray(s.front, 'f8')
    h_front = max(np.dot((hx, hy), f) for hx in (s.house[0], s.house[2]) for hy in (s.house[1], s.house[3]))
    for tx, ty, _yaw, tz in an['trash']:
        assert drive[0] <= tx <= drive[2] and drive[1] <= ty <= drive[3]
        assert 0.0 <= np.dot((tx, ty), f) - h_front <= 3 * FT
        assert abs(tz - dz) < 1e-6
    _v, where = build_props(s, _vt('high'))
    mx, my = where['mailbox']
    drive_far = max(np.dot((px, py), f) for px in (drive[0], drive[2]) for py in (drive[1], drive[3]))
    assert np.dot((mx, my), f) >= drive_far - 4 * FT          # out at the road, not in the yard
    side = np.array((-f[1], f[0]))
    dc = np.array(((drive[0] + drive[2]) / 2, (drive[1] + drive[3]) / 2))
    half = abs(np.dot((drive[2] - drive[0], drive[3] - drive[1]), side)) / 2
    assert half < abs(np.dot(np.array((mx, my)) - dc, side)) < half + 6 * FT   # beside the drive
    assert where.get('beds', 0) == len(s.fbeds)


def test_qb_veg_pre_opaque_publishes_mask_and_shadow_casters():
    """VegPrePass ('pre_opaque', CP 96536c4) publishes the mask and registers the plants'
    shadow casters once in frame.targets['shadow_casters_extra'] (CP 2d861f6)."""
    from denngl_passes.veg_plants import VegPrePass

    class Plants:
        def __init__(self):
            self.calls = []

        def _publish_mask(self, frame):
            self.calls.append('mask')
            frame.targets['veg_mask'] = 'mask'

        def instances(self, frame):
            self.calls.append('inst')

        def shadow_casters(self, frame, vp):
            pass

    pl = Plants()
    p = VegPrePass.__new__(VegPrePass)
    p.res = NS(_qb_veg_plants=pl)
    reg = []
    fr = NS(targets={'shadow_casters_extra': reg}, tier='high')
    p._run(fr)
    p._run(fr)
    assert fr.targets['veg_mask'] == 'mask' and fr.targets['veg_pre'] is True
    assert len(reg) == 1 and reg[0].__self__ is pl and reg[0].__name__ == 'shadow_casters'
    assert pl.calls[:2] == ['mask', 'inst']
    fr2 = NS(targets={'shadow_casters_extra': []}, tier='low')       # Low: mask only, no casters
    pl2 = Plants()
    p.res = NS(_qb_veg_plants=pl2)
    p._run(fr2)
    assert fr2.targets['shadow_casters_extra'] == [] and 'inst' not in pl2.calls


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
    assert by.get('veg_pre') == ('pre_opaque', 0)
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
        from tests._qb_qt import close_and_delete
        close_and_delete(win)          # deleteLater alone never runs without an event loop (x14)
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


# -- QB-15t lawn edges: concrete drive + walk, ground variations, corner accents -----------

def _hard_site(deck=False, doors=False):
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib import breakup
    sc, gz = _plan_scene(True)
    if deck:                       # the drive becomes a raised deck (blocker, not paving)
        sc.meshes = [m for m in sc.meshes if m.part != 'drive']
        d = _mesh('deck', 'deckwood:#c4a06a', 180, -200, 248, -4, gz + 20, gz + 30)
        d.uid = -1
        sc.meshes.append(d)
    if doors:                      # no drawn paving; a 9 ft garage door + an entry door in the -y wall
        sc.meshes = [m for m in sc.meshes if m.part != 'drive']
        for uid, (x0, x1) in ((40, (30.0, 138.0)), (41, (200.0, 236.0))):
            d = _mesh('opening', 'doorpaint:#efece4', x0, -2.5, x1, -1.0, 0.6, 84.0)
            d.uid = uid
            sc.meshes.append(d)
    spec = _plan_lawn(sc, gz)
    sc.scatter = [spec]
    return site_from_scene(sc), breakup.site_from_spec(spec), spec, gz


def test_qb_veg_hardscape_drive_walk_reach_street_and_house():
    """The drawn drive runs on to the street edge as concrete; the walk leaves the front face
    and meets the drive; nothing overlaps the house; scene and spec Sites agree."""
    from denngl_passes.veg_lib import hardscape
    a, b, spec, gz = _hard_site()
    h = a.hard
    assert h is not None and h == b.hard
    assert tuple(h['front']) == (0.0, -1.0) and h['drive_drawn']
    d = h['drive']
    assert d[1] <= -h['street'] + 1e-6                             # reaches the street (-y)
    assert d[0] >= 40 and d[2] <= 248 and d[3] >= -6.0             # the drawn drive's width
    poly = list(spec.ground_poly)
    # a drawn drive longer than the setback moves the street out, up to the lawn edge: derived
    # from the plan (drawn drive, house front) and the lawn bounds, so it holds with or without
    # CP's lawn cap (f48d75f removed it)
    lay = spec.params['qb_yard']
    big = max(lay['paved'], key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
    drive_far = -big[1] - 2.0                                       # plan_layout pads blockers 2 in
    house_front = -min(r[1] for r in lay['walls'] + lay['rooms'])
    lawn_far = -min(p[1] for p in poly) - hardscape.STREET_MARGIN
    want = max(min(house_front + hardscape.DRIVE_SETBACK, lawn_far), min(drive_far, lawn_far))
    assert abs(h['street'] - want) < 1e-6
    # the same rule on a lawn 3x as big (no cap): the drawn drive's end sets the street
    cx = sum(p[0] for p in poly) / len(poly)
    cy = sum(p[1] for p in poly) / len(poly)
    big_lawn = [(cx + (x - cx) * 3.0, cy + (y - cy) * 3.0) for x, y in poly]
    far3 = -min(p[1] for p in big_lawn) - hardscape.STREET_MARGIN
    want3 = max(min(house_front + hardscape.DRIVE_SETBACK, far3), min(drive_far, far3))
    assert abs(hardscape.plan(lay, big_lawn)['street'] - want3) < 1e-6 and want3 == drive_far
    sw = h['sidewalk']                                             # across the lawn, crossed by the drive
    assert sw[0] <= min(p[0] for p in poly) + 2 and sw[2] >= max(p[0] for p in poly) - 2
    assert sw[0] < d[0] and sw[2] > d[2] and sw[1] > d[1] and sw[3] < -4.0
    assert h['walks'] == []                     # 17 ft drive on a 24 ft front: no room for a walk
    house = (0.0, 0.0, 288.0, 480.0)
    for r in hardscape.slabs(h):
        assert not hardscape._hit(r, [house], -0.5)


def test_qb_veg_hardscape_front_walk_meets_drive():
    """With room beside the drive the walk leaves the front face (door side) and its lateral
    leg meets the drive."""
    from denngl_passes.veg_lib import hardscape
    a, b, spec, gz = _hard_site(doors=True)
    h = a.hard
    assert h == b.hard and tuple(h['front']) == (0.0, -1.0) and tuple(a.front) == (0.0, -1.0)
    d = h['drive']
    assert abs((d[0] + d[2]) / 2 - 84.0) < 1e-6 and d[2] - d[0] >= 108.0   # on the garage door
    assert len(h['walks']) == 2
    assert abs((h['walks'][0][0] + h['walks'][0][2]) / 2 - 218.0) < 1e-6  # from the entry door
    w0, w1 = h['walks']
    assert -hardscape.WALK_GAP - 1e-6 <= w0[3] <= -4.0 + 1e-6 or w0[3] <= 0.0   # at the front face
    assert abs(w1[2] - d[0]) < 1e-6 or abs(w1[0] - d[2]) < 1e-6          # lateral leg meets the drive
    assert d[1] <= w1[1] and w1[3] <= d[3] + 1e-6                        # within the drive's run
    house = (0.0, 0.0, 288.0, 480.0)
    for r in hardscape.slabs(h):
        assert not hardscape._hit(r, [house], -0.5)


def test_qb_veg_hardscape_raised_deck_is_not_a_drive():
    """A raised deck / porch is a blocker but not paving: no drawn drive, a 12 ft concrete
    drive is laid instead, clear of the deck; the walk is skipped when only the deck is free."""
    from denngl_passes.veg_lib import hardscape, yard
    a, b, spec, gz = _hard_site(deck=True)
    lay = spec.params[yard.PLAN_KEY]
    assert lay['blockers'] and not lay['paved']
    h = a.hard
    assert h == b.hard and not h['drive_drawn'] and h['drive'] is not None
    d = h['drive']
    assert abs((d[2] - d[0]) - hardscape.DRIVE_W) < 1e-6
    deck = tuple(lay['blockers'][0])
    for r in hardscape.slabs(h):
        assert not hardscape._hit(r, [deck])


def test_qb_veg_hardscape_accents_and_patches():
    import math
    """2-3 accent plants at house corners (clear of walls, beds and slabs, inside the lawn)
    and the three ground variations in open lawn, all deterministic."""
    from denngl_passes.veg_lib import hardscape
    from denngl_passes.veg_lib.common import point_in_poly
    a, b, spec, gz = _hard_site()
    h = a.hard
    assert 2 <= len(h['accents']) <= 3
    slabs = hardscape.slabs(h)
    house = (0.0, 0.0, 288.0, 480.0)
    for x, y, kind in h['accents']:
        assert kind in ('sago', 'fountain')
        box = (x - 24, y - 24, x + 24, y + 24)
        assert not hardscape._hit(box, slabs) and not hardscape._hit(box, [house], 6.0)
        assert not any(hardscape._hit(box, [bd.rect]) for bd in a.fbeds)
        assert point_in_poly(x, y, list(spec.ground_poly))
        # near a corner: within ~6 ft of one house corner
        assert min(math.hypot(x - cx, y - cy) for cx in (0, 288) for cy in (0, 480)) < 8.0 * 12
    kinds = [p[3] for p in h['patches']]
    assert sorted(kinds) == sorted(hardscape.PATCH_KINDS)
    for x, y, r, _k in h['patches']:
        assert hardscape._gap((x, y, x, y), house) >= 14 * 12
    assert hardscape.plan(spec.params['qb_yard'], spec.ground_poly) == h


def test_qb_veg_hardscape_beds_cut_and_no_blades_on_concrete():
    """Foundation beds stop short of the walk / drive; blades under the concrete are cut to
    nothing (CPU breakup, the spec Site); the props pass draws the slabs and accents."""
    from denngl_passes.veg_lib import breakup, hardscape, lot
    from denngl_passes.veg_lib.common import veg_tier
    a, b, spec, gz = _hard_site()
    h = a.hard
    sl = hardscape.slabs(h)
    for bd in a.fbeds:
        assert not hardscape._hit(bd.rect, sl)
    assert [bd.rect for bd in a.fbeds] == [bd.rect for bd in b.fbeds] and a.fbeds
    pts = []
    for r in sl:
        pts.append(((r[0] + r[2]) / 2, (r[1] + r[3]) / 2))
    inst = np.zeros((len(pts) + 1, 11), 'f4')
    for i, (x, y) in enumerate(pts):
        inst[i, :2] = (x, y)
    inst[-1, :2] = (144.0, 900.0)                                  # open lawn behind the house
    inst[:, 4] = 3.0
    inst[:, 7:10] = 1.0
    out = breakup.apply(inst, spec)
    assert np.all(out[:-1, 4] < 1e-3) and out[-1, 4] > 1.0
    v, where = lot.build_props(a, veg_tier('high'))
    assert where.get('sidewalk') and len(where.get('accents', ())) == len(h['accents'])
    assert 'drive' not in where                 # the drawn drive already reaches the street
    a2, _b2, _s2, _g = _hard_site(doors=True)
    v2, where2 = lot.build_props(a2, veg_tier('high'))
    assert where2.get('walks') == 2 and where2['drive'] == [round(x, 1) for x in a2.hard['drive']]
    assert len(v2) > len(v)


def test_qb_veg_haze_matches_cp_sky_horizon():
    """QB-15x4: the fog in-scatter adds only CP's (14957f6) azimuth-dependent warm part, whose
    ring mean is zero (frame.fog_color already carries the mean), and only on that sky."""
    import math
    import numpy as np
    from denngl_passes import atmos_fog as A
    from denngl_passes.sky_ibl import HAZE_DESAT, sun_color
    sun = (0.6, 0.5, 0.2)
    tint = np.array(A.sun_tint(0.5 / np.linalg.norm(sun)))
    assert float(tint @ [0.2126, 0.7152, 0.0722]) == pytest.approx(1.0, abs=1e-6)
    assert tint[0] > tint[1] > tint[2]                                       # warm
    c = sun_color(0.3)                                                       # same optical depths
    assert np.allclose(c / (c @ [0.2126, 0.7152, 0.0722]), A.sun_tint(0.3), atol=1e-5)
    *_, k = A.haze_warm(sun, warm_sky=True)
    from denngl_passes import sky_ibl
    assert k == pytest.approx(sky_ibl.WARM_HORIZON_STRENGTH * sky_ibl.WARM_HORIZON_TOWARD * (1 - HAZE_DESAT))
    assert k == pytest.approx(0.4 * 0.3 * (1 - HAZE_DESAT))
    assert A.haze_warm(sun, warm_sky=False)[3] == 0.0
    assert A.haze_warm((0.6, -0.1, 0.2), warm_sky=True)[3] == 0.0           # sun down: none
    az = np.linspace(0, 2 * math.pi, 3600, endpoint=False)
    toward = np.maximum(np.cos(az), 0.0)
    assert float(np.mean(toward - 1 / math.pi)) == pytest.approx(0.0, abs=1e-4)
    src = _shader('atmos_fog.frag')
    assert 'u_haze_warm' in src and '1.0 / PI' in src
    assert 'exp(-max(dir.y, 0.0) / u_haze_falloff)' in src and '/ 0.1)' not in src


def test_qb_haze_follows_cp_warm_horizon_constants(monkeypatch):
    """QB-15x12: the haze reads CP's sky_ibl.WARM_HORIZON_* (279480b) at call time: a re-tune of
    his sky moves the haze weight and falloff with it; bad values are guarded like his defines."""
    from denngl_passes import atmos_fog as A
    from denngl_passes import sky_ibl
    from denngl_passes.sky_ibl import HAZE_DESAT
    assert A.warm_horizon_k() == pytest.approx((sky_ibl.WARM_HORIZON_STRENGTH * sky_ibl.WARM_HORIZON_TOWARD,
                                                sky_ibl.WARM_HORIZON_FALLOFF))
    assert A.cp_warm_horizon()
    monkeypatch.setattr(sky_ibl, 'WARM_HORIZON_STRENGTH', 0.5)
    monkeypatch.setattr(sky_ibl, 'WARM_HORIZON_FALLOFF', 0.2)
    assert A.warm_horizon_k() == pytest.approx((0.5 * sky_ibl.WARM_HORIZON_TOWARD, 0.2))
    assert A.haze_warm((0.6, 0.5, 0.2), warm_sky=True)[3] == pytest.approx(0.5 * sky_ibl.WARM_HORIZON_TOWARD * (1 - HAZE_DESAT))
    monkeypatch.setattr(sky_ibl, 'WARM_HORIZON_FALLOFF', float('nan'))
    monkeypatch.setattr(sky_ibl, 'WARM_HORIZON_STRENGTH', float('inf'))
    k, f = A.warm_horizon_k()
    assert f == 1e-4 and k == 0.0
    monkeypatch.delattr(sky_ibl, 'WARM_HORIZON_STRENGTH')
    assert A.warm_horizon_k() == (A.HAZE_WARM, A.HAZE_FALLOFF)         # older base: literal fallback


def test_qb_veg_bloom_haze_balance():
    from denngl_passes.atmos_bloom import bloom_strength, STRENGTH
    assert bloom_strength({'turbidity': 2.6}) == pytest.approx(STRENGTH)
    assert bloom_strength({'turbidity': 2.2}) < STRENGTH < bloom_strength({'turbidity': 4.0})
    assert bloom_strength({'turbidity': 20}) <= STRENGTH * 1.3 + 1e-9
    assert bloom_strength({'turbidity': 0.1}) >= STRENGTH * 0.85 - 1e-9


def test_qb_veg_tier_table_matches_cp_tiers():
    """QB-15x12: the name-only fallback table (veg_tier('high')) carries the same values as CP's
    tiers.Tier for every key his tiers define (decal_max 24 / 32 since 65567dd)."""
    from denngl_passes import tiers
    from denngl_passes.veg_lib.common import VEG_TIER_KEYS, veg_tier
    for name in ('low', 'medium', 'high', 'ultra'):
        t = tiers.get_tier(name) if hasattr(tiers, 'get_tier') else tiers.TIERS[name]
        for k, v in VEG_TIER_KEYS[name].items():
            if hasattr(t, k):
                assert getattr(t, k) == v, (name, k, getattr(t, k), v)
                assert veg_tier(name)[k] == veg_tier(t)[k], (name, k)
    assert VEG_TIER_KEYS['high']['decal_max'] == 24 and VEG_TIER_KEYS['ultra']['decal_max'] == 32


# -- QB-15x13 foliage CPU: constant uniforms once, static camera = no rows / uploads / LOD ----

def test_qb_veg_bark_tints_are_one_static_array():
    from denngl_passes import veg_plants as vp
    a = vp.bark_tint_array()
    assert a.shape == (8, 3) and a.dtype == np.float32
    for m, c in vp.BARK_TINT.items():
        assert np.allclose(a[m], c)
    st = vp.static_tables()
    assert st is vp.static_tables()                                  # built once per process
    for k in ('u_bark_tints', 'u_sp_leaf', 'u_card_uv', 'u_card_ext', 'u_card_inset', 'u_alpha_cut'):
        assert k in st
    fs = _shader('veg_plant.frag')
    assert 'uniform vec3 u_bark_tints[8];' in fs and 'u_bark_tint;' not in fs
    assert "u_bark_tint'" not in open(vp.__file__, encoding='utf-8').read()   # no per-draw tint write


@pytest.mark.skipif(not GL, reason='QB_VEG_GL=1 runs the standalone-context GL check')
def test_qb_veg_static_camera_skips_rows_uploads_and_lod(monkeypatch):
    import moderngl
    from denngl_passes._headless import HeadlessRenderer
    from denngl_passes import veg_plants as vp
    kw = {'backend': 'egl'} if os.name != 'nt' else {}
    ctx = moderngl.create_standalone_context(require=330, **kw)
    r = HeadlessRenderer(ctx, 320, 180, tier='high')
    try:
        r.load_demo()
        plants = next(p for p in r.passes if p.name == 'veg_plants')
        splits, rows, consts = [], [], []
        real_split, real_rows = vp.lod_split, plants._rows
        monkeypatch.setattr(vp, 'lod_split', lambda *a, **k: splits.append(1) or real_split(*a, **k))
        monkeypatch.setattr(plants, '_rows', lambda *a, **k: rows.append(1) or real_rows(*a, **k))
        real_set_all = vp.set_all
        monkeypatch.setattr(vp, 'set_all', lambda p, d: consts.append('u_bark_tints' in d) or real_set_all(p, d))

        def frame(k, eye=(-660.0, -840.0, 108.0)):
            f = r.make_frame(eye=eye, target=(0.0, 0.0, 96.0), hour=16.5, t=k / 30.0)
            f.frame_index = k
            r.render(f)
            return f
        f0 = frame(0)
        d0 = dict(f0.targets['veg_drawn'])
        assert d0['near'] + d0['far'] > 0
        assert len(splits) == 1, splits            # one LOD split shared by the draw + every cascade
        n_const = sum(consts)
        assert n_const >= 1
        splits.clear(); rows.clear(); consts.clear()
        up = plants.uploads
        for k in range(1, 6):                                       # static camera, time moves
            f = frame(k)
        assert splits == [] and rows == [] and plants.uploads == up   # memo: no rows / uploads / LOD
        assert sum(consts) == 0                                       # constant tables never rewritten
        assert dict(f.targets['veg_drawn']) == d0                     # same draws
        frame(6, eye=(-600.0, -900.0, 120.0))                         # camera moved: recomputed once
        assert len(splits) == 1 and len(rows) == 1
    finally:
        r.release()


# -- QB-15x14 reverse-run widget leak --------------------------------------------------------

def test_qb_retired_estimator_rows_and_closed_window_do_not_stay_top_level():
    """Retired estimator rows and a closed MainWindow are gone after flush_deletes(); without it
    each new/open/preset left 2-6 hidden est_* top-levels and every closed window ~110 more."""
    from tests._offscreen import app
    from tests._qb_qt import flush_deletes, close_and_delete, top_level_count
    from mainwindow import MainWindow
    from tests._general_plans import plan_items
    app()
    flush_deletes()
    est = ('est_room_row', 'est_open_row')
    n0, e0 = top_level_count(), top_level_count(est)
    win = MainWindow()
    try:
        for name in ('house_garage', 'lshape', 'deck'):
            win._canvas.new_project()
            win._canvas.paste_items(plan_items(name), 0.0, 0.0)
            app().processEvents()
            win._build_3d_faces('gable', rich=True)
        assert top_level_count(est) >= e0              # rows retired, deletion still pending
        flush_deletes()
        assert top_level_count(est) == e0              # ...and gone after the flush
    finally:
        close_and_delete(win)
    assert top_level_count() <= n0                     # the window and its popups went too
