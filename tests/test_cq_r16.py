# -*- coding: utf-8 -*-
"""cq-r16: Prefer 2-ply beams (more posts) project setting."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from estimator import EstimatorSettings
from mainwindow import _as_pref_2ply
from tests._offscreen import app
from tests.test_cq_r14 import _close, _save_est, _window


def _field_present() -> bool:
    return "prefer_2ply_beams" in (
        getattr(EstimatorSettings, "__dataclass_fields__", {}) or {}
    )


def test_cq_r16_as_pref_2ply_parses_file_values():
    assert _as_pref_2ply(None) is False
    assert _as_pref_2ply("") is False
    assert _as_pref_2ply("  ") is False
    assert _as_pref_2ply(False) is False
    assert _as_pref_2ply(True) is True
    assert _as_pref_2ply("true") is True
    assert _as_pref_2ply("YES") is True
    assert _as_pref_2ply("on") is True
    assert _as_pref_2ply(1) is True
    assert _as_pref_2ply("0") is False
    assert _as_pref_2ply("off") is False
    assert _as_pref_2ply("nope") is False
    print("test_cq_r16_as_pref_2ply_parses_file_values: PASS")


def test_cq_r16_prefer_2ply_default_round_trip_and_passthrough():
    qapp, w = _window()
    try:
        assert w._est_prefer_2ply_beams.isChecked() is False
        assert w._est_prefer_2ply_beams_value() is False
        assert w._est_prefer_2ply_beams.text() == "Prefer 2-ply beams (more posts)"
        assert "2-ply" in (w._est_prefer_2ply_beams.toolTip() or "")

        extra = w._est_optional_settings_kwargs()
        if _field_present():
            assert extra.get("prefer_2ply_beams") is False
        else:
            assert "prefer_2ply_beams" not in extra

        settings = w._build_est_settings()
        if _field_present():
            assert getattr(settings, "prefer_2ply_beams") is False
        else:
            assert not hasattr(settings, "prefer_2ply_beams")

        w._est_set_prefer_2ply_beams(True)
        qapp.processEvents()
        assert w._est_prefer_2ply_beams_value() is True
        settings = w._build_est_settings()
        if _field_present():
            assert getattr(settings, "prefer_2ply_beams") is True
        else:
            assert not hasattr(settings, "prefer_2ply_beams")

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "pref.acad"
            _save_est(w, path)
            data = json.loads(path.read_text(encoding="utf-8"))
            assert data["estimator"]["prefer_2ply_beams"] is True

            w._est_set_prefer_2ply_beams(False)
            w._est_read_settings_from_file(str(path))
            qapp.processEvents()
            assert w._est_prefer_2ply_beams_value() is True

            # Old files without the key load as off, no warning.
            missing = Path(td) / "old.acad"
            _save_est(w, missing)
            data = json.loads(missing.read_text(encoding="utf-8"))
            data["estimator"].pop("prefer_2ply_beams", None)
            missing.write_text(json.dumps(data, indent=2), encoding="utf-8")
            w._est_set_prefer_2ply_beams(True)
            w._est_read_settings_from_file(str(missing))
            qapp.processEvents()
            assert w._est_prefer_2ply_beams_value() is False
            assert w._est_load_warnings == []

            # New project restores the default.
            w._est_set_prefer_2ply_beams(True)
            w._canvas.new_project()
            qapp.processEvents()
            assert w._est_prefer_2ply_beams_value() is False
    finally:
        _close(qapp, w)
    print("test_cq_r16_prefer_2ply_default_round_trip_and_passthrough: PASS")


if __name__ == "__main__":
    test_cq_r16_as_pref_2ply_parses_file_values()
    test_cq_r16_prefer_2ply_default_round_trip_and_passthrough()
