"""Regression tests for Wren's L-Shape Barndominium walk (#20) (CQ-50).

Covers:
1. Preset #19 "L-Shape Barndominium" (barndominium-lshape.acad) is bundled
   verbatim and listed in File > House presets (19 total).
2. Opening it leaves project_path None (unsaved) and does not touch
   last_file_dir.
3. Its FIRST View > 3D View open (no Refresh 3D) renders the Standing seam
   metal roof, Ribbed metal (Mac-D) vertical siding and Metal wainscot.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import canvas as canvas_mod
import drawing_library
import scene3d
import viewer3d

REPO = Path(__file__).resolve().parents[1]
PRESET_PATH = REPO / "assets" / "presets" / "barndominium-lshape.acad"
PRESET_SHA256 = "362773F114E9D4DE7056A88ADAA85551FB5EB03F57BBEE320D14DCE0DB7FFACF"


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv("DENNCAD_DEFAULTS", str(tmp_path / "defaults.json"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda p: None)
    for n in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    from mainwindow import MainWindow
    w = MainWindow()
    w.resize(1600, 900)
    w.show()
    qapp.processEvents()
    yield w
    try:
        dlg = getattr(w, "_viewer3d_dialog", None)
        if dlg is not None:
            dlg.close()
    except Exception:
        pass
    w._canvas._undo_stack.setClean()
    w._est_settings_dirty = False
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _kept_3d_window(w):
    from viewer3d_quick import warmup_faces
    dlg = viewer3d.Viewer3DDialog(warmup_faces(), None, renderer="quick")
    dlg._denncad_host = w
    w._viewer3d_dialog = dlg
    assert dlg._view._siding_id == viewer3d.DEFAULT_SIDING
    return dlg


def _stealth_prime(w, qapp):
    dlg = w._viewer3d_dialog
    dlg._denncad_prewarm = True
    w._prime_stealth_3d()
    for _ in range(20):
        qapp.processEvents()
    return dlg


def _scene_materials(dlg):
    v = dlg._view
    sc = scene3d.build_scene(v._faces, v._cam, v._mode, v._filters(),
                             v._paint_colors(), v._siding_id, v._wall_hex)
    return dict(sc.materials)


def _first_3d_open(w, qapp):
    w._act_show_3d()
    for _ in range(200):
        qapp.processEvents()
    return w._viewer3d_dialog


def _check_barndominium_look(w, dlg):
    assert w._est_viewer_siding() == "ribbed_metal"
    assert dlg._siding.currentData() == "ribbed_metal", "3D Siding combo"
    assert dlg._view._siding_id == "ribbed_metal", (
        f"initial 3D open rendered siding {dlg._view._siding_id!r} "
        "instead of Ribbed metal (Mac-D)")
    mats = _scene_materials(dlg)
    sid_keys = [k for k in mats if k.startswith("siding:")]
    assert sid_keys and all(k.startswith("siding:ribbed_metal:") for k in sid_keys), sid_keys
    assert all(getattr(mats[k], "albedo", None) == "macdrib" for k in sid_keys), (
        "wall siding material must be the Mac-D rib map")
    assert dlg._roof_mat.currentData() == "standing_seam"
    assert any(k.startswith("standingseam:") for k in mats), sorted(mats)
    assert not any(k.startswith("macdroof:") for k in mats), sorted(mats)
    assert w._plan_stone_accent() == "metal_wainscot"
    faces, *_ = w._build_3d_faces(w._plan_roof_style(), rich=True)
    wain = [f for f in faces if f.get("part") == "wainscot"]
    assert wain, "Expected metal wainscot faces"
    assert all((f.get("finish") or {}).get("wainscot_material") == "metal_panel" for f in wain)


def test_barndominium_lshape_preset_file_bundled_verbatim():
    assert PRESET_PATH.is_file()
    assert hashlib.sha256(PRESET_PATH.read_bytes()).hexdigest().upper() == PRESET_SHA256
    est = json.loads(PRESET_PATH.read_text(encoding="utf-8"))["estimator"]
    assert est["siding_3d"]["viewer"] == "ribbed_metal"
    assert est["roof_material"] == "standing_seam"
    assert est["wainscot_material"] == "metal_panel"
    assert ("L-Shape Barndominium", "barndominium-lshape.acad") in drawing_library.HOUSE_PRESETS


def test_preset_19_listed_opens_unsaved_and_first_3d_open(win, monkeypatch):
    qapp = app()
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) >= 19, f"Expected 19 bundled house presets, got {len(presets)}: {names}"
    assert "L-Shape Barndominium" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("L-Shape Barndominium", "barndominium-lshape.acad") in pairs
    assert len(pairs) >= 19

    remember_calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: remember_calls.append((a, k)))
    _kept_3d_window(win)
    assert win._open_preset("barndominium-lshape.acad")
    for _ in range(20):
        qapp.processEvents()
    assert win._canvas.project_path is None, "Preset must open unsaved"
    assert not remember_calls, f"Opening preset must not touch last_file_dir: {remember_calls}"
    _stealth_prime(win, qapp)
    dlg = _first_3d_open(win, qapp)          # no Refresh 3D
    _check_barndominium_look(win, dlg)


def test_reopened_barndominium_initial_3d_open(win, tmp_path):
    qapp = app()
    work = tmp_path / "barndominium-lshape.acad"
    work.write_bytes(PRESET_PATH.read_bytes())
    _kept_3d_window(win)
    assert win._canvas.open_project(str(work))
    for _ in range(20):
        qapp.processEvents()
    _stealth_prime(win, qapp)
    dlg = _first_3d_open(win, qapp)          # no Refresh 3D
    _check_barndominium_look(win, dlg)
