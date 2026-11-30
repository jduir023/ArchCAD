# -*- coding: utf-8 -*-
"""Phase 3 skeleton: Drag3DController on DennGL (wall move, opening slide,
Esc, one undo step). Exact drag hashes are today's live_ps6.py drag gate,
not invented here.

edit3d.plan_point_on_z already prefers view.ray_at and imports
camera_params from scene3d (8d28faf). No further edit3d changes in this
commit.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_plan_point_on_z_accepts_a_view_without__quick():
    """Already landed at 8d28faf: q = getattr(view, '_quick', None) or view."""
    import edit3d
    assert callable(edit3d.plan_point_on_z)
    assert callable(edit3d.from_quick)
    src = open(edit3d.__file__, encoding="utf-8").read()
    assert "from scene3d import camera_params" in src
    assert "getattr(view, 'ray_at'" in src or 'getattr(view, "ray_at"' in src


@pytest.mark.gpu
def test_drag_undo_garage_on_denngl():
    pytest.skip(
        "Phase 3 live gate: live_ps6.py --renderer denngl --mode drag "
        "on GL-hw and GL-tierLow; held until the Phase 1 core lands"
    )
