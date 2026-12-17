# -*- coding: utf-8 -*-
"""French Country multi-wing ranch walk regression tests (all 7 items from Wren's walk on a10e12b).

Self-contained geometry matching the French Country multi-wing ranch:
  - Main E-W body: 48' x 20' (-288..288, -96..144), pitch 6/12
  - Rear N-S north wing: 16' x 16' (-72..120, -288..-96), ridge_dir='y'
  - Large SW front wing: 12' x 8' (-240..-96, 144..240), ridge_dir='y'
  - Small SE front bay: 5' x 4' (168..228, 144..192), ridge_dir='y'
  - Covered south front Porch: 12' x 6' (-48..96, 144..216), Cover = Awning, shingle
  - Uncovered north rear Deck: 12' x 10' (120..264, -216..-96), Railing = wood
"""
from __future__ import annotations

import copy
import json
import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

import viewer3d as v3


FRENCH_COUNTRY = [
    {"type": "room", "id": "main", "x": -288.0, "y": -96.0, "w": 576.0, "h": 240.0,
     "label": "", "roof_pitch": 6, "layer_idx": 0},
    {"type": "room", "id": "rear", "x": -72.0, "y": -288.0, "w": 192.0, "h": 192.0,
     "label": "", "ridge_dir": "y", "layer_idx": 0},
    {"type": "room", "id": "sw", "x": -240.0, "y": 144.0, "w": 144.0, "h": 96.0,
     "label": "", "ridge_dir": "y", "layer_idx": 0},
    {"type": "room", "id": "se", "x": 168.0, "y": 144.0, "w": 60.0, "h": 48.0,
     "label": "", "ridge_dir": "y", "layer_idx": 0},
    {"type": "room", "id": "porch", "x": -48.0, "y": 144.0, "w": 144.0, "h": 72.0,
     "label": "", "kind": "Porch",
     "deck_cover": {"style": "awning", "roofing": "shingles", "pitch": 2.0}, "layer_idx": 0},
    {"type": "room", "id": "deck", "x": 120.0, "y": -216.0, "w": 144.0, "h": 120.0,
     "label": "", "deck_height_in": 36.0, "kind": "Deck", "rail_material": "wood",
     "layer_idx": 0},
    # Saved with door_style='overhead' as in the walk file (bug 1 repro)
    {"type": "door", "id": "d_entry", "x": 54.0, "y": 144.0, "width": 36.0, "height": 84.0,
     "rotation": 180.0, "door_style": "overhead", "layer_idx": 0},
    {"type": "door", "id": "d_patio", "x": 120.0, "y": -192.0, "width": 72.0, "height": 84.0,
     "rotation": 90.0, "door_style": "overhead", "layer_idx": 0},
    # SE bay south window (6" from west corner, 18" from east corner)
    {"type": "window", "id": "w_se_s", "x1": 210.0, "y1": 192.0, "x2": 174.0, "y2": 192.0,
     "height": 36.0, "layer_idx": 0},
]


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QMessageBox
    import canvas
    qapp = _app()
    monkeypatch.setenv("DENNCAD_DEFAULTS", str(tmp_path / "defaults.json"))
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "ini"))
    monkeypatch.setattr(canvas, "remember_file_dir", lambda *_a, **_k: None)
    for n in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    from mainwindow import MainWindow
    w = MainWindow()
    w.resize(1600, 900)
    qapp.processEvents()
    yield w
    w._canvas._undo_stack.setClean()
    w._est_settings_dirty = False
    if getattr(w, "_viewer3d_dialog", None) is not None:
        w._viewer3d_dialog.close()
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _open(win, tmp_path, items=None, est=None, name="fc.acad"):
    p = tmp_path / name
    doc = {
        "version": 3,
        "schema": "denncad-v3-hosted-openings",
        "scale_ratio": 48.0,
        "paper_w": 8.5,
        "paper_h": 11.0,
        "layers": [{"name": "Layer 0", "visible": True, "locked": False}],
        "items": copy.deepcopy(FRENCH_COUNTRY if items is None else items),
        "estimator": dict({
            "building_type": "building",
            "ceiling_ht_ft": 8.0,
            "rafter_overhang_ft": 1.5,
            "stick_roof_style": "gable",
            "glass_gable": "front",
        }, **(est or {})),
    }
    p.write_text(json.dumps(doc), encoding="utf-8")
    assert win._canvas.open_project(str(p))
    _app().processEvents()
    return win._canvas


