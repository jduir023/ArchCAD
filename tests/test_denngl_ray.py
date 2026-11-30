# -*- coding: utf-8 -*-
"""ray_at vs plan_point_on_z agreement, plan gate: < 0.5 px.

Skeleton only. The numeric tolerance is from RENDERER_PLAN.md section 7
("ray_at vs plan_point_on_z agreement < 0.5 px"). No other numbers are
invented. Requires DennGLWidget + camera_params from Phase 0/1.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

AGREE_PX = 0.5  # plan gate, not invented


def test_ray_at_and_plan_point_agree_within_half_pixel():
    try:
        from viewer3d_denngl import DennGLWidget  # noqa: F401
    except ImportError:
        pytest.skip("DennGLWidget is Phase 1")
    pytest.skip(
        "needs a live or offscreen DennGL view; GPU live gates are held "
        "until the Phase 1 core lands; compare view.ray_at(x,y) plane hit "
        "to edit3d.plan_point_on_z with agreement < %s px using camera_params" % AGREE_PX
    )
