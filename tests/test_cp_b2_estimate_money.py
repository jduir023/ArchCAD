"""Batch 2 (estimate money and reports): one or more tests per fixed row.

CP-UI-004 price typing, 005/018 matching, 006 extension, 010 CSV totals,
011 priced owner list, 012 roof on a house, 036 per-unit hours, 037 blank
match, 044/045 CSV export, 046 copy/print, 048 unit size vs RO, 049 house
category names, 050 grouped windows, 052 one KY note, 053 whole lbs,
055 settings refresh, W-009 File > New size rows.
"""
import csv
import io
import json
import os
from pathlib import Path

import pytest

from tests._offscreen import app, ROOT

from app_defaults import (
    parse_money, parse_number, price_row_errors, save_defaults, load_defaults,
    apply_prices, best_price_row, count_matches, match_pattern,
)
from estimator import (
    MaterialEstimator, EstimatorSettings, MaterialReport, ReportLine,
    render_material_list, WARNINGS_HEADER, NOTES_HEADER,
)

# B3 (2024 IRC): the one-line code-basis note replaces the old KY / 2015 IRC note
KY = 'Code basis: 2024 IRC (national model code); confirm with the local building official.'


def _wrect(w_ft, l_ft):
    W, L = w_ft * 12, l_ft * 12
    return [{'type': 'wall', 'x1': 0, 'y1': 0, 'x2': W, 'y2': 0},
            {'type': 'wall', 'x1': W, 'y1': 0, 'x2': W, 'y2': L},
            {'type': 'wall', 'x1': W, 'y1': L, 'x2': 0, 'y2': L},
            {'type': 'wall', 'x1': 0, 'y1': L, 'x2': 0, 'y2': 0}]


def _win(w=36, h=36, x=0):
    return {'type': 'window', 'x1': x, 'y1': 0, 'x2': x + w, 'y2': 0, 'height': h}


def _door(w=36, h=80, x=0):
    return {'type': 'door', 'x': x, 'y': 0, 'width': w, 'height': h}


_TRADES = ['substructure', 'decking', 'walls', 'hardware', 'concrete', 'roof',
           'finish', 'electrical', 'drywall', 'insulation', 'flooring',
           'doors_windows', 'siding', 'roofing', 'trim', 'plumbing', 'hvac',
           'fixtures']


def _only(*trades, **kw):
    flags = {f'include_{t}': (t in trades) for t in _TRADES}
    flags.update(kw)
    return flags


def _report(lines, rate=0.0):
    r = MaterialReport()
    for cat, desc, qty, unit in lines:
        r.add(cat, desc, qty, unit)
    r.labor_rate = rate
    return r


# -- CP-UI-004: $6.25 and 1,250.00 are prices, garbage is an error ---------

@pytest.mark.parametrize('text,value', [
    ('6.25', 6.25), ('$6.25', 6.25), (' $ 6.25 ', 6.25), ('6.25$', 6.25),
    ('1,250.00', 1250.0), ('$12,500.5', 12500.5), ('.5', 0.5), ('', 0.0), (7, 7.0),
])
def test_cp_ui_004_parse_money_accepts(text, value):
    assert parse_money(text) == pytest.approx(value)


@pytest.mark.parametrize('text', ['abc', '1,25', '6.25.1', '-3', '$-3', '1 2 x', 'nan', 'inf'])
def test_cp_ui_004_parse_money_rejects(text):
    with pytest.raises(ValueError):
        parse_money(text)


def test_cp_ui_004_hours_do_not_take_dollars():
    assert parse_number('1.5', money=False) == 1.5
    with pytest.raises(ValueError):
        parse_number('$1.5', money=False)


def test_cp_ui_004_save_keeps_typed_dollars(tmp_path):
    f = tmp_path / 'd.json'
    save_defaults({'prices': [{'match': '2x4', 'unit': '', 'price': '$6.25',
                               'labor_hours': '0'},
                              {'match': 'OSB', 'unit': '', 'price': '1,250.00',
                               'labor_hours': ''}]}, f)
    prices = load_defaults(f)['prices']
    assert [p['price'] for p in prices] == [6.25, 1250.0]


def test_cp_ui_004_save_rejects_garbage_and_writes_nothing(tmp_path):
    f = tmp_path / 'd.json'
    save_defaults({'prices': [{'match': 'stud', 'price': '4.00'}]}, f)
    before = f.read_bytes()
    with pytest.raises(ValueError) as exc:
        save_defaults({'prices': [{'match': 'stud', 'price': 'four'}]}, f)
    assert 'Row 1' in str(exc.value)
    assert f.read_bytes() == before


def test_cp_ui_004_dialog_shows_error_instead_of_zero(tmp_path):
    app()
    from PySide6.QtWidgets import QDialog
    from settings_dialog import SettingsDialog, COL_MATCH, COL_PRICE
    f = tmp_path / 'd.json'
    dlg = SettingsDialog(path=f)
    dlg._append_price_row({'match': 'stud'})
    dlg._prices.item(0, COL_PRICE).setText('abc')
    dlg.accept()
    assert dlg.result() != QDialog.DialogCode.Accepted
    assert not f.exists()
    assert not dlg._error.isHidden() and 'Row 1' in dlg._error.text()
    dlg._prices.item(0, COL_PRICE).setText('$6.25')
    dlg.accept()
    assert dlg.result() == QDialog.DialogCode.Accepted
    assert load_defaults(f)['prices'][0]['price'] == 6.25
    dlg.deleteLater()


# -- CP-UI-037: a price row with no match text is flagged, not dropped -----

