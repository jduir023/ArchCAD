# -*- coding: utf-8 -*-
"""cq-r11: wind tooltip, clamp/safe exposure load, lumber species setting."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from tests._offscreen import app
from mainwindow import (
    WIND_TIP, parse_lumber_species, parse_wind_exposure, parse_wind_speed,
)


def _window():
    qapp = app()
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    return qapp, w


def _save_est(w, tmp: Path, **est_over):
    w._canvas.project_path = str(tmp)
    assert w._canvas.save_project()
    data = json.loads(tmp.read_text(encoding="utf-8"))
    est = dict(data.get("estimator") or {})
    est.update(est_over)
    data["estimator"] = est
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def test_cq_r11_parse_wind_exposure_does_not_treat_coastal_as_c():
    val, warn = parse_wind_exposure("Coastal")
    assert val == "B", val
    assert warn and "Coastal" in warn and "using B" in warn
    assert parse_wind_exposure("C") == ("C", None)
    assert parse_wind_exposure("c") == ("C", None)
    assert parse_wind_exposure("B") == ("B", None)
    assert parse_wind_exposure("D") == ("D", None)
    assert parse_wind_exposure(None) == ("B", None)
    assert parse_wind_exposure("") == ("B", None)
    mapped, mwarn = parse_wind_exposure("Exp C")
    assert mapped == "C" and mwarn and "mapped to C" in mwarn
    mapped, mwarn = parse_wind_exposure("Exposure D")
    assert mapped == "D" and mwarn and "mapped to D" in mwarn
    val, warn = parse_wind_exposure("B/C")
    assert val == "B" and warn and "Unknown" in warn
    print("test_cq_r11_parse_wind_exposure_does_not_treat_coastal_as_c: PASS")


def test_cq_r11_parse_wind_speed_clamps_not_reverts():
    assert parse_wind_speed(None) == (115, None)
    assert parse_wind_speed("") == (115, None)
    assert parse_wind_speed(115) == (115, None)
    n, warn = parse_wind_speed(70)
    assert n == 85 and warn and "70" in warn and "85" in warn
    n, warn = parse_wind_speed(250)
    assert n == 200 and warn and "250" in warn and "200" in warn
    n, warn = parse_wind_speed("not-a-number")
    assert n == 115 and warn
    print("test_cq_r11_parse_wind_speed_clamps_not_reverts: PASS")


def test_cq_r11_tooltip_cites_r301_2_2():
    qapp, w = _window()
    assert w._est_wind_speed.toolTip() == WIND_TIP
    assert w._est_wind_exposure.toolTip() == WIND_TIP
    assert "2024 IRC Figure R301.2(2)" in WIND_TIP and "R301.2.1" in WIND_TIP  # B3 9:26: 2024 only (was 2021 Fig. R301.2(2))
    assert "R301.2(5)A" not in WIND_TIP
    assert "2021 IRC" not in WIND_TIP  # B3 9:26
    w.close()
    qapp.processEvents()
    print("test_cq_r11_tooltip_cites_r301_2_2: PASS")


def test_cq_r11_load_coastal_falls_back_to_b_with_warning():
    qapp, w = _window()
    tmp = Path(tempfile.mkdtemp()) / "cqr11-coastal.acad"
    _save_est(w, tmp, wind_exposure="Coastal", wind_speed_mph=115)
    assert w._canvas.open_project(str(tmp))
    qapp.processEvents()
    assert w._est_wind_exposure_value() == "B"
    assert w._est_wind_speed_value() == 115
    msgs = w._est_load_warnings
    assert len(msgs) == 1 and "Coastal" in msgs[0] and "using B" in msgs[0]
    assert "Coastal" in (w._status.currentMessage() or "")
    report = w._run_code_check(show_summary=False)
    notes = [i for i in report.issues
             if i.severity == "WARN" and "Coastal" in ((i.check or "") + (i.provided or ""))]
    assert notes, [(i.element, i.check, i.provided) for i in report.issues if i.severity == "WARN"]
    w.close()
    qapp.processEvents()
    tmp.unlink(missing_ok=True)
    print("test_cq_r11_load_coastal_falls_back_to_b_with_warning: PASS")


def test_cq_r11_load_out_of_range_speed_clamps_with_warning():
    qapp, w = _window()
    tmp = Path(tempfile.mkdtemp()) / "cqr11-speed.acad"
    _save_est(w, tmp, wind_speed_mph=70)
    assert w._canvas.open_project(str(tmp))
    qapp.processEvents()
    assert w._est_wind_speed_value() == 85
    assert any("70" in m and "85" in m for m in w._est_load_warnings)
    assert "70" in (w._status.currentMessage() or "")
    report = w._run_code_check(show_summary=False)
    assert any("70" in ((i.check or "") + (i.provided or "")) for i in report.issues)

    _save_est(w, tmp, wind_speed_mph=250, wind_exposure="B")
    assert w._canvas.open_project(str(tmp))
    qapp.processEvents()
    assert w._est_wind_speed_value() == 200
    assert any("250" in m and "200" in m for m in w._est_load_warnings)
    w.close()
    qapp.processEvents()
    tmp.unlink(missing_ok=True)
    print("test_cq_r11_load_out_of_range_speed_clamps_with_warning: PASS")


def test_cq_r11_lumber_species_default_round_trip_and_ky():
    qapp, w = _window()
    assert w._est_lumber_species.currentData() == "SP"
    assert w._est_lumber_species_value() == "SP"
    ky = w._build_ky_settings()
    assert ky["lumber_species"] == "SP"
    w._est_set_lumber_species("DF-L")
    ky = w._build_ky_settings()
    assert ky["lumber_species"] == "DF-L"
    tmp = Path(tempfile.mkdtemp()) / "cqr11-lumber.acad"
    w._canvas.project_path = str(tmp)
    assert w._canvas.save_project()
    data = json.loads(tmp.read_text(encoding="utf-8"))
    assert data["estimator"]["lumber_species"] == "DF-L"
    w._est_set_lumber_species("HF")
    assert w._canvas.open_project(str(tmp))
    qapp.processEvents()
    assert w._est_lumber_species_value() == "DF-L"
    assert w._build_ky_settings()["lumber_species"] == "DF-L"
    w._canvas.new_project()
    qapp.processEvents()
    assert w._est_lumber_species_value() == "SP"

    # Old files without the key default to SP, no warning.
    _save_est(w, tmp, lumber_species="SPF")
    data = json.loads(tmp.read_text(encoding="utf-8"))
    data["estimator"].pop("lumber_species", None)
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    w._est_set_lumber_species("HF")
    assert w._canvas.open_project(str(tmp))
    qapp.processEvents()
    assert w._est_lumber_species_value() == "SP"
    assert not any("lumber" in m.lower() for m in w._est_load_warnings)
    w.close()
    qapp.processEvents()
    tmp.unlink(missing_ok=True)
    print("test_cq_r11_lumber_species_default_round_trip_and_ky: PASS")


def test_cq_r11_parse_lumber_species_labels():
    assert parse_lumber_species(None) == ("SP", None)
    assert parse_lumber_species("SP") == ("SP", None)
    assert parse_lumber_species("DF-L #2") == ("DF-L", None)
    assert parse_lumber_species("HF #2") == ("HF", None)
    assert parse_lumber_species("SPF") == ("SPF", None)
    val, warn = parse_lumber_species("Oak")
    assert val == "SP" and warn and "Oak" in warn
    print("test_cq_r11_parse_lumber_species_labels: PASS")


if __name__ == "__main__":
    test_cq_r11_parse_wind_exposure_does_not_treat_coastal_as_c()
    test_cq_r11_parse_wind_speed_clamps_not_reverts()
    test_cq_r11_tooltip_cites_r301_2_2()
    test_cq_r11_load_coastal_falls_back_to_b_with_warning()
    test_cq_r11_load_out_of_range_speed_clamps_with_warning()
    test_cq_r11_lumber_species_default_round_trip_and_ky()
    test_cq_r11_parse_lumber_species_labels()
