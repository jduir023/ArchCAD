# -*- coding: utf-8 -*-
"""DennGL fallback skeletons: failed() -> Classic; DENNCAD_RENDERER=classic honoured.

GPU/live checks belong to live_ps6.py --renderer denngl. This file is the
pytest skeleton. GPU live gates are held until the Phase 1 core lands.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_classic_and_denngl_are_renderer_kinds():
    # Plan: DENNCAD_RENDERER=classic is honoured. The setting key stays
    # view/renderer_3d with new value denngl. Default stays quick until
    # Phase 5. Hidden behind DENNCAD_RENDERER=denngl during Phases 1-5.
    import render_api as ra
    assert "classic" in ra.RENDERER_KINDS
    assert "denngl" in ra.RENDERER_KINDS
    assert "quick" in ra.RENDERER_KINDS


@pytest.mark.gpu
def test_forced_failed_swaps_to_classic():
    pytest.skip("live gate: live_ps6.py --renderer denngl --fallback glfail (DENNCAD_DENNGL_FAIL=init)")


@pytest.mark.gpu
def test_denncad_3d_classic_lands_on_viewer3dwidget():
    pytest.skip("live gate: live_ps6.py --renderer classic; held until Phase 1")