def test_cp_ui_037_blank_match_is_an_error():
    errs = price_row_errors([{'match': '', 'unit': '', 'price': '5', 'labor_hours': ''}])
    assert errs and 'Row 1' in errs[0] and 'empty' in errs[0]
    assert price_row_errors([{'match': '', 'unit': '', 'price': '', 'labor_hours': ''}]) == []
    assert price_row_errors([{'match': '', 'unit': '', 'price': '0.00', 'labor_hours': '0.00'}]) == []


def test_cp_ui_037_dialog_keeps_row_with_blank_match(tmp_path):
    app()
    from settings_dialog import SettingsDialog, COL_PRICE
    f = tmp_path / 'd.json'
    dlg = SettingsDialog(path=f)
    dlg._append_price_row({'match': '', 'price': 9})
    dlg.accept()
    assert not f.exists() and dlg._prices.rowCount() == 1
    assert 'empty' in dlg._error.text()
    dlg.deleteLater()


# -- CP-UI-005 / 018: whole words, most specific row, visible match ---------

FOAM = '2" rigid foam (R-10) for rim joist (2x4 ft panel)'


def test_cp_ui_005_short_key_no_longer_prices_everything():
    rows = [{'match': '2x', 'price': 12.5}]
    for desc in ("2x10 joist × 16'", "2x4 stud × 8'", FOAM):
        assert best_price_row(desc, 'pcs', rows) is None, desc


def test_cp_ui_005_whole_words_plural_prefix_exact():
    assert match_pattern('stud').search("2x4 stud × 8'")
    assert match_pattern('shingle').search('Architectural shingles (bundle, 33 sqft)')
    assert not match_pattern('stud').search('studding')
    assert not match_pattern('2x4').search("2x4x8 board")
    assert match_pattern('2x*').search("2x10 joist × 16'")
    assert match_pattern("=2x4 stud × 8'").search("2X4 STUD × 8'")
    assert not match_pattern("=2x4 stud").search("2x4 stud × 8'")


def test_cp_ui_005_most_specific_row_wins_and_unit_limits():
    rows = [{'match': 'joist', 'price': 1}, {'match': 'rim joist', 'price': 2},
            {'match': "=2x10 rim joist × 8'", 'price': 3},
            {'match': 'joist', 'unit': 'lf', 'price': 4}]
    assert best_price_row("2x10 joist × 16'", 'pcs', rows)['price'] == 1
    assert best_price_row("2x10 rim joist × 16'", 'pcs', rows)['price'] == 2
    assert best_price_row("2x10 rim joist × 8'", 'pcs', rows)['price'] == 3


def test_cp_ui_005_apply_prices_records_the_row():
    rep = _report([('Wall', "2x4 stud × 8'", 10, 'pcs'), ('Insul', FOAM, 4, 'each')])
    apply_prices(rep, {'prices': [{'match': 'stud', 'price': 4.37}], 'labor_rate': 0})
    assert rep.lines[0].unit_price == 4.37 and rep.lines[0].price_match == 'stud'
    assert rep.lines[1].unit_price == 0 and rep.lines[1].price_match == ''
    assert 'stud' in rep.to_csv().splitlines()[1]


def test_cp_ui_018_help_wording_and_match_counts(tmp_path):
    app()
    from settings_dialog import SettingsDialog, COL_COUNT
    lines = [ReportLine('W', "2x4 stud × 8'", 10, 'pcs'), ReportLine('W', "2x4 studs × 10'", 2, 'pcs'),
             ReportLine('I', FOAM, 4, 'each')]
    dlg = SettingsDialog(path=tmp_path / 'd.json', lines=lines)
    dlg._append_price_row({'match': 'stud', 'price': 4})
    dlg._append_price_row({'match': '2x', 'price': 4})
    assert dlg._prices.item(0, COL_COUNT).text() == '2'
    assert dlg._prices.item(1, COL_COUNT).text() == '0'
    from PySide6.QtWidgets import QLabel
    text = ' '.join(l.text() for l in dlg.findChildren(QLabel))
    assert 'whole words' in text and 'first material line' not in text
    assert count_matches([{'match': '2x*'}], lines) == [3]
    dlg.deleteLater()


# -- CP-UI-006: Qty x unit price = extension; totals add up ---------------

def test_cp_ui_006_extension_uses_shown_qty():
    ln = ReportLine('X', 'board', 37.3, 'pcs', unit_price=5.0)
    assert ln.qty_str() == '38' and ln.extension() == 190.0
    conc = ReportLine('C', 'concrete', 2.44, 'cu yd', unit_price=6.25)
    # GC F1: cubic yards round UP to 0.1 (was 2.4, short of the 2.44 need)
    assert conc.qty_str() == '2.5' and conc.extension() == 15.63
    noise = ReportLine('X', 'board', 3.0000000004, 'pcs', unit_price=1.0)
    assert noise.qty_str() == '3' and noise.extension() == 3.0


def test_cp_ui_006_csv_rows_and_totals_agree():
    rep = _report([('A', 'board', 37.3, 'pcs'), ('A', 'concrete', 2.44, 'cu yd'),
                   ('B', 'screws', 6.2, 'lbs')], rate=55.0)
    apply_prices(rep, {'prices': [{'match': 'board', 'price': '5', 'labor_hours': '0.25'},
                                  {'match': 'concrete', 'price': '$6.255'},
                                  {'match': 'screws', 'price': '2.49'}], 'labor_rate': 55})
    rows = list(csv.reader(io.StringIO(rep.to_csv())))
    hdr = rows[0]
    q, p, e = hdr.index('Qty'), hdr.index('Unit price'), hdr.index('Extension')
    total = 0.0
    for r in rows[1:4]:
        assert round(float(r[q]) * float(r[p]), 2) == float(r[e]), r
        total += float(r[e])
    tot = {r[1]: r for r in rows if r and r[0] == 'Total'}
    assert float(tot['Material'][e]) == round(total, 2)
    lab_col = hdr.index('Labor $')
    labor = [r for r in rows if r and r[0] == 'Total' and r[1].startswith('Labor')][0]
    assert float(labor[lab_col]) == 13.75
    assert float(tot['Grand total'][e]) == round(total + 13.75, 2)


