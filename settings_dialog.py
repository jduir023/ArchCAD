"""Settings for prices, the labor rate, and local code numbers."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QDoubleSpinBox,
    QSpinBox, QTableWidget, QTableWidgetItem, QPushButton, QHeaderView,
    QAbstractItemView, QDialogButtonBox, QComboBox,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor

from app_defaults import (
    DISCLAIMER, CODE_KEYS, load_defaults, save_defaults, defaults_path,
    parse_money, parse_number, price_row_errors, count_matches,
)

# Columns of the price table.
COL_MATCH, COL_UNIT, COL_PRICE, COL_HOURS, COL_PER, COL_COUNT = range(6)
_HOURS_PER_LABELS = (('line', 'per line'), ('unit', 'per unit'))
_BAD_CELL = QColor('#7a2828')


class SettingsDialog(QDialog):
    """Edit the numbers a buyer outside Kentucky needs to change.

    Span tables are not edited here. They stay the published IRC tables.
    """

    def __init__(self, parent=None, path=None, code: dict | None = None,
                 lines=None):
        """lines: material lines of the current estimate, if any, so each
        price row shows how many lines it prices (CP-UI-018)."""
        super().__init__(parent)
        self.setWindowTitle('Local prices and code')
        self.resize(760, 560)
        self._path = path or defaults_path()
        self._lines = list(lines or [])
        data = load_defaults(self._path)
        if code:
            for key in CODE_KEYS:
                if key in code:
                    data['code'][key] = int(round(float(code[key])))
        self._build(data)

    def _spin_int(self, value: int, low: int, high: int, suffix: str) -> QSpinBox:
        box = QSpinBox()
        box.setRange(low, high)
        box.setValue(int(value))
        box.setSuffix(suffix)
        return box

    def _build(self, data: dict):
        code = data['code']
        root = QVBoxLayout(self)
        intro = QLabel(
            'These numbers are saved on this computer. '
            'They start as the Kentucky figures already used by the estimate. '
            'The span tables stay the published IRC tables. '
            'If snow, live load, or dead load is different, the code check says so.'
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        form = QFormLayout()
        self._snow = self._spin_int(code['ground_snow_psf'], 0, 200, ' psf')
        self._frost = self._spin_int(code['frost_depth_in'], 0, 96, ' in')
        self._floor_live = self._spin_int(code['floor_live_psf'], 0, 200, ' psf')
        self._deck_live = self._spin_int(code['deck_live_psf'], 0, 200, ' psf')
        self._dead = self._spin_int(code['dead_load_psf'], 0, 100, ' psf')
        self._soil = self._spin_int(code['soil_bearing_psf'], 100, 20000, ' psf')
        form.addRow('Ground snow', self._snow)
        form.addRow('Frost depth', self._frost)
        form.addRow('Floor live load', self._floor_live)
        form.addRow('Deck live load', self._deck_live)
        form.addRow('Dead load', self._dead)
        form.addRow('Soil bearing', self._soil)
        self._labor = QDoubleSpinBox()
        self._labor.setRange(0, 500)
        self._labor.setDecimals(2)
        self._labor.setPrefix('$')
        self._labor.setSuffix(' / hr')
        self._labor.setValue(float(data.get('labor_rate') or 0))
        form.addRow('Labor rate', self._labor)
        root.addLayout(form)

        help_text = QLabel(
            'Optional prices. A row prices every material line whose description '
            'has its words as whole words ("stud" prices "2x4 stud" and "studs", '
            'not "2x4x8"). End with * to match the start of a word ("2x*" prices '
            '2x4, 2x6, 2x10), or start with = to match one whole description. '
            'When several rows match a line, the most specific row wins. '
            'Leave Unit blank to match any unit. Prices may be typed as 6.25, '
            '$6.25 or 1,250.00. Hours are per line unless set to per unit.'
        )
        help_text.setWordWrap(True)
        root.addWidget(help_text)
        self._prices = QTableWidget(0, 6)
        self._prices.setHorizontalHeaderLabels(
            ['Description has', 'Unit', 'Unit price', 'Hours', 'Hours are',
             'Lines priced'])
        self._prices.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3, 4, 5):
            self._prices.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents)
        self._prices.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._prices.verticalHeader().hide()
        self._prices.setMinimumHeight(160)
        for row in data.get('prices') or []:
            self._append_price_row(row)
        self._prices.itemChanged.connect(self._on_price_item_changed)
        self._refresh_match_counts()
        root.addWidget(self._prices, 1)
        self._error = QLabel('')
        self._error.setWordWrap(True)
        self._error.setStyleSheet('color: #ff8080;')
        self._error.hide()
        root.addWidget(self._error)

        buttons = QHBoxLayout()
        add_btn = QPushButton('Add price')
        remove_btn = QPushButton('Remove price')
        add_btn.clicked.connect(lambda: self._append_price_row({}))
        remove_btn.clicked.connect(self._remove_price_row)
        self._remove_btn = remove_btn
        remove_btn.setEnabled(False)
        self._prices.itemSelectionChanged.connect(
            lambda: remove_btn.setEnabled(bool(self._prices.selectedItems())))
        buttons.addWidget(add_btn)
        buttons.addWidget(remove_btn)
        buttons.addStretch(1)
        root.addLayout(buttons)

        note = QLabel(DISCLAIMER)
        note.setWordWrap(True)
        root.addWidget(note)

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        root.addWidget(box)

    def _append_price_row(self, row: dict):
        index = self._prices.rowCount()
        blocked = self._prices.blockSignals(True)
        try:
            self._prices.insertRow(index)
            self._prices.setItem(index, COL_MATCH, QTableWidgetItem(str(row.get('match') or '')))
            self._prices.setItem(index, COL_UNIT, QTableWidgetItem(str(row.get('unit') or '')))
            price = QTableWidgetItem(f"{float(row.get('price') or 0):.2f}")
            hours = QTableWidgetItem(f"{float(row.get('labor_hours') or 0):.2f}")
            for item in (price, hours):
                item.setTextAlignment(
                    int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
            self._prices.setItem(index, COL_PRICE, price)
            self._prices.setItem(index, COL_HOURS, hours)
            per = QComboBox()
            for key, label in _HOURS_PER_LABELS:
                per.addItem(label, key)
            per.setCurrentIndex(1 if str(row.get('hours_per') or '') == 'unit' else 0)
            self._prices.setCellWidget(index, COL_PER, per)
            count = QTableWidgetItem('')
            count.setFlags(Qt.ItemFlag.ItemIsEnabled)
            count.setTextAlignment(
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
            self._prices.setItem(index, COL_COUNT, count)
        finally:
            self._prices.blockSignals(blocked)
        self._refresh_match_counts()

    def _on_price_item_changed(self, item):
        if item is not None and item.column() in (COL_MATCH, COL_UNIT):
            self._refresh_match_counts()
        if item is not None and item.column() in (COL_PRICE, COL_HOURS):
            self._mark_cell(item)

    def _mark_cell(self, item) -> bool:
        """Tint a price/hours cell that does not read as a number."""
        text = item.text()
        try:
            parse_number(text, money=item.column() == COL_PRICE)
            ok = True
        except ValueError:
            ok = False
        blocked = self._prices.blockSignals(True)
        try:
            item.setBackground(QBrush() if ok else QBrush(_BAD_CELL))
        finally:
            self._prices.blockSignals(blocked)
        return ok

    def _refresh_match_counts(self):
        """'Lines priced' per row against the current estimate."""
        if not hasattr(self, '_prices'):
            return
        rows = self._rows(strict=False)
        counts = count_matches(rows, self._lines) if self._lines else None
        blocked = self._prices.blockSignals(True)
        try:
            for r in range(self._prices.rowCount()):
                item = self._prices.item(r, COL_COUNT)
                if item is None:
                    continue
                item.setText('' if counts is None else str(counts[r]))
                item.setToolTip('' if counts is None else
                                'Material lines in the current estimate that this row prices.')
        finally:
            self._prices.blockSignals(blocked)

    def _remove_price_row(self):
        rows = sorted({item.row() for item in self._prices.selectedItems()}, reverse=True)
        # CP-UI-054: with no row picked, remove nothing (it used to drop the
        # last row).  The button is greyed out until a row is picked.
        for row in rows:
            self._prices.removeRow(row)

    def _rows(self, strict: bool = True) -> list[dict]:
        """Table rows as dicts. strict=False reads bad numbers as 0 (counts only)."""
        prices = []
        for row in range(self._prices.rowCount()):
            def cell(col: int, r=row) -> str:
                item = self._prices.item(r, col)
                return item.text().strip() if item else ''
            per = self._prices.cellWidget(row, COL_PER)
            price, hours = cell(COL_PRICE) or '0', cell(COL_HOURS) or '0'
            if not strict:
                try:
                    price = parse_money(price)
                except ValueError:
                    price = 0.0
                try:
                    hours = parse_number(hours, money=False)
                except ValueError:
                    hours = 0.0
            prices.append({
                'match': cell(COL_MATCH),
                'unit': cell(COL_UNIT),
                'price': price,
                'labor_hours': hours,
                'hours_per': (per.currentData() if per is not None else 'line') or 'line',
            })
        return prices

    def validation_errors(self) -> list[str]:
        """Bad price rows as sentences; also tints the bad cells."""
        for r in range(self._prices.rowCount()):
            for col in (COL_PRICE, COL_HOURS):
                item = self._prices.item(r, col)
                if item is not None:
                    self._mark_cell(item)
        return price_row_errors(self._rows())

    def _focus_first_bad_cell(self):
        for r in range(self._prices.rowCount()):
            for col in (COL_MATCH, COL_PRICE, COL_HOURS):
                item = self._prices.item(r, col)
                if item is None:
                    continue
                bad = (col == COL_MATCH and not item.text().strip()
                       and price_row_errors([self._rows()[r]]))
                if col != COL_MATCH:
                    try:
                        parse_number(item.text(), money=col == COL_PRICE)
                    except ValueError:
                        bad = True
                if bad:
                    self._prices.setCurrentCell(r, col)
                    return

    def collected(self) -> dict:
        prices = self._rows()
        return {
            'code': {
                'ground_snow_psf': self._snow.value(),
                'frost_depth_in': self._frost.value(),
                'floor_live_psf': self._floor_live.value(),
                'deck_live_psf': self._deck_live.value(),
                'dead_load_psf': self._dead.value(),
                'soil_bearing_psf': self._soil.value(),
            },
            'labor_rate': self._labor.value(),
            'prices': prices,
        }

    def save_to_disk(self):
        save_defaults(self.collected(), self._path)

    def accept(self):
        errors = self.validation_errors()
        if errors:
            # Never save a typo as $0 (CP-UI-004 / CP-UI-037): say what is
            # wrong, keep the dialog open, keep what was typed.
            self._error.setText('Not saved. Fix the marked price rows:\n' + '\n'.join(errors))
            self._error.show()
            self._focus_first_bad_cell()
            return
        self._error.hide()
        self.save_to_disk()
        super().accept()
