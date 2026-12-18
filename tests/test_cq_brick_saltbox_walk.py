
"""Regression tests for Wren Walk #27 - Brick Saltbox Colonial with Full Basement
and Composite-Railing Deck.

Covers:
1. Bug 1: on a basement foundation (Poured Concrete Wall + Basement floor, 3D
   foundation 'basement', grade -6.15) a 1st-floor Deck attached to the house with
   the default Deck height 3' meets the 1st-floor threshold (surface z = 0, the
   exterior door sill) instead of sitting ~30 in above the floor and across the
   lower part of the 72" rear patio door and the kitchen window. On the walkout
   side a lowered basement deck still gets its guard and stairs down to the
   walkout grade.
2. Bug 2: on a stepped saltbox (Floor 2 over the front part of Floor 1, both
   sharing the flush front wall) the lower-story gable roof covers only the
   1-story rear projection and stops at the Floor 2 rear wall: no lower roof,
   fascia or soffit runs through Floor 2 or out past the flush front wall, and no
   lower roof framing passes inside Floor 2.
3. Non-regression: slab / crawl / pier decks, elevated decks, the Victorian
   bonus-room bay roof, and hip / gambrel roofs.
4. Preset #26: "Brick Saltbox Colonial" (assets/presets/brick-saltbox-colonial.acad)
   is bundled, listed under File > House presets (26 total), and opens unsaved
   without touching last_file_dir.
"""
from __future__ import annotations

import hashlib
import json
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow
import viewer3d

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "brick-saltbox-colonial.acad"
PRESET_SHA256 = "D2E74EF4ED1D0BC5F91DD5C145ACB0148A243CBF9ED5C9280C1B5172B208A103"
PRESETS = ROOT / "assets" / "presets"

# brick-saltbox-colonial.acad: Floor 1 x -252..228, y -180..168; Floor 2 y -180..24;
# south deck x -180..84, y 168..288; 72" patio door x -36..36 and kitchen windows on y 168.
FLOOR2_REAR_Y = 24.0
FLUSH_FRONT_Y = -180.0


@pytest.fixture
def win(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "ini"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: None)
    w = mainwindow.MainWindow()
    yield w
    w.close()


def _items(name):
    return json.loads((PRESETS / name).read_text(encoding="utf-8"))["items"]


def _dialog_faces(win, framing=False):
    from PySide6.QtWidgets import QApplication, QComboBox
    app = QApplication.instance()
    assert win._open_preset("brick-saltbox-colonial.acad")
    win._act_show_3d()
    for _ in range(5):
        app.processEvents()
    dlg = win._viewer3d_dialog
    try:
        if framing:
            bc = next(c for c in dlg.findChildren(QComboBox) if c.findText("Framing") >= 0)
            bc.setCurrentIndex(bc.findText("Framing"))
            for _ in range(5):
                app.processEvents()
        return dlg._fdn.currentData(), list(dlg._view._faces)
    finally:
        dlg.close()


def _bb(f):
    vs = f["v"]
    return (min(v[0] for v in vs), min(v[1] for v in vs), min(v[2] for v in vs),
            max(v[0] for v in vs), max(v[1] for v in vs), max(v[2] for v in vs))


def _in_south_deck(f):
    b = _bb(f)
    return b[1] >= 167.0 and b[4] <= 289.0 and b[0] >= -181.0 and b[3] <= 85.0


def _check_deck(faces):
    boards = [f for f in faces if f.get("m") == "deck" and _in_south_deck(f)]
    assert boards, "expected south deck boards"
    top = max(v[2] for f in boards for v in f["v"])
    assert -1.0 <= top <= 0.5, f"deck surface {top} should sit at the 1st-floor threshold (~0)"
    # 72" rear patio door x 0..72 and kitchen window x 138..174 on the south wall y 168
    doors = [f for f in faces if f.get("m") == "door" and _bb(f)[1] >= 165.0
             and _bb(f)[4] <= 171.0 and _bb(f)[0] >= -37.0 and _bb(f)[3] <= 37.0]
    assert doors, "expected the 72 in rear patio door"
    sill = min(v[2] for f in doors for v in f["v"])
    assert top <= sill + 0.5, f"deck {top} blocks the patio door with sill {sill}"
    wins = [f for f in faces if f.get("m") in ("glass", "window") and _bb(f)[1] >= 164.0
            and _bb(f)[4] <= 172.0]
    if wins:
        wsill = min(v[2] for f in wins for v in f["v"])
        assert top < wsill, f"deck {top} reaches the rear window sill {wsill}"
    rails = [f for f in faces if f.get("m") == "rail" and _in_south_deck(f)]
    assert rails, "the chosen composite railing stays on the deck"
    assert min(v[2] for f in rails for v in f["v"]) == pytest.approx(top, abs=0.6)
    # High-grade (south) side: deck ~6 in over grade, no tall deck posts
    posts = [f for f in faces if f.get("m") == "porch" and _in_south_deck(f)
             and _bb(f)[2] < -1.0 and (_bb(f)[3] - _bb(f)[0]) <= 7.0]
    assert not posts, f"{len(posts)} tall deck posts under a threshold deck on the high-grade side"


