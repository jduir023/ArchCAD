"""CQ-14 Phase 0: renderer contract (render_api.py) and scene3d move."""
import dataclasses

import render_api as ra
import scene3d
import tests._offscreen  # noqa: F401  QApplication + qt_compat


def test_scene3d_is_reexported_by_quick():
    import viewer3d_quick as vq
    for name in ('build_scene', 'cpu_pick', 'camera_params', 'MaterialResolver',
                 'MaterialSpec', 'MeshSpec', 'Scene', 'texture_maps', 'sky_rgba',
                 'STRIDE_F', 'visible_faces', 'warmup_faces', 'sun_params'):
        assert getattr(vq, name) is getattr(scene3d, name), name
    assert scene3d.STRIDE_F == 14


def test_scene3d_has_no_quick_or_gpu_imports():
    import ast
    import sys
    tree = ast.parse(open(scene3d.__file__, encoding='utf-8').read())
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods.update(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module:
            mods.add(n.module)
    for m in mods:
        assert not any(bad in m for bad in ('QtQuick', 'QtOpenGL', 'moderngl', 'viewer3d_quick')), m
    assert 'PyQt6' not in {k for k, v in sys.modules.items() if v is not None}


def test_contract_fields_only_grow():
    f = {x.name for x in dataclasses.fields(scene3d.MeshSpec)}
    assert {'uid', 'part', 'material', 'verts', 'index', 'bmin', 'bmax', 'faces',
            'names', 'pick_only'} <= f
    f = {x.name for x in dataclasses.fields(scene3d.Scene)}
    assert {'meshes', 'materials', 'center', 'radius', 'faces_in', 'faces_drawn',
            'ground', 'scatter'} <= f
    m = scene3d.MaterialSpec('k')
    assert m.ao_map is None and m.pbr_set is None and m.grass is False
    assert 'ao_map' not in m.to_map()          # Quick sees exactly what it saw before
    assert scene3d.Scene([], {}, (0, 0, 0), 1.0).scatter == []
    assert scene3d.ScatterSpec().kind == 'grass'


def test_quick_widget_meets_gpu_contract():
    from viewer3d_quick import QuickViewer3DWidget
    assert ra.missing_members(QuickViewer3DWidget, 'quick') == []
    # New members are DennGL-only for now; Quick is exempt until removed.
    assert set(ra.NEW_MEMBERS) <= set(ra.DENNGL_MEMBERS)
    assert not set(ra.NEW_MEMBERS) & set(ra.GPU_MEMBERS)


def test_classic_widget_meets_classic_contract():
    from viewer3d import Viewer3DWidget
    assert ra.missing_members(Viewer3DWidget, 'classic') == []


def test_cpu_pick_and_frame_live_in_scene3d():
    import viewer3d_quick as vq
    assert vq.cpu_pick is scene3d.cpu_pick and vq.camera_params is scene3d.camera_params
    assert scene3d.cpu_pick.__module__ == 'scene3d'
    # Quick (QML Y-up) frame: model (x, y, z) -> (x, z, -y).
    assert scene3d.to_quick((1.0, 2.0, 3.0)) == (1.0, 3.0, -2.0)


def test_plan_point_prefers_ray_at_and_matches_camera_params():
    import edit3d

    class _V:
        # Same keys as the official pick _CAM (no 'explode': camera_params
        # never reads it; the view's own _cam may carry it).
        _cam = {'az': 0.85, 'el': 0.58, 'center': (0.0, 0.0, 0.0), 'scale': 1.0,
                'dist': 1000.0, 'panx': 0.0, 'pany': 0.0,
                'proj': 'persp', 'fov': 1.0}

        def width(self):
            return 800

        def height(self):
            return 600

    v = _V()
    base = edit3d.plan_point_on_z(v, 410.0, 330.0, 0.0)
    assert base is not None
    # 'explode' in a view _cam must not move the camera.
    assert (scene3d.camera_params(dict(v._cam, explode=0.0), 800, 600)
            == scene3d.camera_params(v._cam, 800, 600))
    cp = scene3d.camera_params(v._cam, 800, 600)
    import numpy as np
    eye = np.asarray(cp['eye'], float)

    class _R(_V):
        def ray_at(self, x, y):
            # Same ray, rebuilt from the plain path's hit point (Quick frame).
            hx, hy = base
            hit = np.asarray(scene3d.to_quick((hx, hy, 0.0)), float)
            return eye, hit - eye

    got = edit3d.plan_point_on_z(_R(), 410.0, 330.0, 0.0)
    assert got is not None and abs(got[0] - base[0]) < 1e-6 and abs(got[1] - base[1]) < 1e-6


def test_frame_and_tiers():
    fr = ra.Frame(800, 600, 1.0)
    assert fr.tier in ra.QUALITY_TIERS and fr.visible == [] and fr.targets == {}
    assert ra.RENDERER_KINDS == ('denngl', 'quick', 'classic')
