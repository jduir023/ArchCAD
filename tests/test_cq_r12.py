# -*- coding: utf-8 -*-
"""cq-r12: deck_height_in, hyphen Code Check labels, clear load warnings, pb validation."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from tests._offscreen import app
from items import RoomItem, is_deck_or_porch_label
from mainwindow import (
    parse_pb_bags_per_hole,
    parse_pb_band_size,
    parse_pb_hole_dia,
)


def _window():
    qapp = app()
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    return qapp, w


def _close(qapp, w):
    w.close()
    qapp.processEvents()


def _save_est(w, tmp: Path, **est_over):
    w._canvas.project_path = str(tmp)
    assert w._canvas.save_project()
    data = json.loads(tmp.read_text(encoding="utf-8"))
    est = dict(data.get("estimator") or {})
    est.update(est_over)
    data["estimator"] = est
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def test_cq_r12_is_deck_or_porch_label():
    assert is_deck_or_porch_label("Front Porch")
    assert is_deck_or_porch_label("Rear Deck")
    assert is_deck_or_porch_label("balcony")
    assert not is_deck_or_porch_label("Kitchen")
    assert not is_deck_or_porch_label("")
    assert not is_deck_or_porch_label(None)
    print("test_cq_r12_is_deck_or_porch_label: PASS")


def test_cq_r12_deck_height_round_trip_and_code_dicts():
    room = RoomItem(180, 120)
    room.label = "Front Porch"
    assert room.deck_height_in is None
    d = room.to_dict()
    assert "deck_height_in" not in d

    old = RoomItem.from_dict(d)
    assert old.deck_height_in is None

    room.deck_height_in = 55.5
    d = room.to_dict()
    assert d["deck_height_in"] == 55.5
    loaded = RoomItem.from_dict(d)
    assert loaded.deck_height_in == 55.5
    assert "Deck height" in loaded.info_str()

    qapp, w = _window()
    porch = RoomItem(180, 120)
    porch.label = "Front Porch"
    porch.deck_height_in = 54.0
    kitchen = RoomItem(120, 120)
    kitchen.label = "Kitchen"
    w._canvas.scene().addItem(porch)
    w._canvas.scene().addItem(kitchen)
    qapp.processEvents()

    dicts = w._collect_item_dicts()
    rooms = [d for d in dicts if d.get("type") == "room"]
    by_label = {d.get("label"): d for d in rooms}
    assert by_label["Front Porch"]["deck_height_in"] == 54.0
    assert "deck_height_in" not in by_label["Kitchen"]

    porch.setSelected(True)
    kitchen.setSelected(False)
    qapp.processEvents()
    w._on_selection_changed([porch])
    assert not w._prop_deck_height.isHidden()
    w._prop_deck_height.setText('4\' 6"')
    w._prop_commit_deck_height()
    assert abs(porch.deck_height_in - 54.0) < 0.01

    w._prop_deck_height.clear()
    w._prop_commit_deck_height()
    assert porch.deck_height_in is None
    assert "deck_height_in" not in porch.to_dict()

    kitchen.setSelected(True)
    porch.setSelected(False)
    qapp.processEvents()
    w._on_selection_changed([kitchen])
    assert w._prop_deck_height.isHidden()

    # File round-trip
    porch.deck_height_in = 60.0
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "deck.acad"
        w._canvas.project_path = str(path)
        assert w._canvas.save_project()
        data = json.loads(path.read_text(encoding="utf-8"))
        found = None
        for item in data.get("items") or data.get("scene") or []:
            if isinstance(item, dict) and item.get("label") == "Front Porch":
                found = item
                break
        # items may be nested; search all dicts
        if found is None:
            blob = path.read_text(encoding="utf-8")
            assert "deck_height_in" in blob
        else:
            assert found.get("deck_height_in") == 60.0

        w._canvas.new_project()
        qapp.processEvents()
        assert w._canvas.open_project(str(path))
        qapp.processEvents()
        restored = [i for i in w._canvas.scene().items()
                    if isinstance(i, RoomItem) and i.label == "Front Porch"]
        assert restored and restored[0].deck_height_in == 60.0
        dicts = w._collect_item_dicts()
        porch_d = [d for d in dicts if d.get("label") == "Front Porch"][0]
        assert porch_d["deck_height_in"] == 60.0
    _close(qapp, w)
    print("test_cq_r12_deck_height_round_trip_and_code_dicts: PASS")


def test_cq_r12_code_check_labels_use_plain_hyphens():
    qapp, w = _window()
    w._canvas.scene().addItem(RoomItem(240, 240))
    w._est_ky_snow.setCurrentText("30 psf")
    w._run_code_check(show_summary=False)
    qapp.processEvents()
    tbl = w._code_table
    assert tbl.rowCount() > 0
    seen = []
    for r in range(tbl.rowCount()):
        item = tbl.item(r, 0)
        if item is None:
            continue
        text = item.text()
        seen.append(text)
        assert "\u2014" not in text, text
        assert "\u2013" not in text, text
    assert any(" - " in t for t in seen), seen
    _close(qapp, w)
    print("test_cq_r12_code_check_labels_use_plain_hyphens: PASS")


def test_cq_r12_load_warnings_clear_on_open_and_new():
    qapp, w = _window()
    with tempfile.TemporaryDirectory() as td:
        dirty = Path(td) / "dirty.acad"
        clean = Path(td) / "clean.acad"
        _save_est(w, dirty, wind_speed_mph=70, wind_exposure="Coastal")
        w._est_read_settings_from_file(str(dirty))
        qapp.processEvents()
        assert w._est_load_warnings
        assert "70" in (w._status.currentMessage() or "")
        assert "Coastal" in (w._status.currentMessage() or "")

        _save_est(w, clean)  # valid current widget values, then ensure clean keys
        data = json.loads(clean.read_text(encoding="utf-8"))
        data["estimator"] = {
            "wind_speed_mph": 115,
            "wind_exposure": "B",
            "lumber_species": "SP",
        }
        clean.write_text(json.dumps(data, indent=2), encoding="utf-8")
        assert w._canvas.open_project(str(clean))
        qapp.processEvents()
        assert w._est_load_warnings == []
        assert (w._status.currentMessage() or "") == ""

        # Re-load the dirty file so New has something to clear.
        w._est_read_settings_from_file(str(dirty))
        qapp.processEvents()
        assert w._est_load_warnings
        assert w._status.currentMessage()
        w._canvas.new_project()
        qapp.processEvents()
        assert w._est_load_warnings == []
        assert (w._status.currentMessage() or "") == ""
    _close(qapp, w)
    print("test_cq_r12_load_warnings_clear_on_open_and_new: PASS")


def test_cq_r12_pb_settings_validate_and_warn():
    val, warn = parse_pb_band_size(None)
    assert val == "" and warn is None
    val, warn = parse_pb_band_size("")
    assert val == "" and warn is None
    val, warn = parse_pb_band_size("2x10")
    assert val == "2x10" and warn is None
    val, warn = parse_pb_band_size("2X8")
    assert val == "2x8" and warn is None
    val, warn = parse_pb_band_size("9x99")
    assert val == "" and warn and "9x99" in warn

    n, warn = parse_pb_hole_dia(None)
    assert n == 0.0 and warn is None
    n, warn = parse_pb_hole_dia(18)
    assert n == 18.0 and warn is None
    n, warn = parse_pb_hole_dia(99)
    assert n == 0.0 and warn and "99" in warn
    n, warn = parse_pb_hole_dia("nope")
    assert n == 0.0 and warn

    n, warn = parse_pb_bags_per_hole(3)
    assert n == 3.0 and warn is None
    n, warn = parse_pb_bags_per_hole(99)
    assert n == 0.0 and warn and "99" in warn
    n, warn = parse_pb_bags_per_hole(-1)
    assert n == 0.0 and warn

    qapp, w = _window()
    with tempfile.TemporaryDirectory() as td:
        bad = Path(td) / "bad-pb.acad"
        good = Path(td) / "good-pb.acad"
        _save_est(w, bad, pb_band_size="9x99", pb_hole_dia_in=99, pb_bags_per_hole=50)
        w._est_read_settings_from_file(str(bad))
        qapp.processEvents()
        assert w._est_pb_band_size_value() == ""
        assert w._est_pb_hole_dia_value() == 0.0
        assert w._est_pb_bags_value() == 0.0
        assert w._est_pb_band_size.findData("9x99") < 0
        msgs = " ".join(w._est_load_warnings)
        assert "9x99" in msgs
        assert "hole diameter" in msgs.lower()
        assert "bags per hole" in msgs.lower()
        assert w._status.currentMessage()

        _save_est(w, good, pb_band_size="2x10", pb_hole_dia_in=18, pb_bags_per_hole=3)
        w._est_read_settings_from_file(str(good))
        qapp.processEvents()
        assert w._est_pb_band_size_value() == "2x10"
        assert w._est_pb_hole_dia_value() == 18.0
        assert w._est_pb_bags_value() == 3.0
        assert w._est_load_warnings == []
        assert (w._status.currentMessage() or "") == ""
    _close(qapp, w)
    print("test_cq_r12_pb_settings_validate_and_warn: PASS")
