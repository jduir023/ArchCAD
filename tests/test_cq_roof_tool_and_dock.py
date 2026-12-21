"""Batch 46 tests:
1. Preset #47 (Pole Barn Horse Stable) bundled verbatim, 47 total presets.
2. Undockable & redockable left Elements panel (docked -> floating -> redocked).
3. Full Roof Sections tool: 8 presets in left panel, placement, resize handles,
   90-deg rotation, optional snap-to toggle (ON vs OFF), right-panel + on-drawing
   pitch sync, .acad save/load round-trip, 3D Furnished & Framing for all 8 shapes
   plus multi-section L/T with valley triangle & differing pitches/heights, and
   100% auto-roof fallback when 0 manual roof sections exist.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication

import drawing_library
import viewer3d
from canvas import TOOL_ROOF, TOOL_SELECT
from items import RoofItem, RoomItem
from mainwindow import MainWindow
from resize_handles import RectAdapter
from roof_sections import ROOF_SECTION_KEYS, ROOF_SECTION_PRESETS, snap_roof_point

REPO = pathlib.Path(__file__).resolve().parent.parent
PRESET_47_NAME = "pole-barn-horse-stable.acad"
PRESET_47_SIZE = 5780
PRESET_47_SHA256 = "834aea3e850f4ad43054f0ffa1b26c277a0c6051d6595125960464f868efaddb"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app):
    w = MainWindow()
    w.resize(1400, 900)
    yield w
    w.close()


# ── 1. Preset #47 & 47 total presets ──────────────────────────────────────────

def test_preset_47_bundled_verbatim_and_listed():
    p = REPO / "assets" / "presets" / PRESET_47_NAME
    assert p.is_file(), f"Missing {p}"
    raw = p.read_bytes()
    assert len(raw) == PRESET_47_SIZE
    assert hashlib.sha256(raw).hexdigest() == PRESET_47_SHA256

    presets = drawing_library.list_house_presets(REPO)
    names = [name for name, _path in presets]
    assert len(presets) == 54, f"Expected 54 presets, got {len(presets)}: {names}"
    assert "Pole Barn Horse Stable" in names
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 54


# ── 2. Undockable & redockable left panel ─────────────────────────────────────

def test_left_elements_panel_undock_and_redock(win):
    dock = win._elements_dock
    assert dock is not None
    assert dock.objectName() == "elements_dock"
    assert not dock.isFloating()
    assert win.dockWidgetArea(dock) == Qt.DockWidgetArea.LeftDockWidgetArea
    # Tools accessible while docked
    assert len(win._roof_section_btns) == 8
    assert win._chk_roof_snap.isChecked()
    assert win._fixture_panel is not None

    # Undock via dock.undock() (same path as title-bar Undock button)
    dock.undock()
    assert dock.isFloating()
    assert dock.maximumWidth() >= 1000000  # freely resizable while floating
    # Panel tools remain accessible while floating
    win._roof_section_btns["hip"].click()
    assert win._canvas._tool == TOOL_ROOF
    assert win._canvas._roof_style == "hip"

    # Redock back to LeftDockWidgetArea
    dock.redock()
    assert not dock.isFloating()
    assert win.dockWidgetArea(dock) == Qt.DockWidgetArea.LeftDockWidgetArea
    assert dock.maximumWidth() == 240

    # View menu action toggles float cleanly
    win._act_elements_float.trigger()
    assert dock.isFloating()
    win._act_elements_float.trigger()
    assert not dock.isFloating()


# ── 3. All 8 presets, placement, resize handles, rotate 90° ──────────────────

def test_all_8_roof_section_presets_and_rotate(win):
    assert len(ROOF_SECTION_PRESETS) == 8
    expected = {
        "gable", "hip", "shed", "valley_triangle",
        "gambrel", "mansard", "dutch_gable", "flat",
    }
    assert set(ROOF_SECTION_KEYS) == expected
    assert set(win._roof_section_btns.keys()) == expected

    for key in ROOF_SECTION_KEYS:
        win._roof_section_btns[key].click()
        assert win._canvas._tool == TOOL_ROOF
        assert win._canvas._roof_style == key
        assert win._roof_section_btns[key].isChecked()

    # Place a shed roof section, resize via RectAdapter, rotate 90°
    sc = win._canvas.scene()
    rf = RoofItem(144.0, 120.0, 6.0)
    rf.roof_style = "shed"
    rf.setPos(0.0, 0.0)
    sc.addItem(rf)
    rf.setSelected(True)

    # Resize right edge via handle 3
    win._canvas.roof_snap_enabled = False
    ad = RectAdapter(rf, "roof")
    ad.resize(3, QPointF(180.0, 60.0), canvas=win._canvas)
    assert abs(rf.rect().width() - 180.0) < 0.01

    # Rotate 90° via R / _rotate_selection (4 steps cycles slope_dir 0->1->2->3->0)
    assert rf.slope_dir == 0
    win._canvas._rotate_selection(90.0)
    assert rf.slope_dir == 1
    assert rf.ridge == "x"
    win._canvas._rotate_selection(90.0)
    assert rf.slope_dir == 2
    assert rf.ridge == "y"
    # Undo restores previous rotation
    win._canvas._undo_stack.undo()
    assert rf.slope_dir == 1


# ── 4. Optional snap-to toggle (ON vs OFF) ────────────────────────────────────

def test_roof_snap_toggle_on_and_off(win):
    sc = win._canvas.scene()
    # Add a room at x=[0, 240], y=[0, 192]
    rm = RoomItem(240.0, 192.0)
    rm.setPos(0.0, 0.0)
    sc.addItem(rm)

    # Default: snap ON
    assert win._chk_roof_snap.isChecked()
    assert win._canvas.roof_snap_enabled is True

    # Point 4" away from room edge x=240, y=192 snaps cleanly to (240, 192)
    snapped = snap_roof_point(QPointF(236.0, 188.0), sc, tol_in=9.0)
    assert abs(snapped.x() - 240.0) < 1e-6
    assert abs(snapped.y() - 192.0) < 1e-6

    # Resize handle with snap ON snaps right edge from 236 -> 240
    rf = RoofItem(120.0, 120.0, 6.0)
    rf.roof_style = "gable"
    rf.setPos(0.0, 0.0)
    sc.addItem(rf)
    ad = RectAdapter(rf, "roof")
    ad.resize(3, QPointF(236.0, 60.0), canvas=win._canvas)
    assert abs(rf.rect().width() - 240.0) < 1e-6

    # Toggle snap OFF -> exact same 235.3" drag does NOT snap to 240 or grid!
    win._chk_roof_snap.setChecked(False)
    assert win._canvas.roof_snap_enabled is False
    ad.resize(3, QPointF(235.3, 60.0), canvas=win._canvas)
    assert abs(rf.rect().width() - 235.3) < 1e-6


# ── 5. Right-panel AND On-drawing pitch sync ──────────────────────────────────

def test_pitch_sync_between_right_panel_and_on_drawing_input(win):
    sc = win._canvas.scene()
    rf = RoofItem(192.0, 144.0, 6.0)
    rf.roof_style = "gable"
    rf.setPos(24.0, 24.0)
    sc.addItem(rf)
    rf.setSelected(True)
    win._on_selection_changed([rf])

    assert not win._roof_pitch_overlay.isHidden()
    assert abs(win._prop_roof_pitch_spin.value() - 6.0) < 1e-6
    assert abs(win._roof_overlay_pitch.value() - 6.0) < 1e-6

    # Edit pitch in Right Properties panel -> updates RoofItem & On-Drawing overlay
    win._prop_roof_pitch_spin.setValue(9.0)
    assert abs(float(rf.pitch) - 9.0) < 1e-6
    assert abs(win._roof_overlay_pitch.value() - 9.0) < 1e-6

    # Edit fractional pitch in On-Drawing overlay -> updates RoofItem & Right panel
    win._roof_overlay_pitch.setValue(5.5)
    assert abs(float(rf.pitch) - 5.5) < 1e-6
    assert abs(win._prop_roof_pitch_spin.value() - 5.5) < 1e-6

    # Deselect hides on-drawing overlay
    rf.setSelected(False)
    win._on_selection_changed([])
    assert win._roof_pitch_overlay.isHidden()


# ── 6. .acad save / load round-trip ───────────────────────────────────────────

def test_roof_sections_acad_roundtrip(tmp_path):
    items = []
    for idx, key in enumerate(ROOF_SECTION_KEYS):
        rf = RoofItem(144.0, 120.0, 5.5 if key != "flat" else 0.5)
        rf.roof_style = key
        rf.slope_dir = idx % 4
        rf.ridge = "x" if idx % 2 else "y"
        rf.plate_in = 108.0
        rf.overhang_in = 16.0
        rf.story = 1
        rf.setPos(idx * 160.0, 0.0)
        items.append(rf)

    acad = tmp_path / "roof_sections_test.acad"
    payload = {"version": 3, "items": [it.to_dict() for it in items]}
    acad.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    loaded = json.loads(acad.read_text(encoding="utf-8"))
    restored = [RoofItem.from_dict(d) for d in loaded["items"]]
    assert len(restored) == 8
    for orig, got in zip(items, restored):
        assert got.roof_style == orig.roof_style
        assert abs(float(got.pitch) - float(orig.pitch)) < 1e-6
        assert got.slope_dir == orig.slope_dir
        assert got.ridge == orig.ridge
        assert got.plate_in == orig.plate_in
        assert got.overhang_in == orig.overhang_in
        assert got.story == orig.story
        assert abs(got.rect().width() - orig.rect().width()) < 1e-6
        assert abs(got.rect().height() - orig.rect().height()) < 1e-6


# ── 7. 3D Furnished & Framing for all 8 shapes + multi-section L/T joints ─────

@pytest.mark.parametrize("style", ROOF_SECTION_KEYS)
def test_3d_furnished_and_framing_every_shape(style):
    room = {
        "type": "room", "id": "r1", "x": 0.0, "y": 0.0, "w": 240.0, "h": 192.0,
        "label": "Main", "_story": 1,
    }
    roof = {
        "type": "roof", "id": "rf1", "x": 0.0, "y": 0.0, "w": 240.0, "h": 192.0,
        "pitch": 6 if style != "flat" else 1, "ridge": "y", "_story": 1,
        "roof_style": style, "slope_dir": 1, "overhang_in": 12.0,
    }
    faces = viewer3d.build_model([room, roof], wall_height_in=96.0, roof_pitch=6,
                                  include_roof=True, roof_style="gable")
    roof_faces = [f for f in faces if f.get("m") == "roof"]
    assert len(roof_faces) >= 1, f"No roof faces generated for {style}"
    for f in roof_faces:
        assert len(f["v"]) >= 3
    frame_faces = [f for f in faces if f.get("m") == "roof_frame"]
    assert len(frame_faces) >= 1, f"No framing generated for {style}"


def test_3d_multi_section_l_shape_with_valley_triangle_and_different_pitches():
    items = [
        {"type": "room", "id": "r1", "x": 0.0, "y": 0.0, "w": 360.0, "h": 192.0, "label": "Main", "_story": 1},
        {"type": "room", "id": "r2", "x": 0.0, "y": 192.0, "w": 168.0, "h": 144.0, "label": "Wing", "_story": 1},
        # Main gable 8/12 at 108" plate
        {"type": "roof", "id": "rf1", "x": 0.0, "y": 0.0, "w": 360.0, "h": 192.0,
         "pitch": 8, "ridge": "x", "plate_in": 108.0, "_story": 1, "roof_style": "gable"},
        # Lower wing gable 5/12 at 96" plate
        {"type": "roof", "id": "rf2", "x": 0.0, "y": 192.0, "w": 168.0, "h": 144.0,
         "pitch": 5, "ridge": "y", "plate_in": 96.0, "_story": 1, "roof_style": "gable"},
        # Valley triangle tying the corner intersection
        {"type": "roof", "id": "rf3", "x": 168.0, "y": 192.0, "w": 72.0, "h": 72.0,
         "pitch": 6, "plate_in": 96.0, "_story": 1, "roof_style": "valley_triangle", "slope_dir": 0},
    ]
    faces = viewer3d.build_model(items, wall_height_in=96.0, roof_pitch=6,
                                  include_roof=True, roof_style="gable")
    roof_faces = [f for f in faces if f.get("m") == "roof"]
    step_walls = [f for f in faces if f.get("part") == "step_wall"]
    valley_ties = [f for f in faces if f.get("part") in ("valley_tie", "valley_cap")]
    frame_faces = [f for f in faces if f.get("m") == "roof_frame"]

    assert len(roof_faces) >= 4
    assert len(step_walls) >= 1, "Expected step_wall infill where plates differ (108 vs 96)"
    assert len(valley_ties) >= 1, "Expected valley_tie / valley_cap along section intersection"
    assert len(frame_faces) >= 10


# ── 8. Auto-roof fallback when 0 manual roof sections exist ───────────────────

def test_auto_roof_fallback_unchanged_when_no_manual_roofs():
    room = {
        "type": "room", "id": "r1", "x": 0.0, "y": 0.0, "w": 288.0, "h": 240.0,
        "label": "House", "_story": 1,
    }
    faces = viewer3d.build_model([room], wall_height_in=96.0, roof_pitch=6,
                                  include_roof=True, roof_style="gable")
    roof_faces = [f for f in faces if f.get("m") == "roof"]
    assert len(roof_faces) >= 2
    assert not any(f.get("part") == "valley_triangle" for f in faces)
    assert not any(f.get("part") == "step_wall" for f in faces)
