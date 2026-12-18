"""Regression tests for Wren's Modern Flat-Roof Contemporary walk (Dec 17, 2026)
and the 15 bundled house presets.

Covers:
  1. Front/Rear 3D orientation on modern-contemporary.acad (south covered porch door
     with omitted door_style beats north deck patio slider and west entry door).
  2. Walkout direction (Rear, Auto, Left, Right, Front) follows the plan's true
     orientation (Rear/Auto excavate north behind deck; south porch stays at grade;
     Left excavates west with no front sunken court).
  3. Deck stair-opening rail cutout (owner check): top rail, bottom rail, and infill
     are completely cut between the two flanking stair-head posts (and persist after
     save/reopen).
  4. Cable deck railing (rail_material='cable') renders horizontal stainless-steel
     cables instead of vertical balusters and respects both door and stair gaps.
  5. All 15 walk .acad drawings are bundled in assets/presets/, listed in
     File > House presets with clean names, load cleanly, and open as templates
     (project_path is None so Save never overwrites the bundled preset).
"""
from __future__ import annotations

import copy
import json
import math

import pytest
from PySide6.QtWidgets import QApplication

import canvas as canvas_mod
import drawing_library
import viewer3d as v3


def _app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win():
    _app()
    from mainwindow import MainWindow
    w = MainWindow()
    yield w
    try:
        dlg = getattr(w, "_viewer3d_dialog", None)
        if dlg is not None:
            dlg.close()
    except Exception:
        pass
    w.close()
    _app().processEvents()


MODERN_CONTEMPORARY = [
    {"type": "room", "id": "deck-n", "x": -144.0, "y": -132.0, "w": 168.0, "h": 84.0,
     "label": "", "deck_height_in": 36.0, "kind": "Deck", "rail_material": "cable", "layer_idx": 0},
    {"type": "room", "id": "base-main", "x": -216.0, "y": -48.0, "w": 396.0, "h": 204.0,
     "label": "", "_story": 0, "layer_idx": 0},
    {"type": "room", "id": "base-east", "x": 72.0, "y": -180.0, "w": 108.0, "h": 132.0,
     "label": "", "_story": 0, "layer_idx": 0},
    {"type": "room", "id": "s2-east", "x": 72.0, "y": -180.0, "w": 108.0, "h": 240.0,
     "label": "", "_story": 2, "elev_in": 192.0, "layer_idx": 0},
    {"type": "room", "id": "s1-main", "x": -216.0, "y": -60.0, "w": 396.0, "h": 216.0,
     "label": "", "elev_in": 96.0, "layer_idx": 0},
    {"type": "room", "id": "s1-east", "x": 72.0, "y": -216.0, "w": 108.0, "h": 156.0,
     "label": "", "elev_in": 96.0, "layer_idx": 0},
    {"type": "room", "id": "porch-s", "x": -108.0, "y": 156.0, "w": 156.0, "h": 60.0,
     "label": "", "elev_in": 96.0, "kind": "Porch",
     "deck_cover": {"style": "awning", "roofing": "metal", "pitch": 2.0}, "layer_idx": 0},
    {"type": "door", "id": "door-w", "x": -216.0, "y": 78.0, "width": 36.0, "height": 80.0,
     "rotation": -90.0, "door_style": "entry", "layer_idx": 0},
    # South porch entry door with door_style omitted on save (the exact bug trigger)
    {"type": "door", "id": "door-s", "x": -54.0, "y": 156.0, "width": 36.0, "height": 80.0,
     "rotation": 0.0, "layer_idx": 0},
    # North rear 6'-0" sliding patio door onto deck
    {"type": "door", "id": "door-n", "x": -78.0, "y": -60.0, "width": 72.0, "height": 80.0,
     "rotation": 0.0, "door_style": "entry", "door_type": "slider", "layer_idx": 0},
]


def _build(walkout="rear", items=None):
    return v3.build_model(
        copy.deepcopy(items if items is not None else MODERN_CONTEMPORARY),
        wall_height_in=96.0,
        roof_pitch=4,
        roof_style="flat",
        foundation="basement",
        stories=1,
        rich=True,
        walkout=walkout,
    )