# -- CP-UI-010: CSV subtotals and totals; CP-UI-044 header row first -------

def test_cp_ui_010_csv_subtotals():
    rep = _report([('A', 'board', 2, 'pcs'), ('B', 'board', 3, 'pcs'), ('A', 'board x', 1, 'pcs')])
    apply_prices(rep, {'prices': [{'match': 'board', 'price': 10}], 'labor_rate': 0})
    rows = list(csv.reader(io.StringIO(rep.to_csv())))
    assert rows[0][:3] == ['Category', 'Description', 'Qty']
    sub = {r[1]: r[6] for r in rows if r and r[0] == 'Subtotal'}
    assert sub == {'A': '30.00', 'B': '30.00'}
    assert [r[6] for r in rows if r and r[0] == 'Total' and r[1] == 'Grand total'] == ['60.00']


def test_cp_ui_010_unpriced_csv_has_no_money_columns():
    rows = list(csv.reader(io.StringIO(_report([('A', 'board', 2, 'pcs')]).to_csv())))
    assert rows[0] == ['Category', 'Description', 'Qty', 'Unit', 'Notes']
    assert not any(r and r[0] in ('Subtotal', 'Total') for r in rows)


# -- CP-UI-011: owner list shows prices and totals when priced -------------

def test_cp_ui_011_owner_list_has_no_prices_block():
    # GC F9 / owner 11/27 format: the owner list is count-and-size lines only.
    r = MaterialEstimator().run(_wrect(20, 16) + [_win()], EstimatorSettings(**_only('walls', 'doors_windows')))
    plain = render_material_list(r)
    apply_prices(r, {'prices': [{'match': 'window', 'price': '$312'}], 'labor_rate': 55})
    text = render_material_list(r)
    assert text == plain                      # pricing changes nothing on the owner list
    for bad in ('Prices', 'Grand total', 'Material total', '$', ' x $', 'Labor'):
        assert bad not in text, bad
    assert text.isascii()
    # the estimate views still carry the money
    assert 'Grand total' in r.to_plain_text() and 'Grand total' in r.to_csv()


# -- CP-UI-036: per-unit hours --------------------------------------------

def test_cp_ui_036_hours_per_unit_or_line():
    rep = _report([('F', "2x10 joist × 16'", 64, 'pcs')], rate=55)
    apply_prices(rep, {'prices': [{'match': 'joist', 'price': 0, 'labor_hours': 0.5}], 'labor_rate': 55})
    assert rep.lines[0].labor_hours == 0.5
    apply_prices(rep, {'prices': [{'match': 'joist', 'price': 0, 'labor_hours': 0.5,
                                   'hours_per': 'unit'}], 'labor_rate': 55})
    assert rep.lines[0].labor_hours == 32.0
    assert rep.lines[0].labor_cost(55) == 1760.0


def test_cp_ui_036_hours_per_saved(tmp_path):
    f = tmp_path / 'd.json'
    save_defaults({'prices': [{'match': 'joist', 'price': '1', 'labor_hours': '0.5',
                               'hours_per': 'unit'}]}, f)
    assert load_defaults(f)['prices'][0]['hours_per'] == 'unit'
    f.write_text(json.dumps({'prices': [{'match': 'joist', 'price': 1}]}), encoding='utf-8')
    assert load_defaults(f)['prices'][0]['hours_per'] == 'line'


# -- CP-UI-053: lbs are whole purchase units --------------------------------

def test_cp_ui_053_lbs_whole_numbers():
    assert ReportLine('F', 'Drywall screws 1-5/8" coarse (1 lb box)', 7.0, 'lbs').qty_str() == '7'
    assert ReportLine('F', '8d nails (per lb)', 6.2, 'lbs').qty_str() == '7'


# -- CP-UI-048 / 050: one line per window size, unit size vs RO -------------

def test_cp_ui_050_identical_windows_one_line_and_048_unit_size():
    items = _wrect(30, 20) + [_win(36, 48, 0), _win(36, 48, 60), _win(36, 48, 120), _win(24, 36, 200),
                              _door(30, 80, 10), _door(30, 80, 100)]
    r = MaterialEstimator().run(items, EstimatorSettings(**_only('doors_windows')))
    wins = [ln for ln in r.lines if 'window unit' in ln.description]
    assert sorted((ln.description, ln.qty) for ln in wins) == [
        ('24"×36" window unit', 1), ('36"×48" window unit', 3)]
    big = [ln for ln in wins if ln.qty == 3][0]
    assert 'unit size' in big.notes and 'rough opening 37" W' in big.notes
    doors = [ln for ln in r.lines if 'door unit' in ln.description]
    assert [(ln.description, ln.qty) for ln in doors] == [('30"×80" pre-hung door unit', 2)]
    lock = [ln for ln in r.lines if ln.description == 'Window lock / hardware set'][0]
    assert lock.qty == 4


# -- CP-UI-049: house category names ----------------------------------------

