"""Regression tests for Wren Walk #53 - Swiss Alpine Chalet (Batch 51).

Covers:
1. Preset #52 (Swiss Alpine Chalet) bundled byte-identically, registered in
   drawing_library.py, 52 total presets.
2. 3D Furnished and Framing build cleanly: 2-story 30' x 35' main block with a
   front-facing 10/12 Gable on Story 2 (ridge front-to-back / N-S, along y), a
   1-story east mudroom wing with a 4/12 Shed sloping east, and the front terrace
   deck. The Story-2 gable framing (ridge board, rafters, ceiling chords) follows
   the same N-S ridge as Furnished: ridge along y, rafters spanning x.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PRESET_NAME = "swiss-alpine-chalet.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
SOURCE_PATH = Path(r"C:\Users\Jduir\wren-walk\denncad-preset-drawings") / PRESET_NAME
EXPECTED_SHA = "d9eb8e28a19d1242bb9b21dc5892e82f46b4ac791e26831a1788f00b28a2d401"


def _load_preset():
    return json.loads(PRESET_PATH.read_text(encoding="utf-8"))


def _faces():
    """Real app path: MainWindow opens the preset and builds 3D with its settings.

    A fresh MainWindow per test; nothing is kept in module globals, so
    tests/conftest.py's per-test top-level reaper closes it cleanly.
    """
    from tests._offscreen import app
    app()
    from mainwindow import MainWindow

    w = MainWindow()
    assert w._open_preset(PRESET_NAME), PRESET_NAME
    return w._build_3d_faces("", rich=True)[0]


def _bbox(face):
    vs = face.get("v", ())
    return (min(p[0] for p in vs), max(p[0] for p in vs),
            min(p[1] for p in vs), max(p[1] for p in vs),
            min(p[2] for p in vs), max(p[2] for p in vs))


def test_preset52_bundled_and_registered():
    import drawing_library

    assert PRESET_PATH.is_file(), f"Missing {PRESET_PATH}"
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == 5326
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA
    if SOURCE_PATH.is_file():
        assert SOURCE_PATH.read_bytes() == raw, "Bundled preset differs from Wren's saved drawing"

    assert ("Swiss Alpine Chalet", PRESET_NAME) in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [p.name for _lbl, p in presets]
    labels = [lbl for lbl, _p in presets]
    assert "Swiss Alpine Chalet" in labels
    assert PRESET_NAME in names
    assert len(presets) == 55, f"Expected 55 presets, got {len(presets)}: {names}"
    assert drawing_library.house_preset_path(PRESET_NAME) == PRESET_PATH
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 55

    data = _load_preset()
    assert len(data["items"]) == 17
    roofs = {(it["roof_style"], float(it["pitch"]), it.get("ridge"), it.get("_story"))
             for it in data["items"] if it.get("type") == "roof"}
    assert roofs == {("gable", 10.0, "y", 2), ("shed", 4.0, "x", None)}
    est = data.get("estimator") or {}
    assert est.get("roof_material") == "standing_seam"
    assert est.get("siding_pick") == "wood_shake"
    assert est.get("wainscot_material") == "stone_veneer"
    assert any(it.get("kind") == "Deck" for it in data["items"])


def test_swiss_chalet_3d_furnished_and_framing_ridge_ns():
    from scene3d import build_scene

    faces = _faces()
    assert len(faces) > 3000
    for f in faces:
        for p in f.get("v", ()):
            assert all(c == c and abs(c) < 1e6 for c in p), f"Bad vertex in {f.get('m')}: {p}"

    roof = [f for f in faces if f.get("m") == "roof"]

    # Furnished: Story-2 10/12 Gable, ridge along y at x=0 (front-to-back), two slopes
    # split at x=0, gable ends on the front (south) and rear (north) walls.
    main = [f for f in roof if f.get("pitch") == 10.0]
    assert len(main) == 2, f"Expected 2 main gable slopes at 10/12, got {len(main)}"
    assert any(_bbox(f)[1] <= 0.5 and _bbox(f)[0] < -150.0 for f in main)
    assert any(_bbox(f)[0] >= -0.5 and _bbox(f)[1] > 150.0 for f in main)
    for f in main:
        b = _bbox(f)
        assert b[3] - b[2] > b[1] - b[0], f"Furnished main ridge should run along y: {b}"
        assert (b[5] - b[4]) / (b[1] - b[0]) * 12.0 == pytest.approx(10.0, abs=0.15), b
    caps = [f for f in faces if f.get("m") == "ridge" and f.get("part") is None
            and _bbox(f)[4] > 330.0]
    assert caps, "Main ridge cap missing"
    for f in caps:
        b = _bbox(f)
        assert b[3] - b[2] > 400.0 and b[1] - b[0] < 12.0, f"Furnished ridge cap not along y: {b}"
    gable_ends = [f for f in faces if f.get("m") == "gable" and f.get("part") is None
                  and _bbox(f)[4] >= 191.0 and (_bbox(f)[3] - _bbox(f)[2]) < 1.0
                  and _bbox(f)[0] <= -179.0 and _bbox(f)[1] >= 179.0]
    assert len(gable_ends) >= 2, "Front/rear gable ends of the N-S ridge missing"

    # East 4/12 Shed wing (x 180..360): slopes down to the east.
    shed = [f for f in roof if f.get("pitch") != 10.0 and _bbox(f)[1] > 350.0]
    assert len(shed) == 1, f"East shed wing roof missing: {len(shed)}"
    sb = _bbox(shed[0])
    assert (sb[5] - sb[4]) / (sb[1] - sb[0]) * 12.0 == pytest.approx(4.0, abs=0.15), sb
    pts = {(round(p[0], 1), round(p[2], 1)) for p in shed[0]["v"]}
    assert min(pts, key=lambda t: t[0])[1] > max(pts, key=lambda t: t[0])[1], "Shed should slope down east"

    # Front terrace deck.
    assert any(f.get("m") == "deck" for f in faces), "Front terrace deck missing"

    furnished = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True})
    assert any(m.part == "roof" for m in furnished.meshes)

    # Framing: ridge board of the Story-2 gable runs along y at x=0 near the peak.
    frame = [f for f in faces if f.get("m") == "roof_frame"]
    assert frame, "No roof framing built"
    ridge_boards = [f for f in frame if -3.0 <= _bbox(f)[0] and _bbox(f)[1] <= 3.0
                    and _bbox(f)[3] - _bbox(f)[2] > 300.0 and _bbox(f)[4] > 330.0]
    assert ridge_boards, "Framing ridge board along y at x=0 missing"
    ew_ridge = [f for f in frame if _bbox(f)[1] - _bbox(f)[0] > 300.0
                and _bbox(f)[3] - _bbox(f)[2] < 12.0 and _bbox(f)[4] > 300.0]
    assert not ew_ridge, f"Framing has an E-W ridge board over the main block: {len(ew_ridge)}"

    # Rafters span along x (thin in y), rising from the side eaves (~180) to the ridge (~345).
    rafters = [f for f in frame if _bbox(f)[3] - _bbox(f)[2] < 4.0
               and _bbox(f)[1] - _bbox(f)[0] > 150.0
               and _bbox(f)[0] >= -200.0 and _bbox(f)[1] <= 200.0
               and _bbox(f)[4] > 170.0 and _bbox(f)[5] > 330.0]
    assert len(rafters) >= 16, f"Main gable rafters spanning x missing: {len(rafters)}"
    wrong = [f for f in frame if _bbox(f)[1] - _bbox(f)[0] < 4.0 and abs((_bbox(f)[0] + _bbox(f)[1]) / 2.0) > 3.0
             and _bbox(f)[3] - _bbox(f)[2] > 150.0
             and _bbox(f)[2] >= -262.0 and _bbox(f)[3] <= 178.0
             and _bbox(f)[4] > 170.0 and _bbox(f)[5] > 300.0]
    assert not wrong, f"Main gable rafters run along y (E-W ridge): {len(wrong)}"

    # Ceiling chords under the main block span x at the Story-2 plate (192).
    chords = [f for f in frame if _bbox(f)[3] - _bbox(f)[2] < 4.0
              and _bbox(f)[1] - _bbox(f)[0] > 300.0
              and _bbox(f)[4] == pytest.approx(192.0, abs=1.0)]
    assert len(chords) >= 6, f"Main ceiling chords spanning x missing: {len(chords)}"

    # East shed wing rafters run along x, rising west-to-east high edge at the main wall.
    shed_raf = [f for f in frame if _bbox(f)[0] >= 179.0 and _bbox(f)[1] <= 361.0
                and _bbox(f)[1] - _bbox(f)[0] > 150.0 and _bbox(f)[3] - _bbox(f)[2] < 4.0
                and 85.0 < _bbox(f)[4] and _bbox(f)[5] < 165.0]
    assert len(shed_raf) >= 6, f"East shed wing rafters missing: {len(shed_raf)}"

    framing = build_scene(faces, None, "exterior", {"stage": "framing", "style": "shaded", "framing": True})
    assert any(m.part == "roof_frame" for m in framing.meshes), "Framing scene has no roof framing"

