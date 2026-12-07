"""Main Dashboard overview page with CPU, GPU, Memory, Performance Overview, and live graphs."""

from __future__ import annotations

from typing import Dict, List, Optional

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
from core.history_buffer import HistoryBuffer
from core.models import TelemetrySnapshot
from themes import ThemePalette
from ui.components.circular_gauge import CircularGauge
from ui.components.core_bar import AnimatedBarCanvas, CoreBarWidget
from ui.components.live_graph import LiveGraphWidget
from ui.components.metric_card import MetricRow, TitanCard
from ui.formatters import fmt_bytes, fmt_freq_short, fmt_pct, fmt_volts, fmt_watts


class DashboardPage(QScrollArea):
    """Primary real-time hardware overview dashboard."""

    gpu_selected = Signal(int)

    def __init__(self, settings: AppSettings, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.settings = settings

        container = QWidget()
        self.setWidget(container)
        self.main_layout = QVBoxLayout(container)
        self.main_layout.setContentsMargins(16, 16, 16, 16)
        self.main_layout.setSpacing(14)

        # Top row: CPU Card + GPU Card
        self.top_grid = QGridLayout()
        self.top_grid.setSpacing(14)
        self.main_layout.addLayout(self.top_grid)

        # --- CPU CARD ---
        self.cpu_card = TitanCard("CPU MONITOR", "Real-Time Processor Telemetry")
        cpu_top = QHBoxLayout()
        cpu_top.setSpacing(14)

        self.cpu_gauge = CircularGauge("CPU", "%", 100.0)
        self.cpu_gauge.setFixedSize(185, 185)
        cpu_top.addWidget(self.cpu_gauge, 0, Qt.AlignmentFlag.AlignTop)

        cpu_metrics_col = QVBoxLayout()
        cpu_metrics_col.setSpacing(3)
        self.cpu_model_lbl = QLabel("Detecting CPU...")
        self.cpu_model_lbl.setProperty("class", "AccentValue")
        self.cpu_model_lbl.setWordWrap(True)
        cpu_metrics_col.addWidget(self.cpu_model_lbl)

        self.cpu_rows: Dict[str, MetricRow] = {
            "pkg_temp": MetricRow("Package Temp"),
            "core_temps": MetricRow("Core Temps"),
            "cur_clk": MetricRow("Current Clock"),
            "minmax_clk": MetricRow("Min / Max Clock"),
            "avg_clk": MetricRow("Avg Clock"),
            "power": MetricRow("Package Power"),
            "voltage": MetricRow("CPU Voltage"),
            "cores": MetricRow("Cores / Threads"),
            "arch": MetricRow("Architecture"),
            "cache": MetricRow("Cache (L1 / L2 / L3)"),
            "scaling": MetricRow("Frequency Scaling"),
        }
        for row in self.cpu_rows.values():
            cpu_metrics_col.addWidget(row)
        cpu_top.addLayout(cpu_metrics_col, 1)
        self.cpu_card.root_layout.addLayout(cpu_top)

        # Per-core bars container
        self.core_bars_label = QLabel("Per-Core Utilization")
        self.core_bars_label.setProperty("class", "MutedLabel")
        self.cpu_card.root_layout.addWidget(self.core_bars_label)

        self.core_bars_grid = QGridLayout()
        self.core_bars_grid.setSpacing(4)
        self.cpu_card.root_layout.addLayout(self.core_bars_grid)
        self._core_bars: List[CoreBarWidget] = []

        self.top_grid.addWidget(self.cpu_card, 0, 0)

        # --- GPU CARD ---
        self.gpu_card = TitanCard("GPU MONITOR")
        self.gpu_selector = QComboBox()
        self.gpu_selector.setMinimumWidth(190)
        self.gpu_selector.currentIndexChanged.connect(self._on_gpu_combo_changed)
        self.gpu_card.add_header_widget(self.gpu_selector)

        gpu_top = QHBoxLayout()
        gpu_top.setSpacing(14)

        self.gpu_gauge = CircularGauge("GPU", "%", 100.0)
        self.gpu_gauge.setFixedSize(185, 185)
        gpu_top.addWidget(self.gpu_gauge, 0, Qt.AlignmentFlag.AlignTop)

        gpu_metrics_col = QVBoxLayout()
        gpu_metrics_col.setSpacing(3)
        self.gpu_model_lbl = QLabel("Detecting GPU...")
        self.gpu_model_lbl.setProperty("class", "AccentValue")
        self.gpu_model_lbl.setWordWrap(True)
        gpu_metrics_col.addWidget(self.gpu_model_lbl)

        self.gpu_rows: Dict[str, MetricRow] = {
            "vendor": MetricRow("Vendor / Backend"),
            "temp": MetricRow("GPU Temp"),
            "hotspot": MetricRow("Hotspot Temp"),
            "mem_temp": MetricRow("Memory Temp"),
            "core_clk": MetricRow("Core Clock"),
            "mem_clk": MetricRow("Memory Clock"),
            "power": MetricRow("Power / Limit"),
            "voltage": MetricRow("GPU Voltage"),
            "vram": MetricRow("Dedicated VRAM"),
            "shared": MetricRow("Shared Memory"),
            "fan": MetricRow("Fan Speed"),
            "pcie": MetricRow("PCIe Link"),
            "driver": MetricRow("Driver"),
            "pstate": MetricRow("Performance State"),
        }
        for row in self.gpu_rows.values():
            gpu_metrics_col.addWidget(row)
        gpu_top.addLayout(gpu_metrics_col, 1)
        self.gpu_card.root_layout.addLayout(gpu_top)

        self.top_grid.addWidget(self.gpu_card, 0, 1)
        self.top_grid.setColumnStretch(0, 1)
        self.top_grid.setColumnStretch(1, 1)

        # --- MIDDLE ROW: MEMORY + PERFORMANCE OVERVIEW ---
        mid_grid = QGridLayout()
        mid_grid.setSpacing(14)
        self.main_layout.addLayout(mid_grid)

        self.mem_card = TitanCard("MEMORY MONITORING", "System RAM & Swap")
        self.ram_bar = AnimatedBarCanvas()
        self.mem_card.root_layout.addWidget(self.ram_bar)
        self.mem_rows: Dict[str, MetricRow] = {
            "usage": MetricRow("Used / Total"),
            "avail": MetricRow("Available"),
            "cached": MetricRow("Cached / Buffers"),
            "swap": MetricRow("Swap Usage"),
            "hw": MetricRow("Memory Type / Speed"),
        }
        for row in self.mem_rows.values():
            self.mem_card.root_layout.addWidget(row)
        mid_grid.addWidget(self.mem_card, 0, 0)

        self.perf_card = TitanCard("PERFORMANCE OVERVIEW", "Load, Pressure & Throttling")
        self.perf_rows: Dict[str, MetricRow] = {
            "load": MetricRow("System Load (1m / 5m / 15m)"),
            "compare": MetricRow("CPU vs GPU Load"),
            "temps": MetricRow("Temp Overview (CPU / GPU)"),
            "power": MetricRow("Power Overview (CPU / GPU)"),
            "ram_pressure": MetricRow("RAM Pressure"),
            "thermal_throt": MetricRow("Thermal Throttling"),
            "freq_throt": MetricRow("CPU Freq Throttling"),
        }
        for row in self.perf_rows.values():
            self.perf_card.root_layout.addWidget(row)
        mid_grid.addWidget(self.perf_card, 0, 1)
        mid_grid.setColumnStretch(0, 1)
        mid_grid.setColumnStretch(1, 1)

        # --- BOTTOM ROW: LIVE TELEMETRY GRAPHS ---
        graphs_grid = QGridLayout()
        graphs_grid.setSpacing(14)
        self.main_layout.addLayout(graphs_grid)

        self.cpu_graph = LiveGraphWidget("cpu_util", "CPU Utilization History", "%", is_percent=True, min_height=190)
        self.gpu_graph = LiveGraphWidget("gpu_util", "GPU Utilization History", "%", is_percent=True, min_height=190)
        self.temp_graph = LiveGraphWidget("cpu_temp", "CPU Temperature History", settings.temp_unit_label, min_height=190)
        self.ram_graph = LiveGraphWidget("ram_util", "RAM Usage History", "%", is_percent=True, min_height=190)

        graphs_grid.addWidget(self.cpu_graph, 0, 0)
        graphs_grid.addWidget(self.gpu_graph, 0, 1)
        graphs_grid.addWidget(self.temp_graph, 1, 0)
        graphs_grid.addWidget(self.ram_graph, 1, 1)

        self._palette: Optional[ThemePalette] = None
        self._gpu_count_populated = -1

    def _on_gpu_combo_changed(self, idx: int) -> None:
        if idx >= 0:
            self.gpu_selected.emit(idx)

    def set_gpu_index_silently(self, idx: int) -> None:
        if 0 <= idx < self.gpu_selector.count() and self.gpu_selector.currentIndex() != idx:
            self.gpu_selector.blockSignals(True)
            self.gpu_selector.setCurrentIndex(idx)
            self.gpu_selector.blockSignals(False)

    def apply_settings(self, settings: AppSettings, palette: ThemePalette) -> None:
        self.settings = settings
        self._palette = palette
        anim = settings.animations_enabled

        self.cpu_gauge.set_theme_colors(
            palette.accent_secondary, palette.accent, palette.bg_input, palette.text_primary, palette.text_secondary
        )
        self.cpu_gauge.set_animations_enabled(anim)

        self.gpu_gauge.set_theme_colors(
            palette.accent, palette.glow, palette.bg_input, palette.text_primary, palette.text_secondary
        )
        self.gpu_gauge.set_animations_enabled(anim)

        self.ram_bar.set_colors(palette.accent_secondary, palette.accent, palette.bg_input)
        self.ram_bar.set_animations_enabled(anim)

        for bar in self._core_bars:
            bar.apply_theme(palette.accent_secondary, palette.accent, palette.bg_input, anim)

        for g in (self.cpu_graph, self.gpu_graph, self.temp_graph, self.ram_graph):
            g.apply_theme(palette, settings.custom_graph_colors.get(g.metric_key))

        self.temp_graph.set_unit(settings.temp_unit_label)

        # Compact vs detailed layout + metric visibility
        vis = settings.visible_metrics
        compact = settings.layout_mode == "compact"
        self.cpu_rows["pkg_temp"].setVisible(vis.get("cpu_package_temp", True))
        self.cpu_rows["core_temps"].setVisible(not compact and vis.get("cpu_core_temps", True))
        self.cpu_rows["minmax_clk"].setVisible(not compact and vis.get("cpu_clocks", True))
        self.cpu_rows["avg_clk"].setVisible(not compact and vis.get("cpu_clocks", True))
        self.cpu_rows["power"].setVisible(vis.get("cpu_power", True))
        self.cpu_rows["voltage"].setVisible(not compact and vis.get("cpu_voltage", True))
        self.cpu_rows["arch"].setVisible(not compact)
        self.cpu_rows["cache"].setVisible(not compact)
        self.cpu_rows["scaling"].setVisible(not compact)
        show_bars = not compact and vis.get("cpu_per_core_bars", True)
        self.core_bars_label.setVisible(show_bars)
        for b in self._core_bars:
            b.setVisible(show_bars)

        self.gpu_rows["hotspot"].setVisible(not compact and vis.get("gpu_hotspot_temp", True))
        self.gpu_rows["mem_temp"].setVisible(not compact and vis.get("gpu_memory_temp", True))
        self.gpu_rows["mem_clk"].setVisible(not compact and vis.get("gpu_clocks", True))
        self.gpu_rows["power"].setVisible(vis.get("gpu_power", True))
        self.gpu_rows["voltage"].setVisible(not compact and vis.get("gpu_voltage", True))
        self.gpu_rows["fan"].setVisible(not compact and vis.get("gpu_fan", True))
        self.gpu_rows["pcie"].setVisible(not compact and vis.get("gpu_pcie", True))
        self.gpu_rows["shared"].setVisible(not compact)

        self.mem_rows["swap"].setVisible(vis.get("memory_swap", True))
        self.mem_rows["hw"].setVisible(not compact and vis.get("memory_hardware", True))
        self.perf_card.setVisible(vis.get("performance_overview", True))

    def _ensure_core_bars(self, count: int) -> None:
        if len(self._core_bars) == count:
            return
        while self._core_bars:
            w = self._core_bars.pop()
            self.core_bars_grid.removeWidget(w)
            w.deleteLater()

        cols = 2 if count > 4 else 1
        for i in range(count):
            bar = CoreBarWidget(i)
            if self._palette:
                bar.apply_theme(
                    self._palette.accent_secondary,
                    self._palette.accent,
                    self._palette.bg_input,
                    self.settings.animations_enabled,
                )
            self._core_bars.append(bar)
            self.core_bars_grid.addWidget(bar, i // cols, i % cols)

    def update_telemetry(
        self,
        snap: TelemetrySnapshot,
        history: HistoryBuffer,
        selected_gpu_idx: int,
    ) -> None:
        cpu = snap.cpu
        self.cpu_model_lbl.setText(cpu.model_name)
        cpu_sub = f"{self.settings.format_temp(cpu.package_temp_c)} | {fmt_freq_short(cpu.current_clock_mhz)}"
        self.cpu_gauge.set_value(cpu.overall_utilization_pct, cpu_sub)

        self.cpu_rows["pkg_temp"].set_value(self.settings.format_temp(cpu.package_temp_c), accent=True)
        if cpu.core_temps_c:
            vals = list(cpu.core_temps_c.values())
            lo, hi = min(vals), max(vals)
            self.cpu_rows["core_temps"].set_value(
                f"{self.settings.format_temp(lo)} – {self.settings.format_temp(hi)} ({len(vals)} sensors)"
            )
        else:
            self.cpu_rows["core_temps"].set_value("N/A", "Per-core temperatures not exposed")

        self.cpu_rows["cur_clk"].set_value(fmt_freq_short(cpu.current_clock_mhz))
        self.cpu_rows["minmax_clk"].set_value(
            f"{fmt_freq_short(cpu.min_clock_mhz)} / {fmt_freq_short(cpu.max_clock_mhz)}"
        )
        self.cpu_rows["avg_clk"].set_value(fmt_freq_short(cpu.avg_clock_mhz))
        self.cpu_rows["power"].set_value(fmt_watts(cpu.package_power_w), cpu.package_power_note)
        self.cpu_rows["voltage"].set_value(fmt_volts(cpu.voltage_v), "CPU Vcore not exposed by sysfs" if cpu.voltage_v is None else None)
        self.cpu_rows["cores"].set_value(f"{cpu.physical_cores} Physical / {cpu.logical_processors} Logical")
        self.cpu_rows["arch"].set_value(cpu.architecture)
        cache_parts = [c for c in (cpu.l1_cache, cpu.l2_cache, cpu.l3_cache) if c]
        self.cpu_rows["cache"].set_value(" | ".join(cache_parts) if cache_parts else "N/A")
        self.cpu_rows["scaling"].set_value(
            f"{cpu.scaling_driver or 'N/A'} / {cpu.scaling_governor or 'N/A'}"
        )

        # Per-core horizontal bars
        self._ensure_core_bars(len(cpu.per_core))
        for i, core in enumerate(cpu.per_core):
            t_str = self.settings.format_temp(core.temp_c) if core.temp_c is not None else None
            self._core_bars[i].update_core(core.utilization_pct, core.freq_mhz, t_str)

        # --- GPU ---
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

        if gpus:
            g = gpus[selected_gpu_idx] if 0 <= selected_gpu_idx < len(gpus) else gpus[0]
            self.set_gpu_index_silently(g.index)
            self.gpu_model_lbl.setText(g.name)
            gpu_sub = f"{self.settings.format_temp(g.temperature_c)} | {fmt_freq_short(g.core_clock_mhz)}"
            self.gpu_gauge.set_value(g.utilization_pct, gpu_sub)

            self.gpu_rows["vendor"].set_value(f"{g.vendor} ({g.backend})")
            self.gpu_rows["temp"].set_value(self.settings.format_temp(g.temperature_c), accent=True)
            self.gpu_rows["hotspot"].set_value(self.settings.format_temp(g.hotspot_temp_c))
            self.gpu_rows["mem_temp"].set_value(self.settings.format_temp(g.memory_temp_c))
            self.gpu_rows["core_clk"].set_value(fmt_freq_short(g.core_clock_mhz))
            self.gpu_rows["mem_clk"].set_value(fmt_freq_short(g.memory_clock_mhz))
            if g.power_w is not None and g.power_limit_w is not None:
                self.gpu_rows["power"].set_value(f"{g.power_w:.1f} W / {g.power_limit_w:.0f} W")
            else:
                self.gpu_rows["power"].set_value(fmt_watts(g.power_w))
            self.gpu_rows["voltage"].set_value(fmt_volts(g.voltage_v))

            if g.vram_total_bytes is not None:
                pct_str = f" ({g.memory_utilization_pct:.0f}%)" if g.memory_utilization_pct is not None else ""
                self.gpu_rows["vram"].set_value(
                    f"{fmt_bytes(g.vram_used_bytes)} / {fmt_bytes(g.vram_total_bytes)}{pct_str}"
                )
            else:
                self.gpu_rows["vram"].set_value("N/A")

            if g.shared_mem_total_bytes is not None:
                self.gpu_rows["shared"].set_value(
                    f"{fmt_bytes(g.shared_mem_used_bytes)} / {fmt_bytes(g.shared_mem_total_bytes)}"
                )
            else:
                self.gpu_rows["shared"].set_value("N/A")

            if g.fan_speed_pct is not None and g.fan_rpm is not None:
                self.gpu_rows["fan"].set_value(f"{g.fan_speed_pct:.0f}% ({g.fan_rpm} RPM)")
            elif g.fan_rpm is not None:
                self.gpu_rows["fan"].set_value(f"{g.fan_rpm} RPM")
            elif g.fan_speed_pct is not None:
                self.gpu_rows["fan"].set_value(f"{g.fan_speed_pct:.0f}%")
            else:
                self.gpu_rows["fan"].set_value("N/A", "No fan RPM/PWM sensor exposed")

            if g.pcie_link_speed or g.pcie_link_width:
                self.gpu_rows["pcie"].set_value(f"{g.pcie_link_speed or ''} {g.pcie_link_width or ''}".strip())
            else:
                self.gpu_rows["pcie"].set_value("N/A")

            self.gpu_rows["driver"].set_value(g.driver_version or "N/A")
            self.gpu_rows["pstate"].set_value(g.performance_state or "N/A")
        else:
            self.gpu_model_lbl.setText("No hardware GPU detected")
            self.gpu_gauge.set_value(None, "N/A")

        # --- MEMORY ---
        mem = snap.memory
        self.ram_bar.set_value(mem.utilization_pct)
        self.mem_rows["usage"].set_value(
            f"{fmt_bytes(mem.used_bytes)} / {fmt_bytes(mem.total_bytes)} ({mem.utilization_pct:.1f}%)",
            accent=True,
        )
        self.mem_rows["avail"].set_value(fmt_bytes(mem.available_bytes))
        self.mem_rows["cached"].set_value(f"{fmt_bytes(mem.cached_bytes)} / {fmt_bytes(mem.buffers_bytes)}")
        if mem.swap_total_bytes > 0:
            self.mem_rows["swap"].set_value(
                f"{fmt_bytes(mem.swap_used_bytes)} / {fmt_bytes(mem.swap_total_bytes)} ({mem.swap_pct:.1f}%)"
            )
        else:
            self.mem_rows["swap"].set_value("Disabled / 0 B")

        if mem.memory_type or mem.memory_freq_mhz:
            t_str = mem.memory_type or "RAM"
            f_str = f"{mem.memory_freq_mhz} MT/s" if mem.memory_freq_mhz else ""
            self.mem_rows["hw"].set_value(f"{t_str} {f_str}".strip())
        else:
            self.mem_rows["hw"].set_value("N/A", mem.memory_info_note)

        # --- PERFORMANCE OVERVIEW ---
        g_cur = gpus[selected_gpu_idx] if (gpus and 0 <= selected_gpu_idx < len(gpus)) else (gpus[0] if gpus else None)
        self.perf_rows["load"].set_value(f"{cpu.load_avg_1m:.2f} / {cpu.load_avg_5m:.2f} / {cpu.load_avg_15m:.2f}")
        gpu_u = fmt_pct(g_cur.utilization_pct) if g_cur else "N/A"
        self.perf_rows["compare"].set_value(f"CPU {cpu.overall_utilization_pct:.1f}%  vs  GPU {gpu_u}")
        self.perf_rows["temps"].set_value(
            f"CPU {self.settings.format_temp(cpu.package_temp_c)}  |  "
            f"GPU {self.settings.format_temp(g_cur.temperature_c if g_cur else None)}"
        )
        self.perf_rows["power"].set_value(
            f"CPU {fmt_watts(cpu.package_power_w)}  |  "
            f"GPU {fmt_watts(g_cur.power_w if g_cur else None)}"
        )
        pressure = "High" if mem.utilization_pct >= 85 else ("Moderate" if mem.utilization_pct >= 65 else "Normal")
        self.perf_rows["ram_pressure"].set_value(f"{pressure} ({mem.utilization_pct:.1f}%)")

        if cpu.thermal_throttling is True:
            self.perf_rows["thermal_throt"].set_value("ACTIVE", cpu.throttle_reason)
        elif cpu.thermal_throttling is False:
            self.perf_rows["thermal_throt"].set_value("None")
        else:
            self.perf_rows["thermal_throt"].set_value("Not exposed")

        if cpu.freq_throttling is True:
            self.perf_rows["freq_throt"].set_value("Capped", cpu.throttle_reason)
        elif cpu.freq_throttling is False:
            self.perf_rows["freq_throt"].set_value("Normal")
        else:
            self.perf_rows["freq_throt"].set_value("N/A")

        # --- MINI LIVE GRAPHS ---
        win = self.settings.graph_history_seconds
        for gw in (self.cpu_graph, self.gpu_graph, self.temp_graph, self.ram_graph):
            x, y, st = history.get_series(gw.metric_key, win, snap.timestamp)
            if gw.metric_key == "cpu_temp" and self.settings.temperature_unit == "F":
                y = [self.settings.convert_temp(v) or 0.0 for v in y]
                from core.history_buffer import SeriesStats
                if st.count > 0:
                    st = SeriesStats(
                        current=self.settings.convert_temp(st.current),
                        minimum=self.settings.convert_temp(st.minimum),
                        maximum=self.settings.convert_temp(st.maximum),
                        average=self.settings.convert_temp(st.average),
                        count=st.count,
                    )
            gw.update_data(x, y, st, win)
