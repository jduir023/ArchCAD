"""Regression tests for Wren Walk #55 - Georgian Brick Manor (Batch 53).

Covers:
1. Preset #54 (Georgian Brick Manor) bundled byte-identically, registered in
   drawing_library.py, 54 total presets, clean load with title
   "DennCad  -  georgian-brick-manor.acad" and no " *" unsaved marker.
2. Plan content: 2-story 44' x 31' main block, symmetrical 1-story 15' x 23'
   east & west wings, centered 12' x 6' front portico deck, and 4 manual roof
   sections (Story-2 8/12 Hip, two 6/12 Hips, 5/12 front-facing Gable).
3. 3D Furnished and Framing build cleanly: main Story-2 hip with 4 slopes at
   8/12, each wing its own 4-slope 6/12 hip at Story-1 height, the portico a
   5/12 gable with its ridge front-to-back (along y); roof framing over the
   main block, both wings and the portico.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PRESET_NAME = "georgian-brick-manor.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
SOURCE_PATH = Path(r"C:\Users\Jduir\wren-walk\denncad-preset-drawings") / PRESET_NAME
EXPECTED_SHA = "6e60cebe841820c12964b8d2f5bc7c4f2f3b39f5961a374ed78081f6f0765396"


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


# -- 1. Preset #54 bundled & registered, clean load ----------------------------

def test_preset54_bundled_registered_and_clean_load():
    import drawing_library

    assert PRESET_PATH.is_file(), f"Missing {PRESET_PATH}"
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == 8010
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA
    if SOURCE_PATH.is_file():
        assert SOURCE_PATH.read_bytes() == raw, "Bundled preset differs from Wren's saved drawing"

    assert ("Georgian Brick Manor", PRESET_NAME) in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [p.name for _lbl, p in presets]
    assert PRESET_NAME in names
    assert len(presets) >= 54, f"Expected >= 54 presets, got {len(presets)}: {names}"
    assert len(presets) == 55, f"Expected 55 presets, got {len(presets)}: {names}"
    assert drawing_library.house_preset_path(PRESET_NAME) == PRESET_PATH
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 55

    w = _window()
    assert w._canvas.open_project(str(PRESET_PATH))
    w._sync_title()
    title = w.windowTitle()
    assert PRESET_NAME in title, title
    assert "Untitled" not in title, title
    assert not title.rstrip().endswith("*"), f"Dirty flag on clean preset load: {title!r}"
    assert not w._document_is_dirty()


# -- 2. Plan: main block, symmetric wings, portico deck, 4 roof sections -------

def test_preset54_plan_blocks_and_roof_sections():
    data = _load_preset()
    items = data["items"]
    rooms = [it for it in items if it.get("type") == "room"]
    roofs = [it for it in items if it.get("type") == "roof"]

    main1 = [r for r in rooms if r.get("kind") != "Deck" and not r.get("_story")
             and r["w"] == 528.0 and r["h"] == 372.0]
    main2 = [r for r in rooms if r.get("_story") == 2 and r["w"] == 528.0 and r["h"] == 372.0]
    assert len(main1) == 1 and len(main2) == 1, "2-story 44' x 31' main block missing"
    assert main2[0].get("elev_in") == 96.0

    wings = sorted((r for r in rooms if r.get("kind") != "Deck" and not r.get("_story")
                    and r["w"] == 180.0 and r["h"] == 276.0), key=lambda r: r["x"])
    assert len(wings) == 2, "Expected symmetrical east & west 1-story wings"
    west, east = wings
    assert west["x"] + west["w"] == main1[0]["x"]
    assert east["x"] == main1[0]["x"] + main1[0]["w"]
    assert west["y"] == east["y"] and west["h"] == east["h"]
    # Wings centered on the main block (front-to-back symmetry).
    assert west["y"] + west["h"] / 2 == main1[0]["y"] + main1[0]["h"] / 2

    decks = [r for r in rooms if r.get("kind") == "Deck"]
    assert len(decks) == 1
    deck = decks[0]
    assert (deck["w"], deck["h"]) == (144.0, 72.0), "Front portico deck should be 12' x 6'"
    assert deck["x"] + deck["w"] / 2 == main1[0]["x"] + main1[0]["w"] / 2, "Portico not centered"
    assert deck["y"] == main1[0]["y"] + main1[0]["h"], "Portico should sit on the front wall"

    got = sorted((r["roof_style"], float(r["pitch"]), r.get("ridge"), r.get("_story"),
                  r["x"], r["y"], r["w"], r["h"]) for r in roofs)
    assert len(roofs) == 4
    assert got == sorted([
        ("hip", 8.0, "y", 2, -264.0, -192.0, 528.0, 372.0),
        ("hip", 6.0, "y", None, -444.0, -144.0, 180.0, 276.0),
        ("hip", 6.0, "y", None, 264.0, -144.0, 180.0, 276.0),
        ("gable", 5.0, "y", None, -72.0, 180.0, 144.0, 72.0),
    ])
    est = data.get("estimator") or {}
    assert est.get("siding_pick") == "brick"
    assert est.get("roof_style_3d") == "hip"


# -- 3. 3D Furnished + Framing build cleanly ----------------------------------

def test_georgian_3d_furnished_and_framing_build_cleanly():
    from scene3d import build_scene

    _w, faces = _open_faces()
    assert len(faces) > 3000
    for f in faces:
        for p in f.get("v", ()):
            assert all(c == c and abs(c) < 1e6 for c in p), f"Bad vertex in {f.get('m')}: {p}"

    roof = [f for f in faces if f.get("m") == "roof" and f.get("v")]

    # Main block Story-2 8/12 Hip: four slopes, base at the Story-2 eave (~180").
    main = [f for f in roof if f.get("pitch") == 8.0]
    assert len(main) == 4, f"Expected 4 main hip slopes at 8/12, got {len(main)}"
    for f in main:
        b = _bbox(f)
        assert b[0] >= -283.0 and b[1] <= 283.0, f"Main hip should stop at the main block: {b}"
        assert b[4] == pytest.approx(180.0, abs=1.0), b
    assert max(_bbox(f)[5] for f in main) > 300.0

    # Wings: each its own 4-slope 6/12 Hip at Story-1 height (below the main eave).
    wing = [f for f in roof if f.get("pitch") == 6.0]
    assert len(wing) == 8, f"Expected 4 + 4 wing hip slopes at 6/12, got {len(wing)}"
    west = [f for f in wing if _bbox(f)[1] <= -245.0]
    east = [f for f in wing if _bbox(f)[0] >= 245.0]
    assert len(west) == 4 and len(east) == 4
    for side in (west, east):
        assert min(_bbox(f)[4] for f in side) == pytest.approx(87.0, abs=1.0)
        assert max(_bbox(f)[5] for f in side) == pytest.approx(141.0, abs=1.0)
    # Symmetry: mirror of west wing roof == east wing roof.
    wb = sorted(tuple(round(v, 1) for v in _bbox(f)) for f in west)
    eb = sorted(tuple(round(v, 1) for v in _bbox(f)) for f in east)
    assert sorted((round(-b[1], 1), round(-b[0], 1)) + b[2:] for b in wb) == eb

    # Front portico 5/12 Gable: two slopes split at x=0, ridge front-to-back (along y).
    port = [f for f in roof if f.get("pitch") == 5.0]
    assert len(port) == 2, f"Expected 2 portico gable slopes at 5/12, got {len(port)}"
    assert any(_bbox(f)[1] <= 0.5 and _bbox(f)[0] < -60.0 for f in port)
    assert any(_bbox(f)[0] >= -0.5 and _bbox(f)[1] > 60.0 for f in port)
    for f in port:
        b = _bbox(f)
        assert b[2] >= 170.0, f"Portico roof should be in front of the house: {b}"
        # Each slope rises toward x=0 (the ridge) and is level along y: ridge runs front-to-back.
        hi = [q for q in f["v"] if abs(q[2] - b[5]) < 0.5]
        lo = [q for q in f["v"] if abs(q[2] - b[4]) < 0.5]
        assert all(abs(q[0]) < 0.5 for q in hi), f"Portico ridge should be at x=0: {hi}"
        assert all(abs(q[0]) > 60.0 for q in lo), f"Portico eaves should be at the sides: {lo}"
        assert max(q[1] for q in hi) - min(q[1] for q in hi) > 60.0, "Portico ridge should run along y"
        assert (b[5] - b[4]) / (b[1] - b[0]) * 12.0 == pytest.approx(5.0, abs=0.15), b
    assert any(f.get("m") == "deck" and _bbox(f)[2] >= 179.0 for f in faces), "Portico deck missing"

    # Framing: roof framing over main block, both wings and the portico.
    frame = [f for f in faces if f.get("m") == "roof_frame" and f.get("v")]
    assert frame, "No roof framing built"
    main_fr = [f for f in frame if -240.0 < (_bbox(f)[0] + _bbox(f)[1]) / 2 < 240.0
               and _bbox(f)[4] > 170.0]
    west_fr = [f for f in frame if (_bbox(f)[0] + _bbox(f)[1]) / 2 <= -290.0 and _bbox(f)[5] < 170.0]
    east_fr = [f for f in frame if (_bbox(f)[0] + _bbox(f)[1]) / 2 >= 290.0 and _bbox(f)[5] < 170.0]
    port_fr = [f for f in frame if _bbox(f)[2] >= 200.0 and _bbox(f)[5] < 170.0]
    assert len(main_fr) > 100, len(main_fr)
    assert len(west_fr) > 50, len(west_fr)
    assert len(east_fr) > 50, len(east_fr)
    assert len(port_fr) > 20, len(port_fr)

    furnished = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True})
    assert any(m.part == "roof" for m in furnished.meshes), "Furnished scene has no roof"
    framing = build_scene(faces, None, "exterior", {"stage": "framing", "style": "shaded", "framing": True})
    assert any(m.part == "roof_frame" for m in framing.meshes), "Framing scene has no roof framing"
