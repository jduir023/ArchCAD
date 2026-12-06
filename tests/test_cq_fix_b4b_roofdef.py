# -*- coding: utf-8 -*-
"""cq-fix-b4b B4-13: roof framing is on for NEW projects only. An old file
without the saved field opens with the old default (off, no Roof Framing
section); a saved value always wins and round-trips."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


def _window():
    from tests.test_cq_rend_general import window
    return window()


_FIX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    'test_data', 'wren-test-house-20261127.acad')


@pytest.fixture(autouse=True)
def _no_modal(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    for n in ('information', 'warning', 'critical'):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, 'question',
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard))


def _house_file(path, est=None):
    """The Wren house fixture (an old file: no include_roof, no foundation_label)."""
    with open(_FIX, encoding='utf-8') as fh:
        data = json.load(fh)
    blk = data.get('estimator') if isinstance(data.get('estimator'), dict) else {}
    blk.pop('include_roof', None)
    blk.pop('foundation_label', None)
    if est:
        blk.update(est)
    if blk:
        data['estimator'] = blk
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(data, fh)
    return path


def _roof_lines(w):
    w._act_calculate_materials()
    return [l for l in w._estimator_report.lines if l.category == 'Roof Framing']


def test_new_project_lists_roof_framing():
    w = _window()
    w._canvas.new_project()
    assert w._est_chk_roof.isChecked()


def test_old_house_file_without_roof_field_gets_house_roof_framing(tmp_path):
    # Owner ruling 2026-12-06 12:53 CT (option a, cq-fix-integ): roof framing
    # on houses also applies when old drawings open.
    w = _window()
    w._est_on_type_changed('Deck')                # roof off in the session first
    assert not w._est_chk_roof.isChecked()
    assert w._canvas.open_project(_house_file(str(tmp_path / 'old.acad')))
    assert w._est_chk_roof.isChecked()
    assert _roof_lines(w)


def test_saved_roof_value_wins_and_old_file_stays_field_free(tmp_path):
    w = _window()
    on = _house_file(str(tmp_path / 'on.acad'), {'include_roof': True})
    assert w._canvas.open_project(on)
    assert w._est_chk_roof.isChecked() and _roof_lines(w)
    off = _house_file(str(tmp_path / 'off.acad'), {'include_roof': False})
    w._canvas.new_project()
    assert w._canvas.open_project(off)
    assert not w._est_chk_roof.isChecked()
    # Fill hook (option a): the field is written only when the box differs
    # from the type default (House: on), so an old file stays field-free...
    assert w._canvas.open_project(_house_file(str(tmp_path / 'old2.acad')))
    assert w._est_chk_roof.isChecked()
    assert 'include_roof' not in w._est_fill_block({})
    # ...and so does a new house; unticking it writes False.
    w._canvas.new_project()
    assert 'include_roof' not in w._est_fill_block({})
    w._est_chk_roof.setChecked(False)
    assert w._est_fill_block({}).get('include_roof') is False


def test_user_type_change_sets_the_house_and_deck_defaults():
    w = _window()
    w._canvas.new_project()
    w._est_on_type_changed('Deck')
    assert not w._est_chk_roof.isChecked()
    w._est_on_type_changed('House - Single Story')
    assert w._est_chk_roof.isChecked()


def test_new_house_is_a_block_crawl_old_file_keeps_posts(tmp_path):
    w = _window()
    w._canvas.new_project()
    assert w._est_foundation.currentText() == 'Footer & CMU Block'
    assert w._est_crawl_ht.value() == 30.0
    assert w._build_est_settings().foundation_type == 'footer_block'
    assert w._est_fill_block({}).get('foundation_label') == 'Footer & CMU Block'
    assert w._canvas.open_project(_house_file(str(tmp_path / 'old.acad')))
    assert w._est_foundation.currentText() == 'Posts (4x4)'
    assert 'foundation_label' not in w._est_fill_block({})
    saved = _house_file(str(tmp_path / 'blk.acad'), {'foundation_label': 'Footer & CMU Block'})
    assert w._canvas.open_project(saved)
    assert w._est_foundation.currentText() == 'Footer & CMU Block'
