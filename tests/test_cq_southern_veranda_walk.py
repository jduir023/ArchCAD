"""Regression tests for Wren's Two-Story Hip-Roof Southern Veranda walk (#22).

Covers:
1. Preset #21 "Southern Veranda Hip" (southern-veranda-hip.acad) is bundled
   verbatim and listed in File > House presets (21 total).
2. Opening it leaves project_path None (unsaved) and does not touch
   last_file_dir.
3. Its FIRST View > 3D View open (no Refresh 3D) renders Brick siding, the
   2-story Hip roof over the house and the separate Hip roof over the
   detached garage.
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
PRESET_PATH = REPO / "assets" / "presets" / "southern-veranda-hip.acad"
PRESET_SHA256 = "0FEBB2C93376D4CEB4C0F1976C825E11ED3CF34CBD3E0CFEA4F5D96B7D33998C"


def _bbox(face):
    vs = face.get("v") or []
    xs = [p[0] for p in vs]
    ys = [p[1] for p in vs]
    zs = [p[2] for p in vs]
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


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


def test_southern_veranda_preset_file_bundled_verbatim():
    assert PRESET_PATH.is_file()
    assert hashlib.sha256(PRESET_PATH.read_bytes()).hexdigest().upper() == PRESET_SHA256
    raw = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    est = raw["estimator"]
    assert est["siding_pick"] == "brick"
    assert est["roof_style_3d"] == "hip"
    rooms = [i for i in raw["items"] if i.get("type") == "room"]
    assert len(rooms) == 13
    assert sum(1 for r in rooms if r.get("_story") == 2) == 5
    assert ("Southern Veranda Hip", "southern-veranda-hip.acad") in drawing_library.HOUSE_PRESETS


def _check_southern_veranda_look(w, dlg):
    assert w._est_viewer_siding() == "brick"
    assert dlg._siding.currentData() == "brick", "3D Siding combo"
    assert dlg._view._siding_id == "brick", (
        f"initial 3D open rendered siding {dlg._view._siding_id!r} instead of Brick")
    mats = _scene_materials(dlg)
    sid_keys = [k for k in mats if k.startswith("siding:")]
    assert sid_keys and all("brick" in k for k in sid_keys), sid_keys
    assert not any("lap4" in k for k in sid_keys), sid_keys
    assert w._plan_roof_style() == "hip"

    faces, *_ = w._build_3d_faces(w._plan_roof_style(), rich=True)
    roof = [_bbox(f) for f in faces if str(f.get("m", "")).startswith("roof") and f.get("m") != "roof_frame"]
    assert roof, "Expected roof faces"
    # Detached garage occupies x in [192, 480]; main house x in [-408, 48].
    house_roof = [b for b in roof if b[1] <= 120.0]
    garage_roof = [b for b in roof if b[0] >= 150.0]
    assert house_roof, "Expected hip roof over the main house"
    assert garage_roof, "Expected separate hip roof over the detached garage"
    bridge = [b for b in roof if b[0] < 60.0 and b[1] > 180.0]
    assert not bridge, f"Roof faces bridge house and detached garage: {bridge[:3]}"
    # 2-story house roof sits above the 2nd story; garage roof is lower.
    assert max(b[5] for b in house_roof) > 200.0, max(b[5] for b in house_roof)

    s2_glass = [_bbox(f) for f in faces if f.get("m") == "glass" and _bbox(f)[4] > 100.0]
    assert len(s2_glass) >= 8, f"Expected Story-2 windows in 3D, got {len(s2_glass)}"


def test_preset_21_listed_opens_unsaved_and_first_3d_open(win, monkeypatch):
    qapp = app()
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) >= 21, f"Expected 21 bundled house presets, got {len(presets)}: {names}"
    assert "Southern Veranda Hip" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Southern Veranda Hip", "southern-veranda-hip.acad") in pairs
    assert len(pairs) >= 21

    remember_calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: remember_calls.append((a, k)))
    _kept_3d_window(win)
    assert win._open_preset("southern-veranda-hip.acad")
    for _ in range(20):
        qapp.processEvents()
    assert win._canvas.project_path is None, "Preset must open unsaved"
    assert not remember_calls, f"Opening preset must not touch last_file_dir: {remember_calls}"
    _stealth_prime(win, qapp)
    dlg = _first_3d_open(win, qapp)          # no Refresh 3D
    _check_southern_veranda_look(win, dlg)
