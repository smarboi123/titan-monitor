"""Asynchronous QThread telemetry worker for non-blocking hardware polling."""

from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import QMetaObject, QObject, QThread, QTimer, Qt, Signal, Slot

from core.cpu_monitor import CpuMonitor
from core.data_logger import DataLogger
from core.gpu_monitor import GpuMonitor
from core.hardware_detection import HardwareCapabilities
from core.history_buffer import HistoryBuffer
from core.memory_monitor import MemoryMonitor
from core.models import TelemetrySnapshot
from core.process_monitor import ProcessMonitor
from core.sensor_manager import SensorManager


class TelemetryWorker(QObject):
    """Runs inside a dedicated QThread and polls hardware sensors on a QTimer."""

    snapshot_ready = Signal(object)   # TelemetrySnapshot
    processes_ready = Signal(object)  # List[ProcessInfo]
    error_occurred = Signal(str)

    def __init__(
        self,
        caps: HardwareCapabilities,
        history: HistoryBuffer,
        logger: DataLogger,
        interval_ms: int = 1000,
    ) -> None:
        super().__init__()
        self.caps = caps
        self.history = history
        self.logger = logger
        self._interval_ms = max(250, interval_ms)
        self._paused = False
        self._selected_gpu_idx = 0
        self._processes_active = False
        self._last_proc_poll = 0.0

        self._cpu_mon: Optional[CpuMonitor] = None
        self._gpu_mon: Optional[GpuMonitor] = None
        self._mem_mon: Optional[MemoryMonitor] = None
        self._sensor_mgr: Optional[SensorManager] = None
        self._proc_mon: Optional[ProcessMonitor] = None
        self._timer: Optional[QTimer] = None

    @Slot()
    def start(self) -> None:
        """Initialize monitors inside worker thread and start polling timer."""
        self._cpu_mon = CpuMonitor(self.caps)
        self._gpu_mon = GpuMonitor(self.caps)
        self._mem_mon = MemoryMonitor()
        self._sensor_mgr = SensorManager(self.caps)

        self._timer = QTimer(self)
        self._timer.setInterval(self._interval_ms)
        self._timer.timeout.connect(self._poll_tick)
        self._timer.start()
        # Immediate first tick
        self._poll_tick()

    @Slot()
    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer.deleteLater()
            self._timer = None

    @Slot(int)
    def set_interval(self, interval_ms: int) -> None:
        self._interval_ms = max(250, int(interval_ms))
        if self._timer is not None:
            self._timer.setInterval(self._interval_ms)

    @Slot(bool)
    def set_paused(self, paused: bool) -> None:
        self._paused = bool(paused)

    @Slot(int)
    def set_selected_gpu(self, gpu_index: int) -> None:
        self._selected_gpu_idx = int(gpu_index)

    @Slot(bool)
    def set_processes_active(self, active: bool) -> None:
        self._processes_active = bool(active)
        if active:
            self.poll_processes_now()

    @Slot()
    def poll_processes_now(self) -> None:
        if self._proc_mon is None:
            self._proc_mon = ProcessMonitor(self.caps)
        try:
            procs = self._proc_mon.poll()
            self._last_proc_poll = time.time()
            self.processes_ready.emit(procs)
        except Exception as exc:
            self.error_occurred.emit(f"Process monitor error: {exc}")

    @Slot()
    def reset_sensor_minmax(self) -> None:
        if self._sensor_mgr is not None:
            self._sensor_mgr.reset_minmax()

    @Slot()
    def _poll_tick(self) -> None:
        if self._paused or self._cpu_mon is None:
            return

        errors = []
        now = time.time()

        try:
            cpu = self._cpu_mon.poll()
        except Exception as exc:
            errors.append(f"CPU poll error: {exc}")
            return

        try:
            gpus = self._gpu_mon.poll_all() if self._gpu_mon else []
        except Exception as exc:
            gpus = []
            errors.append(f"GPU poll error: {exc}")

        try:
            mem = self._mem_mon.poll()
        except Exception as exc:
            errors.append(f"Memory poll error: {exc}")
            return

        try:
            sensors = self._sensor_mgr.poll_all(gpus) if self._sensor_mgr else []
        except Exception as exc:
            sensors = []
            errors.append(f"Sensor poll error: {exc}")

        snap = TelemetrySnapshot(
            timestamp=now,
            cpu=cpu,
            gpus=gpus,
            memory=mem,
            sensors=sensors,
            errors=errors,
        )

        # Record to circular history buffer using selected GPU
        gpu = None
        if gpus:
            gpu = gpus[self._selected_gpu_idx] if 0 <= self._selected_gpu_idx < len(gpus) else gpus[0]

        self.history.record(
            now,
            {
                "cpu_util": cpu.overall_utilization_pct,
                "cpu_temp": cpu.package_temp_c,
                "cpu_clock": cpu.current_clock_mhz,
                "cpu_power": cpu.package_power_w,
                "gpu_util": gpu.utilization_pct if gpu else None,
                "gpu_temp": gpu.temperature_c if gpu else None,
                "gpu_clock": gpu.core_clock_mhz if gpu else None,
                "gpu_power": gpu.power_w if gpu else None,
                "gpu_mem": (gpu.vram_used_bytes / (1024**2)) if (gpu and gpu.vram_used_bytes is not None) else None,
                "ram_util": mem.utilization_pct,
            },
        )

        if self.logger.is_logging:
            self.logger.record(snap, self._selected_gpu_idx)

        self.snapshot_ready.emit(snap)

        # Refresh processes at most every 2s when Processes page is open
        if self._processes_active and (now - self._last_proc_poll) >= 2.0:
            self.poll_processes_now()


