# -*- coding: utf-8 -*-
"""Isolation and program-binary cache location for DennGL.

Same rules as today, plus: program-binary cache only under the scratch
dir; CacheLocation must not be %LOCALAPPDATA%\\DennTech\\DennCad.
This test must not open a window on the owner's cache. Offscreen only.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

FORBIDDEN_CACHE = os.path.join("DennTech", "DennCad")


def test_shader_cache_dir_is_redirected_in_this_process():
    isol = os.environ.get("DENNCAD_SHADER_CACHE_DIR", "").strip()
    assert isol, "DENNCAD_SHADER_CACHE_DIR must be set before any Qt window"
    norm = os.path.normcase(os.path.abspath(isol))
    assert FORBIDDEN_CACHE.lower() not in norm.lower()


def test_assert_cache_location_isolated_is_still_the_gate():
    pytest.importorskip("d3d_shader_cache")
    import d3d_shader_cache as dsc
    assert callable(getattr(dsc, "assert_cache_location_isolated", None))


def test_cache_location_assert_passes_under_isolation():
    if not os.environ.get("DENNCAD_OWNER_LOCALAPPDATA"):
        pytest.skip("isolation runner not applied")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        pytest.skip("no QApplication in this process")
    import d3d_shader_cache as dsc
    dsc.assert_cache_location_isolated()
    loc_ok = os.environ.get("DENNCAD_SHADER_CACHE_DIR", "")
    assert loc_ok and FORBIDDEN_CACHE.lower() not in os.path.normcase(loc_ok).lower()
