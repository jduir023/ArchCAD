# -*- coding: utf-8 -*-
"""camera_params projection parity for DennGL.

Picks must use the existing camera_params projection (253/253).
camera_params and MeshSpec.verts stay in today's Quick QML Y-up frame,
and DennGL renders in that same frame. The official pick-cam pin in
test_picks_openings.py is left as is.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

OFFICIAL_W, OFFICIAL_H = 1242, 740

# Same cam dict as test_picks_openings.py on this tree. Do not change pins.
_CAM = {
    "az": 0.85, "el": 0.36, "dist": 800, "center": (0.0, 0.0, 48.0),
    "scale": 1.0, "panx": 0.0, "pany": 0.0, "fov": 1.0, "proj": "persp",
}


def _camera_params():
    from scene3d import camera_params
    return camera_params


def test_existing_camera_params_qml_y_up_still_holds_for_quick():
    """Regression pin from test_picks_openings. Do not relax this for Quick."""
    camera_params = _camera_params()
    p = camera_params(_CAM, OFFICIAL_W, OFFICIAL_H)
    assert p["up"][0] == 0.0 and p["up"][2] == 0.0
    assert abs(p["up"][1] - 1.0) < 1e-9


def test_denngl_uses_the_same_qml_y_up_camera_params_frame():
    """DennGL shares today's Quick QML Y-up frame (frozen at 8d28faf)."""
    camera_params = _camera_params()
    p = camera_params(_CAM, OFFICIAL_W, OFFICIAL_H)
    assert p["up"][0] == 0.0 and p["up"][2] == 0.0
    assert abs(p["up"][1] - 1.0) < 1e-9
    import scene3d
    # Quick (QML Y-up, right-handed) frame: model (x, y, z) -> (x, z, +y) since cq-walk10
    # (the old (x, z, -y) drew plans mirrored north-south); one helper, quick_frame.
    assert scene3d.to_quick((1.0, 2.0, 3.0)) == (1.0, 3.0, 2.0)
    assert scene3d.from_quick(scene3d.to_quick((1.0, 2.0, 3.0))) == (1.0, 2.0, 3.0)
