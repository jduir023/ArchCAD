"""FAIL 5 + FAIL 8 footer: Results and Code Check panels stay reachable."""
from tests._offscreen import app
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QTableWidgetItem, QScrollArea


class _Line:
    def __init__(self, category):
        self.category = category


class _Report:
    def __init__(self, cats):
        self.lines = [_Line(c) for c in cats]

    def categories(self):
        return [l.category for l in self.lines]


def _in_view(scroll: QScrollArea, widget) -> bool:
    scroll.ensureWidgetVisible(widget, 8, 8)
    vp = scroll.viewport()
    top = widget.mapTo(vp, widget.rect().topLeft())
    bot = widget.mapTo(vp, widget.rect().bottomRight())
    vis = vp.rect().adjusted(-2, -2, 2, 2)
    return vis.intersects(QRect(top, bot))


def _check_at_size(w, qapp, width, height):
    w.resize(width, height)
    w.show()
    w._estimator_dock.show()
    w._estimator_dock.raise_()
    w._est_show_page('results')
    qapp.processEvents()

    cats = [f'Category {i}' for i in range(16)]
    w._estimator_report = _Report(cats)
    w._est_cat_combo.blockSignals(True)
    w._est_cat_combo.clear()
    w._est_cat_combo.addItems(['All'] + cats)
    w._est_cat_combo.blockSignals(False)
    w._est_rebuild_result_chips()
    w._est_table.setRowCount(12)
    for r in range(12):
        w._est_table.setItem(r, 0, QTableWidgetItem(f'row {r}'))
    w._code_table.setRowCount(12)
    for r in range(12):
        w._code_table.setItem(r, 0, QTableWidgetItem(f'code {r}'))
    qapp.processEvents()

    assert w._est_chip_scroll.maximumHeight() <= 80
    w._est_show_results_view('materials')
    qapp.processEvents()
    assert _in_view(w._est_mat_scroll, w._est_table), f'table hidden at {width}x{height}'
    assert _in_view(w._est_mat_scroll, w._est_copy_btn), f'Copy list hidden at {width}x{height}'
    assert _in_view(w._est_mat_scroll, w._est_export_csv_btn), f'Export CSV hidden at {width}x{height}'

    w._est_show_results_view('code')
    qapp.processEvents()
    assert _in_view(w._est_code_scroll, w._code_table), f'code table hidden at {width}x{height}'
    assert _in_view(w._est_code_scroll, w._est_auto_draw_btn), f'Auto-draw hidden at {width}x{height}'
    assert _in_view(w._est_code_scroll, w._est_export_code_csv_btn), f'Export code CSV hidden at {width}x{height}'


def test_fail5_results_and_code_footer_reachable():
    qapp = app()
    from mainwindow import MainWindow
    w = MainWindow()
    _check_at_size(w, qapp, 1280, 720)
    _check_at_size(w, qapp, 1920, 1080)
    w.close()
    qapp.processEvents()
    print('test_fail5_results_and_code_footer_reachable: PASS')


if __name__ == '__main__':
    test_fail5_results_and_code_footer_reachable()
