"""Settings for prices, the labor rate, and local code numbers."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QDoubleSpinBox,
    QSpinBox, QTableWidget, QTableWidgetItem, QPushButton, QHeaderView,
    QAbstractItemView, QDialogButtonBox,
)
from PySide6.QtCore import Qt

from app_defaults import (
    DISCLAIMER, CODE_KEYS, load_defaults, save_defaults, defaults_path,
)


class SettingsDialog(QDialog):
    """Edit the numbers a buyer outside Kentucky needs to change.

    Span tables are not edited here. They stay the published IRC tables.
    """

    def __init__(self, parent=None, path=None, code: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle('Local prices and code')
        self.resize(720, 560)
        self._path = path or defaults_path()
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

        root.addWidget(QLabel(
            'Optional prices. A row matches the first material line whose '
            'description contains the text. Leave Unit blank to match any unit. '
            'Hours are for that line. They are not multiplied by the quantity.'
        ))
        self._prices = QTableWidget(0, 4)
        self._prices.setHorizontalHeaderLabels(
            ['Description contains', 'Unit', 'Unit price', 'Hours'])
        self._prices.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            self._prices.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.ResizeMode.ResizeToContents)
        self._prices.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._prices.verticalHeader().hide()
        self._prices.setMinimumHeight(160)
        for row in data.get('prices') or []:
            self._append_price_row(row)
        root.addWidget(self._prices, 1)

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
        self._prices.insertRow(index)
        self._prices.setItem(index, 0, QTableWidgetItem(str(row.get('match') or '')))
        self._prices.setItem(index, 1, QTableWidgetItem(str(row.get('unit') or '')))
        price = QTableWidgetItem(f"{float(row.get('price') or 0):.2f}")
        hours = QTableWidgetItem(f"{float(row.get('labor_hours') or 0):.2f}")
        for item in (price, hours):
            item.setTextAlignment(
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
        self._prices.setItem(index, 2, price)
        self._prices.setItem(index, 3, hours)

    def _remove_price_row(self):
        rows = sorted({item.row() for item in self._prices.selectedItems()}, reverse=True)
        # CP-UI-054: with no row picked, remove nothing (it used to drop the
        # last row).  The button is greyed out until a row is picked.
        for row in rows:
            self._prices.removeRow(row)

    def collected(self) -> dict:
        prices = []
        for row in range(self._prices.rowCount()):
            def cell(col: int, r=row) -> str:
                item = self._prices.item(r, col)
                return item.text().strip() if item else ''
            prices.append({
                'match': cell(0),
                'unit': cell(1),
                'price': cell(2) or '0',
                'labor_hours': cell(3) or '0',
            })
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
        self.save_to_disk()
        super().accept()
