# -*- coding: utf-8 -*-
"""cq-r10: design wind speed and exposure settings, file round-trip, ky dict."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from tests._offscreen import app

WIND_TIP = "Per 2024 IRC Figure R301.2(2) (R301.2.1); confirm with local building dept."  # B3 9:26: 2024 only


def _window():
    qapp = app()
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    return qapp, w


def test_cq_r10_wind_controls_default_and_feed_ky():
    qapp, w = _window()
    assert w._est_wind_speed.minimum() == 85
    assert w._est_wind_speed.maximum() == 200
    assert w._est_wind_speed_value() == 115
    assert w._est_wind_exposure_value() == "B"
    assert w._est_wind_speed.toolTip() == WIND_TIP
    assert w._est_wind_exposure.toolTip() == WIND_TIP
    ky = w._build_ky_settings()
    assert ky["wind_speed_mph"] == 115
    assert ky["wind_exposure"] == "B"
    w._est_set_wind_speed(130)
    w._est_set_wind_exposure("C")
    ky = w._build_ky_settings()
    assert ky["wind_speed_mph"] == 130
    assert ky["wind_exposure"] == "C"
    w.close()
    qapp.processEvents()
    print("test_cq_r10_wind_controls_default_and_feed_ky: PASS")


def test_cq_r10_wind_settings_round_trip_in_file():
    qapp, w = _window()
    w._est_set_wind_speed(140)
    w._est_set_wind_exposure("D")
    tmp = Path(tempfile.mkdtemp()) / "cqr10-wind-round-trip.acad"
    w._canvas.project_path = str(tmp)
    assert w._canvas.save_project()
    data = json.loads(tmp.read_text(encoding="utf-8"))
    assert data["estimator"]["wind_speed_mph"] == 140
    assert data["estimator"]["wind_exposure"] == "D"
    w._est_set_wind_speed(90)
    w._est_set_wind_exposure("B")
    assert w._canvas.open_project(str(tmp))
    qapp.processEvents()
    assert w._est_wind_speed_value() == 140
    assert w._est_wind_exposure_value() == "D"
    ky = w._build_ky_settings()
    assert ky["wind_speed_mph"] == 140
    assert ky["wind_exposure"] == "D"
    w._canvas.new_project()
    qapp.processEvents()
    assert w._est_wind_speed_value() == 115
    assert w._est_wind_exposure_value() == "B"
    ky = w._build_ky_settings()
    assert ky["wind_speed_mph"] == 115
    assert ky["wind_exposure"] == "B"
    w.close()
    qapp.processEvents()
    tmp.unlink(missing_ok=True)
    print("test_cq_r10_wind_settings_round_trip_in_file: PASS")


def test_cq_r10_old_file_without_wind_keys_loads_defaults():
    qapp, w = _window()
    w._est_set_wind_speed(150)
    w._est_set_wind_exposure("C")
    tmp = Path(tempfile.mkdtemp()) / "cqr10-wind-old.acad"
    w._canvas.project_path = str(tmp)
    assert w._canvas.save_project()
    data = json.loads(tmp.read_text(encoding="utf-8"))
    est = data.get("estimator") or {}
    est.pop("wind_speed_mph", None)
    est.pop("wind_exposure", None)
    data["estimator"] = est
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    assert w._canvas.open_project(str(tmp))
    qapp.processEvents()
    assert w._est_wind_speed_value() == 115
    assert w._est_wind_exposure_value() == "B"
    ky = w._build_ky_settings()
    assert ky["wind_speed_mph"] == 115
    assert ky["wind_exposure"] == "B"
    w.close()
    qapp.processEvents()
    tmp.unlink(missing_ok=True)
    print("test_cq_r10_old_file_without_wind_keys_loads_defaults: PASS")


if __name__ == "__main__":
    test_cq_r10_wind_controls_default_and_feed_ky()
    test_cq_r10_wind_settings_round_trip_in_file()
    test_cq_r10_old_file_without_wind_keys_loads_defaults()
