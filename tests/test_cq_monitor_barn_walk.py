"""Regression tests for Wren Walk #38 - Monitor Barn Residence.

Walk #38 on d5b5e17 found 1 HIGH roof bug: on a two-story Gable house with
1-story flanking wings (36' x 28' Story 1 with 16' x 28' center Story-2 monitor
and two 10' x 28' side wings), _mark_attic_rooms misclassified the Story-2 rooms
as attic rooms, floating a single 36' x 28' gable roof at Story-2 plate height
and leaving both 1-story wings open-top with floating gable-end triangles.

Fix: upper rooms carrying Story-2 windows are not marked _attic, and stepped
monitor gables fit the upper gable to the Story-2 monitor footprint (N-S ridge)
while giving both 1-story side wings lower shed roofs at Story-1 plate height
tied cleanly into the Story-2 walls below the clerestory windows, with full
roof framing on both levels.

Bundles Preset #37 "Monitor Barn Residence" (assets/presets/monitor-barn-residence.acad,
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
PRESET_PATH = PRESET_DIR / "monitor-barn-residence.acad"
PRESET_SHA256 = "20C3EE24DF707A8E6EEFC22E3CC6A1461DDD35D570176604222E85E2B61BB053"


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


def _open(win, fn="monitor-barn-residence.acad"):
    assert win._open_preset(fn)
    _app().processEvents()
    return win._build_3d_faces("gable", rich=True)[0]


def _bbox(f):
    vs = f["v"]
    return tuple(g(v[i] for v in vs) for i in range(3) for g in (min, max))


# -- Preset #37 ---------------------------------------------------------------

def test_preset_37_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 9128
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Monitor Barn Residence", "monitor-barn-residence.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) == 47, names
    assert "Monitor Barn Residence" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Monitor Barn Residence", "monitor-barn-residence.acad") in pairs
    assert len(pairs) == 47


def test_preset_37_opens_and_items_intact(win):
    assert win._open_preset("monitor-barn-residence.acad")
    _app().processEvents()
    items = [it.to_dict() for it in win._canvas.scene().items() if hasattr(it, "to_dict")]
    assert len(items) == 32
    s2 = [d for d in items if int(d.get("_story") or 1) == 2]
    assert len(s2) == 12
    assert all(abs(float(d.get("elev_in", 0)) - 96.0) < 0.5 for d in s2)


# -- Roof fix: upper monitor gable + lower side-wing shed roofs ---------------

def test_upper_gable_fits_story2_monitor_with_ns_ridge(win):
    faces = _open(win)
    upper_roofs = [f for f in faces if f.get("m") == "roof" and not f.get("_mon_lower")
                   and max(v[2] for v in f["v"]) > 180.0]
    assert len(upper_roofs) == 2
    for f in upper_roofs:
        x0, x1, y0, y1, z0, z1 = _bbox(f)
        # Bounded to the 16' monitor (-96..96) plus eave overhang (~16..18"), NOT 36' (-216..216)
        assert x0 >= -120.0 and x1 <= 120.0, (x0, x1)
        assert y0 < -168.0 and y1 > 168.0, (y0, y1)
        assert z0 > 170.0 and z1 > 240.0, (z0, z1)

    ridges = [f for f in faces if f.get("m") == "ridge" and max(v[2] for v in f["v"]) > 200.0]
    assert ridges
    for f in ridges:
        x0, x1, y0, y1, _z0, _z1 = _bbox(f)
        # Ridge runs North-South along x ~ 0, spanning the 28' monitor length
        assert (y1 - y0) > 330.0 and (x1 - x0) < 16.0, (x0, x1, y0, y1)

    # No floating gable-end triangles at x = +/- 216 above Story 1
    upper_gables = [f for f in faces if f.get("m") == "gable" and min(v[2] for v in f["v"]) >= 180.0]
    assert len(upper_gables) == 2
    for f in upper_gables:
        x0, x1, y0, y1, _z0, _z1 = _bbox(f)
        assert x0 >= -102.0 and x1 <= 102.0, (x0, x1)
        assert abs(abs(y0) - 169.8) < 3.0 and abs(y1 - y0) < 1.0, (y0, y1)


def test_lower_wings_get_shed_roofs_below_clerestory_windows(win):
    faces = _open(win)
    lower_roofs = [f for f in faces if f.get("m") == "roof" and f.get("_mon_lower")]
    assert len(lower_roofs) == 2
    boxes = sorted([_bbox(f) for f in lower_roofs], key=lambda b: b[0])
    west, east = boxes
    # West wing shed: eave past -216 up to Story-2 west wall at -96
    assert west[0] < -216.0 and abs(west[1] - (-96.0)) < 1.5, west
    assert west[2] < -168.0 and west[3] > 168.0, west
    assert 85.0 <= west[4] <= 96.0 and 110.0 <= west[5] <= 136.0, west
    # East wing shed: Story-2 east wall at +96 down to eave past +216
    assert abs(east[0] - 96.0) < 1.5 and east[1] > 216.0, east
    assert east[2] < -168.0 and east[3] > 168.0, east
    assert 85.0 <= east[4] <= 96.0 and 110.0 <= east[5] <= 136.0, east

    # Story-2 clerestory windows on x = +/- 96 sit cleanly above the shed roofs
    s2_clerestory = [
        _bbox(f) for f in faces
        if f.get("m") == "glass" and min(v[2] for v in f["v"]) >= 96.0
        and abs(abs((_bbox(f)[0] + _bbox(f)[1]) / 2.0) - 96.0) < 4.0
    ]
    assert len(s2_clerestory) == 4
    min_sill = min(b[4] for b in s2_clerestory)
    assert max(west[5], east[5]) <= min_sill - 8.0, (west[5], east[5], min_sill)

    # Both wings have closed North & South triangular end walls (4 total)
    lower_gables = [f for f in faces if f.get("m") == "gable" and f.get("_mon_lower")]
    assert len(lower_gables) == 4


def test_framing_covers_both_lower_wings_and_upper_monitor(win):
    faces = _open(win)
    rf = [f for f in faces if f.get("m") == "roof_frame"]
    west_rf = [f for f in rf if max(v[0] for v in f["v"]) <= -90.0 and max(v[2] for v in f["v"]) < 140.0]
    east_rf = [f for f in rf if min(v[0] for v in f["v"]) >= 90.0 and max(v[2] for v in f["v"]) < 140.0]
    upper_rf = [f for f in rf if min(v[2] for v in f["v"]) >= 170.0]
    assert len(west_rf) >= 20, len(west_rf)
    assert len(east_rf) >= 20, len(east_rf)
    assert len(upper_rf) >= 20, len(upper_rf)
