"""3d2: texture/sky caches, ground plane, roof pick ids (pure Python, no GPU)."""
import os
import sys

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

_app = QApplication.instance() or QApplication([])

import viewer3d_quick as vq  # noqa: E402


def test_textures_are_cached_per_session():
    a = vq.texture_rgba('stone:fieldstone', 'albedo')
    assert a is vq.texture_rgba('stone:fieldstone', 'albedo')
    assert ('stone:fieldstone', 'normal', vq._TEX_SIZE) in vq._TEX_CACHE


def test_sky_is_rgba16f_and_cached():
    look = vq.sun_params(None, None)
    b = vq.sky_rgba(look)
    assert len(b) == vq.SKY_W * vq.SKY_H * 8
    assert b is vq.sky_rgba(vq.sun_params(None, None))
    assert vq.sky_rgba(vq.sun_params(None, 'dusk')) is not b


def test_ground_face_becomes_one_large_plane():
    faces = [
        {'v': [(-200, -200, 0), (300, -200, 0), (300, 300, 0), (-200, 300, 0)], 'm': 'ground'},
        {'v': [(0, 0, 0), (100, 0, 0), (100, 0, 96), (0, 0, 96)], 'm': 'wall_ext'},
    ]
    sc = vq.build_scene(faces)
    assert sc.ground is not None and sc.ground['z'] == 0
    assert sc.ground['key'] in sc.materials
    assert not any(m.material == sc.ground['key'] for m in sc.meshes)
    # Building bounds ignore the ground: centre is the wall's, not the lot's.
    assert abs(sc.center[0] - 50) < 1e-6


def test_ground_fade_alpha_runs_from_opaque_to_clear():
    b = vq.ground_fade_rgba(64)
    assert b[(32 * 64 + 32) * 4 + 3] == 255 and b[3] == 0
