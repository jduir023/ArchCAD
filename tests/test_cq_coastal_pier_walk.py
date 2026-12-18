"""Regression tests for Wren Walk #26 - Elevated Coastal Pier-Foundation Cottage.

Covers:
1. Bug 1: a house drawn with the Room tool only (enclosed rooms, no Wall items)
   on a Posts (6x6) foundation is drawn in 3D on its open post grid (posts from
   grade -36 up to the floor at z = 0, plus the edge beams) instead of on the
   solid CMU perimeter stem wall with no posts. The raised first floor then
   meets the attached 3 ft south deck, so the 72" patio and 36" entry doors are
   clear down to their sills. Checked through Viewer3DDialog (Furnished) and
   build_model.
2. Non-regression: wall-drawn houses on piers keep the perimeter wall + inner
   posts, joist-fill-only pier plans keep their old drawing, and crawl, slab,
   poured and basement foundations are unchanged.
3. Preset #25: "Coastal Pier Cottage" (assets/presets/coastal-pier-cottage.acad)
   is bundled, listed under File > House presets (25 total), and opens unsaved
   without touching last_file_dir.
"""
from __future__ import annotations

import hashlib
import json
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow
import viewer3d

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "coastal-pier-cottage.acad"
PRESET_SHA256 = "B48450162F2EFDD97B4C4F99D7EBF17217FDEB149A3A27BD2803522209F15248"


@pytest.fixture
def win(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "ini"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: None)
    w = mainwindow.MainWindow()
    yield w
    w.close()


def _preset():
    raw = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    return raw["items"], raw["estimator"]


def _settings(foundation_type, **kw):
    from estimator import EstimatorSettings
    s = EstimatorSettings()
    s.foundation_type = foundation_type
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def _dialog(win):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    assert win._open_preset("coastal-pier-cottage.acad")
    win._act_show_3d()
    for _ in range(5):
        app.processEvents()
    return win._viewer3d_dialog


def _fwall(faces):
    return [f for f in faces if f.get("part") == "foundation_wall"]


def _house_posts(faces):
    """Post faces of the open pier grid under the house (not the deck posts)."""
    out = []
    for f in faces:
        if f.get("m") != "foundation" or f.get("part") == "foundation_wall":
            continue
        xs = [v[0] for v in f["v"]]
        ys = [v[1] for v in f["v"]]
        zs = [v[2] for v in f["v"]]
        if max(ys) <= 134.0 and min(zs) <= -35.0 and max(zs) >= -1.0 \
                and max(xs) - min(xs) <= 9.0 and max(ys) - min(ys) <= 9.0:
            out.append(f)
    return out


def _check_pier_house(faces):
    assert not _fwall(faces), "solid perimeter stem wall under a Posts (6x6) rooms-only house"
    posts = _house_posts(faces)
    assert len(posts) >= 6 * 20, f"expected the 6x6 post grid under the house, got {len(posts)} faces"
    beams = [f for f in faces if f.get("m") == "beam" and max(v[1] for v in f["v"]) <= 134.0]
    assert beams, "expected edge beams / girders on the posts"
    gz = float(viewer3d._grade_z("piers"))
    assert gz == pytest.approx(-36.0, abs=0.01)

    deck = [f for f in faces if f.get("m") == "deck" and min(v[1] for v in f["v"]) >= 131.0
            and min(v[0] for v in f["v"]) >= -217.0]
    assert deck
    top = max(v[2] for f in deck for v in f["v"])
    assert top == pytest.approx(0.0, abs=0.5), f"deck surface {top} should meet the raised floor (z = 0)"

    # South exterior doors: 72" patio (x -155..-85) and 36" entry (x 103..137) at y ~132
    for x0, x1 in ((-155.0, -85.0), (103.0, 137.0)):
        doors = [f for f in faces if f.get("m") == "door"
                 and min(v[1] for v in f["v"]) >= 130.0 and max(v[1] for v in f["v"]) <= 135.0
                 and min(v[0] for v in f["v"]) >= x0 and max(v[0] for v in f["v"]) <= x1]
        assert doors, (x0, x1)
        sill = min(v[2] for f in doors for v in f["v"])
        assert top <= sill + 0.5, f"deck {top} blocks door with sill {sill}"
        assert sill - gz > 30.0, "house floor should be raised ~3 ft above grade on the posts"


def test_bug1_posts_foundation_maps_to_piers(win):
    items, est = _preset()
    assert est["foundation_label"] == "Posts (6x6)"
    assert not any(d.get("type") == "wall" for d in items)
    assert win._open_preset("coastal-pier-cottage.acad")
    assert win._est_foundation.currentText() == "Posts (6x6)"
    s = win._build_est_settings()
    assert s.foundation_type == "posts"
    assert viewer3d.framing_layout.foundation_kind(s) == "piers"
    assert viewer3d.framing_layout.resolve_foundation(
        s, getattr(win._canvas, "_project_foundation", None), False) == "piers"


