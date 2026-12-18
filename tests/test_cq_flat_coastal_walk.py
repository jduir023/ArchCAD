"""Regression tests for Wren Walk #25 - Flat-Roof Modern Coastal Home.

Covers:
1. Bug 1: on a Concrete Pad (Slab) foundation a 1st-floor Deck placed against
   the house with the default Deck height 3' meets the slab floor (surface at
   z = 0, the exterior door sill) instead of sitting ~29 in above the floor and
   across the lower part of the 1st-floor 72" patio and 36" entry doors.
   A slab house never takes a ledger, so the deck is designed 'freestanding';
   the fix keys on the deck touching a 1st-floor house edge.
2. Non-regression: crawlspace / pier decks, 2nd-story decks, elevated decks and
   freestanding slab decks away from the house keep their height.
3. Preset #24: "Flat Modern Coastal" (assets/presets/flat-modern-coastal.acad)
   is bundled, listed under File > House presets (24 total), and opens unsaved
   without touching last_file_dir.
"""
from __future__ import annotations

import copy
import hashlib
import json
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow
import takeoff_rules
import viewer3d

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "flat-modern-coastal.acad"
PRESET_SHA256 = "8695D7AD91509E34B83D25DF37EFCDFEDB3EAABA778F8560DCB61E16F31CC20A"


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


def _preset():
    raw = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    return raw["items"], raw["estimator"]


def _dialog_faces(win):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    assert win._open_preset("flat-modern-coastal.acad")
    win._act_show_3d()
    for _ in range(5):
        app.processEvents()
    dlg = win._viewer3d_dialog
    faces = list(dlg._view._faces)
    dlg.close()
    return faces


def _in_deck(f):
    xs = [v[0] for v in f["v"]]
    ys = [v[1] for v in f["v"]]
    return min(ys) >= 71.0 and max(ys) <= 169.0 and min(xs) >= -241.0 and max(xs) <= 73.0


def test_bug1_slab_attached_deck_meets_slab_threshold(win):
    items, est = _preset()
    assert est["foundation_label"] == "Concrete Pad (Slab)"
    deck = next(d for d in items if d.get("kind") == "Deck")
    assert deck["deck_height_in"] == 36.0          # saved default, file not rewritten
    faces = _dialog_faces(win)
    boards = [f for f in faces if f.get("m") == "deck" and _in_deck(f)]
    assert boards, "expected deck boards"
    top = max(v[2] for f in boards for v in f["v"])
    assert -1.0 <= top <= 0.5, f"deck surface {top} should sit at the slab threshold (~0)"

    # South exterior doors (72" patio at x -132, 36" entry at x 42) start at the sill
    doors = [
        f for f in faces
        if f.get("m") == "door" and min(v[1] for v in f["v"]) >= 69.0
        and max(v[1] for v in f["v"]) <= 73.0 and min(v[0] for v in f["v"]) >= -170
        and max(v[0] for v in f["v"]) <= 44
    ]
    assert doors
    sill = min(v[2] for f in doors for v in f["v"])
    assert top <= sill + 0.5, f"deck {top} blocks doors with sill {sill}"

    # No deck posts standing under / below the low deck, nothing digging below grade
    posts = [f for f in faces if (f.get("m") == "porch" or f.get("part") == "woodpost") and _in_deck(f)]
    assert not posts, f"{len(posts)} deck post faces under a slab-threshold deck"

    # The chosen cable railing sits on the deck surface (starts at z = 0), not floating
    rails = [f for f in faces if f.get("m") == "rail" and _in_deck(f)]
    assert rails
    assert min(v[2] for f in rails for v in f["v"]) == pytest.approx(top, abs=0.6)

    # No multi-step stair flight: nothing deck-like beyond the deck edge above grade + 1
    gz = float(viewer3d._grade_z("slab"))
    steps = [
        f for f in faces
        if f.get("m") == "deck" and not _in_deck(f)
        and (max(v[1] for v in f["v"]) > 168.5 or max(v[0] for v in f["v"]) < -240.5
             or min(v[0] for v in f["v"]) > 72.5)
        and min(v[1] for v in f["v"]) > 60 and max(v[2] for v in f["v"]) > gz + 1.0
    ]
    assert not steps, f"{len(steps)} stair faces outside the deck"