class TelemetryService(QObject):
    """Owns the QThread + TelemetryWorker lifecycle with thread-safe queued control signals."""

    _sig_set_interval = Signal(int)
    _sig_set_paused = Signal(bool)
    _sig_set_selected_gpu = Signal(int)
    _sig_set_processes_active = Signal(bool)
    _sig_poll_processes = Signal()
    _sig_reset_minmax = Signal()
    _sig_stop = Signal()

    def __init__(
        self,
        caps: HardwareCapabilities,
        history: HistoryBuffer,
        logger: DataLogger,
        interval_ms: int = 1000,
    ) -> None:
        super().__init__()
        self.thread = QThread()
        self.worker = TelemetryWorker(caps, history, logger, interval_ms=interval_ms)
        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.start)
        self.thread.finished.connect(self.worker.deleteLater)
        self._sig_set_interval.connect(self.worker.set_interval)
        self._sig_set_paused.connect(self.worker.set_paused)
        self._sig_set_selected_gpu.connect(self.worker.set_selected_gpu)
        self._sig_set_processes_active.connect(self.worker.set_processes_active)
        self._sig_poll_processes.connect(self.worker.poll_processes_now)
        self._sig_reset_minmax.connect(self.worker.reset_sensor_minmax)
        self._sig_stop.connect(self.worker.stop)

    def start(self) -> None:
        if not self.thread.isRunning():
            self.thread.start()

    def set_interval(self, interval_ms: int) -> None:
        self._sig_set_interval.emit(interval_ms)

    def set_paused(self, paused: bool) -> None:
        self._sig_set_paused.emit(paused)

    def set_selected_gpu(self, gpu_index: int) -> None:
        self._sig_set_selected_gpu.emit(gpu_index)

    def set_processes_active(self, active: bool) -> None:
        self._sig_set_processes_active.emit(active)

    def poll_processes_now(self) -> None:
        self._sig_poll_processes.emit()

    def reset_sensor_minmax(self) -> None:
        self._sig_reset_minmax.emit()

    def stop(self) -> None:
        if self.thread.isRunning():
            QMetaObject.invokeMethod(
                self.worker, "stop", Qt.ConnectionType.BlockingQueuedConnection
            )
            self.thread.quit()
            self.thread.wait(2000)
