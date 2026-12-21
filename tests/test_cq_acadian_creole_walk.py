"""Regression tests for Wren Walk #46 - Acadian Creole Cottage (Batch 44).

1. MEDIUM: Batch 43's Italianate Villa front porch stair fix passed its headless
   test but not live 3D. The live app builds 3D with the drawing's estimator
   settings; the brick villa's masonry veneer takes no deck ledger
   (takeoff_rules.ledger_allowed), so the porch ledger was None and the Batch 43
   rule, which required a ledger, never fired. The test had called build_model
   without est_settings. Fixed in viewer3d._deck_stair_side; checked here through
   the real MainWindow path for the villa and across all 45 presets.
2. LOW/MED: Start a plan > Recent after relaunch. Covered with isolated INI
   QSettings holding 1 and several recent_files entries.
3. Bundles Preset #45 "Acadian Creole Cottage" (5,305 B, 18 items,
   SHA256 7658e297b45d77ab69990c9fb576f67193444f1d6cef35ba8340158cf3758674).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

import viewer3d as v3
from drawing_library import house_preset_path, list_house_presets
from tests._offscreen import app, dispose_window

REPO = Path(__file__).resolve().parents[1]
PRESET_NAME = "acadian-creole-cottage.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
EXPECTED_BYTES = 5305
EXPECTED_SHA256 = "7658e297b45d77ab69990c9fb576f67193444f1d6cef35ba8340158cf3758674"

_WIN = []


def _window():
    if not _WIN:
        app()
        from mainwindow import MainWindow
        _WIN.append(MainWindow())
    return _WIN[0]


def _app_faces(name):
    """3D faces exactly as the live app builds them for a house preset."""
    w = _window()
    assert w._open_preset(name), name
    return w._build_3d_faces('', rich=True)[0]


def _bb(f):
    pts = f.get("v") or f.get("pts") or ()
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    return min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)


def _stair_sides(name):
    calls = []
    orig = v3._deck_stair_side

    def spy(lay, house_items=None):
        r = orig(lay, house_items)
        calls.append((tuple(round(v) for v in lay['bb']), lay.get('kind'), r))
        return r

    v3._deck_stair_side = spy
    try:
        _app_faces(name)
    finally:
        v3._deck_stair_side = orig
    return sorted(set(calls))


# ---------------------------------------------------------------- preset #45
def test_preset_45_bundled_verbatim_and_listed():
    assert PRESET_PATH.is_file()
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == EXPECTED_BYTES
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA256
    data = json.loads(raw.decode("utf-8"))
    assert len(data.get("items") or []) == 18
    presets = list_house_presets()
    names = [Path(fn).name for _label, fn in presets]
    assert len(presets) == 49, names
    assert ("Acadian Creole Cottage", PRESET_NAME) in [
        (label, Path(fn).name) for label, fn in presets]
    assert house_preset_path(PRESET_NAME).resolve() == PRESET_PATH.resolve()


def test_preset_45_opens_in_app_and_builds_3d():
    w = _window()
    assert w._open_preset(PRESET_NAME)
    faces, stories, foundation, _h, _p = w._build_3d_faces('', rich=True)
    assert stories == 1
    mats = {}
    for f in faces:
        mats[f.get("m")] = mats.get(f.get("m"), 0) + 1
    for m in ("roof", "wall_ext", "porch", "rail", "deck", "foundation"):
        assert mats.get(m), (m, sorted(mats))
    # Both raised porches (36 in) are present: front gallery 32x8 ft on the
    # south (y 120..216) and rear porch (y -192..-120).
    sides = _stair_sides(PRESET_NAME)
    porches = {bb: side for bb, kind, side in sides if kind == 'Porch'}
    assert porches.get((-192, 120, 192, 216)) == 'x0', sides
    assert porches.get((-192, -192, 24, -120)) == 'y0', sides


# ------------------------------------------ villa front stairs, real app path
def test_villa_front_porch_stairs_on_front_edge_in_real_app_path():
    faces = _app_faces("italianate-villa.acad")
    deck = [_bb(f) for f in faces if f.get("m") == "deck"]
    front = [b for b in deck if b[1] > 168.5]
    assert front, "front porch stairs are not on the front edge (live app path)"
    assert all(b[0] >= -78.5 and b[3] <= -41.5 for b in front), front
    west = [b for b in deck
            if b[3] < -168.5 and b[0] > -240.0 and b[1] > 90.0 and b[4] < 175.0]
    assert west == [], west


def test_all_45_presets_stair_sides_real_app_path():
    presets = list_house_presets()
    assert len(presets) == 49
    got = {}
    for _label, fn in presets:
        name = Path(fn).name
        got[name] = [(bb, kind, side) for bb, kind, side in _stair_sides(name)]
    villa = got["italianate-villa.acad"]
    assert ((-168, 96, 48, 168), 'Porch', 'y1') in villa, villa
    assert not any(bb == (-168, 96, 48, 168) and side == 'x0' for bb, _k, side in villa)
    # Every covered front porch that the app draws has stairs on some edge.
    assert all(side in ('x0', 'x1', 'y0', 'y1') for lst in got.values()
               for _bb_, _k, side in lst)


# ------------------------------------------------------ Start a plan > Recent
def _settings_file():
    from PySide6.QtCore import QSettings
    return Path(QSettings().fileName())


def _write_ini_recent(lines):
    p = _settings_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    body = "[General]\ndisclaimer_seen=true\n"
    if lines is not None:
        body += "recent_files=" + lines + "\n"
    p.write_text(body, encoding="utf-8")
    from PySide6.QtCore import QSettings
    QSettings().sync()


def _fresh_window():
    from mainwindow import MainWindow
    w = MainWindow()
    app().processEvents()
    w._refresh_sheet_start()
    return w


def _recent_buttons(w):
    return [b.text() for b in getattr(w, '_sheet_recent_btns', [])]


@pytest.mark.parametrize("count", [1, 3])
def test_start_card_lists_recent_from_isolated_ini(tmp_path, count):
    files = []
    for i in range(count):
        f = tmp_path / ("recent-%d.acad" % i)
        f.write_text("{}", encoding="utf-8")
        files.append(f)
    # Qt INI writes a list comma-separated with doubled backslashes.
    line = ", ".join(str(f).replace("\\", "\\\\") for f in files)
    old = _settings_file().read_bytes() if _settings_file().is_file() else None
    wins = []
    try:
        _write_ini_recent(line)
        w = _fresh_window()
        wins.append(w)
        assert w._recent_paths() == [str(f) for f in files]
        assert _recent_buttons(w) == [f.name for f in files]
        assert not w._sheet_recent_title.isHidden()
        assert not w._sheet_recent_box.isHidden()
    finally:
        for w in wins:
            dispose_window(w)
        if old is None:
            if _settings_file().is_file():
                _settings_file().unlink()
        else:
            _settings_file().write_bytes(old)
