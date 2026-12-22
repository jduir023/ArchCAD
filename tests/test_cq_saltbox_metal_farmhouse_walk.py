"""Regression tests for Wren Walk #52 - Saltbox Ribbed Metal Farmhouse (Batch 50).

Covers:
1. Preset #51 (Saltbox Ribbed Metal Farmhouse) bundled byte-identically, registered in
   drawing_library.py, 51 total presets.
2. 3D Furnished and Framing build cleanly for the farmhouse: 2-story main block Gable
   8/12, rear cat-slide Shed 8/12, front porch Shed 4/12, side garage wing Gable 6/12
   (saved roof section), Ribbed metal (Mac-D) roof & siding and 3 ft charcoal metal
   wainscot.
3. Reopening via Start a plan > Recent and File > Open Recent (isolated QSettings INI)
   gives the clean window title "DennCad - saltbox-ribbed-metal-farmhouse.acad"
   without "Untitled" or the " *" unsaved marker.
"""
from __future__ import annotations

import gc
import hashlib
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PRESET_NAME = "saltbox-ribbed-metal-farmhouse.acad"
PRESET_PATH = REPO / "assets" / "presets" / PRESET_NAME
SOURCE_PATH = Path(r"C:\Users\Jduir\wren-walk\denncad-preset-drawings") / PRESET_NAME
EXPECTED_SHA = "5f6b3a10477812b738da0d99b9cb177ab0961f3961fb9b0cba83f06492cd2ff9"



def _load_preset():
    return json.loads(PRESET_PATH.read_text(encoding="utf-8"))


def _faces():
    """Real app path: MainWindow opens the preset and builds 3D with its settings.

    The window is not kept after the test: a MainWindow left alive in module globals
    (protected from the per-test top-level reaper) upset later MainWindow tests.
    """
    from tests._offscreen import app
    app()
    from mainwindow import MainWindow

    w = MainWindow()
    assert w._open_preset(PRESET_NAME), PRESET_NAME
    return w._build_3d_faces("", rich=True)[0]


def _bbox(face):
    vs = face.get("v", ())
    return (min(p[0] for p in vs), max(p[0] for p in vs),
            min(p[1] for p in vs), max(p[1] for p in vs),
            min(p[2] for p in vs), max(p[2] for p in vs))


# -- 1. Preset #51 bundled byte-identically & 51 total presets -----------------

def test_preset51_bundled_and_registered():
    import drawing_library

    assert PRESET_PATH.is_file(), f"Missing {PRESET_PATH}"
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == 5669
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA
    if SOURCE_PATH.is_file():
        assert SOURCE_PATH.read_bytes() == raw, "Bundled preset differs from Wren's saved drawing"

    assert ("Saltbox Ribbed Metal Farmhouse", PRESET_NAME) in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [p.name for _lbl, p in presets]
    labels = [lbl for lbl, _p in presets]
    assert "Saltbox Ribbed Metal Farmhouse" in labels
    assert PRESET_NAME in names
    assert len(presets) == 55, f"Expected 55 presets, got {len(presets)}: {names}"
    assert drawing_library.house_preset_path(PRESET_NAME) == PRESET_PATH
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 55

    data = _load_preset()
    assert len(data["items"]) == 18
    roofs = {(it["roof_style"], float(it["pitch"]), it.get("ridge"))
             for it in data["items"] if it.get("type") == "roof"}
    assert roofs == {("gable", 8.0, "x"), ("shed", 8.0, "y"), ("shed", 4.0, "y"), ("gable", 6.0, "y")}
    est = data.get("estimator") or {}
    assert est.get("roof_material") == "ribbed_metal"
    assert (est.get("siding_3d") or {}).get("viewer") == "ribbed_metal"
    assert est.get("wainscot_on") is True
    assert est.get("wainscot_material") == "metal_panel"
    assert float(est.get("wainscot_height_ft")) == 3.0
    assert any(it.get("kind") == "Deck" for it in data["items"])


# -- 2. 3D Furnished + Framing build cleanly ----------------------------------

