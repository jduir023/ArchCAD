"""Regression tests for Wren Walk #24 — Gambrel-Roof Country Barn Home.

Covers:
1. Bug 1: Gambrel roof framing in 3D Build > Framing renders complete 2-slope
   rafters, knee purlins, ridges, and chords over the main 2-story roof AND
   both 1-story Gambrel wings with zero overshoot (and Flat multi-wing roofs
   also produce clean roof_frame joists).
2. Bug 2: Attached Garage on a crawlspace foundation sits on slab-on-grade so
   the 16' OHD threshold drops cleanly to driveway grade (~4" above grade) with
   no full-height crawlspace stem wall cliff directly under the OHD and no
   bounding-box crawl wall extending into the driveway.
3. Preset #23: "Gambrel Barn Home" (assets/presets/gambrel-barn-home.acad) is
   bundled, listed under File > House presets (23 total), opens unsaved without
   touching last_file_dir, and carries Cedar shake + Stone wainscot + Gambrel +
   Ribbed metal (Mac-D) on initial F3.
"""
from __future__ import annotations

import hashlib
import json
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow
import viewer3d

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "gambrel-barn-home.acad"
PRESET_SHA256 = "44296DA44AA76B32189B0495A2A32664B97E0B2A216C30E3819FD27C07D401AA"


@pytest.fixture
def win(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "ini"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: None)
    w = mainwindow.MainWindow()
    yield w
    w.close()


def _preset_items():
    raw = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    return raw["items"], raw["estimator"]


def test_bug1_gambrel_framing_covers_main_and_wings_with_zero_overshoot():
    items, _est = _preset_items()
    faces = viewer3d.build_model(
        items,
        wall_height_in=96.0,
        roof_pitch=6,
        roof_style="gambrel",
        foundation="crawl",
        stories=2,
        rich=True,
        pole={"house_foundation": True},
    )
    rf = [f for f in faces if f.get("m") == "roof_frame"]
    roofs = [f for f in faces if f.get("m") == "roof"]
    assert len(rf) >= 1000, f"expected substantial Gambrel roof_frame faces, got {len(rf)}"
    assert len(roofs) >= 12

    # Main 2-story Gambrel roof, Garage 1-story wing, and West 1-story wing all framed
    main_rf = [
        f for f in rf
        if min(v[0] for v in f["v"]) >= -255 and max(v[0] for v in f["v"]) <= 205
        and max(v[2] for v in f["v"]) >= 175
    ]
    gar_rf = [
        f for f in rf
        if min(v[0] for v in f["v"]) >= 170 and max(v[0] for v in f["v"]) <= 445
        and max(v[2] for v in f["v"]) >= 100
    ]
    west_rf = [
        f for f in rf
        if min(v[0] for v in f["v"]) >= -265 and max(v[0] for v in f["v"]) <= 25
        and 75 <= max(v[2] for v in f["v"]) <= 172
    ]
    assert len(main_rf) >= 400, len(main_rf)
    assert len(gar_rf) >= 250, len(gar_rf)
    assert len(west_rf) >= 250, len(west_rf)

    # Zero overshoot past displayed roof XY bounds
    rx0 = min(v[0] for f in roofs for v in f["v"]) - 2.0
    rx1 = max(v[0] for f in roofs for v in f["v"]) + 2.0
    ry0 = min(v[1] for f in roofs for v in f["v"]) - 2.0
    ry1 = max(v[1] for f in roofs for v in f["v"]) + 2.0
    over = [
        f for f in rf
        if any(v[0] < rx0 or v[0] > rx1 or v[1] < ry0 or v[1] > ry1 for v in f["v"])
    ]
    assert not over, f"{len(over)} roof_frame faces overshoot displayed roof bounds"