def test_cp_ui_049_house_labels_deck_keeps_its_own():
    house = MaterialReport(building_type='building')
    deck = MaterialReport(building_type='deck')
    for rep in (house, deck):
        rep.add('Substructure', "2x10 joist × 16'", 4, 'pcs')
        rep.add('Decking / Subfloor', 'Total deck area', 100, 'sqft')
        rep.add('Wall / Rail Framing', "2x4 stud × 8'", 4, 'pcs')
    h = house.to_csv()
    assert 'Floor Framing' in h and 'Subfloor,Total floor area' in h and 'Wall Framing' in h
    assert 'Substructure' not in h and 'Wall / Rail' not in h
    d = deck.to_csv()
    assert 'Substructure' in d and 'Total deck area' in d
    assert house.lines[0].category == 'Substructure'   # keys unchanged


# -- CP-UI-052: KY note once, as a code note --------------------------------

def test_cp_ui_052_ky_note_once_in_every_list(win, tmp_path):
    _open_house(win)
    assert KY in win._estimator_report.warnings
    assert win._est_owner_list_text(apply_filter=False).count('Code basis: 2024 IRC') == 1
    rep = win._estimator_report
    style = rep.list_style
    rep.list_style = ''          # the priced plain-text list path
    try:
        assert win._est_owner_list_text(apply_filter=False).count('Code basis: 2024 IRC') == 1
    finally:
        rep.list_style = style
    out = tmp_path / 'd.csv'
    win._est_write_detailed_csv(str(out))
    assert out.read_text(encoding='utf-8-sig').count('Code basis: 2024 IRC') == 1


# -- MainWindow: CP-UI-012 roof, 044/045 export, 046, 055, W-009 ------------

def _no_dialogs(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    for n in ('information', 'warning', 'critical'):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, 'question',
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard))


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv('DENNCAD_DEFAULTS', str(tmp_path / 'defaults.json'))
    _no_dialogs(monkeypatch)
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    yield w
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _open_house(w):
    assert w._canvas.open_project(str(ROOT / 'samples' / 'house.acad'))
    app().processEvents()
    w._act_calculate_materials()
    app().processEvents()


def test_cp_ui_012_house_estimate_has_roof(win):
    sample = ROOT / 'samples' / 'house.acad'
    before = sample.read_bytes()
    _open_house(win)
    cats = win._estimator_report.categories()
    assert 'Roof Framing' in cats and 'Roofing Materials' in cats
    assert win._est_scope_note() == ''
    win._est_chk_roof.setChecked(False)
    app().processEvents()
    assert 'Not included: Roof framing' in win._est_owner_list_text(apply_filter=False)
    assert sample.read_bytes() == before


def test_cp_ui_044_detailed_csv_header_first_bom(win, tmp_path):
    _open_house(win)
    out = tmp_path / 'list.csv'
    win._est_write_detailed_csv(str(out))
    raw = out.read_bytes()
    assert raw.startswith(b'\xef\xbb\xbf')
    rows = list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))))
    assert rows[0][:2] == ['Category', 'Description']
    assert sum('Code basis: 2024 IRC' in ' '.join(r) for r in rows) == 1


def test_cp_ui_045_export_list_csv_name_writes_csv(win, tmp_path, monkeypatch):
    import mainwindow
    _open_house(win)
    out = tmp_path / 'list.csv'
    monkeypatch.setattr(mainwindow, 'choose_file_path', lambda *a, **k: str(out))
    monkeypatch.setattr(win, '_store_ok', lambda: True)
    win._est_export_list()
    rows = list(csv.reader(io.StringIO(out.read_bytes().decode('utf-8-sig'))))
    assert rows[0][:2] == ['Category', 'Description']


def test_cp_ui_046_copy_feedback_and_print_header(win, monkeypatch):
    _open_house(win)
    monkeypatch.setattr(win, '_store_ok', lambda: True)
    win._est_copy_clipboard()
    assert 'copied to the clipboard' in win.statusBar().currentMessage()
    head = win._est_print_header()
    assert head.startswith('house  -  Material list  -  printed ')


def test_cp_ui_055_settings_save_reprices_shown_list(win, tmp_path):
    _open_house(win)
    assert not any(ln.unit_price for ln in win._estimator_report.lines)
    save_defaults({'prices': [{'match': 'stud', 'price': '$4.37'}]}, tmp_path / 'defaults.json')
    win._est_after_settings_saved()
    priced = [ln for ln in win._estimator_report.lines if ln.unit_price]
    assert priced and all(ln.price_match == 'stud' for ln in priced)


def test_w009_new_resets_size_rows(win):
    win._start_pole()
    app().processEvents()
    win._est_click_calculate()
    app().processEvents()
    assert len(win._est_sections_rows) > 1
    win._act_new()
    for _ in range(3):
        app().processEvents()
    rows = [(r['label'].text(), r['w'].value(), r['l'].value()) for r in win._est_sections_rows]
    assert rows == [('Main', 20.0, 30.0)]
    assert win._estimator_report is None
    assert win._est_table.rowCount() == 0


# ==== GC check of B2 (GC-check-B2.md), follow-up fixes F1..F8 ================

# F1: concrete cu yd rounds UP to 0.1, never down
@pytest.mark.parametrize('need,shown', [
    (2.44, '2.5'), (3.05, '3.1'), (7.11, '7.2'), (2.4, '2.4'), (2.4000000000001, '2.4'),
    (0.01, '0.1'), (10.0, '10.0')])
def test_gc_f1_cu_yd_rounds_up_to_a_tenth(need, shown):
    ln = ReportLine('Concrete & Footings', 'Post footing concrete (ready-mix)', need, 'cu yd',
                    unit_price=6.25)
    assert ln.qty_str() == shown
    assert ln.purchase_qty() >= need - 1e-9            # never short of the need
    assert ln.extension() == round(float(shown) * 6.25 + 1e-9, 2)


