
# -*- coding: utf-8 -*-
"""Ranch with Walkout Basement walk 2026-12-17 (Wren, on 9ec1638): 3 bugs.

Self-contained geometry matching Wren's walkout-ranch.acad (inches, +y = south):
  - Main E-W body 44' x 22' (-264..264, -120..144) with basement rooms below
  - North rear wing 14' x 12' (-192..-24, -264..-120), basement below
  - SW front wing 14' x 8', SE bay 5' x 4'
  - Covered south front Porch 14' x 6' (-72..96, 144..216) with the 36" entry door
  - Uncovered north rear Deck 14' x 10' (-24..144, -240..-120), wood rail
  - 6'-0" patio door on the main north wall (x 24..96, y -120) onto the deck
  - 36" window on the main north wall east of the deck (x 186..222)
"""
from __future__ import annotations

import copy
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

import viewer3d as v3


def _room(id_, x, y, w, h, **kw):
    d = {"type": "room", "id": id_, "x": x, "y": y, "w": w, "h": h, "label": "", "layer_idx": 0}
    d.update(kw)
    return d


WALKOUT_RANCH = [
    _room("main", -264.0, -120.0, 528.0, 264.0, roof_pitch=4),
    _room("rear", -192.0, -264.0, 168.0, 144.0, ridge_dir="y"),
    _room("sw", -264.0, 144.0, 168.0, 96.0, ridge_dir="y"),
    _room("se", 144.0, 144.0, 60.0, 48.0, ridge_dir="y"),
    _room("porch", -72.0, 144.0, 168.0, 72.0, kind="Porch",
          deck_cover={"style": "awning", "roofing": "metal", "pitch": 2.0}),
    _room("deck", -24.0, -240.0, 168.0, 120.0, deck_height_in=36.0, kind="Deck"),
    _room("b_main", -264.0, -120.0, 528.0, 264.0, _story=0),
    _room("b_rear", -192.0, -264.0, 168.0, 144.0, _story=0),
    {"type": "door", "id": "entry", "x": 30.0, "y": 144.0, "width": 36.0, "height": 80.0,
     "rotation": 180.0, "door_style": "entry", "layer_idx": 0},
    {"type": "door", "id": "patio", "x": 24.0, "y": -120.0, "width": 72.0, "height": 80.0,
     "rotation": 0.0, "door_style": "entry", "layer_idx": 0},
    {"type": "window", "id": "se_bay_s", "x1": 186.0, "y1": 192.0, "x2": 150.0, "y2": 192.0,
     "height": 36.0, "layer_idx": 0},
    {"type": "window", "id": "sw_s", "x1": -162.0, "y1": 240.0, "x2": -198.0, "y2": 240.0,
     "height": 36.0, "layer_idx": 0},
    {"type": "window", "id": "east", "x1": 264.0, "y1": -6.0, "x2": 264.0, "y2": 30.0,
     "height": 36.0, "layer_idx": 0},
    {"type": "window", "id": "west", "x1": -264.0, "y1": 30.0, "x2": -264.0, "y2": -6.0,
     "height": 36.0, "layer_idx": 0},
    {"type": "window", "id": "rear_wing_n", "x1": -126.0, "y1": -264.0, "x2": -90.0, "y2": -264.0,
     "height": 36.0, "layer_idx": 0},
    {"type": "window", "id": "rear_wing_w", "x1": -192.0, "y1": -174.0, "x2": -192.0, "y2": -210.0,
     "height": 36.0, "layer_idx": 0},
    {"type": "window", "id": "north_e", "x1": 186.0, "y1": -120.0, "x2": 222.0, "y2": -120.0,
     "height": 36.0, "layer_idx": 0},
]

POLE = {"deck_cover": None, "deck_surface": None}


def _build(walkout="rear", items=None):
    return v3.build_model(copy.deepcopy(items or WALKOUT_RANCH), wall_height_in=96.0,
                          roof_pitch=4, roof_style="gable", foundation="basement",
                          stories=1, rich=True, walkout=walkout)


def _terrain_z(faces, x, y):
    """Highest walkout terrain under plan point (x, y) (point-in-triangle)."""
    best = None
    for f in faces:
        if not f.get("terrain"):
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


# ── bug 1: Walkout sides follow the plan's own Front / Rear / Left / Right ──

def test_b1_front_is_the_south_porch_side():
    assert v3.front_direction(WALKOUT_RANCH) == (0.0, 1.0)


