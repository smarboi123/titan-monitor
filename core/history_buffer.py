"""Thread-safe circular history buffer for real-time telemetry graphs."""

from __future__ import annotations

import csv
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Deque, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class SeriesStats:
    """Summary statistics over the visible time window."""
    current: Optional[float]
    minimum: Optional[float]
    maximum: Optional[float]
    average: Optional[float]
    count: int


# Standard metric keys tracked in history
HISTORY_METRICS: Dict[str, Tuple[str, str]] = {
    "cpu_util": ("CPU Utilization", "%"),
    "cpu_temp": ("CPU Temperature", "°C"),
    "cpu_clock": ("CPU Clock Speed", "MHz"),
    "cpu_power": ("CPU Package Power", "W"),
    "gpu_util": ("GPU Utilization", "%"),
    "gpu_temp": ("GPU Temperature", "°C"),
    "gpu_clock": ("GPU Core Clock", "MHz"),
    "gpu_power": ("GPU Power", "W"),
    "gpu_mem": ("GPU VRAM Used", "MB"),
    "ram_util": ("RAM Utilization", "%"),
}


class HistoryBuffer:
    """Fixed-memory circular buffer storing timestamped metric samples."""

    def __init__(self, max_samples: int = 15000) -> None:
        self._max_samples = max_samples
        self._lock = threading.Lock()
        self._timestamps: Deque[float] = deque(maxlen=max_samples)
        self._series: Dict[str, Deque[Optional[float]]] = {
            key: deque(maxlen=max_samples) for key in HISTORY_METRICS
        }

    def record(self, timestamp: float, values: Dict[str, Optional[float]]) -> None:
        """Append a synchronized sample across all tracked metrics."""
        with self._lock:
            self._timestamps.append(timestamp)
            for key, buf in self._series.items():
                buf.append(values.get(key))

    def get_series(
        self,
        metric_key: str,
        window_seconds: int = 300,
        now: Optional[float] = None,
    ) -> Tuple[List[float], List[float], SeriesStats]:
        """Return relative-seconds timestamps, non-null float values, and stats for window."""
        ref_now = now if now is not None else time.time()
        cutoff = ref_now - float(window_seconds)

        with self._lock:
            ts_list = list(self._timestamps)
            val_buf = self._series.get(metric_key)
            if val_buf is None:
                return [], [], SeriesStats(None, None, None, None, 0)
            val_list = list(val_buf)

        x_vals: List[float] = []
        y_vals: List[float] = []
        for ts, val in zip(ts_list, val_list):
            if ts >= cutoff and val is not None:
                x_vals.append(ts - ref_now)  # negative seconds relative to "now" (0.0)
                y_vals.append(float(val))

        if not y_vals:
            return [], [], SeriesStats(None, None, None, None, 0)

        stats = SeriesStats(
            current=y_vals[-1],
            minimum=min(y_vals),
            maximum=max(y_vals),
            average=sum(y_vals) / len(y_vals),
            count=len(y_vals),
        )
        return x_vals, y_vals, stats

    def clear(self) -> None:
        """Clear all buffered history."""
        with self._lock:
            self._timestamps.clear()
            for buf in self._series.values():
                buf.clear()

    def export_csv(
        self,
        filepath: Path,
        metric_keys: Optional[List[str]] = None,
        window_seconds: Optional[int] = None,
    ) -> int:
        """Export buffered history to CSV. Returns number of rows written."""
        keys = metric_keys or list(HISTORY_METRICS.keys())
        cutoff = (time.time() - float(window_seconds)) if window_seconds else 0.0

        with self._lock:
            ts_list = list(self._timestamps)
            cols = {k: list(self._series[k]) for k in keys if k in self._series}

        filepath.parent.mkdir(parents=True, exist_ok=True)
        rows_written = 0
        with filepath.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            header = ["timestamp_epoch", "timestamp_iso"] + [
                f"{k} ({HISTORY_METRICS[k][1]})" for k in cols
            ]
            writer.writerow(header)

            for idx, ts in enumerate(ts_list):
                if ts < cutoff:
                    continue
                iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(ts))
                row = [f"{ts:.3f}", iso]
                for k in cols:
                    v = cols[k][idx]
                    row.append("" if v is None else f"{v:.3f}")
                writer.writerow(row)
                rows_written += 1

        return rows_written
