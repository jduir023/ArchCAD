"""B3 GC 12:00: pole barn 'Attached or heated' (2024 IRC R905.1.2).

A new building property, off by default and written to the file only when
on, so old files resave to the same bytes."""
from __future__ import annotations

import json
import os
import shutil

from tests.test_cq_wainscot import _make_window

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _pole_label():
    import mainwindow as mw
    return next(k for k, v in mw._PROJECT_TYPE_KEY.items() if v == 'pole_barn')


def test_pb_attached_heated_saved_only_when_on_and_read_back(tmp_path):
    w = _make_window()
    w._est_bldg_type.setCurrentText(_pole_label())
    cb = w._est_pb_attached_heated
    assert not cb.isChecked() and 'R905.1.2' in cb.toolTip()
    p = tmp_path / 'pb.acad'
    shutil.copy(os.path.join(ROOT, 'test_data', 'finishes-3d.acad'), p)
    w._est_write_settings_to_file(str(p))
    off = p.read_bytes()
    assert 'pb_attached_or_heated' not in json.loads(off.decode('utf-8'))['estimator']
    assert w._build_est_settings().pb_attached_or_heated is False

    cb.setChecked(True)
    w._est_write_settings_to_file(str(p))
    assert json.load(open(p, encoding='utf-8'))['estimator']['pb_attached_or_heated'] is True
    assert w._build_est_settings().pb_attached_or_heated is True

    w2 = _make_window()
    w2._est_read_settings_from_file(str(p))
    assert w2._est_pb_attached_heated.isChecked()
    w2._est_pb_attached_heated.setChecked(False)
    w2._est_write_settings_to_file(str(p))
    assert 'pb_attached_or_heated' not in json.load(open(p, encoding='utf-8'))['estimator']
    # Reading a file without the key turns it off again.
    w._est_read_settings_from_file(str(p))
    assert not w._est_pb_attached_heated.isChecked()


def test_house_file_never_gets_the_key(tmp_path):
    w = _make_window()
    w._est_pb_attached_heated.setChecked(True)      # left on from a barn
    p = tmp_path / 'h.acad'
    shutil.copy(os.path.join(ROOT, 'test_data', 'wren-test-house-20261127.acad'), p)
    w._est_read_settings_from_file(str(p))
    assert not w._est_pb_attached_heated.isChecked()
    w._est_write_settings_to_file(str(p))
    assert 'pb_attached_or_heated' not in json.load(open(p, encoding='utf-8'))['estimator']
