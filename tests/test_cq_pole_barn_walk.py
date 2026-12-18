"""Regression tests for Wren's Pole Barn walk (#19) (CQ-49).

Covers:
1. Reopened pole-barn-shop.acad (Ribbed metal (Mac-D) siding, Mac-D roof, Metal
   wainscot): the FIRST View > 3D View open on the kept (pre-warmed / stealth
   primed) 3D window builds the walls with the Mac-D ribbed metal siding, not the
   default horizontal lap, without clicking Refresh 3D.
2. Same for another non-default siding (Vertical channel) on a fresh open.
3. Preset #18 "Pole Barn Shop" is listed in File > House presets (18 total),
   opens unsaved without touching last_file_dir, and its first 3D open shows
   Mac-D siding + Mac-D roof + metal wainscot.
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
PRESET_PATH = REPO / "assets" / "presets" / "pole-barn-shop.acad"
PRESET_SHA256 = "182E642E8ADB8620FD62FFD5C04E829FEACCC76F4C8654ED473853F35C8FF61F"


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
    """The one kept 3D window the live app pre-warms at idle (offscreen runs skip
    pre-warm, so create it the same way: warmup faces, default siding)."""
    from viewer3d_quick import warmup_faces
    dlg = viewer3d.Viewer3DDialog(warmup_faces(), None, renderer="quick")
    dlg._denncad_host = w
    w._viewer3d_dialog = dlg
    assert dlg._view._siding_id == viewer3d.DEFAULT_SIDING
    return dlg


def _stealth_prime(w, qapp):
    dlg = w._viewer3d_dialog
    dlg._denncad_prewarm = True            # tucked away, unseen (as after a drawing swap)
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


def _check_pole_barn_look(w, dlg):
    assert w._est_viewer_siding() == "ribbed_metal"
    assert dlg._siding.currentData() == "ribbed_metal", "3D Siding combo"
    assert dlg._view._siding_id == "ribbed_metal", (
        f"initial 3D open rendered siding {dlg._view._siding_id!r} (horizontal lap) "
        "instead of Ribbed metal (Mac-D)")
    mats = _scene_materials(dlg)
    sid_keys = [k for k in mats if k.startswith("siding:")]
    assert sid_keys and all(k.startswith("siding:ribbed_metal:") for k in sid_keys), sid_keys
    assert all(getattr(mats[k], "albedo", None) == "macdrib" for k in sid_keys), (
        "wall siding material must be the Mac-D rib map, not horizontal lap")
    assert any(k.startswith("macdroof:") for k in mats), sorted(mats)
    # Offscreen the dialog builds the non-rich face set; the Metal wainscot band
    # is checked on the plan's rich build (the DennGL / Quick model).
    assert w._plan_stone_accent() == "metal_wainscot"
    faces, *_ = w._build_3d_faces(w._plan_roof_style(), rich=True)
    wain = [f for f in faces if f.get("part") == "wainscot"]
    assert wain, "Expected metal wainscot faces"
    assert all((f.get("finish") or {}).get("wainscot_material") == "metal_panel" for f in wain)
    assert dlg._roof_mat.currentData() == "ribbed_metal"


def test_pole_barn_preset_file_bundled_verbatim():
    assert PRESET_PATH.is_file()
    assert hashlib.sha256(PRESET_PATH.read_bytes()).hexdigest().upper() == PRESET_SHA256
    est = json.loads(PRESET_PATH.read_text(encoding="utf-8"))["estimator"]
    assert est["siding_3d"]["viewer"] == "ribbed_metal"
    assert est["roof_material"] == "ribbed_metal"
    assert est["wainscot_material"] == "metal_panel"


def test_reopened_pole_barn_initial_3d_open_uses_macd_siding(win, tmp_path):
    qapp = app()
    work = tmp_path / "pole-barn-shop.acad"
    work.write_bytes(PRESET_PATH.read_bytes())
    _kept_3d_window(win)
    assert win._canvas.open_project(str(work))
    for _ in range(20):
        qapp.processEvents()
    dlg = _stealth_prime(win, qapp)
    assert dlg._siding.currentData() == "ribbed_metal"
    dlg = _first_3d_open(win, qapp)          # no Refresh 3D
    _check_pole_barn_look(win, dlg)
    # 2D Building > Siding combo matches too
    idx = win._prop_bldg_siding.currentIndex()
    assert win._prop_bldg_siding.itemData(idx) == "ribbed_metal"


def test_reopened_vertical_channel_initial_3d_open_uses_vertical_siding(win, tmp_path):
    qapp = app()
    data = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    data["estimator"]["siding_3d"] = {"viewer": "channel", "over": data["estimator"].get("siding_pick", "")}
    work = tmp_path / "pole-barn-channel.acad"
    work.write_text(json.dumps(data), encoding="utf-8")
    _kept_3d_window(win)
    assert win._canvas.open_project(str(work))
    for _ in range(20):
        qapp.processEvents()
    assert win._est_viewer_siding() == "channel"
    _stealth_prime(win, qapp)
    dlg = _first_3d_open(win, qapp)          # no Refresh 3D
    assert dlg._siding.currentData() == "channel"
    assert dlg._view._siding_id == "channel"
    mats = _scene_materials(dlg)
    sid_keys = [k for k in mats if k.startswith("siding:")]
    assert sid_keys and all(k.startswith("siding:channel:") for k in sid_keys), sid_keys
    assert all(str(getattr(mats[k], "albedo", "")).startswith("batten:7:0.7") for k in sid_keys)


def test_fresh_dialog_path_initial_3d_open_uses_macd_siding(win, tmp_path):
    """No kept window (offscreen default path): a new dialog is built by _setup."""
    qapp = app()
    work = tmp_path / "pole-barn-shop.acad"
    work.write_bytes(PRESET_PATH.read_bytes())
    assert win._canvas.open_project(str(work))
    dlg = _first_3d_open(win, qapp)
    _check_pole_barn_look(win, dlg)


def test_preset_18_pole_barn_shop_listed_opens_unsaved_and_first_3d_open(win, monkeypatch):
    qapp = app()
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) >= 18, f"Expected at least 18 bundled house presets, got {len(presets)}: {names}"
    assert "Pole Barn Shop" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Pole Barn Shop", "pole-barn-shop.acad") in pairs
    assert len(pairs) >= 18

    remember_calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: remember_calls.append((a, k)))
    _kept_3d_window(win)
    assert win._open_preset("pole-barn-shop.acad")
    for _ in range(20):
        qapp.processEvents()
    assert win._canvas.project_path is None, "Preset must open unsaved"
    assert not remember_calls, f"Opening preset must not touch last_file_dir: {remember_calls}"
    _stealth_prime(win, qapp)
    dlg = _first_3d_open(win, qapp)          # no Refresh 3D
    _check_pole_barn_look(win, dlg)
