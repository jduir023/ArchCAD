# -*- coding: utf-8 -*-
"""save_png / grab / render_image skeletons for DennGLWidget.

render_image(w, h) -> QImage is new (offscreen FBO, same frame).
No golden SSIM numbers are asserted here; those are CP's Phase 2/4
golden-image set (SSIM >= 0.98) via cp_ps6_checks/golden.py.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_render_image_signature():
    try:
        from viewer3d_denngl import DennGLWidget
    except ImportError:
        pytest.skip("DennGLWidget is Phase 1")
    import inspect
    sig = inspect.signature(DennGLWidget.render_image)
    names = list(sig.parameters)
    assert "w" in names and "h" in names
    sig = inspect.signature(DennGLWidget.save_png)
    names = list(sig.parameters)
    assert "path" in names and "supersample" in names


@pytest.mark.gpu
def test_render_image_matches_grab_size():
    pytest.skip("needs a live DennGL context after Phase 1; held until the Phase 1 core lands")
