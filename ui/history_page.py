"""Performance History page: all 10 real-time graphs, time ranges, CSV/JSON logging & session viewer."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.config import AppSettings
from core.data_logger import DataLogger
from core.history_buffer import HistoryBuffer, SeriesStats
from core.models import TelemetrySnapshot
from themes import ThemePalette
from ui.components.live_graph import LiveGraphWidget
from ui.components.metric_card import TitanCard


TIME_RANGES = [
    ("30 seconds", 30),
    ("1 minute", 60),
    ("5 minutes", 300),
    ("15 minutes", 900),
    ("30 minutes", 1800),
    ("1 hour", 3600),
]


class HistoryPage(QWidget):
    """Full 10-graph real-time monitoring suite and session logger/exporter."""

    pause_toggled = Signal(bool)
    time_range_changed = Signal(int)

    def __init__(
        self,
        settings: AppSettings,
        history: HistoryBuffer,
        logger: DataLogger,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.history = history
        self.logger = logger
        self._paused = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Toolbar card
        bar_card = TitanCard("REAL-TIME PERFORMANCE HISTORY & LOGGING")
        row = QHBoxLayout()
        row.setSpacing(8)

        row.addWidget(QLabel("Time Range:"))
        self.range_combo = QComboBox()
        for label, secs in TIME_RANGES:
            self.range_combo.addItem(label, secs)
        self._sync_range_combo(settings.graph_history_seconds)
        self.range_combo.currentIndexChanged.connect(self._on_range_changed)
        row.addWidget(self.range_combo)

        self.btn_pause = QPushButton("Pause Graphs")
        self.btn_pause.clicked.connect(self._toggle_pause)
        row.addWidget(self.btn_pause)

        self.btn_export_csv = QPushButton("Export Graph CSV")
        self.btn_export_csv.clicked.connect(self._export_graph_csv)
        row.addWidget(self.btn_export_csv)

        row.addStretch()

        self.btn_log_toggle = QPushButton("Start Session Log")
        self.btn_log_toggle.setProperty("class", "PrimaryBtn")
        self.btn_log_toggle.clicked.connect(self._toggle_logging)
        row.addWidget(self.btn_log_toggle)

        self.btn_save_log_csv = QPushButton("Export Log CSV")
        self.btn_save_log_csv.clicked.connect(self._export_log_csv)
        self.btn_save_log_json = QPushButton("Export Log JSON")
        self.btn_save_log_json.clicked.connect(self._export_log_json)
        row.addWidget(self.btn_save_log_csv)
        row.addWidget(self.btn_save_log_json)

        self.log_status = QLabel("Logger Idle")
        self.log_status.setProperty("class", "StatusBadge")
        row.addWidget(self.log_status)

        bar_card.root_layout.addLayout(row)
        layout.addWidget(bar_card)

        # Tabs: Live Graphs | Previous Sessions
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        # Tab 1: Scrollable 2-column grid of all 10 required graphs
        graphs_scroll = QScrollArea()
        graphs_scroll.setWidgetResizable(True)
        graphs_container = QWidget()
        graphs_scroll.setWidget(graphs_container)
        g_grid = QGridLayout(graphs_container)
        g_grid.setContentsMargins(10, 10, 10, 10)
        g_grid.setSpacing(12)

        t_unit = settings.temp_unit_label
        self.graphs: Dict[str, LiveGraphWidget] = {
            "cpu_util": LiveGraphWidget("cpu_util", "CPU Utilization History", "%", is_percent=True, min_height=205),
            "cpu_temp": LiveGraphWidget("cpu_temp", "CPU Temperature History", t_unit, min_height=205),
            "cpu_clock": LiveGraphWidget("cpu_clock", "CPU Clock Speed History", "MHz", min_height=205),
            "cpu_power": LiveGraphWidget("cpu_power", "CPU Power Consumption History", "W", min_height=205),
            "gpu_util": LiveGraphWidget("gpu_util", "GPU Utilization History", "%", is_percent=True, min_height=205),
            "gpu_temp": LiveGraphWidget("gpu_temp", "GPU Temperature History", t_unit, min_height=205),
            "gpu_clock": LiveGraphWidget("gpu_clock", "GPU Core Clock History", "MHz", min_height=205),
            "gpu_power": LiveGraphWidget("gpu_power", "GPU Power Consumption History", "W", min_height=205),
            "gpu_mem": LiveGraphWidget("gpu_mem", "GPU Memory Usage History", "MB", min_height=205),
            "ram_util": LiveGraphWidget("ram_util", "RAM Usage History", "%", is_percent=True, min_height=205),
        }
        for idx, gw in enumerate(self.graphs.values()):
            g_grid.addWidget(gw, idx // 2, idx % 2)

        self.tabs.addTab(graphs_scroll, "Real-Time Telemetry Graphs (10)")

        # Tab 2: Previous Monitoring Sessions Viewer
        sessions_tab = QWidget()
        s_lay = QVBoxLayout(sessions_tab)
        s_lay.setContentsMargins(10, 10, 10, 10)
        s_lay.setSpacing(10)

        s_top = QHBoxLayout()
        s_top.addWidget(QLabel("Saved Monitoring Sessions"))
        s_top.addStretch()
        btn_refresh_sess = QPushButton("Refresh Sessions")
        btn_refresh_sess.clicked.connect(self.refresh_sessions_list)
        s_top.addWidget(btn_refresh_sess)
        s_lay.addLayout(s_top)

        self.sessions_table = QTableWidget(0, 4)
        self.sessions_table.setHorizontalHeaderLabels(["Session ID", "Started At", "Samples", "File Path"])
        self.sessions_table.setAlternatingRowColors(True)
        self.sessions_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sessions_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.sessions_table.verticalHeader().setVisible(False)
        self.sessions_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.sessions_table.itemSelectionChanged.connect(self._on_session_selected)
        s_lay.addWidget(self.sessions_table, 1)

        self.session_preview = QTableWidget(0, 7)
        self.session_preview.setHorizontalHeaderLabels([
            "Timestamp", "CPU %", "CPU Temp", "CPU Power", "GPU %", "GPU Temp", "RAM %"
        ])
        self.session_preview.setAlternatingRowColors(True)
        self.session_preview.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.session_preview.verticalHeader().setVisible(False)
        self.session_preview.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        s_lay.addWidget(self.session_preview, 1)

        self.tabs.addTab(sessions_tab, "Saved Log Sessions")
        self.refresh_sessions_list()

    def _sync_range_combo(self, secs: int) -> None:
        for i in range(self.range_combo.count()):
            if int(self.range_combo.itemData(i)) == secs:
                self.range_combo.blockSignals(True)
                self.range_combo.setCurrentIndex(i)
                self.range_combo.blockSignals(False)
                break

    def _on_range_changed(self, _idx: int) -> None:
        secs = int(self.range_combo.currentData())
        self.settings.graph_history_seconds = secs
        self.time_range_changed.emit(secs)

    def _toggle_pause(self) -> None:
        self._paused = not self._paused
        self.btn_pause.setText("Resume Graphs" if self._paused else "Pause Graphs")
        self.pause_toggled.emit(self._paused)

    def set_paused_state(self, paused: bool) -> None:
        self._paused = paused
        self.btn_pause.setText("Resume Graphs" if paused else "Pause Graphs")

    def _toggle_logging(self) -> None:
        if self.logger.is_logging:
            saved = self.logger.stop()
            self.btn_log_toggle.setText("Start Session Log")
            self.log_status.setText("Logger Idle")
            self.refresh_sessions_list()
            if saved:
                QMessageBox.information(self, "Session Saved", f"Monitoring log saved to:\n{saved}")
        else:
            sid = self.logger.start()
            self.btn_log_toggle.setText("Stop & Save Log")
            self.log_status.setText(f"Logging: {sid} (0)")

    def _export_graph_csv(self) -> None:
        default_dir = Path(self.settings.csv_export_dir)
        default_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        default_path = str(default_dir / f"titan_history_{stamp}.csv")
        path, _ = QFileDialog.getSaveFileName(self, "Export Graph Data to CSV", default_path, "CSV Files (*.csv)")
        if not path:
            return
        rows = self.history.export_csv(Path(path), window_seconds=self.settings.graph_history_seconds)
        QMessageBox.information(self, "CSV Exported", f"Exported {rows} samples to:\n{path}")

    def _export_log_csv(self) -> None:
        if self.logger.sample_count == 0:
            QMessageBox.warning(self, "No Log Samples", "Start a logging session first to record samples.")
            return
        default_dir = Path(self.settings.csv_export_dir)
        default_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Session Log to CSV", str(default_dir / f"titan_log_{stamp}.csv"), "CSV Files (*.csv)"
        )
        if path:
            self.logger.save_csv(Path(path))
            QMessageBox.information(self, "Log Exported", f"Saved CSV log to:\n{path}")

    def _export_log_json(self) -> None:
        if self.logger.sample_count == 0:
            QMessageBox.warning(self, "No Log Samples", "Start a logging session first to record samples.")
            return
        default_dir = Path(self.settings.json_export_dir)
        default_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Session Log to JSON", str(default_dir / f"titan_log_{stamp}.json"), "JSON Files (*.json)"
        )
        if path:
            self.logger.save_json(Path(path))
            QMessageBox.information(self, "Log Exported", f"Saved JSON log to:\n{path}")

    def refresh_sessions_list(self) -> None:
        sessions = self.logger.list_sessions()
        self.sessions_table.setRowCount(len(sessions))
        for i, s in enumerate(sessions):
            self.sessions_table.setItem(i, 0, QTableWidgetItem(s.session_id))
            self.sessions_table.setItem(i, 1, QTableWidgetItem(s.started_at))
            self.sessions_table.setItem(i, 2, QTableWidgetItem(str(s.sample_count)))
            self.sessions_table.setItem(i, 3, QTableWidgetItem(str(s.path)))

    def _on_session_selected(self) -> None:
        rows = self.sessions_table.selectionModel().selectedRows()
        if not rows:
            return
        path_item = self.sessions_table.item(rows[0].row(), 3)
        if not path_item:
            return
        try:
            data = self.logger.load_session(Path(path_item.text()))
            recs = data.get("records", [])[:300]
            self.session_preview.setRowCount(len(recs))
            for i, r in enumerate(recs):
                vals = [
                    str(r.get("timestamp_iso", "")),
                    f"{r['cpu_util_pct']}%" if r.get("cpu_util_pct") is not None else "N/A",
                    f"{r['cpu_temp_c']} °C" if r.get("cpu_temp_c") is not None else "N/A",
                    f"{r['cpu_power_w']} W" if r.get("cpu_power_w") is not None else "N/A",
                    f"{r['gpu_util_pct']}%" if r.get("gpu_util_pct") is not None else "N/A",
                    f"{r['gpu_temp_c']} °C" if r.get("gpu_temp_c") is not None else "N/A",
                    f"{r['ram_util_pct']}%" if r.get("ram_util_pct") is not None else "N/A",
                ]
                for c, v in enumerate(vals):
                    self.session_preview.setItem(i, c, QTableWidgetItem(v))
        except Exception:
            pass

    def apply_settings(self, settings: AppSettings, palette: ThemePalette) -> None:
        self.settings = settings
        self._sync_range_combo(settings.graph_history_seconds)
        for key, gw in self.graphs.items():
            gw.apply_theme(palette, settings.custom_graph_colors.get(key))
            if key in ("cpu_temp", "gpu_temp"):
                gw.set_unit(settings.temp_unit_label)

    def update_telemetry(self, snap: TelemetrySnapshot) -> None:
        if self.logger.is_logging:
            self.log_status.setText(f"Logging: {self.logger.sample_count} samples")
        win = self.settings.graph_history_seconds
        for key, gw in self.graphs.items():
            x, y, st = self.history.get_series(key, win, snap.timestamp)
            if key in ("cpu_temp", "gpu_temp") and self.settings.temperature_unit == "F":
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
