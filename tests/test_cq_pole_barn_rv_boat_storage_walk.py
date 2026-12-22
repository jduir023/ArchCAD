
"""Regression tests for Wren Walk #54 - Pole Barn RV & Boat Storage (Batch 52).

Covers:
1. Preset #53 (Pole Barn RV & Boat Storage) bundled byte-identically, registered in
   drawing_library.py, 53 total presets, clean load without the " *" unsaved marker.
2. The 3/12 manual Shed over the 14' x 45' east deck lean-to ties its high (west)
   edge into the main 4/12 gable's wall-plate / eave line (96") in 3D Furnished, and
   its outer eave, posts and header beam drop with it (saved pitch kept); Framing
   rafters follow the same slope.
3. Twin 10' overhead doors on the south gable wall on a Footer & CMU Block
   foundation: the stem wall runs under the door thresholds (no foundation drop).
4. Manual roof tool: the first dragged section uses the pitch shown in the Roof
   pitch toolbar (4/12 -> created at 4/12).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PRESET_NAME = "pole-barn-rv-boat-storage.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
SOURCE_PATH = Path(r"C:\Users\Jduir\wren-walk\denncad-preset-drawings") / PRESET_NAME
EXPECTED_SHA = "dabdf2d83f801ff24f29dcdcc91890a37cb4d5699cf34a940028af3d042df0a2"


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
    assert w._open_preset(PRESET_NAME), PRESET_NAME
    return w, w._build_3d_faces("", rich=True)[0]


def _bbox(face):
    vs = face.get("v", ())
    return (min(p[0] for p in vs), max(p[0] for p in vs),
            min(p[1] for p in vs), max(p[1] for p in vs),
            min(p[2] for p in vs), max(p[2] for p in vs))


# -- 1. Preset #53 bundled & registered, clean load ----------------------------

def test_preset53_bundled_registered_and_clean_load():
    import drawing_library

    assert PRESET_PATH.is_file(), f"Missing {PRESET_PATH}"
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == 4068
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA
    if SOURCE_PATH.is_file():
        assert SOURCE_PATH.read_bytes() == raw, "Bundled preset differs from Wren's saved drawing"

    assert ("Pole Barn RV & Boat Storage", PRESET_NAME) in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [p.name for _lbl, p in presets]
    assert PRESET_NAME in names
    assert len(presets) == 57, f"Expected 57 presets, got {len(presets)}: {names}"
    assert drawing_library.house_preset_path(PRESET_NAME) == PRESET_PATH
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 57

    data = _load_preset()
    assert len(data["items"]) == 12
    roofs = {(it["roof_style"], float(it["pitch"]), it.get("ridge"), it.get("slope_dir"))
             for it in data["items"] if it.get("type") == "roof"}
    assert roofs == {("gable", 4.0, "y", None), ("shed", 3.0, "x", 3)}
    assert (data.get("estimator") or {}).get("foundation_label") == "Footer & CMU Block"

    w = _window()
    assert w._canvas.open_project(str(PRESET_PATH))
    w._sync_title()
    title = w.windowTitle()
    assert PRESET_NAME in title, title
    assert "Untitled" not in title, title
    assert not title.rstrip().endswith("*"), f"Dirty flag on clean preset load: {title!r}"


# -- 2. Deck lean-to shed ties into the main eave ------------------------------

def test_deck_leanto_shed_high_edge_ties_into_main_eave():
    from scene3d import build_scene

    _w, faces = _open_faces()
    roof = [f for f in faces if f.get("m") == "roof" and f.get("v")]

    main = [f for f in roof if f.get("pitch") == 4.0]
    assert len(main) == 2
    main_plate = 96.0
    # Main gable eave line at the walls is the plate (96); overhang tips drop to 90.
    assert min(_bbox(f)[4] for f in main) == pytest.approx(90.0, abs=0.5)

    deck_roof = [f for f in roof if _bbox(f)[0] >= 143.5 and f.get("pitch") != 4.0]
    assert len(deck_roof) == 1, f"Deck lean-to shed roof missing: {len(deck_roof)}"
    b = _bbox(deck_roof[0])
    high_z = max(p[2] for p in deck_roof[0]["v"] if p[0] <= 144.5)
    assert high_z <= main_plate + 0.5, f"Lean-to high edge {high_z} rises above main plate {main_plate}"
    assert high_z == pytest.approx(main_plate, abs=0.5), high_z
    # Saved 3/12 pitch kept across the section (including overhangs).
    assert (b[5] - b[4]) / (b[1] - b[0]) * 12.0 == pytest.approx(3.0, abs=0.1), b
    pts = {(round(p[0], 1), round(p[2], 1)) for p in deck_roof[0]["v"]}
    assert min(pts, key=lambda t: t[0])[1] > max(pts, key=lambda t: t[0])[1], "Shed should slope down east"
    # Outer eave dropped by the same amount as the high edge (was 84 plate / 79.5 tip).
    outer_plate = 96.0 - 168.0 * 3.0 / 12.0
    assert outer_plate == pytest.approx(54.0)
    assert b[4] == pytest.approx(outer_plate - 18.0 * 3.0 / 12.0, abs=0.3), b

    # High-side closing wall of the lean-to also tops out at the main plate.
    high_wall = [f for f in faces if f.get("m") == "gable" and f.get("v")
                 and abs(_bbox(f)[0] - 144.0) < 0.5 and abs(_bbox(f)[1] - 144.0) < 0.5]
    assert high_wall
    assert max(_bbox(f)[5] for f in high_wall) == pytest.approx(main_plate, abs=0.5)

    # Outer support posts + header beam sit under the lowered outer eave plate (54).
    posts = [f for f in faces if f.get("m") == "cover_frame" and f.get("v")
             and _bbox(f)[0] >= 300.0]
    assert len(posts) >= 12, "Lean-to outer posts / header beam missing"
    tops = sorted({round(_bbox(f)[5], 1) for f in posts})
    assert max(tops) == pytest.approx(outer_plate, abs=0.5), tops
    beam_top = [f for f in posts if _bbox(f)[3] - _bbox(f)[2] > 400.0
                and abs(_bbox(f)[5] - outer_plate) <= 0.5]
    beam_bot = [f for f in posts if _bbox(f)[3] - _bbox(f)[2] > 400.0
                and abs(_bbox(f)[4] - (outer_plate - 7.5)) <= 0.5]
    assert beam_top and beam_bot, "Header beam not seated under the lowered outer eave plate"
    post_tops = [f for f in posts if _bbox(f)[3] - _bbox(f)[2] < 12.0
                 and abs(_bbox(f)[5] - (outer_plate - 7.5)) <= 0.5]
    assert len(post_tops) >= 6, "Outer posts do not reach the lowered header beam"

    # Framing: lean-to rafters run along x over the deck, top near the main plate.
    raf = [f for f in faces if f.get("m") == "roof_frame" and f.get("v")
           and _bbox(f)[0] >= 140.0 and _bbox(f)[1] <= 316.0
           and _bbox(f)[1] - _bbox(f)[0] > 120.0 and _bbox(f)[3] - _bbox(f)[2] < 4.0]
    assert len(raf) >= 6, f"Lean-to framing rafters missing: {len(raf)}"
    top = max(_bbox(f)[5] for f in raf)
    assert top <= main_plate + 8.0, f"Lean-to framing rises above main plate: {top}"
    for f in raf:
        fb = _bbox(f)
        assert min(p[2] for p in f["v"] if p[0] <= fb[0] + 2.0) > \
            max(p[2] for p in f["v"] if p[0] >= fb[1] - 2.0) - 0.5, f"Lean-to rafter not sloping down east: {fb}"

    furnished = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True})
    assert any(m.part == "roof" for m in furnished.meshes)
    framing = build_scene(faces, None, "exterior", {"stage": "framing", "style": "shaded", "framing": True})
    assert any(m.part == "roof_frame" for m in framing.meshes)


def test_existing_deck_roof_presets_still_render():
    """Presets #48 / #49 keep their deck / porch roofs after the tie-in change."""
    w = _window()
    for name in ("gambrel-metal-barndominium.acad", "custom-roof-craftsman-bungalow.acad"):
        assert w._open_preset(name), name
        faces = w._build_3d_faces("", rich=True)[0]
        assert any(f.get("m") == "roof" for f in faces), name
        assert any(f.get("m") == "cover_frame" for f in faces), name
    assert w._open_preset("gambrel-metal-barndominium.acad")
    faces = w._build_3d_faces("", rich=True)[0]
    deck_shed = [f for f in faces if f.get("m") == "roof" and f.get("v")
                 and _bbox(f)[2] >= 143.5 and _bbox(f)[1] <= 140.0 and _bbox(f)[0] >= -140.0]
    assert deck_shed, "Preset #49 front deck shed missing"
    assert max(p[2] for f in deck_shed for p in f["v"]) == pytest.approx(96.0, abs=0.5)


