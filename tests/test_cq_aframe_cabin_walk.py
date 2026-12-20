"""Regression tests for Wren Walk #34 - Modern A-Frame Cabin.

Walk #34 on 077259e passed with 0 blocking bugs and one minor yard-prop polish
item: the auto-placed utility service mast / meter (two vertical conduits and
the overhead wire) stood on the outer railing of the front 28' x 6' wood deck,
near the front entry door. The site's wall list is built from plan rects of
every ground-reaching mesh, so a deck railing could act as an exterior wall.
When the normal service-drop pick lands on a deck / porch / railing it is now
re-picked on the building itself, clear of decks, porches, rails and door access.

Also bundles Preset #33 "Modern A-Frame Cabin" (assets/presets/modern-aframe-cabin.acad,
Wren's bytes unchanged).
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
PRESET_PATH = PRESET_DIR / "modern-aframe-cabin.acad"
PRESET_SHA256 = "931773C6D99DCDB1539ED889B4EC9F6A993AE042B2C86921503DABB56E6EB6D2"


@pytest.fixture
def win(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "ini"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: None)
    w = mainwindow.MainWindow()
    w._confirm_save_discard_cancel = lambda *a, **k: True
    w.resize(1400, 900)
    w.show()
    yield w
    w.close()


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance()


def _scene(win, fn):
    from scene3d import build_scene
    from denngl_passes.frame_view import scene_scatter
    from denngl_passes.veg_lib import common

    assert win._open_preset(fn)
    _app().processEvents()
    faces = win._build_3d_faces("gable", rich=True)[0]
    sc = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True,
                                               "fixtures": True, "roof_off": False})
    sc.scatter = list(scene_scatter(sc))
    return sc, common.site_from_scene(sc)


def _opening_dist(sc, p):
    import math
    from denngl_passes.veg_lib import common
    best = 1e9
    for m in sc.meshes:
        part = str(getattr(m, "part", "") or "").lower()
        mat = str(getattr(m, "material", "") or "").lower()
        if part == "opening" and mat.startswith(("glass", "doorpaint", "garage")):
            r = tuple(common.plan_rect(m)[0])
            best = min(best, math.hypot(max(r[0] - p[0], 0.0, p[0] - r[2]), max(r[1] - p[1], 0.0, p[1] - r[3])))
    return best


# -- Preset #33 ---------------------------------------------------------------

def test_preset_33_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 8693
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Modern A-Frame Cabin", "modern-aframe-cabin.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) == 42, names
    assert "Modern A-Frame Cabin" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Modern A-Frame Cabin", "modern-aframe-cabin.acad") in pairs
    assert len(pairs) == 42


def test_preset_33_opens(win):
    assert win._open_preset("modern-aframe-cabin.acad")
    _app().processEvents()
    cv = win._canvas
    dicts = [it.to_dict() for it in cv.scene().items() if hasattr(it, "to_dict")]
    decks = [d for d in dicts if d.get("kind") == "Deck"]
    assert len(decks) >= 1
    front = [d for d in decks if abs(float(d.get("w", 0.0)) - 336.0) < 1.0 and abs(float(d.get("h", 0.0)) - 72.0) < 1.0]
    assert front, decks


# -- Walk #34 polish: utility mast / meter off decks and porches ---------------

def test_aframe_service_mast_off_front_deck(win):
    from denngl_passes.veg_lib import lot as L
    sc, site = _scene(win, "modern-aframe-cabin.acad")
    assert site is not None
    assert site.deck_tris is not None and len(site.deck_tris) > 0
    drop = L.service_drop(site)
    assert drop is not None
    f = drop["face"]
    assert not L.drop_on_deck(site, drop)
    assert L.deck_dist(site, f[0], f[1]) > L.DECK_DROP_CLEAR
    # moved off the front deck railing (plan y ~ 217.8) onto the east side wall x ~ 172
    assert f[2] > 0.5, tuple(f)
    assert f[0] > 168.0, tuple(f)
    assert L._solid_dist(site, f[0], f[1]) <= L.WALL_NEAR_SOLID
    assert _opening_dist(sc, f) >= L.DROP_OPENING_CLEAR


@pytest.mark.parametrize("fn", [fn for _n, fn in drawing_library.HOUSE_PRESETS])
def test_every_preset_service_mast_clear_of_decks(win, fn):
    from denngl_passes.veg_lib import lot as L
    _sc, site = _scene(win, fn)
    if site is None:
        pytest.skip("no site")
    drop = L.service_drop(site)
    if drop is None:
        pytest.skip("no service drop")
    f = drop["face"]
    assert not L.drop_on_deck(site, drop), (fn, tuple(round(v, 1) for v in f), L.deck_dist(site, f[0], f[1]))


def test_wrap_around_porch_drop_on_rear_wall(win):
    from denngl_passes.veg_lib import lot as L
    _sc, site = _scene(win, "wrap-around-porch-farmhouse.acad")
    drop = L.service_drop(site)
    assert drop is not None
    f = drop["face"]
    # was (-243.8, -174.0): 5.2 in off the porch but 72 in past the rear wall's west
    # corner (the porch bounding box stretched the site wall). Now on the real rear
    # wall face, between its corners, clear of the porch.
    assert f[1] < 0.0 and f[3] < -0.5, tuple(f)
    assert L.ext_wall_dist(site, f[0], f[1]) <= L.EXT_WALL_NEAR, tuple(f)
    assert L.deck_dist(site, f[0], f[1]) > L.DECK_DROP_CLEAR, tuple(f)
