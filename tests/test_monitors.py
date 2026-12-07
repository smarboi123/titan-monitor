"""Tests for hardware detection, monitors, sysfs parsers, and error handling."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.amd_gpu_metrics import parse_amd_gpu_metrics
from core.cpu_monitor import CpuMonitor
from core.gpu_monitor import GpuMonitor
from core.hardware_detection import HardwareCapabilities, HardwareDetector, check_readable, read_int
from core.memory_monitor import MemoryMonitor
from core.process_monitor import ProcessMonitor
from core.sensor_manager import SensorManager
from core.system_info import SystemInfoCollector


def test_hardware_detection_and_cpu_poll():
    detector = HardwareDetector()
    caps = detector.detect()
    assert caps.cpu_logical_cores >= 1
    assert caps.cpu_physical_cores >= 1
    assert caps.cpu_model != ""

    cpu_mon = CpuMonitor(caps)
    snap = cpu_mon.poll()
    assert 0.0 <= snap.overall_utilization_pct <= 100.0
    assert len(snap.per_core) == caps.cpu_logical_cores
    if snap.package_temp_c is not None:
        assert 0.0 < snap.package_temp_c < 130.0


def test_gpu_and_memory_poll():
    caps = HardwareDetector().detect()
    gpu_mon = GpuMonitor(caps)
    gpus = gpu_mon.poll_all()
    assert len(gpus) == len(caps.gpus)
    for g in gpus:
        if g.utilization_pct is not None:
            assert 0.0 <= g.utilization_pct <= 100.0
        if g.temperature_c is not None:
            assert 0.0 < g.temperature_c < 130.0

    mem = MemoryMonitor().poll()
    assert mem.total_bytes > 0
    assert 0.0 <= mem.utilization_pct <= 100.0


def test_sensors_processes_and_sysinfo():
    caps = HardwareDetector().detect()
    gpus = GpuMonitor(caps).poll_all()
    sensors = SensorManager(caps).poll_all(gpus)
    assert isinstance(sensors, list)
    if caps.hwmon_chips:
        assert len(sensors) > 0

    procs = ProcessMonitor(caps).poll()
    assert len(procs) > 5

    report = SystemInfoCollector(caps).collect()
    assert len(report.cpu_fields) >= 10
    assert len(report.system_fields) >= 5


def test_amd_gpu_metrics_parser_handles_sentinels(tmp_path: Path):
    # Construct minimal 128-byte v2.2 gpu_metrics table with 0xFFFF sentinels
    buf = bytearray(128)
    struct.pack_into("<HBB", buf, 0, 128, 2, 2)
    # temp_gfx = 5250 (52.5C), temp_soc = 0xFFFF (N/A), core0 = 6100 (61.0C), rest = 0xFFFF
    struct.pack_into("<12H", buf, 4, 5250, 0xFFFF, 6100, *([0xFFFF] * 9))
    # avg_gfx_activity = 2500 (25.0%), avg_mm = 0, ts = 12345
    struct.pack_into("<HHQ", buf, 28, 2500, 0, 12345)
    # socket_power = 15 W, cpu_power = 8500 mW, soc_power = 1200 mW, gfx_power = 0xFFFF
    struct.pack_into("<12H", buf, 40, 15, 8500, 1200, 0xFFFF, *([0xFFFF] * 8))
    # cur_clks at offset 76: gfx=800, soc=600, uclk=1200, fclk=1200, vclk=0xFFFF, dclk=0xFFFF
    struct.pack_into("<6H", buf, 76, 800, 600, 1200, 1200, 0xFFFF, 0xFFFF)

    p = tmp_path / "gpu_metrics"
    p.write_bytes(bytes(buf))
    parsed = parse_amd_gpu_metrics(p)
    assert parsed is not None
    assert parsed.temperature_gfx_c == 52.5
    assert parsed.temperature_soc_c is None
    assert parsed.temperature_cores_c[0] == 61.0
    assert parsed.gfx_activity_pct == 25.0
    assert parsed.socket_power_w == 15.0
    assert parsed.cpu_power_w == 8.5
    assert parsed.gfx_power_w is None
    assert parsed.current_gfxclk_mhz == 800.0


def test_missing_or_unreadable_paths_safe():
    assert read_int("/nonexistent/sysfs/path/foo") is None
    ok, reason = check_readable("/nonexistent/sysfs/path/foo")
    assert ok is False
    assert reason is not None

    empty_caps = HardwareCapabilities()
    assert GpuMonitor(empty_caps).poll_all() == []
