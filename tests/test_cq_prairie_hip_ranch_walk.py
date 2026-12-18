"""Regression tests for Wren Walk #28 - Stone & Board-and-Batten Prairie Hip
Ranch with CMU Block Foundation & Aluminum-Railing Deck.

Walk #28 on bb1d0ab passed with 0 new bugs. This file bundles and verifies
Preset #27 "Prairie Hip Ranch" (assets/presets/prairie-hip-ranch.acad):
1. The preset is bundled verbatim, listed under File > House presets (27 total),
   opens unsaved (project_path is None) and does not touch last_file_dir
   (isolated QSettings + stubbed remember_file_dir).
2. Its 3D model builds cleanly with zero NaN on the "Footer & CMU Block"
   foundation (3D 'crawl', Block (CMU) crawlspace), with a Standing seam metal
   hip roof (3/12), Board and batten siding + Stone wainscot, the attached
   20' x 20' garage 16' overhead door at slab-on-grade elevation, and the rear
   deck with its black aluminum railing.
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
import viewer3d

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "prairie-hip-ranch.acad"
PRESET_SHA256 = "9F437373411F6BDB165795C5FE53FA2700ECC9F3C0A6A740B79E5FFE7C72CF5A"

# prairie-hip-ranch.acad: house x -336..144, y -144..144; attached garage (kind
# Garage) x 144..384, y -144..96 with the 16' OHD (x 168..360) on its front wall
# y -144; rear deck x -144..144, y 144..264, deck_height 36", rail aluminum.
GARAGE_X0, GARAGE_X1, GARAGE_FRONT_Y = 144.0, 384.0, -144.0
DECK_Y0 = 144.0
ALUMINUM_RAIL_RGB = "#2b2b2b"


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


def _preset():
    raw = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    return raw["items"], raw["estimator"]


def _bb(f):
    vs = f["v"]
    return (min(v[0] for v in vs), min(v[1] for v in vs), min(v[2] for v in vs),
            max(v[0] for v in vs), max(v[1] for v in vs), max(v[2] for v in vs))


def _dialog(win):
    from PySide6.QtWidgets import QApplication, QComboBox
    app = QApplication.instance()
    assert win._open_preset("prairie-hip-ranch.acad")
    win._act_show_3d()
    for _ in range(5):
        app.processEvents()
    dlg = win._viewer3d_dialog
    combos = {c.currentText(): c for c in dlg.findChildren(QComboBox)}
    return dlg, combos


def _nan_count(faces):
    return sum(1 for f in faces for v in f["v"] for c in v
               if not isinstance(c, (int, float)) or not math.isfinite(c))


def test_preset_27_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 8593
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Prairie Hip Ranch", "prairie-hip-ranch.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) >= 27, names
    assert "Prairie Hip Ranch" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Prairie Hip Ranch", "prairie-hip-ranch.acad") in pairs
    assert len(pairs) >= 27


def test_preset_27_opens_unsaved_without_touching_last_file_dir(win, monkeypatch):
    calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: calls.append(a))
    assert win._open_preset("prairie-hip-ranch.acad")
    assert win._canvas.project_path is None
    assert not calls
    assert win._est_foundation.currentText() == "Footer & CMU Block"
    assert win._plan_bldg_get("roof_style_3d") == "hip"
    assert win._plan_bldg_get("roof_material") == "standing_seam"
    assert win._plan_bldg_get("siding_pick") == "vinyl_batten"
    wst = win._est_wain_state()
    assert wst["on"] is True
    assert wst["material"] == "stone_veneer"
    items, _est = _preset()
    deck = next(d for d in items if d.get("kind") == "Deck")
    assert deck["rail_material"] == "aluminum"
    assert any(d.get("kind") == "Garage" for d in items)


def test_preset_27_3d_cmu_block_standing_seam_hip_batten_stone(win):
    dlg, _combos = _dialog(win)
    try:
        assert dlg._fdn.currentData() == "crawl"
        v = dlg._view
        faces = list(v._faces)
        assert faces
        assert _nan_count(faces) == 0, "3D model has NaN / non-finite vertices"
        assert v._roof_style == "hip"
        assert v._siding_id == "batten", f"siding {v._siding_id!r} should be Board and batten"
        roofs = [f for f in faces if f.get("m") == "roof"]
        assert roofs
        assert {f.get("detail") for f in roofs} == {"standing_seam"}
        assert {f.get("pitch") for f in roofs} == {3.0}
        assert [f for f in faces if f.get("part") == "foundation_wall"], "CMU foundation wall"
        # Stone wainscot (the rich model the 3D window builds from the plan)
        built = win._build_3d_faces(win._plan_roof_style(), rich=True)[0]
        wain = [f for f in built if f.get("part") == "wainscot"]
        assert wain, "expected stone wainscot faces"
        mats = {(f.get("finish") or {}).get("wainscot_material") for f in wain} - {None}
        assert mats == {"stone_veneer"}, mats
        assert win._plan_stone_accent() in ("wainscot", "both")
    finally:
        dlg.close()


def test_preset_27_3d_framing_view_builds_clean(win):
    from PySide6.QtWidgets import QApplication, QComboBox
    app = QApplication.instance()
    dlg, _combos = _dialog(win)
    try:
        bc = next(c for c in dlg.findChildren(QComboBox) if c.findText("Framing") >= 0)
        bc.setCurrentIndex(bc.findText("Framing"))
        for _ in range(5):
            app.processEvents()
        faces = list(dlg._view._faces)
        assert faces and _nan_count(faces) == 0
        assert [f for f in faces if f.get("m") == "roof_frame"], "hip roof framing"
        assert [f for f in faces if f.get("m") == "stud"], "wall framing"
    finally:
        dlg.close()


def test_preset_27_attached_garage_ohd_at_slab_elevation(win):
    dlg, _combos = _dialog(win)
    try:
        faces = list(dlg._view._faces)
    finally:
        dlg.close()
    gz = float(viewer3d._grade_z("crawl"))
    slab = [f for f in faces if f.get("part") == "garage_slab"]
    assert slab, "attached garage on the CMU crawlspace sits on a slab-on-grade"
    slab_top = max(v[2] for f in slab for v in f["v"])
    assert slab_top == pytest.approx(gz + 4.0, abs=0.5)
    ohd = [f for f in faces if f.get("m") == "door"
           and _bb(f)[0] >= GARAGE_X0 + 20.0 and _bb(f)[3] <= GARAGE_X1 - 20.0
           and _bb(f)[1] >= GARAGE_FRONT_Y - 3.0 and _bb(f)[4] <= GARAGE_FRONT_Y + 3.0]
    assert ohd, "expected the 16 ft garage overhead door"
    bottom = min(v[2] for f in ohd for v in f["v"])
    assert bottom == pytest.approx(slab_top, abs=1.0), (
        f"OHD bottom {bottom} should meet the garage slab {slab_top}")
    tall = [f for f in faces if f.get("part") == "foundation_wall"
            and _bb(f)[0] >= GARAGE_X0 + 12.0 and _bb(f)[3] <= GARAGE_X1 + 3.0
            and _bb(f)[1] <= GARAGE_FRONT_Y + 3.0 and _bb(f)[5] > slab_top + 1.0]
    assert not tall, f"{len(tall)} tall stem wall faces under the garage OHD"
    joists = [f for f in faces if f.get("m") == "joist"
              and _bb(f)[0] >= GARAGE_X0 and _bb(f)[3] <= GARAGE_X1
              and _bb(f)[1] >= GARAGE_FRONT_Y and _bb(f)[4] <= 96.0
              and _bb(f)[5] < slab_top + 1.0]
    assert not joists, "no crawl joists under the garage slab"


def test_preset_27_rear_deck_with_aluminum_railing(win):
    dlg, _combos = _dialog(win)
    try:
        faces = list(dlg._view._faces)
    finally:
        dlg.close()
    deck = [f for f in faces if f.get("m") == "deck" and _bb(f)[1] >= DECK_Y0 - 1.0]
    assert deck, "expected the rear deck"
    assert min(_bb(f)[0] for f in deck) == pytest.approx(-144.0, abs=1.0)
    assert max(_bb(f)[3] for f in deck) == pytest.approx(144.0, abs=1.0)
    rails = [f for f in faces if f.get("m") == "rail" and _bb(f)[1] >= DECK_Y0 - 1.0]
    assert rails, "expected railing on the rear deck"
    assert {f.get("rgb") for f in rails} == {ALUMINUM_RAIL_RGB}, "rear deck railing is aluminum"
    assert viewer3d.DECK_RAIL_LOOKS["aluminum"][1] == ALUMINUM_RAIL_RGB