def test_bug1_dialog_rooms_only_posts_house_on_open_posts(win):
    dlg = _dialog(win)
    try:
        assert dlg._fdn.currentData() == "piers"
        faces = list(dlg._view._faces)
        _check_pier_house(faces)
    finally:
        dlg.close()


def test_bug1_dialog_framing_view_shows_posts(win):
    from PySide6.QtWidgets import QApplication, QComboBox
    app = QApplication.instance()
    dlg = _dialog(win)
    try:
        bc = next(c for c in dlg.findChildren(QComboBox) if c.findText("Framing") >= 0)
        bc.setCurrentIndex(bc.findText("Framing"))
        for _ in range(5):
            app.processEvents()
        faces = list(dlg._view._faces)
        _check_pier_house(faces)
    finally:
        dlg.close()


def test_bug1_build_model_rooms_only_posts_house_on_open_posts():
    items, _est = _preset()
    faces = viewer3d.build_model(items, wall_height_in=96.0, foundation="piers",
                                 est_settings=_settings("posts", post_size="6x6"),
                                 pole={"house_foundation": True}, rich=True)
    _check_pier_house(faces)


def _wall_house():
    items = [{"type": "room", "x": 0, "y": 0, "w": 240, "h": 360, "label": "Main"}]
    rect = ((0, 0, 240, 0), (240, 0, 240, 360), (240, 360, 0, 360), (0, 360, 0, 0))
    for i, (x1, y1, x2, y2) in enumerate(rect):
        items.append({"type": "wall", "id": f"w{i}", "x1": x1, "y1": y1,
                      "x2": x2, "y2": y2, "wall_type": "exterior"})
    return items


def test_nonregression_wall_drawn_pier_house_keeps_perimeter_wall():
    faces = viewer3d.build_model(_wall_house(), foundation="piers", include_roof=False,
                                 pole={"house_foundation": True}, rich=True)
    fw = _fwall(faces)
    assert fw
    zs = [v[2] for f in fw for v in f["v"]]
    assert min(zs) == pytest.approx(-36.0, abs=0.01) and max(zs) == pytest.approx(0.0, abs=0.01)
    assert [f for f in faces if f.get("part") == "pier"]


def test_nonregression_joist_fill_only_pier_plan_unchanged():
    items = [{"type": "joist_fill", "x": 0, "y": 0, "w": 144, "h": 192}]
    faces = viewer3d.build_model(items, foundation="piers", include_roof=False,
                                 pole={"house_foundation": True})
    assert not [f for f in faces if f.get("part") == "pier"]


@pytest.mark.parametrize("kind,ftype", [("crawl", "footer_block"), ("slab", "slab"),
                                        ("poured", "concrete_wall")])
def test_nonregression_rooms_only_other_foundations_unchanged(kind, ftype):
    items, _est = _preset()
    faces = viewer3d.build_model(items, wall_height_in=96.0, foundation=kind,
                                 est_settings=_settings(ftype),
                                 pole={"house_foundation": True}, rich=True)
    assert not _house_posts(faces), f"{kind}: unexpected pier posts"
    if kind == "crawl":      # poured draws its own wall, not part foundation_wall
        fw = _fwall(faces)
        assert fw, f"{kind}: perimeter foundation wall missing"
        assert min(v[2] for f in fw for v in f["v"]) == pytest.approx(
            float(viewer3d._grade_z(kind)), abs=0.01)


def test_nonregression_rooms_only_basement_unchanged():
    items, _est = _preset()
    base = viewer3d.build_model(items, wall_height_in=96.0, foundation="basement",
                                pole={"house_foundation": True}, rich=True)
    assert not _house_posts(base)
    assert base


def test_preset_25_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    assert hashlib.sha256(PRESET_PATH.read_bytes()).hexdigest().upper() == PRESET_SHA256
    assert ("Coastal Pier Cottage", "coastal-pier-cottage.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) >= 25, names
    assert "Coastal Pier Cottage" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Coastal Pier Cottage", "coastal-pier-cottage.acad") in pairs
    assert len(pairs) >= 25


def test_preset_25_opens_unsaved_without_touching_last_file_dir(win, monkeypatch):
    calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: calls.append(a))
    assert win._open_preset("coastal-pier-cottage.acad")
    assert win._canvas.project_path is None
    assert not calls
    assert win._plan_bldg_get("roof_style_3d") == "hip"
    assert win._plan_bldg_get("roof_material") == "ribbed_metal"
    assert win._plan_bldg_get("siding_pick") == "wood_shake"

