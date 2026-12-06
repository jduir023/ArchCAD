# -*- coding: utf-8 -*-
"""cq-r11: QB r7 UI hooks — warnings, bearing, pb settings, hyphens, span species."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from tests._offscreen import app
from items import WallItem
from mainwindow import _plain_hyphens, lumber_species_grade
from app_defaults import span_table_note


def _window():
    qapp = app()
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    return qapp, w


def _close(qapp, w):
    w.close()
    qapp.processEvents()


def test_cq_r11_span_table_note_uses_selected_lumber_species():
    ky = dict(
        ground_snow_psf=30, floor_live_psf=40,
        deck_live_psf=40, dead_load_psf=10, lumber_species='SPF',
    )
    note = span_table_note(ky)
    assert 'SPF #2' in note, note
    assert 'SP#2' not in note
    assert lumber_species_grade('SPF') == 'SPF #2'
    assert lumber_species_grade('DF-L') == 'DF-L #2'

    qapp, w = _window()
    from items import RoomItem
    w._canvas.scene().addItem(RoomItem(240, 240))
    w._est_set_lumber_species('SPF')
    w._est_ky_snow.setCurrentText('30 psf')
    report = w._run_code_check(show_summary=False)
    notes = [i for i in report.issues if i.element == 'Span tables']
    assert notes and notes[0].severity == 'WARN'
    assert notes[0].required == (
        '2024 IRC R802.4.1(1), 20 psf roof live load, SPF #2'  # B3 9:26
    ), notes[0].required
    assert 'SPF #2' in notes[0].check
    assert 'SP#2' not in notes[0].check
    _close(qapp, w)
    print('test_cq_r11_span_table_note_uses_selected_lumber_species: PASS')


def test_cq_r11_wall_bearing_round_trip_and_old_file_default():
    wall = WallItem(0, 0, 144, 0, 'exterior_6')
    d = wall.to_dict()
    assert 'bearing' not in d
    assert 'load_bearing' not in d
    assert wall.bearing is None

    wall.bearing = True
    d = wall.to_dict()
    assert d['bearing'] is True

    loaded = WallItem.from_dict(d)
    assert loaded.bearing is True

    non = WallItem.from_dict({**d, 'bearing': False})
    assert non.bearing is False

    base = WallItem(0, 0, 144, 0, 'exterior_6').to_dict()
    assert 'bearing' not in base
    old = WallItem.from_dict(base)
    assert old.bearing is None
    assert 'bearing' not in old.to_dict()

    via_alias = WallItem.from_dict({**base, 'load_bearing': True})
    assert via_alias.bearing is True

    qapp, w = _window()
    item = WallItem(0, 0, 144, 0, 'exterior_6')
    w._canvas.scene().addItem(item)
    item.setSelected(True)
    qapp.processEvents()
    w._on_selection_changed([item])
    assert not w._prop_bearing_frame.isHidden()
    assert w._prop_bearing.checkState() == Qt.CheckState.PartiallyChecked
    w._prop_bearing.setCheckState(Qt.CheckState.Checked)
    qapp.processEvents()
    assert item.bearing is True
    w._prop_bearing.setCheckState(Qt.CheckState.Unchecked)
    qapp.processEvents()
    assert item.bearing is False
    _close(qapp, w)
    print('test_cq_r11_wall_bearing_round_trip_and_old_file_default: PASS')


def test_cq_r11_pb_band_hole_bags_defaults_and_round_trip():
    qapp, w = _window()
    assert w._est_pb_band_size_value() == ''
    assert w._est_pb_hole_dia_value() == 0.0
    assert w._est_pb_bags_value() == 0.0
    settings = w._build_est_settings()
    extra = w._est_optional_settings_kwargs()
    if hasattr(settings, 'pb_band_size'):
        assert settings.pb_band_size == ''
        assert settings.pb_hole_dia_in == 0.0
        assert settings.pb_bags_per_hole == 0.0
        assert extra['pb_band_size'] == ''
    else:
        assert extra == {}

    w._est_set_pb_band_size('2x10')
    w._est_set_pb_hole_dia(18)
    w._est_set_pb_bags(3)
    assert w._est_pb_band_size_value() == '2x10'
    assert w._est_pb_hole_dia_value() == 18.0
    assert w._est_pb_bags_value() == 3.0
    settings = w._build_est_settings()
    if hasattr(settings, 'pb_band_size'):
        assert settings.pb_band_size == '2x10'
        assert settings.pb_hole_dia_in == 18.0
        assert settings.pb_bags_per_hole == 3.0

    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / 'pb.acad'
        w._canvas.project_path = str(path)
        assert w._canvas.save_project()
        w._est_write_settings_to_file(str(path))
        data = json.loads(path.read_text(encoding='utf-8'))
        est = data['estimator']
        assert est['pb_band_size'] == '2x10'
        assert est['pb_hole_dia_in'] == 18.0
        assert est['pb_bags_per_hole'] == 3.0

        w._est_reset_supply_defaults()
        assert w._est_pb_band_size_value() == ''
        assert w._est_pb_hole_dia_value() == 0.0
        assert w._est_pb_bags_value() == 0.0
        w._est_read_settings_from_file(str(path))
        assert w._est_pb_band_size_value() == '2x10'
        assert w._est_pb_hole_dia_value() == 18.0
        assert w._est_pb_bags_value() == 3.0

        # Missing keys keep the defaults (old files).
        est.pop('pb_band_size')
        est.pop('pb_hole_dia_in')
        est.pop('pb_bags_per_hole')
        path.write_text(json.dumps(data, indent=2), encoding='utf-8')
        w._est_set_pb_band_size('2x12')
        w._est_set_pb_hole_dia(12)
        w._est_set_pb_bags(2)
        w._est_read_settings_from_file(str(path))
        assert w._est_pb_band_size_value() == ''
        assert w._est_pb_hole_dia_value() == 0.0
        assert w._est_pb_bags_value() == 0.0
    _close(qapp, w)
    print('test_cq_r11_pb_band_hole_bags_defaults_and_round_trip: PASS')


def test_cq_r11_material_warnings_strip_and_export():
    qapp, w = _window()
    report = SimpleNamespace(
        warnings=['Duplicate wall on the west run.', 'Snap missed a header.'],
        list_style='',
        to_plain_text=lambda: 'DennCad - Material Estimate\nLumber\n',
        to_csv=lambda: 'category,description\n',
        lines=[],
        categories=lambda: [],
        filtered=lambda cat: [],
    )
    w._estimator_report = report
    w._est_job_text = 'Job: Wren'
    if hasattr(w, '_est_show_results_view'):
        w._est_show_results_view('materials')
    w._est_refresh_warnings()
    assert not w._est_warnings.isHidden()
    text = w._est_warnings.text()
    assert 'Duplicate wall on the west run.' in text
    assert 'Snap missed a header.' in text
    body = w._est_owner_list_text()
    assert body.startswith('DennCad - Material Estimate\n')
    assert 'Job: Wren' in body
    assert 'Duplicate wall on the west run.' in body
    with tempfile.TemporaryDirectory() as td:
        csv_path = Path(td) / 'list.csv'
        w._est_write_detailed_csv(str(csv_path))
        csv = csv_path.read_text(encoding='utf-8')
        assert 'Duplicate wall on the west run.' in csv
        assert 'Job: Wren' in csv
    report.warnings = []
    w._est_refresh_warnings()
    assert w._est_warnings.isHidden()
    _close(qapp, w)
    print('test_cq_r11_material_warnings_strip_and_export: PASS')


def test_cq_r11_title_lookup_is_plain_hyphen():
    src = Path('mainwindow.py').read_text(encoding='utf-8')
    assert "DennCad - Material Estimate" in src
    assert 'DennCad \u2014 Material Estimate' not in src
    assert 'DennCad \u2013 Material Estimate' not in src
    print('test_cq_r11_title_lookup_is_plain_hyphen: PASS')


def test_cq_r11_category_display_hyphens_keep_real_filter_key():
    raw = 'Pole Barn \u2013 Columns'
    assert _plain_hyphens(raw) == 'Pole Barn - Columns'
    assert _plain_hyphens('Lumber \u2014 Sills') == 'Lumber - Sills'

    class _Line:
        def __init__(self, category, description='2x6 stud'):
            self.category = category
            self.description = description
            self.unit = 'ea'
            self.notes = ''
            self.unit_price = 0
            self.labor_hours = 0

        def qty_str(self):
            return '1'

    class _Report:
        list_style = ''

        def __init__(self, lines):
            self.lines = lines
            self.warnings = []

        def categories(self):
            return list(dict.fromkeys(ln.category for ln in self.lines))

        def filtered(self, category):
            if category in (None, '', 'All'):
                return list(self.lines)
            return [ln for ln in self.lines if ln.category == category]

        def to_plain_text(self):
            return 'DennCad - Material Estimate\n'

    qapp, w = _window()
    report = _Report([_Line(raw, 'Pole Barn \u2013 column 6x6'), _Line('Framing')])
    w._estimator_report = report
    w._est_cat_combo.blockSignals(True)
    w._est_cat_combo.clear()
    w._est_cat_combo.addItem('All', 'All')
    for cat in report.categories():
        w._est_cat_combo.addItem(_plain_hyphens(cat), cat)
    w._est_cat_combo.blockSignals(False)
    w._est_cat_combo.setCurrentIndex(0)
    assert w._est_cat_combo.itemText(1) == 'Pole Barn - Columns'
    assert w._est_cat_combo.itemData(1) == raw
    w._est_rebuild_result_chips()
    labels = []
    for i in range(w._est_chip_lay.count()):
        widget = w._est_chip_lay.itemAt(i).widget()
        if isinstance(widget, QPushButton):
            labels.append(widget.text())
    assert any('Pole Barn - Columns' in lab for lab in labels), labels
    assert not any('\u2013' in lab or '\u2014' in lab for lab in labels)

    w._est_select_category(raw)
    assert w._est_current_category() == raw
    w._est_filter_results('All')  # must use itemData, not the hyphenated text
    header_texts = []
    desc_texts = []
    tbl = w._est_table
    for r in range(tbl.rowCount()):
        item = tbl.item(r, 0)
        if item:
            if tbl.columnSpan(r, 0) > 1:
                header_texts.append(item.text())
            else:
                desc_texts.append(item.text())
    assert any('Pole Barn - Columns' in h for h in header_texts), header_texts
    assert any('Pole Barn - column 6x6' in d for d in desc_texts), desc_texts
    assert not any('\u2013' in t or '\u2014' in t for t in header_texts + desc_texts)
    _close(qapp, w)
    print('test_cq_r11_category_display_hyphens_keep_real_filter_key: PASS')
