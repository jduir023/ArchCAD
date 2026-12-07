# -*- coding: utf-8 -*-
"""cq-r14: deck-height fixes, floor-plan tips, and ground snow load."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from mainwindow import (
    deck_height_range_err,
    GROUND_SNOW_DEFAULT,
    GROUND_SNOW_MAX,
    GROUND_SNOW_MIN,
    GROUND_SNOW_TIP,
    parse_deck_height_in,
    parse_ground_snow,
)
from items import RoomItem
from tests._offscreen import app


def _window():
    qapp = app()
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    return qapp, w


def _close(qapp, w):
    w.close()
    qapp.processEvents()


def _porch(w):
    room = RoomItem(180, 120)
    room.label = "Front Porch"
    w._canvas.scene().addItem(room)
    room.setSelected(True)
    w._on_selection_changed([room])
    return room


def _is_error_style(box) -> bool:
    sheet = box.styleSheet() or ""
    return "c04040" in sheet.lower() or "red" in sheet.lower() or "border" in sheet.lower()


def test_cq_r14_junk_over_stored_height_is_not_deleted():
    qapp, w = _window()
    try:
        porch = _porch(w)
        w._prop_deck_height.setText("4' 6\"")
        w._prop_commit_deck_height()
        qapp.processEvents()
        assert abs(porch.deck_height_in - 54.0) < 0.01
        before = w._canvas._undo_stack.count()

        w._prop_deck_height.setText("abc")
        w._prop_commit_deck_height()
        qapp.processEvents()
        assert abs(porch.deck_height_in - 54.0) < 0.01
        assert porch.to_dict()["deck_height_in"] == porch.deck_height_in
        assert w._prop_deck_height.text() == "abc"
        assert _is_error_style(w._prop_deck_height)
        msg = w._status.currentMessage() or ""
        assert "Cannot read deck height" in msg
        assert "abc" in msg
        assert w._canvas._undo_stack.count() == before
    finally:
        _close(qapp, w)
    print("test_cq_r14_junk_over_stored_height_is_not_deleted: PASS")


def test_cq_r14_height_over_20_ft_is_rejected():
    inches, err = parse_deck_height_in("48")
    assert inches is None and err == deck_height_range_err("48")
    inches, err = parse_deck_height_in("400")
    assert inches is None and err == deck_height_range_err("400")
    inches, err = parse_deck_height_in("20")
    assert inches == 240.0 and err is None
    inches, err = parse_deck_height_in('240"')
    assert inches == 240.0 and err is None

    qapp, w = _window()
    try:
        porch = _porch(w)
        w._prop_deck_height.setText("4' 6\"")
        w._prop_commit_deck_height()
        qapp.processEvents()
        assert abs(porch.deck_height_in - 54.0) < 0.01
        before = w._canvas._undo_stack.count()

        for raw in ("48", "400"):
            w._prop_deck_height.setText(raw)
            w._prop_commit_deck_height()
            qapp.processEvents()
            assert abs(porch.deck_height_in - 54.0) < 0.01, raw
            assert porch.to_dict()["deck_height_in"] == porch.deck_height_in
            assert w._prop_deck_height.text() == raw
            assert _is_error_style(w._prop_deck_height)
            assert (w._status.currentMessage() or "") == deck_height_range_err(raw)
            assert w._canvas._undo_stack.count() == before
    finally:
        _close(qapp, w)
    print("test_cq_r14_height_over_20_ft_is_rejected: PASS")




def _save_est(w, tmp: Path, **est_over):
    w._canvas.project_path = str(tmp)
    assert w._canvas.save_project()
    data = json.loads(tmp.read_text(encoding="utf-8"))
    est = dict(data.get("estimator") or {})
    est.update(est_over)
    data["estimator"] = est
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def test_cq_r14_parse_ground_snow_default_and_clamp():
    n, warn = parse_ground_snow(None)
    assert n == GROUND_SNOW_DEFAULT and warn is None
    n, warn = parse_ground_snow("")
    assert n == GROUND_SNOW_DEFAULT and warn is None
    n, warn = parse_ground_snow("  ")
    assert n == GROUND_SNOW_DEFAULT and warn is None
    n, warn = parse_ground_snow(30)
    assert n == 30 and warn is None
    n, warn = parse_ground_snow(0)
    assert n == 0 and warn is None
    n, warn = parse_ground_snow(300)
    assert n == 300 and warn is None
    n, warn = parse_ground_snow(-5)
    assert n == GROUND_SNOW_MIN and warn and "below" in warn
    n, warn = parse_ground_snow(400)
    assert n == GROUND_SNOW_MAX and warn and "above" in warn
    n, warn = parse_ground_snow("nope")
    assert n == GROUND_SNOW_DEFAULT and warn and "not a number" in warn
    print("test_cq_r14_parse_ground_snow_default_and_clamp: PASS")


def test_cq_r14_ground_snow_round_trip_clamp_and_passthrough():
    qapp, w = _window()
    try:
        assert w._est_ground_snow.value() == GROUND_SNOW_DEFAULT
        assert w._est_ground_snow_value() == GROUND_SNOW_DEFAULT
        assert w._est_ground_snow.toolTip() == GROUND_SNOW_TIP
        assert "2024 IRC Figure R301.2(3)" in GROUND_SNOW_TIP and "R301.2.3" in GROUND_SNOW_TIP  # B3 9:26: 2024 only
        assert "70 psf" in GROUND_SNOW_TIP
        settings = w._build_est_settings()
        assert float(getattr(settings, "ground_snow_psf")) == float(GROUND_SNOW_DEFAULT)

        w._est_set_ground_snow(70)
        assert w._est_ground_snow_value() == 70
        settings = w._build_est_settings()
        assert float(getattr(settings, "ground_snow_psf")) == 70.0

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "snow.acad"
            _save_est(w, path)
            data = json.loads(path.read_text(encoding="utf-8"))
            assert data["estimator"]["ground_snow_psf"] == 70

            w._est_set_ground_snow(30)
            w._est_read_settings_from_file(str(path))
            qapp.processEvents()
            assert w._est_ground_snow_value() == 70
            assert w._est_load_warnings == []

            # Old file with no key loads as 30, no warning.
            missing = Path(td) / "old.acad"
            _save_est(w, missing)
            data = json.loads(missing.read_text(encoding="utf-8"))
            data["estimator"].pop("ground_snow_psf", None)
            missing.write_text(json.dumps(data, indent=2), encoding="utf-8")
            w._est_set_ground_snow(70)
            w._est_read_settings_from_file(str(missing))
            qapp.processEvents()
            assert w._est_ground_snow_value() == GROUND_SNOW_DEFAULT
            assert w._est_load_warnings == []
            assert (w._status.currentMessage() or "") == ""

            # Out of range clamps with a visible warning.
            high = Path(td) / "high.acad"
            _save_est(w, high, ground_snow_psf=400)
            w._est_read_settings_from_file(str(high))
            qapp.processEvents()
            assert w._est_ground_snow_value() == GROUND_SNOW_MAX
            assert any("400" in m and "300" in m for m in w._est_load_warnings), w._est_load_warnings
            assert "300" in (w._status.currentMessage() or "")

            low = Path(td) / "low.acad"
            _save_est(w, low, ground_snow_psf=-10)
            w._est_read_settings_from_file(str(low))
            qapp.processEvents()
            assert w._est_ground_snow_value() == GROUND_SNOW_MIN
            assert any("-10" in m or "below" in m for m in w._est_load_warnings)

            # New project restores the default and clears the warning.
            w._canvas.new_project()
            qapp.processEvents()
            assert w._est_ground_snow_value() == GROUND_SNOW_DEFAULT
            assert w._est_load_warnings == []
            assert float(getattr(w._build_est_settings(), "ground_snow_psf")) == float(
                GROUND_SNOW_DEFAULT)
    finally:
        _close(qapp, w)
    print("test_cq_r14_ground_snow_round_trip_clamp_and_passthrough: PASS")

if __name__ == "__main__":
    test_cq_r14_junk_over_stored_height_is_not_deleted()
    test_cq_r14_height_over_20_ft_is_rejected()
    test_cq_r14_parse_ground_snow_default_and_clamp()
    test_cq_r14_ground_snow_round_trip_clamp_and_passthrough()
