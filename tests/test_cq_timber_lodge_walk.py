"""Regression tests for Wren Walk #29 - Two-Story Timber-Frame Mountain Lodge.

Walk #29 on dc086d0: bug 1 - the 2nd-story south balcony Deck (_story 2,
elev_in 96) rendered at the saved 3' ground-deck height in 3D Furnished and
Build > Framing, across the 1st-floor south windows, with the 2nd-story balcony
door floating above it. This file also bundles Preset #28 "Timber-Frame
Mountain Lodge" (assets/presets/timber-mountain-lodge.acad).
"""
from __future__ import annotations

import hashlib
import json
import math
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow
import viewer3d

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "timber-mountain-lodge.acad"
PRESET_SHA256 = "ECE2E434987379CEAD6F12F74D2ED9AD629B3505C78135D62F87751505E7E47F"

# timber-mountain-lodge.acad: house x -192..216, y -144..144 (slab).
# 1st-floor west deck x -288..-192, y -120..72, deck_height 48" (explicit).
# 2nd-story south balcony x -144..48, y 144..216, _story 2, elev_in 96, 36".
WEST = (-288.0, -120.0, -192.0, 72.0)
BALC = (-144.0, 144.0, 48.0, 216.0)
BALCONY_DOOR_X = -54.0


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


def _bb(f):
    vs = f["v"]
    return (min(v[0] for v in vs), min(v[1] for v in vs), min(v[2] for v in vs),
            max(v[0] for v in vs), max(v[1] for v in vs), max(v[2] for v in vs))


def _inside(f, rect, pad=1.0):
    b = _bb(f)
    return (b[0] >= rect[0] - pad and b[3] <= rect[2] + pad
            and b[1] >= rect[1] - pad and b[4] <= rect[3] + pad)


def _dialog_faces(win, framing=False):
    from PySide6.QtWidgets import QApplication, QComboBox
    app = QApplication.instance()
    assert win._open_preset("timber-mountain-lodge.acad")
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


def _nan_count(faces):
    return sum(1 for f in faces for v in f["v"] for c in v
               if not isinstance(c, (int, float)) or not math.isfinite(c))


def test_preset_28_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 9360
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Timber-Frame Mountain Lodge", "timber-mountain-lodge.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) >= 28, names
    assert "Timber-Frame Mountain Lodge" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Timber-Frame Mountain Lodge", "timber-mountain-lodge.acad") in pairs
    assert len(pairs) >= 28


def test_preset_28_opens_unsaved_without_touching_last_file_dir(win, monkeypatch):
    calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: calls.append(a))
    assert win._open_preset("timber-mountain-lodge.acad")
    assert win._canvas.project_path is None
    assert not calls
    assert win._est_foundation.currentText() == "Concrete Pad (Slab)"
    raw = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    decks = [d for d in raw["items"] if d.get("kind") == "Deck"]
    assert len(decks) == 2
    balc = next(d for d in decks if d.get("_story") == 2)
    assert balc["elev_in"] == 96.0 and balc["deck_height_in"] == 36.0
    assert balc["rail_material"] == "wood"
    west = next(d for d in decks if d.get("_story") is None)
    assert west["deck_height_in"] == 48.0


def _check_balcony(faces):
    assert faces and _nan_count(faces) == 0
    gz = float(viewer3d._grade_z("slab"))
    boards = [f for f in faces if f.get("m") == "deck" and _inside(f, BALC)]
    assert boards, "expected the 2nd-story south balcony deck"
    top = max(v[2] for f in boards for v in f["v"])
    assert top == pytest.approx(96.0, abs=0.5), f"balcony surface {top} should be at the 2nd-story floor 96"

    # 2nd-story balcony door on the south wall y 144: deck meets its sill
    doors = [f for f in faces if f.get("m") == "door" and _bb(f)[1] >= 140.0
             and _bb(f)[4] <= 148.0 and _bb(f)[2] > 60.0]
    assert doors, "expected the 2nd-story balcony door"
    sill = min(v[2] for f in doors for v in f["v"])
    assert abs(top - sill) <= 1.5, f"balcony {top} should meet the balcony door sill {sill}"

    # Wood guardrails stand on the raised balcony surface
    rails = [f for f in faces if f.get("m") == "rail" and _inside(f, BALC, pad=2.0)
             and _bb(f)[2] >= top - 0.6]
    assert rails, "expected guardrails on the balcony"
    assert max(v[2] for f in rails for v in f["v"]) >= top + 30.0

    # Framing (joists / beams / rim) sits just under the raised surface
    frame = [f for f in faces if f.get("m") == "deck_frame" and _inside(f, BALC)]
    assert frame, "expected balcony framing"
    assert max(v[2] for f in frame for v in f["v"]) == pytest.approx(top - 1.0, abs=1.0)

    # Support posts run from the balcony framing down to grade (no floating posts)
    posts = [f for f in faces if f.get("m") == "porch" and _inside(f, BALC, pad=2.0)]
    assert posts, "expected balcony support posts"
    assert min(v[2] for f in posts for v in f["v"]) <= gz + 3.0, "balcony posts should reach grade"
    assert max(v[2] for f in posts for v in f["v"]) >= top - 20.0, "balcony posts should reach the framing"
    feet = [f for f in faces if f.get("m") == "foundation" and _inside(f, BALC, pad=8.0)]
    assert feet, "expected balcony post footings"

    # No ground stair flight from the balcony, and nothing deck-like left at the
    # old 3' height in front of the 1st-floor south windows (y 144 wall)
    low = [f for f in faces if f.get("m") in ("deck", "deck_frame", "rail")
           and _bb(f)[1] >= 143.0 and _bb(f)[0] >= BALC[0] - 60.0 and _bb(f)[3] <= BALC[2] + 60.0
           and _bb(f)[5] < 60.0 and _bb(f)[5] > gz + 1.0]
    assert not low, f"{len(low)} balcony / stair faces remain at ground-deck height on the south side"

    # 1st-floor south windows below the balcony are clear: nothing of the balcony
    # crosses them (balcony framing bottom stays above the window heads)
    wins = [f for f in faces if f.get("m") in ("glass", "window") and _bb(f)[1] >= 140.0
            and _bb(f)[4] <= 149.0 and _bb(f)[2] < 60.0 and _bb(f)[0] >= BALC[0] and _bb(f)[3] <= BALC[2]]
    if wins:
        head = max(v[2] for f in wins for v in f["v"])
        under = [f for f in faces if f.get("m") in ("deck", "deck_frame") and _inside(f, BALC, pad=2.0)]
        assert min(v[2] for f in under for v in f["v"]) > head, "balcony framing crosses the 1st-floor windows"


