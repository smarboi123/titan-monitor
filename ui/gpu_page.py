"""Dedicated GPU monitoring page with multi-GPU switching and live telemetry graphs."""

from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.config import AppSettings
from core.history_buffer import HistoryBuffer, SeriesStats
from core.models import TelemetrySnapshot
from themes import ThemePalette
from ui.components.circular_gauge import CircularGauge
from ui.components.core_bar import AnimatedBarCanvas
from ui.components.live_graph import LiveGraphWidget
from ui.components.metric_card import MetricRow, TitanCard
from ui.formatters import fmt_bytes, fmt_freq_short, fmt_pct, fmt_volts, fmt_watts


class GpuPage(QScrollArea):
    """Deep GPU monitoring dashboard for AMD, NVIDIA, and Intel GPUs."""

    gpu_selected = Signal(int)

    def __init__(self, settings: AppSettings, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.settings = settings
        self._gpu_count_populated = -1

        root = QWidget()
        self.setWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        top = QGridLayout()
        top.setSpacing(14)
        layout.addLayout(top)

        # Left Card: Gauge + Identification + Clocks/Power/Thermal
        self.main_card = TitanCard("GPU TELEMETRY")
        self.gpu_selector = QComboBox()
        self.gpu_selector.setMinimumWidth(220)
        self.gpu_selector.currentIndexChanged.connect(self._on_gpu_changed)
        self.main_card.add_header_widget(self.gpu_selector)

        h = QHBoxLayout()
        self.gauge = CircularGauge("GPU", "%", 100.0)
        self.gauge.setFixedSize(200, 200)
        h.addWidget(self.gauge, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        self.model_lbl = QLabel("Detecting GPU...")
        self.model_lbl.setProperty("class", "AccentValue")
        self.model_lbl.setWordWrap(True)
        col.addWidget(self.model_lbl)

        self.rows: Dict[str, MetricRow] = {
            "vendor": MetricRow("Vendor / Backend"),
            "temp": MetricRow("Core / Edge Temp"),
            "hotspot": MetricRow("Hotspot / Junction Temp"),
            "mem_temp": MetricRow("Memory Temp"),
            "core_clk": MetricRow("Core Clock (SCLK)"),
            "mem_clk": MetricRow("Memory Clock (MCLK)"),
            "soc_fclk": MetricRow("SoC / Fabric Clock"),
            "power": MetricRow("Power Draw / Limit"),
            "voltage": MetricRow("GPU Voltage"),
            "fan": MetricRow("Fan Speed"),
            "pcie": MetricRow("PCIe Current / Max"),
            "driver": MetricRow("Driver Version"),
            "pstate": MetricRow("Performance State"),
            "throttle": MetricRow("Throttle Flags"),
        }
        for r in self.rows.values():
            col.addWidget(r)
        h.addLayout(col, 1)
        self.main_card.root_layout.addLayout(h)
        top.addWidget(self.main_card, 0, 0)

        # Right Card: VRAM / Shared Memory + DPM States
        self.mem_card = TitanCard("GPU MEMORY & POWERPLAY / DPM STATES")
        self.vram_title = QLabel("Dedicated VRAM")
        self.vram_title.setProperty("class", "MutedLabel")
        self.mem_card.root_layout.addWidget(self.vram_title)
        self.vram_bar = AnimatedBarCanvas()
        self.mem_card.root_layout.addWidget(self.vram_bar)
        self.vram_row = MetricRow("VRAM Used / Total")
        self.mem_card.root_layout.addWidget(self.vram_row)

        self.gtt_title = QLabel("Shared System / GTT Memory")
        self.gtt_title.setProperty("class", "MutedLabel")
        self.mem_card.root_layout.addWidget(self.gtt_title)
        self.gtt_bar = AnimatedBarCanvas()
        self.mem_card.root_layout.addWidget(self.gtt_bar)
        self.gtt_row = MetricRow("Shared Memory Used / Total")
        self.mem_card.root_layout.addWidget(self.gtt_row)

        self.mem_util_row = MetricRow("Memory Controller Load")
        self.mem_card.root_layout.addWidget(self.mem_util_row)

        self.dpm_sclk_lbl = QLabel("SCLK States: N/A")
        self.dpm_sclk_lbl.setProperty("class", "MutedLabel")
        self.dpm_sclk_lbl.setWordWrap(True)
        self.mem_card.root_layout.addWidget(self.dpm_sclk_lbl)

        self.dpm_mclk_lbl = QLabel("MCLK States: N/A")
        self.dpm_mclk_lbl.setProperty("class", "MutedLabel")
        self.dpm_mclk_lbl.setWordWrap(True)
        self.mem_card.root_layout.addWidget(self.dpm_mclk_lbl)
        self.mem_card.root_layout.addStretch()

        top.addWidget(self.mem_card, 0, 1)
        top.setColumnStretch(0, 1)
        top.setColumnStretch(1, 1)

        # Live GPU Graphs
        graphs = QGridLayout()
        graphs.setSpacing(14)
        layout.addLayout(graphs)
        self.g_util = LiveGraphWidget("gpu_util", "GPU Utilization", "%", is_percent=True)
        self.g_temp = LiveGraphWidget("gpu_temp", "GPU Temperature", settings.temp_unit_label)
        self.g_clk = LiveGraphWidget("gpu_clock", "GPU Core Clock", "MHz")
        self.g_pwr = LiveGraphWidget("gpu_power", "GPU Power Draw", "W")
        self.g_mem = LiveGraphWidget("gpu_mem", "GPU VRAM Usage", "MB")
        graphs.addWidget(self.g_util, 0, 0)
        graphs.addWidget(self.g_temp, 0, 1)
        graphs.addWidget(self.g_clk, 1, 0)
        graphs.addWidget(self.g_pwr, 1, 1)
        graphs.addWidget(self.g_mem, 2, 0, 1, 2)

    def _on_gpu_changed(self, idx: int) -> None:
        if idx >= 0:
            self.gpu_selected.emit(idx)

    def set_gpu_index_silently(self, idx: int) -> None:
        if 0 <= idx < self.gpu_selector.count() and self.gpu_selector.currentIndex() != idx:
            self.gpu_selector.blockSignals(True)
            self.gpu_selector.setCurrentIndex(idx)
            self.gpu_selector.blockSignals(False)

    def apply_settings(self, settings: AppSettings, palette: ThemePalette) -> None:
        self.settings = settings
        anim = settings.animations_enabled
        self.gauge.set_theme_colors(
            palette.accent, palette.glow, palette.bg_input, palette.text_primary, palette.text_secondary
        )
        self.gauge.set_animations_enabled(anim)
        self.vram_bar.set_colors(palette.accent, palette.accent_secondary, palette.bg_input)
        self.vram_bar.set_animations_enabled(anim)
        self.gtt_bar.set_colors(palette.accent_secondary, palette.accent, palette.bg_input)
        self.gtt_bar.set_animations_enabled(anim)
        for g in (self.g_util, self.g_temp, self.g_clk, self.g_pwr, self.g_mem):
            g.apply_theme(palette, settings.custom_graph_colors.get(g.metric_key))
        self.g_temp.set_unit(settings.temp_unit_label)

    def update_telemetry(self, snap: TelemetrySnapshot, history: HistoryBuffer, selected_gpu_idx: int) -> None:
        gpus = snap.gpus
        if len(gpus) != self._gpu_count_populated:
            self._gpu_count_populated = len(gpus)
            self.gpu_selector.blockSignals(True)
            self.gpu_selector.clear()
            if gpus:
                for g in gpus:
                    self.gpu_selector.addItem(f"GPU {g.index}: {g.name}")
            else:
                self.gpu_selector.addItem("No GPU Detected")
            self.gpu_selector.blockSignals(False)

        if not gpus:
            self.model_lbl.setText("No hardware GPU detected")
            self.gauge.set_value(None, "N/A")
            return

        g = gpus[selected_gpu_idx] if 0 <= selected_gpu_idx < len(gpus) else gpus[0]
        self.set_gpu_index_silently(g.index)

        self.model_lbl.setText(f"{g.name} ({g.device_id})")
        self.gauge.set_value(
            g.utilization_pct,
            f"{self.settings.format_temp(g.temperature_c)} | {fmt_freq_short(g.core_clock_mhz)}",
        )

        self.rows["vendor"].set_value(f"{g.vendor} ({g.backend})")
        self.rows["temp"].set_value(self.settings.format_temp(g.temperature_c), accent=True)
        self.rows["hotspot"].set_value(self.settings.format_temp(g.hotspot_temp_c))
        self.rows["mem_temp"].set_value(self.settings.format_temp(g.memory_temp_c))
        self.rows["core_clk"].set_value(fmt_freq_short(g.core_clock_mhz))
        self.rows["mem_clk"].set_value(fmt_freq_short(g.memory_clock_mhz))
        if g.soc_clock_mhz is not None or g.fclk_clock_mhz is not None:
            self.rows["soc_fclk"].set_value(
                f"SoC {fmt_freq_short(g.soc_clock_mhz)} | FCLK {fmt_freq_short(g.fclk_clock_mhz)}"
            )
        else:
            self.rows["soc_fclk"].set_value("N/A")

        if g.power_w is not None and g.power_limit_w is not None:
            self.rows["power"].set_value(f"{g.power_w:.1f} W / {g.power_limit_w:.0f} W")
        else:
            self.rows["power"].set_value(fmt_watts(g.power_w))

        self.rows["voltage"].set_value(fmt_volts(g.voltage_v))
        if g.fan_speed_pct is not None and g.fan_rpm is not None:
            self.rows["fan"].set_value(f"{g.fan_speed_pct:.0f}% ({g.fan_rpm} RPM)")
        elif g.fan_rpm is not None:
            self.rows["fan"].set_value(f"{g.fan_rpm} RPM")
        elif g.fan_speed_pct is not None:
            self.rows["fan"].set_value(f"{g.fan_speed_pct:.0f}%")
        else:
            self.rows["fan"].set_value("N/A")

        cur_pcie = f"{g.pcie_link_speed or ''} {g.pcie_link_width or ''}".strip() or "N/A"
        max_pcie = f"{g.pcie_max_speed or ''} {g.pcie_max_width or ''}".strip() or "N/A"
        self.rows["pcie"].set_value(f"{cur_pcie} / {max_pcie}")
        self.rows["driver"].set_value(g.driver_version or "N/A")
        self.rows["pstate"].set_value(g.performance_state or "N/A")
        self.rows["throttle"].set_value(g.throttle_status or "None")

        # VRAM & Shared GTT
        if g.vram_total_bytes and g.vram_used_bytes is not None:
            pct = (g.vram_used_bytes / g.vram_total_bytes) * 100.0
            self.vram_bar.set_value(pct)
            self.vram_row.set_value(
                f"{fmt_bytes(g.vram_used_bytes)} / {fmt_bytes(g.vram_total_bytes)} ({pct:.1f}%)"
            )
        else:
            self.vram_bar.set_value(0.0)
            self.vram_row.set_value("N/A")

        if g.shared_mem_total_bytes and g.shared_mem_used_bytes is not None:
            gpct = (g.shared_mem_used_bytes / g.shared_mem_total_bytes) * 100.0
            self.gtt_bar.set_value(gpct)
            self.gtt_row.set_value(
                f"{fmt_bytes(g.shared_mem_used_bytes)} / {fmt_bytes(g.shared_mem_total_bytes)} ({gpct:.1f}%)"
            )
        else:
            self.gtt_bar.set_value(0.0)
            self.gtt_row.set_value("N/A")

        self.mem_util_row.set_value(fmt_pct(g.memory_utilization_pct))
        self.dpm_sclk_lbl.setText(
            "SCLK DPM States: " + ("  |  ".join(g.dpm_sclk_levels) if g.dpm_sclk_levels else "N/A")
        )
        self.dpm_mclk_lbl.setText(
            "MCLK DPM States: " + ("  |  ".join(g.dpm_mclk_levels) if g.dpm_mclk_levels else "N/A")
        )

        # Live graphs
        win = self.settings.graph_history_seconds
        for gw in (self.g_util, self.g_temp, self.g_clk, self.g_pwr, self.g_mem):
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
