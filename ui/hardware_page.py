"""Advanced Hardware Information page (CPU, GPUs, Motherboard, OS, Storage)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.models import HardwareField
from core.system_info import SystemHardwareReport, SystemInfoCollector
from ui.components.metric_card import MetricRow, TitanCard
from ui.formatters import fmt_bytes


class HardwarePage(QScrollArea):
    """Comprehensive static & semi-static hardware specifications page."""

    def __init__(self, collector: SystemInfoCollector, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.collector = collector

        root = QWidget()
        self.setWidget(root)
        self.main_layout = QVBoxLayout(root)
        self.main_layout.setContentsMargins(16, 16, 16, 16)
        self.main_layout.setSpacing(12)

        hdr = QHBoxLayout()
        title = QLabel("HARDWARE SPECIFICATIONS")
        title.setProperty("class", "CardTitle")
        hdr.addWidget(title)
        hdr.addStretch()
        self.btn_refresh = QPushButton("Rescan Hardware Info")
        self.btn_refresh.clicked.connect(self.reload)
        hdr.addWidget(self.btn_refresh)
        self.main_layout.addLayout(hdr)

        self.tabs = QTabWidget()
        self.main_layout.addWidget(self.tabs, 1)

        self.cpu_tab = QWidget()
        self.gpu_tab = QWidget()
        self.sys_tab = QWidget()
        self.tabs.addTab(self.cpu_tab, "Processor (CPU)")
        self.tabs.addTab(self.gpu_tab, "Graphics (GPU)")
        self.tabs.addTab(self.sys_tab, "Motherboard, OS & Storage")

        self.reload()

    def reload(self) -> None:
        report = self.collector.collect()
        self._populate_cpu(report)
        self._populate_gpus(report)
        self._populate_system(report)

    @staticmethod
    def _clear_layout(widget: QWidget) -> QVBoxLayout:
        old = widget.layout()
        if old is not None:
            while old.count():
                item = old.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            QWidget().setLayout(old)
        lay = QVBoxLayout(widget)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)
        return lay

    @staticmethod
    def _render_field_row(f: HardwareField) -> MetricRow:
        row = MetricRow(f.label)
        if f.status == "available" and f.value:
            row.set_value(f.value, f.reason)
        elif f.status == "unsupported":
            row.set_value("Unsupported on this hardware", f.reason)
        else:
            msg = f"Unavailable ({f.reason})" if f.reason else "Unavailable"
            row.set_value(msg, f.reason)
        return row

    def _populate_cpu(self, report: SystemHardwareReport) -> None:
        lay = self._clear_layout(self.cpu_tab)
        card = TitanCard("CPU IDENTIFICATION, TOPOLOGY & SCALING")
        for f in report.cpu_fields:
            card.root_layout.addWidget(self._render_field_row(f))
        lay.addWidget(card)

        flags_card = TitanCard("SUPPORTED INSTRUCTION SETS & CPU FLAGS", f"{len(report.cpu_flags)} flags")
        flags_lbl = QLabel("  ".join(report.cpu_flags) if report.cpu_flags else "Unavailable")
        flags_lbl.setWordWrap(True)
        flags_lbl.setProperty("class", "MutedLabel")
        flags_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        flags_card.root_layout.addWidget(flags_lbl)
        lay.addWidget(flags_card)
        lay.addStretch()

    def _populate_gpus(self, report: SystemHardwareReport) -> None:
        lay = self._clear_layout(self.gpu_tab)
        if not report.gpus:
            card = TitanCard("GRAPHICS ADAPTERS")
            card.root_layout.addWidget(QLabel("No hardware GPU detected via DRM or NVML."))
            lay.addWidget(card)
            lay.addStretch()
            return

        for g in report.gpus:
            card = TitanCard(f"GPU {g.index}: {g.name}")
            for f in g.fields:
                card.root_layout.addWidget(self._render_field_row(f))
            lay.addWidget(card)
        lay.addStretch()

    def _populate_system(self, report: SystemHardwareReport) -> None:
        lay = self._clear_layout(self.sys_tab)
        sys_card = TitanCard("MOTHERBOARD, BIOS/UEFI & OPERATING SYSTEM")
        for f in report.system_fields:
            sys_card.root_layout.addWidget(self._render_field_row(f))
        lay.addWidget(sys_card)

        stor_card = TitanCard("STORAGE DEVICES", f"{len(report.storage_devices)} detected")
        if not report.storage_devices:
            stor_card.root_layout.addWidget(QLabel("No physical disks detected via lsblk."))
        else:
            grid = QGridLayout()
            grid.setSpacing(6)
            for idx, d in enumerate(report.storage_devices):
                row = MetricRow(f"{d.name} — {d.model}")
                row.set_value(f"{fmt_bytes(d.size_bytes)}  ({d.media_type} / {d.transport})")
                grid.addWidget(row, idx, 0)
            stor_card.root_layout.addLayout(grid)
        lay.addWidget(stor_card)
        lay.addStretch()
