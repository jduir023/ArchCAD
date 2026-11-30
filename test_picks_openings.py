"""Offscreen pick tests: opening proxies and camera_params vs QML Y-up."""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
if not os.environ.get('DENNCAD_SHADER_CACHE_DIR', '').strip():
    os.environ['DENNCAD_SHADER_CACHE_DIR'] = str(
        Path(__file__).resolve().parent / '_iso_work' / 'picks-iso')
from d3d_shader_cache import isolate_qt_caches
isolate_qt_caches()

import viewer3d_quick as vq

OFFICIAL_W, OFFICIAL_H = 1242, 740


def test_camera_params_up_matches_qml_lookat():
    cam = {'az': 0.85, 'el': 0.36, 'dist': 800, 'center': (0.0, 0.0, 48.0),
           'scale': 1.0, 'panx': 0.0, 'pany': 0.0, 'fov': 1.0, 'proj': 'persp'}
    p = vq.camera_params(cam, OFFICIAL_W, OFFICIAL_H)
    assert p['up'][0] == 0.0 and p['up'][2] == 0.0
    assert abs(p['up'][1] - 1.0) < 1e-9


def test_build_scene_adds_pick_only_opening_proxies():
    faces = [
        {'v': [(0, 0, 0), (120, 0, 0), (120, 0, 96), (0, 0, 96)],
         'm': 'wall_ext', 'uid': 1, 'part': 'wall', 'side': 'ext'},
        # Recessed opening unit: a thin leaf behind the wall plane (y=2).
        {'v': [(40, 2, 12), (80, 2, 12), (80, 2, 84), (40, 2, 84)],
         'm': 'door', 'uid': 7, 'part': 'opening'},
    ]
    sc = vq.build_scene(faces)
    openings = [m for m in sc.meshes if m.part == 'opening' and m.uid == 7]
    assert openings
    assert any(getattr(m, 'pick_only', False) for m in openings)
