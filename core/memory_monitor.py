"""Real-time RAM & Swap telemetry monitor using psutil, /proc/meminfo, and optional SMBIOS/udev."""

from __future__ import annotations

import re
import subprocess
import time
from typing import Optional, Tuple

import psutil

from core.hardware_detection import read_text
from core.models import MemoryTelemetry


class MemoryMonitor:
    """Collects actual system memory, swap, cache, and static memory hardware metadata."""

    def __init__(self) -> None:
        self._mem_freq_mhz, self._mem_type, self._mem_note = self._detect_memory_hardware()

    @staticmethod
    def _detect_memory_hardware() -> Tuple[Optional[int], Optional[str], Optional[str]]:
        """Best-effort non-root lookup of physical RAM type and frequency."""
        # Try udevadm hwdb/properties if populated
        try:
            out = subprocess.check_output(
                ["udevadm", "info", "--export-db"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            freq = None
            mtype = None
            for line in out.splitlines():
                if "MEMORY_DEVICE_" in line:
                    if "_SPEED_MTS=" in line and freq is None:
                        m = re.search(r"=(\d+)", line)
                        if m and int(m.group(1)) > 0:
                            freq = int(m.group(1))
                    elif "_TYPE=" in line and mtype is None:
                        val = line.split("=", 1)[1].strip()
                        if val and val.lower() not in ("unknown", "other"):
                            mtype = val
            if freq or mtype:
                return freq, mtype, None
        except Exception:
            pass

        # Fallback: dmidecode (usually requires root on Linux; never escalate)
        try:
            proc = subprocess.run(
                ["dmidecode", "-t", "memory"],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if proc.returncode == 0 and proc.stdout:
                freq = None
                mtype = None
                for line in proc.stdout.splitlines():
                    s = line.strip()
                    if s.startswith("Type:") and mtype is None:
                        val = s.split(":", 1)[1].strip()
                        if val not in ("Unknown", "Other", ""):
                            mtype = val
                    elif s.startswith("Configured Memory Speed:") and freq is None:
                        m = re.search(r"(\d+)\s*MT/s", s)
                        if m:
                            freq = int(m.group(1))
                    elif s.startswith("Speed:") and freq is None:
                        m = re.search(r"(\d+)\s*MT/s|(\d+)\s*MHz", s)
                        if m:
                            freq = int(m.group(1) or m.group(2))
                if freq or mtype:
                    return freq, mtype, None
        except Exception:
            pass

        return None, None, "Requires root/SMBIOS (/sys/firmware/dmi/tables permission denied)"

    def poll(self) -> MemoryTelemetry:
        now = time.time()
        vm = psutil.virtual_memory()
        sm = psutil.swap_memory()

        # Read Cached / Buffers cleanly from /proc/meminfo if psutil omits or merges them
        cached = getattr(vm, "cached", 0)
        buffers = getattr(vm, "buffers", 0)
        if cached == 0:
            meminfo = read_text("/proc/meminfo") or ""
            for line in meminfo.splitlines():
                if line.startswith("Cached:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        cached = int(parts[1]) * 1024
                elif line.startswith("Buffers:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        buffers = int(parts[1]) * 1024

        return MemoryTelemetry(
            timestamp=now,
            total_bytes=vm.total,
            used_bytes=vm.used,
            available_bytes=vm.available,
            free_bytes=vm.free,
            cached_bytes=cached,
            buffers_bytes=buffers,
            utilization_pct=vm.percent,
            swap_total_bytes=sm.total,
            swap_used_bytes=sm.used,
            swap_free_bytes=sm.free,
            swap_pct=sm.percent,
            memory_freq_mhz=self._mem_freq_mhz,
            memory_type=self._mem_type,
            memory_info_note=self._mem_note,
        )