def _terrain_z(faces, x, y):
    best = None
    for f in faces:
        if not (f.get("terrain") or f.get("m") == "ground"):
            continue
        vs = f["v"]
        for k in range(1, len(vs) - 1):
            (ax, ay, az), (bx, by, bz), (cx, cy, cz) = vs[0], vs[k], vs[k + 1]
            d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if abs(d) < 1e-9:
                continue
            a = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / d
            b = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / d
            c = 1.0 - a - b
            if a >= -1e-6 and b >= -1e-6 and c >= -1e-6:
                z = a * az + b * bz + c * cz
                best = z if best is None else max(best, z)
    return best


def _face_bb(f):
    xs = [p[0] for p in f["v"]]
    ys = [p[1] for p in f["v"]]
    zs = [p[2] for p in f["v"]]
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


# ── Bug 2: 3D Front / Rear orientation ──────────────────────────────────────

def test_b2_front_is_south_porch_even_without_door_style():
    items = copy.deepcopy(MODERN_CONTEMPORARY)
    assert v3.front_entry_azimuth(items) == pytest.approx(math.pi)
    assert v3.front_azimuth(items) == pytest.approx(math.pi)
    assert v3.front_direction(items) == pytest.approx((0.0, 1.0), abs=1e-9)
    front_az, _ = v3.camera_view("Front", v3.front_azimuth(items))
    rear_az, _ = v3.camera_view("Rear", v3.front_azimuth(items))
    assert math.cos(front_az - math.pi) == pytest.approx(1.0, abs=1e-4)
    assert math.cos(rear_az - 0.0) == pytest.approx(1.0, abs=1e-4)


def test_b2_swing_door_beats_slider_even_without_porch():
    items = [
        {"type": "room", "x": 0.0, "y": 0.0, "w": 240.0, "h": 180.0},
        {"type": "door", "x": 84.0, "y": 0.0, "width": 72.0, "rotation": 0.0,
         "door_style": "entry", "door_type": "slider"},
        {"type": "door", "x": 102.0, "y": 180.0, "width": 36.0, "rotation": 0.0},
    ]
    assert v3.front_entry_azimuth(items) == pytest.approx(math.pi)
    assert v3.front_direction(items) == pytest.approx((0.0, 1.0), abs=1e-9)


# ── Bug 1: Walkout direction (Rear, Auto, Left, Right, Front) ───────────────

@pytest.mark.parametrize("setting,low_dir", [
    ("rear", (0.0, -1.0)),    # north, behind rear deck
    ("auto", (0.0, -1.0)),    # auto == rear == north
    ("front", (0.0, 1.0)),    # south, front porch side
    ("left", (-1.0, 0.0)),    # west, plan's left side
    ("right", (1.0, 0.0)),    # east, plan's right side
])
def test_b1_walkout_sides_match_plan_orientation(setting, low_dir):
    items = copy.deepcopy(MODERN_CONTEMPORARY)
    wo = v3.walkout_plan(items, setting, "basement", 96.0)
    assert wo is not None
    lo, hi = wo["z_lo"], wo["z_hi"]
    house_bb = (-216.0, -216.0, 180.0, 216.0)
    probes = {
        (0.0, -1.0): (0.0, -240.0),
        (0.0, 1.0): (0.0, 240.0),
        (-1.0, 0.0): (-250.0, 0.0),
        (1.0, 0.0): (250.0, 0.0),
    }
    for d, (x, y) in probes.items():
        z = v3.walkout_terrain_z(wo, house_bb, x, y)
        if d == low_dir:
            assert z <= lo + 5.0, f"{setting}: {d} should be excavated (z={z}, lo={lo})"
        else:
            assert z >= hi - 1.0, f"{setting}: {d} should stay at normal grade (z={z}, hi={hi})"