def test_saltbox_3d_furnished_and_framing_build_cleanly():
    from scene3d import build_scene

    faces = _faces()
    assert len(faces) > 5000
    for f in faces:
        for p in f.get("v", ()):
            assert all(c == c and abs(c) < 1e6 for c in p), f"Bad vertex in {f.get('m')}: {p}"

    roof = [f for f in faces if f.get("m") == "roof"]
    assert all(f.get("detail") == "mac_d" for f in roof), "Roof should be Ribbed metal (Mac-D)"

    # Main block Gable 8/12 (ridge along x at y=42, second story): two slopes.
    main = [f for f in roof if f.get("pitch") == 8.0]
    assert len(main) == 2, f"Expected 2 main gable slopes at 8/12, got {len(main)}"
    for f in main:
        b = _bbox(f)
        # Batch 51: the main roof no longer runs on over the garage wing; its rear
        # (north) slope is bounded by the rear cat-slide wall line, so check the rise
        # from the ridge rather than the full eave-to-ridge 96 in.
        assert b[5] == pytest.approx(276.0, abs=1.0) and b[5] - b[4] >= 80.0
        run = b[3] - b[2]
        assert (b[5] - b[4]) / run * 12.0 == pytest.approx(8.0, abs=0.1)
    assert any(_bbox(f)[3] <= 42.5 for f in main) and any(_bbox(f)[2] >= 41.5 for f in main)

    # Rear cat-slide Shed 8/12: single plane falling to the rear (north) eave.
    rear = [f for f in roof if _bbox(f)[3] <= -60.0]
    assert len(rear) == 1, f"Expected rear cat-slide shed plane, got {len(rear)}"
    rb = _bbox(rear[0])
    assert rb[2] <= -252.0 and rb[5] > 200.0
    rear_pts = {(round(p[1], 1), round(p[2], 1)) for p in rear[0]["v"]}
    low = min(rear_pts, key=lambda t: t[0])
    high = max(rear_pts, key=lambda t: t[0])
    assert low[1] < high[1], "Cat-slide shed should fall toward the rear"
    assert (high[1] - low[1]) / (high[0] - low[0]) * 12.0 == pytest.approx(8.0, abs=0.1)

    # Front porch Shed 4/12 over the front deck.
    porch = [f for f in roof if _bbox(f)[3] >= 280.0]
    assert len(porch) == 1, f"Expected front porch shed plane, got {len(porch)}"
    pp = {(round(p[1], 1), round(p[2], 1)) for p in porch[0]["v"]}
    hi = min(pp, key=lambda t: t[0])
    lo = max(pp, key=lambda t: t[0])
    assert hi[1] > lo[1], "Porch shed should fall toward the front"
    assert (hi[1] - lo[1]) / (lo[0] - hi[0]) * 12.0 == pytest.approx(4.0, abs=0.1)
    assert any(it.get("kind") == "Deck" for it in _load_preset()["items"])
    assert any(f.get("m") == "deck" for f in faces)

    # Side garage wing (x 192..408): its own saved 6/12 perpendicular gable (ridge
    # along y at x=300, Story-1 plate 96), not swallowed by the main 8/12 gable.
    garage_roof = [f for f in roof if f.get("pitch") == 6.0]
    assert len(garage_roof) == 2, f"Garage wing roof missing: {len(garage_roof)}"
    for f in garage_roof:
        b = _bbox(f)
        assert f.get("pitch") == 6.0, f"Garage wing roof is not its own 6/12 gable: pitch {f.get('pitch')} {b}"
        assert b[4] < 100.0 and b[5] == pytest.approx(150.0, abs=1.0), f"Garage roof not at Story-1 plate: {b}"
        run = (b[1] - b[0])
        assert (b[5] - b[4]) / run * 12.0 == pytest.approx(6.0, abs=0.15), b
    # Perpendicular: garage ridge runs along y (front-to-back), main ridge along x.
    assert any(_bbox(f)[1] <= 300.5 for f in garage_roof) and any(_bbox(f)[0] >= 299.5 for f in garage_roof)
    for f in garage_roof:
        b = _bbox(f)
        assert b[3] - b[2] > b[1] - b[0], f"Garage ridge should run along y: {b}"
    garage_ridges = [f for f in faces if f.get("m") == "ridge" and f.get("part") is None
                     and _bbox(f)[0] >= 290.0 and _bbox(f)[1] <= 310.0]
    assert garage_ridges, "Garage 6/12 ridge cap missing"
    for f in garage_ridges:
        b = _bbox(f)
        assert b[3] - b[2] > 200.0 and b[1] - b[0] < 12.0, f"Garage ridge not along y: {b}"
    # Garage gable ends on its north (y=-84) and south (y=168) walls at the Story-1 plate.
    gg_n = [f for f in faces if f.get("m") == "gable" and _bbox(f)[0] >= 191.0 and _bbox(f)[1] <= 409.0
            and abs(_bbox(f)[2] + 84.0) < 1.0 and abs(_bbox(f)[3] + 84.0) < 1.0 and _bbox(f)[5] > 140.0]
    gg_s = [f for f in faces if f.get("m") == "gable" and _bbox(f)[0] >= 191.0 and _bbox(f)[1] <= 409.0
            and abs(_bbox(f)[2] - 168.0) < 1.0 and abs(_bbox(f)[3] - 168.0) < 1.0 and _bbox(f)[5] > 140.0]
    assert gg_n and gg_s, f"Garage north/south gable ends missing: {len(gg_n)} {len(gg_s)}"
    assert all(_bbox(f)[4] == pytest.approx(96.0, abs=1.0) for f in gg_n + gg_s)
    # Main 2-story 8/12 gable stops at the main block's east wall (x=192), not over the garage.
    for f in main:
        b = _bbox(f)
        assert b[1] < 215.0, f"Main 8/12 gable still carries over the garage wing: {b}"
    main_east = [f for f in faces if f.get("m") == "gable" and abs(_bbox(f)[0] - 192.0) < 1.0
                 and abs(_bbox(f)[1] - 192.0) < 1.0 and _bbox(f)[4] >= 191.0]
    assert main_east, "Main block east gable end at x=192 missing"

    # Ribbed metal siding + 3 ft charcoal metal wainscot.
    wain = [f for f in faces if f.get("part") == "wainscot"]
    assert wain, "No wainscot band built"
    fin = wain[0].get("finish") or {}
    assert fin.get("wainscot_material") == "metal_panel", fin
    assert str(fin.get("wainscot_color")).lower() == "#535654", fin
    assert float(fin.get("wainscot_height_in")) == 36.0, fin
    bands = [f for f in wain if _bbox(f)[5] - _bbox(f)[4] > 1.0]
    assert bands and all(_bbox(f)[5] == pytest.approx(36.0, abs=0.5) for f in bands)

    furnished = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True})
    fmats = {(m.part, str(m.material)) for m in furnished.meshes}
    assert any(part == "roof" and mat.startswith("macdroof") for part, mat in fmats), fmats
    assert any(part == "wall" and mat.startswith("siding") for part, mat in fmats), fmats
    assert any(part == "wainscot" and mat.startswith("wain:metal_panel") for part, mat in fmats), fmats

    # Framing: roof framing over main block, rear lean-to, front porch and garage wing.
    frame = [f for f in faces if f.get("m") == "roof_frame"]
    assert frame, "No roof framing built"

    def region(f):
        b = _bbox(f)
        cx, cy = (b[0] + b[1]) / 2.0, (b[2] + b[3]) / 2.0
        if cy < -84.0:
            return "rear"
        if cy > 168.0:
            return "porch"
        if cx > 192.0:
            return "garage"
        return "main"

    counts = {r: sum(1 for f in frame if region(f) == r) for r in ("main", "rear", "porch", "garage")}
    assert counts["main"] > 100, counts
    assert counts["rear"] > 100, counts
    assert counts["porch"] > 20, counts
    assert counts["garage"] > 50, counts

    # Framing: the garage wing's own 6/12 gable rafters span along x up to a ridge
    # along y at x=300 (perpendicular to the main block), seated at the Story-1 plate;
    # no main-roof framing (z above ~200) runs over the garage wing.
    def fb(f):
        return _bbox(f)

    g_raf = [f for f in frame if fb(f)[0] >= 186.0 and fb(f)[1] <= 414.0
             and (fb(f)[1] - fb(f)[0]) > 60.0 and (fb(f)[3] - fb(f)[2]) < 4.0
             and 80.0 < fb(f)[4] and fb(f)[5] < 160.0]
    assert len(g_raf) >= 8, f"Garage 6/12 rafters spanning x missing: {len(g_raf)}"
    g_ridge = [f for f in frame if 290.0 <= fb(f)[0] and fb(f)[1] <= 310.0
               and (fb(f)[3] - fb(f)[2]) > 150.0 and fb(f)[4] > 130.0]
    assert g_ridge, "Garage framing ridge along y at x=300 missing"
    over = [f for f in frame if (fb(f)[0] + fb(f)[1]) / 2.0 > 215.0 and fb(f)[4] > 200.0]
    assert not over, f"Main roof framing still runs over the garage wing: {len(over)}"

    framing = build_scene(faces, None, "exterior", {"stage": "framing", "style": "shaded", "framing": True})
    assert any(m.part == "roof_frame" for m in framing.meshes), "Framing scene has no roof framing"


