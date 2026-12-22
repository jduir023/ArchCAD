"""Regression tests for Wren Walk #58 - Pole Barn Double Lean-To (Batch 56).

Covers:
1. Preset #57 (Pole Barn Double Lean-To) bundled byte-identically, registered in
   drawing_library.py, 57 total presets, clean load without the " *" unsaved marker.
2. Saved layout: 32' x 48' main pole barn with a 5/12 Gable (ridge "y"), dual
   12' x 48' west & east deck lean-tos, each with an outward-sloping 3/12 Shed
   (west slope_dir=1, east slope_dir=3).
3. 3D Furnished + Framing build cleanly; both lean-to shed roofs slope outward
   (away from the barn) and their high (barn-side) edges tie in at or below the
   main 96" wall plate; Framing lean-to rafters follow the same slope.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PRESET_NAME = "pole-barn-double-leanto.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
SOURCE_PATH = Path(r"C:\Users\Jduir\wren-walk\denncad-preset-drawings") / PRESET_NAME
EXPECTED_SHA = "8926041f1860a9ba6438c8a2b86465d50ad81cc969be24486bc288cbf6b53c42"

MAIN_X0, MAIN_X1 = -192.0, 192.0      # 32' wide
MAIN_Y0, MAIN_Y1 = -288.0, 288.0      # 48' long
LEAN_W = 144.0                        # 12' lean-to
MAIN_PLATE = 96.0


def _window():
    """Fresh MainWindow per test; nothing kept in module globals so
    tests/conftest.py's per-test top-level reaper closes it cleanly."""
    from tests._offscreen import app
    app()
    from mainwindow import MainWindow

    return MainWindow()


def _open_faces():
    w = _window()
    assert w._open_preset(PRESET_NAME), PRESET_NAME
    return w, w._build_3d_faces("", rich=True)[0]


def _bbox(face):
    vs = face.get("v", ())
    return (min(p[0] for p in vs), max(p[0] for p in vs),
            min(p[1] for p in vs), max(p[1] for p in vs),
            min(p[2] for p in vs), max(p[2] for p in vs))


# -- 1. Preset #57 bundled & registered, clean load ----------------------------

def test_preset57_bundled_registered_and_clean_load():
    import drawing_library

    assert PRESET_PATH.is_file(), f"Missing {PRESET_PATH}"
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == 4595
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA
    if SOURCE_PATH.is_file():
        assert SOURCE_PATH.read_bytes() == raw, "Bundled preset differs from Wren's saved drawing"

    assert ("Pole Barn Double Lean-To", PRESET_NAME) in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [p.name for _lbl, p in presets]
    assert PRESET_NAME in names
    assert len(presets) == 57, f"Expected 57 presets, got {len(presets)}: {names}"
    assert drawing_library.house_preset_path(PRESET_NAME) == PRESET_PATH
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 57

    w = _window()
    assert w._canvas.open_project(str(PRESET_PATH))
    w._sync_title()
    title = w.windowTitle()
    assert PRESET_NAME in title, title
    assert "Untitled" not in title, title
    assert not title.rstrip().endswith("*"), f"Dirty flag on clean preset load: {title!r}"
    assert not w._document_is_dirty()


# -- 2. Saved layout ----------------------------------------------------------

def test_preset57_saved_layout():
    data = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    assert len(data["items"]) == 13

    rooms = [it for it in data["items"] if it.get("type") == "room"]
    main = [r for r in rooms if r.get("kind") != "Deck"]
    decks = [r for r in rooms if r.get("kind") == "Deck"]
    assert len(main) == 1 and len(decks) == 2
    m = main[0]
    assert (m["x"], m["y"], m["w"], m["h"]) == (MAIN_X0, MAIN_Y0, 384.0, 576.0)
    assert sorted((d["x"], d["y"], d["w"], d["h"]) for d in decks) == [
        (-336.0, MAIN_Y0, LEAN_W, 576.0), (MAIN_X1, MAIN_Y0, LEAN_W, 576.0)]

    roofs = [it for it in data["items"] if it.get("type") == "roof"]
    gables = [r for r in roofs if r.get("roof_style") == "gable"]
    sheds = [r for r in roofs if r.get("roof_style") == "shed"]
    assert len(gables) == 1 and len(sheds) == 2
    g = gables[0]
    assert (g["x"], g["y"], g["w"], g["h"]) == (MAIN_X0, MAIN_Y0, 384.0, 576.0)
    assert float(g["pitch"]) == 5.0 and g.get("ridge") == "y"
    by_x = {s["x"]: s for s in sheds}
    assert set(by_x) == {-336.0, MAIN_X1}
    west, east = by_x[-336.0], by_x[MAIN_X1]
    for s in sheds:
        assert (s["w"], s["h"]) == (LEAN_W, 576.0) and float(s["pitch"]) == 3.0
    assert west.get("slope_dir") == 1, "West lean-to shed should slope outward (west)"
    assert east.get("slope_dir") == 3, "East lean-to shed should slope outward (east)"

    doors = [it for it in data["items"] if it.get("type") == "door"
             and it.get("door_style") == "overhead"]
    assert sorted(d["width"] for d in doors) == [144.0, 192.0]   # 12' north, 16' south