# -- 3. Overhead doors on Footer & CMU Block -----------------------------------

def test_overhead_doors_stem_wall_under_threshold():
    import viewer3d

    _w, faces = _open_faces()
    gz = -40.0
    doors = [(-241.0, -119.0), (-25.0, 97.0)]
    fw = [f for f in faces if f.get("part") == "foundation_wall" and f.get("v")
          and _bbox(f)[2] > 250.0]
    assert fw, "South foundation wall missing"
    for x0, x1 in doors:
        mid = (x0 + x1) / 2.0
        under = [f for f in fw if _bbox(f)[0] <= mid <= _bbox(f)[1]
                 and _bbox(f)[4] <= gz + 0.5 and _bbox(f)[5] >= -0.5]
        assert under, f"Foundation drop under overhead door {x0}..{x1}: no stem wall grade..floor"
        dfaces = [f for f in faces if f.get("m") == "door" and f.get("v")
                  and _bbox(f)[0] >= x0 - 1 and _bbox(f)[1] <= x1 + 1 and _bbox(f)[2] > 255.0]
        assert dfaces, "Overhead door faces missing"
        assert min(p[2] for f in dfaces for p in f["v"]) == pytest.approx(0.0, abs=0.5)
    # Continuous stem wall across the whole south wall.
    span = [f for f in fw if _bbox(f)[1] - _bbox(f)[0] > 400.0 and _bbox(f)[5] - _bbox(f)[4] > 30.0]
    assert span, "South stem wall not continuous under the overhead doors"