# -- 3. Window title after Start a plan > Recent and File > Open Recent --------

def _assert_titled(w, app):
    from PySide6.QtTest import QTest

    for _ in range(3):
        app.processEvents()
        QTest.qWait(150)
    title = w.windowTitle()
    assert PRESET_NAME in title, f"Window title missing file name: {title!r}"
    assert "Untitled" not in title, f"Window title still Untitled: {title!r}"
    assert not title.rstrip().endswith("*"), f"Window title marked unsaved: {title!r}"
    assert not w._document_is_dirty()
    assert len([it for it in w._canvas.scene().items() if getattr(it, "to_dict", None)]) >= 18


def test_recent_open_sets_window_title(tmp_path):
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from mainwindow import MainWindow

    copy_path = tmp_path / PRESET_NAME
    copy_path.write_bytes(PRESET_PATH.read_bytes())

    settings_file = Path(QSettings().fileName())
    assert settings_file.suffix.lower() == ".ini", f"QSettings not isolated to INI: {settings_file}"
    old_bytes = settings_file.read_bytes() if settings_file.is_file() else None
    w = None
    try:
        settings_file.parent.mkdir(parents=True, exist_ok=True)
        escaped = str(copy_path).replace("\\", "\\\\")
        settings_file.write_text(
            f"[General]\ndisclaimer_seen=true\nrecent_files={escaped}\n",
            encoding="utf-8",
        )
        QSettings().sync()

        # Fresh window, like tests/test_cq_second_empire_manor_walk.py; the per-test
        # top-level reaper in tests/conftest.py closes it afterwards.
        w = MainWindow()
        w.show()
        _app.processEvents()
        w._refresh_sheet_start()
        assert "Untitled" in w.windowTitle()

        # Start a plan > Recent
        btns = getattr(w, "_sheet_recent_btns", [])
        assert btns and btns[0].text() == copy_path.name
        QTest.mouseClick(btns[0], Qt.MouseButton.LeftButton)
        _assert_titled(w, _app)
        assert w._sheet_start.isHidden()

        # File > Open Recent
        w._act_new()
        _app.processEvents()
        assert "Untitled" in w.windowTitle()
        w._fill_recent_menu()
        acts = [a for a in w._recent_menu.actions() if a.data()]
        assert acts and copy_path.name in acts[0].text()
        acts[0].trigger()
        _assert_titled(w, _app)
    finally:
        if w is not None:
            w.close()
        if old_bytes is None:
            if settings_file.is_file():
                settings_file.unlink()
        else:
            settings_file.write_bytes(old_bytes)
        QSettings().sync()
