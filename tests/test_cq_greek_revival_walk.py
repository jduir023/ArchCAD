"""Regression tests for Wren Walk #44 - Greek Revival (Batch 42).

Walk #44 on 84dbb24 built a Greek Revival (2-story 30x22 ft main block, 1-story
12x14 ft east wing, 18x7 ft covered front portico porch with metal awning, 16x7 ft
rear terrace deck) and found 3 bugs:

1. MEDIUM: the front portico porch had no stairs or stair opening from the front;
   its front railing ran continuously. The stairs were on the porch's west side
   edge because _deck_stair_side picks the free edge farthest from the house
   bounding-box centre, and the east wing pulls that centre east.
   Fix: a covered Porch (deck_cover) takes the outer edge opposite its ledger when
   that edge is free and faces the plan front, with the railing opening there and
   the awning cover posts flanking it.
2. LOW: the west-wall satellite dish grazed the SW 1st-floor window shutter.
   Fix: veg_lib.lot._dish_spot_ok also requires the bracket and dish centre to be
   >= DISH_SHUTTER_CLEAR (20 in) from every shutter (shutter_plan_rects).
3. LOW: saved estimator building_type_label stayed "House - Single Story" after
   adding Story 2. Fix: Add floor -> 2nd floor switches the default
   "House - Single Story" project type to "House - Two Story"; other types stay.
4. Bundles Preset #43 "Greek Revival" (assets/presets/greek-revival.acad,
   6,708 B, 24 items, SHA256 a4791b8e9922233fbcc616d3efccf56804ada4c3cf4aec9ae6d40adb7fe5b6b7).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

import viewer3d as v3
from denngl_passes.veg_lib import common as veg_common, lot as veg_lot
from drawing_library import house_preset_path, list_house_presets
from mainwindow import MainWindow
from scene3d import build_scene


REPO = Path(__file__).resolve().parents[1]
PRESET_NAME = "greek-revival.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
EXPECTED_BYTES = 6708
EXPECTED_SHA256 = "a4791b8e9922233fbcc616d3efccf56804ada4c3cf4aec9ae6d40adb7fe5b6b7"


def _app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("DENNCAD_SETTINGS_INI", str(tmp_path / "settings.ini"))
    _app()
    w = MainWindow()
    yield w
    w.close()


def _bb(f):
    pts = f.get("v") or f.get("pts") or ()
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    return min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)


def test_preset_43_bundled_and_listed():
    assert PRESET_PATH.is_file()
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == EXPECTED_BYTES
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA256
    data = json.loads(raw.decode("utf-8"))
    assert len(data.get("items") or []) == 24
    presets = list_house_presets()
    names = [Path(fn).name for _label, fn in presets]
    assert len(presets) == 44, names
    assert PRESET_NAME in names
    assert house_preset_path(PRESET_NAME).resolve() == PRESET_PATH.resolve()


def test_bug1_front_portico_has_front_stairs_and_railing_opening():
    data = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    faces = v3.build_model(data["items"], foundation="crawl", stories=2, rich=True)
    # Front portico porch: x -108..108, y 132..216 (front edge y = 216).
    front_treads = [b for b in (_bb(f) for f in faces if f.get("m") == "deck") if b[1] > 216.5]
    assert front_treads, "front portico stairs are not on the front edge"
    assert all(b[0] >= -18.5 and b[3] <= 18.5 for b in front_treads)
    # No stair flight left on the porch west side edge.
    west_treads = [b for b in (_bb(f) for f in faces if f.get("m") == "deck")
                   if b[3] < -108.5 and b[0] > -175.0 and b[1] > 131.0 and b[4] < 217.0]
    assert west_treads == []
    # Railing on the front edge is cut at the 36 in stair opening (x -18..18).
    runs = [_bb(f) for f in faces if f.get("m") == "rail"
            and abs(_bb(f)[1] - 216.8) < 0.3 and abs(_bb(f)[4] - 216.8) < 0.3
            and _bb(f)[3] - _bb(f)[0] > 5.0]
    assert runs
    assert not any(b[0] < 17.0 and b[3] > -17.0 for b in runs), runs
    # Awning cover posts on the outer edge flank the stair opening.
    posts = {(_bb(f)[0], _bb(f)[3]) for f in faces
             if f.get("detail") == "coverpost" and _bb(f)[1] > 200.0}
    assert posts
    assert not any(px < 18.0 and qx > -18.0 for px, qx in posts), posts


def test_bug1_rear_terrace_stairs_stay_on_west_end():
    data = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    faces = v3.build_model(data["items"], foundation="crawl", stories=2, rich=True)
    west = [b for b in (_bb(f) for f in faces if f.get("m") == "deck")
            if b[3] < -96.5 and b[1] > -217.0 and b[4] < -131.0]
    assert west, "rear terrace lost its west-end stairs"


def _site(name):
    data = json.loads((REPO / "assets" / "presets" / name).read_text(encoding="utf-8"))
    faces = v3.build_model(data["items"], foundation="crawl", stories=2, rich=True)
    sc = build_scene(faces, None, "exterior", {
        "stage": "furnished", "style": "shaded", "framing": True})
    return veg_common.site_from_scene(sc)


def test_bug2_satellite_dish_clear_of_shutters():
    site = _site(PRESET_NAME)
    _, where = veg_lot.build_props(site, veg_common.veg_tier("high"))
    assert "dish" in where
    dx, dy = where["dish"]
    assert veg_lot._shutter_dist(site, dx, dy) >= veg_lot.DISH_SHUTTER_CLEAR
    assert veg_lot.deck_dist(site, dx, dy) >= veg_lot.DISH_DECK_CLEAR


def test_bug2_dish_audit_all_presets_keep_dish_clear_of_shutters():
    missing, close = [], []
    for _label, fn in list_house_presets():
        site = _site(Path(fn).name)
        _, where = veg_lot.build_props(site, veg_common.veg_tier("high"))
        if "dish" not in where:
            missing.append(Path(fn).name)
            continue
        dx, dy = where["dish"]
        if veg_lot._shutter_dist(site, dx, dy) < veg_lot.DISH_SHUTTER_CLEAR - 1e-6:
            close.append((Path(fn).name, veg_lot._shutter_dist(site, dx, dy)))
        assert veg_lot.deck_dist(site, dx, dy) >= veg_lot.DISH_DECK_CLEAR, Path(fn).name
    assert missing == []
    assert close == []


def test_bug3_add_second_floor_updates_single_story_label(win):
    win._canvas.new_project()
    assert win._est_bldg_type.currentText() == "House - Single Story"
    assert win._act_add_floor(2) == 2
    assert win._est_bldg_type.currentText() == "House - Two Story"
    est = win._est_fill_block({})
    assert est["building_type_label"] == "House - Two Story"


def test_bug3_add_second_floor_keeps_other_project_types(win):
    win._canvas.new_project()
    idx = win._est_bldg_type.findText("Barn (Pole Barn)")
    assert idx >= 0
    win._est_bldg_type.setCurrentIndex(idx)
    assert win._act_add_floor(2) == 2
    assert win._est_bldg_type.currentText() == "Barn (Pole Barn)"
    # Adding a basement does not change the label.
    win._canvas.new_project()
    assert win._act_add_floor(0) == 0
    assert win._est_bldg_type.currentText() == "House - Single Story"