# -- 4. Manual roof tool initial drag pitch ------------------------------------

def _mouse(cv, typ, pos, button, buttons):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    p = QPointF(pos)
    g = QPointF(cv.viewport().mapToGlobal(QPoint(int(p.x()), int(p.y()))))
    return QMouseEvent(typ, p, g, button, buttons, Qt.KeyboardModifier.NoModifier)


def _drag(cv, a, b):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from tests._offscreen import app
    L, NB = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    cv.mousePressEvent(_mouse(cv, QEvent.Type.MouseButtonPress, a, L, L))
    for i in range(1, 7):
        p = QPointF(a.x() + (b.x() - a.x()) * i / 6, a.y() + (b.y() - a.y()) * i / 6)
        cv.mouseMoveEvent(_mouse(cv, QEvent.Type.MouseMove, p, NB, L))
    cv.mouseReleaseEvent(_mouse(cv, QEvent.Type.MouseButtonRelease, b, L, NB))
    app().processEvents()


@pytest.mark.parametrize("key", ["gable", "shed", "hip"])
def test_manual_roof_first_drag_uses_displayed_pitch(key):
    from PySide6.QtCore import QPointF
    from items import RoofItem

    w = _window()
    cv = w._canvas
    shown = w._cmb_roof_pitch.currentText()
    assert shown == "4/12", shown
    w._roof_section_btns[key].click()
    assert w._cmb_roof_pitch.currentText() == shown, "Toolbar pitch changed on preset pick"
    cv.roof_snap_enabled = False
    before = {id(i) for i in cv.scene().items()}
    a = cv.mapFromScene(QPointF(0.0, 0.0))
    b = cv.mapFromScene(QPointF(240.0, 180.0))
    _drag(cv, QPointF(a), QPointF(b))
    new = [i for i in cv.scene().items() if id(i) not in before and isinstance(i, RoofItem)]
    assert len(new) == 1, f"Expected one dragged roof section, got {len(new)}"
    assert float(new[0].pitch) == pytest.approx(4.0), f"{key}: created at {new[0].pitch}, toolbar {shown}"

    # A different toolbar pitch is honoured too.
    w._cmb_roof_pitch.setCurrentIndex(w._cmb_roof_pitch.findText("8/12"))
    w._roof_section_btns[key].click()
    before = {id(i) for i in cv.scene().items()}
    a = cv.mapFromScene(QPointF(300.0, 0.0))
    b = cv.mapFromScene(QPointF(540.0, 180.0))
    _drag(cv, QPointF(a), QPointF(b))
    new = [i for i in cv.scene().items() if id(i) not in before and isinstance(i, RoofItem)]
    assert len(new) == 1
    assert float(new[0].pitch) == pytest.approx(8.0), f"{key}: created at {new[0].pitch}, toolbar 8/12"

