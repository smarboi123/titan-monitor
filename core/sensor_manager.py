"""Hardware sensor discovery, categorization, and min/max tracking for TITAN MONITOR."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from core.hardware_detection import HardwareCapabilities, HwmonChip, read_int, read_text
from core.models import GpuTelemetry, SensorReading


SENSOR_CATEGORIES = [
    "CPU",
    "GPU",
    "Motherboard",
    "Fans",
    "Voltage",
    "Power",
    "Storage",
]


class SensorManager:
    """Discovers and polls all hwmon, powercap, and GPU sensors with session min/max tracking."""

    def __init__(self, caps: HardwareCapabilities) -> None:
        self.caps = caps
        self._minmax: Dict[str, Tuple[float, float]] = {}

    def _update_minmax(self, sensor_id: str, val: Optional[float]) -> Tuple[Optional[float], Optional[float]]:
        if val is None:
            prev = self._minmax.get(sensor_id)
            return prev if prev else (None, None)
        prev = self._minmax.get(sensor_id)
        if prev is None:
            self._minmax[sensor_id] = (val, val)
            return val, val
        lo = min(prev[0], val)
        hi = max(prev[1], val)
        self._minmax[sensor_id] = (lo, hi)
        return lo, hi

    def reset_minmax(self) -> None:
        """Reset recorded session minimums and maximums."""
        self._minmax.clear()

    def poll_all(self, gpus: Optional[List[GpuTelemetry]] = None) -> List[SensorReading]:
        """Poll all discovered sensors and return categorized SensorReading items."""
        readings: List[SensorReading] = []

        for chip in self.caps.hwmon_chips:
            readings.extend(self._poll_hwmon_chip(chip))

        # Add RAPL powercap sensor entry (explicitly showing unavailable if permission denied)
        rapl_path = Path("/sys/class/powercap/intel-rapl:0/energy_uj")
        if rapl_path.exists() and not self.caps.rapl_available:
            readings.append(
                SensorReading(
                    sensor_id="powercap:intel-rapl:0",
                    name="CPU Package Energy (RAPL)",
                    category="Power",
                    chip="intel-rapl",
                    unit="W",
                    current=None,
                    minimum=None,
                    maximum=None,
                    available=False,
                    source="powercap",
                    note=self.caps.rapl_note or "Permission denied (0400 root)",
                )
            )

        # Add NVML GPU sensors if NVIDIA GPUs are present (since NVML doesn't use hwmon)
        if gpus:
            for gpu in gpus:
                if gpu.backend == "nvml":
                    readings.extend(self._nvml_gpu_sensors(gpu))

        return readings

    def _nvml_gpu_sensors(self, gpu: GpuTelemetry) -> List[SensorReading]:
        items: List[SensorReading] = []
        prefix = f"nvml:{gpu.index}"
        specs = [
            ("temp", f"{gpu.name} Core Temp", "GPU", "°C", gpu.temperature_c),
            ("power", f"{gpu.name} Power Draw", "Power", "W", gpu.power_w),
            ("fan", f"{gpu.name} Fan Speed", "Fans", "%", gpu.fan_speed_pct),
        ]
        for key, name, cat, unit, val in specs:
            sid = f"{prefix}:{key}"
            lo, hi = self._update_minmax(sid, val)
            items.append(
                SensorReading(
                    sensor_id=sid,
                    name=name,
                    category=cat,
                    chip="nvml",
                    unit=unit,
                    current=val,
                    minimum=lo,
                    maximum=hi,
                    available=val is not None,
                    source="nvml",
                )
            )
        return items

    def _poll_hwmon_chip(self, chip: HwmonChip) -> List[SensorReading]:
        items: List[SensorReading] = []
        d = chip.hwmon_dir
        cname = chip.name.lower()

        # Temperatures (millidegrees C -> °C)
        for f in sorted(d.glob("temp*_input")):
            prefix = f.name[:-6]
            raw = read_int(f)
            label = read_text(d / f"{prefix}_label") or prefix
            crit_raw = read_int(d / f"{prefix}_crit")
            crit = crit_raw / 1000.0 if crit_raw is not None and -50000 < crit_raw < 200000 else None

            val: Optional[float] = None
            avail = True
            note = None
            if raw is None:
                avail = False
                note = "Unreadable"
            else:
                c = raw / 1000.0
                if -50.0 <= c <= 150.0:
                    val = c
                else:
                    avail = False
                    note = f"Out-of-range raw value ({c:.1f} °C)"

            cat = self._classify_temp_chip(cname, label)
            sid = f"hwmon:{d.name}:{prefix}"
            lo, hi = self._update_minmax(sid, val)
            items.append(
                SensorReading(
                    sensor_id=sid,
                    name=f"{chip.name} — {label}",
                    category=cat,
                    chip=chip.name,
                    unit="°C",
                    current=val,
                    minimum=lo,
                    maximum=hi,
                    critical=crit,
                    available=avail,
                    source="hwmon",
                    note=note,
                )
            )

        # Fans (RPM)
        for f in sorted(d.glob("fan*_input")):
            prefix = f.name[:-6]
            raw = read_int(f)
            label = read_text(d / f"{prefix}_label") or prefix
            val = float(raw) if raw is not None else None
            sid = f"hwmon:{d.name}:{prefix}"
            lo, hi = self._update_minmax(sid, val)
            items.append(
                SensorReading(
                    sensor_id=sid,
                    name=f"{chip.name} — {label}",
                    category="Fans",
                    chip=chip.name,
                    unit="RPM",
                    current=val,
                    minimum=lo,
                    maximum=hi,
                    available=val is not None,
                    source="hwmon",
                )
            )

        # Voltages (mV -> V)
        for f in sorted(d.glob("in*_input")):
            prefix = f.name[:-6]
            raw = read_int(f)
            label = read_text(d / f"{prefix}_label") or prefix
            val = raw / 1000.0 if raw is not None else None
            sid = f"hwmon:{d.name}:{prefix}"
            lo, hi = self._update_minmax(sid, val)
            items.append(
                SensorReading(
                    sensor_id=sid,
                    name=f"{chip.name} — {label}",
                    category="Voltage",
                    chip=chip.name,
                    unit="V",
                    current=val,
                    minimum=lo,
                    maximum=hi,
                    available=val is not None,
                    source="hwmon",
                )
            )

        # Power (uW -> W)
        seen_pwr = set()
        for pattern in ("power*_input", "power*_average"):
            for f in sorted(d.glob(pattern)):
                prefix = f.name.split("_")[0]
                if prefix in seen_pwr:
                    continue
                raw = read_int(f)
                if raw is None:
                    continue
                seen_pwr.add(prefix)
                label = read_text(d / f"{prefix}_label") or prefix
                val = raw / 1_000_000.0
                sid = f"hwmon:{d.name}:{prefix}"
                lo, hi = self._update_minmax(sid, val)
                items.append(
                    SensorReading(
                        sensor_id=sid,
                        name=f"{chip.name} — {label}",
                        category="Power",
                        chip=chip.name,
                        unit="W",
                        current=val,
                        minimum=lo,
                        maximum=hi,
                        available=True,
                        source="hwmon",
                    )
                )

        # Current (mA -> A)
        for f in sorted(d.glob("curr*_input")):
            prefix = f.name[:-6]
            raw = read_int(f)
            if raw is None:
                continue
            label = read_text(d / f"{prefix}_label") or prefix
            val = raw / 1000.0
            sid = f"hwmon:{d.name}:{prefix}"
            lo, hi = self._update_minmax(sid, val)
            items.append(
                SensorReading(
                    sensor_id=sid,
                    name=f"{chip.name} — {label}",
                    category="Power",
                    chip=chip.name,
                    unit="A",
                    current=val,
                    minimum=lo,
                    maximum=hi,
                    available=True,
                    source="hwmon",
                )
            )

        # Frequencies exposed on hwmon (e.g. amdgpu sclk/mclk)
        for f in sorted(d.glob("freq*_input")):
            prefix = f.name[:-6]
            raw = read_int(f)
            if raw is None:
                continue
            label = read_text(d / f"{prefix}_label") or prefix
            val = raw / 1_000_000.0
            cat = "GPU" if cname in ("amdgpu", "radeon", "i915", "xe", "nouveau") else "CPU"
            sid = f"hwmon:{d.name}:{prefix}"
            lo, hi = self._update_minmax(sid, val)
            items.append(
                SensorReading(
                    sensor_id=sid,
                    name=f"{chip.name} — {label} Clock",
                    category=cat,
                    chip=chip.name,
                    unit="MHz",
                    current=val,
                    minimum=lo,
                    maximum=hi,
                    available=True,
                    source="hwmon",
                )
            )

        return items

    @staticmethod
    def _classify_temp_chip(cname: str, label: str) -> str:
        lbl = label.lower()
        if cname in ("k10temp", "zenpower", "coretemp", "cpu_thermal"):
            return "CPU"
        if cname in ("amdgpu", "radeon", "nouveau", "i915", "xe"):
            return "GPU"
        if cname in ("nvme", "drivetemp"):
            return "Storage"
        if "cpu" in lbl or "tctl" in lbl or "tdie" in lbl or "package" in lbl:
            return "CPU"
        if "gpu" in lbl or "edge" in lbl or "junction" in lbl:
            return "GPU"
        if "nvme" in lbl or "ssd" in lbl or "hdd" in lbl:
            return "Storage"
        return "Motherboard"
