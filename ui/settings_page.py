"""Comprehensive persistent Settings page for themes, polling, tray, units, and exports."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.config import AppSettings, ConfigManager, DEFAULT_VISIBLE_METRICS
from core.history_buffer import HISTORY_METRICS
from themes import THEMES, get_theme_palette
from ui.components.metric_card import TitanCard


REFRESH_INTERVALS = [250, 500, 1000, 2000, 5000]
HISTORY_DURATIONS = [
    ("30 seconds", 30),
    ("1 minute", 60),
    ("5 minutes", 300),
    ("15 minutes", 900),
    ("30 minutes", 1800),
    ("1 hour", 3600),
]

METRIC_LABELS = {
    "cpu_package_temp": "CPU Package Temp",
    "cpu_core_temps": "CPU Core Temps",
    "cpu_clocks": "CPU Min/Max/Avg Clocks",
    "cpu_power": "CPU Package Power",
    "cpu_voltage": "CPU Voltage",
    "cpu_per_core_bars": "CPU Per-Core Bars",
    "gpu_hotspot_temp": "GPU Hotspot Temp",
    "gpu_memory_temp": "GPU Memory Temp",
    "gpu_clocks": "GPU Memory Clock",
    "gpu_power": "GPU Power Draw",
    "gpu_voltage": "GPU Voltage",
    "gpu_fan": "GPU Fan Speed",
    "gpu_pcie": "GPU PCIe Link",
    "memory_swap": "Swap Memory",
    "memory_hardware": "Memory Type / Frequency",
    "performance_overview": "Performance Overview Card",
}


class SettingsPage(QScrollArea):
    """Settings page with immediate application and persistent JSON storage."""

    settings_applied = Signal(object)  # AppSettings

    def __init__(self, config_mgr: ConfigManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.config_mgr = config_mgr
        self.settings = config_mgr.settings

        root = QWidget()
        self.setWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        # --- APPEARANCE & THEMES ---
        theme_card = TitanCard("APPEARANCE & THEME ENGINE")
        t_grid = QGridLayout()
        t_grid.setSpacing(10)

        t_grid.addWidget(QLabel("Active Theme:"), 0, 0)
        self.theme_combo = QComboBox()
        for key, pal in THEMES.items():
            self.theme_combo.addItem(pal.display_name, key)
        t_grid.addWidget(self.theme_combo, 0, 1)

        t_grid.addWidget(QLabel("Dashboard Layout:"), 1, 0)
        self.layout_combo = QComboBox()
        self.layout_combo.addItem("Detailed", "detailed")
        self.layout_combo.addItem("Compact", "compact")
        t_grid.addWidget(self.layout_combo, 1, 1)

        t_grid.addWidget(QLabel("Accent Color Override:"), 2, 0)
        acc_row = QHBoxLayout()
        self.accent_preview = QLabel("Theme Default")
        self.accent_preview.setProperty("class", "StatusBadge")
        btn_pick_accent = QPushButton("Choose Accent Color")
        btn_pick_accent.clicked.connect(self._pick_accent_color)
        btn_reset_accent = QPushButton("Reset")
        btn_reset_accent.clicked.connect(self._reset_accent_color)
        acc_row.addWidget(self.accent_preview)
        acc_row.addWidget(btn_pick_accent)
        acc_row.addWidget(btn_reset_accent)
        acc_row.addStretch()
        t_grid.addLayout(acc_row, 2, 1)

        t_grid.addWidget(QLabel("Window Opacity:"), 3, 0)
        op_row = QHBoxLayout()
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(70, 100)
        self.opacity_lbl = QLabel("100%")
        self.opacity_slider.valueChanged.connect(lambda v: self.opacity_lbl.setText(f"{v}%"))
        op_row.addWidget(self.opacity_slider, 1)
        op_row.addWidget(self.opacity_lbl)
        t_grid.addLayout(op_row, 3, 1)

        self.anim_check = QCheckBox("Enable smooth gauge & bar animations")
        t_grid.addWidget(self.anim_check, 4, 0, 1, 2)

        theme_card.root_layout.addLayout(t_grid)

        # Custom Graph Colors
        gcol_lbl = QLabel("Custom Graph Colors (leave default to follow active theme):")
        gcol_lbl.setProperty("class", "MutedLabel")
        theme_card.root_layout.addWidget(gcol_lbl)
        gcol_grid = QGridLayout()
        gcol_grid.setSpacing(6)
        self._graph_color_btns: Dict[str, QPushButton] = {}
        for idx, (mkey, (mlabel, _unit)) in enumerate(HISTORY_METRICS.items()):
            btn = QPushButton(mlabel)
            btn.clicked.connect(lambda _chk=False, k=mkey: self._pick_graph_color(k))
            self._graph_color_btns[mkey] = btn
            gcol_grid.addWidget(btn, idx // 3, idx % 3)
        btn_reset_gcols = QPushButton("Reset All Graph Colors")
        btn_reset_gcols.clicked.connect(self._reset_graph_colors)
        theme_card.root_layout.addLayout(gcol_grid)
        theme_card.root_layout.addWidget(btn_reset_gcols, 0, Qt.AlignmentFlag.AlignLeft)

        layout.addWidget(theme_card)

        # --- MONITORING & UNITS ---
        mon_card = TitanCard("POLLING, HISTORY & UNITS")
        m_grid = QGridLayout()
        m_grid.setSpacing(10)

        m_grid.addWidget(QLabel("Polling Interval:"), 0, 0)
        self.interval_combo = QComboBox()
        for ms in REFRESH_INTERVALS:
            self.interval_combo.addItem(f"{ms} ms", ms)
        m_grid.addWidget(self.interval_combo, 0, 1)

        m_grid.addWidget(QLabel("Default Graph History Range:"), 1, 0)
        self.history_combo = QComboBox()
        for label, secs in HISTORY_DURATIONS:
            self.history_combo.addItem(label, secs)
        m_grid.addWidget(self.history_combo, 1, 1)

        m_grid.addWidget(QLabel("Temperature Unit:"), 2, 0)
        self.temp_unit_combo = QComboBox()
        self.temp_unit_combo.addItem("Celsius (°C)", "C")
        self.temp_unit_combo.addItem("Fahrenheit (°F)", "F")
        m_grid.addWidget(self.temp_unit_combo, 2, 1)

        m_grid.addWidget(QLabel("Power Unit:"), 3, 0)
        self.power_unit_combo = QComboBox()
        self.power_unit_combo.addItem("Watts (W)", "W")
        m_grid.addWidget(self.power_unit_combo, 3, 1)

        mon_card.root_layout.addLayout(m_grid)
        layout.addWidget(mon_card)

        # --- TRAY & STARTUP ---
        tray_card = TitanCard("SYSTEM TRAY & STARTUP BEHAVIOR")
        self.tray_enabled_chk = QCheckBox("Enable system tray icon")
        self.min_to_tray_chk = QCheckBox("Minimize / close window to system tray")
        self.start_min_chk = QCheckBox("Start minimized to tray")
        self.autostart_chk = QCheckBox("Launch automatically on desktop login (~/.config/autostart)")
        for chk in (self.tray_enabled_chk, self.min_to_tray_chk, self.start_min_chk, self.autostart_chk):
            tray_card.root_layout.addWidget(chk)

        tray_card.root_layout.addWidget(QLabel("Display in System Tray Tooltip:"))
        tray_m_row = QHBoxLayout()
        self.tray_metric_chks: Dict[str, QCheckBox] = {}
        for k, lbl in [
            ("cpu_util", "CPU Utilization"),
            ("gpu_util", "GPU Utilization"),
            ("cpu_temp", "CPU Temperature"),
            ("gpu_temp", "GPU Temperature"),
        ]:
            c = QCheckBox(lbl)
            self.tray_metric_chks[k] = c
            tray_m_row.addWidget(c)
        tray_m_row.addStretch()
        tray_card.root_layout.addLayout(tray_m_row)
        layout.addWidget(tray_card)

        # --- VISIBLE METRICS ---
        vis_card = TitanCard("CUSTOMIZE DISPLAYED DASHBOARD METRICS")
        vis_grid = QGridLayout()
        vis_grid.setSpacing(6)
        self.metric_chks: Dict[str, QCheckBox] = {}
        for idx, k in enumerate(DEFAULT_VISIBLE_METRICS):
            c = QCheckBox(METRIC_LABELS.get(k, k))
            self.metric_chks[k] = c
            vis_grid.addWidget(c, idx // 3, idx % 3)
        vis_card.root_layout.addLayout(vis_grid)
        layout.addWidget(vis_card)

        # --- LOGGING & EXPORT PATHS ---
        log_card = TitanCard("LOGGING & EXPORT LOCATIONS")
        l_grid = QGridLayout()
        l_grid.setSpacing(8)
        self.auto_log_chk = QCheckBox("Automatically start session logging on application launch")
        l_grid.addWidget(self.auto_log_chk, 0, 0, 1, 3)

        self.csv_dir_edit = QLineEdit()
        self.json_dir_edit = QLineEdit()
        self.log_dir_edit = QLineEdit()
        for r_idx, (lbl, edit) in enumerate([
            ("CSV Export Folder:", self.csv_dir_edit),
            ("JSON Export Folder:", self.json_dir_edit),
            ("Session Log Folder:", self.log_dir_edit),
        ], start=1):
            l_grid.addWidget(QLabel(lbl), r_idx, 0)
            l_grid.addWidget(edit, r_idx, 1)
            btn = QPushButton("Browse...")
            btn.clicked.connect(lambda _chk=False, e=edit: self._browse_dir(e))
            l_grid.addWidget(btn, r_idx, 2)

        log_card.root_layout.addLayout(l_grid)
        layout.addWidget(log_card)

        # --- SAVE / APPLY BAR ---
        action_row = QHBoxLayout()
        action_row.addStretch()
        self.btn_apply = QPushButton("Save & Apply Settings")
        self.btn_apply.setProperty("class", "PrimaryBtn")
        self.btn_apply.clicked.connect(self._save_and_apply)
        action_row.addWidget(self.btn_apply)
        layout.addLayout(action_row)

        self._draft_accent: Optional[str] = self.settings.custom_accent_color
        self._draft_graph_colors: Dict[str, str] = dict(self.settings.custom_graph_colors)
        self.load_from_settings(self.settings)

    def load_from_settings(self, s: AppSettings) -> None:
        self.settings = s
        self._draft_accent = s.custom_accent_color
        self._draft_graph_colors = dict(s.custom_graph_colors)

        for i in range(self.theme_combo.count()):
            if self.theme_combo.itemData(i) == s.theme:
                self.theme_combo.setCurrentIndex(i)
        for i in range(self.layout_combo.count()):
            if self.layout_combo.itemData(i) == s.layout_mode:
                self.layout_combo.setCurrentIndex(i)
        self.accent_preview.setText(s.custom_accent_color or "Theme Default")
        self.opacity_slider.setValue(int(round(s.window_opacity * 100)))
        self.anim_check.setChecked(s.animations_enabled)

        for i in range(self.interval_combo.count()):
            if int(self.interval_combo.itemData(i)) == s.refresh_interval_ms:
                self.interval_combo.setCurrentIndex(i)
        for i in range(self.history_combo.count()):
            if int(self.history_combo.itemData(i)) == s.graph_history_seconds:
                self.history_combo.setCurrentIndex(i)
        for i in range(self.temp_unit_combo.count()):
            if self.temp_unit_combo.itemData(i) == s.temperature_unit:
                self.temp_unit_combo.setCurrentIndex(i)

        self.tray_enabled_chk.setChecked(s.tray_enabled)
        self.min_to_tray_chk.setChecked(s.minimize_to_tray)
        self.start_min_chk.setChecked(s.start_minimized)
        self.autostart_chk.setChecked(s.autostart_enabled)
        for k, chk in self.tray_metric_chks.items():
            chk.setChecked(k in s.tray_metrics)

        for k, chk in self.metric_chks.items():
            chk.setChecked(s.visible_metrics.get(k, True))

        self.auto_log_chk.setChecked(s.auto_start_logging)
        self.csv_dir_edit.setText(s.csv_export_dir)
        self.json_dir_edit.setText(s.json_export_dir)
        self.log_dir_edit.setText(s.log_dir)
        self._refresh_graph_color_buttons()

    def _refresh_graph_color_buttons(self) -> None:
        pal = get_theme_palette(str(self.theme_combo.currentData()), self._draft_accent)
        for key, btn in self._graph_color_btns.items():
            c = self._draft_graph_colors.get(key) or pal.default_graph_colors.get(key, pal.accent)
            btn.setStyleSheet(f"border-left: 6px solid {c};")

    def _pick_accent_color(self) -> None:
        initial = QColor(self._draft_accent) if self._draft_accent else QColor("#00E5FF")
        color = QColorDialog.getColor(initial, self, "Choose Accent Color")
        if color.isValid():
            self._draft_accent = color.name().upper()
            self.accent_preview.setText(self._draft_accent)
            self._refresh_graph_color_buttons()

    def _reset_accent_color(self) -> None:
        self._draft_accent = None
        self.accent_preview.setText("Theme Default")
        self._refresh_graph_color_buttons()

    def _pick_graph_color(self, key: str) -> None:
        pal = get_theme_palette(str(self.theme_combo.currentData()), self._draft_accent)
        cur = self._draft_graph_colors.get(key) or pal.default_graph_colors.get(key, pal.accent)
        color = QColorDialog.getColor(QColor(cur), self, f"Choose Color for {HISTORY_METRICS[key][0]}")
        if color.isValid():
            self._draft_graph_colors[key] = color.name().upper()
            self._refresh_graph_color_buttons()

    def _reset_graph_colors(self) -> None:
        self._draft_graph_colors.clear()
        self._refresh_graph_color_buttons()

    def _browse_dir(self, edit: QLineEdit) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Directory", edit.text())
        if folder:
            edit.setText(folder)

    def _save_and_apply(self) -> None:
        s = self.settings
        s.theme = str(self.theme_combo.currentData())
        s.layout_mode = str(self.layout_combo.currentData())
        s.custom_accent_color = self._draft_accent
        s.custom_graph_colors = dict(self._draft_graph_colors)
        s.window_opacity = self.opacity_slider.value() / 100.0
        s.animations_enabled = self.anim_check.isChecked()

        s.refresh_interval_ms = int(self.interval_combo.currentData())
        s.graph_history_seconds = int(self.history_combo.currentData())
        s.temperature_unit = str(self.temp_unit_combo.currentData())
        s.power_unit = str(self.power_unit_combo.currentData())

        s.tray_enabled = self.tray_enabled_chk.isChecked()
        s.minimize_to_tray = self.min_to_tray_chk.isChecked()
        s.start_minimized = self.start_min_chk.isChecked()
        s.autostart_enabled = self.autostart_chk.isChecked()
        s.tray_metrics = [k for k, c in self.tray_metric_chks.items() if c.isChecked()]

        for k, c in self.metric_chks.items():
            s.visible_metrics[k] = c.isChecked()

        s.auto_start_logging = self.auto_log_chk.isChecked()
        s.csv_export_dir = self.csv_dir_edit.text().strip() or s.csv_export_dir
        s.json_export_dir = self.json_dir_edit.text().strip() or s.json_export_dir
        s.log_dir = self.log_dir_edit.text().strip() or s.log_dir

        self._sync_autostart_desktop(s.autostart_enabled)
        self.config_mgr.save(s)
        self.settings_applied.emit(s)

    @staticmethod
    def _sync_autostart_desktop(enabled: bool) -> None:
        """Manage optional user-level XDG autostart entry when explicitly toggled."""
        autostart_file = Path.home() / ".config" / "autostart" / "titan-monitor.desktop"
        if not enabled:
            if autostart_file.exists():
                try:
                    autostart_file.unlink()
                except OSError:
                    pass
            return

        project_root = Path(__file__).resolve().parent.parent
        venv_py = project_root / ".venv" / "bin" / "python3"
        py_exec = str(venv_py) if venv_py.exists() else "python3"
        entry = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=TITAN MONITOR\n"
            "Comment=Advanced Linux CPU & GPU Monitoring Suite\n"
            f"Exec={py_exec} {project_root / 'main.py'}\n"
            f"Icon={project_root / 'assets' / 'icons' / 'titan-monitor.svg'}\n"
            "Terminal=false\n"
            "Categories=System;Monitor;\n"
        )
        try:
            autostart_file.parent.mkdir(parents=True, exist_ok=True)
            autostart_file.write_text(entry, encoding="utf-8")
        except OSError:
            pass
