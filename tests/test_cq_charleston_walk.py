"""Regression tests for Wren Walk #37 - Charleston Single House.

Walk #37 on 19ffdff passed with 0 bugs. The two-story Charleston Single House
is a narrow 16' x 36' body (x -96..96, y -228..204) with a full-length east
side piazza (8' x 36' porch, x 96..192). The Story 1 openings behind the
piazza on the east wall (main entry door at y -28, windows at y -174..-138
and y 114..150) render behind the awning roof, posts and railings.

Bundles Preset #36 "Charleston Single House" (assets/presets/charleston-single-house.acad,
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
PRESET_PATH = PRESET_DIR / "charleston-single-house.acad"
PRESET_SHA256 = "DC209105EA8048827660AEA710EB547D15A9E6ACF9FA422136B9426E3BC75193"

EAST_X = 96.0
STORY2_FLOOR = 96.0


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


def _open(win, fn="charleston-single-house.acad"):
    assert win._open_preset(fn)
    _app().processEvents()
    return win._build_3d_faces("hip", rich=True)[0]


def _bbox(f):
    vs = f["v"]
    return tuple(g(v[i] for v in vs) for i in range(3) for g in (min, max))


def _openings(faces):
    groups = {}
    for f in faces:
        if f.get("part") == "opening" and f.get("uid") is not None:
            groups.setdefault(f["uid"], []).append(f)
    out = []
    for uid, fs in groups.items():
        bs = [_bbox(f) for f in fs]
        bb = (min(b[0] for b in bs), max(b[1] for b in bs), min(b[2] for b in bs),
              max(b[3] for b in bs), min(b[4] for b in bs), max(b[5] for b in bs))
        mats = {f.get("m") for f in fs}
        kind = "door" if "door" in mats else ("window" if "glass" in mats else "other")
        out.append({"uid": uid, "bb": bb, "kind": kind, "mats": mats})
    return out


def _on_wall(bb, axis, c, tol=6.0):
    lo, hi = (bb[2], bb[3]) if axis == "h" else (bb[0], bb[1])
    return lo >= c - tol and hi <= c + tol


def _fixtures(faces):
    groups = {}
    for f in faces:
        if f.get("part") == "fixture":
            groups.setdefault(f.get("uid"), []).append(_bbox(f))
    out = []
    for uid, bs in groups.items():
        out.append({"uid": uid, "bb": (min(b[0] for b in bs), max(b[1] for b in bs),
                                      min(b[2] for b in bs), max(b[3] for b in bs),
                                      min(b[4] for b in bs), max(b[5] for b in bs))})
    return out


def _scene(win, fn):
    from scene3d import build_scene
    from denngl_passes.frame_view import scene_scatter
    from denngl_passes.veg_lib import common

    faces = _open(win, fn)
    sc = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True,
                                               "fixtures": True, "roof_off": False})
    sc.scatter = list(scene_scatter(sc))
    return sc, common.site_from_scene(sc)


# -- Preset #36 ---------------------------------------------------------------

def test_preset_36_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 9632
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Charleston Single House", "charleston-single-house.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) == 39, names
    assert "Charleston Single House" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Charleston Single House", "charleston-single-house.acad") in pairs
    assert len(pairs) == 39


def test_preset_36_opens(win):
    faces = _open(win)
    assert len(faces) > 1000
    cv = win._canvas
    dicts = [it.to_dict() for it in cv.scene().items() if hasattr(it, "to_dict")]
    assert len(dicts) == 35, len(dicts)
    s2 = [d for d in dicts if d.get("_story") == 2]
    assert len(s2) == 16, len(s2)
    assert all(float(d.get("elev_in", 0.0)) == STORY2_FLOOR for d in s2), s2
    porches = [d for d in dicts if d.get("kind") == "Porch"]
    assert len(porches) == 1
    assert abs(float(porches[0]["w"]) - 96.0) < 1.0 and abs(float(porches[0]["h"]) - 432.0) < 1.0


# -- Story 1 openings behind the east side piazza ------------------------------

def test_piazza_side_story1_entry_door_renders(win):
    ops = _openings(_open(win))
    east = [o for o in ops if _on_wall(o["bb"], "v", EAST_X)]
    doors = [o for o in east if o["kind"] == "door" and o["bb"][4] < STORY2_FLOOR]
    assert len(doors) == 1, east
    d = doors[0]
    assert d["bb"][2] < -12.0 and d["bb"][3] > -12.0, d
    assert d["bb"][4] == pytest.approx(0.0, abs=1.0), d
    assert "door" in d["mats"]


def test_piazza_side_story1_windows_render(win):
    ops = _openings(_open(win))
    east = [o for o in ops if o["kind"] == "window" and _on_wall(o["bb"], "v", EAST_X)]
    s1 = [o for o in east if o["bb"][4] < STORY2_FLOOR]
    assert len(s1) == 2, east
    centers = sorted((o["bb"][2] + o["bb"][3]) / 2.0 for o in s1)
    assert centers[0] == pytest.approx(-156.0, abs=2.0), centers
    assert centers[1] == pytest.approx(132.0, abs=2.0), centers
    for o in s1:
        assert "glass" in o["mats"], o


def test_piazza_side_story1_openings_have_framing_headers(win):
    faces = _open(win)
    hdr = [_bbox(f) for f in faces if f.get("m") == "header"]
    east = [h for h in hdr if h[0] >= EAST_X - 8.0 and h[1] <= EAST_X + 8.0 and h[4] < STORY2_FLOOR + 24.0]
    spans = {(round(h[2], 0), round(h[3], 0)) for h in east if h[3] - h[2] > 4.0}
    assert len(spans) == 3, sorted(spans)


# -- Story 2 items render at Story 2 height ------------------------------------

def test_story2_windows_and_doors_render_at_story2_height(win):
    ops = _openings(_open(win))
    upper = [o for o in ops if o["bb"][4] >= STORY2_FLOOR - 1.0]
    windows = [o for o in upper if o["kind"] == "window"]
    doors = [o for o in upper if o["kind"] == "door"]
    assert len(windows) == 9, [(o["kind"], o["bb"]) for o in upper]
    assert len(doors) == 2, [(o["kind"], o["bb"]) for o in upper]
    for o in windows:
        assert o["bb"][4] > STORY2_FLOOR + 24.0, o
    for o in doors:
        assert o["bb"][4] == pytest.approx(STORY2_FLOOR, abs=1.0), o
    # the east piazza wall carries 3 Story 2 windows
    east2 = [o for o in windows if _on_wall(o["bb"], "v", EAST_X)]
    assert len(east2) == 3, east2


def test_story2_bath_fixtures_render_at_story2_height(win):
    fx = _fixtures(_open(win))
    upper = [f for f in fx if f["bb"][4] >= STORY2_FLOOR - 1.0]
    lower = [f for f in fx if f["bb"][4] < STORY2_FLOOR - 1.0]
    # Story 2 toilet + vanity
    assert len(upper) == 2, fx
    # Story 1 sink, range, fridge
    assert len(lower) == 3, fx
    for f in upper:
        assert f["bb"][4] == pytest.approx(STORY2_FLOOR, abs=1.0), f
    for f in lower:
        assert f["bb"][4] == pytest.approx(0.0, abs=1.0), f


# -- Utility mast against an exterior wall -------------------------------------

def test_charleston_service_mast_on_exterior_wall(win):
    from denngl_passes.veg_lib import lot as L
    _sc, site = _scene(win, "charleston-single-house.acad")
    assert site is not None
    drop = L.service_drop(site)
    assert drop is not None
    f = drop["face"]
    assert site.ext_wall_runs
    assert L.ext_wall_dist(site, f[0], f[1]) <= L.EXT_WALL_NEAR, (tuple(f), L.ext_wall_dist(site, f[0], f[1]))
    assert L.drop_on_ext_wall(site, drop)
    assert not L.drop_on_deck(site, drop), tuple(f)
    assert L.deck_dist(site, f[0], f[1]) > L.DECK_DROP_CLEAR, tuple(f)
    assert L._opening_dist(site, f[0], f[1]) >= L.DROP_ON_OPENING, tuple(f)
    # north rear exterior wall (y = -228), between its corners
    assert f[1] < -200.0 and -96.0 < f[0] < 96.0, tuple(f)
