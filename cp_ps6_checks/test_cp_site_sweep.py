"""Task 8.3 parametric sweep (headless): the look's size-dependent knobs follow the drawn site,
from an 8 x 10 ft shed to an 80 x 60 ft building, 1-2 stories, several buildings, no roof.
Synthetic scenes (Quick frame: x, y up, z; inches), no GL, no Qt."""
import math
import sys
import types

import numpy as np
import pytest

from denngl_passes import frame_view as fv, shadow_csm, ssao
from denngl_passes.tiers import TIERS

try:
    import scene3d  # noqa: F401
except Exception:                          # box / CI without the app: a stand-in ScatterSpec
    class _SS:
        def __init__(self, **kw):
            self.__dict__.update(kw)
    sys.modules['scene3d'] = types.SimpleNamespace(ScatterSpec=_SS)

GY = -36.0


def _mesh(mat, lo, hi):
    return types.SimpleNamespace(material=mat, bmin=tuple(lo), bmax=tuple(hi), pick_only=False)


def _building(x0, z0, w_ft, d_ft, stories=1, roof=True):
    w, d = w_ft * 12.0, d_ft * 12.0
    top = GY + 12.0 + 96.0 * stories
    out = [_mesh('concrete:#7a756e', (x0, GY, z0), (x0 + w, GY + 12.0, z0 + d)),
           _mesh('siding:lap4:#ece8de', (x0, GY + 12.0, z0), (x0 + w, top, z0 + d)),
           _mesh('drywall:#dcd6c8', (x0 + 6, GY + 12.0, z0 + 6), (x0 + w - 6, top, z0 + d - 6))]
    if roof:
        rise = min(w, d) * 0.5 * 0.5
        out.append(_mesh('shingle:#39414b', (x0 - 18, top, z0 - 18), (x0 + w + 18, top + rise, z0 + d + 18)))
    return out


def _scene(*blds, trees=True):
    ms = [m for b in blds for m in b]
    if trees:                                  # lot trees far out must not grow the site
        ms.append(_mesh('foliage:#2f6b3a', (3000, GY, 3000), (3200, GY + 400, 3200)))
        ms.append(_mesh('bark:#6b4a2a', (3090, GY, 3090), (3110, GY + 200, 3110)))
    return types.SimpleNamespace(meshes=ms, ground={'z': GY, 'key': 'grass'}, radius=600.0, materials={})


SITES = {
    'shed_8x10': _scene(_building(0, 0, 8, 10)),
    'noroof_24x20': _scene(_building(0, 0, 24, 20, roof=False)),
    'ref_like_40x30': _scene(_building(0, 0, 40, 30)),
    'two_story_40x30': _scene(_building(0, 0, 40, 30, stories=2)),
    'big_80x60': _scene(_building(0, 0, 80, 60)),
    'multi_3': _scene(_building(0, 0, 30, 24), _building(30 * 12 + 600, 0, 24, 24),
                      _building(0, 24 * 12 + 480, 10, 12)),
}
EXPECT_BLD = {'shed_8x10': 1, 'noroof_24x20': 1, 'ref_like_40x30': 1, 'two_story_40x30': 1,
              'big_80x60': 1, 'multi_3': 3}


@pytest.mark.parametrize('name', sorted(SITES))
def test_site_metrics(name):
    s = fv.site_metrics(SITES[name])
    assert s['buildings'] == EXPECT_BLD[name]
    assert s['roof'] == (name != 'noroof_24x20')
    assert s['radius'] < 2000.0                       # the far lot trees are not part of the site
    assert s['gy'] == GY


