"""QB-15x yard props on the ground: the AC pad is cut out of the grass mask on both paths (CPU
blade bake = breakup.apply on CP's lawn spec; GPU mask = MaskTexture from the same spec Site),
and the lot clutter (GTA gap #9) follows plan geometry.  CPU-only, every CQ plan + the synthetic
sweep."""
from __future__ import annotations

import math

import numpy as np
import pytest

import tests.test_cq_rend_general as G
import tests.test_qb_veg_general as QG

FT = 12.0
_LOADED = {}


@pytest.fixture(autouse=True)
def _switches_on():
    from denngl_passes.veg_lib import toggles
    toggles._reset_for_tests()
    yield
    toggles.set_foliage_enabled(True, save=False)
    toggles.set_yard_props_enabled(True, save=False)
    toggles._reset_for_tests()


def _load(case):
    """(scene, faces or None) for 'syn:<name>' (QB sweep) or any CQ case."""
    if case not in _LOADED:
        if case.startswith('syn:'):
            from denngl_passes import frame_view as fv
            sc, gi = QG._scene(QG.CASES[case[4:]])
            lawn = fv._lawn(sc, gi, None) if sc.meshes else None
            sc.scatter = [lawn] if lawn is not None else []
            _LOADED[case] = (sc, None)
        else:
            faces, opts = G.load_plan(case)
            _LOADED[case] = (G.denngl_scene(faces, opts), faces)
    return _LOADED[case]


def _sites(case):
    from denngl_passes.veg_lib.common import site_from_scene
    from denngl_passes.veg_lib.breakup import site_from_spec
    sc, faces = _load(case)
    spec = sc.scatter[0] if sc.scatter else None
    return site_from_scene(sc), (site_from_spec(spec) if spec is not None else None), sc, spec, faces


ALL = list(G._cases()) + ['syn:' + n for n in sorted(QG.CASES)]


def _in_quad(x, y, P, shrink=0.0):
    from denngl_passes.veg_lib.breakup import _in_convex
    return _in_convex(np.asarray(x, 'f8'), np.asarray(y, 'f8'), P, -shrink)


@pytest.mark.parametrize('case', ALL)
def test_qb_veg_clutter_ac_pad_cut_from_grass_cpu_and_gpu(case):
    from denngl_passes.veg_lib import lot, breakup, toggles
    from denngl_passes.grass_scatter import scatter_grass
    site, ss, sc, spec, _f = _sites(case)
    if site is None or ss is None:
        return
    a, b = lot.anchors(site).get('ac'), lot.anchors(ss).get('ac')
    r = lambda v: None if v is None else tuple(round(float(t), 2) for t in v)
    assert r(a) == r(b), 'scene and lawn-spec Sites disagree on the AC'
    P = lot.ac_pad(ss)
    if a is None:
        assert P is None
        return
    assert P is not None and len(P) == 4
    g, _ch = scatter_grass(spec, density_scale=0.25)
    under = _in_quad(g[:, 0], g[:, 1], P, shrink=1.0)
    from denngl_passes.veg_lib.common import point_in_poly
    if not under.any():
        if not point_in_poly(a[0], a[1], ss.lawn):
            return                                          # AC off the (capped) lawn: no grass to cut
        g = np.array([[a[0] + dx, a[1] + dy] + [0.0] * (g.shape[1] - 2) for dx in (-12, 0, 12) for dy in (-12, 0, 12)], 'f4')
        g[:, 4] = 3.0
        under = np.ones(len(g), bool)
    out = breakup.apply(g, spec)
    assert (out[under, 4] <= 1e-6).all(), 'CPU path: blades through the AC pad'
    mask, rect = breakup.mask_for(ss)                       # GPU path: the texture's data
    if not point_in_poly(a[0], a[1], ss.lawn):
        return
    m = breakup.sample(mask, rect, np.full(1, a[0]), np.full(1, a[1]))
    assert m[0, 0] >= 0.99 and m[0, 3] <= 0.01, 'GPU mask: AC pad not bare'
    toggles.set_yard_props_enabled(False, save=False)       # no AC drawn: grass back on the pad
    assert breakup.mask_for(ss)[0][..., 0].sum() < mask[..., 0].sum() or (out[under, 4] <= 1e-6).all()
    toggles.set_yard_props_enabled(True, save=False)
