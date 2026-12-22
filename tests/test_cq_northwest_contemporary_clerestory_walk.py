"""Regression tests for Wren Walk #57 - Northwest Contemporary Clerestory (Batch 55).

Covers:
1. Preset #56 (Northwest Contemporary Clerestory) bundled byte-identically,
   registered in drawing_library.py, 56 total presets, clean load with no
   " *" unsaved marker.
2. 3D Framing: on the 2-story 36' x 24' main block with the 3/12 west-sloping
   Shed (slope_dir=1), the east high-edge clerestory wall and the north/south
   rake walls are framed with studs from the Story-2 top plate (192") up to the
   underside of the shed rafters (no 3-4 ft open gap). Checked for all four
   slope_dir orientations (0..3) on the same plan.
3. 3D Furnished: gutters / downspouts on the Shed roofs sit only on the low
   eave edge, never on the high clerestory edge, for all four slope_dir values.
"""
from __future__ import annotations

import copy
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PRESET_NAME = "northwest-contemporary-clerestory.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
SOURCE_PATH = Path(r"C:\Users\Jduir\wren-walk\denncad-preset-drawings") / PRESET_NAME
EXPECTED_SHA = "ac5589c2d49a3a9bcac0d33dbc339c8f17ec36a6324c246502ab098554a28d5f"

# Main 2-story block: x -312..120, y -156..132, Story-2 plate 192", 3/12 over 432".
MX0, MX1, MY0, MY1 = -312.0, 120.0, -156.0, 132.0
PLATE2 = 192.0
SLOPE = 3.0 / 12.0
RAFTER_D = 7.25


def _window():
    """Fresh MainWindow per test; nothing kept in module globals so
    tests/conftest.py's per-test top-level reaper closes it cleanly."""
    from tests._offscreen import app
    app()
    from mainwindow import MainWindow

    return MainWindow()


def _variant(tmp_path, slope_dir):
    if slope_dir == 1:
        return PRESET_PATH
    data = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    hit = 0
    for it in data["items"]:
        if it.get("type") == "roof" and it.get("roof_style") == "shed" and it.get("_story") == 2:
            it["slope_dir"] = slope_dir
            hit += 1
    assert hit == 1
    out = tmp_path / f"nwcc-sd{slope_dir}.acad"
    out.write_text(json.dumps(data), encoding="utf-8")
    return out


def _open_faces(path):
    w = _window()
    assert w._canvas.open_project(str(path))
    return w, w._build_3d_faces("", rich=True)[0]


def _bbox(face):
    vs = face.get("v", ())
    return (min(p[0] for p in vs), max(p[0] for p in vs),
            min(p[1] for p in vs), max(p[1] for p in vs),
            min(p[2] for p in vs), max(p[2] for p in vs))


def _studs(faces):
    sf = [f for f in faces if f.get("shed_stud") and f.get("v")]
    assert len(sf) % 6 == 0
    out = []
    for i in range(0, len(sf), 6):
        g = [_bbox(f) for f in sf[i:i + 6]]
        out.append((min(b[0] for b in g), max(b[1] for b in g),
                    min(b[2] for b in g), max(b[3] for b in g),
                    min(b[4] for b in g), max(b[5] for b in g)))
    return out


def _roof_top(sd, x, y):
    if sd == 1:
        return PLATE2 + (x - MX0) * SLOPE
    if sd == 3:
        return PLATE2 + (MX1 - x) * SLOPE
    if sd == 0:
        return PLATE2 + (MY1 - y) * SLOPE
    return PLATE2 + (y - MY0) * SLOPE


# -- 1. Preset #56 bundled & registered, clean load ----------------------------

def test_preset56_bundled_registered_and_clean_load():
    import drawing_library

    assert PRESET_PATH.is_file(), f"Missing {PRESET_PATH}"
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == 6262
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA
    if SOURCE_PATH.is_file():
        assert SOURCE_PATH.read_bytes() == raw, "Bundled preset differs from Wren's saved drawing"

    assert ("Northwest Contemporary Clerestory", PRESET_NAME) in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [p.name for _lbl, p in presets]
    assert PRESET_NAME in names
    assert len(presets) == 57, f"Expected 57 presets, got {len(presets)}: {names}"
    assert drawing_library.house_preset_path(PRESET_NAME) == PRESET_PATH
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 57

    data = json.loads(raw.decode("utf-8"))
    roofs = [it for it in data["items"] if it.get("type") == "roof"]
    assert sorted((r.get("slope_dir"), r.get("_story")) for r in roofs) == [(1, 2), (3, None)]
    assert all(r.get("roof_style") == "shed" and r.get("pitch") == 3 for r in roofs)

    w = _window()
    assert w._canvas.open_project(str(PRESET_PATH))
    w._sync_title()
    title = w.windowTitle()
    assert PRESET_NAME in title, title
    assert "Untitled" not in title, title
    assert not title.rstrip().endswith("*"), f"Dirty flag on clean preset load: {title!r}"
    assert not w._document_is_dirty()


# -- 2. Framing: clerestory + rake studs reach the shed rafters -----------------

