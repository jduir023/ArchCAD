"""CQ-14 Phase 1: DennGL core without a GPU (offscreen-safe).

GPU gates (picks 253, fps, tiers, forced fail on a real context) run in the
live harness; here: contract, camera/ray agreement, scene batching, tiers,
renderer choice and the forced-failure fallback to Classic.
"""
from __future__ import annotations

import math
import os
import types

import numpy as np
import pytest


def test_denngl_view_meets_contract():
    import render_api
    from viewer3d_denngl import DennGLWidget
    assert render_api.missing_members(DennGLWidget, 'denngl') == []


def test_projection_matches_cpu_ray():
    """A point on ray_at(x, y) projects back to (x, y) through the GL matrices."""
    from viewer3d_denngl import DennGLWidget, camera_matrices
    w, h = 1242, 740
    for cam in ({'az': 0.85, 'el': 0.36, 'center': np.array([120.0, 80.0, 50.0]),
                 'scale': 0.9, 'dist': 2200.0, 'panx': 30.0, 'pany': -12.0,
                 'proj': 'persp', 'fov': 1.0},
                {'az': 2.1, 'el': 0.9, 'center': np.zeros(3), 'scale': 0.35,
                 'dist': 900.0, 'panx': 0.0, 'pany': 0.0, 'proj': 'ortho', 'fov': 1.0}):
        fake = types.SimpleNamespace(_cam=cam, _wh=lambda: (w, h))
        view, proj, _cp = camera_matrices(cam, w, h)
        vp = proj @ view
        for x, y in ((40, 30), (621, 370), (1200, 700), (300, 650)):
            o, d = DennGLWidget.ray_at(fake, x, y)
            p = np.asarray(o) + np.asarray(d) * 500.0
            c = vp @ np.append(p, 1.0)
            ndc = c[:3] / c[3]
            sx = (ndc[0] + 1) / 2 * w
            sy = (1 - ndc[1]) / 2 * h
            assert abs(sx - x) < 0.05 and abs(sy - y) < 0.05, (cam['proj'], x, y, sx, sy)


def test_ray_agrees_with_cpu_pick_camera():
    from scene3d import camera_params
    from viewer3d_denngl import DennGLWidget
    cam = {'az': 0.85, 'el': 0.36, 'center': np.array([0.0, 0.0, 60.0]), 'scale': 0.7,
           'dist': 1500.0, 'panx': 0.0, 'pany': 0.0, 'proj': 'persp', 'fov': 1.0}
    fake = types.SimpleNamespace(_cam=cam, _wh=lambda: (800, 600))
    o, d = DennGLWidget.ray_at(fake, 400, 300)
    cp = camera_params(cam, 800, 600)
    f = np.asarray(cp['target']) - np.asarray(cp['eye'])
    f /= np.linalg.norm(f)
    assert np.allclose(o, cp['eye'])
    assert np.allclose(d, f, atol=1e-9)


def _mesh(uid, mat, n_tri=2, part='wall', pick_only=False):
    from scene3d import MeshSpec, STRIDE_F
    v = np.zeros((n_tri * 3, STRIDE_F), np.float32)
    v[:, 0] = np.arange(n_tri * 3)
    return MeshSpec(uid=uid, part=part, material=mat, verts=v,
                    index=np.arange(n_tri * 3, dtype=np.uint32), bmin=(0, 0, 0), bmax=(1, 1, 1),
                    pick_only=pick_only)


def test_group_meshes_rebases_indices_and_skips_pick_only():
    from denngl_scene import group_meshes
    from scene3d import Scene
    sc = Scene(meshes=[_mesh(1, 'a'), _mesh(2, 'b', 1), _mesh(3, 'a', 3),
                       _mesh(4, 'a', 1, pick_only=True)],
               materials={}, center=(0, 0, 0), radius=10.0)
    g = group_meshes(sc)
    assert set(g) == {'a', 'b'}
    v, i = g['a']
    assert v.shape == (15, 14) and len(i) == 15
    assert int(i.max()) == 14 and int(i[6]) == 6
    assert v.dtype == np.float32 and i.dtype == np.uint32


def test_ground_quad_matches_quick_placement():
    from denngl_scene import ground_quad
    from scene3d import Scene, to_quick
    sc = Scene(meshes=[], materials={}, center=(100.0, 50.0, 0.0), radius=300.0,
               ground={'z': -2.0, 'key': 'ground', 'tile': 120.0})
    v, i, info = ground_quad(sc)
    c = to_quick(sc.center)
    assert info['size'] == 12000.0 and abs(info['y'] + 2.05) < 1e-9
    assert abs(float(v[:, 0].mean()) - c[0]) < 1e-3 and abs(float(v[:, 2].mean()) - c[2]) < 1e-3
    assert len(i) == 6
    assert ground_quad(Scene(meshes=[], materials={}, center=(0, 0, 0), radius=1.0)) is None


@pytest.mark.parametrize('ren,tier', [
    ('llvmpipe (LLVM 15.0.7, 256 bits)', 'low'),
    ('GDI Generic', 'low'),
    ('NVIDIA GeForce RTX 3060/PCIe/SSE2', 'high'),
    ('AMD Radeon RX 6600', 'high'),
    ('Intel(R) UHD Graphics 620', 'medium'),
    ('AMD Radeon(TM) Graphics', 'medium'),
])
def test_detect_tier(monkeypatch, ren, tier):
    import gpu
    monkeypatch.delenv('DENNCAD_TIER', raising=False)
    assert gpu.detect_tier({'vendor': '', 'renderer': ren, 'version': '4.6.0'}) == tier


