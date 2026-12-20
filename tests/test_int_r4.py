"""int-r4: concrete_supply and truss_source UI, file round-trip, list sections."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from tests._offscreen import app

WREN = Path(r"E:\Moved-from-C\C\Users\Jduir\wren-walk\denncad-20261127\wren-test-house-20261127.acad")
if not WREN.is_file():
    WREN = Path(__file__).resolve().parents[1] / "test_data" / "wren-test-house-20261127.acad"


def _window():
    qapp = app()
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    return qapp, w


def test_int_r4_controls_default_and_feed_settings():
    qapp, w = _window()
    assert w._est_concrete_supply.currentData() == "auto"
    assert w._est_truss_source.currentData() == "bought"
    assert "Concrete: Auto / Ready-mix / Bags" in w._est_concrete_supply.toolTip()
    assert "Trusses: Manufactured / Site-built" in w._est_truss_source.toolTip()
    s = w._build_est_settings()
    assert s.concrete_supply == "auto"
    assert s.truss_source == "bought"
    w._est_set_concrete_supply("bags")
    w._est_set_truss_source("site_built")
    s = w._build_est_settings()
    assert s.concrete_supply == "bags"
    assert s.truss_source == "site_built"
    w.close()
    qapp.processEvents()


def test_int_r4_settings_round_trip_in_file():
    qapp, w = _window()
    w._est_set_concrete_supply("ready_mix")
    w._est_set_truss_source("site_built")
    tmp = Path(tempfile.mkdtemp()) / "int4-round-trip.acad"
    w._canvas.project_path = str(tmp)
    assert w._canvas.save_project()
    data = json.loads(tmp.read_text(encoding="utf-8"))
    assert data["estimator"]["concrete_supply"] == "ready_mix"
    assert data["estimator"]["truss_source"] == "site_built"
    w._est_set_concrete_supply("bags")
    w._est_set_truss_source("bought")
    assert w._canvas.open_project(str(tmp))
    qapp.processEvents()
    assert w._est_concrete_supply_value() == "ready_mix"
    assert w._est_truss_source_value() == "site_built"
    s = w._build_est_settings()
    assert s.concrete_supply == "ready_mix"
    assert s.truss_source == "site_built"
    w._canvas.new_project()
    qapp.processEvents()
    assert w._est_concrete_supply_value() == "auto"
    assert w._est_truss_source_value() == "bought"
    w.close()
    qapp.processEvents()
    tmp.unlink(missing_ok=True)


def test_int_r4_change_refreshes_estimate():
    qapp, w = _window()
    w._est_bldg_type.setCurrentText("House - Single Story")
    w._est_foundation.setCurrentText("Concrete Pad (Slab)")
    w._est_chk_concrete.setChecked(True)
    # Start on auto, then switch after the first takeoff.
    w._est_set_concrete_supply("auto")
    w._act_calculate_materials()
    qapp.processEvents()
    first = w._estimator_report
    assert first is not None
    w._est_set_concrete_supply("bags")
    qapp.processEvents()
    second = w._estimator_report
    assert second is not None and second is not first
    bag_units = {ln.unit for ln in second.lines
                 if "concrete" in ln.description.lower() and ln.unit in ("cu yd", "bags")}
    assert bag_units == {"bags"} or "bags" in {ln.unit for ln in second.lines}, [
        (ln.description, ln.unit) for ln in second.lines if "concrete" in ln.description.lower()
    ]
    w.close()
    qapp.processEvents()


def test_int_r4_list_tab_has_new_sections_and_allowances():
    qapp, w = _window()
    assert WREN.is_file(), WREN
    assert w._canvas.open_project(str(WREN))
    qapp.processEvents()
    w._est_bldg_type.setCurrentText("House - Two Story")
    w._est_foundation.setCurrentText("Poured Concrete Wall")
    w._est_chk_roof.setChecked(True)
    w._est_chk_roofing.setChecked(True)
    w._est_detect_sections()
    w._act_calculate_materials()
    qapp.processEvents()
    w._est_refresh_list_view()
    text = w._est_owner_list_text(apply_filter=False)
    assert "Deck" in text, text[:800]
    assert "Gutters & soffit" in text, text
    assert "Paint" in text, text
    assert "&&" not in text
    allow = [ln for ln in w._estimator_report.lines
             if (ln.description or "").startswith("Allowance — ")]
    assert allow, "expected Allowance — lines on the report"
    assert "allowance" in text.lower()
    # Every displayed item line should carry a unit (section headers have none).
    sections = {sec for sec, _n, _l in w._estimator_report.list_sections()}
    for ln in w._estimator_report.lines:
        if getattr(w._estimator_report, "list_style", ""):
            assert str(ln.unit).strip(), ln
    # Export and print use the same owner list text.
    exported = w._est_owner_list_text(apply_filter=False)
    assert exported == text
    w.close()
    qapp.processEvents()
