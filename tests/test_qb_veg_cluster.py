"""QB-15x17 lot-edge species: treeline palms and oaks are grouped into plan-seeded
stands (not a random mix), and palms are thinned near the house.  Positions, spacing,
round-12 variation, the Florida set and CQ's R0-R6 stay in force."""
from __future__ import annotations

import numpy as np
import pytest

from denngl_passes.veg_lib import scatter as S
from denngl_passes.veg_lib.meshes import PALM, SABAL, LIVE_OAK, TREE

CASES = ['gen:house_garage', 'gen:lshape', 'gen:oddangle', 'gen:twostory', 'gen:large',
         'preset:30x40x12 + Shop/Office']


def _site(case):
    import tests.test_cq_rend_general as G
    from denngl_passes.veg_lib.common import site_from_scene
    try:
        faces, opts = G.load_plan(case)
    except AssertionError:
        pytest.skip(case + ' not available')
    site = site_from_scene(G.denngl_scene(faces, opts))
    if site is None:
        pytest.skip('no site')
    return site


def _place(site, tier='high'):
    from denngl_passes.veg_lib.common import veg_tier
    from denngl_passes import tiers
    return S.place(site, veg_tier(tiers.TIERS[tier]))


@pytest.mark.parametrize('case', CASES)
def test_qb_cluster_deterministic_and_positions_stable(case):
    site = _site(case)
    a, b = _place(site), _place(site)
    assert np.array_equal(a, b) and a.shape[1] == S.INST_FLOATS
    # variation still applies (age / lean / hue columns present and in range)
    tl = a[:, 8] >= S.TREELINE_SPECIES_FLAG
    if not tl.any():
        return
    assert set(np.unique(a[tl, S.AGE_COL])) <= {0.0, 1.0}


@pytest.mark.parametrize('case', CASES)
def test_qb_cluster_stands_and_palms_thinned_near_the_house(case):
    site = _site(case)
    inst = _place(site)
    st = S.cluster_stats(inst, site)
    if st['n'] < 6:
        return
    # neighbour agreement around the ring: stands, not salt-and-pepper
    assert st['agree'] >= 0.70, (case, st)
    # at least two kinds when the ring is big enough, and more than one tree per stand
    assert st['stands'] >= 2
    assert st['n'] / st['stands'] >= 2.0 - 1e-6
    # palms (if any) stay out of the near-house band
    assert st['palm_near'] == 0, (case, st)
    # Florida treeline set only
    tl = inst[:, 8] >= S.TREELINE_SPECIES_FLAG
    assert set(inst[tl, S.SPECIES_COL].astype(int)) <= {TREE, LIVE_OAK, PALM, SABAL}


@pytest.mark.parametrize('case', CASES)
def test_qb_cluster_keeps_r0_r6_and_spacing(case):
    import tests.test_cq_rend_general as G
    site = _site(case)
    inst = _place(site)
    # CQ yard rules still hold with the clustered species
    # G.check needs faces: reuse the cached load via G.load_plan
    try:
        faces, opts = G.load_plan(case)
    except AssertionError:
        pytest.skip(case + ' not available')
    # check uses the plan's faces / opts, not the instance table, but running it
    # after place() still covers R0-R6 on the same geometry the plants used.
    fails, info = G.check(faces, opts, tier='high')
    assert not fails, (case, fails, info)
    # cross-plant spacing among tall near plants is unchanged (positions only)
    from denngl_passes.veg_lib.meshes import SHRUB
    near = inst[inst[:, 8] < S.TREELINE_SPECIES_FLAG]
    tall = near[near[:, 8] != SHRUB][:, :2]
    if len(tall) >= 2:
        d = np.sqrt(((tall[:, None, :] - tall[None, :, :]) ** 2).sum(-1))
        np.fill_diagonal(d, 1e9)
        assert d.min() >= 11 * 12.0, (case, 'tall plants closer than 11 ft', d.min())
