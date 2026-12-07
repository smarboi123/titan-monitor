"""Categorized Sensor Explorer page listing all discovered hardware sensors."""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.config import AppSettings
from core.models import SensorReading
from core.sensor_manager import SENSOR_CATEGORIES
from ui.components.metric_card import TitanCard


class SensorsPage(QWidget):
    """Advanced Sensor Explorer organized by hardware category."""

    reset_minmax_requested = Signal()

    def __init__(self, settings: AppSettings, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._readings: List[SensorReading] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        ctrl_card = TitanCard("SENSOR EXPLORER", "All Detected Linux Hardware & Thermal Sensors")
        row = QHBoxLayout()
        row.setSpacing(8)

        self.cat_combo = QComboBox()
        self.cat_combo.addItem("All Categories")
        for cat in SENSOR_CATEGORIES:
            self.cat_combo.addItem(cat)
        self.cat_combo.currentIndexChanged.connect(self._render)
        row.addWidget(self.cat_combo)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter sensors by name or chip...")
        self.search_input.textChanged.connect(self._render)
        row.addWidget(self.search_input, 1)

        self.btn_reset = QPushButton("Reset Min / Max")
        self.btn_reset.clicked.connect(self.reset_minmax_requested.emit)
        row.addWidget(self.btn_reset)

        self.count_badge = QLabel("0 sensors")
        self.count_badge.setProperty("class", "StatusBadge")
        row.addWidget(self.count_badge)

        ctrl_card.root_layout.addLayout(row)
        layout.addWidget(ctrl_card)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "Category", "Sensor Name", "Chip / Source", "Current", "Minimum", "Maximum", "Availability"
        ])
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col in (0, 2, 3, 4, 5, 6):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table, 1)

    def apply_settings(self, settings: AppSettings) -> None:
        self.settings = settings
        self._render()

    def update_sensors(self, readings: List[SensorReading]) -> None:
        self._readings = readings
        self._render()

    def _fmt_sensor_val(self, val: Optional[float], unit: str) -> str:
        if val is None:
            return "N/A"
        if unit == "°C":
            return self.settings.format_temp(val, precision=1)
        if unit == "RPM":
            return f"{val:.0f} RPM"
        if unit == "V":
            return f"{val:.3f} V"
        if unit == "W":
            return f"{val:.2f} W"
        if unit == "MHz":
            return f"{val:.0f} MHz"
        return f"{val:.2f} {unit}"

    def _render(self) -> None:
        cat_filter = self.cat_combo.currentText()
        q = self.search_input.text().strip().lower()

        filtered = [
            r for r in self._readings
            if (cat_filter == "All Categories" or r.category == cat_filter)
            and (not q or q in r.name.lower() or q in r.chip.lower() or q in r.category.lower())
        ]
        self.count_badge.setText(f"{len(filtered)} sensors")
        self.table.setRowCount(len(filtered))

        for row_idx, r in enumerate(filtered):
            avail_txt = "Available" if r.available else f"Unavailable ({r.note or 'No access'})"
            vals = [
                r.category,
                r.name,
                f"{r.chip} ({r.source})",
                self._fmt_sensor_val(r.current, r.unit),
                self._fmt_sensor_val(r.minimum, r.unit),
                self._fmt_sensor_val(r.maximum, r.unit),
                avail_txt,
            ]
            for col_idx, txt in enumerate(vals):
                item = QTableWidgetItem(txt)
                if col_idx in (3, 4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if r.note:
                    item.setToolTip(r.note)
                self.table.setItem(row_idx, col_idx, item)