def test_gc_f1_other_measured_units_unchanged():
    assert ReportLine('X', 'sheathing', 2.44, 'sqft').qty_str() == '2.4'
    assert ReportLine('X', 'trim', 2.46, 'lf').qty_str() == '2.5'


def test_gc_f1_owner_list_rounds_cu_yd_up_same_helper():
    """The owner count list uses the same ceil-to-0.1 as the table (GC F1b)."""
    from estimator import render_material_list, round_cuyd_up, MaterialReport
    assert round_cuyd_up(3.05) == 3.1
    assert round_cuyd_up(2.44) == 2.5
    assert round_cuyd_up(6.31) == 6.4
    assert round_cuyd_up(13.03) == 13.1
    ln = ReportLine('Concrete & Footings', 'Post footing concrete (ready-mix)', 3.05, 'cu yd')
    assert ln.purchase_qty() == round_cuyd_up(3.05) == 3.1
    ln.refresh_list_fields('house')
    assert '3.1' in ln.display
    assert '3 cu yd' not in ln.display
    r = MaterialReport()
    r.lines = [
        ReportLine('Concrete & Footings', 'Post footing concrete (ready-mix)', 3.05, 'cu yd'),
        ReportLine('Concrete & Footings', 'Post footing concrete (ready-mix) 2', 2.44, 'cu yd'),
    ]
    text = render_material_list(r)
    assert '3.1 cu yd' in text
    assert '2.5 cu yd' in text
    assert '3 cu yd' not in text
    assert '2.4 cu yd' not in text


# F2: float noise in a canvas width must not change the label, note or group
def test_gc_f2_window_labels_round_not_truncate():
    noisy = 36 - 3.0e-14                                  # 35.99999999999997
    big = 48 - 1.0e-14                                    # 47.99999999999999
    items = _wrect(30, 20) + [
        _win(noisy, 48, 0), _win(36, 48, 60), _win(noisy, 48, 120), _win(36, 48, 180),
        _win(big, 48, 240), _win(48, 48, 300),
        _door(noisy, 80, 10), _door(36, 80, 100)]
    r = MaterialEstimator().run(items, EstimatorSettings(**_only('doors_windows')))
    wins = sorted((ln.description, ln.qty) for ln in r.lines if 'window unit' in ln.description)
    assert wins == [('36"×48" window unit', 4), ('48"×48" window unit', 2)]
    notes = {ln.description: ln.notes for ln in r.lines if 'window unit' in ln.description}
    assert 'unit size' in notes['36"×48" window unit']
    assert notes['36"×48" window unit'].startswith('36" W × 48" H unit size; rough opening 37" W')
    assert notes['48"×48" window unit'].startswith('48" W × 48" H unit size; rough opening 49" W')
    doors = [(ln.description, ln.qty) for ln in r.lines if 'door unit' in ln.description]
    assert doors == [('36"×80" pre-hung door unit', 2)]


# F7: a grouped window/door line charges labor per unit, as N lines did
def test_gc_f7_grouped_window_labor_is_per_unit():
    items = _wrect(30, 20) + [_win(36, 48, 0), _win(36, 48, 60), _win(36, 48, 120),
                              _win(24, 36, 200), _door(30, 80, 10), _door(30, 80, 100)]
    r = MaterialEstimator().run(items, EstimatorSettings(**_only('doors_windows')))
    rows = [{'match': 'window unit', 'price': '312', 'labor_hours': '0.75'},
            {'match': 'door unit', 'price': '200', 'labor_hours': '1'},
            {'match': 'window lock', 'price': '9', 'labor_hours': '0.1'}]
    apply_prices(r, {'prices': rows, 'labor_rate': '55'})
    by = {ln.description: ln for ln in r.lines}
    assert by['36"×48" window unit'].labor_hours == pytest.approx(3 * 0.75)
    assert by['24"×36" window unit'].labor_hours == pytest.approx(0.75)
    assert by['30"×80" pre-hung door unit'].labor_hours == pytest.approx(2.0)
    assert sum(ln.labor_hours for ln in r.lines if 'window unit' in ln.description) \
        == pytest.approx(4 * 0.75)
    # lines that were always one line per item keep per-line hours
    assert by['Window lock / hardware set'].labor_hours == pytest.approx(0.1)
    assert by['36"×48" window unit'].extension() == pytest.approx(3 * 312.0)


# F5: House -> Deck clears the roof boxes (and a deck list has no roof lines)
def test_gc_f5_house_to_deck_clears_roof_boxes(win):
    _open_house(win)
    assert win._est_chk_roof.isChecked() and win._est_chk_roofing.isChecked()
    win._est_bldg_type.setCurrentText('Deck')
    app().processEvents()
    assert not win._est_chk_roof.isChecked() and not win._est_chk_roofing.isChecked()
    win._act_calculate_materials()
    app().processEvents()
    cats = win._estimator_report.categories()
    assert 'Roof Framing' not in cats and 'Roofing Materials' not in cats
    assert win._est_scope_note() == ''           # not an enclosed type: no roof note
    # back to a house: the roof is on again, as at start-up
    win._est_bldg_type.setCurrentText('House - Single Story')
    app().processEvents()
    assert win._est_chk_roof.isChecked() and win._est_chk_roofing.isChecked()


# F3/F4: roof vent and ice & water shield stay out of a house list (their rules
# wait on Batch 3 GC-A05/A09 and the owner); garage/shed/presets keep them
def _roofing_descs(rep):
    return [ln.description for ln in rep.lines if ln.category == 'Roofing Materials']