def _house_and_deck(**deck_kw):
    house = {"type": "room", "id": "h", "x": 0.0, "y": 0.0, "w": 288.0, "h": 240.0, "label": ""}
    deck = {"type": "room", "id": "d", "x": 0.0, "y": 240.0, "w": 192.0, "h": 120.0,
            "label": "", "kind": "Deck", "deck_height_in": 36.0}
    deck.update(deck_kw)
    return house, deck


def _deck_top(items, foundation, est=None):
    faces = viewer3d.build_model(items, wall_height_in=96.0, foundation=foundation,
                                 est_settings=est, pole={"house_foundation": True})
    boards = [f for f in faces if f.get("m") == "deck" and min(v[1] for v in f["v"]) >= 239.0]
    assert boards
    return max(v[2] for f in boards for v in f["v"])


def _settings(foundation_type):
    from estimator import EstimatorSettings
    s = EstimatorSettings()
    s.foundation_type = foundation_type
    return s


def test_nonregression_crawl_and_pier_decks_keep_height():
    house, deck = _house_and_deck()
    crawl_top = _deck_top([house, deck], "crawl", _settings("footer_block"))
    assert crawl_top == pytest.approx(float(viewer3d._grade_z("crawl")) + 36.0, abs=0.1)
    pier_top = _deck_top([house, deck], "piers", _settings("posts"))
    assert pier_top == pytest.approx(float(viewer3d._grade_z("piers")) + 36.0, abs=0.1)


def test_nonregression_upper_story_and_elevated_slab_decks_keep_height():
    # Timber-Frame Mountain Lodge walk (#29) bug 1: a deck drawn on story 2 now
    # sits at its story floor (elev_in 96), not the saved 3' ground-deck height.
    house, deck = _house_and_deck(_story=2, elev_in=96.0)
    top = _deck_top([house, deck], "slab", _settings("slab"))
    assert top == pytest.approx(96.0, abs=0.1)
    # A story-1 deck that merely stores elev_in (Hillside rear deck) keeps its height.
    house, deck = _house_and_deck(elev_in=96.0)
    top = _deck_top([house, deck], "slab", _settings("slab"))
    assert top == pytest.approx(float(viewer3d._grade_z("slab")) + 36.0, abs=0.1)


def test_nonregression_freestanding_slab_deck_away_from_house_keeps_height():
    house, deck = _house_and_deck(y=600.0)
    top = _deck_top([house, deck], "slab", _settings("slab"))
    assert top == pytest.approx(float(viewer3d._grade_z("slab")) + 36.0, abs=0.1)


def test_slab_deck_touching_house_lowered_with_slab_settings():
    house, deck = _house_and_deck()
    lay = takeoff_rules.design_deck(deck, [house], _settings("slab"), [])
    assert lay["attachment"] == "freestanding"      # slab: no ledger
    top = _deck_top([house, deck], "slab", _settings("slab"))
    assert top == pytest.approx(0.0, abs=0.1)


def test_nonregression_user_raised_slab_deck_keeps_entered_height():
    house, deck = _house_and_deck(deck_height_in=48.0)
    top = _deck_top([house, deck], "slab", _settings("slab"))
    assert top == pytest.approx(float(viewer3d._grade_z("slab")) + 48.0, abs=0.1)


def test_blank_height_slab_deck_touching_house_meets_threshold():
    house, deck = _house_and_deck()
    deck.pop("deck_height_in")
    top = _deck_top([house, deck], "slab", _settings("slab"))
    assert top == pytest.approx(0.0, abs=0.1)


def test_preset_24_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    assert hashlib.sha256(PRESET_PATH.read_bytes()).hexdigest().upper() == PRESET_SHA256
    assert ("Flat Modern Coastal", "flat-modern-coastal.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) >= 24, names
    assert "Flat Modern Coastal" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Flat Modern Coastal", "flat-modern-coastal.acad") in pairs
    assert len(pairs) >= 24


def test_preset_24_opens_unsaved_without_touching_last_file_dir(win, monkeypatch):
    calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: calls.append(a))
    assert win._open_preset("flat-modern-coastal.acad")
    assert win._canvas.project_path is None
    assert not calls
    assert win._plan_bldg_get("roof_style_3d") == "flat"
    assert win._plan_bldg_get("roof_material") == "standing_seam"
    assert win._plan_bldg_get("siding_pick") == "vinyl_channel"