@pytest.mark.parametrize("slope_dir", [0, 1, 2, 3])
def test_shed_clerestory_and_rake_studs_reach_rafters(tmp_path, slope_dir):
    from scene3d import build_scene

    _w, faces = _open_faces(_variant(tmp_path, slope_dir))
    studs = [b for b in _studs(faces)
             if b[4] >= PLATE2 - 0.1 and b[0] >= MX0 - 3 and b[1] <= MX1 + 3
             and b[2] >= MY0 - 3 and b[3] <= MY1 + 3]
    assert studs, "No clerestory / rake studs on the 2-story shed block"

    walls = defaultdict(list)
    for b in studs:
        if abs((b[1] - b[0]) - 3.5) < 0.1:      # depth across wall along x -> E/W wall
            walls[("x", round((b[0] + b[1]) / 2, 1))].append(b)
        else:
            walls[("y", round((b[2] + b[3]) / 2, 1))].append(b)

    if slope_dir in (1, 3):
        high = ("x", MX1 if slope_dir == 1 else MX0)
        rakes = [("y", MY0), ("y", MY1)]
        span = MX1 - MX0
    else:
        high = ("y", MY0 if slope_dir == 0 else MY1)
        rakes = [("x", MX0), ("x", MX1)]
        span = MY1 - MY0
    rise = span * SLOPE

    assert high in walls, (high, sorted(walls))
    hw = walls[high]
    assert len(hw) >= 15, len(hw)
    for b in hw:
        assert b[4] == pytest.approx(PLATE2, abs=0.1)
        # Full clerestory height: up to the rafter underside at the high edge.
        assert b[5] == pytest.approx(PLATE2 + rise - RAFTER_D, abs=0.5), b

    for rk in rakes:
        assert rk in walls, (rk, sorted(walls))
        rw = walls[rk]
        assert len(rw) >= 10, (rk, len(rw))
        tops = []
        for b in rw:
            cx, cy = (b[0] + b[1]) / 2.0, (b[2] + b[3]) / 2.0
            expect = _roof_top(slope_dir, cx, cy) - RAFTER_D
            assert b[4] == pytest.approx(PLATE2, abs=0.1)
            assert b[5] == pytest.approx(expect, abs=1.0), (rk, b, expect)
            tops.append(b[5])
        # Rake studs climb with the slope all the way to the high edge.
        assert max(tops) >= PLATE2 + rise - RAFTER_D - 6.0, (rk, max(tops))

    framing = build_scene(faces, None, "exterior", {"stage": "framing", "style": "shaded", "framing": True})
    assert any(m.part == "gable_stud" for m in framing.meshes), "Shed wall studs missing in Framing"
    furnished = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True})
    assert not any(m.part == "gable_stud" for m in furnished.meshes), "Framing studs leak into Furnished"


def test_deck_shed_sections_get_no_wall_studs():
    # Open deck / lean-to shed roofs (posts + header) stay unframed by wall studs.
    for name in ("pole-barn-rv-boat-storage.acad", "gambrel-metal-barndominium.acad"):
        _w, faces = _open_faces(REPO / "assets" / "presets" / name)
        assert not [f for f in faces if f.get("shed_stud")], name


# -- 3. Furnished: gutters / downspouts only on the low shed eave ---------------

def _gutter_points(faces):
    import numpy as np
    from scene3d import build_scene

    sc = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True})
    pts = []
    for m in sc.meshes:
        if m.part == "gutter":
            v = np.asarray(m.verts)[:, :3]
            # Quick 3D meshes are Y-up: (x, z, y).
            pts.extend((float(p[0]), float(p[2]), float(p[1])) for p in v)
    return pts


@pytest.mark.parametrize("slope_dir", [0, 1, 2, 3])
def test_shed_downspouts_only_on_low_eave(tmp_path, slope_dir):
    _w, faces = _open_faces(_variant(tmp_path, slope_dir))
    high = [f for f in faces if f.get("part") == "shed_high_fascia"]
    assert len(high) == 2, len(high)          # main block + east wing high edges

    pts = _gutter_points(faces)
    assert pts, "No gutters built"
    feet = [p for p in pts if p[2] < 3.0]
    assert feet, "No downspouts built"

    # Main block gutter band: gutters of the Story-2 roof sit above z 180.
    main = [p for p in pts if p[2] > 170.0 and MX0 - 30 <= p[0] <= MX1 + 30
            and MY0 - 30 <= p[1] <= MY1 + 30]
    assert main, "Main shed has no gutter"
    main_feet = [p for p in feet if MX0 - 30 <= p[0] <= MX1 + 30 and MY0 - 30 <= p[1] <= MY1 + 30]

    if slope_dir == 1:      # low west
        assert max(p[0] for p in main) < MX0, max(p[0] for p in main)
        assert main_feet and all(p[0] < MX0 for p in main_feet), main_feet
    elif slope_dir == 3:    # low east
        assert min(p[0] for p in main) > MX1, min(p[0] for p in main)
        assert main_feet and all(p[0] > MX1 for p in main_feet), main_feet
    elif slope_dir == 0:    # low south
        assert min(p[1] for p in main) > MY1, min(p[1] for p in main)
        assert main_feet and all(p[1] > MY1 for p in main_feet), main_feet
    else:                   # low north
        assert max(p[1] for p in main) < MY0, max(p[1] for p in main)
        assert main_feet and all(p[1] < MY0 for p in main_feet), main_feet

    if slope_dir == 1:
        # Walk #57 bug 2: no downspouts at the high east clerestory corners.
        assert not [p for p in feet if p[0] > MX1 - 6.0 and p[0] < MX1 + 40.0
                    and MY0 - 30 <= p[1] <= MY1 + 30], feet
        # Low west eave keeps its two corner downspouts.
        assert len({(round(p[0]), round(p[1])) for p in main_feet}) >= 2
