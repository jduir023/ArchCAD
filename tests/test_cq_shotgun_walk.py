"""Regression tests for Wren Walk #42 - New Orleans Shotgun & Batch 40 fixes.

Walk #42 on 4b30834 built a New Orleans Shotgun (16x38 ft one-story linear plan,
covered front porch with metal roof, railing & stairs, rear deck, light beaded
siding, dark standing-seam metal hip roof) and also reported one LOW/MEDIUM issue
on Preset #40 (Shouse Metal Barndominium) plus a read-only observation on Victorian
glass gable:

1. Walk #42 (New Orleans Shotgun):
   a. Front parlor 36 in window on the south front wall (x=-66..-30, y=240,
      z=44..80): verified to cut the south wall siding & drywall, render glass,
      trim and shutters in 3D Furnished, and frame the opening with sill, header
      and cripple studs (zero full-height studs crossing the opening).
   b. Covered front porch center post: previously deck_cover.plan() placed a
      6x6 cover post at x=0, right in the middle of the centered 36 in front
      stair opening (x=-18..+18). Cover posts now clear the outer-edge stair
      opening with flanking posts while keeping every span <= 8 ft.
2. Preset #40 (Shouse Metal Barndominium) NW garage west eave downspout:
   previously scene3d._site_extras skipped wall setback for drawn-roof eaves with
   eave_soffits (e < 4.0), hanging the NW/SW garage west eave downspouts at the
   outer fascia edge (x=-307, 17.25 in off the wall). Non-flipped e < 4.0 eaves
   with an exterior wall directly behind the spot now set downspouts back against
   the wall with a leader to the gutter without removing any downspouts.
3. Read-only check: Victorian (victorian.acad) explicitly saves glass_gable='both';
   loading another preset resets _plan_bldg_get('glass_gable') cleanly (no carryover).
4. Bundles Preset #41 "New Orleans Shotgun" (assets/presets/new-orleans-shotgun.acad,
   6,032 bytes, 22 items, SHA256 fc6378f0302dcb4587fef0fdaa11f156137c5240ec4e60c6c6bc865d7f76a34b).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from PySide6.QtWidgets import QApplication
from drawing_library import house_preset_path, list_house_presets
from mainwindow import MainWindow
from scene3d import build_scene


REPO = Path(__file__).resolve().parents[1]
PRESET_NAME = "new-orleans-shotgun.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
EXPECTED_BYTES = 6032
EXPECTED_SHA256 = "fc6378f0302dcb4587fef0fdaa11f156137c5240ec4e60c6c6bc865d7f76a34b"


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


def _scene(win, fn=PRESET_NAME, stage="furnished", siding="beaded", roof_mat="standing_seam"):
    assert win._open_preset(fn)
    faces = win._build_3d_faces(win._plan_roof_style(), rich=True)[0]
    sc = build_scene(faces, None, "exterior", {
        "stage": stage, "style": "shaded", "framing": True,
        "siding": siding, "roof_mat": roof_mat,
    })
    return faces, sc


def test_preset_41_bundled_and_listed():
    assert PRESET_PATH.is_file()
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == EXPECTED_BYTES
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA256

    presets = list_house_presets()
    names = [Path(fn).name for _label, fn in presets]
    assert len(presets) == 42, names
    assert PRESET_NAME in names
    assert house_preset_path(PRESET_NAME) == PRESET_PATH

    data = json.loads(raw.decode("utf-8"))
    assert len(data["items"]) == 22


def test_shotgun_front_parlor_window_renders_and_frames(win):
    faces, sc_furn = _scene(win, PRESET_NAME, stage="furnished")
    _, sc_frame = _scene(win, PRESET_NAME, stage="framing")

    # 1. Glass pane present at south front parlor window (x=-66..-30, y=240, z=44..80)
    glass = [
        f for f in faces
        if f.get("m") == "glass"
        and abs(sum(p[1] for p in f["v"]) / len(f["v"]) - 240.0) < 3.0
        and sum(p[0] for p in f["v"]) / len(f["v"]) < -20.0
    ]
    assert glass, "front parlor window glass missing on south wall"

    # 2. Exterior siding has a cutout across the window opening (no siding covering x=-60..-36, z=48..74)
    for m in sc_furn.meshes:
        if m.part == "wall" and "siding" in str(m.material):
            tris = m.verts[m.index.reshape(-1, 3)]
            hit = (
                (tris[:, :, 0].max(axis=1) > -60.0)
                & (tris[:, :, 0].min(axis=1) < -36.0)
                & (tris[:, :, 1].max(axis=1) > 48.0)
                & (tris[:, :, 1].min(axis=1) < 74.0)
                & (tris[:, :, 2].max(axis=1) > 236.0)
                & (tris[:, :, 2].min(axis=1) < 246.0)
            )
            assert not hit.any(), "exterior siding covers front parlor window opening"

    # 3. Framing has header (z=80..85.5), cripple studs under sill, and zero studs crossing the opening
    headers = [
        f for f in faces
        if f.get("m") == "header"
        and abs(sum(p[1] for p in f["v"]) / len(f["v"]) - 240.0) < 4.0
        and min(p[0] for p in f["v"]) <= -65.0
        and max(p[0] for p in f["v"]) >= -31.0
    ]
    assert headers, "front parlor window header missing in framing"

    for m in sc_frame.meshes:
        if "stud" in str(m.part).lower() or "lumber" in str(m.material).lower():
            if len(m.verts) == 0 or len(m.index) == 0:
                continue
            tris = m.verts[m.index.reshape(-1, 3)]
            hit = (
                (tris[:, :, 0].max(axis=1) > -63.0)
                & (tris[:, :, 0].min(axis=1) < -33.0)
                & (tris[:, :, 1].max(axis=1) > 48.0)
                & (tris[:, :, 1].min(axis=1) < 76.0)
                & (tris[:, :, 2].max(axis=1) > 236.0)
                & (tris[:, :, 2].min(axis=1) < 244.0)
            )
            assert not hit.any(), "framing studs cross through front parlor window opening"


def test_shotgun_front_porch_cover_posts_clear_stairs(win):
    faces, _sc = _scene(win, PRESET_NAME, stage="furnished")

    # Collect unique coverpost X centers along the front porch outer beam (y > 300)
    post_xs = set()
    for f in faces:
        if f.get("detail") == "coverpost":
            ys = [p[1] for p in f["v"]]
            if max(ys) > 300.0:
                xs = [p[0] for p in f["v"]]
                if max(xs) - min(xs) > 4.0:
                    post_xs.add(round((min(xs) + max(xs)) / 2.0, 2))
    xs = sorted(post_xs)
    assert len(xs) == 4, f"expected 4 front porch cover posts flanking the stairs, got {xs}"

    # No post (5.5 in wide, half-width 2.75 in) may enter the 36 in stair opening (x in [-18, +18])
    # or collide with the stair newel posts (outer edges at x = +-21.0)
    for px in xs:
        assert abs(px) >= 23.5, f"cover post at x={px} blocks/crowds front porch stair opening"

    # Flanking posts sit on both sides of the stair opening and every span stays <= 96 in (8 ft)
    assert any(-30.0 <= px <= -23.5 for px in xs), f"missing left flanking post: {xs}"
    assert any(23.5 <= px <= 30.0 for px in xs), f"missing right flanking post: {xs}"
    for a, b in zip(xs, xs[1:]):
        assert b - a <= 96.0 + 1e-3, f"porch beam span {b - a:.1f} in exceeds 8 ft max: {xs}"


def test_shouse_west_garage_downspouts_hug_wall(win):
    _faces, sc = _scene(win, "shouse-metal-barndo.acad", stage="furnished",
                        siding="ribbed", roof_mat="ribbed")
    g_meshes = [m for m in sc.meshes if m.part == "gutter"]
    assert g_meshes

    # On the garage west eave (x < -270, vertical shaft verts below eave z=115, above grade z=10),
    # both the NW (y < -100) and SW (y > 140) downspouts must hug the garage west exterior wall
    # (wall face x = -289.75; downspout inner face ~ -290.75, outer face ~ -292.75), NOT hang
    # out at the fascia overhang (x = -307).
    west_shaft = []
    for m in g_meshes:
        v = m.verts
        sel = (v[:, 0] < -270.0) & (v[:, 1] <= 5.0)
        if sel.any():
            west_shaft.append(v[sel])
    assert west_shaft, "expected west garage eave downspouts"
    pts = np.vstack(west_shaft)

    nw = pts[pts[:, 2] < -100.0]
    sw = pts[pts[:, 2] > 140.0]
    assert len(nw) > 0, "NW garage west downspout missing"
    assert len(sw) > 0, "SW garage west downspout missing"

    # Wall outer face is at x=-289.75; downspout must sit within 4 in of it (not at x=-307)
    assert float(nw[:, 0].min()) >= -294.0, f"NW downspout hangs off eave overhang: min x={nw[:, 0].min():.2f}"
    assert float(nw[:, 0].max()) <= -289.0, f"NW downspout inside wall: max x={nw[:, 0].max():.2f}"
    assert float(sw[:, 0].min()) >= -294.0, f"SW downspout hangs off eave overhang: min x={sw[:, 0].min():.2f}"
    assert float(sw[:, 0].max()) <= -289.0, f"SW downspout inside wall: max x={sw[:, 0].max():.2f}"


def test_glass_gable_does_not_carry_over_between_presets(win):
    assert win._open_preset("victorian.acad")
    assert win._plan_bldg_get("glass_gable") == "both"

    assert win._open_preset("timber-mountain-lodge.acad")
    assert win._plan_bldg_get("glass_gable") is None

    assert win._open_preset(PRESET_NAME)
    assert win._plan_bldg_get("glass_gable") is None