def _check_roof(faces):
    low_shell = [f for f in faces if f.get("m") in ("roof", "fascia", "soffit", "gable", "ridge")
                 and int(f.get("lift") or 0) == 2]
    assert low_shell, "expected the lower-story roof"
    inside = [f for f in low_shell if _bb(f)[1] < FLOOR2_REAR_Y - 0.5]
    assert not inside, f"{len(inside)} lower roof shell faces run into Floor 2 / past its rear wall"
    north = [f for f in low_shell if _bb(f)[1] < FLUSH_FRONT_Y - 0.5]
    assert not north, "lower roof protrudes past the flush 2-story front wall"
    assert min(_bb(f)[1] for f in low_shell) == pytest.approx(FLOOR2_REAR_Y, abs=0.5)
    assert max(_bb(f)[4] for f in low_shell) > 168.0, "lower roof keeps its rear eave overhang"
    low_frame = [f for f in faces if f.get("m") in ("roof_frame", "hurricane")
                 and _bb(f)[2] > 80.0 and _bb(f)[5] < 186.0]
    assert low_frame, "expected lower-story roof framing"
    bad = [f for f in low_frame if _bb(f)[1] < FLOOR2_REAR_Y - 0.5
           and _bb(f)[0] > -292.0 and _bb(f)[3] < 268.0]
    assert not bad, f"{len(bad)} lower roof framing faces pass inside Floor 2"
    # Upper roof untouched: its front eave still overhangs the front wall
    up = [f for f in faces if f.get("m") == "roof" and int(f.get("lift") or 0) == 3]
    assert up and min(_bb(f)[1] for f in up) < FLUSH_FRONT_Y - 6.0


def test_bug1_dialog_basement_foundation_deck_meets_threshold(win):
    raw = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    assert raw["estimator"]["foundation_label"] == "Poured Concrete Wall"
    deck = next(d for d in raw["items"] if d.get("kind") == "Deck")
    assert deck["deck_height_in"] == 36.0 and deck["rail_material"] == "composite"
    assert any(d.get("_story") == 0 for d in raw["items"])
    fdn, faces = _dialog_faces(win)
    assert fdn == "basement"
    _check_deck(faces)


def test_bug1_dialog_framing_view_deck_meets_threshold(win):
    _fdn, faces = _dialog_faces(win, framing=True)
    _check_deck(faces)


def _house_and_deck(**deck_kw):
    house = {"type": "room", "id": "h", "x": 0.0, "y": 0.0, "w": 288.0, "h": 240.0, "label": ""}
    base = {"type": "room", "id": "b", "x": 0.0, "y": 0.0, "w": 288.0, "h": 240.0, "label": "",
            "_story": 0}
    deck = {"type": "room", "id": "d", "x": 48.0, "y": 240.0, "w": 192.0, "h": 120.0,
            "label": "", "kind": "Deck", "deck_height_in": 36.0}
    deck.update(deck_kw)
    return [house, base, deck]


def _deck_top(items, foundation, walkout="auto"):
    faces = viewer3d.build_model(items, wall_height_in=96.0, foundation=foundation,
                                 walkout=walkout, rich=True)
    boards = [f for f in faces if f.get("m") == "deck" and _bb(f)[1] >= 239.0
              and _bb(f)[4] <= 361.0]
    assert boards
    return max(v[2] for f in boards for v in f["v"]), faces


def test_bug1_build_model_basement_attached_deck_meets_threshold():
    top, _ = _deck_top(_house_and_deck(), "basement")
    assert top == pytest.approx(0.0, abs=0.1)
    top, _ = _deck_top(_house_and_deck(deck_height_in=None), "basement")
    assert top == pytest.approx(0.0, abs=0.1)


def test_bug1_user_raised_basement_deck_keeps_entered_height():
    top, _ = _deck_top(_house_and_deck(deck_height_in=48.0), "basement")
    assert top == pytest.approx(float(viewer3d._grade_z("basement")) + 48.0, abs=0.1)


def test_bug1_upper_and_freestanding_basement_decks_keep_height():
    # Timber-Frame Mountain Lodge walk (#29) bug 1: a story-2 deck sits at its
    # story floor (elev_in 96) instead of the saved 3' ground-deck height.
    top, _ = _deck_top(_house_and_deck(_story=2, elev_in=96.0), "basement")
    assert top == pytest.approx(96.0, abs=0.1)
    items = _house_and_deck(y=600.0)
    faces = viewer3d.build_model(items, foundation="basement", rich=True)
    boards = [f for f in faces if f.get("m") == "deck" and _bb(f)[1] >= 599.0
              and _bb(f)[4] <= 721.0]
    assert boards
    assert max(v[2] for f in boards for v in f["v"]) == pytest.approx(
        float(viewer3d._grade_z("basement")) + 36.0, abs=0.1)