@pytest.mark.parametrize('name', sorted(SITES))
def test_lawn_covers_every_building_with_margin(name):
    sc = SITES[name]
    s = fv.site_metrics(sc)
    lawn = fv._lawn(sc, {'cx': 0.0, 'cz': 0.0, 'y': GY, 'size': 40000.0, 'key': 'grass'}, None)
    P = np.asarray(lawn.ground_poly)
    x0, x1, y0, y1 = P[:, 0].min(), P[:, 0].max(), P[:, 1].min(), P[:, 1].max()
    for m in sc.meshes:
        if m.material.partition(':')[0] in fv.SITE_SKIP_KINDS:
            continue
        # plan (x, quick_frame.plan_y(z)): every structure box at least 30 ft inside the lawn edge
        import quick_frame
        py0, py1 = sorted((quick_frame.plan_y(m.bmin[2]), quick_frame.plan_y(m.bmax[2])))
        assert x0 + 360 <= m.bmin[0] and m.bmax[0] <= x1 - 360 + 1e-6, name
        assert y0 + 360 <= py0 and py1 <= y1 - 360 + 1e-6, name
    area_ft2 = (x1 - x0) * (y1 - y0) / 144.0
    assert area_ft2 <= (2 * (s['hx'] + 720) / 12.0) * (2 * (s['hz'] + 720) / 12.0) + 1.0
    p = lawn.params
    assert 10.0 <= p['dirt_margin_in'] <= 24.0 and 24.0 <= p['edge_band_in'] <= 60.0
    C = np.asarray(p['card_poly'])
    assert C[:, 0].min() <= x0 and C[:, 0].max() >= x1


def test_bands_and_radii_scale_monotonic_and_reference_unchanged():
    order = ['shed_8x10', 'ref_like_40x30', 'two_story_40x30']
    hs = [fv.site_metrics(SITES[n])['height'] for n in order]
    assert hs == sorted(hs)
    dirt = [fv.lawn_dirt_in(fv.site_metrics(SITES[n])) for n in order]
    rad = [ssao.site_radii(fv.site_metrics(SITES[n])) for n in order]
    assert dirt == sorted(dirt) and [r[2] for r in rad] == sorted(r[2] for r in rad)
    ref = {'height': fv.SITE_REF_HEIGHT_IN}
    assert fv.lawn_dirt_in(ref) == fv.LAWN_DIRT_IN
    assert ssao.site_radii(ref) == (ssao.GTAO_RADIUS_IN, ssao.RADIUS_IN, ssao.SSGI_RADIUS_IN)
    assert ssao.site_radii(None) == ssao.site_radii(ref)
    for n in SITES:
        g, a, b = ssao.site_radii(fv.site_metrics(SITES[n]))
        assert 0.8 * ssao.GTAO_RADIUS_IN - 1e-6 <= g <= 1.25 * ssao.GTAO_RADIUS_IN + 1e-6
        assert 128.0 <= b <= 288.0


@pytest.mark.parametrize('name', sorted(SITES))
@pytest.mark.parametrize('tier', ['medium', 'high', 'ultra'])
def test_shadow_far_covers_site_and_is_orbit_stable(name, tier):
    s = fv.site_metrics(SITES[name])
    tf = TIERS[tier].shadow_far
    for dist_ft in (20, 60, 150, 300):
        fars = set()
        for az in np.linspace(0.0, 2 * math.pi, 24, endpoint=False):
            cam = (s['cx'] + math.sin(az) * dist_ft * 12, 400.0, s['cz'] + math.cos(az) * dist_ft * 12)
            far = shadow_csm.site_shadow_far(tf, cam, s)
            fars.add(far)
            assert far >= tf
            reach = dist_ft * 12 + s['radius']
            assert far >= min(reach, tf * shadow_csm.SHADOW_FAR_MAX_X) - 1e-6
        assert len(fars) == 1                          # orbiting never changes the splits


