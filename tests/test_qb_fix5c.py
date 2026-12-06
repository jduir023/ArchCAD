"""QB Batch 5b + Batch 7 (assessment 2026-12-06): A23 palms by region, the A28 sparkle
metric, and the B5 rows that had no test yet (A02 / A13 / A18 Save Image, W-001 menus,
A06 / A26 dusk lawn + cascade seam).  Each rule runs over several sites / plans."""
import math
from types import SimpleNamespace as NS

import numpy as np
import pytest

import viewer3d as v3


def _app():
    from tests._offscreen import app
    return app()


# -- A23 palms by region ---------------------------------------------------------------

@pytest.mark.parametrize('hints,want', [
    (None, None), ({}, None), ({'ground_snow_psf': None, 'frost_depth_in': ''}, None),
    ({'ground_snow_psf': 0, 'frost_depth_in': 6}, 'subtropical'),
    ({'ground_snow_psf': 5, 'frost_depth_in': 12}, 'subtropical'),
    ({'ground_snow_psf': 30, 'frost_depth_in': 24}, 'temperate'),     # the KY defaults
    ({'ground_snow_psf': 0, 'frost_depth_in': 18}, 'temperate'),
    ({'ground_snow_psf': 10}, 'temperate'),
    ({'ground_snow_psf': 40, 'frost_depth_in': 24}, 'cold'),
    ({'frost_depth_in': 42}, 'cold'),
    ({'ground_snow_psf': 30, 'region': 'subtropical'}, 'subtropical'),  # Batch 1 hook wins
    ({'region': 'COLD'}, 'cold'), ({'region': 'mars', 'ground_snow_psf': 0}, 'subtropical'),
])
def test_a23_region_from_the_plans_climate_hints(hints, want):
    from denngl_passes.veg_lib.region import region_from_hints
    assert region_from_hints(hints) == want


def _site(dx, region=None, hints=None):
    from tests.test_qb_rend_veg import _scene as veg_scene
    from denngl_passes.veg_lib.common import site_from_scene
    sc = veg_scene(dx=dx)
    if hints is not None:
        sc.site_hints = hints
    s = site_from_scene(sc)
    if region is not None:
        s.region = region
    return s


SITES = [0.0, 48.0, -96.0]


@pytest.mark.parametrize('tier', ['high', 'ultra'])
@pytest.mark.parametrize('dx', SITES)
def test_a23_no_hints_keeps_the_default_yard(dx, tier):
    from denngl_passes.veg_lib.common import veg_tier
    from denngl_passes.veg_lib.scatter import place
    vt = veg_tier(tier)
    a = place(_site(dx), vt)
    b = place(_site(dx, region='subtropical'), vt)
    assert _site(dx).region is None and len(a) and np.array_equal(a, b)


@pytest.mark.parametrize('region', ['temperate', 'cold'])
@pytest.mark.parametrize('tier', ['high', 'ultra'])
@pytest.mark.parametrize('dx', SITES)
def test_a23_no_palms_outside_the_subtropics(dx, tier, region):
    from denngl_passes.veg_lib.common import veg_tier
    from denngl_passes.veg_lib import scatter as S
    from denngl_passes.veg_lib import meshes as M
    vt = veg_tier(tier)
    base = S.place(_site(dx), vt)
    got = S.place(_site(dx, region=region), vt)
    assert got.shape == base.shape
    np.testing.assert_array_equal(got[:, :5], base[:, :5])        # same spots, yaw, scale
    sp = got[:, S.SPECIES_COL].astype(int)
    banned = {M.SABAL, M.PALM, M.LIVE_OAK, M.HIBISCUS, M.COONTIE, M.FIREBUSH}
    if region == 'cold':
        banned.add(M.HAWTHORN)
    assert not (set(sp.tolist()) & banned), sorted(set(sp.tolist()))
    assert (np.isin(base[:, S.SPECIES_COL].astype(int), [M.SABAL, M.PALM])).any()   # there were palms
    cls = got[:, 8] % S.TREELINE_SPECIES_FLAG
    for c, s in zip(cls.astype(int), sp):
        assert c == M.CLASS_OF[int(s)]
    tl = got[:, 8] >= S.TREELINE_SPECIES_FLAG
    np.testing.assert_array_equal(tl, base[:, 8] >= S.TREELINE_SPECIES_FLAG)