def test_b1_rear_and_left_walkout_meshes_keep_south_porch_at_grade():
    for setting, low_pt in (("rear", (0.0, -230.0)), ("auto", (0.0, -230.0)), ("left", (-250.0, 40.0))):
        faces = _build(setting)
        south_porch = _terrain_z(faces, -30.0, 240.0)
        low_side = _terrain_z(faces, *low_pt)
        assert south_porch is not None and low_side is not None
        assert south_porch >= -8.0, f"{setting}: south front porch was excavated (z={south_porch})"
        assert low_side <= -70.0, f"{setting}: walkout side not excavated (z={low_side})"


# ── Bug 3: Deck stair-opening top & bottom rail cutout ──────────────────────

def _rail_faces_in_deck_stair_gap(faces, deck_x0, deck_x1, edge_y, stair_w, z_lo, z_hi):
    cx = (deck_x0 + deck_x1) / 2.0
    gap_x0 = cx - stair_w / 2.0 + 1.0
    gap_x1 = cx + stair_w / 2.0 - 1.0
    hits = []
    for f in faces:
        if f.get("m") != "rail":
            continue
        x0, y0, z0, x1, y1, z1 = _face_bb(f)
        if y0 <= edge_y + 1.5 and y1 >= edge_y - 1.5 and (y1 - y0) <= 4.0:
            if x1 > gap_x0 and x0 < gap_x1 and z1 > z_lo and z0 < z_hi:
                hits.append((x0, x1, z0, z1))
    return hits


def test_b3_deck_and_porch_stair_openings_cut_top_and_bottom_rails():
    faces = _build("rear")
    # North deck: x in [-144, 24], y in [-132, -48], stair on y0 == -132, width 36"
    deck_hits = _rail_faces_in_deck_stair_gap(faces, -144.0, 24.0, -132.0, 36.0, 30.0, 68.0)
    assert not deck_hits, f"Deck rail faces cross stair opening: {deck_hits}"

    # South porch: x in [-108, 48], y in [156, 216], stair on y1 == 216, width 36"
    porch_hits = _rail_faces_in_deck_stair_gap(faces, -108.0, 48.0, 216.0, 36.0, 30.0, 68.0)
    assert not porch_hits, f"Porch rail faces cross stair opening: {porch_hits}"


def test_b3_wood_deck_stair_opening_also_cut():
    items = [
        {"type": "room", "x": 0.0, "y": 0.0, "w": 240.0, "h": 180.0},
        {"type": "room", "x": 48.0, "y": -96.0, "w": 144.0, "h": 96.0,
         # Flat-coastal walk bug 1: a default 3' deck against a slab house now meets
         # the slab floor (no stair flight), so this stair-opening check uses a raised 4' deck.
         "kind": "Deck", "deck_height_in": 48.0, "rail_material": "wood"},
    ]
    faces = v3.build_model(items, wall_height_in=96.0, roof_pitch=4,
                           roof_style="gable", foundation="slab", stories=1, rich=True)
    hits = _rail_faces_in_deck_stair_gap(faces, 48.0, 192.0, -96.0, 36.0, 35.0, 75.0)
    assert not hits, f"Wood deck rail crosses stair opening: {hits}"


# ── Bug 4: Cable deck railing renders horizontal cables, not vertical balusters

def test_b4_cable_deck_uses_horizontal_cables_not_vertical_balusters():
    faces = _build("rear")
    deck_rails = [f for f in faces if f.get("m") == "rail" and _face_bb(f)[1] < -40.0]
    cable_faces = [f for f in deck_rails if f.get("cable")]
    assert len(cable_faces) >= 40, f"Expected horizontal cable faces, got {len(cable_faces)}"
    assert all(f.get("rgb") == "#b8c0c8" for f in cable_faces)

    tall_thin_balusters = []
    for f in deck_rails:
        if f.get("cable"):
            continue
        x0, y0, z0, x1, y1, z1 = _face_bb(f)
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        if dz > 20.0 and max(dx, dy) <= 1.8:
            tall_thin_balusters.append((dx, dy, dz))
    assert not tall_thin_balusters, f"Cable deck still drew vertical balusters: {tall_thin_balusters[:5]}"

    # Horizontal cables also respect the 6'-0" patio door gap on y == -48 (x in [-78, -6])
    door_cable_hits = []
    for f in cable_faces:
        x0, y0, z0, x1, y1, z1 = _face_bb(f)
        if abs((y0 + y1) / 2.0 - (-48.0)) < 2.0 and x1 > -77.0 and x0 < -7.0:
            door_cable_hits.append((x0, x1, z0, z1))
    assert not door_cable_hits, f"Cables cross patio door gap: {door_cable_hits}"