@pytest.mark.parametrize("setting,low_dir", [
    ("rear", (0.0, -1.0)),    # north, behind the rear deck
    ("auto", (0.0, -1.0)),
    ("front", (0.0, 1.0)),    # south, the porch side
    ("left", (-1.0, 0.0)),    # west: sheet left when the south front is at the bottom
    ("right", (1.0, 0.0)),    # east
])
def test_b1_walkout_side_follows_plan_orientation(setting, low_dir):
    items = copy.deepcopy(WALKOUT_RANCH)
    wo = v3.walkout_plan(items, setting, "basement", 96.0)
    lo = wo["z_lo"]
    probes = {(0.0, -1.0): (60.0, -330.0), (0.0, 1.0): (60.0, 330.0),
              (-1.0, 0.0): (-330.0, 0.0), (1.0, 0.0): (330.0, 0.0)}
    for d, (x, y) in probes.items():
        z = v3.walkout_terrain_z(wo, (-264.0, -264.0, 264.0, 240.0), x, y)
        if d == low_dir:
            assert z <= lo + 1.0, f"{setting}: side {d} should be the low walkout grade, z={z}"
        else:
            assert z >= wo["z_hi"] - 1.0, f"{setting}: side {d} should keep normal grade, z={z}"


def test_b1_rear_walkout_terrain_mesh_low_at_north_high_at_south():
    faces = _build("rear")
    assert [f for f in faces if f.get("terrain")], "walkout terrain is built"
    north = _terrain_z(faces, 0.0, -250.0)   # cut along the rear wing's north wall
    south = _terrain_z(faces, 0.0, 300.0)
    assert north is not None and south is not None
    assert north <= -80.0, f"north rear not excavated: {north}"
    assert north < south - 60.0
    assert south >= -8.0, f"south front excavated: {south}"


def test_b1_plan_without_entry_keeps_sheet_sides():
    items = [d for d in copy.deepcopy(WALKOUT_RANCH) if d["type"] != "door"]
    items = [d for d in items if d.get("kind") != "Porch"]
    assert v3.front_direction(items) is None
    assert v3.walkout_plan(items, "rear", "basement", 96.0)["side"] == "rear"
    assert v3.walkout_plan(items, "left", "basement", 96.0)["side"] == "left"


def test_b1_north_front_plan_keeps_rear_at_sheet_bottom():
    # Mirror the plan in y: the porch / entry go north, so Rear is the sheet bottom (+y).
    items = copy.deepcopy(WALKOUT_RANCH)
    for d in items:
        if d["type"] == "room":
            d["y"] = -(d["y"] + d["h"])
        elif d["type"] == "door":
            d["y"] = -d["y"]
            d["rotation"] = -float(d.get("rotation", 0.0))
        elif d["type"] == "window":
            d["y1"], d["y2"] = -d["y1"], -d["y2"]
    fd = v3.front_direction(items)
    if fd == (0.0, -1.0):
        assert v3.walkout_plan(items, "rear", "basement", 96.0)["side"] == "rear"
        assert v3.walkout_plan(items, "front", "basement", 96.0)["side"] == "front"


# ── bug 2: deck railing leaves a gap across the 6'-0" rear patio door ──

def _house_edge_rails(faces):
    out = []
    for f in faces:
        if f.get("m") != "rail":
            continue
        ys = [p[1] for p in f["v"]]
        if min(ys) > -128.0 and max(ys) < -112.0:
            xs = [p[0] for p in f["v"]]
            out.append((min(xs), max(xs), min(p[2] for p in f["v"]), max(p[2] for p in f["v"])))
    return out


def test_b2_rear_deck_railing_gaps_the_patio_door():
    faces = _build("rear")
    rails = _house_edge_rails(faces)
    assert rails, "rear deck has railing"
    crossing = [r for r in rails if r[1] > 24.0 + 1.0 and r[0] < 96.0 - 1.0]
    assert not crossing, f"railing crosses the 6'-0\" patio door: {crossing}"
    # railing still runs along the house-side edge either side of the door
    assert any(r[0] <= -20.0 and r[1] >= 22.0 for r in rails)
    assert any(r[0] <= 98.0 and r[1] >= 140.0 for r in rails)