@pytest.mark.parametrize('region', ['temperate', 'cold'])
def test_a23_regional_swap_keeps_the_tint_inside_the_new_species_range(region):
    from denngl_passes.veg_lib import scatter as S
    from denngl_passes.veg_lib import meshes as M
    from denngl_passes.veg_lib.region import swap_species
    rng = np.random.default_rng(3)
    rows = []
    for sp in (M.SABAL, M.PALM, M.LIVE_OAK, M.HIBISCUS, M.COONTIE, M.FIREBUSH, M.HAWTHORN, M.CREPE, M.TREE):
        for tl in (False, True):
            r = S._row(rng, 1.0, 2.0, 0.0, M.CLASS_OF[sp], (0.9, 1.0), sp)
            if tl:
                r[8] += S.TREELINE_SPECIES_FLAG
            rows.append(r)
    before = [list(r) for r in rows]
    S.regional(rows, region)
    for r, b in zip(rows, before):
        tl = b[8] >= S.TREELINE_SPECIES_FLAG
        want = swap_species(int(b[10]), region, treeline=tl)
        assert int(r[10]) == want and r[:5] == b[:5] and r[9] == b[9]
        lo, hi = S._TINTS[want]
        for c in range(3):
            a, z = sorted((float(lo[c]), float(hi[c])))
            assert a - 1e-4 <= r[5 + c] <= z + 1e-4
    assert S.regional([list(b) for b in before], 'subtropical') == before


@pytest.mark.parametrize('dx', SITES)
def test_a23_site_region_reads_the_scene_hints(dx):
    assert _site(dx, hints={'ground_snow_psf': 30, 'frost_depth_in': 24}).region == 'temperate'
    assert _site(dx, hints={'ground_snow_psf': 0, 'frost_depth_in': 6}).region == 'subtropical'
    assert _site(dx, hints={}).region is None


def test_a23_scene_hints_are_runtime_only():
    import dataclasses
    import scene3d
    f = {x.name: x for x in dataclasses.fields(scene3d.Scene)}
    assert 'site_hints' in f and f['site_hints'].default_factory() == {}


def test_a23_denngl_view_takes_hints_and_copies_them_onto_its_scene():
    import inspect
    import viewer3d_denngl as vd
    stub = NS(_scene=None, _sync_pending=False, _geo_key='k')
    vd.DennGLWidget.set_site_hints(stub, {'ground_snow_psf': 30})
    assert stub._site_hints == {'ground_snow_psf': 30} and stub._geo_key == 'k'
    assert 'self._scene.site_hints = dict(' in inspect.getsource(vd.DennGLWidget._sync)


def test_a23_main_window_hints_are_read_only_and_ky_is_not_palm_country():
    _app()
    from mainwindow import MainWindow
    from denngl_passes.veg_lib.region import region_from_hints
    w = MainWindow()
    try:
        before = (w._est_ground_snow_value(), w._est_ky_frost.currentText())
        h = w._veg_site_hints()
        assert h == {'ground_snow_psf': float(before[0]), 'frost_depth_in': float(before[1].split('"')[0])}
        assert (w._est_ground_snow_value(), w._est_ky_frost.currentText()) == before
        assert region_from_hints(h) in ('temperate', 'cold')     # every KY frost choice is >= 18 in
        for i in range(w._est_ky_frost.count()):
            assert float(w._est_ky_frost.itemText(i).split('"')[0]) >= 18
    finally:
        w.close()
        w.deleteLater()


# -- A28 grass sparkle: a metric over many blades and frames, not a still ----------------

def _d_ggx(noh, a):                              # shaders/brdf.glsl D_GGX
    a2 = a * a
    d = (noh * a2 - noh) * noh + 1.0
    return a2 / (math.pi * d * d + 1e-7)


