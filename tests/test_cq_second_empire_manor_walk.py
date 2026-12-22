"""Regression tests for Wren Walk #51 - Second Empire Mansard Manor (Batch 49).

Covers:
1. Preset #50 (Second Empire Mansard Manor) bundled byte-identically, registered in
   drawing_library.py, 50 total presets (50-preset milestone).
2. 3D Furnished and Framing build cleanly for the manor: main block Mansard 9.5/12,
   right wing Hip 6.5/12, rear Flat 1/2/12, front Porch.
3. Reopening via Start a plan > Recent and File > Open Recent (isolated QSettings INI)
   puts second-empire-mansard-manor.acad in the window title, without "Untitled" or
   the " *" unsaved marker, including after the 3D view is opened.
"""
from __future__ import annotations

import gc
import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PRESET_PATH = REPO / "assets" / "presets" / "second-empire-mansard-manor.acad"
SOURCE_PATH = Path(r"C:\Users\Jduir\wren-walk\denncad-preset-drawings\second-empire-mansard-manor.acad")
EXPECTED_SHA = "d838acbfe768c37452873d3ecdd130d5286c5f79426b01db4ffba3895f70870f"
PRESET_NAME = "second-empire-mansard-manor.acad"


def _load_preset():
    return json.loads(PRESET_PATH.read_text(encoding="utf-8"))


def _build_manor_faces():
    import estimator
    import viewer3d

    data = _load_preset()
    est = data.get("estimator") or {}
    ts = estimator.EstimatorSettings()
    for k, v in est.items():
        if hasattr(ts, k):
            setattr(ts, k, v)
    return viewer3d.build_model(
        data["items"],
        wall_height_in=float(est.get("ceiling_ht_ft", 8.0)) * 12.0,
        roof_pitch=int(round(float(est.get("roof_pitch", 8)))),
        roof_style=est.get("stick_roof_style", "gable"),
        eave_in=float(est.get("rafter_overhang_ft", 1.5)) * 12.0,
        roofing=est.get("roof_material", "shingles"),
        foundation="crawl",
        est_settings=ts,
    )


def _bbox(face):
    vs = face.get("v", ())
    xs = [p[0] for p in vs]
    ys = [p[1] for p in vs]
    zs = [p[2] for p in vs]
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


# -- 1. Preset #50 bundled byte-identically & 50 total presets -----------------

def test_preset50_bundled_and_registered():
    import drawing_library

    assert PRESET_PATH.is_file(), f"Missing {PRESET_PATH}"
    raw = PRESET_PATH.read_bytes()
    assert len(raw) == 3818
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_SHA
    if SOURCE_PATH.is_file():
        assert SOURCE_PATH.read_bytes() == raw, "Bundled preset differs from Wren's saved drawing"

    assert ("Second Empire Mansard Manor", PRESET_NAME) in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [p.name for _lbl, p in presets]
    labels = [lbl for lbl, _p in presets]
    assert "Second Empire Mansard Manor" in labels
    assert PRESET_NAME in names
    assert len(presets) == 56, f"Expected 56 presets, got {len(presets)}: {names}"
    assert drawing_library.house_preset_path(PRESET_NAME) == PRESET_PATH
    assert len(list((REPO / "assets" / "presets").glob("*.acad"))) == 56

    data = _load_preset()
    assert len(data["items"]) == 11
    roofs = {(it["roof_style"], float(it["pitch"])) for it in data["items"] if it.get("type") == "roof"}
    assert roofs == {("mansard", 9.5), ("hip", 6.5), ("flat", 0.5)}
    assert any(it.get("kind") == "Porch" for it in data["items"])


# -- 2. 3D Furnished + Framing build cleanly ----------------------------------

