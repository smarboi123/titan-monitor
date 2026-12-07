"""Dedicated RAM & Swap memory monitoring page."""

from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from core.config import AppSettings
from core.history_buffer import HistoryBuffer
from core.models import TelemetrySnapshot
from themes import ThemePalette
from ui.components.circular_gauge import CircularGauge
from ui.components.core_bar import AnimatedBarCanvas
from ui.components.live_graph import LiveGraphWidget
from ui.components.metric_card import MetricRow, TitanCard
from ui.formatters import fmt_bytes


class MemoryPage(QScrollArea):
    """Detailed system RAM, cache/buffers, swap, and live RAM history page."""

    def __init__(self, settings: AppSettings, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.settings = settings

        root = QWidget()
        self.setWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        top = QGridLayout()
        top.setSpacing(14)
        layout.addLayout(top)

        self.ram_card = TitanCard("SYSTEM MEMORY (RAM)")
        h = QHBoxLayout()
        self.ram_gauge = CircularGauge("RAM", "%", 100.0)
        self.ram_gauge.setFixedSize(190, 190)
        h.addWidget(self.ram_gauge, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        self.ram_rows: Dict[str, MetricRow] = {
            "total": MetricRow("Total Physical RAM"),
            "used": MetricRow("Used RAM"),
            "avail": MetricRow("Available RAM"),
            "free": MetricRow("Free RAM"),
            "cached": MetricRow("Page Cache"),
            "buffers": MetricRow("Kernel Buffers"),
            "type": MetricRow("Memory Type"),
            "freq": MetricRow("Memory Frequency"),
        }
        for r in self.ram_rows.values():
            col.addWidget(r)
        h.addLayout(col, 1)
        self.ram_card.root_layout.addLayout(h)
        top.addWidget(self.ram_card, 0, 0)

        self.swap_card = TitanCard("SWAP & MEMORY PRESSURE")
        self.swap_bar = AnimatedBarCanvas()
        self.swap_card.root_layout.addWidget(QLabel("Swap Utilization"))
        self.swap_card.root_layout.addWidget(self.swap_bar)
        self.swap_rows: Dict[str, MetricRow] = {
            "swap_total": MetricRow("Total Swap"),
            "swap_used": MetricRow("Used Swap"),
            "swap_free": MetricRow("Free Swap"),
            "swap_pct": MetricRow("Swap Utilization"),
            "pressure": MetricRow("Memory Pressure State"),
        }
        for r in self.swap_rows.values():
            self.swap_card.root_layout.addWidget(r)
        self.swap_card.root_layout.addStretch()
        top.addWidget(self.swap_card, 0, 1)
        top.setColumnStretch(0, 1)
        top.setColumnStretch(1, 1)

        self.ram_graph = LiveGraphWidget("ram_util", "RAM Utilization History", "%", is_percent=True, min_height=260)
        layout.addWidget(self.ram_graph)

    def apply_settings(self, settings: AppSettings, palette: ThemePalette) -> None:
        self.settings = settings
        self.ram_gauge.set_theme_colors(
            palette.accent_secondary, palette.accent, palette.bg_input, palette.text_primary, palette.text_secondary
        )
        self.ram_gauge.set_animations_enabled(settings.animations_enabled)
        self.swap_bar.set_colors(palette.accent, palette.accent_secondary, palette.bg_input)
        self.swap_bar.set_animations_enabled(settings.animations_enabled)
        self.ram_graph.apply_theme(palette, settings.custom_graph_colors.get("ram_util"))

    def update_telemetry(self, snap: TelemetrySnapshot, history: HistoryBuffer) -> None:
        m = snap.memory
        self.ram_gauge.set_value(m.utilization_pct, f"{fmt_bytes(m.used_bytes)} / {fmt_bytes(m.total_bytes)}")
        self.ram_rows["total"].set_value(fmt_bytes(m.total_bytes))
        self.ram_rows["used"].set_value(f"{fmt_bytes(m.used_bytes)} ({m.utilization_pct:.1f}%)", accent=True)
        self.ram_rows["avail"].set_value(fmt_bytes(m.available_bytes))
        self.ram_rows["free"].set_value(fmt_bytes(m.free_bytes))
        self.ram_rows["cached"].set_value(fmt_bytes(m.cached_bytes))
        self.ram_rows["buffers"].set_value(fmt_bytes(m.buffers_bytes))
        self.ram_rows["type"].set_value(m.memory_type or "N/A", m.memory_info_note)
        self.ram_rows["freq"].set_value(f"{m.memory_freq_mhz} MT/s" if m.memory_freq_mhz else "N/A", m.memory_info_note)

        self.swap_bar.set_value(m.swap_pct)
        self.swap_rows["swap_total"].set_value(fmt_bytes(m.swap_total_bytes))
        self.swap_rows["swap_used"].set_value(fmt_bytes(m.swap_used_bytes))
        self.swap_rows["swap_free"].set_value(fmt_bytes(m.swap_free_bytes))
        self.swap_rows["swap_pct"].set_value(f"{m.swap_pct:.1f}%")
        pressure = "High Pressure" if m.utilization_pct >= 85 else ("Moderate" if m.utilization_pct >= 65 else "Healthy")
        self.swap_rows["pressure"].set_value(pressure)

        win = self.settings.graph_history_seconds
        x, y, st = history.get_series("ram_util", win, snap.timestamp)
        self.ram_graph.update_data(x, y, st, win)