def _check_west_deck(faces):
    gz = float(viewer3d._grade_z("slab"))
    boards = [f for f in faces if f.get("m") == "deck" and _inside(f, WEST)]
    assert boards, "expected the 1st-floor west deck"
    top = max(v[2] for f in boards for v in f["v"])
    assert top == pytest.approx(gz + 48.0, abs=0.1), f"explicit 48 in west deck top {top}"
    stairs = [f for f in faces if f.get("m") == "deck" and _bb(f)[3] <= WEST[0] + 0.5
              and _bb(f)[1] >= WEST[1] - 1.0 and _bb(f)[4] <= WEST[3] + 1.0]
    assert stairs, "the 48 in west deck keeps its ground stair flight"


@pytest.mark.parametrize("framing", [False, True])
def test_bug1_balcony_at_second_story_floor(win, framing):
    fdn, faces = _dialog_faces(win, framing=framing)
    assert fdn == "slab"
    _check_balcony(faces)


@pytest.mark.parametrize("framing", [False, True])
def test_west_explicit_48in_deck_keeps_height(win, framing):
    _fdn, faces = _dialog_faces(win, framing=framing)
    _check_west_deck(faces)


def _house_and_deck(**deck_kw):
    house = {"type": "room", "id": "h", "x": 0.0, "y": 0.0, "w": 288.0, "h": 240.0, "label": ""}
    up = {"type": "room", "id": "u", "x": 0.0, "y": 0.0, "w": 288.0, "h": 240.0, "label": "",
          "_story": 2, "elev_in": 96.0}
    deck = {"type": "room", "id": "d", "x": 48.0, "y": 240.0, "w": 192.0, "h": 120.0,
            "label": "", "kind": "Deck", "deck_height_in": 36.0}
    deck.update(deck_kw)
    return [house, up, deck]


def _deck_top(items, foundation):
    faces = viewer3d.build_model(items, wall_height_in=96.0, foundation=foundation, rich=True)
    ys = [d["y"] for d in items if d.get("kind") == "Deck"]
    boards = [f for f in faces if f.get("m") == "deck" and _bb(f)[1] >= ys[0] - 1.0
              and _bb(f)[4] <= ys[0] + 121.0]
    assert boards
    return max(v[2] for f in boards for v in f["v"]), faces


@pytest.mark.parametrize("foundation", ["slab", "basement", "crawl", "piers"])
def test_upper_story_deck_without_elev_uses_story_stack(foundation):
    top, _ = _deck_top(_house_and_deck(_story=2), foundation)
    assert top == pytest.approx(96.0, abs=0.1)


@pytest.mark.parametrize("foundation", ["crawl", "piers"])
def test_upper_story_deck_on_crawl_and_piers(foundation):
    top, faces = _deck_top(_house_and_deck(_story=2, elev_in=96.0), foundation)
    assert top == pytest.approx(96.0, abs=0.1)
    gz = float(viewer3d._grade_z(foundation))
    posts = [f for f in faces if f.get("m") == "porch" and _bb(f)[1] >= 239.0]
    assert posts and min(v[2] for f in posts for v in f["v"]) <= gz + 3.0


def test_third_story_deck_uses_its_elevation():
    top, _ = _deck_top(_house_and_deck(_story=3, elev_in=204.0), "crawl")
    assert top == pytest.approx(204.0, abs=0.1)


@pytest.mark.parametrize("foundation", ["crawl", "piers"])
def test_nonregression_first_story_decks_keep_height(foundation):
    top, _ = _deck_top(_house_and_deck(), foundation)
    assert top == pytest.approx(float(viewer3d._grade_z(foundation)) + 36.0, abs=0.1)


def test_nonregression_story1_deck_with_elev_in_keeps_height():
    # Hillside Split-Level rear deck / Modern Contemporary south porch store elev_in 96
    top, _ = _deck_top(_house_and_deck(elev_in=96.0), "crawl")
    assert top == pytest.approx(float(viewer3d._grade_z("crawl")) + 36.0, abs=0.1)


def test_nonregression_slab_and_basement_threshold_decks_unchanged():
    top, _ = _deck_top(_house_and_deck(), "slab")
    assert top == pytest.approx(0.0, abs=0.1)
    top, _ = _deck_top(_house_and_deck(), "basement")
    assert top == pytest.approx(0.0, abs=0.1)
    top, _ = _deck_top(_house_and_deck(deck_height_in=48.0), "slab")
    assert top == pytest.approx(float(viewer3d._grade_z("slab")) + 48.0, abs=0.1)


def test_nonregression_freestanding_deck_unchanged():
    top, _ = _deck_top(_house_and_deck(y=600.0), "slab")
    assert top == pytest.approx(float(viewer3d._grade_z("slab")) + 36.0, abs=0.1)
