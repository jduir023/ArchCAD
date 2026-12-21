"""Regression tests for Wren Walk #39 - Appalachian Dogtrot Cabin.

Walk #39 on d01021e found 1 MEDIUM roof/porch junction bug: on a 42' x 24'
one-story Appalachian Dogtrot Cabin (two 16' x 24' gable pens separated by a
10' x 24' covered breezeway porch, plus a full-width 42' x 8' covered south
front porch), _wrap_miter_covers treated the breezeway-to-front-porch
T-junction as an L-corner and stretched a 1.5" breezeway rafter across the
front porch into a triangular wooden wedge (with purlins protruding above the
front porch roof), while _add_deck_cover placed the enclosed breezeway's cover
posts, beam, and 16.8" roof overhang inside the West Pen.

Fix:
- _deck_outer_enclosed detects a covered deck/porch whose outer edge butts
  against another 1st-story house room (a breezeway between two pens), so
  _add_deck_cover spans it wall-to-wall on two ledgers at wall_h - 4" with no
  outer posts, beam, or overhang intruding into the opposite room.
- _wrap_miter_covers skips T-junctions and enclosed breezeways, keeping the
  continuous front porch unbroken and trimming only the incoming cover's
  overhang flush at the shared seam (and never stretches thin transverse
  rafters/posts across a mitered L-corner).

Bundles Preset #38 "Appalachian Dogtrot Cabin"
(assets/presets/appalachian-dogtrot-cabin.acad, Wren's bytes unchanged).
"""
from __future__ import annotations

import hashlib
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_DIR = ROOT / "assets" / "presets"
PRESET_PATH = PRESET_DIR / "appalachian-dogtrot-cabin.acad"
PRESET_SHA256 = "67781E588AA561BF2FC701ABB8680E904AFE9BF0689A0B86D2985C4B776A552C"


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


def _open(win, fn="appalachian-dogtrot-cabin.acad"):
    assert win._open_preset(fn)
    _app().processEvents()
    return win._build_3d_faces("gable", rich=True)[0]


def _bbox(f):
    vs = f["v"]
    return tuple(g(v[i] for v in vs) for i in range(3) for g in (min, max))


# -- Preset #38 ---------------------------------------------------------------

def test_preset_38_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 6787
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Appalachian Dogtrot Cabin", "appalachian-dogtrot-cabin.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) == 54, names
    assert "Appalachian Dogtrot Cabin" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Appalachian Dogtrot Cabin", "appalachian-dogtrot-cabin.acad") in pairs
    assert len(pairs) == 54


def test_preset_38_opens_and_items_intact(win):
    assert win._open_preset("appalachian-dogtrot-cabin.acad")
    _app().processEvents()
    items = [it.to_dict() for it in win._canvas.scene().items() if hasattr(it, "to_dict")]
    assert len(items) == 23
    assert sum(1 for d in items if d.get("type") == "room") == 5
    assert sum(1 for d in items if d.get("type") == "door") == 4
    assert sum(1 for d in items if d.get("type") == "window") == 8
    assert sum(1 for d in items if d.get("type") == "fixture") == 6


# -- Porch / breezeway junction fix -------------------------------------------

def test_front_porch_awning_is_continuous_with_no_protruding_wedge(win):
    faces = _open(win)
    # Front porch metal roof is one continuous panel spanning the full 42' width (-253..253)
    front_roofs = [
        f for f in faces
        if f.get("m") == "roof" and f.get("detail") == "metal"
        and (_bbox(f)[3] - _bbox(f)[2]) > 90.0 and (_bbox(f)[1] - _bbox(f)[0]) > 480.0
    ]
    assert len(front_roofs) >= 2  # top & bottom faces of continuous front porch metal sheet
    for f in front_roofs:
        x0, x1, y0, y1, z0, z1 = _bbox(f)
        assert x0 <= -252.0 and x1 >= 252.0, (x0, x1)
        assert abs(y0 - 132.0) < 0.5 and y1 > 240.0, (y0, y1)

    # No stretched non-quad cover_frame wedges anywhere
    bad_poly = [f for f in faces if f.get("m") == "cover_frame" and len(f["v"]) != 4]
    assert not bad_poly, f"Found {len(bad_poly)} non-quad cover_frame wedges"

    # No cover_frame (purlins/rafters) protruding above the front porch roof
    protruding = [
        _bbox(f) for f in faces
        if f.get("m") == "cover_frame" and _bbox(f)[3] > 132.5 and _bbox(f)[5] > 95.7
    ]
    assert not protruding, f"cover_frame protrudes above front porch roof: {protruding[:4]}"


def test_breezeway_cover_spans_wall_to_wall_and_meets_front_porch_flush(win):
    faces = _open(win)
    # Breezeway metal roof sits strictly within x in [-60, 60] and stops flush at y = 132.0
    breeze_roofs = [
        f for f in faces
        if f.get("m") == "roof" and f.get("detail") == "metal" and _bbox(f)[2] < 0.0
    ]
    assert breeze_roofs
    for f in breeze_roofs:
        x0, x1, y0, y1, z0, z1 = _bbox(f)
        assert x0 >= -60.1 and x1 <= 60.1, f"Breezeway roof intrudes past pen walls: {(x0, x1)}"
        assert y1 <= 132.1, f"Breezeway roof overhangs past front porch seam y=132: {y1}"
        assert 93.4 <= z0 <= 94.1 and 93.4 <= z1 <= 94.1, f"Breezeway roof z mismatch at seam: {(z0, z1)}"

    # No breezeway cover_frame or coverpost intruding inside West Pen (x < -60.5, y < 131.5)
    west_intrude = [
        (f.get("m"), f.get("detail"), _bbox(f)) for f in faces
        if f.get("m") == "cover_frame"
        and _bbox(f)[0] < -60.5 and _bbox(f)[2] < 131.5 and _bbox(f)[1] > -100.0
    ]
    assert not west_intrude, f"Breezeway cover framing intrudes into West Pen: {west_intrude[:4]}"

    # All cover posts belong to the south front porch beam line (y > 220), none inside West Pen
    posts = [_bbox(f) for f in faces if f.get("detail") == "coverpost"]
    assert posts
    assert all(b[2] > 220.0 for b in posts), f"Unexpected coverpost off front porch: {[b for b in posts if b[2] <= 220.0][:4]}"
