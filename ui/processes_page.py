"""Process monitoring page with search, CPU/RAM/GPU sorting, and details inspector."""

from __future__ import annotations

import time
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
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

from core.models import ProcessInfo
from ui.components.metric_card import TitanCard
from ui.formatters import fmt_bytes


class _NumericTableItem(QTableWidgetItem):
    """QTableWidgetItem that sorts numerically by UserRole value."""

    def __init__(self, text: str, sort_val: float) -> None:
        super().__init__(text)
        self.setData(Qt.ItemDataRole.UserRole, float(sort_val))

    def __lt__(self, other: QTableWidgetItem) -> bool:
        v1 = self.data(Qt.ItemDataRole.UserRole)
        v2 = other.data(Qt.ItemDataRole.UserRole)
        if v1 is not None and v2 is not None:
            return float(v1) < float(v2)
        return super().__lt__(other)


class ProcessesPage(QWidget):
    """Read-only live process monitor with CPU, RAM, and GPU telemetry."""

    refresh_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._all_procs: List[ProcessInfo] = []
        self._sort_key = "cpu"  # "cpu", "ram", "gpu"
        self._selected_pid: Optional[int] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Controls card
        ctrl_card = TitanCard("PROCESS MONITOR", "Read-Only Live Process Telemetry")
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by process name, PID, user, or command...")
        self.search_input.textChanged.connect(self._render_table)
        ctrl_row.addWidget(self.search_input, 1)

        self.btn_sort_cpu = QPushButton("Sort: CPU")
        self.btn_sort_ram = QPushButton("Sort: RAM")
        self.btn_sort_gpu = QPushButton("Sort: GPU")
        self.btn_refresh = QPushButton("Refresh")
        self.btn_refresh.setProperty("class", "PrimaryBtn")

        self.btn_sort_cpu.clicked.connect(lambda: self._set_sort("cpu"))
        self.btn_sort_ram.clicked.connect(lambda: self._set_sort("ram"))
        self.btn_sort_gpu.clicked.connect(lambda: self._set_sort("gpu"))
        self.btn_refresh.clicked.connect(self.refresh_requested.emit)

        for b in (self.btn_sort_cpu, self.btn_sort_ram, self.btn_sort_gpu, self.btn_refresh):
            ctrl_row.addWidget(b)

        self.count_badge = QLabel("0 processes")
        self.count_badge.setProperty("class", "StatusBadge")
        ctrl_row.addWidget(self.count_badge)

        ctrl_card.root_layout.addLayout(ctrl_row)
        layout.addWidget(ctrl_card)

        # Table
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels([
            "PID", "Name", "User", "Status", "CPU %", "RAM", "RAM %", "GPU %", "GPU Mem"
        ])
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setSortingEnabled(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col in (0, 2, 3, 4, 5, 6, 7, 8):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        layout.addWidget(self.table, 1)

        # Details card
        self.details_card = TitanCard("SELECTED PROCESS DETAILS")
        self.details_lbl = QLabel("Select a process row above to inspect threads, start time, and full command line.")
        self.details_lbl.setProperty("class", "MutedLabel")
        self.details_lbl.setWordWrap(True)
        self.details_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.details_card.root_layout.addWidget(self.details_lbl)
        layout.addWidget(self.details_card)

    def _set_sort(self, key: str) -> None:
        self._sort_key = key
        self._render_table()

    def update_processes(self, procs: List[ProcessInfo]) -> None:
        self._all_procs = procs
        self._render_table()

    def _render_table(self) -> None:
        q = self.search_input.text().strip().lower()
        filtered = [
            p for p in self._all_procs
            if not q
            or q in p.name.lower()
            or q in str(p.pid)
            or q in p.username.lower()
            or q in p.cmdline.lower()
        ]

        if self._sort_key == "ram":
            filtered.sort(key=lambda p: p.memory_bytes, reverse=True)
        elif self._sort_key == "gpu":
            filtered.sort(
                key=lambda p: (
                    p.gpu_pct if p.gpu_pct is not None else -1.0,
                    p.gpu_memory_bytes if p.gpu_memory_bytes is not None else -1,
                ),
                reverse=True,
            )
        else:
            filtered.sort(key=lambda p: (p.cpu_pct, p.memory_bytes), reverse=True)

        self.count_badge.setText(f"{len(filtered)} / {len(self._all_procs)} processes")

        self.table.setRowCount(len(filtered))
        restore_row = -1
        for row_idx, p in enumerate(filtered):
            if p.pid == self._selected_pid:
                restore_row = row_idx
            items = [
                _NumericTableItem(str(p.pid), p.pid),
                QTableWidgetItem(p.name),
                QTableWidgetItem(p.username),
                QTableWidgetItem(p.status),
                _NumericTableItem(f"{p.cpu_pct:.1f}%", p.cpu_pct),
                _NumericTableItem(fmt_bytes(p.memory_bytes), p.memory_bytes),
                _NumericTableItem(f"{p.memory_pct:.1f}%", p.memory_pct),
                _NumericTableItem(
                    f"{p.gpu_pct:.1f}%" if p.gpu_pct is not None else "N/A",
                    p.gpu_pct if p.gpu_pct is not None else -1.0,
                ),
                _NumericTableItem(
                    fmt_bytes(p.gpu_memory_bytes) if p.gpu_memory_bytes is not None else "N/A",
                    p.gpu_memory_bytes if p.gpu_memory_bytes is not None else -1,
                ),
            ]
            for col_idx, item in enumerate(items):
                if col_idx in (0, 4, 5, 6, 7, 8):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row_idx, col_idx, item)

        if restore_row >= 0:
            self.table.selectRow(restore_row)

    def _on_selection_changed(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        pid_item = self.table.item(rows[0].row(), 0)
        if not pid_item:
            return
        pid = int(pid_item.text())
        self._selected_pid = pid
        proc = next((p for p in self._all_procs if p.pid == pid), None)
        if not proc:
            return
        started = (
            time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(proc.create_time))
            if proc.create_time > 0 else "N/A"
        )
        gpu_str = (
            f"{fmt_bytes(proc.gpu_memory_bytes)}" if proc.gpu_memory_bytes is not None else "N/A"
        )
        self.details_lbl.setText(
            f"PID: {proc.pid}  |  Name: {proc.name}  |  User: {proc.username}  |  "
            f"Status: {proc.status}  |  Threads: {proc.num_threads}  |  Started: {started}  |  "
            f"GPU Mem: {gpu_str}\nCommand: {proc.cmdline}"
        )