def _grass_lum(rough, f0, cap, frames=24, blades=4000, sun_el=0.35, seed=7):
    """Luminance of a blade field over `frames` frames of wind sway (normals rock +-8 deg),
    shaded like grass.frag (wrapped diffuse + GGX spec)."""
    rng = np.random.default_rng(seed)
    L = np.array([math.cos(sun_el), 0.0, math.sin(sun_el)])
    V = np.array([-0.8, 0.0, 0.6]) / 1.0
    V /= np.linalg.norm(V)
    H = (L + V) / np.linalg.norm(L + V)
    az = rng.uniform(0, 2 * math.pi, blades)
    tilt = rng.uniform(0.2, 1.3, blades)
    phase = rng.uniform(0, 2 * math.pi, blades)
    albedo = 0.18 * rng.uniform(0.8, 1.2, blades)
    out = np.zeros((frames, blades))
    for k in range(frames):
        t = tilt + math.radians(8.0) * np.sin(phase + k * 0.7)
        N = np.stack([np.sin(t) * np.cos(az), np.sin(t) * np.sin(az), np.cos(t)], 1)
        nol = np.clip(N @ L, 0, 1)
        wrap = np.clip((N @ L + 0.4) / 1.4, 0, 1)
        spec = _d_ggx(np.clip(N @ H, 0, 1), rough) * f0 * nol
        if cap is not None:
            spec = np.minimum(spec, cap)
        out[k] = albedo / math.pi * wrap + spec
    return out


def _shader_consts():
    import re
    from pathlib import Path
    src = (Path(v3.__file__).resolve().parent / 'shaders' / 'grass.frag.glsl').read_text(encoding='utf-8')
    return {k: float(v) for k, v in re.findall(r'#define (GRASS_SPEC_\w+) ([0-9.]+)', src)}


@pytest.mark.parametrize('sun_el', [0.15, 0.35, 0.7])
def test_a28_sparkle_metric_over_frames(sun_el):
    """Sparkle as a number over 4000 blades x 24 frames of wind sway, not a still: the
    brightest blade against the lawn's median and the frame-to-frame flicker of the top 1%.
    Before A28 (rough 0.25, no cap) the peak was 3.8-5.4x the median; now <= 0.7x that, and
    the flicker is at most half."""
    d = _shader_consts()
    old = _grass_lum(0.25, 0.04, None, sun_el=sun_el)
    new = _grass_lum(d['GRASS_SPEC_ROUGH'], 0.04, d['GRASS_SPEC_MAX'], sun_el=sun_el)

    def metrics(x):
        med = float(np.median(x))
        flick = np.abs(np.diff(x, axis=0))
        top = flick > np.quantile(flick, 0.99)
        return float(flick[top].mean()) / med, float(x.max()) / med

    fo, po = metrics(old)
    fn, pn = metrics(new)
    assert pn <= 0.7 * po and pn <= 3.5, (pn, po)       # no blade tip far above the lawn
    assert fn <= 0.5 * fo, (fn, fo)                     # temporal flicker (sparkle) cut


# -- A02 / A13 / A18 Save Image = what is on screen -------------------------------------

def _img(w, h):
    from PySide6.QtGui import QImage, QColor
    im = QImage(w, h, QImage.Format.Format_ARGB32)
    im.fill(QColor(30, 90, 160))
    return im


def test_a02_a13_classic_save_image_is_the_view_size(tmp_path):
    _app()
    from PySide6.QtGui import QImage
    tiny = [{'m': 'ground', 'v': [(0, 0, -6), (240, 0, -6), (240, 240, -6)], 'lift': 0, 'rgb': (90, 140, 70)}]
    w = v3.Viewer3DWidget()
    try:
        w.set_model(tiny)
        w.resize(320, 200)
        p = tmp_path / 'c.png'
        assert w.save_png(str(p), supersample=2)
        im = QImage(str(p))
        assert (im.width(), im.height()) == w._view_px()
    finally:
        w.deleteLater()


@pytest.mark.parametrize('ss', [1, 2, 3])
def test_a18_denngl_save_image_is_downsampled_to_the_view(tmp_path, ss):
    _app()
    from PySide6.QtGui import QImage
    import viewer3d_denngl as vd
    calls = []

    def render_image(w, h):
        calls.append((w, h))
        return _img(w, h)
    stub = NS(_view_px=lambda: (300, 180), render_image=render_image)
    p = tmp_path / ('d%d.png' % ss)
    assert vd.DennGLWidget.save_png(stub, str(p), supersample=ss)
    assert calls == [(300 * ss, 180 * ss)]
    im = QImage(str(p))
    assert (im.width(), im.height()) == (300, 180)