# ── Bug 1: Front/Rear orientation + Front gable glass + OHD width combo reset ──

def test_b1_front_faces_south_porch_even_when_door_saved_overhead():
    items = copy.deepcopy(FRENCH_COUNTRY)
    assert v3.front_entry_azimuth(items) == pytest.approx(math.pi)
    assert v3.front_azimuth(items) == pytest.approx(math.pi)
    fx, fy = v3.front_direction(items)
    assert (fx, fy) == pytest.approx((0.0, 1.0), abs=1e-9)


def test_b1_front_faces_south_with_standard_entry_door():
    items = copy.deepcopy(FRENCH_COUNTRY)
    for d in items:
        if d.get("id") == "d_entry":
            d["door_style"] = "entry"
        elif d.get("id") == "d_patio":
            d["door_style"] = "glass"
    assert v3.front_entry_azimuth(items) == pytest.approx(math.pi)
    assert v3.front_direction(items) == pytest.approx((0.0, 1.0), abs=1e-9)


def test_b1_front_gable_glass_lands_on_south_not_north_rear_wing():
    faces = v3.build_model(copy.deepcopy(FRENCH_COUNTRY), 96.0, 6.0, True, "gable",
                           eave_in=18.0, pole={"glass_gable": "front"})
    gg = [f for f in faces if f.get("glass_gable")]
    assert gg, "expected Front gable glass faces"
    for f in gg:
        ys = [float(v[1]) for v in f["v"]]
        assert min(ys) > 0.0, f"Front gable glass landed on north rear wing: y={ys}"


def test_b1_front_camera_and_ohd_width_reset(win, tmp_path):
    _open(win, tmp_path)
    win._act_show_3d()
    _app().processEvents()
    dlg = win._viewer3d_dialog
    dlg._camview.setCurrentText("Front")
    _app().processEvents()
    az_f = dlg._view._cam["az"]
    want_f, _ = v3.camera_view("Front", math.pi)
    assert math.cos(az_f - want_f) > 0.99

    # Switching from an OHD width to a non-OHD width must reset _door_style off 'overhead'
    ohd_idx = next(i for i in range(win._cmb_door.count()) if "OHD" in win._cmb_door.itemText(i))
    non_idx = next(i for i in range(win._cmb_door.count()) if "OHD" not in win._cmb_door.itemText(i))
    win._on_door_width_changed(ohd_idx)
    assert win._canvas._door_style == "overhead"
    win._on_door_width_changed(non_idx)
    assert win._canvas._door_style != "overhead"


# ── Bug 2 & 3: Hip roof exact straight skeleton (no rear-wing gap, no SE bay diagonal slab) ──

def test_b2_b3_hip_no_stray_slab_and_watertight_area():
    items = copy.deepcopy(FRENCH_COUNTRY)
    rects = v3._hip_room_rects(items, 6.0)
    roofs, _pieces = v3._hip_solve(rects, 96.0, 18.0)
    assert len(roofs) >= 12
    # Main body 20' span at 6/12 -> 10' * 6" = 60" rise -> max z = 96 + 60 = 156.0
    max_z = max(v3._pz(pl, x, y) for pl, poly in roofs for x, y in poly)
    min_z = min(v3._pz(pl, x, y) for pl, poly in roofs for x, y in poly)
    assert max_z == pytest.approx(156.0, abs=0.5), f"Stray slab rose to z={max_z}"
    assert min_z == pytest.approx(87.0, abs=0.5), f"Unexpected eave z={min_z}"

    # Total roof XY area matches offset footprint ring area exactly (no gaps or overlapping slabs)
    loops = v3._trace(v3._covered(v3._norm_rects(rects)))
    ring, _drop = v3._safe_offset_ring(v3._ring_from_loop(loops[0]), 18.0)
    ring_area = abs(v3._shoelace([(p[0], p[1]) for p in ring]))
    tot_area = sum(abs(v3._shoelace(poly)) for _pl, poly in roofs)
    assert tot_area == pytest.approx(ring_area, rel=0.01)


