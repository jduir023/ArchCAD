"""Regression tests for Wren Walk #47 - Kentucky Metal-Roof Country Homestead (Batch 45).

Walk #47 on 7fcffbd built a 2-story metal homestead (main 2-story block, a
12x10 ft 1-story rear utility wing, full-width covered front porch, rear deck)
with Ribbed metal (Mac-D) siding and a 3 ft charcoal Metal wainscot, and logged:

1. MEDIUM: the west face of the 1-story rear utility wing, which faces the rear
   Deck, rendered pale with no charcoal wainscot band. The wing's west wall
   (x 48) lies on the centre side of the house, so _wall_ext_sign pointed its
   outside east, into the wing: the deck-side skin (x 46.2) was drywall, the
   wing-side skin (x 49.8) was siding, and the wainscot band sat inside the wing
   (x 49.6..50.8). _swap_reversed_wall_skins only corrected porch-facing walls.
   Fix: _orient_reentrant_open_air_walls sets ext_dir toward the porch / deck
   before the wall is cut, so siding, trim and wainscot all land outside.
2. Bundles Preset #46 "Kentucky Metal-Roof Country Homestead"
   (assets/presets/kentucky-metal-homestead.acad, 7,547 B, 26 items,
   SHA256 3a8a41ad07800d366bf76569616506646c30d7fdd8a12235f0e3e17d4b3a4a87).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from drawing_library import house_preset_path, list_house_presets
from scene3d import build_scene

REPO = Path(__file__).resolve().parents[1]
PRESET_NAME = "kentucky-metal-homestead.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
EXPECTED_BYTES = 7547
EXPECTED_SHA256 = "3a8a41ad07800d366bf76569616506646c30d7fdd8a12235f0e3e17d4b3a4a87"

_WIN = []


def _window():
    """The real MainWindow, opened headless (offscreen)."""
    if not _WIN:
        from tests._offscreen import app
        app()
        from mainwindow import MainWindow
        _WIN.append(MainWindow())
    return _WIN[0]


def _faces(name):
    """Real app path: MainWindow opens the preset and builds 3D with its settings."""
    w = _window()
    assert w._open_preset(name), name
    return w._build_3d_faces('', rich=True)[0]


def _scene_planes(name, axis, planes, lo, hi):
    """Scene materials on vertical wall / wainscot planes (axis 'x' or 'y')
    within [lo, hi] along the wall."""
    faces = _faces(name)
    sc = build_scene(faces, None, "exterior",
                     {"stage": "furnished", "style": "shaded", "framing": True})
    k, o = (0, 2) if axis == "x" else (2, 0)
    hits = {}
    for m in sc.meshes:
        if m.part not in ("wall", "wainscot"):
            continue
        V = np.asarray(m.verts)          # scene verts are (x, z, y)
        for t in np.asarray(m.index).reshape(-1, 3):
            p = V[t]
            for plane in planes:
                if not np.all(np.abs(p[:, k] - plane) < 0.3):
                    continue
                if p[:, o].min() < lo - 3.0 or p[:, o].max() > hi + 3.0:
                    continue
                if p[:, o].max() - p[:, o].min() < 6.0:
                    continue
                hits.setdefault(round(plane, 1), set()).add((m.part, str(m.material)))
    return hits


def _siding(h):
    return any(part == "wall" and mat.startswith("siding") for part, mat in h)


def _drywall(h):
    return any(part == "wall" and mat.startswith("drywall") for part, mat in h)


def _wainscot(h, kind):
    return any(part == "wainscot" and mat.startswith("wain:" + kind) for part, mat in h)


def test_preset_46_bundled_verbatim_and_listed():
    assert PRESET_PATH.is_file()
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == EXPECTED_BYTES
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA256
    data = json.loads(raw.decode("utf-8"))
    assert len(data.get("items") or []) == 26
    est = data.get("estimator") or {}
    assert est.get("wainscot_on") is True
    assert est.get("wainscot_material") == "metal_panel"
    assert float(est.get("wainscot_height_ft")) == 3.0
    assert (est.get("siding_3d") or {}).get("viewer") == "ribbed_metal"
    presets = list_house_presets()
    names = [Path(fn).name for _label, fn in presets]
    assert len(presets) == 50, names
    assert ("Kentucky Metal-Roof Country Homestead", PRESET_NAME) in [
        (label, Path(fn).name) for label, fn in presets]
    assert house_preset_path(PRESET_NAME).resolve() == PRESET_PATH.resolve()
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 50


def test_preset_46_opens_with_its_metal_settings():
    w = _window()
    assert w._open_preset(PRESET_NAME)
    faces, stories, _foundation, _h, _p = w._build_3d_faces('', rich=True)
    assert stories == 2
    assert faces


def test_wing_deck_facing_west_wall_has_siding_and_metal_wainscot_outside():
    # Wing west wall x 48: deck-side skin x 46.2, wing-side skin x 49.8.
    hits = _scene_planes(PRESET_NAME, "x", (46.2, 49.8), -218.0, -94.0)
    outer = hits.get(46.2, set())
    inner = hits.get(49.8, set())
    assert _siding(outer), outer
    assert not _drywall(outer), outer
    assert _wainscot(outer, "metal_panel"), outer
    assert _drywall(inner), inner
    assert not _siding(inner), inner
    assert not _wainscot(inner, "metal_panel"), inner
    # The band is the charcoal 3 ft metal wainscot.
    faces = _faces(PRESET_NAME)
    bands = [f for f in faces if f.get("part") == "wainscot"
             and f.get("v") and max(p[0] for p in f["v"]) < 47.0
             and min(p[0] for p in f["v"]) > 44.0
             and min(p[1] for p in f["v"]) > -219.0 and max(p[1] for p in f["v"]) < -93.0]
    assert bands
    for f in bands:
        fin = f.get("finish") or {}
        assert fin.get("wainscot_material") == "metal_panel", fin
        assert str(fin.get("wainscot_color")).lower() == "#535654", fin
        assert float(fin.get("wainscot_height_in")) == 36.0, fin


def test_wing_other_exterior_faces_keep_siding_and_wainscot():
    # Wing rear (north) wall y -216 and east wall x 192 stay clad outside.
    rear = _scene_planes(PRESET_NAME, "y", (-217.8,), 50.0, 190.0)
    assert _siding(rear.get(-217.8, set())), rear
    east = _scene_planes(PRESET_NAME, "x", (193.8,), -216.0, -98.0)
    assert _siding(east.get(193.8, set())), east


def test_deck_facing_reversed_walls_on_other_presets_now_clad_outside():
    # Same deck-facing reversal, found by the 46-preset audit.
    cases = [
        ("gambrel-barn-home.acad", -1.8, 1.8, 12.0, 132.0, "stone_veneer"),
        ("prairie-hip-ranch.acad", -145.8, -142.2, 142.0, 192.0, "stone_veneer"),
        ("queen-anne-victorian.acad", -1.8, 1.8, 70.0, 120.0, "stone_veneer"),
        ("midcentury-shed-courtyard.acad", -145.8, -142.2, -60.0, 240.0, None),
        ("english-cotswold-cottage.acad", -1.8, 1.8, 60.0, 108.0, None),
    ]
    for name, inside, outside, lo, hi, wain in cases:
        hits = _scene_planes(name, "x", (inside, outside), lo, hi)
        out_h = hits.get(round(outside, 1), set())
        in_h = hits.get(round(inside, 1), set())
        assert _siding(out_h), (name, out_h)
        assert not _drywall(out_h), (name, out_h)
        assert not _siding(in_h), (name, in_h)
        if wain:
            assert _wainscot(out_h, wain), (name, out_h)


def test_porch_facing_walls_keep_outside_siding_and_get_outside_wainscot():
    # Italianate Villa SE wing west face (porch side x 46.2) stays siding.
    hits = _scene_planes("italianate-villa.acad", "x", (46.2, 49.8), 94.0, 170.0)
    assert _siding(hits.get(46.2, set())), hits
    assert not _siding(hits.get(49.8, set())), hits
    # Shouse porch-facing wall x 168: siding and the metal wainscot on the
    # porch side x 166.2 (the band used to sit on the room side x 169.8).
    hits = _scene_planes("shouse-metal-barndo.acad", "x", (166.2, 169.8), 34.0, 170.0)
    assert _siding(hits.get(166.2, set())), hits
    assert _wainscot(hits.get(166.2, set()), "metal_panel"), hits
    assert not _wainscot(hits.get(169.8, set()), "metal_panel"), hits
