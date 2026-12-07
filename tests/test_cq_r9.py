# -*- coding: utf-8 -*-
"""cq-r9: span-table wording, plain preset names, code-check cell tooltips."""
from types import SimpleNamespace

from PySide6.QtCore import Qt

from tests._offscreen import app
from items import RoomItem

SPAN_REQ = "2024 IRC R802.4.1(1), 20 psf roof live load, SP #2"  # B3 9:26
GUARD_REQ = 'guard ≥ 36" (deck 55.5" above grade), openings < 4"'


def test_cq_r9_span_tables_row_matches_corrected_rafter_table():
    qapp = app()
    from mainwindow import MainWindow

    w = MainWindow()
    qapp.processEvents()
    w._canvas.scene().addItem(RoomItem(240, 240))
    quiet = w._run_code_check(show_summary=False)
    assert not any(i.element == "Span tables" for i in quiet.issues)
    w._est_ky_snow.setCurrentText("30 psf")
    loud = w._run_code_check(show_summary=False)
    notes = [i for i in loud.issues if i.element == "Span tables"]
    assert notes and notes[0].severity == "WARN"
    assert notes[0].required == SPAN_REQ, notes[0].required
    assert "20 psf snow" not in notes[0].required
    assert "40 psf live" not in notes[0].required
    assert "20 psf snow" not in notes[0].check
    assert "40 psf live" not in notes[0].check
    assert "2024 IRC R802.4" in notes[0].check
    assert "roof live" in notes[0].check
    assert "SP #2" in notes[0].check
    tbl = w._code_table
    found = False
    for r in range(tbl.rowCount()):
        item0 = tbl.item(r, 0)
        if item0 and "Span tables" in item0.text():
            assert tbl.item(r, 1).text() == SPAN_REQ
            assert tbl.item(r, 1).toolTip() == SPAN_REQ
            found = True
    assert found
    w.close()
    qapp.processEvents()
    print("test_cq_r9_span_tables_row_matches_corrected_rafter_table: PASS")


def test_cq_r9_preset_combo_uses_plain_names():
    qapp = app()
    from mainwindow import MainWindow

    w = MainWindow()
    qapp.processEvents()
    w._est_preset_cat.setCurrentIndex(0)
    w._est_preset_sel.setCurrentIndex(0)
    qapp.processEvents()
    name = w._est_preset_sel.currentText()
    assert name == "Front-indent house", name
    assert "116" not in name
    tip = w._est_preset_sel.itemData(0, Qt.ItemDataRole.ToolTipRole)
    assert tip and "116" in tip
    assert "56×41" in tip or "56x41" in tip.replace("×", "x")
    # Old combo labels still load (smoke and start-sheet helpers use them).
    assert w._load_preset_by_label("116×50 indent, 56×41 upper (4/12)")
    for i in range(w._est_preset_sel.count()):
        text = w._est_preset_sel.itemText(i)
        assert text
        assert not text[0].isdigit(), text
        assert "116" not in text
    w.close()
    qapp.processEvents()
    print("test_cq_r9_preset_combo_uses_plain_names: PASS")


def test_cq_r9_code_check_cells_have_full_text_tooltips():
    qapp = app()
    from mainwindow import MainWindow

    w = MainWindow()
    qapp.processEvents()
    tbl = w._code_table
    assert tbl.wordWrap() is True
    issues = [
        SimpleNamespace(
            element="Guard R312.1.1",
            location="Deck",
            required=GUARD_REQ,
            provided="none drawn",
            severity="ERROR",
        ),
        SimpleNamespace(
            element="Span tables",
            location="loads",
            required=SPAN_REQ,
            provided="snow 30 psf",
            severity="WARN",
        ),
    ]
    w._fill_code_table(issues)
    assert tbl.rowCount() == 2
    for r in range(tbl.rowCount()):
        for c in range(tbl.columnCount()):
            item = tbl.item(r, c)
            assert item is not None
            assert item.toolTip() == item.text()
            assert item.text()
    assert tbl.item(0, 1).text() == GUARD_REQ
    assert "55.5" in tbl.item(0, 1).toolTip()
    assert "above grade" in tbl.item(0, 1).toolTip()
    assert "…" not in tbl.item(0, 1).text()
    w.close()
    qapp.processEvents()
    print("test_cq_r9_code_check_cells_have_full_text_tooltips: PASS")


if __name__ == "__main__":
    test_cq_r9_span_tables_row_matches_corrected_rafter_table()
    test_cq_r9_preset_combo_uses_plain_names()
    test_cq_r9_code_check_cells_have_full_text_tooltips()
