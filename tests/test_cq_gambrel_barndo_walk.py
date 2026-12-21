"""Regression tests for DennCad Batch 48 (Walk #50 — Gambrel Metal Barndominium):
1. Preset #49 (Gambrel Metal Barndominium) bundled verbatim, 49 total presets.
2. HIGH: Manual Shed roof section over front Deck renders in 3D Furnished & Framing.
3. MEDIUM: Gambrel flared eave & fascia clear front wall windows (80 in header).
4. LOW: Gambrel Framing rafters seat at wall plate + flared eave (no plunge past plate).
5. LOW: Typing "7.5" character-by-character into the on-drawing pitch bar after Ctrl+A
   commits 7.5/12 without snapping mid-entry to 7.0/12 and syncs to right panel.
6. LOW: Preset #48 Framing ceiling chords/rafters stay within north wall + overhang.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PRESET49_PATH = REPO / "assets" / "presets" / "gambrel-metal-barndominium.acad"
PRESET49_SHA256 = "e792774f3c68b6aa09f0ec740288f058c1e7692620b8a80613f07c641bfb93c4"
PRESET48_PATH = REPO / "assets" / "presets" / "custom-roof-craftsman-bungalow.acad"


def _build_preset_faces(path: Path):
    import estimator
    import viewer3d

    data = json.loads(path.read_text(encoding="utf-8"))
    est = data.get("estimator") or {}
    ts = estimator.EstimatorSettings()
    for k, v in est.items():
        if hasattr(ts, k):
            setattr(ts, k, v)
    return viewer3d.build_model(
        data["items"],
        wall_height_in=float(est.get("ceiling_ht_ft", 8.0)) * 12.0,
        roof_pitch=int(round(float(est.get("roof_pitch", 8)))),
        roof_style=est.get("stick_roof_style", "gable"),
        eave_in=float(est.get("rafter_overhang_ft", 1.5)) * 12.0,
        roofing=est.get("roof_material", "ribbed_metal"),
        foundation="crawl",
        est_settings=ts,
    )


# ── 1. Preset #49 bundled verbatim & 49 total presets ────────────────────────

def test_preset49_bundled_and_registered():
    import drawing_library

    assert PRESET49_PATH.is_file(), f"Missing {PRESET49_PATH}"
    raw = PRESET49_PATH.read_bytes()
    assert len(raw) == 4349
    assert hashlib.sha256(raw).hexdigest() == PRESET49_SHA256

    presets = drawing_library.list_house_presets()
    names = [p[0] for p in presets]
    assert "Gambrel Metal Barndominium" in names
    assert len(presets) == 52, f"Expected 52 presets, got {len(presets)}: {names}"
    assert drawing_library.house_preset_path("gambrel-metal-barndominium.acad") == PRESET49_PATH
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 52


# ── 2. HIGH: 3D Shed roof section over front Deck (Furnished + Framing) ──────

def test_deck_shed_roof_renders_furnished_and_framing():
    faces = _build_preset_faces(PRESET49_PATH)
    deck_roof = [
        f for f in faces
        if f.get("m") == "roof" and any(p[1] > 180.0 and -150.0 < p[0] < 150.0 for p in f.get("v", ()))
    ]
    assert len(deck_roof) >= 1, "Front deck 4/12 Shed roof section missing in Furnished 3D"
    ys = [p[1] for f in deck_roof for p in f["v"]]
    zs = [p[2] for f in deck_roof for p in f["v"]]
    assert min(ys) == pytest.approx(144.0, abs=0.5), f"Deck shed high edge should stop flush at house wall y=144: {min(ys)}"
    assert max(ys) >= 240.0, f"Deck shed should cover full deck depth to y>=240: {max(ys)}"
    assert max(zs) - min(zs) >= 30.0, f"Deck shed should slope at 4/12: z={min(zs)}..{max(zs)}"
    assert all(f.get("detail") == "mac_d" for f in deck_roof)

    deck_posts = [
        f for f in faces
        if f.get("m") == "cover_frame" and any(p[1] > 180.0 for p in f.get("v", ()))
    ]
    assert len(deck_posts) >= 12, "Deck shed roof should include outer support posts & beam"

    deck_frame = [
        f for f in faces
        if f.get("m") == "roof_frame" and any(p[1] > 180.0 and -150.0 < p[0] < 150.0 for p in f.get("v", ()))
    ]
    assert len(deck_frame) >= 20, f"Front deck Shed roof missing Framing rafters: {len(deck_frame)}"


# ── 3 & 4. MEDIUM + LOW: Gambrel eave clears front windows & Framing seats ───

def test_gambrel_eave_clears_front_windows_and_framing_seats_on_plate():
    faces = _build_preset_faces(PRESET49_PATH)
    # Main bay front windows are at y=144, x=-186..-150 and x=150..186, head z=80.0
    front_eave = [
        f for f in faces
        if f.get("m") in ("roof", "fascia")
        and any((p[0] < -150.0 or p[0] > 150.0) and p[1] > 144.5 and p[0] < 195.0 for p in f.get("v", ()))
    ]
    assert front_eave, "Expected gambrel front eave/fascia faces over main bay"
    min_eave_z = min(p[2] for f in front_eave for p in f["v"])
    assert min_eave_z >= 82.0, f"Gambrel eave/fascia cuts across 80 in front windows: min_z={min_eave_z:.2f}"

    front_frame = [
        f for f in faces
        if f.get("m") == "roof_frame"
        and any(p[0] < -150.0 and p[1] > 144.5 for p in f.get("v", ()))
    ]
    assert front_frame, "Expected gambrel front framing rafters"
    min_frame_z = min(p[2] for f in front_frame for p in f["v"])
    assert min_frame_z >= 85.0, f"Gambrel framing rafters plunge past wall plate: min_z={min_frame_z:.2f}"


# ── 5. LOW: Typing "7.5" into on-drawing pitch bar after Ctrl+A ──────────────

def test_pitch_bar_typing_fractional_after_ctrl_a_does_not_snap():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    import mainwindow
    from items import RoofItem

    app = QApplication.instance() or QApplication([])
    win = mainwindow.MainWindow()
    try:
        win.show()
        app.processEvents()
        it = RoofItem(240.0, 180.0, 6.0)
        it.roof_style = "gambrel"
        it.ridge = "x"
        win._canvas.scene().addItem(it)
        win._canvas.scene().clearSelection()
        it.setSelected(True)
        app.processEvents()

        spin = win._roof_overlay_pitch
        assert spin.isVisible()
        assert not spin.keyboardTracking()

        le = spin.lineEdit()
        spin.setFocus()
        app.processEvents()
        QTest.keyClick(le, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(le, "7.5")
        app.processEvents()
        # Before pressing Enter, text must still contain "7.5" (not snapped to "7.0/12")
        assert "7.5" in le.text(), f"Pitch bar snapped mid-entry: text={le.text()!r}"
        QTest.keyClick(le, Qt.Key.Key_Return)
        app.processEvents()

        assert it.pitch == pytest.approx(7.5, abs=1e-3)
        assert spin.value() == pytest.approx(7.5, abs=1e-3)
        assert win._prop_roof_pitch_spin.value() == pytest.approx(7.5, abs=1e-3)
    finally:
        win._canvas._undo_stack.setClean()
        win.close()
        win.deleteLater()
        app.processEvents()


# ── 6. LOW: Preset #48 Framing stays within north wall + overhang ────────────

def test_preset48_framing_no_members_poking_north_of_main_wall():
    faces = _build_preset_faces(PRESET48_PATH)
    # Main wing north wall is y=-120, overhang 18 in -> y=-138; rear sunroom ends at x=-24
    poking = [
        f for f in faces
        if f.get("m") == "roof_frame"
        and any(p[0] > -20.0 and p[1] < -138.6 for p in f.get("v", ()))
    ]
    assert not poking, f"Found {len(poking)} framing faces poking past north wall overhang into open air"
