"""cq-int1: owner rule for the eave overhang.

New roofs default to 1.5 ft (18 in), set explicitly so the new file saves
it. Old files with no saved rafter_overhang_ft keep the legacy 24 in eave
(3D and takeoff), open byte-identical, and gain no overhang field on save.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from tests._offscreen import app

ROOT = Path(__file__).resolve().parent.parent
LEGACY = ROOT / 'Garage_30x40.acad'


def _window():
    qapp = app()
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    return qapp, w


def _close(qapp, w):
    w.close()
    qapp.processEvents()


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_legacy_file_without_overhang_loads_24_in_and_new_roof_gets_18_in():
    raw = json.loads(LEGACY.read_text(encoding='utf-8'))
    assert 'rafter_overhang_ft' not in (raw.get('estimator') or {})
    fixture_sha = _sha(LEGACY)
    qapp, w = _window()
    try:
        with tempfile.TemporaryDirectory() as td:
            old = Path(td) / 'legacy.acad'
            shutil.copyfile(LEGACY, old)
            before = _sha(old)
            assert w._canvas.open_project(str(old))
            qapp.processEvents()
            # Legacy eave: 24 in on the Roof page, in 3D and in the takeoff.
            assert w._est_rafter_overhang.value() == 24
            assert w._build_est_settings().rafter_overhang_ft == 2.0
            # Opening does not touch the file.
            assert _sha(old) == before
            # Saving an old file adds no overhang field.
            assert w._canvas.save_project()
            est = json.loads(old.read_text(encoding='utf-8')).get('estimator') or {}
            assert 'rafter_overhang_ft' not in est
            w._canvas.project_path = str(old)
            assert w._canvas.open_project(str(old))
            assert w._est_rafter_overhang.value() == 24

            # A newly created roof gets 18 in, saved with the new file.
            w._canvas.new_project()
            qapp.processEvents()
            assert w._est_rafter_overhang.value() == 18
            assert w._build_est_settings().rafter_overhang_ft == 1.5
            new = Path(td) / 'new.acad'
            w._canvas.project_path = str(new)
            assert w._canvas.save_project()
            est = json.loads(new.read_text(encoding='utf-8'))['estimator']
            assert est['rafter_overhang_ft'] == 1.5
            assert w._canvas.open_project(str(new))
            assert w._est_rafter_overhang.value() == 18
    finally:
        _close(qapp, w)
    assert _sha(LEGACY) == fixture_sha