"""Regression tests for Wren Walk #41 - Shouse Metal Barndominium.

Walk #41 on 7c5929e found 3 issues on a single-story Shouse Metal Barndominium
(50x25 ft main footprint, 20x25 ft west shop/garage bay with 16 ft front and
10 ft rear overhead doors, great room, recessed front porch, master suite,
20x8 ft rear patio; gable roof, Ribbed metal Mac-D roof & siding, Metal wainscot):

1. MEDIUM (driveway & trash cans): plan_layout excluded part='garage_slab' from
   rooms and treated scene3d._site_extras's merged part='site' apron (colored
   with the wood-porch palette #9a7048) as a giant blocker, forcing hardscape
   to place the concrete driveway and trash cans on the east living/porch side
   while leaving a brown pad in front of the 16 ft west garage door.
2. MEDIUM (garage east eave gutter & roof-line artifact): scene3d._site_extras
   out_dir() flipped the garage east fascia normal (+1, 0) to (-1, 0) because
   x=-30 is left of the whole-building center cx=+12, hanging the gutter inside
   the roof and dropping downspouts through the lower porch awning / great room
   roof; and the unsplit garage east wall (x=-48, y=-132..168) remained wall_int
   at z=144, poking +1.17 in through the blue garage roof slope.
3. LOW (metal wainscot on shop/garage exterior walls): the 36 in dark charcoal
   metal wainscot (z=-36..0) was already present on the garage west, north, and
   south exterior walls (clearing both overhead doors and the west man door and
   sitting below the west window sill), while the porch-facing garage east wall
   (x=-48, y=72..168) was missing exterior siding and wainscot because it was
   classified wall_int. Splitting room edges at adjacent room boundaries and
   storing ext_dir gives the porch-facing garage wall outward-facing siding and
   metal wainscot.

Bundles Preset #40 "Shouse Metal Barndominium"
(assets/presets/shouse-metal-barndo.acad, Wren's bytes unchanged).
"""
from __future__ import annotations

import hashlib
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "shouse-metal-barndo.acad"
PRESET_SHA256 = "D22483914CD96E4CF1ECE92485A98FEB4DB2AEDA079E80ABC9D230182ACEDD5A"


@pytest.fixture
def win(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox, QDialog

    _app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "ini"))
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.SystemScope, str(tmp_path / "ini"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "exec", lambda *a, **k: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QDialog, "exec", lambda *a, **k: 0)
    w = mainwindow.MainWindow()
    w._confirm_save_discard_cancel = lambda *a, **k: True
    w.resize(1400, 900)
    w.show()
    yield w
    w.close()


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance()


def _scene(win, fn="shouse-metal-barndo.acad"):
    from scene3d import build_scene
    from denngl_passes.frame_view import scene_scatter
    from denngl_passes.veg_lib import common

    assert win._open_preset(fn)
    _app().processEvents()
    faces = win._build_3d_faces(win._plan_roof_style(), rich=True)[0]
    sc = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True,
                                               "fixtures": True, "roof_off": False})
    sc.scatter = list(scene_scatter(sc))
    return sc, common.site_from_scene(sc), faces


def test_preset_40_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 6752
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Shouse Metal Barndominium", "shouse-metal-barndo.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [name for name, _p in presets]
    assert "Shouse Metal Barndominium" in names
    assert len(presets) == 41, names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Shouse Metal Barndominium", "shouse-metal-barndo.acad") in pairs
    assert len(pairs) == 41


def test_preset_40_opens_and_items_intact(win):
    assert win._open_preset("shouse-metal-barndo.acad")
    _app().processEvents()
    items = [it.to_dict() for it in win._canvas.scene().items() if hasattr(it, "to_dict")]
    assert len(items) == 23
    assert sum(1 for d in items if d.get("type") == "room") == 6
    assert sum(1 for d in items if d.get("type") == "door") == 7
    assert sum(1 for d in items if d.get("type") == "window") == 7
    assert sum(1 for d in items if d.get("type") == "fixture") == 3