def test_manor_3d_furnished_and_framing_build_cleanly():
    faces = _build_manor_faces()
    assert len(faces) > 1000
    for f in faces:
        for p in f.get("v", ()):
            assert all(c == c and abs(c) < 1e6 for c in p), f"Bad vertex in {f.get('m')}: {p}"

    roof = [f for f in faces if f.get("m") == "roof"]

    # Main block Mansard 9.5/12: four steep slopes rising to a flat deck at the top.
    mansard = [f for f in roof if _bbox(f)[1] <= 215.0 and _bbox(f)[0] >= -310.0
               and _bbox(f)[2] >= -200.0 and _bbox(f)[3] <= 176.0 and _bbox(f)[4] >= 190.0]
    assert len(mansard) == 5, f"Expected 4 mansard slopes + deck, got {len(mansard)}"
    slopes = [f for f in mansard if _bbox(f)[5] - _bbox(f)[4] > 1.0]
    deck = [f for f in mansard if _bbox(f)[5] - _bbox(f)[4] <= 1.0]
    assert len(slopes) == 4 and len(deck) == 1
    top = max(_bbox(f)[5] for f in mansard)
    base = min(_bbox(f)[4] for f in slopes)
    assert top - base > 90.0, f"Mansard 9.5/12 slopes should be tall: {base}..{top}"

    # Right wing Hip 6.5/12: four hip faces carrying pitch 6.5.
    hip = [f for f in roof if f.get("pitch") == 6.5]
    assert len(hip) == 4, f"Expected 4 hip faces at 6.5/12, got {len(hip)}"
    assert all(_bbox(f)[0] >= 180.0 for f in hip)

    # Rear Flat 1/2/12: level roof plane behind the main block with parapet.
    flat = [f for f in roof if _bbox(f)[3] <= -190.0]
    assert len(flat) == 1, f"Expected rear flat roof plane, got {len(flat)}"
    assert _bbox(flat[0])[5] - _bbox(flat[0])[4] < 1.0
    assert any(f.get("m") == "parapet" for f in faces)

    # Front porch: deck, posts and railing in front of the main block.
    porch_front = [f for f in faces if f.get("m") in ("deck", "porch", "rail") and _bbox(f)[2] >= 160.0]
    assert any(f.get("m") == "deck" for f in porch_front)
    assert any(f.get("m") == "porch" for f in porch_front)
    assert any(f.get("m") == "rail" for f in porch_front)

    # Framing: roof framing members for main block, wing, rear flat roof and porch roof.
    frame = [f for f in faces if f.get("m") == "roof_frame"]
    assert frame, "No roof framing built"
    main_fr = [f for f in frame if _bbox(f)[0] < 200.0 and _bbox(f)[2] > -190.0 and _bbox(f)[3] < 160.0]
    wing_fr = [f for f in frame if _bbox(f)[0] >= 200.0]
    rear_fr = [f for f in frame if _bbox(f)[3] <= -190.0]
    porch_fr = [f for f in frame if _bbox(f)[2] >= 160.0]
    assert len(main_fr) > 100, len(main_fr)
    assert len(wing_fr) > 50, len(wing_fr)
    assert len(rear_fr) > 20, len(rear_fr)
    assert len(porch_fr) > 20, len(porch_fr)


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
    assert len([it for it in w._canvas.scene().items() if getattr(it, "to_dict", None)]) >= 11


def test_recent_open_sets_window_title(tmp_path):
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from mainwindow import MainWindow

    copy_path = tmp_path / PRESET_NAME
    copy_path.write_bytes(PRESET_PATH.read_bytes())

    settings_file = Path(QSettings().fileName())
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

        w = MainWindow()
        w.show()
        _app.processEvents()
        w._refresh_sheet_start()
        gc.collect()
        assert "Untitled" in w.windowTitle()

        # Start a plan > Recent
        btns = getattr(w, "_sheet_recent_btns", [])
        assert btns and btns[0].text() == copy_path.name
        QTest.mouseClick(btns[0], Qt.MouseButton.LeftButton)
        _assert_titled(w, _app)
        assert w._sheet_start.isHidden()

        # The title stays right once the 3D view is opened.
        w._act_show_3d()
        _assert_titled(w, _app)

        # File > Open Recent
        w._act_new()
        _app.processEvents()
        assert "Untitled" in w.windowTitle()
        w._fill_recent_menu()
        gc.collect()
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
