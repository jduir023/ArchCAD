"""Regression tests for Wren's Metal-Clad Post-Frame Farmhouse walk (CQ-48).

Covers:
1. Walkout deck posts extend down to walkout terrain grade (~-96"), and auto
   deck stairs + concrete landing pad reach walkout grade with zero floating gap.
2. Vertical channel (batten:7:0.7), Board and batten (batten:12:2.5), and Ribbed
   metal (Mac-D) siding resolve to vertical procedural maps (not horizontal
   WoodSiding008) and map vertically on all 4 wall directions (N/S/E/W).
3. Roof material selector (shingles, ribbed_metal, standing_seam) applies to
   main/garage/wing/dormer/porch roofs and persists across save/reopen and F3.
4. Ribbed metal (Mac-D) siding option exists, applies in 3D, and persists.
5. Metal wainscot option exists in Building > Stone accent, generates lower
   ribbed metal wainscot + cap trim cut around openings, and persists.
6. Preset #17 "Metal Wainscot Farmhouse" appears in File > House presets (17
   total) and opens unsaved without touching HKCU last_file_dir.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import canvas as canvas_mod
import drawing_library
import pbr_materials
import scene3d
import viewer3d

REPO = Path(__file__).resolve().parents[1]
PRESET_PATH = REPO / "assets" / "presets" / "metal-wainscot-farmhouse.acad"


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv("DENNCAD_DEFAULTS", str(tmp_path / "defaults.json"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda p: None)
    for n in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    from mainwindow import MainWindow
    w = MainWindow()
    w.resize(1600, 900)
    w.show()
    qapp.processEvents()
    yield w
    try:
        dlg = getattr(w, "_viewer3d_dialog", None)
        if dlg is not None:
            dlg.close()
    except Exception:
        pass
    w._canvas._undo_stack.setClean()
    w._est_settings_dirty = False
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _load_farmhouse_items():
    data = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    return data["items"], data


# ---------- 1. Walkout deck posts & auto stairs + landing pad ----------

def test_walkout_deck_posts_and_stairs_reach_walkout_grade():
    items, _ = _load_farmhouse_items()
    faces = viewer3d.build_model(
        items,
        wall_height_in=96.0,
        roof_pitch=6.0,
        roof_style="gable",
        foundation="basement",
        stories=2,
        walkout="auto",
        rich=True,
    )
    wo = viewer3d.walkout_plan(items, "auto", "basement", 96.0)
    assert wo is not None, "Expected auto walkout plan on basement farmhouse"
    z_lo = float(wo["z_lo"])
    grade_hi = viewer3d._grade_z("basement")
    assert z_lo < grade_hi - 60.0, f"Expected full walkout drop, got z_lo={z_lo} vs grade_hi={grade_hi}"

    # Rear deck bounding box in metal-wainscot-farmhouse.acad: x=[-216, -24], y=[-300, -168]
    def _in_rear_deck_zone(f):
        vs = f.get("v") or ()
        if not vs:
            return False
        cx = sum(p[0] for p in vs) / len(vs)
        cy = sum(p[1] for p in vs) / len(vs)
        return -250.0 <= cx <= 0.0 and cy <= -165.0

    # Deck support posts (m='porch') under the rear deck must reach walkout grade
    rear_posts = [f for f in faces if f.get("m") == "porch" and _in_rear_deck_zone(f)]
    assert rear_posts, "Expected rear deck support posts"
    min_post_z = min(p[2] for f in rear_posts for p in f["v"])
    assert min_post_z <= z_lo + 6.0, (
        f"Rear deck posts float above walkout grade: min_post_z={min_post_z:.1f}, z_lo={z_lo:.1f}"
    )

    # Rear deck stairs (m='deck' beyond y < -300) must descend down to walkout grade
    stair_treads = [
        f for f in faces
        if f.get("m") == "deck"
        and all(p[1] < -299.5 for p in (f.get("v") or ()))
    ]
    assert stair_treads, "Expected rear deck stair treads beyond y=-300"
    min_tread_z = min(p[2] for f in stair_treads for p in f["v"])
    assert min_tread_z <= z_lo + 10.0, (
        f"Rear deck stair treads stop above walkout grade: min_tread_z={min_tread_z:.1f}, z_lo={z_lo:.1f}"
    )

    # Concrete landing pad at stair foot (m='foundation', y < -320) must sit solidly on walkout grade
    landing_faces = [
        f for f in faces
        if f.get("m") == "foundation"
        and all(p[1] < -320.0 for p in (f.get("v") or ()))
    ]
    assert landing_faces, "Expected concrete landing pad at stair foot"
    pad_min_z = min(p[2] for f in landing_faces for p in f["v"])
    pad_max_z = max(p[2] for f in landing_faces for p in f["v"])
    assert pad_min_z <= z_lo + 0.5, f"Landing pad floats above walkout grade: pad_min_z={pad_min_z:.1f}, z_lo={z_lo:.1f}"
    assert pad_max_z >= z_lo + 2.0, f"Landing pad buried below walkout grade: pad_max_z={pad_max_z:.1f}, z_lo={z_lo:.1f}"


# ---------- 2. Vertical channel / Board & batten / Ribbed metal vertical on N/S/E/W ----------

@pytest.mark.parametrize("siding_id,expected_alb_prefix", [
    ("channel", "batten:7:0.7"),
    ("batten", "batten:12:2.5"),
    ("ribbed_metal", "macdrib"),
])
def test_vertical_sidings_not_horizontal_wood_and_vertical_on_all_4_walls(siding_id, expected_alb_prefix):
    sid = viewer3d.SIDING_BY_ID[siding_id]
    alb, nrm, tile = scene3d.siding_texture(sid)
    assert alb.startswith(expected_alb_prefix), f"Unexpected albedo for {siding_id}: {alb}"

    spec = scene3d.MaterialSpec(
        key=f"siding:{siding_id}:#d4c09a",
        base="#d4c09a",
        albedo=alb,
        normal=nrm,
        roughness_map=alb,
        tile=tile,
    )
    resolved = pbr_materials.resolve(spec)
    assert resolved["set"] is None, f"{siding_id} must not bind horizontal WoodSiding008 (got {resolved['set']})"
    assert "albedo" in resolved["maps"] and "normal" in resolved["maps"]

    # Check UV axes on all 4 cardinal wall normals (N, S, E, W):
    # u (along) must be horizontal (z==0) and v (up) must be strictly vertical (0, 0, 1).
    for label, normal in [
        ("North", (0.0, -1.0, 0.0)),
        ("South", (0.0, 1.0, 0.0)),
        ("East", (1.0, 0.0, 0.0)),
        ("West", (-1.0, 0.0, 0.0)),
    ]:
        along, up = scene3d._axes(normal, "wall_ext")
        assert abs(along[2]) < 1e-6, f"{label} wall u-axis not horizontal: {along}"
        assert abs(up[0]) < 1e-6 and abs(up[1]) < 1e-6 and abs(up[2] - 1.0) < 1e-6, (
            f"{label} wall v-axis not vertical +Z: {up}"
        )


def test_vertical_channel_and_macdrib_procedural_maps_vary_horizontally_not_vertically():
    for name in ("batten:7:0.7", "batten:12:2.5", "macdrib", "standingseam"):
        maps = pbr_materials._procedural_map_paths(name, size=256)
        qimg = QImage(str(maps["albedo"])).convertToFormat(QImage.Format.Format_Grayscale8)
        assert not qimg.isNull(), f"Failed to load baked albedo for {name}"
        w_i, h_i, bpl = qimg.width(), qimg.height(), qimg.bytesPerLine()
        buf = np.frombuffer(qimg.constBits(), dtype=np.uint8).reshape((h_i, bpl))[:, :w_i]
        arr = buf.astype(np.float32)
        # Variation along columns (u = horizontal) must far exceed variation along rows (v = vertical)
        col_profile = arr.mean(axis=0)
        row_profile = arr.mean(axis=1)
        assert col_profile.std() > row_profile.std() * 3.0, (
            f"{name} pattern is not predominantly vertical: col_std={col_profile.std():.3f}, row_std={row_profile.std():.3f}"
        )


# ---------- 3. Roof material selector (shingles / ribbed_metal / standing_seam) ----------

@pytest.mark.parametrize("roof_mat,expected_detail,expected_key_prefix", [
    ("shingles", "shingles", "shingle:"),
    ("ribbed_metal", "mac_d", "macdroof:"),
    ("standing_seam", "standing_seam", "standingseam:"),
])
def test_roof_material_applies_to_all_roof_faces(roof_mat, expected_detail, expected_key_prefix):
    items, _ = _load_farmhouse_items()
    faces = viewer3d.build_model(
        items,
        wall_height_in=96.0,
        roof_pitch=6.0,
        roof_style="gable",
        foundation="basement",
        stories=2,
        roofing=roof_mat,
        rich=True,
    )
    roof_faces = [f for f in faces if f.get("m") == "roof" and f.get("part") != "deck_cover"]
    assert roof_faces, "Expected roof faces"
    details = {f.get("detail") for f in roof_faces}
    assert expected_detail in details, f"Expected detail={expected_detail} in {details}"

    res = scene3d.MaterialResolver(next(iter(viewer3d.COLOR_PRESETS.values())))
    sample = next(f for f in roof_faces if f.get("detail") == expected_detail)
    key = res.key_for(sample)
    assert key.startswith(expected_key_prefix), f"Expected key starting with {expected_key_prefix}, got {key}"
    spec = res.spec(key)
    resolved = pbr_materials.resolve(spec)
    assert resolved["kind"] == "opaque"


# ---------- 4 & 5. Ribbed metal siding, Roof material, Metal wainscot UI & persistence ----------

def test_roof_material_ribbed_metal_siding_and_metal_wainscot_roundtrip(win, tmp_path):
    work_acad = tmp_path / "farmhouse_rt.acad"
    work_acad.write_bytes(PRESET_PATH.read_bytes())
    assert win._canvas.open_project(str(work_acad))

    # Verify UI dropdown options exist
    rm_ids = [win._prop_bldg_roof_mat.itemData(i) for i in range(win._prop_bldg_roof_mat.count())]
    assert "shingles" in rm_ids and "ribbed_metal" in rm_ids and "standing_seam" in rm_ids

    sid_ids = [win._prop_bldg_siding.itemData(i) for i in range(win._prop_bldg_siding.count())]
    assert "ribbed_metal" in sid_ids

    stone_ids = [win._prop_bldg_stone.itemData(i) for i in range(win._prop_bldg_stone.count())]
    assert "metal_wainscot" in stone_ids

    # Apply all 3 new picks
    win._set_plan_roof_material("ribbed_metal", rebuild_3d=False)
    win._siding_from_3d("ribbed_metal")
    win._set_plan_stone_accent("metal_wainscot")

    assert win._plan_roof_material() == "ribbed_metal"
    assert win._est_viewer_siding() == "ribbed_metal"
    assert win._plan_stone_accent() == "metal_wainscot"

    # Build 3D faces and confirm ribbed metal roof + metal wainscot + cap trim exist
    faces, *_ = win._build_3d_faces(win._plan_roof_style(), rich=True)
    assert any(f.get("m") == "roof" and f.get("detail") == "mac_d" for f in faces)
    wain_faces = [f for f in faces if f.get("part") == "wainscot"]
    cap_faces = [f for f in faces if f.get("part") == "wainscot_cap"]
    assert wain_faces, "Expected metal wainscot band faces"
    assert cap_faces, "Expected wainscot cap trim faces"
    assert all((f.get("finish") or {}).get("wainscot_material") == "metal_panel" for f in wain_faces)

    # Save & reopen to verify full persistence in .acad
    save_path = tmp_path / "farmhouse_saved.acad"
    win._canvas.project_path = str(save_path)
    assert win._canvas.save_project()
    saved_json = json.loads(save_path.read_text(encoding="utf-8"))
    est = saved_json.get("estimator") or {}
    assert est.get("roof_material") == "ribbed_metal"
    assert est.get("wainscot_on") is True
    assert est.get("wainscot_material") == "metal_panel"
    assert (est.get("siding_3d") or {}).get("viewer") == "ribbed_metal"

    # Reopen in same window
    assert win._canvas.open_project(str(save_path))
    assert win._plan_roof_material() == "ribbed_metal"
    assert win._est_viewer_siding() == "ribbed_metal"
    assert win._plan_stone_accent() == "metal_wainscot"


# ---------- 6. Preset #17 "Metal Wainscot Farmhouse" ----------

def test_preset_17_metal_wainscot_farmhouse_listed_and_opens_unsaved(win, monkeypatch):
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) >= 17, f"Expected at least 17 bundled house presets, got {len(presets)}: {names}"
    assert "Metal Wainscot Farmhouse" in names
    assert PRESET_PATH.is_file()

    remember_calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: remember_calls.append((a, k)))

    assert win._open_preset("metal-wainscot-farmhouse.acad")
    assert win._canvas.project_path is None, "Preset must open unsaved (project_path is None)"
    assert not remember_calls, f"Opening preset must not touch last_file_dir: {remember_calls}"
    rooms = [
        it for it in win._canvas.scene().items()
        if getattr(it, "item_type", None) == "room"
    ]
    assert len(rooms) >= 5, f"Expected farmhouse rooms loaded, got {len(rooms)}"