def test_bug1_flat_multiwing_framing_generates_joists():
    items, _est = _preset_items()
    faces = viewer3d.build_model(
        items,
        wall_height_in=96.0,
        roof_pitch=6,
        roof_style="flat",
        foundation="crawl",
        stories=2,
        rich=True,
        pole={"house_foundation": True},
    )
    rf = [f for f in faces if f.get("m") == "roof_frame"]
    assert len(rf) >= 150, f"expected flat roof framing joists, got {len(rf)}"


def test_bug2_attached_garage_ohd_drops_to_slab_on_grade_on_crawlspace():
    items, _est = _preset_items()
    faces = viewer3d.build_model(
        items,
        wall_height_in=96.0,
        roof_pitch=6,
        roof_style="gambrel",
        foundation="crawl",
        stories=2,
        rich=True,
        pole={"house_foundation": True},
    )
    gz = float(viewer3d._grade_z("crawl"))
    assert gz <= -24.0

    # Garage OHD sits on the south garage wall (x in [204..396], y near 72)
    ohd_faces = [
        f for f in faces
        if f.get("m") == "door"
        and min(v[0] for v in f["v"]) >= 200 and max(v[0] for v in f["v"]) <= 400
        and max(v[1] for v in f["v"]) >= 68 and min(v[1] for v in f["v"]) <= 76
    ]
    assert ohd_faces, "expected 16' Garage OHD door faces"
    ohd_zmin = min(v[2] for f in ohd_faces for v in f["v"])
    assert gz <= ohd_zmin <= gz + 6.0, f"OHD bottom {ohd_zmin} should meet slab-on-grade near {gz}"

    # No full-height crawlspace stem wall cliff directly under the OHD
    tall_stem_under_ohd = [
        f for f in faces
        if (f.get("part") == "foundation_wall" or f.get("m") == "foundation")
        and f.get("part") != "garage_slab"
        and max(v[0] for v in f["v"]) > 206 and min(v[0] for v in f["v"]) < 394
        and max(v[1] for v in f["v"]) > 66 and min(v[1] for v in f["v"]) < 80
        and max(v[2] for v in f["v"]) > gz + 6.0
    ]
    assert not tall_stem_under_ohd, f"found {len(tall_stem_under_ohd)} tall stem faces under OHD"

    # Garage has a slab-on-grade near driveway grade
    gar_slab = [f for f in faces if f.get("part") == "garage_slab"]
    assert gar_slab, "expected garage_slab faces on attached crawlspace garage"
    assert max(v[2] for f in gar_slab for v in f["v"]) == pytest.approx(gz + 4.0, abs=0.5)

    # No bounding-box crawl wall extending into the open driveway in front of the garage (y > 80)
    driveway_stem = [
        f for f in faces
        if (f.get("part") == "foundation_wall" or f.get("m") == "foundation")
        and min(v[0] for v in f["v"]) >= 200
        and max(v[1] for v in f["v"]) > 80.0
    ]
    assert not driveway_stem, f"found {len(driveway_stem)} foundation faces extending into driveway"


def test_preset_23_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    assert hashlib.sha256(PRESET_PATH.read_bytes()).hexdigest().upper() == PRESET_SHA256
    assert ("Gambrel Barn Home", "gambrel-barn-home.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) >= 23, names
    assert "Gambrel Barn Home" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Gambrel Barn Home", "gambrel-barn-home.acad") in pairs
    assert len(pairs) >= 23


def test_preset_23_opens_unsaved_without_touching_last_file_dir(win, monkeypatch):
    calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: calls.append(a))
    assert win._open_preset("gambrel-barn-home.acad")
    assert win._canvas.project_path is None
    assert not calls
    assert win._plan_bldg_get("roof_style_3d") == "gambrel"
    assert win._plan_bldg_get("roof_material") == "ribbed_metal"
    assert win._plan_bldg_get("siding_pick") == "wood_shake"
    wst = win._est_wain_state()
    assert wst["on"] is True
    assert wst["material"] == "stone_veneer"
