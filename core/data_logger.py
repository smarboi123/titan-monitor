"""Session telemetry logger with CSV/JSON export and session history browser."""

from __future__ import annotations

import csv
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.models import TelemetrySnapshot


@dataclass
class LogSessionSummary:
    """Metadata for a saved monitoring log session."""
    session_id: str
    path: Path
    started_at: str
    sample_count: int
    file_size_bytes: int
    fmt: str


class DataLogger:
    """Records telemetry snapshots during active logging sessions and exports CSV/JSON."""

    def __init__(self, log_dir: Path) -> None:
        self.log_dir = Path(log_dir)
        self.is_logging: bool = False
        self.session_id: Optional[str] = None
        self.started_ts: Optional[float] = None
        self._records: List[Dict[str, Any]] = []
        self._session_file: Optional[Path] = None

    def set_log_dir(self, log_dir: Path) -> None:
        self.log_dir = Path(log_dir)

    def start(self) -> str:
        """Start a new monitoring log session and return its session_id."""
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.started_ts = time.time()
        stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(self.started_ts))
        self.session_id = f"titan_session_{stamp}"
        self._records = []
        self._session_file = self.log_dir / f"{self.session_id}.json"
        self.is_logging = True
        return self.session_id

    def record(self, snap: TelemetrySnapshot, selected_gpu_idx: int = 0) -> None:
        """Append a flattened telemetry record if logging is active."""
        if not self.is_logging:
            return

        gpu = None
        if snap.gpus:
            if 0 <= selected_gpu_idx < len(snap.gpus):
                gpu = snap.gpus[selected_gpu_idx]
            else:
                gpu = snap.gpus[0]

        rec: Dict[str, Any] = {
            "timestamp_epoch": round(snap.timestamp, 3),
            "timestamp_iso": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(snap.timestamp)),
            "cpu_util_pct": round(snap.cpu.overall_utilization_pct, 2),
            "cpu_temp_c": round(snap.cpu.package_temp_c, 2) if snap.cpu.package_temp_c is not None else None,
            "cpu_clock_mhz": round(snap.cpu.current_clock_mhz, 1) if snap.cpu.current_clock_mhz is not None else None,
            "cpu_power_w": round(snap.cpu.package_power_w, 2) if snap.cpu.package_power_w is not None else None,
            "ram_used_mb": round(snap.memory.used_bytes / (1024**2), 1),
            "ram_util_pct": round(snap.memory.utilization_pct, 2),
            "swap_used_mb": round(snap.memory.swap_used_bytes / (1024**2), 1),
            "gpu_name": gpu.name if gpu else None,
            "gpu_util_pct": round(gpu.utilization_pct, 2) if (gpu and gpu.utilization_pct is not None) else None,
            "gpu_temp_c": round(gpu.temperature_c, 2) if (gpu and gpu.temperature_c is not None) else None,
            "gpu_core_clock_mhz": round(gpu.core_clock_mhz, 1) if (gpu and gpu.core_clock_mhz is not None) else None,
            "gpu_mem_clock_mhz": round(gpu.memory_clock_mhz, 1) if (gpu and gpu.memory_clock_mhz is not None) else None,
            "gpu_power_w": round(gpu.power_w, 2) if (gpu and gpu.power_w is not None) else None,
            "gpu_vram_used_mb": round(gpu.vram_used_bytes / (1024**2), 1) if (gpu and gpu.vram_used_bytes is not None) else None,
        }
        self._records.append(rec)

    def stop(self) -> Optional[Path]:
        """Stop logging and save the session locally as JSON. Returns saved file path."""
        if not self.is_logging:
            return None
        self.is_logging = False
        if not self._session_file:
            return None
        return self.save_json(self._session_file)

    @property
    def sample_count(self) -> int:
        return len(self._records)

    def save_json(self, filepath: Path) -> Path:
        """Save current session records to JSON."""
        filepath = Path(filepath)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "session_id": self.session_id or filepath.stem,
            "started_at": time.strftime(
                "%Y-%m-%dT%H:%M:%S",
                time.localtime(self.started_ts or time.time()),
            ),
            "sample_count": len(self._records),
            "records": self._records,
        }
        filepath.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return filepath

    def save_csv(self, filepath: Path) -> Path:
        """Export current session records to CSV."""
        filepath = Path(filepath)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        if not self._records:
            filepath.write_text("", encoding="utf-8")
            return filepath

        fieldnames = list(self._records[0].keys())
        with filepath.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(self._records)
        return filepath

    def list_sessions(self) -> List[LogSessionSummary]:
        """List saved JSON monitoring sessions in log_dir (newest first)."""
        if not self.log_dir.exists():
            return []
        sessions: List[LogSessionSummary] = []
        for p in sorted(self.log_dir.glob("titan_session_*.json"), reverse=True):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                sessions.append(
                    LogSessionSummary(
                        session_id=str(data.get("session_id", p.stem)),
                        path=p,
                        started_at=str(data.get("started_at", "Unknown")),
                        sample_count=int(data.get("sample_count", len(data.get("records", [])))),
                        file_size_bytes=p.stat().st_size,
                        fmt="json",
                    )
                )
            except Exception:
                continue
        return sessions

    @staticmethod
    def load_session(filepath: Path) -> Dict[str, Any]:
        """Load a previously saved session JSON file."""
        return json.loads(Path(filepath).read_text(encoding="utf-8"))