def test_b2_b3_hip_build_model_all_wings_hip_no_z195_slab():
    faces = v3.build_model(copy.deepcopy(FRENCH_COUNTRY), 96.0, 6.0, True, "hip", eave_in=18.0)
    roof_faces = [f for f in faces if f.get("m") == "roof"]
    assert roof_faces
    max_z = max(float(v[2]) for f in roof_faces for v in f["v"])
    assert max_z <= 157.0, f"Hip roof has face poking above main ridge: max_z={max_z}"
    # No stray gable wall faces poking up through the Hip roof on any wing
    gable_faces = [f for f in faces if f.get("m") == "gable"]
    assert not gable_faces, f"Unexpected gable faces on all-Hip multi-wing plan: {len(gable_faces)}"


# ── Bug 4: Shed overrun + rear inside-corner notch ──

def test_b4_wing_rects_exact_and_shed_does_not_overrun_porch_or_notch():
    items = copy.deepcopy(FRENCH_COUNTRY)
    pcs = v3._wing_roof_pieces(items, 96.0, 6.0, 18.0) or []
    assert len(pcs) == 4
    # Main body must be 576x240 (y=-96..144), not 576x288 swallowing the south porch
    main = max(pcs, key=lambda q: q["w"] * q["h"])
    assert (main["x"], main["y"], main["w"], main["h"]) == pytest.approx((-288.0, -96.0, 576.0, 240.0))
    # Rear wing must be exact 192x192 (x=-72..120), not widened into x=-96..-72
    rear = min(pcs, key=lambda q: q["y"])
    assert (rear["x"], rear["y"], rear["w"], rear["h"]) == pytest.approx((-72.0, -288.0, 192.0, 192.0))

    faces = v3.build_model(items, 96.0, 6.0, True, "shed", eave_in=18.0)
    roofs = [f for f in faces if f.get("m") == "roof"]
    # No house shed roof face covers the middle of the south porch (x=24, y=180)
    for f in roofs:
        xs = [float(v[0]) for v in f["v"]]
        ys = [float(v[1]) for v in f["v"]]
        zs = [float(v[2]) for v in f["v"]]
        # Porch awning cover sits around z~96..108; main shed high wall would be z>180
        if min(xs) <= 24.0 <= max(xs) and min(ys) <= 180.0 <= max(ys):
            assert max(zs) < 130.0, f"Main shed slab overran south porch: z={zs}"


# ── Bug 5: A-frame rear wing diagonal valley tie-in (no butt joint) ──

def test_b5_aframe_rear_wing_runs_ns_and_ties_into_main_roof():
    items = copy.deepcopy(FRENCH_COUNTRY)
    pcs = v3._wing_roof_pieces(items, 96.0, 6.0, 18.0) or []
    fs = v3._tied_shape_wing_faces(pcs, 96.0, 6.0, 18.0, "aframe", 1)
    # Rear wing piece index is 1: its roof slopes must extend past y=-96 into main roof
    # and have ridge running along y (N-S)
    rear_roof = [f for f in fs if f.get("m") == "roof" and f.get("_piece_idx") == 1]
    assert rear_roof
    assert v3._roof_axis_of_faces(rear_roof) == "y"
    max_y = max(float(v[1]) for f in rear_roof for v in f["v"])
    assert max_y > -60.0, f"A-frame rear wing did not extend into main roof: max_y={max_y}"
    # No rear-wing gable end wall left standing at the junction line y=-96
    rear_gables = [f for f in fs if f.get("m") == "gable" and f.get("_piece_idx") == 1
                   and not f.get("aframe_wing")]
    for g in rear_gables:
        ys = [float(v[1]) for v in g["v"]]
        assert max(ys) < -280.0, f"Exposed interior gable wall on A-frame rear wing: y={ys}"


