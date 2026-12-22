"""Regression tests for Wren Walk #43 - English Cotswold Stone Cottage (Batch 41).

Walk #43 on 398cc3b built a 2-story stepped L-plan English Cotswold Stone Cottage
(Story 1: 16x19 ft Living/Hearth + 16x15 ft Kitchen/Dining, SE 12x4 ft front porch
deck with awning, north 20x7 ft rear terrace deck with pergola; Story 2: 32x15 ft
over the north main block, leaving a 16x4 ft 1-story south parlor bay) and found 4 bugs:

1. HIGH: 1st-floor gable roof spanned the full 32x19 ft bounding box, slicing through
   2nd-floor east/west walls & windows, running trusses through the 2nd-floor interior,
   protruding a north eave behind the pergola, and colliding with the front awning.
   Fix: _stepped_gable_split recognizes a stepped 2-story gable with partial-width
   1-story projecting bay(s) (in addition to opposite-side Monitor Barn wings),
   generating the main gable on the 2nd-floor box and a lower shed roof on the
   1-story bay (trimming any rake edge abutting a covered deck flush).
2. MED: Auto-placed satellite dish landed inside the front awning porch deck and
   clipped through the railing/post.
   Fix: veg_lib.lot._pick_dish_spot keeps the dish bracket and center >= 12 in clear
   of all decks, porches, railings, stairs, and cover frames (deck_dist) and mounted
   against a real exterior building wall (_solid_dist <= 12 in).
3. LOW/MED: 1st-floor south parlor window upper half was buried behind the deep 10:12
   Story-1 eave overhang.
   Fix: Resolved by the 3:12 lower stepped shed roof (fascia bottom z=83.5 in > 80 in
   window top).
4. LOW: File > New Blank Plan carried over building properties (roof style, roof
   material, siding, stone accent, walkout, glass gable) from the previously opened plan.
   Fix: MainWindow's new_project() wrapper resets _plan_bldg, _est_siding_type, and
   _est_roof_material to clean defaults.
5. Bundles Preset #42 "English Cotswold Stone Cottage"
   (assets/presets/english-cotswold-cottage.acad, 6,354 B, 21 items,
   SHA256 9e0678bbe7f03d1ae2dd593b1eae066e5f58611bb70c1798395a75dfb2b0bfda).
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
PRESET_NAME = "english-cotswold-cottage.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
EXPECTED_BYTES = 6354
EXPECTED_SHA256 = "9e0678bbe7f03d1ae2dd593b1eae066e5f58611bb70c1798395a75dfb2b0bfda"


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


def test_preset_42_bundled_and_listed():
    assert PRESET_PATH.is_file()
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == EXPECTED_BYTES
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA256

    data = json.loads(raw.decode("utf-8"))
    assert len(data.get("items") or []) == 21

    presets = list_house_presets()
    names = [Path(fn).name for _label, fn in presets]
    assert len(presets) == 56, names
    assert PRESET_NAME in names
    assert house_preset_path(PRESET_NAME).resolve() == PRESET_PATH.resolve()


def test_bug1_and_bug3_stepped_gable_no_s2_intrusion_and_south_window_clear(win):
    assert win._open_preset(PRESET_NAME)
    data = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    split = v3._stepped_gable_split(data["items"], 96.0, 6, 18.0)
    assert split is not None
    ub, wings = split
    assert ub == (-192.0, -120.0, 192.0, 60.0)
    assert wings == [((-192.0, 60.0, 0.0, 108.0), "south")]

    faces = win._build_3d_faces(win._plan_roof_style(), rich=True)[0]

    # Bug 1: zero roof/fascia/rafter/truss faces intruding into Story 2 interior
    # (x in -185..185, y in -115..55, z in 100..186)
    intrusions = []
    lower_roof_max_x = -1e9
    win_fascia_min_z = 1e9
    for f in faces:
        pts = f.get("pts") or f.get("v") or ()
        if not pts:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        zs = [p[2] for p in pts]
        m = f.get("m")
        if f.get("_mon_lower") and m in ("roof", "fascia"):
            lower_roof_max_x = max(lower_roof_max_x, max(xs))
        if m in ("roof", "ridge", "fascia", "soffit", "rafter", "truss", "collar", "chord"):
            cx = sum(xs) / len(xs)
            cy = sum(ys) / len(ys)
            cz = sum(zs) / len(zs)
            if -185.0 < cx < 185.0 and -115.0 < cy < 55.0 and 100.0 < cz < 186.0:
                intrusions.append((m, round(cx, 1), round(cy, 1), round(cz, 1)))
        # Bug 3: south parlor window is at x=-114..-78, y=108, z=44..80
        if m in ("fascia", "soffit", "roof") and max(xs) > -114.0 and min(xs) < -78.0 and max(ys) > 106.0 and min(ys) < 135.0 and min(zs) < 120.0:
            win_fascia_min_z = min(win_fascia_min_z, min(zs))

    assert intrusions == [], f"Story-1 roof/framing intruded into Story 2: {intrusions[:5]}"
    # Lower shed roof east edge is trimmed flush at x=0 against the front porch awning
    assert lower_roof_max_x <= 0.5, f"Lower shed roof overhangs into front porch awning: max_x={lower_roof_max_x}"
    # Bug 3: eave fascia clears the 80 in top of the south parlor window
    assert win_fascia_min_z > 80.5, f"South parlor window buried by eave fascia: min_z={win_fascia_min_z}"


def test_bug2_satellite_dish_clear_of_front_porch_deck(win):
    assert win._open_preset(PRESET_NAME)
    faces = win._build_3d_faces(win._plan_roof_style(), rich=True)[0]
    sc = build_scene(faces, None, "exterior", {
        "stage": "furnished", "style": "shaded", "framing": True,
        "siding": win._est_viewer_siding(), "roof_mat": win._plan_roof_material(),
    })
    site = veg_common.site_from_scene(sc)
    assert site is not None
    _, where = veg_lot.build_props(site, veg_common.veg_tier("high"))
    assert "dish" in where
    dx, dy = where["dish"]
    assert veg_lot.deck_dist(site, dx, dy) >= veg_lot.DISH_DECK_CLEAR
    assert veg_lot._solid_dist(site, dx, dy) <= veg_lot.WALL_NEAR_SOLID


def test_bug4_file_new_resets_building_properties(win):
    assert win._open_preset("french-country.acad")
    win._set_plan_roof_style("hip")
    win._set_plan_roof_material("standing_seam")
    win._siding_from_3d("stucco")
    win._set_plan_stone_accent("lower")
    win._set_plan_glass_gable("both")
    win._plan_bldg_set("walkout", "yes")

    assert win._plan_roof_style() == "hip"
    assert win._plan_roof_material() == "standing_seam"
    assert win._est_viewer_siding() == "stucco"
    assert win._plan_stone_accent() == "lower"
    assert win._plan_bldg_get("glass_gable") == "both"
    assert win._plan_bldg_get("walkout") == "yes"

    win._canvas.new_project()

    assert win._plan_roof_style() == "gable"
    assert win._plan_roof_material() == "shingles"
    assert win._est_viewer_siding() == "lap4"
    assert win._plan_stone_accent() == "none"
    assert win._plan_bldg_get("glass_gable") is None
    assert win._plan_bldg_get("walkout") is None
    assert win._prop_bldg_roof.currentData() == "gable"
    assert win._prop_bldg_roof_mat.currentData() == "shingles"
    assert win._prop_bldg_siding.currentData() == "lap4"
    assert win._prop_bldg_stone.currentData() == "none"
    assert win._prop_bldg_glass.currentData() == "none"
    assert win._prop_bldg_walkout.currentData() == "auto"
