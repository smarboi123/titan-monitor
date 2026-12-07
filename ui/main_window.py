"""Main application window with 10-page sidebar navigation, top bar, and system tray."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from core.config import AppSettings, ConfigManager
from core.data_logger import DataLogger
from core.hardware_detection import HardwareDetector
from core.history_buffer import HistoryBuffer
from core.models import ProcessInfo, TelemetrySnapshot
from core.system_info import SystemInfoCollector
from core.worker import TelemetryService
from themes import THEMES, get_theme_palette, load_theme_qss
from ui.about_page import AboutPage
from ui.cpu_page import CpuPage
from ui.dashboard import DashboardPage
from ui.gpu_page import GpuPage
from ui.hardware_page import HardwarePage
from ui.history_page import HistoryPage
from ui.memory_page import MemoryPage
from ui.processes_page import ProcessesPage
from ui.sensors_page import SensorsPage
from ui.settings_page import SettingsPage


NAV_ITEMS = [
    ("Dashboard", 0),
    ("CPU", 1),
    ("GPU", 2),
    ("Memory", 3),
    ("Processes", 4),
    ("Sensors", 5),
    ("Hardware Information", 6),
    ("Performance History", 7),
    ("Settings", 8),
    ("About", 9),
]


class TitanMainWindow(QMainWindow):
    """Main desktop window coordinating telemetry worker, pages, themes, and system tray."""

    def __init__(self, config_mgr: Optional[ConfigManager] = None) -> None:
        super().__init__()
        self.setWindowTitle("TITAN MONITOR — Linux Hardware Telemetry Suite")
        self.resize(1340, 860)
        self.setMinimumSize(1040, 680)

        icon_path = Path(__file__).resolve().parent.parent / "assets" / "icons" / "titan-monitor.svg"
        self._app_icon = QIcon(str(icon_path)) if icon_path.exists() else QIcon()
        if not self._app_icon.isNull():
            self.setWindowIcon(self._app_icon)

        self.config_mgr = config_mgr or ConfigManager()
        self.settings: AppSettings = self.config_mgr.settings
        self._paused = False
        self._force_quit = False
        self._latest_snap: Optional[TelemetrySnapshot] = None

        # Core subsystems
        self.detector = HardwareDetector()
        self.caps = self.detector.detect()
        self.history = HistoryBuffer(max_samples=15000)
        self.logger = DataLogger(Path(self.settings.log_dir))
        self.sys_info_collector = SystemInfoCollector(self.caps)

        if self.settings.auto_start_logging:
            self.logger.start()

        # Root layout
        central = QWidget()
        central.setObjectName("CentralRoot")
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- SIDEBAR ---
        self.sidebar = QWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(225)
        sb_lay = QVBoxLayout(self.sidebar)
        sb_lay.setContentsMargins(14, 18, 14, 14)
        sb_lay.setSpacing(6)

        brand = QLabel("TITAN MONITOR")
        brand.setObjectName("BrandTitle")
        sub = QLabel("LINUX HARDWARE TELEMETRY")
        sub.setObjectName("BrandSubtitle")
        sb_lay.addWidget(brand)
        sb_lay.addWidget(sub)
        sb_lay.addSpacing(14)

        self._nav_buttons: List[QPushButton] = []
        for label, idx in NAV_ITEMS:
            btn = QPushButton(label)
            btn.setProperty("class", "NavButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _chk=False, i=idx: self.switch_page(i))
            sb_lay.addWidget(btn)
            self._nav_buttons.append(btn)

        sb_lay.addStretch()
        self.sidebar_status = QLabel("LIVE")
        self.sidebar_status.setProperty("class", "StatusBadge")
        self.sidebar_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_lay.addWidget(self.sidebar_status)
        outer.addWidget(self.sidebar)

        # --- RIGHT AREA (TopBar + Stacked Pages) ---
        right = QWidget()
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(0, 0, 0, 0)
        r_lay.setSpacing(0)

        self.topbar = QWidget()
        self.topbar.setObjectName("TopBar")
        self.topbar.setFixedHeight(52)
        tb_lay = QHBoxLayout(self.topbar)
        tb_lay.setContentsMargins(16, 8, 16, 8)
        tb_lay.setSpacing(10)

        self.page_title_lbl = QLabel("Dashboard")
        self.page_title_lbl.setProperty("class", "CardTitle")
        tb_lay.addWidget(self.page_title_lbl)

        self.quick_summary_lbl = QLabel("Initializing sensors...")
        self.quick_summary_lbl.setProperty("class", "MutedLabel")
        tb_lay.addWidget(self.quick_summary_lbl)
        tb_lay.addStretch()

        tb_lay.addWidget(QLabel("Theme:"))
        self.quick_theme_combo = QComboBox()
        for k, pal in THEMES.items():
            self.quick_theme_combo.addItem(pal.display_name, k)
        self.quick_theme_combo.currentIndexChanged.connect(self._on_quick_theme_changed)
        tb_lay.addWidget(self.quick_theme_combo)

        tb_lay.addWidget(QLabel("Poll:"))
        self.quick_poll_combo = QComboBox()
        for ms in (250, 500, 1000, 2000, 5000):
            self.quick_poll_combo.addItem(f"{ms} ms", ms)
        self.quick_poll_combo.currentIndexChanged.connect(self._on_quick_poll_changed)
        tb_lay.addWidget(self.quick_poll_combo)

        self.btn_pause = QPushButton("Pause")
        self.btn_pause.clicked.connect(self.toggle_pause)
        tb_lay.addWidget(self.btn_pause)

        r_lay.addWidget(self.topbar)

        # --- 10 PAGES ---
        self.stack = QStackedWidget()
        self.dashboard_page = DashboardPage(self.settings)
        self.cpu_page = CpuPage(self.settings)
        self.gpu_page = GpuPage(self.settings)
        self.memory_page = MemoryPage(self.settings)
        self.processes_page = ProcessesPage()
        self.sensors_page = SensorsPage(self.settings)
        self.hardware_page = HardwarePage(self.sys_info_collector)
        self.history_page = HistoryPage(self.settings, self.history, self.logger)
        self.settings_page = SettingsPage(self.config_mgr)
        self.about_page = AboutPage(self.caps)

        for page in (
            self.dashboard_page,
            self.cpu_page,
            self.gpu_page,
            self.memory_page,
            self.processes_page,
            self.sensors_page,
            self.hardware_page,
            self.history_page,
            self.settings_page,
            self.about_page,
        ):
            self.stack.addWidget(page)

        r_lay.addWidget(self.stack, 1)
        outer.addWidget(right, 1)

        # --- WORKER SERVICE ---
        self.service = TelemetryService(
            self.caps, self.history, self.logger, interval_ms=self.settings.refresh_interval_ms
        )
        self.service.worker.snapshot_ready.connect(self._on_snapshot_ready)
        self.service.worker.processes_ready.connect(self._on_processes_ready)
        self.service.worker.error_occurred.connect(self._on_worker_error)
        self.service.set_selected_gpu(self.settings.selected_gpu_index)

        # Wire cross-page signals
        self.dashboard_page.gpu_selected.connect(self._on_gpu_selected)
        self.gpu_page.gpu_selected.connect(self._on_gpu_selected)
        self.processes_page.refresh_requested.connect(self.service.poll_processes_now)
        self.sensors_page.reset_minmax_requested.connect(self.service.reset_sensor_minmax)
        self.history_page.pause_toggled.connect(self.set_paused)
        self.history_page.time_range_changed.connect(self._on_time_range_changed)
        self.settings_page.settings_applied.connect(self.apply_settings)

        # --- SYSTEM TRAY ---
        self.tray_icon: Optional[QSystemTrayIcon] = None
        self._init_tray()

        # Apply theme & initial page
        self.apply_settings(self.settings, save=False)
        self.switch_page(0)
        self.service.start()

    def _init_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray_icon = QSystemTrayIcon(self._app_icon, self)
        menu = QMenu(self)
        act_show = QAction("Show / Restore", self)
        act_show.triggered.connect(self._restore_from_tray)
        act_pause = QAction("Pause / Resume Monitoring", self)
        act_pause.triggered.connect(self.toggle_pause)
        act_quit = QAction("Quit TITAN MONITOR", self)
        act_quit.triggered.connect(self.quit_application)
        menu.addAction(act_show)
        menu.addAction(act_pause)
        menu.addSeparator()
        menu.addAction(act_quit)
        self.tray_icon.setContextMenu(menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        if self.settings.tray_enabled:
            self.tray_icon.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible():
                self.hide()
            else:
                self._restore_from_tray()

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setProperty("active", "true" if i == index else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if 0 <= index < len(NAV_ITEMS):
            self.page_title_lbl.setText(NAV_ITEMS[index][0])
        # Notify worker if Processes tab (index 4) is active
        self.service.set_processes_active(index == 4)

    def _on_gpu_selected(self, idx: int) -> None:
        self.settings.selected_gpu_index = idx
        self.config_mgr.save(self.settings)
        self.service.set_selected_gpu(idx)
        self.dashboard_page.set_gpu_index_silently(idx)
        self.gpu_page.set_gpu_index_silently(idx)
        if self._latest_snap:
            self.dashboard_page.update_telemetry(self._latest_snap, self.history, idx)
            self.gpu_page.update_telemetry(self._latest_snap, self.history, idx)

    def _on_quick_theme_changed(self, _idx: int) -> None:
        theme_key = str(self.quick_theme_combo.currentData())
        if theme_key != self.settings.theme:
            self.settings.theme = theme_key
            self.settings_page.load_from_settings(self.settings)
            self.apply_settings(self.settings, save=True)

    def _on_quick_poll_changed(self, _idx: int) -> None:
        ms = int(self.quick_poll_combo.currentData())
        if ms != self.settings.refresh_interval_ms:
            self.settings.refresh_interval_ms = ms
            self.settings_page.load_from_settings(self.settings)
            self.apply_settings(self.settings, save=True)

    def _on_time_range_changed(self, secs: int) -> None:
        self.settings.graph_history_seconds = secs
        self.config_mgr.save(self.settings)
        self.settings_page.load_from_settings(self.settings)
        if self._latest_snap:
            self._dispatch_snapshot(self._latest_snap)

    def toggle_pause(self) -> None:
        self.set_paused(not self._paused)

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self.service.set_paused(paused)
        self.btn_pause.setText("Resume" if paused else "Pause")
        self.sidebar_status.setText("PAUSED" if paused else "LIVE")
        self.history_page.set_paused_state(paused)

    def apply_settings(self, settings: AppSettings, save: bool = True) -> None:
        self.settings = settings
        if save:
            self.config_mgr.save(settings)

        palette = get_theme_palette(settings.theme, settings.custom_accent_color)
        qss = load_theme_qss(settings.theme, settings.custom_accent_color)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(qss)

        self.setWindowOpacity(max(0.7, min(1.0, settings.window_opacity)))

        # Sync topbar combos
        self.quick_theme_combo.blockSignals(True)
        for i in range(self.quick_theme_combo.count()):
            if self.quick_theme_combo.itemData(i) == settings.theme:
                self.quick_theme_combo.setCurrentIndex(i)
                break
        self.quick_theme_combo.blockSignals(False)

        self.quick_poll_combo.blockSignals(True)
        for i in range(self.quick_poll_combo.count()):
            if int(self.quick_poll_combo.itemData(i)) == settings.refresh_interval_ms:
                self.quick_poll_combo.setCurrentIndex(i)
                break
        self.quick_poll_combo.blockSignals(False)

        self.service.set_interval(settings.refresh_interval_ms)
        self.logger.set_log_dir(Path(settings.log_dir))

        # Tray visibility
        if self.tray_icon is not None:
            if settings.tray_enabled and not self.tray_icon.isVisible():
                self.tray_icon.show()
            elif not settings.tray_enabled and self.tray_icon.isVisible():
                self.tray_icon.hide()

        # Propagate to pages
        self.dashboard_page.apply_settings(settings, palette)
        self.cpu_page.apply_settings(settings, palette)
        self.gpu_page.apply_settings(settings, palette)
        self.memory_page.apply_settings(settings, palette)
        self.sensors_page.apply_settings(settings)
        self.history_page.apply_settings(settings, palette)

        if self._latest_snap:
            self._dispatch_snapshot(self._latest_snap)

    def _on_snapshot_ready(self, snap: TelemetrySnapshot) -> None:
        self._latest_snap = snap
        self._dispatch_snapshot(snap)

    def _dispatch_snapshot(self, snap: TelemetrySnapshot) -> None:
        gpu_idx = self.settings.selected_gpu_index
        g = snap.gpus[gpu_idx] if (snap.gpus and 0 <= gpu_idx < len(snap.gpus)) else (snap.gpus[0] if snap.gpus else None)

        # Topbar live summary
        cpu_t = self.settings.format_temp(snap.cpu.package_temp_c)
        gpu_u = f"{g.utilization_pct:.0f}%" if (g and g.utilization_pct is not None) else "N/A"
        gpu_t = self.settings.format_temp(g.temperature_c if g else None)
        self.quick_summary_lbl.setText(
            f"CPU {snap.cpu.overall_utilization_pct:.0f}% ({cpu_t})  •  "
            f"GPU {gpu_u} ({gpu_t})  •  RAM {snap.memory.utilization_pct:.0f}%"
        )

        # Tray tooltip
        if self.tray_icon is not None and self.tray_icon.isVisible():
            parts = []
            tm = self.settings.tray_metrics
            if "cpu_util" in tm:
                parts.append(f"CPU: {snap.cpu.overall_utilization_pct:.0f}%")
            if "cpu_temp" in tm:
                parts.append(f"CPU Temp: {cpu_t}")
            if "gpu_util" in tm:
                parts.append(f"GPU: {gpu_u}")
            if "gpu_temp" in tm:
                parts.append(f"GPU Temp: {gpu_t}")
            self.tray_icon.setToolTip("TITAN MONITOR\n" + (" | ".join(parts) if parts else "Running"))

        # Update active page (plus always update dashboard/history quickly or active page for lowest CPU!)
        cur_idx = self.stack.currentIndex()
        if cur_idx == 0:
            self.dashboard_page.update_telemetry(snap, self.history, gpu_idx)
        elif cur_idx == 1:
            self.cpu_page.update_telemetry(snap, self.history)
        elif cur_idx == 2:
            self.gpu_page.update_telemetry(snap, self.history, gpu_idx)
        elif cur_idx == 3:
            self.memory_page.update_telemetry(snap, self.history)
        elif cur_idx == 5:
            self.sensors_page.update_sensors(snap.sensors)
        elif cur_idx == 7:
            self.history_page.update_telemetry(snap)

    def _on_processes_ready(self, procs: List[ProcessInfo]) -> None:
        self.processes_page.update_processes(procs)

    def _on_worker_error(self, msg: str) -> None:
        self.quick_summary_lbl.setText(msg)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if (
            not self._force_quit
            and self.settings.tray_enabled
            and self.settings.minimize_to_tray
            and self.tray_icon is not None
            and self.tray_icon.isVisible()
        ):
            self.hide()
            event.ignore()
            return
        self._shutdown()
        event.accept()

    def quit_application(self) -> None:
        self._force_quit = True
        self._shutdown()
        QApplication.quit()

    def _shutdown(self) -> None:
        if self.logger.is_logging:
            self.logger.stop()
        self.service.stop()
        if self.tray_icon is not None:
            self.tray_icon.hide()
