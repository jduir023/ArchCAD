"""Regression tests for Wren Walk #49 - Custom Multi-Roof Craftsman Bungalow (Batch 47).

Covers:
1. Preset #48 (Custom Multi-Roof Craftsman Bungalow) bundled verbatim, 48 total presets.
2. Start a plan > Recent and File > Open Recent real click/trigger open with isolated INI.
3. 3D perpendicular L-wing (8/12) cross-gable valley tie-in with main (6.5/12) gable.
4. 3D rear sunroom Shed (3/12) high-edge stop, flush west rake trim, and framing rafter clamp.
5. 3D front porch stairs exiting front edge + awning east edge clearing L-wing west eave.
6. UI polish: Ctrl+A in on-drawing pitch bar, fractional pitch header summary, stable ridge line.
"""
from __future__ import annotations

import gc
import hashlib
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PRESET_PATH = REPO / "assets" / "presets" / "custom-roof-craftsman-bungalow.acad"
EXPECTED_SHA = "66d69a57efd3b8b83c01ee18f19ceda4b696752d57792c34cfee52ce3ecdad13"


def _load_preset():
    return json.loads(PRESET_PATH.read_text(encoding="utf-8"))


def _build_bungalow_faces():
    import estimator
    import viewer3d

    data = _load_preset()
    est_dict = data.get("estimator") or {}
    ts = estimator.EstimatorSettings()
    for k, v in est_dict.items():
        if hasattr(ts, k):
            setattr(ts, k, v)
    return viewer3d.build_model(
        data["items"],
        foundation="crawl",
        pole={"deck_cover": est_dict.get("deck_cover")},
        est_settings=ts,
    )


# ── 1. Preset #48 & 48 total presets ──────────────────────────────────────────

def test_preset48_bundled_and_registered():
    import drawing_library

    assert PRESET_PATH.is_file(), f"Missing {PRESET_PATH}"
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == 4626
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA

    presets = drawing_library.list_house_presets()
    names = [p.name for _lbl, p in presets]
    assert len(presets) == 54, f"Expected 54 presets, got {len(presets)}: {names}"
    assert "custom-roof-craftsman-bungalow.acad" in names
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 54


# ── 2. Start a plan > Recent & File > Open Recent ─────────────────────────────

def test_recent_open_start_card_and_file_menu(tmp_path):
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from mainwindow import MainWindow

    copy_path = tmp_path / "custom-roof-craftsman-bungalow.acad"
    copy_path.write_bytes(PRESET_PATH.read_bytes())

    settings_file = Path(QSettings().fileName())
    old_bytes = settings_file.read_bytes() if settings_file.is_file() else None
    w = None
    try:
        settings_file.parent.mkdir(parents=True, exist_ok=True)
        escaped = str(copy_path).replace("\\", "\\\\")
        settings_file.write_text(
            f"[General]\ndisclaimer_seen=true\nrecent_files={escaped}\n",
            encoding="utf-8",
        )
        QSettings().sync()

        w = MainWindow()
        w.show()
        _app.processEvents()
        w._refresh_sheet_start()
        gc.collect()

        # Click Start a plan > Recent button
        btns = getattr(w, "_sheet_recent_btns", [])
        assert btns and btns[0].text() == copy_path.name
        QTest.mouseClick(btns[0], Qt.MouseButton.LeftButton)
        _app.processEvents()
        assert copy_path.name in w.windowTitle()
        assert len(w._canvas.scene().items()) == 15
        assert w._sheet_start.isHidden()

        # Reset to new plan and trigger File > Open Recent action after GC
        w._act_new()
        _app.processEvents()
        assert "Untitled" in w.windowTitle()
        w._fill_recent_menu()
        gc.collect()
        acts = [a for a in w._recent_menu.actions() if a.data()]
        assert acts and copy_path.name in acts[0].text()
        acts[0].trigger()
        _app.processEvents()
        assert copy_path.name in w.windowTitle()
        assert len(w._canvas.scene().items()) == 15
    finally:
        if w is not None:
            w.close()
        if old_bytes is None:
            if settings_file.is_file():
                settings_file.unlink()
        else:
            settings_file.write_bytes(old_bytes)
        QSettings().sync()


# ── 3. 3D Perpendicular L-Wing Cross-Gable Joint ──────────────────────────────

def test_lwing_perpendicular_gable_valley_joint():
    faces = _build_bungalow_faces()

    # No vertical butt-cut gable wall at y=60 across the L-wing span (x=24..192)
    butt_gables = [
        f for f in faces
        if f.get("m") == "gable"
        and min(p[0] for p in f["v"]) >= 23.0
        and max(p[0] for p in f["v"]) <= 193.0
        and abs(min(p[1] for p in f["v"]) - 60.0) < 1.0
        and abs(max(p[1] for p in f["v"]) - 60.0) < 1.0
    ]
    assert not butt_gables, f"Unexpected L-wing butt gable wall at y=60: {len(butt_gables)}"

    # No main south eave protruding beneath the L-wing (x > 25, y in 61..85, z < 100)
    protruding = [
        f for f in faces
        if f.get("m") in ("roof", "fascia", "soffit")
        and min(p[0] for p in f["v"]) > 25.0
        and 61.0 < max(p[1] for p in f["v"]) < 85.0
        and max(p[2] for p in f["v"]) < 100.0
    ]
    assert not protruding, f"Main south eave still protrudes under L-wing: {len(protruding)}"

    # Tall 8/12 L-wing roof planes extend cleanly back to main north edge (y <= -120)
    tall_roofs = [
        f for f in faces
        if f.get("m") == "roof" and max(p[2] for p in f["v"]) > 150.0
    ]
    assert len(tall_roofs) >= 2
    assert min(min(p[1] for p in f["v"]) for f in tall_roofs) <= -120.0