def test_b2_door_gap_helper_only_matches_doors_on_a_deck_edge():
    gaps = v3._deck_door_gaps((-24.0, -240.0, 144.0, -120.0), WALKOUT_RANCH)
    assert len(gaps) == 1
    gx0, _gy0, gx1, _gy1 = gaps[0]
    assert abs(gx0 - 24.0) < 0.1 and abs(gx1 - 96.0) < 0.1
    # the front entry door is far from the rear deck: no gap there
    assert v3._deck_door_gaps((-24.0, -240.0, 144.0, -120.0),
                              [d for d in WALKOUT_RANCH if d.get("id") != "patio"]) == []


def test_b2_deck_stair_side_unchanged():
    import takeoff_rules as dd
    deck = next(d for d in WALKOUT_RANCH if d["id"] == "deck")
    house = [d for d in WALKOUT_RANCH if d["type"] == "room" and d.get("kind") not in ("Deck",)]
    lay = dd.design_deck(copy.deepcopy(deck), copy.deepcopy(house), None, [])
    assert v3._deck_stair_side(lay, house) in ("x0", "x1", "y0")


# ── bug 3: downspouts never cross a window or door ──

def _gutter_verticals(sc):
    import numpy as np
    out = []
    for m in sc.meshes:
        if m.part != "gutter":
            continue
        A = np.asarray(m.verts)[:, 0:3].astype(float)
        idx = np.asarray(m.index).reshape(-1, 3)
        n = len(A)
        par = list(range(n))

        def f(i):
            while par[i] != i:
                par[i] = par[par[i]]
                i = par[i]
            return i
        pos = {}
        for i, p in enumerate(A):
            k = tuple(np.round(p, 2))
            if k in pos:
                par[f(i)] = f(pos[k])
            else:
                pos[k] = i
        for t in idx:
            par[f(t[0])] = f(t[1])
            par[f(t[1])] = f(t[2])
        comps = {}
        for i in range(n):
            comps.setdefault(f(i), []).append(i)
        for ids in comps.values():
            P = A[ids]
            mn, mx = P.min(axis=0), P.max(axis=0)
            if mx[1] - mn[1] > 60.0 and mx[0] - mn[0] < 12.0 and mx[2] - mn[2] < 12.0:
                out.append((mn[0], mx[0], mn[2], mx[2], mn[1], mx[1]))   # x, plan y, height
    return out


def test_b3_north_rear_window_east_of_deck_clear_of_downspouts():
    import scene3d
    faces = _build("rear")
    sc = scene3d.build_scene(faces, mode="exterior")
    spouts = _gutter_verticals(sc)
    assert spouts, "downspouts are drawn"
    north = [s for s in spouts if -146.0 <= s[2] and s[3] <= -134.0]
    assert north, "north eave has downspouts"
    for x0, x1, *_ in north:
        assert x1 <= 187.2 or x0 >= 220.8, f"downspout x {x0}..{x1} crosses north window"


def test_b3_no_downspout_crosses_any_opening_in_elevation():
    import scene3d
    faces = _build("rear")
    sc = scene3d.build_scene(faces, mode="exterior")
    spouts = _gutter_verticals(sc)
    openings = []
    for f in faces:
        if f.get("m") in ("glass", "door"):
            vs = f["v"]
            openings.append((min(p[0] for p in vs), max(p[0] for p in vs),
                             min(p[1] for p in vs), max(p[1] for p in vs)))
    for sx0, sx1, sy0, sy1, *_ in spouts:
        cx, cy = (sx0 + sx1) / 2.0, (sy0 + sy1) / 2.0
        for ox0, ox1, oy0, oy1 in openings:
            if ox1 - ox0 >= oy1 - oy0:        # opening on a wall running along x
                if abs(cy - (oy0 + oy1) / 2.0) <= 30.0:
                    assert sx1 <= ox0 or sx0 >= ox1, (sx0, sx1, cy, ox0, ox1, oy0)
            else:                              # opening on a wall running along y
                if abs(cx - (ox0 + ox1) / 2.0) <= 30.0:
                    assert sy1 <= oy0 or sy0 >= oy1, (sy0, sy1, cx, oy0, oy1, ox0)


def test_b3_downspout_spot_sees_window_behind_the_eave():
    import scene3d
    # downspout at d=0 (eave), window on the wall 18 in back (d=-18)
    win_box = [(10.0, 30.0, -19.0, -17.0, 30.0, 70.0)]
    P = lambda s, d: (s, d)
    s = scene3d._downspout_spot(15.0, 0.0, 100.0, 0.0, 0.0, 90.0, P, win_box)
    assert s is not None and (s + 3.0 <= 7.0 or s >= 33.0)

