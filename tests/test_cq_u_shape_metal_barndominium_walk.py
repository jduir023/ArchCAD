"""Regression tests for Wren Walk #56 - U-Shape Metal Barndominium (Batch 54).

Covers:
1. Preset #55 (U-Shape Metal Barndominium) bundled byte-identically, registered
   in drawing_library.py, 55 total presets, clean load with title
   "DennCad  -  u-shape-metal-barndominium.acad" and no " *" unsaved marker.
2. Plan content: 3-wing U-shape (60' x 20' central living wing at the back,
   18' x 20' west bedroom wing, 20' x 22' east shop/garage wing with 16'
   overhead door), 22' x 16' central courtyard Deck, and 3 manual 5/12 Gable
   roof sections (ridge "x" central, ridge "y" west & east wings).
3. 3D Furnished and Framing build cleanly: three 5/12 gable roofs, the central
   ridge running along x (E-W), the wing ridges running along y (front-to-back);
   roof framing over all three wings; courtyard deck present.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PRESET_NAME = "u-shape-metal-barndominium.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
SOURCE_PATH = Path(r"C:\Users\Jduir\wren-walk\denncad-preset-drawings") / PRESET_NAME
EXPECTED_SHA = "4a4e915c531a92e92c32ed2597973ec41fe4cf0dbe42ce84ce529b6d347acaeb"


def _load_preset():
    return json.loads(PRESET_PATH.read_text(encoding="utf-8"))


def _window():
    """Fresh MainWindow per test; nothing kept in module globals so
    tests/conftest.py's per-test top-level reaper closes it cleanly."""
    from tests._offscreen import app
    app()
    from mainwindow import MainWindow

    return MainWindow()


def _open_faces():
    w = _window()
    assert w._canvas.open_project(str(PRESET_PATH))
    return w, w._build_3d_faces("", rich=True)[0]


def _bbox(face):
    vs = face.get("v", ())
    return (min(p[0] for p in vs), max(p[0] for p in vs),
            min(p[1] for p in vs), max(p[1] for p in vs),
            min(p[2] for p in vs), max(p[2] for p in vs))


# -- 1. Preset #55 bundled & registered, clean load ----------------------------

def test_preset55_bundled_registered_and_clean_load():
    import drawing_library

    assert PRESET_PATH.is_file(), f"Missing {PRESET_PATH}"
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == 5607
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA
    if SOURCE_PATH.is_file():
        assert SOURCE_PATH.read_bytes() == raw, "Bundled preset differs from Wren's saved drawing"

    assert ("U-Shape Metal Barndominium", PRESET_NAME) in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [p.name for _lbl, p in presets]
    assert PRESET_NAME in names
    assert len(presets) == 56, f"Expected 56 presets, got {len(presets)}: {names}"
    assert drawing_library.house_preset_path(PRESET_NAME) == PRESET_PATH
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 56

    w = _window()
    assert w._canvas.open_project(str(PRESET_PATH))
    w._sync_title()
    title = w.windowTitle()
    assert PRESET_NAME in title, title
    assert "Untitled" not in title, title
    assert not title.rstrip().endswith("*"), f"Dirty flag on clean preset load: {title!r}"
    assert not w._document_is_dirty()


# -- 2. Plan: 3-wing U-shape, courtyard deck, 3 manual 5/12 gables -------------

def test_preset55_plan_wings_courtyard_and_roof_sections():
    data = _load_preset()
    items = data["items"]
    rooms = [it for it in items if it.get("type") == "room"]
    roofs = [it for it in items if it.get("type") == "roof"]

    built = [r for r in rooms if r.get("kind") != "Deck"]
    assert len(built) == 3, "Expected 3 wings"
    central = [r for r in built if r["w"] == 720.0 and r["h"] == 240.0]
    west = [r for r in built if r["w"] == 216.0 and r["h"] == 240.0]
    east = [r for r in built if r["w"] == 240.0 and r["h"] == 264.0]
    assert len(central) == 1 and len(west) == 1 and len(east) == 1
    central, west, east = central[0], west[0], east[0]
    assert all(not r.get("_story") for r in built), "All wings should be single story"
    # Wings project forward (+y) from the central wing's front wall, flush at the outer sides.
    assert west["y"] == central["y"] + central["h"]
    assert east["y"] == central["y"] + central["h"]
    assert west["x"] == central["x"]
    assert east["x"] + east["w"] == central["x"] + central["w"]
    assert west["x"] + west["w"] < east["x"], "Wings should leave a courtyard between them"

    decks = [r for r in rooms if r.get("kind") == "Deck"]
    assert len(decks) == 1
    deck = decks[0]
    assert (deck["w"], deck["h"]) == (264.0, 192.0), "Courtyard deck should be 22' x 16'"
    assert deck["x"] == west["x"] + west["w"] and deck["x"] + deck["w"] == east["x"]
    assert deck["y"] == central["y"] + central["h"]

    assert len(roofs) == 3
    got = sorted((r["roof_style"], float(r["pitch"]), r.get("ridge"), r.get("_story"),
                  r["x"], r["y"], r["w"], r["h"]) for r in roofs)
    assert got == sorted([
        ("gable", 5.0, "x", None, -360.0, -228.0, 720.0, 240.0),
        ("gable", 5.0, "y", None, -360.0, 12.0, 216.0, 240.0),
        ("gable", 5.0, "y", None, 120.0, 12.0, 240.0, 264.0),
    ])
    overhead = [it for it in items if it.get("type") == "door" and it.get("door_style") == "overhead"]
    assert len(overhead) == 1 and overhead[0]["width"] == 192.0, "16' overhead door missing"
    est = data.get("estimator") or {}
    assert est.get("roof_material") == "ribbed_metal"
    assert (est.get("siding_3d") or {}).get("viewer") == "ribbed_metal"


