# -*- coding: utf-8 -*-
"""DennGL pick skeleton: 253/253 on the official four scenes.

House 64, garage 64, finishes 61, polebarn 64. Official view size 1242x740.
Corner + Front, 8 per class (wall, opening, wall-in-opening-box, roof),
same rules as cp_ps6_checks/live_ps6.py run_picks.

The live 253-count gate is a GPU run of live_ps6.py --renderer denngl.
Offscreen pytest here covers CPU-side contract pieces only, and skips
when DennGL cannot be imported. GPU live gates are held until Phase 1.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Official expect counts from live_ps6.py SCENES. Do not invent other totals.
PICK_SCENES = (
    ("house", Path("test_data") / "wren-test-house-20261127.acad", 64),
    ("garage30x40", Path("Garage_30x40.acad"), 64),
    ("finishes", Path("test_data") / "finishes-3d.acad", 61),
    ("polebarn", None, 64),
)
PICK_TOTAL = 253
OFFICIAL_QSIZE = (1242, 740)
CAMS = ("Corner", "Front")
CLASSES = ("wall", "opening", "wall-in-opening-box", "roof")
PER_CLASS = 8


def test_official_pick_counts_sum_to_253():
    assert sum(expect for _t, _p, expect in PICK_SCENES) == PICK_TOTAL
    assert 2 * 4 * PER_CLASS == 64
    # finishes is 61, not 64; that pin is from the live harness, not 8x8.


def test_cpu_pick_and_camera_params_live_in_scene3d():
    import scene3d
    assert hasattr(scene3d, "cpu_pick") and callable(scene3d.cpu_pick)
    assert hasattr(scene3d, "camera_params") and callable(scene3d.camera_params)
    assert scene3d.cpu_pick.__module__ == "scene3d"


def test_pick_at_signature_on_denngl():
    try:
        from viewer3d_denngl import DennGLWidget
    except ImportError:
        pytest.skip("DennGLWidget is Phase 1")
    import inspect
    sig = inspect.signature(DennGLWidget.pick_at)
    names = list(sig.parameters)
    assert "x" in names and "y" in names and "emit" in names


@pytest.mark.gpu
def test_live_253_is_a_harness_gate_not_run_here():
    pytest.skip(
        "253/253 on GL-hw and GL-tierLow is live_ps6.py --renderer denngl; "
        "GPU live gates are held until the Phase 1 core lands"
    )
