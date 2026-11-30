"""FAIL 10: File > New clears estimator/code tables, chips, and caches."""
from tests._offscreen import app
from PySide6.QtWidgets import QMessageBox, QTableWidgetItem, QPushButton


class _Line:
    def __init__(self, category='Lumber'):
        self.category = category


class _Report:
    def __init__(self):
        self.lines = [_Line('Lumber'), _Line('Fasteners')]

    def categories(self):
        return ['Lumber', 'Fasteners']


def test_fail10_file_new_clears_results():
    qapp = app()
    from mainwindow import MainWindow

    w = MainWindow()
    qapp.processEvents()
    w._estimator_report = _Report()
    w._code_report = object()
    w._est_job_text = 'cached job'
    w._est_job.setText('cached job')
    w._est_table.setRowCount(4)
    w._est_table.setItem(0, 0, QTableWidgetItem('studs'))
    w._code_table.setRowCount(3)
    w._code_table.setItem(0, 0, QTableWidgetItem('egress'))
    w._est_cat_combo.blockSignals(True)
    w._est_cat_combo.clear()
    w._est_cat_combo.addItems(['All', 'Lumber', 'Fasteners'])
    w._est_cat_combo.blockSignals(False)
    w._est_rebuild_result_chips()
    qapp.processEvents()
    assert w._est_table.rowCount() == 4
    assert w._code_table.rowCount() == 3
    chip_count = sum(
        1 for i in range(w._est_chip_lay.count())
        if isinstance(w._est_chip_lay.itemAt(i).widget(), QPushButton)
    )
    assert chip_count >= 2
    assert w._estimator_report is not None

    orig = QMessageBox.question
    QMessageBox.question = staticmethod(
        lambda *a, **k: QMessageBox.StandardButton.Yes)
    try:
        w._act_new()
        qapp.processEvents()
    finally:
        QMessageBox.question = orig

    assert w._estimator_report is None
    assert w._code_report is None
    assert w._est_table.rowCount() == 0
    assert w._code_table.rowCount() == 0
    assert w._est_job_text == ''
    assert w._est_job.text() == ''
    # Chips rebuilt from an empty report (All only, no counts)
    texts = []
    for i in range(w._est_chip_lay.count()):
        wid = w._est_chip_lay.itemAt(i).widget()
        if wid is not None:
            texts.append(wid.text())
    assert texts == ['All'] or (len(texts) == 1 and texts[0].startswith('All'))
    w.close()
    qapp.processEvents()
    print('test_fail10_file_new_clears_results: PASS')


if __name__ == '__main__':
    test_fail10_file_new_clears_results()