# -- 3. 3D Furnished + Framing build cleanly ----------------------------------

def _ridge_runs_along(f, axis):
    """Check a gable slope's high edge is level and runs along the given axis."""
    b = _bbox(f)
    hi = [q for q in f["v"] if abs(q[2] - b[5]) < 0.5]
    if axis == "x":
        return max(q[0] for q in hi) - min(q[0] for q in hi) > max(q[1] for q in hi) - min(q[1] for q in hi)
    return max(q[1] for q in hi) - min(q[1] for q in hi) > max(q[0] for q in hi) - min(q[0] for q in hi)


def test_u_shape_3d_furnished_and_framing_build_cleanly():
    from scene3d import build_scene

    _w, faces = _open_faces()
    assert len(faces) > 3000
    for f in faces:
        for p in f.get("v", ()):
            assert all(c == c and abs(c) < 1e6 for c in p), f"Bad vertex in {f.get('m')}: {p}"

    roof = [f for f in faces if f.get("m") == "roof" and f.get("v")]
    assert len(roof) == 6, f"Expected 3 gables x 2 slopes, got {len(roof)}"
    assert all(f.get("pitch") == 5.0 for f in roof), [f.get("pitch") for f in roof]

    central = [f for f in roof if _bbox(f)[3] <= 31.0 and _bbox(f)[1] - _bbox(f)[0] > 600.0]
    west = [f for f in roof if _bbox(f)[1] <= -120.0 and _bbox(f)[3] > 200.0]
    east = [f for f in roof if _bbox(f)[0] >= 100.0 and _bbox(f)[3] > 200.0]
    assert len(central) == 2 and len(west) == 2 and len(east) == 2, (len(central), len(west), len(east))

    for f in central:
        assert _ridge_runs_along(f, "x"), f"Central ridge should run along x: {_bbox(f)}"
        b = _bbox(f)
        assert (b[5] - b[4]) / (b[3] - b[2]) * 12.0 == pytest.approx(5.0, abs=0.15), b
    for f in west + east:
        assert _ridge_runs_along(f, "y"), f"Wing ridge should run along y: {_bbox(f)}"
        b = _bbox(f)
        assert (b[5] - b[4]) / (b[1] - b[0]) * 12.0 == pytest.approx(5.0, abs=0.15), b
    # Wing ridges at the wing centre lines (x = -252 west, x = 240 east).
    assert all(abs(_bbox(f)[0] + 252.0) < 1.0 or abs(_bbox(f)[1] + 252.0) < 1.0 for f in west)
    assert all(abs(_bbox(f)[0] - 240.0) < 1.0 or abs(_bbox(f)[1] - 240.0) < 1.0 for f in east)

    assert any(f.get("m") == "deck" and f.get("v")
               and -144.0 <= _bbox(f)[0] and _bbox(f)[1] <= 120.0 and _bbox(f)[2] >= 12.0
               for f in faces), "Courtyard deck missing"

    frame = [f for f in faces if f.get("m") == "roof_frame" and f.get("v")]
    assert frame, "No roof framing built"
    central_fr = [f for f in frame if _bbox(f)[3] <= 30.0]
    west_fr = [f for f in frame if _bbox(f)[1] <= -130.0 and _bbox(f)[2] >= -10.0]
    east_fr = [f for f in frame if _bbox(f)[0] >= 100.0 and _bbox(f)[2] >= -10.0]
    assert len(central_fr) > 100, len(central_fr)
    assert len(west_fr) > 50, len(west_fr)
    assert len(east_fr) > 50, len(east_fr)

    furnished = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True})
    assert any(m.part == "roof" for m in furnished.meshes), "Furnished scene has no roof"
    framing = build_scene(faces, None, "exterior", {"stage": "framing", "style": "shaded", "framing": True})
    assert any(m.part == "roof_frame" for m in framing.meshes), "Framing scene has no roof framing"