# ── Deliverable 5: 15 bundled house presets ─────────────────────────────────

EXPECTED_PRESETS = [
    ("4-Bed 2-Story", "4bed-2story.acad"),
    ("A-Frame", "a-frame.acad"),
    ("Barndominium", "barndominium.acad"),
    ("Cape Cod", "cape-cod.acad"),
    ("Colonial", "colonial.acad"),
    ("Craftsman Ranch", "craftsman-ranch.acad"),
    ("French Country", "french-country.acad"),
    ("Hillside Split-Level", "hillside-split-level.acad"),
    ("H-Plan Farmhouse", "hplan-farmhouse.acad"),
    ("Lake House", "lake-house.acad"),
    ("Mediterranean Courtyard", "mediterranean-courtyard.acad"),
    ("Modern Contemporary", "modern-contemporary.acad"),
    ("Tudor", "tudor.acad"),
    ("Victorian", "victorian.acad"),
    ("Walkout Ranch", "walkout-ranch.acad"),
]


def test_presets_all_15_bundled_and_discoverable():
    found = drawing_library.list_house_presets()
    names = [(label, p.name) for label, p in found]
    for expected in EXPECTED_PRESETS:
        assert expected in names, f"Missing preset {expected} in {names}"
    assert len(found) >= 15
    for label, p in found:
        assert p.is_file() and p.stat().st_size > 100
        data = json.loads(p.read_text(encoding="utf-8"))
        assert isinstance(data.get("items"), list) and len(data["items"]) > 0


def test_presets_menu_loads_all_15_as_templates_without_binding_save(win, monkeypatch):
    remembered = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda p: remembered.append(p))

    menu = getattr(win, "_house_presets_menu", None)
    assert menu is not None, "File > House presets menu missing"
    actions = menu.actions()
    assert len(actions) >= 15
    action_pairs = [(a.text(), a.data()) for a in actions]
    for expected in EXPECTED_PRESETS:
        assert expected in action_pairs, f"Menu missing {expected}"

    for label, filename in EXPECTED_PRESETS:
        ok = win._open_preset(filename)
        assert ok, f"Failed to open preset {label} ({filename})"
        assert win._canvas.project_path is None, f"Preset {filename} bound project_path!"
        assert len(win._scene_dicts_for_3d()) > 0, f"Preset {filename} loaded empty scene"

    assert not remembered, f"Opening presets must not mutate last_file_dir: {remembered}"


def test_modern_contemporary_preset_save_reopen_keeps_cable_and_cutout(win, tmp_path, monkeypatch):
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda p: None)
    assert win._open_preset("modern-contemporary.acad")
    out_file = tmp_path / "mc-resaved.acad"
    win._canvas.project_path = str(out_file)
    assert win._canvas.save_project()
    assert win._canvas.open_project(str(out_file))
    items = win._scene_dicts_for_3d()
    assert v3.front_direction(items) == pytest.approx((0.0, 1.0), abs=1e-9)
    faces = v3.build_model(items, wall_height_in=96.0, roof_pitch=4,
                           roof_style="flat", foundation="basement",
                           stories=1, rich=True, walkout="rear")
    assert not _rail_faces_in_deck_stair_gap(faces, -144.0, 24.0, -132.0, 36.0, 30.0, 68.0)
    assert any(f.get("cable") for f in faces if f.get("m") == "rail")