def test_a02_quick_save_image_is_its_own_framebuffer():
    _app()
    import viewer3d_quick as vq
    stub = NS(_quick=NS(grabFramebuffer=lambda: _img(64, 40)), _failed=False)
    im = vq.QuickViewer3DWidget._screen_image(stub)
    from PySide6.QtGui import QImage
    assert im.format() == QImage.Format.Format_RGB32 and (im.width(), im.height()) == (64, 40)


# -- W-001 menus open on the monitor of the click ---------------------------------------

@pytest.mark.parametrize('which', ['canvas', 'layers'])
def test_w001_context_menu_opens_at_the_click_on_its_screen(monkeypatch, which):
    _app()
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QCursor
    from PySide6.QtWidgets import QMenu
    from mainwindow import MainWindow
    import mainwindow as mw
    seen = []

    class Menu(QMenu):                       # a Python override (the C++ exec would block)
        def exec(self, *a):
            seen.append((a[0] if a else None, self.screen()))
            return None
    monkeypatch.setattr(mw, 'QMenu', Menu)
    monkeypatch.setattr(QCursor, 'pos', staticmethod(lambda *a: QPoint(-99999, -99999)))
    w = MainWindow()
    try:
        host = w._canvas if which == 'canvas' else w._layer_tbl
        pos = QPoint(7, 5)
        (w._show_canvas_context_menu if which == 'canvas' else w._show_layers_context_menu)(pos)
        assert len(seen) == 1
        gpos, scr = seen[0]
        # cq-fix-integ (10:56 conflict rule): the menu maps the signal's pos from
        # the viewport (customContextMenuRequested is in viewport coordinates).
        assert gpos == host.viewport().mapToGlobal(pos)      # at the click, not QCursor.pos()
        assert scr is not None and scr == (host.screen() or w.windowHandle().screen())
    finally:
        w.close()
        w.deleteLater()


# -- A06 dusk: the house shadow is never brighter than the sunlit lawn ---------------------

def _src(rel):
    from pathlib import Path
    return (Path(v3.__file__).resolve().parent / rel).read_text(encoding='utf-8')


@pytest.mark.parametrize('f', ['shaders/pbr.frag.glsl', 'shaders/grass.frag.glsl', 'shaders/grass_card.frag.glsl'])
def test_a06_shadow_fill_is_capped_by_the_sun_it_replaces(f):
    import re
    s = _src(f)
    cap = float(re.search(r'#define GROUND_FILL_SHADE_CAP ([0-9.]+)', s).group(1))
    assert 0.0 < cap < 1.0
    assert 'vec3 col = sun_direct * sh;' in s
    assert 'max(sun_direct, vec3(0.0)) * GROUND_FILL_SHADE_CAP * (1.0 - unit_safe(sh, 1.0))' in s
    assert s.index('vec3 sun_direct') < s.index('GROUND_FILL_SHADE_CAP *')


def _lawn(direct, fill, sh, shade=2.0, cap=0.8, capped=True):
    extra = fill * (shade - 1.0) * (1.0 - sh)
    if capped:
        extra = np.minimum(extra, direct * cap * (1.0 - sh))
    return direct * sh + fill + extra


@pytest.mark.parametrize('sun_el_deg', [2.0, 6.0, 12.0, 25.0, 60.0])
def test_a06_model_shadow_never_brighter_than_lit(sun_el_deg):
    fill = np.linspace(0.0, 0.6, 31)[:, None]
    direct = (np.sin(np.radians(sun_el_deg)) * np.linspace(0.05, 1.5, 31))[None, :]
    lit = _lawn(direct, fill, 1.0)
    for sh in (0.0, 0.25, 0.5, 0.75):
        assert (_lawn(direct, fill, sh) <= lit + 1e-12).all()
    # before A06 the r9 boost made the shadow brighter than the lit lawn at a low sun
    if sun_el_deg <= 6.0:
        assert (_lawn(direct, fill, 0.0, capped=False) > lit).any()
    # where the sun is strong the r9 boost (shadow not near-black) is untouched
    strong = direct >= fill * 1.0 / 0.8
    np.testing.assert_allclose(_lawn(direct, fill, 0.0)[np.broadcast_to(strong, (31, 31))],
                               _lawn(direct, fill, 0.0, capped=False)[np.broadcast_to(strong, (31, 31))])