# -- 3. 3D Furnished + Framing: lean-to tie-ins --------------------------------

def test_double_leanto_sheds_tie_in_at_or_below_main_plate():
    from scene3d import build_scene

    _w, faces = _open_faces()
    roof = [f for f in faces if f.get("m") == "roof" and f.get("v")]

    main = [f for f in roof if f.get("pitch") == 5.0]
    assert len(main) == 2, "Main 5/12 gable roof planes missing"
    assert max(_bbox(f)[5] for f in main) == pytest.approx(MAIN_PLATE + 192.0 * 5.0 / 12.0, abs=0.5)
    gable_ends = [f for f in faces if f.get("m") == "gable" and f.get("v")
                  and _bbox(f)[0] == pytest.approx(MAIN_X0) and _bbox(f)[1] == pytest.approx(MAIN_X1)]
    assert len(gable_ends) == 2, "Main gable end walls missing"
    assert all(_bbox(f)[4] == pytest.approx(MAIN_PLATE, abs=0.5) for f in gable_ends)

    west = [f for f in roof if _bbox(f)[1] <= MAIN_X0 + 0.5]
    east = [f for f in roof if _bbox(f)[0] >= MAIN_X1 - 0.5]
    assert len(west) == 1, f"West lean-to shed roof missing: {len(west)}"
    assert len(east) == 1, f"East lean-to shed roof missing: {len(east)}"

    for side, face, wall_x in (("west", west[0], MAIN_X0), ("east", east[0], MAIN_X1)):
        b = _bbox(face)
        # Barn-side (high) edge at the main wall; outer edge at the lean-to outside.
        high_z = max(p[2] for p in face["v"] if abs(p[0] - wall_x) <= 0.5)
        outer_x = b[0] if side == "west" else b[1]
        outer_z = max(p[2] for p in face["v"] if abs(p[0] - outer_x) <= 0.5)
        assert high_z <= MAIN_PLATE + 0.5, f"{side} lean-to high edge {high_z} rises above main plate"
        assert high_z == pytest.approx(90.0, abs=0.5), (side, high_z)
        assert outer_z < high_z - 1.0, f"{side} lean-to shed does not slope outward"
        # Saved 3/12 pitch kept across the section (including overhangs).
        assert (b[5] - b[4]) / (b[1] - b[0]) * 12.0 == pytest.approx(3.0, abs=0.1), (side, b)

        # Barn-side closing wall of the lean-to also tops out at or below the plate.
        closing = [f for f in faces if f.get("m") == "gable" and f.get("v")
                   and abs(_bbox(f)[0] - wall_x) < 0.5 and abs(_bbox(f)[1] - wall_x) < 0.5]
        assert closing, f"{side} lean-to closing wall missing"
        assert max(_bbox(f)[5] for f in closing) <= MAIN_PLATE + 0.5

    # Outer support posts + header beams on both lean-tos.
    posts = [f for f in faces if f.get("m") == "cover_frame" and f.get("v")]
    assert any(_bbox(f)[1] <= -300.0 for f in posts), "West lean-to outer posts missing"
    assert any(_bbox(f)[0] >= 300.0 for f in posts), "East lean-to outer posts missing"

    # Framing: lean-to rafters run along x, top at/below the main plate, sloping outward.
    raf = [f for f in faces if f.get("m") == "roof_frame" and f.get("v")]
    for side, wall_x, sel in (
            ("west", MAIN_X0, lambda b: b[1] <= MAIN_X0 + 0.5),
            ("east", MAIN_X1, lambda b: b[0] >= MAIN_X1 - 0.5)):
        lr = [f for f in raf if sel(_bbox(f)) and _bbox(f)[1] - _bbox(f)[0] > 120.0
              and _bbox(f)[3] - _bbox(f)[2] < 4.0]
        assert len(lr) >= 6, f"{side} lean-to framing rafters missing: {len(lr)}"
        assert max(_bbox(f)[5] for f in lr) <= MAIN_PLATE + 0.5
        for f in lr:
            inner = [p[2] for p in f["v"] if abs(p[0] - wall_x) <= 2.0]
            outer_edge = min(p[0] for p in f["v"]) if side == "west" else max(p[0] for p in f["v"])
            outer = [p[2] for p in f["v"] if abs(p[0] - outer_edge) <= 2.0]
            if inner and outer:
                assert min(inner) >= max(outer) - 0.5, f"{side} lean-to rafter not sloping outward"

    furnished = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True})
    assert any(m.part == "roof" for m in furnished.meshes)
    framing = build_scene(faces, None, "exterior", {"stage": "framing", "style": "shaded", "framing": True})
    assert any(m.part == "roof_frame" for m in framing.meshes)
