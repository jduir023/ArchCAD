"""CP task 6.1: the default ground is a mown lawn - ~3 in, dense fine blades, colour variation,
optional mow stripes, longer grass only along the lawn border, ground anti-tiling (offscreen)."""
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from denngl_passes import grass_scatter as gs  # noqa: E402
from denngl_passes import frame_view as fv  # noqa: E402
from denngl_passes import tiers  # noqa: E402

HALF = 360.0
RECT = (-120.0, -60.0, 120.0, 60.0)


def _spec(stripes=True, mown=True):
    sq = [(-HALF, -HALF), (HALF, -HALF), (HALF, HALF), (-HALF, HALF)]
    p = {'exclude_rects': np.array([RECT]), 'dirt_margin_in': fv.LAWN_DIRT_IN, 'height_in': fv.LAWN_HEIGHT_IN,
         'width_in': fv.LAWN_WIDTH_IN, 'mown': mown}
    if stripes:
        p.update(mow_stripe_in=fv.LAWN_MOW_STRIPE[0], mow_stripe_amp=fv.LAWN_MOW_STRIPE[1])
    return gs.LocalScatterSpec(ground_poly=sq, seed=11, density_per_ft2=30.0, params=p)


def _edge(inst):
    x, y = inst[:, 0].astype('f8'), inst[:, 1].astype('f8')
    return np.minimum(HALF - np.abs(x), HALF - np.abs(y))


def test_lawn_params_are_a_mown_lawn():
    assert 2.4 <= fv.LAWN_HEIGHT_IN[0] and fv.LAWN_HEIGHT_IN[1] <= 3.6
    assert fv.LAWN_WIDTH_IN[1] <= 0.13
    w, a = fv.LAWN_MOW_STRIPE
    assert w > 12.0 and 0.0 < a <= 0.08                     # subtle
    t = tiers.TIERS['high']
    assert t.grass_density_ft2 >= 70.0 and t.grass_max_instances >= 500_000
    assert tiers.TIERS['ultra'].grass_density_ft2 >= t.grass_density_ft2


def test_mown_blades_are_short_fine_upright_and_varied():
    inst, _ = gs.scatter_grass(_spec(), density_override=30.0)
    inner = _edge(inst) > 60.0
    h, w, lean = inst[inner, 4], inst[inner, 5], inst[inner, 6]
    healthy = h > 2.0                                       # away from the trampled dirt strip
    assert 2.6 < np.median(h[healthy]) < 3.4 and h.max() < 4.5      # ~3 in, no seed-head tufts
    assert w.max() <= fv.LAWN_WIDTH_IN[1] + 1e-6
    assert np.median(lean) < 0.45 and (lean > 1.0).mean() < 0.005
    ratio = inst[inner, 9] / inst[inner, 7]
    assert ratio.std() > 0.1                                # colour families survive
    again, _ = gs.scatter_grass(_spec(), density_override=30.0)
    assert np.array_equal(inst, again)


def test_mow_stripes_alternate_tint_and_lean():
    inst, _ = gs.scatter_grass(_spec(), density_override=30.0)
    plain, _ = gs.scatter_grass(_spec(stripes=False), density_override=30.0)
    s, k = gs.mow_stripe_macro(inst[:, 0], inst[:, 1], fv.LAWN_MOW_STRIPE[0])   # r5: meandering bands
    lum = inst[:, 7:10].mean(1) / gs.lawn_macro_tint(*gs.lawn_macro(inst[:, 0], inst[:, 1])[2:]).mean(1)
    assert lum[s > 0.9].mean() > lum[s < -0.9].mean() * 1.06
    up = np.sin(inst[:, 3])                                 # plan +y component of the lean direction
    assert up[s > 0.9].mean() > 0.4 and up[s < -0.9].mean() < -0.4
    assert len(plain) == len(inst)
    assert abs(np.sin(plain[:, 3]).mean()) < 0.05            # no stripes: no preferred direction


def test_longer_grass_only_along_the_border():
    inst, _ = gs.scatter_grass(_spec(), density_override=30.0)
    out = gs.edge_band(inst, _spec())
    assert out.shape == inst.shape and np.array_equal(out[:, :4], inst[:, :4])
    e = _edge(inst)
    grown = out[:, 4] > inst[:, 4] * 1.2
    assert grown[e < 12].mean() > 0.3
    assert not grown[e > gs.EDGE_TALL_IN].any()
    assert gs.edge_band(inst, _spec(mown=False)) is inst     # only for a mown lawn


def test_derived_lawn_is_mown_with_stripes():
    from types import SimpleNamespace as NS
    import pytest
    pytest.importorskip('scene3d')
    sc = NS(radius=600.0, meshes=[NS(bmin=(-100, 0, -50), bmax=(100, 96, 50), pick_only=False)])
    lawn = fv._lawn(sc, {'cx': 0.0, 'cz': 0.0, 'y': 0.0, 'size': 8000.0}, None)
    assert lawn.params['mown'] is True
    assert tuple(lawn.params['width_in']) == fv.LAWN_WIDTH_IN
    assert (lawn.params['mow_stripe_in'], lawn.params['mow_stripe_amp']) == fv.LAWN_MOW_STRIPE


def test_ground_shader_anti_tiling_and_stripes():
    src = (ROOT / 'shaders' / 'pbr.frag.glsl').read_text()
    assert 'u_mow' in src and 'uvm' in src and 'textureLod(u_albedo_map, vec2(0.5), 16.0)' in src
    from denngl_passes.pbr import mow_uniform
    assert mow_uniform(None) == (1.0, 0.0)
    assert mow_uniform(_spec()) == fv.LAWN_MOW_STRIPE
    assert mow_uniform(_spec(stripes=False)) == (1.0, 0.0)
    card = (ROOT / 'shaders' / 'grass_card.frag.glsl').read_text()
    assert 'i < 12' in card
    from denngl_passes.grass import CARD_SIZE_IN
    assert CARD_SIZE_IN[1] < 4.0
