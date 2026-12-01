"""CP task 5b: lawn default ground - varied blades, worn dirt only at footprints / paths (offscreen)."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import grass_scatter as gs  # noqa: E402
from denngl_passes import frame_view as fv  # noqa: E402

HALF = 360.0
RECT = (-120.0, -60.0, 120.0, 60.0)     # a 20 x 10 ft footprint
ROUGH_HEIGHT_IN = (2.2, 5.0)            # the unmown (rough) lawn path; the default is mown (test_cp_mown_lawn)


def _spec(margin=12.0, paths=(), seed=11):
    sq = [(-HALF, -HALF), (HALF, -HALF), (HALF, HALF), (-HALF, HALF)]
    return gs.LocalScatterSpec(ground_poly=sq, exclude_polys=list(paths), seed=seed, density_per_ft2=30.0,
                               params={'exclude_rects': np.array([RECT]), 'dirt_margin_in': margin,
                                       'height_in': ROUGH_HEIGHT_IN})


def _dist(x, y):
    ex = np.maximum(np.maximum(RECT[0] - x, x - RECT[2]), 0.0)
    ey = np.maximum(np.maximum(RECT[1] - y, y - RECT[3]), 0.0)
    return np.hypot(ex, ey)


def test_dirt_mask_only_at_footprint_edges():
    assert gs.lawn_dirt_mask(_spec(margin=0.0)) is None
    m, rect = gs.lawn_dirt_mask(_spec())
    assert m.shape == (gs.DIRT_RES, gs.DIRT_RES) and rect == (-HALF, -HALF, HALF, HALF)
    xs = -HALF + (np.arange(gs.DIRT_RES) + 0.5) * (2 * HALF / gs.DIRT_RES)
    X, Y = np.meshgrid(xs, xs)
    d = _dist(X, Y)
    assert m[d == 0].min() > 0.99                       # bare under / at the footprint
    assert m[d > 1.65 * 12.0 + 1].max() < 1e-3          # lawn everywhere past the widest strip
    band = (d > 3) & (d < 1.65 * 12.0)
    assert 0.05 < m[band].mean() < 0.95 and m[band].std() > 0.1   # noisy edge, not a ruler line
    s = _spec()
    assert gs.lawn_dirt_mask(s) is gs.lawn_dirt_mask(s)  # memoised per spec


def test_dirt_mask_follows_paths():
    path = [(150.0, -300.0), (190.0, -300.0), (190.0, 300.0), (150.0, 300.0)]
    m, _ = gs.lawn_dirt_mask(_spec(paths=[path]))
    xs = -HALF + (np.arange(gs.DIRT_RES) + 0.5) * (2 * HALF / gs.DIRT_RES)
    col = lambda x: int(np.argmin(np.abs(xs - x)))
    row = int(np.argmin(np.abs(xs - 200.0)))
    assert m[row, col(170.0)] > 0.99 and m[row, col(250.0)] < 1e-3


def test_blades_thin_and_dry_near_dirt_and_vary():
    inst, _ = gs.scatter_grass(_spec(), density_override=30.0)
    d = _dist(inst[:, 0].astype('f8'), inst[:, 1].astype('f8'))
    assert (d > 0).all()
    near, far = (d > 2) & (d < 8), d > 40
    area = lambda lo, hi: (240 + 2 * hi) * (120 + 2 * hi) - (240 + 2 * lo) * (120 + 2 * lo)
    dens_near = near.sum() / area(2, 8)
    dens_far = far.sum() / ((2 * HALF) ** 2 - (240 + 80) * (120 + 80))
    assert dens_near < 0.6 * dens_far
    dry = inst[:, 7] > 1.4
    assert dry[near].mean() > 2 * dry[far].mean() and 0.01 < dry[far].mean() < 0.08
    h, lean = inst[far, 4], inst[far, 6]
    assert h.min() < 2.5 and h.max() > 6.5 and h.std() > 0.7          # varied height + tufts
    assert lean.min() < 0.2 and lean.max() > 1.0 and np.median(lean) < 0.5   # mostly upright, some flopped
    g = inst[far & ~dry]
    ratio = g[:, 9] / g[:, 7]                                           # blue / red: hue spread
    assert ratio.std() > 0.12
    again, _ = gs.scatter_grass(_spec(), density_override=30.0)
    assert np.array_equal(inst, again)                                  # deterministic


def test_no_margin_keeps_every_blade():
    a, _ = gs.scatter_grass(_spec(margin=0.0), density_override=10.0)
    b, _ = gs.scatter_grass(_spec(), density_override=10.0)
    assert len(b) < len(a)
    assert (_dist(a[:, 0].astype('f8'), a[:, 1].astype('f8')) > 0).all()


def test_lawn_is_default_ground_and_carries_dirt():
    from types import SimpleNamespace as NS
    assert fv._is_lawn(None)
    assert not fv._is_lawn(NS(key='paint:#7a3b2e', albedo=''))
    sc = NS(radius=600.0, meshes=[NS(bmin=(-100, 0, -50), bmax=(100, 96, 50), pick_only=False)])
    lawn = fv._lawn(sc, {'cx': 0.0, 'cz': 0.0, 'y': 0.0, 'size': 8000.0}, None)
    assert lawn.params['dirt_margin_in'] == fv.lawn_dirt_in(fv.site_metrics(sc))   # task 8.3: by eave height
    assert 10.0 <= lawn.params['dirt_margin_in'] <= 24.0
    assert tuple(lawn.params['height_in']) == fv.LAWN_HEIGHT_IN
    m, _ = gs.lawn_dirt_mask(lawn)
    assert m.max() > 0.99 and m.mean() < 0.05


def test_ground_shader_has_dirt_strip():
    src = (ROOT / 'shaders' / 'pbr.frag.glsl').read_text()
    for u in ('u_dirt_on', 'u_dirt_mask', 'u_dirt_albedo', 'u_dirt_rect', 'u_dirt_uv'):
        assert u in src
    from denngl_passes.pbr import OpaquePBRPass
    from types import SimpleNamespace as NS
    assert OpaquePBRPass().dirt_binding(NS(lawn=None)) is None
