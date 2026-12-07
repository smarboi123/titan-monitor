"""Typed data models for TITAN MONITOR hardware telemetry and configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any


@dataclass
class CoreTelemetry:
    """Telemetry for a single logical CPU core."""
    index: int
    utilization_pct: float
    freq_mhz: Optional[float] = None
    min_freq_mhz: Optional[float] = None
    max_freq_mhz: Optional[float] = None
    temp_c: Optional[float] = None
    power_w: Optional[float] = None


@dataclass
class CpuTelemetry:
    """Complete CPU telemetry snapshot."""
    timestamp: float
    model_name: str = "Unknown CPU"
    vendor: str = "Unknown"
    architecture: str = "Unknown"
    physical_cores: int = 0
    logical_processors: int = 0
    overall_utilization_pct: float = 0.0
    per_core: List[CoreTelemetry] = field(default_factory=list)

    # Temperatures (Celsius)
    package_temp_c: Optional[float] = None
    core_temps_c: Dict[str, float] = field(default_factory=dict)

    # Frequencies (MHz)
    current_clock_mhz: Optional[float] = None
    min_clock_mhz: Optional[float] = None
    max_clock_mhz: Optional[float] = None
    avg_clock_mhz: Optional[float] = None

    # Power & Voltage
    package_power_w: Optional[float] = None
    package_power_note: Optional[str] = None
    voltage_v: Optional[float] = None

    # Cache & Scaling
    l1_cache: Optional[str] = None
    l2_cache: Optional[str] = None
    l3_cache: Optional[str] = None
    scaling_driver: Optional[str] = None
    scaling_governor: Optional[str] = None
    available_governors: List[str] = field(default_factory=list)
    boost_enabled: Optional[bool] = None

    # Throttling & Load
    load_avg_1m: float = 0.0
    load_avg_5m: float = 0.0
    load_avg_15m: float = 0.0
    thermal_throttling: Optional[bool] = None
    thermal_throttle_count: Optional[int] = None
    freq_throttling: Optional[bool] = None
    throttle_reason: Optional[str] = None


@dataclass
class GpuTelemetry:
    """Telemetry snapshot for a single GPU device."""
    index: int
    device_id: str  # e.g., "0000:05:00.0" or "nvml:0"
    name: str = "Unknown GPU"
    vendor: str = "Unknown"
    backend: str = "sysfs"  # amdgpu, nvml, i915, xe, sysfs
    is_integrated: bool = False

    # Utilization
    utilization_pct: Optional[float] = None
    memory_utilization_pct: Optional[float] = None
    media_utilization_pct: Optional[float] = None

    # Temperatures (Celsius)
    temperature_c: Optional[float] = None
    hotspot_temp_c: Optional[float] = None
    memory_temp_c: Optional[float] = None

    # Clocks (MHz)
    core_clock_mhz: Optional[float] = None
    memory_clock_mhz: Optional[float] = None
    soc_clock_mhz: Optional[float] = None
    fclk_clock_mhz: Optional[float] = None

    # Power & Voltage
    power_w: Optional[float] = None
    power_limit_w: Optional[float] = None
    voltage_v: Optional[float] = None

    # Memory (bytes)
    vram_total_bytes: Optional[int] = None
    vram_used_bytes: Optional[int] = None
    shared_mem_total_bytes: Optional[int] = None
    shared_mem_used_bytes: Optional[int] = None

    # Fan
    fan_speed_pct: Optional[float] = None
    fan_rpm: Optional[int] = None

    # Bus & State
    pcie_link_speed: Optional[str] = None
    pcie_link_width: Optional[str] = None
    pcie_max_speed: Optional[str] = None
    pcie_max_width: Optional[str] = None
    driver_version: Optional[str] = None
    performance_state: Optional[str] = None
    dpm_sclk_levels: List[str] = field(default_factory=list)
    dpm_mclk_levels: List[str] = field(default_factory=list)
    throttle_status: Optional[str] = None


@dataclass
class MemoryTelemetry:
    """RAM and Swap telemetry snapshot."""
    timestamp: float
    total_bytes: int = 0
    used_bytes: int = 0
    available_bytes: int = 0
    free_bytes: int = 0
    cached_bytes: int = 0
    buffers_bytes: int = 0
    utilization_pct: float = 0.0

    swap_total_bytes: int = 0
    swap_used_bytes: int = 0
    swap_free_bytes: int = 0
    swap_pct: float = 0.0

    memory_freq_mhz: Optional[int] = None
    memory_type: Optional[str] = None
    memory_info_note: Optional[str] = None


@dataclass
class SensorReading:
    """Single hardware sensor reading with min/max session tracking."""
    sensor_id: str
    name: str
    category: str  # CPU, GPU, Motherboard, Fans, Voltage, Power, Storage
    chip: str
    unit: str
    current: Optional[float] = None
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    critical: Optional[float] = None
    available: bool = True
    source: str = "hwmon"
    note: Optional[str] = None


@dataclass
class ProcessInfo:
    """Single OS process snapshot."""
    pid: int
    name: str
    username: str
    status: str
    cpu_pct: float
    memory_bytes: int
    memory_pct: float
    gpu_pct: Optional[float] = None
    gpu_memory_bytes: Optional[int] = None
    cmdline: str = ""
    num_threads: int = 0
    create_time: float = 0.0


@dataclass
class HardwareField:
    """Explicitly distinguishes available, unavailable (permission/missing), and unsupported info."""
    label: str
    value: Optional[str]
    status: str = "available"  # "available", "unavailable", "unsupported"
    reason: Optional[str] = None


@dataclass
class TelemetrySnapshot:
    """Unified telemetry bundle emitted on each polling cycle."""
    timestamp: float
    cpu: CpuTelemetry
    gpus: List[GpuTelemetry]
    memory: MemoryTelemetry
    sensors: List[SensorReading]
    errors: List[str] = field(default_factory=list)
    raw_extras: Dict[str, Any] = field(default_factory=dict)
