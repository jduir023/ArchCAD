"""QB-15u generality sweep (qb-rend-veg): yard, veg, props, drive / walk and accents must
work on any structure the owner draws, from the plan geometry alone.  Synthetic plans over
footprint shapes (rect, L, U, angled, curved), several buildings, slab- or deck-only, two
storeys, no roof, an empty plan, and very large / tiny plans.  Every case runs the whole QB
CPU path (CP's lawn spec -> scene and spec Sites -> placement, props, decals, mask, blade
breakup) and must not crash, hang, or put anything inside a building."""
from __future__ import annotations

import math
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

FT = 12.0
GZ, FZ = -36.0, 0.0


def _mesh(part, material, x0, y0, x1, y1, z0, z1, uid=-1):
    return NS(part=part, material=material, pick_only=False, uid=uid,
              bmin=(min(x0, x1), z0, -max(y0, y1)), bmax=(max(x0, x1), z1, -min(y0, y1)))


def _walls(poly, uid0, z0=FZ, h=96.0, t=3.0):
    """One wall item per polygon edge (scene3d gives each its plan AABB, so angled and
    curved edges come out as fat boxes - the case the yard code must survive)."""
    out = []
    n = len(poly)
    for i in range(n):
        (ax, ay), (bx, by) = poly[i], poly[(i + 1) % n]
        for mat in ('siding:lap4:#ece8de', 'drywall:#dcd6c8'):
            out.append(_mesh('wall', mat, min(ax, bx) - t, min(ay, by) - t, max(ax, bx) + t, max(ay, by) + t,
                             z0, z0 + h, uid0 + i))
    return out


def _floor(x0, y0, x1, y1, z=FZ):
    """Plain floor slab mesh (no tile quads: plan_layout falls back to its rect)."""
    return _mesh('floor', 'floorwood:#a0784a', x0, y0, x1, y1, z - 1.0, z)


def _base(poly, roof=True):
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    m = [_mesh('foundation', 'concrete:#7a756e', min(xs) - 4, min(ys) - 4, max(xs) + 4, max(ys) + 4, GZ, FZ)]
    if roof:
        m.append(_mesh('roof', 'shingle:#333', min(xs) - 18, min(ys) - 18, max(xs) + 18, max(ys) + 18, FZ + 96, FZ + 160))
    return m


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _rot(poly, deg, c=(0.0, 0.0)):
    a = math.radians(deg)
    return [(c[0] + (x - c[0]) * math.cos(a) - (y - c[1]) * math.sin(a),
             c[1] + (x - c[0]) * math.sin(a) + (y - c[1]) * math.cos(a)) for x, y in poly]


def _house(poly, uid0=1, roof=True, stories=1, drive=None):
    m = _base(poly, roof) + _walls(poly, uid0)
    for k in range(1, stories):
        m += _walls(poly, uid0 + 100 * k, z0=FZ + 96.0 * k + 12.0)
    if drive:
        m.append(_mesh('drive', 'concrete:#9a9a9a', *drive, GZ, GZ + 4))
    return m


def _cases():
    L = [(0, 0), (480, 0), (480, 240), (240, 240), (240, 480), (0, 480)]
    U = [(0, 0), (600, 0), (600, 480), (420, 480), (420, 180), (180, 180), (180, 480), (0, 480)]
    circle = [(240 + 200 * math.cos(2 * math.pi * k / 24), 240 + 200 * math.sin(2 * math.pi * k / 24)) for k in range(24)]
    return {
        'rect': _house(_rect(0, 0, 360, 480), drive=(60, -300, 300, -4)) + [_floor(0, 0, 360, 480)],
        'L': _house(L) + [_floor(0, 0, 480, 240), _floor(0, 240, 240, 480)],
        'U': _house(U),
        'angled': _house(_rot(_rect(0, 0, 360, 480), 30, (180, 240))),
        'curved': _house(circle),
        'two_buildings': _house(_rect(0, 0, 360, 480)) + _house(_rect(720, 120, 1080, 480), uid0=50),
        'slab_only': [_mesh('slab', 'concrete:#9a9a9a', 0, 0, 480, 360, GZ, GZ + 4)],
        'deck_only': [_mesh('deck', 'deckwood:#c4a06a', 0, 0, 240, 192, GZ + 20, GZ + 30)],
        'two_story': _house(_rect(0, 0, 360, 480), stories=2),
        'no_roof': _house(_rect(0, 0, 360, 480), roof=False),
        'rooms_only': _base(_rect(0, 0, 360, 480)) + [_floor(0, 0, 360, 480)],
        'empty': [],
        'huge': _house(_rect(0, 0, 400 * FT, 300 * FT)) + [_floor(0, 0, 400 * FT, 300 * FT)],
        'tiny': _house(_rect(0, 0, 48, 72), roof=False),
        'garage_door': _house(_rect(0, 0, 360, 480)) + [
            _mesh('opening', 'doorpaint:#efece4', 40, -2.5, 148, -1.0, 0.6, 84.0, 90),
            _mesh('opening', 'doorpaint:#efece4', 220, -2.5, 256, -1.0, 0.6, 80.0, 91)],
    }


