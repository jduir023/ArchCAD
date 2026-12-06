"""int-r2: bolt dedupe, start-card IRC footings, owner material-list view."""
from tests._offscreen import app
from pathlib import Path
import math
import tempfile


def test_int_r2_anchor_bolts_for_plate_is_code_tables_copy():
    import code_tables
    import estimator
    # One function: QB's estimator import of CP's code_tables version.
    assert estimator.anchor_bolts_for_plate is code_tables.anchor_bolts_for_plate
    # Identical to max(2, ceil((L-2)/6)+1) for L in 2..60 (and the same as each other).
    for L in range(2, 61):
        want = max(2, math.ceil((L - 2) / 6) + 1)
        got_e = estimator.anchor_bolts_for_plate(L)
        got_c = code_tables.anchor_bolts_for_plate(L)
        assert got_e == got_c == want, (L, got_e, got_c, want)
    # Half-foot steps, and L<=0 stays 0.
    for i in range(4, 121):
        L = i / 2
        assert estimator.anchor_bolts_for_plate(L) == code_tables.anchor_bolts_for_plate(L)
    assert estimator.anchor_bolts_for_plate(0) == 0
    assert estimator.anchor_bolts_for_plate(-1) == 0
    print("test_int_r2_anchor_bolts_for_plate_is_code_tables_copy: PASS")


def test_int_r2_start_card_uses_deck_footing_dia_in():
    from code_tables import deck_footing_dia_in, KY_DEFAULTS, min_footing_dia
    from mainwindow import _P_deck
    import inspect
    src = inspect.getsource(_P_deck)
    assert "deck_footing_dia_in" in src
    assert "min_footing_dia" not in src
    assert "FOOTING_DIA_BY_TRIB" not in src or "not" in src.lower()

    load = max(float(KY_DEFAULTS.get("deck_live_psf") or 40),
               float(KY_DEFAULTS.get("ground_snow_psf") or 0))
    soil = float(KY_DEFAULTS.get("soil_bearing_psf") or 1500)
    for w, l in ((12, 12), (12, 16), (12, 20), (14, 24), (16, 20)):
        trib = (w / 2.0) * 8.0
        raw = deck_footing_dia_in(trib, load, soil)
        want = int(math.ceil(raw - 1e-9))
        p = _P_deck(w, l)
        assert p["footing_dia_in"] == want, (w, l, p["footing_dia_in"], want, raw)
        assert f'Ø{want}"' in p["_desc"], p["_desc"]
        # Must not clip down to the old combo max of 16" or min_footing_dia.
        old = min_footing_dia(trib)
        if want > 16:
            assert p["footing_dia_in"] > 16
        if want != old:
            assert p["footing_dia_in"] != old or want == old
    print("test_int_r2_start_card_uses_deck_footing_dia_in: PASS")


def test_int_r2_materials_view_export_uses_owner_list():
    qapp = app()
    from mainwindow import MainWindow
    from estimator import render_material_list
    from items import RoomItem

    w = MainWindow()
    qapp.processEvents()
    tabs = w._est_mat_tabs
    assert tabs.tabText(0) == "List"
    assert tabs.tabText(1) == "Detailed"
    assert w._est_table.columnCount() == 4
    assert [w._est_table.horizontalHeaderItem(i).text()
            for i in range(4)] == ["Description", "Qty", "Unit", "Notes"]
    assert w._est_export_csv_btn.text() == "Export detailed CSV"
    assert w._est_export_list_btn.text() == "Export list"
    assert w._est_print_list_btn.text() == "Print list"

    room = RoomItem(240, 288)
    room.setPos(0, 0)
    w._canvas.scene().addItem(room)
    w._act_calculate_materials()
    qapp.processEvents()
    report = w._estimator_report
    assert report is not None
    assert report.list_style, "Calculate should set list_style"
    rendered = render_material_list(report)
    shown = w._est_list_view.toPlainText()
    assert shown.strip()
    # Section headers in build order, notes, display lines.
    first_secs = []
    for sec, note, lines in report.list_sections():
        first_secs.append(sec)
        header = f"{sec} ({note})" if note else sec
        assert header in shown, header
        if lines:
            assert lines[0].display in shown, lines[0].display
        if len(first_secs) >= 4:
            break
    assert rendered.strip() in shown
    # Typical owner-format display lines.
    body = shown
    assert any(tok in body for tok in (" treated", "@", "x")), body[:500]

    # Default tab is List.
    assert tabs.currentIndex() == 0

    # Detailed table still has the old category rows.
    tabs.setCurrentIndex(1)
    qapp.processEvents()
    assert w._est_table.rowCount() > 0

    with tempfile.TemporaryDirectory() as td:
        list_path = str(Path(td) / "list.txt")
        csv_path = str(Path(td) / "detailed.csv")
        w._est_write_owner_list(list_path)
        w._est_write_detailed_csv(csv_path)
        list_txt = Path(list_path).read_text(encoding="utf-8")
        csv_txt = Path(csv_path).read_text(encoding="utf-8-sig")  # B2: CSV has a BOM (CP-UI-044)
        assert first_secs[0] in list_txt
        # Job blurb may lead; the body is the owner-format list.
        assert render_material_list(report).strip() in list_txt
        # Old detailed export stays reachable and keeps the CSV header.
        header = next(line for line in csv_txt.splitlines()
                      if line.startswith("Category,Description"))
        assert header.startswith("Category,Description,Qty,Unit")

    # Copy list / Print list use this helper (store check is on the buttons).
    copied = w._est_owner_list_text(apply_filter=False)
    assert render_material_list(report).strip() in copied

    w.close()
    qapp.processEvents()
    print("test_int_r2_materials_view_export_uses_owner_list: PASS")


if __name__ == "__main__":
    test_int_r2_anchor_bolts_for_plate_is_code_tables_copy()
    test_int_r2_start_card_uses_deck_footing_dia_in()
    test_int_r2_materials_view_export_uses_owner_list()
