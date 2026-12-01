"""CP 8.5: grass chunk culling is vectorised and bounded by the blade LOD distance, so a big
plan's lawn (thousands of chunks) costs the same per frame as a small one."""
import math
import time

import numpy as np

from denngl_passes import grass
from denngl_passes.tiers import TIERS


def _vp(cam, target, fov=55.0, aspect=16 / 9, near=6.0, far=60000.0):
    cam, target = np.asarray(cam, 'f8'), np.asarray(target, 'f8')
    f = target - cam
    f /= np.linalg.norm(f)
    s = np.cross(f, (0.0, 1.0, 0.0))
    s /= np.linalg.norm(s)
    u = np.cross(s, f)
    view = np.eye(4)
    view[0, :3], view[1, :3], view[2, :3] = s, u, -f
    view[:3, 3] = -view[:3, :3] @ cam
    t = 1.0 / math.tan(math.radians(fov) / 2)
    proj = np.zeros((4, 4))
    proj[0, 0], proj[1, 1] = t / aspect, t
    proj[2, 2], proj[2, 3] = (far + near) / (near - far), 2 * far * near / (near - far)
    proj[3, 2] = -1.0
    return proj @ view


def _field(cls, w_ft, d_ft, chunk_in):
    g = cls.__new__(cls)
    g.chunks = []
    for cz in range(int(d_ft * 12 // chunk_in)):
        for cx in range(int(w_ft * 12 // chunk_in)):
            x0, z0 = cx * chunk_in, -(cz + 1) * chunk_in
            g.chunks.append({'bmin': (x0, -36.0, z0), 'bmax': (x0 + chunk_in, -30.0, z0 + chunk_in), 'n': 500})
    g._arr = None
    g.tier = TIERS['high']
    return g


def _scalar_blades(g, planes, cam, lod_far):
    out = []
    for i, c in enumerate(g.chunks):
        if not grass.aabb_visible(planes, c['bmin'], c['bmax']):
            continue
        centre = (np.asarray(c['bmin']) + np.asarray(c['bmax'])) * 0.5
        dmin = max(0.0, float(np.linalg.norm(centre - cam)) - 0.5 * math.hypot(120.0, 120.0))
        if dmin <= lod_far:
            out.append(i)
    return out


def test_vectorised_frustum_matches_scalar():
    rng = np.random.default_rng(3)
    planes = grass.frustum_planes(_vp((100, 300, 900), (0, -36, -400)))
    lo = rng.uniform(-3000, 3000, (500, 3))
    hi = lo + rng.uniform(1, 600, (500, 3))
    vec = grass.aabbs_visible(planes, lo, hi)
    ref = [grass.aabb_visible(planes, a, b) for a, b in zip(lo, hi)]
    assert vec.tolist() == ref and 0 < vec.sum() < len(ref)


def test_blade_chunks_match_scalar_and_stop_at_lod_far():
    g = _field(grass.GrassField, 300, 300, 120.0)
    cam = np.array((1800.0, 66.0, -300.0))
    planes = grass.frustum_planes(_vp(cam, (1800.0, -36.0, -2400.0)))
    lod_far = g.tier.grass_lod_far
    got = [i for _, i in g.visible_order(planes, cam, lod_far)]
    assert sorted(got) == _scalar_blades(g, planes, cam, lod_far)
    d = [dm for dm, _ in g.visible_order(planes, cam, lod_far)]
    assert d == sorted(d)


def test_draw_count_does_not_grow_with_the_lawn():
    cam = np.array((1800.0, 66.0, -300.0))
    planes = grass.frustum_planes(_vp(cam, (1800.0, -36.0, -2400.0)))
    small = _field(grass.GrassField, 300, 300, 120.0)
    huge = _field(grass.GrassField, 900, 600, 120.0)
    a = len(small.visible_order(planes, cam, small.tier.grass_lod_far))
    b = len(huge.visible_order(planes, cam, huge.tier.grass_lod_far))
    assert b == a and len(huge.chunks) == 5400
    t0 = time.perf_counter()
    for _ in range(20):
        huge.visible_order(planes, cam, huge.tier.grass_lod_far)
    assert (time.perf_counter() - t0) / 20 < 0.004     # was ~19 ms for the 5-house stress lawn


def test_card_ring_matches_scalar():
    g = _field(grass.CardField, 900, 600, grass.CARD_CHUNK_IN)
    cam = np.array((1800.0, 66.0, -300.0))
    planes = grass.frustum_planes(_vp(cam, (1800.0, -36.0, -2400.0)))
    r3 = g.ring()[3]
    ref = []
    for i, c in enumerate(g.chunks):
        lo, hi = np.asarray(c['bmin']), np.asarray(c['bmax'])
        dmin = float(np.linalg.norm(np.clip(cam, lo, hi) - cam))
        far = float(np.linalg.norm(np.maximum(np.abs(lo - cam), np.abs(hi - cam))))
        if far < grass.OUTSIDE_FADE[0] or dmin > r3 or not grass.aabb_visible(planes, c['bmin'], c['bmax']):
            continue
        ref.append(i)
    assert g.ring_chunks(planes, cam, r3) == ref and ref