CASES = _cases()


def _scene(meshes):
    if meshes:
        lo = np.min([m.bmin for m in meshes], 0)
        hi = np.max([m.bmax for m in meshes], 0)
        c = (lo + hi) / 2
        r = float(np.linalg.norm(hi - lo) / 2)
    else:
        c, r = np.zeros(3), 300.0
    sc = NS(meshes=list(meshes), scatter=[], ground={'z': GZ}, radius=max(r, 120.0), materials={},
            center=(float(c[0]), GZ, float(c[2])))
    return sc, {'cx': float(c[0]), 'y': GZ, 'cz': float(c[2]), 'size': 8000.0}


def _inside_any(x, y, rects, pad=0.0):
    return any(r[0] - pad < x < r[2] + pad and r[1] - pad < y < r[3] + pad for r in rects)


@pytest.mark.parametrize('name', sorted(CASES))
def test_qb_veg_general_any_structure(name):
    from denngl_passes import frame_view as fv
    from denngl_passes.veg_lib import breakup, hardscape, lot, yard
    from denngl_passes.veg_lib.common import site_from_scene, veg_tier
    from denngl_passes.veg_lib.scatter import place
    t0 = time.perf_counter()
    sc, gi = _scene(CASES[name])
    spec = fv._lawn(sc, gi, None)
    assert spec is not None
    sc.scatter = [spec]
    lay = spec.params.get(yard.PLAN_KEY)
    a = site_from_scene(sc)
    b = breakup.site_from_spec(spec)
    if name in ('empty',):
        assert a is None and lay is None
    rects = [tuple(r) for r in (lay or {}).get('walls', []) + (lay or {}).get('rooms', [])]
    blockers = [tuple(r) for r in (lay or {}).get('blockers', [])]
    if a is not None:
        assert a.hard == (b.hard if b is not None else None) or lay is None
        h = a.hard
        if h:
            for r in hardscape.slabs(h):
                assert r[2] > r[0] and r[3] > r[1]
                assert not hardscape._hit(r, rects, -0.5), (name, 'slab in a building', r)
                others = [o for o in blockers if h.get('drawn') is None
                          or lot._overlap_area(o, tuple(v - 2.0 if i < 2 else v + 2.0 for i, v in enumerate(h['drawn']))) <= 0]
                assert not hardscape._hit(r, others, -2.5), (name, 'slab on a blocker', r)
            for x, y, _k in h['accents']:
                assert not _inside_any(x, y, rects, 24.0), (name, 'accent in a building')
            for x, y, r, _k in h['patches']:
                assert not _inside_any(x, y, rects), (name, 'patch in a building')
            assert all(not hardscape._hit(bd.rect, hardscape.slabs(h)) for bd in a.fbeds)
        for tier in ('low', 'high', 'ultra'):
            vt = veg_tier(tier)
            inst = place(a, vt)
            assert np.all(np.isfinite(inst))
            for row in inst:
                if row[8] < 2.0:                          # trees and palms (not shrubs, treeline flag < 8)
                    assert not _inside_any(row[0], row[1], rects or a.house_rects, 12.0), (name, tier, 'tree in a building')
            if h:
                sl = hardscape.slabs(h)
                for row in inst:
                    if int(row[8]) == 2:
                        assert not _inside_any(row[0], row[1], sl), (name, tier, 'shrub on concrete')
            v, where = lot.build_props(a, vt)
            assert np.all(np.isfinite(v))
            for k in ('mailbox', 'pole', 'ac'):
                if k in where:
                    assert not _inside_any(*where[k][:2], rects or a.house_rects, 6.0), (name, tier, k, 'in a building')
            d = lot.place_decals(a, vt)
            assert np.all(np.isfinite(d))
    if b is not None:
        mask, rect = breakup.build_mask(b)
        assert mask.shape == (breakup.RES, breakup.RES, 4) and rect[2] > rect[0]
        rng = np.random.default_rng(3)
        P = np.asarray(spec.ground_poly)
        inst = np.zeros((500, 11), 'f4')
        inst[:, 0] = rng.uniform(P[:, 0].min(), P[:, 0].max(), 500)
        inst[:, 1] = rng.uniform(P[:, 1].min(), P[:, 1].max(), 500)
        inst[:, 4], inst[:, 7:10] = 3.0, 1.0
        out = breakup.apply(inst, spec)
        assert out.shape == inst.shape and np.all(np.isfinite(out))
    assert time.perf_counter() - t0 < 20.0, (name, 'too slow')


def test_qb_veg_general_cases_cover_the_rule():
    """The sweep keeps the shapes CQ's rule names (any footprint, several buildings, slab- /
    deck-only, two storeys, no roof, empty, huge, tiny)."""
    need = {'L', 'U', 'angled', 'curved', 'two_buildings', 'slab_only', 'deck_only', 'two_story',
            'no_roof', 'empty', 'huge', 'tiny'}
    assert need <= set(CASES)