# ── Bug 6: Gambrel rear wing tie-in & Mansard SE bay unburied ──

def test_b6_gambrel_rear_wing_ties_into_main_gambrel():
    items = copy.deepcopy(FRENCH_COUNTRY)
    pcs = v3._wing_roof_pieces(items, 96.0, 6.0, 18.0) or []
    fs = v3._tied_shape_wing_faces(pcs, 96.0, 6.0, 18.0, "gambrel", 1)
    rear_roof = [f for f in fs if f.get("m") == "roof" and f.get("_piece_idx") == 1]
    assert rear_roof
    max_y = max(float(v[1]) for f in rear_roof for v in f["v"])
    assert max_y > -60.0, f"Gambrel rear wing did not extend into main gambrel: max_y={max_y}"
    rear_gables = [f for f in fs if f.get("m") == "gable" and f.get("_piece_idx") == 1]
    for g in rear_gables:
        ys = [float(v[1]) for v in g["v"]]
        assert max(ys) < -280.0, f"Exposed interior gable wall on Gambrel rear wing: y={ys}"


def test_b6_mansard_does_not_bury_se_bay():
    items = copy.deepcopy(FRENCH_COUNTRY)
    pcs = v3._wing_roof_pieces(items, 96.0, 6.0, 18.0) or []
    fs = v3._tied_shape_wing_faces(pcs, 96.0, 6.0, 18.0, "mansard", 1)
    main_roof = [f for f in fs if f.get("m") == "roof" and f.get("_piece_idx") == 0]
    se_idx = next(i for i, q in enumerate(pcs) if abs(q["x"] - 168.0) < 1.0)
    se_roof = [f for f in fs if f.get("m") == "roof" and f.get("_piece_idx") == se_idx]
    assert main_roof and se_roof
    main_max_y = max(float(v[1]) for f in main_roof for v in f["v"])
    se_max_y = max(float(v[1]) for f in se_roof for v in f["v"])
    # Main mansard overhang stops near y=150.3 (not 198!), leaving the SE bay (to y=198.3) clear
    assert main_max_y < 155.0, f"Main mansard overruns SE bay: main_max_y={main_max_y}"
    assert se_max_y > 192.0, f"SE bay mansard roof missing/buried: se_max_y={se_max_y}"


# ── Bug 7 (Minor): SE bay south window shutter stays clear of 4" corner trim board ──

def test_b7_bay_shutter_clears_corner_trim_board():
    faces = []
    # SE bay south wall: length=60", window at s=6..42 (6" from left corner, 18" from right corner)
    P = lambda s, d, z: (s, d, z)
    v3._add_shutters(faces, P, 6.0, 42.0, 36.0, 72.0, 1.0, 2.0, 1, "louver",
                     [(6.0, 42.0)], 60.0)
    shutter_faces = [f for f in faces if f.get("m") == "shutter"]
    assert shutter_faces, "Expected right shutter to fit cleanly when narrowed clear of corner trim"
    max_s = max(float(v[0]) for f in shutter_faces for v in f["v"])
    min_s = min(float(v[0]) for f in shutter_faces for v in f["v"])
    # Must stop clear of the 4.0" outside corner trim board on both ends
    assert min_s >= v3.HOUSE_CORNER_REVEAL_IN
    assert max_s <= 60.0 - v3.HOUSE_CORNER_REVEAL_IN
