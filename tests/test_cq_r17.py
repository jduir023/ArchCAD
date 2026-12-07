# -*- coding: utf-8 -*-
"""cq-r17: surface MaterialReport.notes on the owner List, export and print."""
from __future__ import annotations

import tempfile
from pathlib import Path

from estimator import (
    NOTES_HEADER,
    EstimatorSettings,
    MaterialEstimator,
    MaterialReport,
    render_material_list,
)
from tests._offscreen import app
from tests.test_cq_r14 import _close, _window

# B3 (owner 2026-12-06 7:22): national code, 2024 IRC (was the KY 2015 note).
KY_FOOTING = (
    "Deck footings sized per 2024 IRC Table R507.3.1 / AWC DCA 6; "
    "confirm with the local building official."
)
MAX_POST_6_4 = "Max post spacing 6'-5\""  # B3 GC 11:32: 2024 R507.5(1) SP c6 16&0, 2-ply first: Wren deck 2-2x8 (was 6'-4" 2-2x10, 5'-10" 1-2x12)


def _notes_block(text: str) -> str:
    _, sep, rest = text.partition("\n" + NOTES_HEADER + "\n")
    if not sep:
        return ""
    notes, warn_sep, _ = rest.partition("\n\n")
    return NOTES_HEADER + "\n" + (notes if warn_sep or not _ else rest)


def test_cq_r17_rear_deck_shows_max_post_spacing_note():
    import test_takeoff_accuracy as T

    text = render_material_list(T.drawing_report())
    body, _, notes = text.partition("\n" + NOTES_HEADER + "\n")
    assert NOTES_HEADER in text.splitlines()
    assert MAX_POST_6_4 in notes
    assert "per 2024 IRC" in notes  # B3 9:26: 2024 only
    # Item lines before Notes stay free of the room name (owner style).
    assert "Rear Deck" not in body
    # Prefixed by the Deck section / beam item, not a bullet or dash glyph.
    assert any(
        line.startswith("Deck - ") and MAX_POST_6_4 in line
        for line in notes.splitlines()
    ), notes[:800]
    assert "\u2013" not in text and "\u2014" not in text and "\u21b3" not in text
    print("test_cq_r17_rear_deck_shows_max_post_spacing_note: PASS")


def test_cq_r17_deck_shows_ky_footing_note():
    barn = [{"type": "room", "x": 0, "y": 0, "w": 360, "h": 480, "label": "Barn"}]
    text = render_material_list(
        MaterialEstimator().run(barn, EstimatorSettings(building_type="deck"))
    )
    _, _, notes = text.partition("\n" + NOTES_HEADER + "\n")
    assert KY_FOOTING in notes
    assert any(
        "Sonotube" in line or "sonotube" in line.lower() or "footing" in line.lower()
        for line in notes.splitlines() if KY_FOOTING in line
    ), notes
    print("test_cq_r17_deck_shows_ky_footing_note: PASS")


def test_cq_r17_list_export_and_print_are_identical():
    qapp, w = _window()
    try:
        import test_takeoff_accuracy as T
        # A drawn house+deck path is not required: pin the same report
        # the List tab, export and print all format through.
        w._estimator_report = T.drawing_report()
        w._est_refresh_list_view()
        qapp.processEvents()
        shown = w._est_list_view.toPlainText()
        printed = w._est_owner_list_text(apply_filter=False)
        with tempfile.TemporaryDirectory() as td:
            path = str(Path(td) / "list.txt")
            w._est_write_owner_list(path)
            exported = Path(path).read_text(encoding="utf-8")
        rendered = render_material_list(w._estimator_report)
        assert shown == printed
        assert exported == (printed if printed.endswith("\n") else printed + "\n")
        assert rendered.strip() in shown
        assert MAX_POST_6_4 in shown and KY_FOOTING in shown
        assert shown.splitlines().count(NOTES_HEADER) == 1
    finally:
        _close(qapp, w)
        qapp.processEvents()
    print("test_cq_r17_list_export_and_print_are_identical: PASS")


def test_cq_r17_no_notes_build_adds_no_block():
    r = MaterialReport(list_style="house")
    r.add("Lumber", "2x4 stud x 8\'", 10, "pcs")
    r.add("Lumber", "2x4 plate x 12\'", 4, "pcs")
    text = render_material_list(r)
    assert NOTES_HEADER not in text.splitlines()
    assert "2x4" in text
    # Item lines still render; no trailing Notes section.
    assert not text.rstrip().endswith(NOTES_HEADER)
    print("test_cq_r17_no_notes_build_adds_no_block: PASS")