def test_driveway_and_trash_cans_on_west_garage_side(win):
    from denngl_passes.veg_lib import lot

    sc, site, _faces = _scene(win)
    rooms = site.layout.get("rooms") or []
    assert any(r[0] <= -280 and r[2] >= -50 and r[1] <= -130 and r[3] >= 165 for r in rooms), rooms

    drive = site.hard.get("drive")
    assert drive is not None
    # Driveway must align with the 16 ft west garage overhead door (x=-265..-71),
    # not the east living / porch stairs side (x > 0).
    assert drive[0] <= -265.0 and drive[2] >= -71.0, drive
    assert drive[2] < 0.0, f"driveway leaked onto east living side: {drive}"

    anc = lot.anchors(site)
    trash = anc.get("trash") or []
    assert trash, "expected trash cans on the driveway"
    for tx, ty, _yaw, _z in trash:
        assert tx < -48.0, f"trash can ({tx}, {ty}) should be on west garage drive, clear of porch stairs"

    # Auto-generated site aprons must be neutral concrete grey, not wood-porch brown (#9a7048).
    site_meshes = [m for m in sc.meshes if m.part == "site"]
    assert site_meshes
    for m in site_meshes:
        assert m.material == "concrete:#bdb8ae", m.material


def test_garage_east_eave_gutter_and_roof_clean(win):
    sc, _site, faces = _scene(win)

    # Garage east eave fascia is at x=-30.0, z=124..132. Its gutter must sit
    # strictly on the outside (east, x in [-30, -25]), not flipped inward (x < -30).
    gutter_meshes = [m for m in sc.meshes if m.part == "gutter"]
    assert gutter_meshes
    east_eave_verts = []
    for m in gutter_meshes:
        v = m.verts[:, :3]
        mask = (v[:, 0] >= -36.0) & (v[:, 0] <= -24.0) & (v[:, 1] >= 120.0) & (v[:, 1] <= 135.0)
        if mask.any():
            east_eave_verts.append(v[mask])
    assert east_eave_verts, "expected gutter along garage east eave"
    all_v = __import__("numpy").vstack(east_eave_verts)
    assert float(all_v[:, 0].min()) >= -30.1, f"gutter flipped inward into roof: min x={all_v[:, 0].min()}"
    assert float(all_v[:, 0].max()) <= -24.9, f"gutter too far east: max x={all_v[:, 0].max()}"

    # No downspout from the garage east eave (x in [-32, -25]) should drop to grade
    # through the lower porch awning or Great Room roof.
    for m in gutter_meshes:
        v = m.verts[:, :3]
        drop = (v[:, 0] >= -32.0) & (v[:, 0] <= -25.0) & (v[:, 1] < 10.0)
        assert not drop.any(), "detached downspout drops from garage east eave through lower roof"

    # Garage east wall (x=-46.2) must not poke above the garage east roof slope
    # z_roof(x) = 132 + (-30 - x) * (2/3) = 142.8 at x=-46.2.
    for f in faces:
        if f.get("part") != "wall" or f.get("m") not in ("wall_ext", "wall_int"):
            continue
        pts = f["v"]
        xs = [p[0] for p in pts]
        zs = [p[2] for p in pts]
        if min(xs) >= -47.0 and max(xs) <= -45.5 and max(zs) > 135.0:
            assert max(zs) <= 142.5, f"garage east wall pokes through roof: z={max(zs)}"


def test_metal_wainscot_on_all_garage_exterior_walls(win):
    _sc, _site, faces = _scene(win)
    wain = [f for f in faces if f.get("part") == "wainscot"]
    assert wain, "expected wainscot faces"

    def _has_band(x_lo, x_hi, y_lo, y_hi):
        for f in wain:
            pts = f["v"]
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            zs = [p[2] for p in pts]
            if (max(zs) - min(zs) >= 30.0
                    and min(xs) >= x_lo and max(xs) <= x_hi
                    and max(ys) >= y_lo and min(ys) <= y_hi):
                return True
        return False

    # West wall (x=-290.8), north wall (y=-134.8), south piers (y=170.8),
    # and porch-facing east wall (x=-45.2, outward onto porch, y=72..168).
    assert _has_band(-292.0, -289.0, -135.0, 171.0), "missing wainscot on garage west wall"
    assert _has_band(-291.0, -45.0, -136.0, -133.0), "missing wainscot on garage north wall"
    assert _has_band(-291.0, -45.0, 169.0, 172.0), "missing wainscot on garage south wall"
    assert _has_band(-47.0, -44.5, 70.0, 170.0), "missing outward wainscot on porch-facing garage east wall"

    # Overhead door openings (16 ft south: x=-265..-71, 10 ft north: x=-229..-107) must stay clear.
    for f in wain:
        pts = f["v"]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if min(ys) > 168.0:  # south garage wall
            assert max(xs) <= -264.0 or min(xs) >= -72.0, f"wainscot encroaches 16 ft OH door: x={min(xs)}..{max(xs)}"
        if max(ys) < -132.5 and max(xs) < -48.0:  # north garage wall
            assert max(xs) <= -228.0 or min(xs) >= -108.0, f"wainscot encroaches 10 ft OH door: x={min(xs)}..{max(xs)}"