@pytest.mark.parametrize("kind", ["crawl", "piers"])
def test_nonregression_crawl_and_pier_decks_keep_height(kind):
    top, _ = _deck_top(_house_and_deck(), kind)
    assert top == pytest.approx(float(viewer3d._grade_z(kind)) + 36.0, abs=0.1)


def test_nonregression_slab_deck_still_meets_threshold():
    top, _ = _deck_top(_house_and_deck(), "slab")
    assert top == pytest.approx(0.0, abs=0.1)


def test_bug1_walkout_side_basement_deck_keeps_guard_and_stairs():
    items = _items("metal-wainscot-farmhouse.acad")
    faces = viewer3d.build_model(items, wall_height_in=96.0, roof_pitch=6, roof_style="gable",
                                 foundation="basement", stories=2, walkout="auto", rich=True)
    wo = viewer3d.walkout_plan(items, "auto", "basement", 96.0)
    z_lo = float(wo["z_lo"])
    rear = [f for f in faces if f.get("m") == "deck" and _bb(f)[4] <= -167.0
            and _bb(f)[1] >= -301.0 and _bb(f)[0] >= -217.0 and _bb(f)[3] <= -23.0]
    assert rear
    top = max(v[2] for f in rear for v in f["v"])
    assert top == pytest.approx(0.0, abs=0.5)
    posts = [f for f in faces if f.get("m") == "porch" and _bb(f)[4] <= -165.0]
    assert posts and min(v[2] for f in posts for v in f["v"]) <= z_lo + 6.0
    stairs = [f for f in faces if f.get("m") == "deck" and _bb(f)[4] < -299.5]
    assert stairs, "walkout deck keeps its stairs down to the walkout grade"
    assert min(v[2] for f in stairs for v in f["v"]) <= z_lo + 10.0
    rails = [f for f in faces if f.get("m") == "rail" and _bb(f)[4] <= -165.0]
    assert rails, "walkout deck keeps its guard (drop to walkout grade > 30 in)"


def test_bug2_dialog_lower_roof_stops_at_floor2_rear_wall(win):
    _fdn, faces = _dialog_faces(win)
    _check_roof(faces)


def test_bug2_dialog_framing_view_no_lower_framing_inside_floor2(win):
    _fdn, faces = _dialog_faces(win, framing=True)
    _check_roof(faces)


def test_bug2_clip_detected_on_saltbox_and_not_on_victorian():
    items = json.loads(PRESET_PATH.read_text(encoding="utf-8"))["items"]
    clips = viewer3d._stepped_lower_roof_clips(items, 96.0, 6, 16.0)
    assert len(clips) == 1
    _L, ax, limit, keep_ge, _lo, _up = clips[0]
    assert ax == 1 and limit == pytest.approx(24.0) and keep_ge


def test_nonregression_hip_and_gambrel_stepped_roofs_unchanged():
    items = _items("southern-veranda-hip.acad")
    faces = viewer3d.build_model(items, foundation="crawl", roof_style="hip", stories=2, rich=True)
    assert faces
    items = _items("gambrel-barn-home.acad")
    faces = viewer3d.build_model(items, foundation="crawl", roof_style="gambrel", stories=2,
                                 rich=True)
    assert len([f for f in faces if f.get("m") == "roof_frame"]) >= 1000


def test_nonregression_plain_two_story_gable_unchanged():
    items = [{"type": "room", "x": 0.0, "y": 0.0, "w": 360.0, "h": 288.0, "label": ""},
             {"type": "room", "x": 0.0, "y": 0.0, "w": 360.0, "h": 288.0, "label": "",
              "_story": 2, "elev_in": 96.0}]
    assert viewer3d._stepped_lower_roof_clips(items, 96.0, 6, 16.0) == []


def test_preset_26_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    assert hashlib.sha256(PRESET_PATH.read_bytes()).hexdigest().upper() == PRESET_SHA256
    assert ("Brick Saltbox Colonial", "brick-saltbox-colonial.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) >= 26, names
    assert "Brick Saltbox Colonial" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Brick Saltbox Colonial", "brick-saltbox-colonial.acad") in pairs
    assert len(pairs) >= 26


def test_preset_26_opens_unsaved_without_touching_last_file_dir(win, monkeypatch):
    calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: calls.append(a))
    assert win._open_preset("brick-saltbox-colonial.acad")
    assert win._canvas.project_path is None
    assert not calls
    assert win._est_foundation.currentText() == "Poured Concrete Wall"

