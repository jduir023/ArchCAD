"""Regression tests for Wren Walk #40 - Pueblo Revival Adobe.

Walk #40 on 0387158 found 2 site issues on a Pueblo Revival Adobe (flat
low-slope stepped parapet roofs, smooth stucco):
- LOW/MEDIUM: the utility mast and meter sat beside the east master bedroom
  window shutter, and the overhead service wire crossed the window.
- LOW: the east walkway was reported as stopping short of the front portal
  porch stair landing. Wren's 152.png front view shows the stair landing pad
  continuous with the east driveway concrete, with no grass between them.

Fix: on a parapet-roof house, a mast that stands beside a shutter (between
SHUTTER_NEAR and SHUTTER_CLEAR) is moved to a real exterior wall face clear of
shutters, openings, decks and porches. Pueblo mast (194.5, -110.5) ->
(193.8, -134.5), near the south end of the east wall.

Bundles Preset #39 "Pueblo Revival Adobe"
(assets/presets/pueblo-revival-adobe.acad, Wren's bytes unchanged).
"""
from __future__ import annotations

import hashlib
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "pueblo-revival-adobe.acad"
PRESET_SHA256 = "73FB6183A34065136F2FED97311E0B3033A22525410E593260AFEC9282BA0D5F"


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


def _scene(win, fn="pueblo-revival-adobe.acad"):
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


def test_preset_39_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 7072
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Pueblo Revival Adobe", "pueblo-revival-adobe.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) == 39, names
    assert "Pueblo Revival Adobe" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Pueblo Revival Adobe", "pueblo-revival-adobe.acad") in pairs
    assert len(pairs) == 39


def test_preset_39_opens_and_items_intact(win):
    assert win._open_preset("pueblo-revival-adobe.acad")
    _app().processEvents()
    items = [it.to_dict() for it in win._canvas.scene().items() if hasattr(it, "to_dict")]
    assert len(items) == 25
    assert sum(1 for d in items if d.get("type") == "room") == 6
    assert sum(1 for d in items if d.get("type") == "door") == 4
    assert sum(1 for d in items if d.get("type") == "window") == 10
    assert sum(1 for d in items if d.get("type") == "fixture") == 5


def test_pueblo_service_mast_clear_of_east_window_shutters(win):
    from denngl_passes.veg_lib import lot as L
    sc, site, _faces = _scene(win)
    assert site is not None and site.parapet
    assert site.drop_shutters
    drop = L.service_drop(site)
    assert drop is not None
    f = drop["face"]
    # was (194.5, -110.5), 28 in from the east-window shutter at y -82.6..-69.6
    assert f[2] > 0.5, tuple(f)
    assert abs(f[0] - 193.8) < 3.0, tuple(f)
    assert f[1] < -125.0, tuple(f)
    assert L.ext_wall_dist(site, f[0], f[1]) <= L.EXT_WALL_NEAR, tuple(f)
    assert L._shutter_dist(site, f[0], f[1]) >= L.SHUTTER_CLEAR, (
        tuple(f), L._shutter_dist(site, f[0], f[1]))
    assert L._opening_dist(site, f[0], f[1]) >= L.DROP_OPENING_CLEAR, tuple(f)
    assert L.deck_dist(site, f[0], f[1]) > L.DECK_DROP_CLEAR, tuple(f)
    m = drop["meter"]
    assert L._shutter_dist(site, float(m[0]), float(m[1])) >= L.SHUTTER_CLEAR - 4.0


def test_pueblo_service_wire_does_not_cross_east_window(win):
    import numpy as np
    from denngl_passes.veg_lib import lot as L
    _sc, site, _faces = _scene(win)
    drop = L.service_drop(site)
    pts = np.asarray(drop["pts"], "f8")[:, :2]
    # east master window leaf
    win_r = (191.8, -63.5, 191.8, -32.5)
    best = 1e9
    for a, b in zip(pts[:-1], pts[1:]):
        for t in np.linspace(0.0, 1.0, 80):
            x, y = a + (b - a) * t
            dx = max(win_r[0] - x, 0.0, x - win_r[2])
            dy = max(win_r[1] - y, 0.0, y - win_r[3])
            best = min(best, float(np.hypot(dx, dy)))
    assert best >= 36.0, best


def _gap(a, b):
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return (dx * dx + dy * dy) ** 0.5


def test_pueblo_portal_stair_landing_meets_drive_or_walk(win):
    import numpy as np
    import quick_frame as qf
    sc, site, _faces = _scene(win)
    # east-facing portal stair: deck triangles east of the east wall, low at the outer end
    xs = []
    ys = []
    for m in sc.meshes:
        if str(getattr(m, "part", "")) != "deck":
            continue
        v = np.asarray(m.verts, "f8")
        v = v.reshape(-1, 3) if v.ndim == 1 else v[:, :3]
        p = qf.world_to_plan_np(v[:, :3])
        sel = p[:, 0] > 200.0
        xs.extend(p[sel][:, 0].tolist())
        ys.extend(p[sel][:, 1].tolist())
    assert xs, "no portal stair east of the east wall"
    landing = (max(xs) - 2.0, min(ys), max(xs) + 2.0, max(ys))
    hard = site.hard
    slabs = []
    if hard.get("drive") is not None:
        slabs.append(tuple(hard["drive"]))
    slabs.extend(tuple(w) for w in hard.get("walks") or ())
    assert slabs
    assert min(_gap(landing, s) for s in slabs) <= 1.0, (landing, slabs)