def test_tier_forced_and_old_gl(monkeypatch):
    import gpu
    monkeypatch.setenv('DENNCAD_TIER', 'low')
    assert gpu.detect_tier({'renderer': 'NVIDIA GeForce RTX 4090', 'version': '4.6'}) == 'low'
    monkeypatch.setenv('DENNCAD_TIER', 'auto')
    assert gpu.detect_tier({'renderer': 'NVIDIA GeForce RTX 4090', 'version': '3.1'}) == 'low'
    assert set(gpu.TIER_SETTINGS) == set(gpu.QUALITY_TIERS)


def test_pass_shadows_follows_tiers_table():
    """pass_shadows comes from denngl_passes.tiers, not a hard-coded False.

    CP split pass CSM out of the forward-pass 'shadows' key (cp-rend-look
    0d4218a). Skip when that table is not in this tree.
    """
    import inspect

    import gpu
    tiers = pytest.importorskip(
        'denngl_passes.tiers',
        reason='denngl_passes.tiers is not in this tree; pass_shadows is defined there (cp-rend-look 0d4218a)',
    )
    if not hasattr(tiers, 'gpu_settings_table'):
        pytest.skip('denngl_passes.tiers has no gpu_settings_table()')
    table = tiers.gpu_settings_table()
    for name in gpu.QUALITY_TIERS:
        expected = table[name]
        got = gpu.TIER_SETTINGS[name]
        # Derive expected pass_shadows from the imported table; do not pin True/False.
        assert got['pass_shadows'] == expected['pass_shadows']
        assert gpu.settings(name)['pass_shadows'] == expected['pass_shadows']
        # Same predicate the table itself uses (Tier.shadow_cascades).
        assert expected['pass_shadows'] == (tiers.TIERS[name].shadow_cascades > 0)
        # Forward-pass 'shadows' also follows the table (not a hard-coded value).
        assert got['shadows'] == expected['shadows']
    # The renderer's pass config (GpuHandle.settings) is gpu.settings(view._tier).
    from viewer3d_denngl import GpuHandle
    # settings is a property; the getter is what the passes read.
    assert 'gpu.settings' in inspect.getsource(GpuHandle.settings.fget)
    # ShadowCSMPass uses the same predicate: no cascades means the pass is a no-op.
    from denngl_passes.shadow_csm import ShadowCSMPass
    src = inspect.getsource(ShadowCSMPass._run)
    assert 'shadow_cascades' in src


def test_effective_renderer(monkeypatch):
    import viewer3d as v3
    monkeypatch.delenv('DENNCAD_RENDERER', raising=False)
    assert v3.effective_renderer('quick') == 'quick'
    assert v3.effective_renderer('classic') == 'classic'
    assert v3.effective_renderer(None) == 'quick'
    monkeypatch.setenv('DENNCAD_RENDERER', 'denngl')
    assert v3.effective_renderer('quick') == 'denngl'
    assert v3.effective_renderer('classic') == 'denngl'
    monkeypatch.setenv('DENNCAD_RENDERER', 'Classic')
    assert v3.effective_renderer('quick') == 'classic'
    monkeypatch.setenv('DENNCAD_RENDERER', 'bogus')
    assert v3.effective_renderer('quick') == 'quick'


def test_default_choice_unchanged_without_env(monkeypatch):
    """No env: DennGL is never built (default stays as before Phase 5)."""
    import viewer3d_denngl
    monkeypatch.delenv('DENNCAD_RENDERER', raising=False)
    called = []
    monkeypatch.setattr(viewer3d_denngl, 'denngl_available', lambda: called.append(1) or (True, ''))
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    import viewer3d as v3
    dlg = v3.Viewer3DDialog([], None, renderer='classic')
    try:
        assert dlg.renderer_kind == 'classic' and not called
    finally:
        dlg.deleteLater()


def test_forced_failure_falls_back_to_classic(monkeypatch):
    import viewer3d_denngl
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv('DENNCAD_RENDERER', 'denngl')
    monkeypatch.setenv('DENNCAD_DENNGL_FAIL', '1')
    monkeypatch.setattr(viewer3d_denngl, 'denngl_available', lambda: (True, ''))
    import viewer3d as v3
    faces = [{'v': [(0, 0, 0), (120, 0, 0), (120, 0, 96), (0, 0, 96)], 'm': 'wall_ext'}]
    dlg = v3.Viewer3DDialog(faces, None, renderer='quick')
    try:
        assert dlg.renderer_kind == 'denngl'
        for _ in range(5):
            app.processEvents()
        assert dlg.renderer_kind == 'classic'
        assert type(dlg._view) is v3.Viewer3DWidget
        assert 'DennGL unavailable' in dlg.renderer_note and 'forced failure' in dlg.renderer_note
    finally:
        dlg.deleteLater()
        app.processEvents()


def test_offscreen_never_builds_denngl(monkeypatch):
    """Offscreen (no GL window) with DENNCAD_RENDERER=denngl lands on Quick/Classic with a note."""
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    monkeypatch.setenv('DENNCAD_RENDERER', 'denngl')
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    import viewer3d as v3
    dlg = v3.Viewer3DDialog([], None, renderer='quick', load_qml=False)
    try:
        assert dlg.renderer_kind in ('quick', 'classic')
        assert type(dlg._view).__name__ != 'DennGLWidget'
    finally:
        dlg.deleteLater()