def test_gc_f3_f4_estimator_flag_drops_vent_and_ice_barrier():
    items = _wrect(30, 20)
    on = MaterialEstimator().run(items, EstimatorSettings(**_only('roof', 'roofing')))
    off = MaterialEstimator().run(
        items, EstimatorSettings(**_only('roof', 'roofing'), include_roof_extras=False))
    d_on, d_off = _roofing_descs(on), _roofing_descs(off)
    # B3 GC-A09 (merged): the ice barrier is its own owner toggle, default off
    # on every type, so the extras flag alone brings only the vent.
    assert not any(d.startswith('Ice & water shield') for d in d_on)
    assert any(d.startswith('Roof vent') for d in d_on)
    s_ice = EstimatorSettings(**_only('roof', 'roofing'))
    s_ice.include_ice_barrier = True       # B3: a plain attribute the estimator reads
    ice = MaterialEstimator().run(items, s_ice)
    assert any(d.startswith('Ice & water shield') for d in _roofing_descs(ice))
    s_off = EstimatorSettings(**_only('roof', 'roofing'), include_roof_extras=False)
    s_off.include_ice_barrier = True
    off_ice = MaterialEstimator().run(items, s_off)
    assert not any(d.startswith('Ice & water shield') for d in _roofing_descs(off_ice))
    assert not any(d.startswith(('Ice & water shield', 'Roof vent')) for d in d_off)
    # everything else on the roofing list is untouched
    assert [d for d in d_on if not d.startswith(('Ice & water shield', 'Roof vent'))] == d_off


def test_gc_f3_f4_house_default_has_no_vent_or_ice_barrier(win):
    _open_house(win)
    assert win._est_chk_roofing.isChecked() and not win._est_chk_roof_extras.isChecked()
    descs = _roofing_descs(win._estimator_report)
    assert descs and not any(d.startswith(('Ice & water shield', 'Roof vent')) for d in descs)
    win._est_chk_roof_extras.setChecked(True)          # the owner can still ask for them
    win._act_calculate_materials()
    app().processEvents()
    descs = _roofing_descs(win._estimator_report)
    assert not any(d.startswith('Ice & water shield') for d in descs)   # B3: own toggle, default off
    assert any(d.startswith('Roof vent') for d in descs)


def test_gc_f3_f4_garage_and_shed_keep_them_as_before(win):
    _open_house(win)
    for label in ('Garage - Detached', 'Shed', 'House - Single Story'):
        win._est_bldg_type.setCurrentText(label)
        app().processEvents()
        win._act_calculate_materials()
        app().processEvents()
        descs = _roofing_descs(win._estimator_report)
        # B3 (GC-A09, R905.1.2): no ice barrier on any type unless asked for.
        assert not any(d.startswith('Ice & water shield') for d in descs), label
        # OWNER6 (GC item 7): the vent is its own rule, an enclosed attic
        # (a ceiling under the roof, R806.1); the house has the box off.
        has_vent = any(d.startswith('Roof vent') for d in descs)
        if label == 'House - Single Story':
            assert not has_vent
        else:
            ceiling = MaterialEstimator()._has_ceiling_listed(win._estimator_report)
            assert has_vent == ceiling, label


# OWNER6 (GC item 7): split F3/F4. The roof vent keys on a ceiling / enclosed
# attic (R806.1), the ice barrier on its own toggle plus the R905.1.2 exception.
def _shed_items():
    walls = []
    for (x1, y1, x2, y2) in ((0, 0, 120, 0), (120, 0, 120, 144), (120, 144, 0, 144),
                             (0, 144, 0, 0)):
        walls.append({'type': 'wall', 'id': f'w{x1}{y1}{x2}{y2}', 'x1': x1, 'y1': y1,
                      'x2': x2, 'y2': y2, 'wall_type': 'exterior'})
    return ([{'type': 'room', 'id': 'rs', 'x': 0, 'y': 0, 'w': 120, 'h': 144,
              'label': 'Shed'}] + walls
            + [{'type': 'roof', 'id': 'rf', 'x': 0, 'y': 0, 'w': 120, 'h': 144,
                'pitch': 6, 'ridge': 'y'}])


def _shed_settings(**kw):
    s = EstimatorSettings(building_type='shed', foundation_type='slab',
                          roof_framing='truss', include_roof=True, include_roofing=True,
                          include_drywall=False, include_insulation=False,
                          include_flooring=False)
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def test_owner6_old_format_barn_upgrades_ridge_and_siding_on_open(win, tmp_path):
    # Synthetic old-format pole barn: no 'ridge' key on the roof and no
    # 'include_siding' key in the estimator block (made here, not a saved drawing).
    import json
    walls = []
    for i, (x1, y1, x2, y2) in enumerate(((0, 0, 360, 0), (360, 0, 360, 480),
                                          (360, 480, 0, 480), (0, 480, 0, 0))):
        walls.append({'type': 'wall', 'id': f'ow{i}', 'x1': x1, 'y1': y1, 'x2': x2,
                      'y2': y2, 'thickness': 6, 'wall_type': 'exterior', 'layer_idx': 0})
    doc = {'version': 3, 'schema': 'denncad-v3-hosted-openings', 'scale_ratio': 48.0,
           'paper_w': 8.5, 'paper_h': 11.0,
           'layers': [{'name': 'Layer 0', 'visible': True, 'locked': False}],
           'items': [{'type': 'room', 'id': 'or', 'x': 0, 'y': 0, 'w': 360, 'h': 480,
                      'label': 'Barn', 'layer_idx': 0},
                     {'type': 'roof', 'id': 'of', 'x': 0, 'y': 0, 'w': 360, 'h': 480,
                      'label': '', 'pitch': 4, 'ridge_at': 0.5, 'layer_idx': 0}] + walls,
           'estimator': {'building_type': 'pole_barn', 'include_roof': True}}
    p = tmp_path / 'old_barn.acad'
    p.write_text(json.dumps(doc), encoding='utf-8')
    assert win._canvas.open_project(str(p))
    app().processEvents()
    assert win._est_chk_siding.isEnabled() and win._est_chk_siding.isChecked()
    assert win._canvas.save_project()
    saved = json.loads(p.read_text(encoding='utf-8'))
    assert saved['estimator'].get('include_siding') is True
    roofs = [d for d in saved['items'] if d.get('type') == 'roof']
    assert roofs and roofs[0].get('ridge') == 'y'


