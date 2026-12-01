# -*- coding: utf-8 -*-
"""DennGL generality: yard placement rules on every .acad fixture and on generated plans.

CQ, owner t745u (2026-11-30 8:04 PM CT): "make sure that all of this is going to work with
any structure drawn".  CPU only (no GL): the app builds the 3D faces exactly as the 3D
window does (MainWindow._build_3d_faces), scene3d.build_scene + frame_view.scene_scatter
give the DennGL scene and lawn, and the veg / lot / grass placement is checked against
the REAL geometry (floor / foundation / deck polygons and exterior wall faces from the
face list), not against the placement code's own rectangles.

Not a duplicate of QB's tests/test_qb_veg_general.py (synthetic meshes checked against
yard.plan_layout's own rects): this one goes through the real app (fixtures, the pole-barn
preset and plans built with canvas.paste_items) and checks against the real faces.

Rules (plan inches):
  R1 trees / palms / treeline: trunk outside every footprint and >= TREE_WALL_CLEAR (15 ft)
     from every exterior wall face.
  R2 shrubs: outside every footprint, inside a mulch bed, within bed depth of a real wall.
  R3 props: AC 8..60 in from a real wall and outside footprints; mailbox and utility pole
     outside footprints and >= 10 ft from walls; trash cans outside building footprints.
  R4 grass blades: none inside a footprint (house, slab, deck, porch) or a paved rect.
  R6 lawn: a grass lawn exists and runs >= 10 ft past the outermost walls on every side.
  R5 mulch beds: the wall edge of each bed lies on a real exterior wall (<= 8 in) and the bed
     does not sit inside a footprint.
  R0 no exception anywhere; a plan with nothing that reaches the ground places nothing.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
FT = 12.0
LAWN_MARGIN = 10 * 12.0     # R6: lawn must run at least 10 ft past the outermost wall
FOOT_MATS = {'foundation', 'floor', 'porch', 'deck', 'slab'}
WALL_MATS = {'wall_ext', 'wall_int', 'foundation'}   # any wall face, plus stem walls
FIXTURES = sorted(str(p.relative_to(ROOT)).replace('\\', '/') for p in ROOT.rglob('*.acad')
                  if not any(part.startswith('.') or part in ('build', 'dist') for part in p.relative_to(ROOT).parts))


def _app():
    from tests._offscreen import app
    return app()


_WIN = []


def window():
    if not _WIN:
        _app()
        from mainwindow import MainWindow
        _WIN.append(MainWindow())
    return _WIN[0]


def load_plan(case):
    """(faces, opts) for 'fixture:<path>', 'gen:<name>' or 'preset:<label>' via the app."""
    w = window()
    c = w._canvas
    opts = {}
    kind, _, arg = case.partition(':')
    if kind == 'fixture':
        assert c.open_project(str(ROOT / arg)), arg
    elif kind == 'preset':
        c.new_project()
        assert w._load_preset_by_label(arg), arg
    else:
        from tests._general_plans import plan_items, plan_opts
        c.new_project()
        items = plan_items(arg)
        if items:
            c.paste_items(items, 0.0, 0.0)
        opts = plan_opts(arg)
    _app().processEvents()
    faces = w._build_3d_faces('gable', rich=True)[0]
    return faces, opts


def denngl_scene(faces, opts=None):
    from scene3d import build_scene
    from denngl_passes.frame_view import scene_scatter
    filters = {'stage': 'furnished', 'style': 'shaded', 'framing': True, 'fixtures': True,
               'roof_off': bool((opts or {}).get('roof_off'))}
    sc = build_scene(faces, None, 'exterior', filters)
    sc.scatter = list(scene_scatter(sc))
    return sc


# -- real geometry from the face list -----------------------------------------------------

def _ground_z(faces):
    g = [v[2] for f in faces if f.get('m') == 'ground' for v in f['v']]
    return float(np.median(g)) if g else 0.0


def footprints(faces, gz):
    """Horizontal floor / foundation / deck / porch polygons that sit near the ground."""
    out = []
    for f in faces:
        if f.get('m') not in FOOT_MATS or len(f['v']) < 3:
            continue
        zs = [v[2] for v in f['v']]
        if max(zs) - min(zs) > 0.5 or min(zs) > gz + 60.0:
            continue
        out.append([(float(v[0]), float(v[1])) for v in f['v']])
    return out


def wall_segments(faces, gz):
    segs = set()
    for f in faces:
        if f.get('m') not in WALL_MATS or len(f['v']) < 3:
            continue
        zs = [v[2] for v in f['v']]
        if min(zs) > gz + 60.0 or max(zs) - min(zs) < 12.0:
            continue
        P = np.asarray([(v[0], v[1]) for v in f['v']], 'f8')
        d = np.linalg.norm(P[:, None] - P[None], axis=2)
        i, j = np.unravel_index(int(np.argmax(d)), d.shape)
        if d[i, j] < 1.0:
            continue
        a, b = tuple(np.round(P[i], 1)), tuple(np.round(P[j], 1))
        segs.add((a, b) if a <= b else (b, a))
    return [(np.asarray(a), np.asarray(b)) for a, b in segs]


def _pip(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside


def _edge_dist(x, y, poly):
    best = 1e18
    n = len(poly)
    for i in range(n):
        a, b = np.asarray(poly[i], 'f8'), np.asarray(poly[(i + 1) % n], 'f8')
        best = min(best, _seg_dist(np.array((x, y)), a, b))
    return best


def _seg_dist(p, a, b):
    ab = b - a
    t = 0.0 if not ab.any() else float(np.clip(np.dot(p - a, ab) / np.dot(ab, ab), 0.0, 1.0))
    return float(np.linalg.norm(p - (a + ab * t)))


def inside_any(x, y, polys, margin=0.0):
    """Inside a polygon by more than `margin` inches."""
    return any(_pip(x, y, P) and _edge_dist(x, y, P) > margin for P in polys)


def wall_dist(x, y, segs):
    if not segs:
        return 1e18
    p = np.array((x, y), 'f8')
    return min(_seg_dist(p, a, b) for a, b in segs)


def _pts_inside(xy, polys, margin):
    """Vectorised point-in-polygon (even-odd) with an edge margin, for grass blades."""
    hit = np.zeros(len(xy), bool)
    if not len(xy):
        return hit
    x, y = xy[:, 0], xy[:, 1]
    for P in polys:
        P = np.asarray(P, 'f8')
        lo, hi = P.min(0) - 1, P.max(0) + 1
        sel = (x > lo[0]) & (x < hi[0]) & (y > lo[1]) & (y < hi[1])
        if not sel.any():
            continue
        xs, ys = x[sel], y[sel]
        ins = np.zeros(len(xs), bool)
        dmin = np.full(len(xs), 1e18)
        for i in range(len(P)):
            (x1, y1), (x2, y2) = P[i], P[(i + 1) % len(P)]
            c = ((y1 > ys) != (y2 > ys)) & (xs < (x2 - x1) * (ys - y1) / ((y2 - y1) or 1e-12) + x1)
            ins ^= c
            ab = np.array((x2 - x1, y2 - y1))
            L = float(ab @ ab) or 1e-12
            t = np.clip(((xs - x1) * ab[0] + (ys - y1) * ab[1]) / L, 0, 1)
            dmin = np.minimum(dmin, np.hypot(xs - (x1 + ab[0] * t), ys - (y1 + ab[1] * t)))
        idx = np.nonzero(sel)[0]
        hit[idx[ins & (dmin > margin)]] = True
    return hit


# -- the rules ----------------------------------------------------------------------------

def check(faces, opts=None, tier='high'):
    """-> (failures [(rule, detail)], info dict)."""
    from denngl_passes.veg_lib.common import site_from_scene, veg_tier, point_in_rects
    from denngl_passes.veg_lib.scatter import place
    from denngl_passes.veg_lib.meshes import TREE, PALM, SHRUB
    from denngl_passes.veg_lib.lot import build_props, anchors
    from denngl_passes.veg_lib import yard
    from denngl_passes.grass_scatter import scatter_grass
    fails = []
    info = {'faces': len(faces)}
    sc = denngl_scene(faces, opts)
    site = site_from_scene(sc)
    vt = veg_tier(tier)
    gz = _ground_z(faces)
    polys = footprints(faces, gz)
    segs = wall_segments(faces, gz)
    info.update(footprints=len(polys), walls=len(segs), site=site is not None)
    if site is None:
        inst = place(site, vt)
        verts, where = build_props(site, vt)
        if len(inst) or len(verts):
            fails.append(('R0', 'no site but %d plants / %d prop verts' % (len(inst), len(verts))))
        return fails, info
    inst = place(site, vt)
    sp = inst[:, 8] if len(inst) else np.zeros(0)
    info['plants'] = int(len(inst))
    tall = inst[(sp == TREE) | (sp == PALM) | (sp >= 8.0)] if len(inst) else inst
    for x, y in tall[:, :2]:
        x, y = float(x), float(y)
        if inside_any(x, y, polys):
            fails.append(('R1', 'tree/palm trunk inside a footprint at (%.0f, %.0f)' % (x, y)))
        d = wall_dist(x, y, segs)
        if d < yard.TREE_WALL_CLEAR - 1.0:
            fails.append(('R1', 'tree/palm %.1f ft from a wall at (%.0f, %.0f)' % (d / FT, x, y)))
    sh = inst[sp == SHRUB] if len(inst) else inst
    bed_rects = [bd.rect for bd in (site.fbeds or [])]
    for x, y in sh[:, :2]:
        x, y = float(x), float(y)
        if inside_any(x, y, polys, margin=1.0):
            fails.append(('R2', 'shrub inside a footprint at (%.0f, %.0f)' % (x, y)))
        if not point_in_rects(x, y, bed_rects, 0.5):
            fails.append(('R2', 'shrub outside every mulch bed at (%.0f, %.0f)' % (x, y)))
        if wall_dist(x, y, segs) > yard.BED_DEPTH + 6.0:
            fails.append(('R2', 'shrub %.0f in from the nearest real wall at (%.0f, %.0f)'
                          % (wall_dist(x, y, segs), x, y)))
    verts, where = build_props(site, vt)
    info['props'] = sorted(where)
    if 'ac' in where:
        x, y = where['ac']
        d = wall_dist(x, y, segs)
        if inside_any(x, y, polys) or not (8.0 <= d <= 60.0):
            fails.append(('R3', 'AC at (%.0f, %.0f) is %.0f in from the nearest wall%s'
                          % (x, y, d, ' and inside a footprint' if inside_any(x, y, polys) else '')))
    for key in ('mailbox', 'pole'):
        if key in where:
            x, y = where[key]
            if inside_any(x, y, polys) or wall_dist(x, y, segs) < 10 * FT:
                fails.append(('R3', '%s at (%.0f, %.0f) is %.1f ft from a wall' % (key, x, y, wall_dist(x, y, segs) / FT)))
    for x, y, _yaw, _z in anchors(site).get('trash', ()):
        if inside_any(x, y, polys, margin=6.0) and wall_dist(x, y, segs) < 12.0:
            fails.append(('R3', 'trash can inside a building at (%.0f, %.0f)' % (x, y)))
    spec = sc.scatter[0] if sc.scatter else None
    if spec is not None:
        g, _ch = scatter_grass(spec, density_scale=0.25)
        try:
            from denngl_passes.grass import veg_breakup
            from denngl_passes.tiers import TIER_SETTINGS
            g = veg_breakup(g, spec, TIER_SETTINGS.get(tier) if hasattr(TIER_SETTINGS, 'get') else None)
        except Exception:
            pass
        info['blades'] = int(len(g))
        bad = _pts_inside(np.asarray(g[:, :2], 'f8'), polys, margin=3.0)
        paved = np.zeros(len(g), bool)
        for r in site.paved:
            paved |= (g[:, 0] > r[0] + 3) & (g[:, 0] < r[2] - 3) & (g[:, 1] > r[1] + 3) & (g[:, 1] < r[3] - 3)
        if bad.any():
            i = int(np.nonzero(bad)[0][0])
            fails.append(('R4', '%d grass blades inside footprints, e.g. (%.0f, %.0f)' % (int(bad.sum()), g[i, 0], g[i, 1])))
        if paved.any():
            i = int(np.nonzero(paved)[0][0])
            fails.append(('R4', '%d grass blades on paving, e.g. (%.0f, %.0f)' % (int(paved.sum()), g[i, 0], g[i, 1])))
    if segs:                                  # R6 the lawn reaches past the building on every side
        P = np.asarray([a for sg in segs for a in sg], 'f8').reshape(-1, 2)
        lo, hi = P.min(0), P.max(0)
        if spec is None:
            fails.append(('R6', 'no lawn at all around a %.0f x %.0f ft structure' % ((hi[0] - lo[0]) / FT, (hi[1] - lo[1]) / FT)))
        else:
            G = np.asarray(spec.ground_poly, 'f8')
            m = min(lo[0] - G[:, 0].min(), lo[1] - G[:, 1].min(), G[:, 0].max() - hi[0], G[:, 1].max() - hi[1])
            info['lawn_margin_ft'] = round(float(m) / FT, 1)
            if m < LAWN_MARGIN:
                fails.append(('R6', 'lawn ends %.1f ft %s the walls on one side (structure %.0f x %.0f ft)'
                              % (abs(m) / FT, 'inside' if m < 0 else 'past', (hi[0] - lo[0]) / FT, (hi[1] - lo[1]) / FT)))
    for bd in site.fbeds or []:
        mx, my = (bd.a[0] + bd.b[0]) / 2, (bd.a[1] + bd.b[1]) / 2
        if wall_dist(mx, my, segs) > 8.0:
            fails.append(('R5', 'bed edge (%.0f, %.0f) is %.0f in from any real wall' % (mx, my, wall_dist(mx, my, segs))))
        cx, cy = (bd.rect[0] + bd.rect[2]) / 2, (bd.rect[1] + bd.rect[3]) / 2
        if inside_any(cx, cy, polys, margin=2.0):
            fails.append(('R5', 'bed centre (%.0f, %.0f) inside a footprint' % (cx, cy)))
    info['beds'] = len(site.fbeds or [])
    return fails, info


def _cases():
    from tests._general_plans import PLANS
    return (['fixture:' + p for p in FIXTURES] + ['preset:30x40x12 + Shop/Office']
            + ['gen:' + n for n in PLANS])


# Known failures at 19a2cd8 (47218fd + QB-15o..u; CQ sweep 2026-11-30).  strict: a fix flips the
# case to XPASS and fails the run, so the entry must then be removed.  Root causes (file:line at 19a2cd8):
#  CLEAR   trees / palms 11-14.9 ft from a real wall (rule: TREE_WALL_CLEAR 15 ft, yard.py:34):
#          veg_lib/scatter.py:68 tall_ok measures only site.house_rects, which miss wall items on
#          raised floors (z0 > ground + 30 skip: veg_lib/common.py:249, yard.py:108) and outbuildings.
#  RAISED  with the roof off, grass grows inside a house on a raised floor: frame_view.py:489 drops
#          every mesh whose bottom is > ground + 30 from the lawn exclude rects (walls on piers).
#  PORCH   decks / porches are wall candidates for beds (yard.py:459 yard_walls(walls + blockers
#          + rooms)): mulch beds and shrubs along deck and porch edges, 2-8 ft off the house.
#  ANGLED  an angled wall item's plan AABB is not thin, so yard.py:388-390 treats it as a solid
#          room block and beds follow the bounding box, not the wall (odd-angle plans).
#  SLAB    a bare room / slab with no walls gets foundation beds on its edges (yard.py:463
#          solid_walls(rooms, ...)); the real stem wall is ~44 in away.
#  LOT     frame_view.py:480 caps the lawn at 70 ft half size: a structure reaching past ~70 ft from
#          its centre has no lawn on that side (R6) and the mailbox (veg_lib/lot.py:427-438) lands
#          within 10 ft of a wall.
# QB-15v (qb-rend-veg, 2026-11-30) fixed CLEAR, RAISED, PORCH, ANGLED, SLAB and the LOT mailbox
# (MAILBOX_CLEAR); left: the LOT lawn cap (R6, CP's frame_view._lawn half_ft; f48d75f upstream).
KNOWN = {
    'gen:huge': 'LOT',
}


def _param(case):
    if case in KNOWN:
        return pytest.param(case, marks=pytest.mark.xfail(strict=True, reason='known: ' + KNOWN[case]))
    return case

def _dedupe(fails):
    seen, out = {}, []
    for r, d in fails:
        seen[r] = seen.get(r, 0) + 1
        if seen[r] <= 3:
            out.append((r, d))
    return out, seen


@pytest.mark.parametrize('case', [_param(c) for c in _cases()])
def test_cq_rend_general_yard_rules(case):
    faces, opts = load_plan(case)
    fails, info = check(faces, opts)
    out, counts = _dedupe(fails)
    assert not fails, (case, counts, out, info)


def test_cq_rend_general_covers_every_fixture_and_the_sweep_list():
    from tests._general_plans import PLANS
    assert len(FIXTURES) >= 9, FIXTURES
    want = {'shed', 'lshape', 'ushape', 'twostory', 'oddangle', 'slab', 'deck', 'house_garage',
            'large', 'huge', 'noroof', 'empty'}
    assert want <= set(PLANS)


if __name__ == '__main__':          # report mode: python -m tests.test_cq_rend_general
    import json
    rows = []
    for case in _cases():
        try:
            faces, opts = load_plan(case)
            fails, info = check(faces, opts)
            out, counts = _dedupe(fails)
            rows.append({'case': case, 'crash': False, 'counts': counts, 'fails': out, 'info': info})
        except Exception as exc:
            import traceback
            rows.append({'case': case, 'crash': True, 'error': traceback.format_exc()[-1500:]})
        print('ROW', json.dumps(rows[-1], default=str), flush=True)