@pytest.mark.parametrize('name', sorted(SITES))
def test_overhead_map_covers_every_building(name):
    sc = SITES[name]
    items = [types.SimpleNamespace(bmin=m.bmin, bmax=m.bmax, cast_shadow=True, ground_fade=(0, 0, 0, 0))
             for m in sc.meshes if m.material.partition(':')[0] not in ('foliage', 'bark')]
    cx, cz, half, top, depth, gy = shadow_csm.overhead_region(items)
    for it in items:
        assert cx - half <= it.bmin[0] and it.bmax[0] <= cx + half
        assert cz - half <= it.bmin[2] and it.bmax[2] <= cz + half
        assert it.bmax[1] <= top and top - depth <= it.bmin[1]


def test_overhead_region_ignores_far_lot_trees():
    sc = SITES['shed_8x10']
    items = [types.SimpleNamespace(bmin=m.bmin, bmax=m.bmax, cast_shadow=True, ground_fade=(0, 0, 0, 0),
                                   spec={'key': m.material}) for m in sc.meshes]
    cx, cz, half, *_ = shadow_csm.overhead_region(items)
    assert half < 300.0 and abs(cx - 48) < 1 and abs(cz - 60) < 1


def _verts_box(lo, hi):
    c = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])], 'f4')
    return np.c_[c, np.zeros((8, 11), 'f4')]


def test_buildings_split_even_when_one_mesh_spans_them():
    # scene3d merges per material: one gable / gutter mesh can hold every building's faces
    a, b = ((0, GY, 0), (360, 120, 288)), ((960, GY, 0), (1248, 120, 288))
    q = [(0, 1, 3), (0, 3, 2), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4), (2, 3, 7), (2, 7, 6),
         (0, 2, 6), (0, 6, 4), (1, 3, 7), (1, 7, 5)]
    idx = np.r_[np.asarray(q), np.asarray(q) + 8].ravel()
    merged = types.SimpleNamespace(material='siding:lap4:#ece8de', bmin=(0, GY, 0), bmax=(1248, 120, 288),
                                   pick_only=False, verts=np.r_[_verts_box(*a), _verts_box(*b)], index=idx)
    sc = types.SimpleNamespace(meshes=[merged], ground={'z': GY}, radius=600.0)
    s = fv.site_metrics(sc)
    assert s['buildings'] == 2 and abs(s['footprint_ft2'] - (30 * 24 + 24 * 24)) < 1.0


@pytest.mark.parametrize('name', sorted(SITES))
def test_fog_fade_starts_past_the_lawn(name):
    """Task 8.4: the ground fog fade (pbr.frag 0.45 .. 0.95 x radius) clears the whole lawn + 60 ft
    with the ground quad CQ builds (size max(4000, 40 x scene radius)), and never reaches the quad edge."""
    s = fv.site_metrics(SITES[name])
    for radius in (s['radius'], 0.5 * s['radius'], 100.0):        # scene.radius as the app reports it
        hs = max(4000.0, 40.0 * radius) / 2.0
        cx, cz = s['cx'], s['cz']
        fade = fv.ground_fade_radius(hs, cx, cz, s)
        lx, lz, hx, hz = fv.lawn_rect(s)
        reach = math.hypot(abs(lx - cx) + hx, abs(lz - cz) + hz)
        assert 0.95 * fade <= hs + 1e-6
        if reach + 720.0 <= 0.45 * hs / 0.95:
            assert 0.45 * fade >= reach + 720.0 - 1e-6
    assert fv.ground_fade_radius(5000.0, 0.0, 0.0, None) == 5000.0


def test_lawn_has_no_fixed_70ft_cap():
    for name in ('big_80x60', 'multi_3'):
        s = fv.site_metrics(SITES[name])
        lx, lz, hx, hz = fv.lawn_rect(s)
        assert hx > 70 * 12 or hz > 70 * 12 or (hx >= s['hx'] + 360 and hz >= s['hz'] + 360)
    huge = _scene(_building(0, 0, 200, 150))
    s = fv.site_metrics(huge)
    lx, lz, hx, hz = fv.lawn_rect(s)
    assert hx >= 100 * 12 + 360 and hz >= 75 * 12 + 360
