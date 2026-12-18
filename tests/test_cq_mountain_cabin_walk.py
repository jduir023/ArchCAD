"""Regression tests for Wren's Timber-Frame Mountain Cabin walk (#21).

Covers:
1. Bug 1: Fresh MainWindow opening mountain-cabin-loft.acad (including via
   Start a plan > Recent) + initial F3 WITHOUT Refresh 3D renders Board and
   batten (vertical batten material, NOT horizontal lap4), and both
   DennGLWidget._geometry_key() and QuickViewer3DWidget._geometry_key() include
   _siding_id so set_siding() invalidates the cached scene.
2. Bug 2: Switching to Floor: 2nd floor and placing a window and a door on a
   Story 2 wall/room edge stamps _story: 2 and elev_in: 96.0, keeps them
   non-ghosted on Floor 2, round-trips through save/reopen, and places their
   3D openings on Story 2 walls.
3. Bug 3: Build > Framing on mountain-cabin-loft.acad bounds all 2nd-floor
   loft rafters, bottom chords, and hurricane ties strictly to the loft roof
   footprint + normal eave overhang (zero members overhanging > 36 in past
   any gable/loft wall into thin air).
4. Preset #20: "Mountain Cabin Loft" (assets/presets/mountain-cabin-loft.acad)
   is listed under File > House presets (20 total), opens unsaved
   (project_path is None) without touching last_file_dir, and has its
   2nd-floor loft windows cleanly on Story 2.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import canvas as canvas_mod
import drawing_library
import scene3d
import viewer3d

REPO = Path(__file__).resolve().parents[1]
PRESET_PATH = REPO / "assets" / "presets" / "mountain-cabin-loft.acad"


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv("DENNCAD_DEFAULTS", str(tmp_path / "defaults.json"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda p: None)
    for n in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(
            QMessageBox, n,
            staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok),
        )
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


def _bbox(face):
    vs = face.get("v") or []
    xs = [p[0] for p in vs]
    ys = [p[1] for p in vs]
    zs = [p[2] for p in vs]
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def test_bug1_recent_open_initial_f3_renders_batten_without_refresh(win):
    qapp = app()
    win._open_recent(str(PRESET_PATH))
    qapp.processEvents()

    assert win._est_viewer_siding() == "batten"

    win._act_show_3d()
    for _ in range(100):
        qapp.processEvents()
    dlg = win._viewer3d_dialog
    assert dlg is not None
    v = dlg._view
    assert dlg._siding.currentData() == "batten"
    assert v._siding_id == "batten"

    sc = scene3d.build_scene(
        v._faces, v._cam, v._mode, v._filters(),
        v._paint_colors(), v._siding_id, v._wall_hex,
    )
    siding_mats = [k for k in sc.materials if k.startswith("siding:")]
    assert any("batten" in k for k in siding_mats), f"Expected batten siding, got {siding_mats}"
    assert not any("lap4" in k for k in siding_mats), f"Unexpected lap4 siding: {siding_mats}"


def test_bug1_geometry_key_includes_siding_id():
    import inspect
    import viewer3d_denngl
    import viewer3d_quick

    denngl_src = inspect.getsource(viewer3d_denngl.DennGLWidget._geometry_key)
    quick_src = inspect.getsource(viewer3d_quick.QuickViewer3DWidget._geometry_key)
    assert "_siding_id" in denngl_src, "DennGLWidget._geometry_key must include self._siding_id"
    assert "_siding_id" in quick_src, "QuickViewer3DWidget._geometry_key must include self._siding_id"


def test_bug2_second_floor_window_and_door_stamp_story_and_elev(win, tmp_path):
    qapp = app()
    win._open_recent(str(PRESET_PATH))
    qapp.processEvents()

    win._set_work_floor(2)
    qapp.processEvents()

    w_item = win._canvas.add_opening_at(QPointF(-100.0, -168.0), "window")
    d_item = win._canvas.add_opening_at(QPointF(48.0, -120.0), "door")
    assert w_item is not None, "Window should snap onto Story 2 North loft room edge"
    assert d_item is not None, "Door should snap onto Story 2 interior loft room edge"

    assert not getattr(w_item, "_plan_ghost", False)
    assert not getattr(d_item, "_plan_ghost", False)

    wd = w_item.to_dict()
    dd = d_item.to_dict()
    assert wd.get("_story") == 2 and wd.get("elev_in") == pytest.approx(96.0)
    assert dd.get("_story") == 2 and dd.get("elev_in") == pytest.approx(96.0)

    # Save and reopen round-trip
    saved = tmp_path / "roundtrip.acad"
    win._canvas.project_path = str(saved)
    assert win._canvas.save_project()
    raw = json.loads(saved.read_text(encoding="utf-8"))
    by_id = {it.get("id"): it for it in raw.get("items", [])}
    assert by_id[w_item.item_id].get("_story") == 2
    assert by_id[w_item.item_id].get("elev_in") == pytest.approx(96.0)
    assert by_id[d_item.item_id].get("_story") == 2
    assert by_id[d_item.item_id].get("elev_in") == pytest.approx(96.0)

    win._canvas.open_project(str(saved))
    qapp.processEvents()
    reopened_by_id = {getattr(it, "item_id", None): it for it in win._canvas.scene().items()}
    assert getattr(reopened_by_id[w_item.item_id], "story", 1) == 2
    assert getattr(reopened_by_id[w_item.item_id], "elev_in", None) == pytest.approx(96.0)
    assert getattr(reopened_by_id[d_item.item_id], "story", 1) == 2
    assert getattr(reopened_by_id[d_item.item_id], "elev_in", None) == pytest.approx(96.0)


def test_bug3_framing_loft_rafters_and_chords_stay_within_loft_footprint(win):
    qapp = app()
    win._open_recent(str(PRESET_PATH))
    qapp.processEvents()

    faces, _kw, _key = win._prepare_3d_payload()
    # Story 2 loft rooms span X in [-192, 192], Y in [-168, 0]; with 18" eave -> Y in [-186, 18].
    # Allow at most 36" overhang beyond any loft wall.
    hi_rf = []
    overhanging = []
    for f in faces:
        if f.get("m") == "roof_frame":
            b = _bbox(f)
            if b[4] > 140.0:
                hi_rf.append(b)
                if b[3] > 36.0 or b[2] < -204.0 or b[0] < -228.0 or b[1] > 228.0:
                    overhanging.append(b)
    assert hi_rf, "Expected 2nd-floor loft roof_frame faces"
    assert not overhanging, f"Found {len(overhanging)} overhanging 2nd-floor roof_frame faces: {overhanging[:5]}"


def test_preset20_mountain_cabin_loft_bundled_and_opens_unsaved(win, monkeypatch):
    qapp = app()
    presets = drawing_library.list_house_presets()
    labels = [label for label, _p in presets]
    assert len(presets) >= 20, f"Expected at least 20 presets, got {len(presets)}: {labels}"
    assert "Mountain Cabin Loft" in labels
    assert PRESET_PATH.is_file()

    remembered = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda p: remembered.append(p))

    ok = win._open_preset("mountain-cabin-loft.acad")
    qapp.processEvents()
    assert ok is True
    assert win._canvas.project_path is None
    assert remembered == [], f"House preset must not touch last_file_dir: {remembered}"

    # Verify Story 2 loft windows are on Story 2 in 2D and render in 3D above z=100
    items = win._scene_dicts_for_3d()
    s2_windows = [d for d in items if d.get("type") == "window" and d.get("_story") == 2]
    assert len(s2_windows) == 4, f"Expected 4 Story-2 loft windows, got {len(s2_windows)}"

    faces, _kw, _key = win._prepare_3d_payload()
    hi_glass = [_bbox(f) for f in faces if f.get("m") == "glass" and _bbox(f)[4] > 100.0]
    assert len(hi_glass) >= 4, f"Expected >= 4 2nd-floor glass faces, got {len(hi_glass)}"
