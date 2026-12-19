"""Regression tests for Wren Walk #30 - Two-Story Carriage House ADU.

Walk #30 on 80e9125: the Estimator Results summary said "roof shingles" on a
standing seam metal roof (the summary read the estimator Shingles / Metal
combo, which the 3D roof material pick does not change). This file also
bundles Preset #29 "Carriage House ADU" (assets/presets/carriage-house-adu.acad).
"""
from __future__ import annotations

import hashlib
import json
import math
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "carriage-house-adu.acad"
PRESET_SHA256 = "E90A57D16AF729843932519E41FB6B511C018A72E9A3B59B3C0684C42EAC9F63"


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


def _bb(f):
    vs = f["v"]
    return (min(v[0] for v in vs), min(v[1] for v in vs), min(v[2] for v in vs),
            max(v[0] for v in vs), max(v[1] for v in vs), max(v[2] for v in vs))


def _nan_count(faces):
    return sum(1 for f in faces for v in f["v"] for c in v
               if not isinstance(c, (int, float)) or not math.isfinite(c))


def _job_text(win):
    from PySide6.QtWidgets import QApplication
    win._act_calculate_materials()
    for _ in range(5):
        QApplication.instance().processEvents()
    return win._est_job.text()


def _dialog_faces(win, framing=False):
    from PySide6.QtWidgets import QApplication, QComboBox
    app = QApplication.instance()
    assert win._open_preset("carriage-house-adu.acad")
    win._act_show_3d()
    for _ in range(5):
        app.processEvents()
    dlg = win._viewer3d_dialog
    try:
        if framing:
            bc = next(c for c in dlg.findChildren(QComboBox) if c.findText("Framing") >= 0)
            bc.setCurrentIndex(bc.findText("Framing"))
            for _ in range(5):
                app.processEvents()
        return dlg._fdn.currentData(), list(dlg._view._faces)
    finally:
        dlg.close()


def test_preset_29_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 8679
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Carriage House ADU", "carriage-house-adu.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) >= 29, names
    assert "Carriage House ADU" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Carriage House ADU", "carriage-house-adu.acad") in pairs
    assert len(pairs) >= 29


def test_preset_29_opens_unsaved_with_carriage_house_metadata(win, monkeypatch):
    calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: calls.append(a))
    assert win._open_preset("carriage-house-adu.acad")
    assert win._canvas.project_path is None
    assert not calls
    assert win._est_foundation.currentText() == "Concrete Pad (Slab)"
    assert win._est_bldg_type.currentText() == "House - Two Story"

    raw = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    est = raw["estimator"]
    assert est["building_type_label"] == "House - Two Story"
    assert est["foundation_label"] == "Concrete Pad (Slab)"
    assert est["roof_material"] == "standing_seam"
    assert est["stick_roof_style"] == "gable" and est["roof_pitch"] == 12
    assert est["wainscot_on"] is True and est["wainscot_material"] == "metal_panel"
    # Ribbed metal is a 3D-only siding look: it is kept in siding_3d over the
    # estimator siding (siding_pick), and "over" ties the look to that pick.
    assert est["siding_pick"] == "wood_shake"
    assert est["siding_3d"] == {"viewer": "ribbed_metal", "over": "wood_shake"}
    assert win._est_viewer_siding() == "ribbed_metal"

    items = raw["items"]
    rooms = [d for d in items if d["type"] == "room" and d.get("kind") != "Deck"]
    assert len([d for d in rooms if d.get("_story") is None]) == 3      # garage bays + entry / utility
    upper = [d for d in rooms if d.get("_story") == 2]
    assert len(upper) == 4 and all(d["elev_in"] == 96.0 for d in upper)  # ADU living / bed / bath / hall
    ohd = [d for d in items if d["type"] == "door" and d.get("door_style") == "overhead"]
    assert len(ohd) == 2 and all(d["width"] == 108.0 for d in ohd)
    decks = [d for d in items if d.get("kind") == "Deck"]
    assert len(decks) == 1
    balc = decks[0]
    assert balc["_story"] == 2 and balc["elev_in"] == 96.0
    assert balc["rail_material"] == "cable"
    assert balc["w"] == 96.0 and balc["h"] == 192.0                       # 8' x 16' west balcony


@pytest.mark.parametrize("framing", [False, True])
def test_preset_29_builds_3d_with_raised_west_balcony(win, framing):
    fdn, faces = _dialog_faces(win, framing=framing)
    assert fdn == "slab"
    assert faces and _nan_count(faces) == 0
    balc = (-300.0, -96.0, -204.0, 96.0)
    boards = [f for f in faces if f.get("m") == "deck"
              and _bb(f)[0] >= balc[0] - 1.0 and _bb(f)[3] <= balc[2] + 1.0
              and _bb(f)[1] >= balc[1] - 1.0 and _bb(f)[4] <= balc[3] + 1.0]
    assert boards, "expected the 2nd-story west balcony deck"
    top = max(v[2] for f in boards for v in f["v"])
    assert top == pytest.approx(96.0, abs=0.5), f"balcony surface {top} should be at the 2nd-story floor 96"


def test_results_summary_names_standing_seam_roof(win):
    assert win._open_preset("carriage-house-adu.acad")
    text = _job_text(win)
    assert "roof shingles" not in text, text
    assert "standing seam metal roofing" in text, text


def test_results_summary_names_ribbed_metal_roof(win):
    assert win._open_preset("timber-mountain-lodge.acad")
    text = _job_text(win)
    assert "roof shingles" not in text, text
    assert "ribbed metal roofing" in text, text


def test_results_summary_shingle_roof_still_says_roof_shingles(win):
    assert win._open_preset("cape-cod.acad")
    text = _job_text(win)
    assert "roof shingles" in text, text
    assert "metal roofing" not in text, text


def test_results_summary_follows_roof_material_change(win):
    assert win._open_preset("carriage-house-adu.acad")
    assert "standing seam metal roofing" in _job_text(win)
    win._set_plan_roof_material("ribbed_metal", rebuild_3d=False)
    assert "ribbed metal roofing" in win._est_job.text()
    win._set_plan_roof_material("shingles", rebuild_3d=False)
    text = win._est_job.text()
    assert "roof shingles" in text and "metal roofing" not in text, text
    win._set_plan_roof_material("standing_seam", rebuild_3d=False)
    assert "standing seam metal roofing" in win._est_job.text()


def test_results_summary_estimator_metal_combo_keeps_roof_metal(win):
    assert win._open_preset("cape-cod.acad")
    win._est_roofing_type.setCurrentText("Metal")
    text = _job_text(win)
    assert win._plan_bldg_get("roof_material") in (None, "shingles")
    assert "roof metal" in text and "roof shingles" not in text, text
