# -*- coding: utf-8 -*-
"""Readiness, set_quality, and stats() skeletons.

stats() -> {fps, frame_ms, pass_ms{...}, tris, draws, tier} from the plan.
Tiers: 'ultra'|'high'|'medium'|'low'|'auto'. The fps gate (>= 55) is
measured at the tier auto settles on. Not run on GPU here.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

STATS_KEYS = ("fps", "frame_ms", "pass_ms", "tris", "draws", "tier")
TIERS = ("ultra", "high", "medium", "low", "auto")
FPS_BAR = 55  # plan gate


def test_stats_keys_and_set_quality_signature():
    try:
        from viewer3d_denngl import DennGLWidget
    except ImportError:
        pytest.skip("DennGLWidget is Phase 1")
    import inspect
    sig = inspect.signature(DennGLWidget.set_quality)
    assert "tier" in sig.parameters
    sig = inspect.signature(DennGLWidget.stats)
    assert callable(DennGLWidget.stats)
    # Live return-dict keys checked in the gpu test once Phase 1 exists.


@pytest.mark.gpu
def test_fps_gate_records_auto_and_high():
    pytest.skip(
        "live gate held until the Phase 1 core lands: live_ps6.py "
        "--renderer denngl --mode fps; median fps_qtimer >= %s at auto; "
        "also record High-tier fps and stats() pass_ms" % FPS_BAR
    )