def test_owner6_roof_vent_keys_on_a_ceiling_not_the_type():
    open_shed = MaterialEstimator().run(_shed_items(), _shed_settings())
    assert not any(d.startswith('Roof vent') for d in _roofing_descs(open_shed))
    house = MaterialEstimator().run(_wrect(30, 20), EstimatorSettings(**_only('roof', 'roofing')))
    assert MaterialEstimator()._has_ceiling_listed(house)
    assert any(d.startswith('Roof vent') for d in _roofing_descs(house))


def test_owner6_ice_barrier_is_its_own_rule():
    import takeoff_rules as R
    # detached unconditioned accessory structures: R905.1.2 exception
    shed = MaterialEstimator().run(_shed_items(), _shed_settings(include_ice_barrier=True))
    assert not any(d.startswith('Ice & water shield') for d in _roofing_descs(shed))
    assert R.ice_barrier_exempt('garage')
    # an attached garage is not exempt
    assert not R.ice_barrier_exempt('garage', attached=True)
    s = EstimatorSettings(**_only('roof', 'roofing'))
    s.building_type = 'garage'
    s.include_ice_barrier = True
    s.attached_structure = True
    att = MaterialEstimator().run(_wrect(30, 20), s)
    assert any(d.startswith('Ice & water shield') for d in _roofing_descs(att))
    s.attached_structure = False
    det = MaterialEstimator().run(_wrect(30, 20), s)
    assert not any(d.startswith('Ice & water shield') for d in _roofing_descs(det))


# F8: the roof-on ceiling-joist warning is 2024 IRC, never the 2021 number
def test_gc_f8_ceiling_joist_warning_cites_2024_not_2021():
    r = MaterialEstimator().run(_wrect(30, 20), EstimatorSettings(**_only('roof')))
    msgs = [w for w in r.warnings if w.startswith('Ceiling joist span is a supplier/PE check')]
    assert len(msgs) == 1
    from estimator import IRC_EDITION, CEILING_JOIST_CITE
    assert IRC_EDITION in msgs[0] and CEILING_JOIST_CITE in msgs[0]
    assert 'TODO' not in msgs[0] and '2021' not in msgs[0]
    assert 'no span value was invented' in msgs[0]
    assert f'{IRC_EDITION} {CEILING_JOIST_CITE}' in r.lines[0].notes or any(
        f'{IRC_EDITION} {CEILING_JOIST_CITE}' in (ln.notes or '') for ln in r.lines)


# ==== F6 (owner via CQ): roof and wall material on EVERY project type ======

_ROOF_TYPES = ('building', 'garage', 'shed', 'pole_barn', 'carport', 'gazebo', 'porch', 'lean_to')
_METAL_WORDS = ('metal', 'closure strip', 'rake trim', 'fascia trim', 'j-mold', 'hip cap',
                'corner trim', 'base trim')


def _mat_run(bt, **kw):
    s = EstimatorSettings(building_type=bt, include_roof=True, include_roofing=True,
                          include_siding=True, include_walls=True, **kw)
    items = _wrect(30, 20) if bt in ('building', 'garage', 'shed') else []
    return MaterialEstimator().run(items, s)


def _metal_lines(rep):
    return sorted({ln.description for ln in rep.lines
                   if any(w in (ln.description + ' ' + ln.category).lower() for w in _METAL_WORDS)})


@pytest.mark.parametrize('bt', _ROOF_TYPES)
def test_gc_f6_shingled_roof_and_siding_never_get_metal_lines(bt):
    rep = _mat_run(bt, roof_material='shingles', wall_material='siding',
                   pb_wall_cladding='lp_smartside')
    assert _metal_lines(rep) == []
    assert any('shingle' in ln.description.lower() for ln in rep.lines)


@pytest.mark.parametrize('bt', _ROOF_TYPES)
def test_gc_f6_metal_roof_comes_from_the_material_on_every_type(bt):
    rep = _mat_run(bt, roof_material='metal', wall_material='siding',
                   pb_wall_cladding='lp_smartside')
    metal = _metal_lines(rep)
    assert any(d.startswith('Metal roofing') for d in metal), (bt, metal)
    assert not any('shingle' in ln.description.lower() and 'ridge' not in ln.description.lower()
                   for ln in rep.lines), bt
    # walls stay siding: no metal wall panel, base trim or corner trim
    assert not any('wall panel' in d.lower() or 'base trim' in d.lower() for d in metal)


@pytest.mark.parametrize('bt', ('building', 'garage', 'shed', 'pole_barn'))
def test_gc_f6_metal_walls_on_house_garage_shed_and_barn(bt):
    rep = _mat_run(bt, roof_material='shingles', wall_material='metal')
    metal = _metal_lines(rep)
    assert any('wall panel' in d.lower() for d in metal), (bt, metal)
    assert not any(d.startswith('Metal roofing') or 'ridge cap' in d.lower() for d in metal)
    assert not any('vinyl siding' in ln.description.lower() for ln in rep.lines)
    plain = _mat_run(bt, roof_material='shingles', wall_material='siding',
                     pb_wall_cladding='lp_smartside')
    assert not any('wall panel' in d.lower() for d in _metal_lines(plain))


