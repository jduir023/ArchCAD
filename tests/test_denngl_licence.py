# -*- coding: utf-8 -*-
"""Phase 6 licence-gate skeleton: no GPL-only Quick 3D / Shader Tools leftovers.

Do not fail the suite before Phase 6. This is a draft of the grep pin,
not a licence opinion. Today (d998966) viewer3d_quick* and qsb pipeline
cache files are still required.
"""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# Plan Phase 6: delete viewer3d_quick*, QML, Quick pipeline cache code;
# list-only removal of Qt Quick 3D / Timeline / ShaderTools from allow-lists;
# no Quick imports (git grep).
PHASE6_BANNED_IMPORT_SNIPPETS = (
    "PyQt6",  # already banned in the PySide6 tree; listed for the gate
    "PySide6.QtQuick3D",
    "PySide6.QtQuick3D",  # kept explicit
    "from PySide6 import QtQuick3D",
)


def test_licence_gate_is_phase_6_only():
    pytest.skip(
        "Phase 6 licence gate: fail if viewer3d_quick, QtQuick3D, "
        "QtQuick.Timeline, or qsb/ShaderTools remain in runtime imports "
        "or packaging allow-lists. Not armed until CQ starts Phase 6."
    )


def test_current_tree_still_ships_quick_as_expected_before_phase_6():
    # Sanity for drafts copied onto a Phase 0/1 tree: Quick is still present.
    quick = ROOT / "viewer3d_quick.py"
    if not quick.is_file():
        pytest.skip("viewer3d_quick.py already removed; run the Phase 6 gate")
    text = quick.read_text(encoding="utf-8", errors="replace")
    assert "Quick" in text or "QQuick" in text