# ── 4. 3D Rear Sunroom Shed Rake Trim, High-Edge & Framing Clamp ─────────────

def test_rear_shed_high_edge_rake_and_framing():
    faces = _build_bungalow_faces()

    shed_roofs = [
        f for f in faces
        if f.get("m") == "roof" and min(p[1] for p in f["v"]) < -200.0
    ]
    assert len(shed_roofs) == 1
    vs = shed_roofs[0]["v"]
    xs = [p[0] for p in vs]
    ys = [p[1] for p in vs]
    # High edge stops cleanly at y=-120.0 (no +16" overhang into main wing)
    assert max(ys) <= -119.5, f"Shed roof overhangs high side: max_y={max(ys)}"
    # West rake matches main gable's 7.2" rake overhang (x=-199.2, not -208)
    assert min(xs) >= -200.0, f"Shed west rake pokes past main gable plane: min_x={min(xs)}"

    # Framing: shed rafters stop cleanly at high side y <= -120.0
    over_rafters = [
        f for f in faces
        if f.get("m") == "roof_frame"
        and min(p[1] for p in f["v"]) < -200.0
        and max(p[1] for p in f["v"]) > -119.0
    ]
    assert not over_rafters, f"Shed framing rafters overhang high side: {len(over_rafters)}"


# ── 5. 3D Front Porch Stairs & Awning Wing-Eave Clearance ─────────────────────

def test_front_porch_stairs_front_and_awning_clearance():
    faces = _build_bungalow_faces()

    west_stairs = [
        f for f in faces
        if f.get("m") in ("deck", "deck_rail") and min(p[0] for p in f["v"]) < -193.0
    ]
    front_stairs = [
        f for f in faces
        if f.get("m") in ("deck", "deck_rail") and max(p[1] for p in f["v"]) > 157.0
    ]
    assert not west_stairs, f"Front porch stairs should not exit west end: {len(west_stairs)}"
    assert len(front_stairs) >= 10, f"Expected front porch stairs on y1 edge, got {len(front_stairs)}"

    cover_xs = [p[0] for f in faces if f.get("m") == "cover_frame" for p in f["v"]]
    assert cover_xs and max(cover_xs) <= 24.1, f"Porch cover beam pokes into L-wing wall: max_x={max(cover_xs)}"

    cover_roof_xs = [
        p[0] for f in faces
        if f.get("m") == "roof"
        and min(p[0] for p in f["v"]) < -100.0
        and max(p[1] for p in f["v"]) > 140.0
        and max(p[2] for p in f["v"]) < 120.0
        for p in f["v"]
    ]
    assert cover_roof_xs and max(cover_roof_xs) <= 8.5, f"Porch awning roof overlaps L-wing eave: max_x={max(cover_roof_xs)}"


# ── 6. UI Polish: Ctrl+A in Pitch Bar, Fractional Summary, Stable Ridge Line ──

def test_roof_ui_polish_ctrl_a_and_summary():
    from PySide6.QtWidgets import QApplication
    from items import RoofItem
    from mainwindow import MainWindow
    _app = QApplication.instance() or QApplication([])

    # Fractional pitch & stable ridge line count in RoofItem.info_str()
    r_frac = RoofItem(384, 180, pitch=6.5)
    r_frac.ridge = "x"
    r_frac.roof_style = "gable"
    s_x = r_frac.info_str()
    assert "Pitch 6.5/12" in s_x
    assert "Ridge along the front" in s_x

    r_frac.ridge = "y"
    s_y = r_frac.info_str()
    assert "Ridge front-to-back" in s_y
    assert len(s_x.splitlines()) == len(s_y.splitlines())

    r_whole = RoofItem(168, 120, pitch=8.0)
    r_whole.ridge = "y"
    r_whole.roof_style = "gable"
    assert "Pitch 8/12" in r_whole.info_str()

    # Ctrl+A (_select_all) while focused in on-drawing pitch spinbox selects spinbox text, not canvas
    w = MainWindow()
    w.show()
    _app.processEvents()
    assert w._canvas.open_project(str(PRESET_PATH))
    _app.processEvents()

    roofs = [it for it in w._canvas.scene().items() if isinstance(it, RoofItem)]
    assert len(roofs) == 3
    w._canvas.scene().clearSelection()
    roofs[0].setSelected(True)
    w._sync_roof_pitch_overlay()
    _app.processEvents()

    spin = w._roof_overlay_pitch
    assert spin.isVisible()
    le = spin.lineEdit()
    le.setFocus()
    le.deselect()
    _app.processEvents()
    assert len(w._canvas.scene().selectedItems()) == 1

    w._select_all()
    _app.processEvents()
    assert len(w._canvas.scene().selectedItems()) == 1, "Ctrl+A in pitch bar must not select all canvas items"
    assert le.selectedText() != "", "Ctrl+A in pitch bar should select spinbox text"
    w.close()
