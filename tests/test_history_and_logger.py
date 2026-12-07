"""Tests for HistoryBuffer, DataLogger, ConfigManager, and Theme engine."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import AppSettings, ConfigManager
from core.data_logger import DataLogger
from core.history_buffer import HistoryBuffer
from core.models import CpuTelemetry, GpuTelemetry, MemoryTelemetry, TelemetrySnapshot
from themes import THEMES, get_theme_palette, load_theme_qss


def test_history_buffer_circular_and_export(tmp_path: Path):
    buf = HistoryBuffer(max_samples=5)
    t0 = time.time() - 10.0
    for i in range(8):
        buf.record(t0 + i, {"cpu_util": float(i * 10), "ram_util": 50.0 + i})

    x, y, stats = buf.get_series("cpu_util", window_seconds=60, now=t0 + 8)
    assert len(x) == 5
    assert y == [30.0, 40.0, 50.0, 60.0, 70.0]
    assert stats.minimum == 30.0
    assert stats.maximum == 70.0
    assert stats.current == 70.0
    assert stats.average == 50.0

    csv_path = tmp_path / "out.csv"
    rows = buf.export_csv(csv_path)
    assert rows == 5
    assert "cpu_util" in csv_path.read_text(encoding="utf-8")


def test_data_logger_session_and_exports(tmp_path: Path):
    logger = DataLogger(tmp_path / "logs")
    sid = logger.start()
    assert logger.is_logging
    assert sid.startswith("titan_session_")

    snap = TelemetrySnapshot(
        timestamp=time.time(),
        cpu=CpuTelemetry(timestamp=time.time(), overall_utilization_pct=25.5, package_temp_c=55.0),
        gpus=[GpuTelemetry(index=0, device_id="0000:05:00.0", name="Test GPU", utilization_pct=15.0, temperature_c=48.0)],
        memory=MemoryTelemetry(timestamp=time.time(), total_bytes=16 * 1024**3, used_bytes=8 * 1024**3, utilization_pct=50.0),
        sensors=[],
    )
    logger.record(snap, 0)
    assert logger.sample_count == 1

    csv_file = tmp_path / "log.csv"
    logger.save_csv(csv_file)
    assert "25.5" in csv_file.read_text(encoding="utf-8")

    saved_json = logger.stop()
    assert saved_json is not None and saved_json.exists()
    sessions = logger.list_sessions()
    assert len(sessions) == 1
    loaded = logger.load_session(saved_json)
    assert loaded["sample_count"] == 1


def test_config_persistence_and_themes(tmp_path: Path):
    cfg_path = tmp_path / "settings.json"
    mgr = ConfigManager(cfg_path)
    mgr.settings.theme = "amd"
    mgr.settings.refresh_interval_ms = 500
    mgr.settings.temperature_unit = "F"
    mgr.settings.custom_accent_color = "#FF00AA"
    assert mgr.save()

    mgr2 = ConfigManager(cfg_path)
    assert mgr2.settings.theme == "amd"
    assert mgr2.settings.refresh_interval_ms == 500
    assert mgr2.settings.temperature_unit == "F"
    assert mgr2.settings.format_temp(100.0, 1) == "212.0 °F"

    for key in THEMES:
        qss = load_theme_qss(key, "#123456")
        assert len(qss) > 200
        pal = get_theme_palette(key, "#123456")
        assert pal.accent == "#123456"