def test_gc_f6_old_defaults_derive_per_type_when_material_is_not_set():
    # no roof_material / wall_material: the old per-type defaults, byte for byte
    def desc(rep):
        return [(ln.category, ln.description, ln.qty, ln.unit) for ln in rep.lines]
    for bt, rm, wm in (('building', 'shingles', 'siding'), ('garage', 'shingles', 'siding'),
                       ('shed', 'shingles', 'siding'), ('pole_barn', 'metal', 'metal'),
                       ('carport', 'metal', 'siding'), ('gazebo', 'shingles', 'siding'),
                       ('porch', 'shingles', 'siding')):
        assert desc(_mat_run(bt)) == desc(_mat_run(bt, roof_material=rm, wall_material=wm)), bt
    # legacy fields still drive it when no material is chosen
    assert desc(_mat_run('building', roofing_type='metal')) == desc(
        _mat_run('building', roof_material='metal'))
    barn = _mat_run('pole_barn', pb_roof_cladding='shingles', pb_wall_cladding='lp_smartside')
    assert _metal_lines(barn) == []


def test_gc_f6_explicit_wall_cladding_beats_the_project_material():
    walls = _wrect(30, 20)
    walls[0] = dict(walls[0], cladding='stone')
    s = EstimatorSettings(building_type='building', include_siding=True, include_walls=True,
                          wall_material='metal')
    rep = MaterialEstimator().run(walls, s)
    assert any('wall panel' in ln.description.lower() for ln in rep.lines)   # the other 3 walls
    # the stone wall was not turned into metal: input dicts are never mutated
    assert walls[0]['cladding'] == 'stone' and 'cladding' not in walls[1]


def test_gc_f6_ui_defaults_follow_type_and_stay_changeable(win):
    _open_house(win)
    assert (win._est_roof_material.currentText(), win._est_wall_material.currentText()) == ('Shingles', 'Siding')
    assert not win._est_roof_material_row.isHidden() and not win._est_wall_material_row.isHidden()
    win._est_bldg_type.setCurrentText('Barn (Pole Barn)')
    app().processEvents()
    assert (win._est_roof_material.currentText(), win._est_wall_material.currentText()) == ('Metal', 'Metal panels')
    win._est_roof_material.setCurrentText('Shingles')           # changeable on a barn
    win._act_calculate_materials(); app().processEvents()
    assert win._build_est_settings().roof_material == 'shingles'
    assert win._build_est_settings().pb_roof_cladding == 'shingles'
    assert not any('metal' in ln.description.lower() and 'wall' not in ln.description.lower()
                   and 'trim' not in ln.description.lower() and 'j-mold' not in ln.description.lower()
                   for ln in win._estimator_report.lines)
    assert not any(ln.description.startswith(('Metal roofing', 'Drip edge (metal', 'Rake trim',
                                              'Eave / fascia', 'Ridge cap (metal'))
                   for ln in win._estimator_report.lines)
    win._est_wall_material.setCurrentText('Siding')
    assert not win._est_pb_siding_row.isHidden()                # pick board & batten / LP
    win._act_calculate_materials(); app().processEvents()
    assert _metal_lines(win._estimator_report) == []
    # a House can be metal-roofed and metal-walled
    win._est_bldg_type.setCurrentText('House - Single Story')
    app().processEvents()
    assert (win._est_roof_material.currentText(), win._est_wall_material.currentText()) == ('Shingles', 'Siding')
    win._est_roof_material.setCurrentText('Metal')
    win._est_wall_material.setCurrentText('Metal panels')
    win._act_calculate_materials(); app().processEvents()
    metal = _metal_lines(win._estimator_report)
    assert any(d.startswith('Metal roofing') for d in metal)
    assert any('wall panel' in d.lower() for d in metal)
    # the choice survives a switch to a type with the same default
    win._est_bldg_type.setCurrentText('Garage - Detached')
    app().processEvents()
    assert win._est_roof_material.currentText() == 'Metal'
    # Barn -> House puts the type default back
    win._est_bldg_type.setCurrentText('Barn (Pole Barn)')
    win._est_bldg_type.setCurrentText('House - Single Story')
    app().processEvents()
    assert (win._est_roof_material.currentText(), win._est_wall_material.currentText()) == ('Shingles', 'Siding')


def test_gc_f6_preset_and_legacy_combos_keep_the_unified_choice_in_step(win):
    win._est_bldg_type.setCurrentText('Barn (Pole Barn)')
    app().processEvents()
    win._est_pb_roof_type.setCurrentText('Shingles')            # a preset/file sets the barn combo
    win._est_pb_siding.setCurrentText('LP SmartSide')
    assert win._est_roof_material.currentText() == 'Shingles'
    assert win._est_wall_material.currentText() == 'Siding'
    s = win._build_est_settings()
    assert (s.roof_material, s.wall_material, s.pb_wall_cladding) == ('shingles', 'siding', 'lp_smartside')
    win._est_bldg_type.setCurrentText('Carport')
    app().processEvents()
    assert win._est_roof_material.currentText() == 'Metal'      # carport's own default
    win._est_roof_material.setCurrentText('Shingles')
    assert win._est_os_roof.currentText() == 'Shingles'


def test_gc_f6_old_acad_files_open_unchanged_and_take_off_as_before(win):
    sample = ROOT / 'samples' / 'house.acad'
    before = sample.read_bytes()
    _open_house(win)
    assert sample.read_bytes() == before
    rep = win._estimator_report
    assert _metal_lines(rep) == []                              # house default: siding + shingles
    s = win._build_est_settings()
    assert (s.roof_material, s.wall_material) == ('shingles', 'siding')
