"""Dedicated CPU monitoring page with deep per-core telemetry and live graphs."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from core.config import AppSettings
from core.history_buffer import HistoryBuffer, SeriesStats
from core.models import TelemetrySnapshot
from themes import ThemePalette
from ui.components.circular_gauge import CircularGauge
from ui.components.core_bar import CoreBarWidget
from ui.components.live_graph import LiveGraphWidget
from ui.components.metric_card import MetricRow, TitanCard
from ui.formatters import fmt_freq_mhz, fmt_freq_short, fmt_volts, fmt_watts


class CpuPage(QScrollArea):
    """Deep CPU telemetry, per-core temperatures/clocks, scaling, and live CPU graphs."""

    def __init__(self, settings: AppSettings, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.settings = settings
        self._palette: Optional[ThemePalette] = None

        root = QWidget()
        self.setWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        top = QGridLayout()
        top.setSpacing(14)
        layout.addLayout(top)

        # Left summary card
        self.summary_card = TitanCard("PROCESSOR TELEMETRY")
        h = QHBoxLayout()
        self.gauge = CircularGauge("CPU", "%", 100.0)
        self.gauge.setFixedSize(195, 195)
        h.addWidget(self.gauge, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        self.model_lbl = QLabel("CPU")
        self.model_lbl.setProperty("class", "AccentValue")
        self.model_lbl.setWordWrap(True)
        col.addWidget(self.model_lbl)

        self.rows: Dict[str, MetricRow] = {
            "pkg_temp": MetricRow("Package Temp"),
            "cur_clk": MetricRow("Current Avg Clock"),
            "min_clk": MetricRow("Min Clock"),
            "max_clk": MetricRow("Max Clock"),
            "power": MetricRow("Package Power"),
            "voltage": MetricRow("Core Voltage"),
            "topology": MetricRow("Cores / Threads"),
            "driver": MetricRow("Scaling Driver"),
            "governor": MetricRow("Active Governor"),
            "avail_gov": MetricRow("Available Governors"),
            "boost": MetricRow("Frequency Boost"),
            "cache": MetricRow("Caches (L1 / L2 / L3)"),
            "throttle": MetricRow("Throttling Status"),
        }
        for r in self.rows.values():
            col.addWidget(r)
        h.addLayout(col, 1)
        self.summary_card.root_layout.addLayout(h)
        top.addWidget(self.summary_card, 0, 0)

        # Right card: Per-Core Utilization & Core Temps
        self.cores_card = TitanCard("LOGICAL CORES & INDIVIDUAL TEMPERATURES")
        self.cores_grid = QGridLayout()
        self.cores_grid.setSpacing(5)
        self.cores_card.root_layout.addLayout(self.cores_grid)
        self.core_temps_lbl = QLabel("")
        self.core_temps_lbl.setProperty("class", "MutedLabel")
        self.core_temps_lbl.setWordWrap(True)
        self.cores_card.root_layout.addWidget(self.core_temps_lbl)
        self.cores_card.root_layout.addStretch()
        top.addWidget(self.cores_card, 0, 1)
        top.setColumnStretch(0, 1)
        top.setColumnStretch(1, 1)

        # Bottom 2x2 live CPU graphs
        graphs = QGridLayout()
        graphs.setSpacing(14)
        layout.addLayout(graphs)
        self.g_util = LiveGraphWidget("cpu_util", "CPU Utilization", "%", is_percent=True)
        self.g_temp = LiveGraphWidget("cpu_temp", "CPU Temperature", settings.temp_unit_label)
        self.g_clk = LiveGraphWidget("cpu_clock", "CPU Clock Speed", "MHz")
        self.g_pwr = LiveGraphWidget("cpu_power", "CPU Package Power", "W")
        graphs.addWidget(self.g_util, 0, 0)
        graphs.addWidget(self.g_temp, 0, 1)
        graphs.addWidget(self.g_clk, 1, 0)
        graphs.addWidget(self.g_pwr, 1, 1)

        self._bars: List[CoreBarWidget] = []

    def apply_settings(self, settings: AppSettings, palette: ThemePalette) -> None:
        self.settings = settings
        self._palette = palette
        self.gauge.set_theme_colors(
            palette.accent_secondary, palette.accent, palette.bg_input, palette.text_primary, palette.text_secondary
        )
        self.gauge.set_animations_enabled(settings.animations_enabled)
        for b in self._bars:
            b.apply_theme(palette.accent_secondary, palette.accent, palette.bg_input, settings.animations_enabled)
        for g in (self.g_util, self.g_temp, self.g_clk, self.g_pwr):
            g.apply_theme(palette, settings.custom_graph_colors.get(g.metric_key))
        self.g_temp.set_unit(settings.temp_unit_label)

    def _ensure_bars(self, count: int) -> None:
        if len(self._bars) == count:
            return
        while self._bars:
            w = self._bars.pop()
            self.cores_grid.removeWidget(w)
            w.deleteLater()
        cols = 2 if count > 6 else 1
        for i in range(count):
            bar = CoreBarWidget(i)
            if self._palette:
                bar.apply_theme(
                    self._palette.accent_secondary,
                    self._palette.accent,
                    self._palette.bg_input,
                    self.settings.animations_enabled,
                )
            self._bars.append(bar)
            self.cores_grid.addWidget(bar, i // cols, i % cols)

    def update_telemetry(self, snap: TelemetrySnapshot, history: HistoryBuffer) -> None:
        c = snap.cpu
        self.model_lbl.setText(c.model_name)
        self.gauge.set_value(
            c.overall_utilization_pct,
            f"{self.settings.format_temp(c.package_temp_c)} | {fmt_freq_short(c.current_clock_mhz)}",
        )
        self.rows["pkg_temp"].set_value(self.settings.format_temp(c.package_temp_c), accent=True)
        self.rows["cur_clk"].set_value(fmt_freq_mhz(c.current_clock_mhz))
        self.rows["min_clk"].set_value(fmt_freq_short(c.min_clock_mhz))
        self.rows["max_clk"].set_value(fmt_freq_short(c.max_clock_mhz))
        self.rows["power"].set_value(fmt_watts(c.package_power_w), c.package_power_note)
        self.rows["voltage"].set_value(fmt_volts(c.voltage_v))
        self.rows["topology"].set_value(f"{c.physical_cores}C / {c.logical_processors}T ({c.architecture})")
        self.rows["driver"].set_value(c.scaling_driver or "N/A")
        self.rows["governor"].set_value(c.scaling_governor or "N/A")
        self.rows["avail_gov"].set_value(", ".join(c.available_governors) if c.available_governors else "N/A")
        self.rows["boost"].set_value(("Enabled" if c.boost_enabled else "Disabled") if c.boost_enabled is not None else "N/A")
        caches = [x for x in (c.l1_cache, c.l2_cache, c.l3_cache) if x]
        self.rows["cache"].set_value(" / ".join(caches) if caches else "N/A")

        throt_parts = []
        if c.thermal_throttling:
            throt_parts.append("Thermal Throttling ACTIVE")
        if c.freq_throttling:
            throt_parts.append("Frequency Capped")
        self.rows["throttle"].set_value(", ".join(throt_parts) if throt_parts else "Normal (No Throttling)", c.throttle_reason)

        self._ensure_bars(len(c.per_core))
        for i, core in enumerate(c.per_core):
            t_str = self.settings.format_temp(core.temp_c) if core.temp_c is not None else None
            self._bars[i].update_core(core.utilization_pct, core.freq_mhz, t_str)

        if c.core_temps_c:
            items = [f"{k}: {self.settings.format_temp(v)}" for k, v in c.core_temps_c.items()]
            self.core_temps_lbl.setText("Individual Core Temps:  " + "  |  ".join(items))
        else:
            self.core_temps_lbl.setText("Individual Core Temps: Not exposed by current kernel driver")

        win = self.settings.graph_history_seconds
        for gw in (self.g_util, self.g_temp, self.g_clk, self.g_pwr):
            x, y, st = history.get_series(gw.metric_key, win, snap.timestamp)
            if gw is self.g_temp and self.settings.temperature_unit == "F":
                y = [self.settings.convert_temp(v) or 0.0 for v in y]
                if st.count > 0:
                    st = SeriesStats(
                        self.settings.convert_temp(st.current),
                        self.settings.convert_temp(st.minimum),
                        self.settings.convert_temp(st.maximum),
                        self.settings.convert_temp(st.average),
                        st.count,
                    )
            gw.update_data(x, y, st, win)
