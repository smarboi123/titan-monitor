"""Hardware detection, sysfs helpers, and PCI/sensor discovery for TITAN MONITOR."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# --- Safe sysfs / file helpers ---

def read_text(path: Path | str) -> Optional[str]:
    """Safely read and strip a sysfs or proc text file."""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except (OSError, PermissionError):
        return None


def read_int(path: Path | str) -> Optional[int]:
    """Safely read an integer from a sysfs file."""
    txt = read_text(path)
    if txt is None or txt == "":
        return None
    try:
        return int(txt, 0) if txt.startswith("0x") else int(txt)
    except ValueError:
        return None


def read_float(path: Path | str) -> Optional[float]:
    """Safely read a float from a sysfs file."""
    txt = read_text(path)
    if txt is None or txt == "":
        return None
    try:
        return float(txt)
    except ValueError:
        return None


def check_readable(path: Path | str) -> Tuple[bool, Optional[str]]:
    """Check whether a path exists and is readable, returning (ok, reason)."""
    p = Path(path)
    if not p.exists():
        return False, "not exposed by kernel/hardware"
    try:
        with p.open("rb") as f:
            f.read(1)
        return True, None
    except PermissionError:
        return False, "permission denied (requires elevated privileges or udev/tmpfiles rule)"
    except OSError as exc:
        return False, str(exc)


# --- PCI ID database lookup ---

_PCI_IDS_CACHE: Optional[Dict[Tuple[str, str], Tuple[str, str]]] = None


def _find_pci_ids_file() -> Optional[Path]:
    for candidate in (
        Path("/usr/share/hwdata/pci.ids"),
        Path("/usr/share/misc/pci.ids"),
        Path("/usr/share/pci.ids"),
    ):
        if candidate.exists():
            return candidate
    return None


def lookup_pci_names(vendor_hex: str, device_hex: str) -> Tuple[str, str]:
    """Resolve PCI vendor and device names from pci.ids.

    vendor_hex / device_hex may be like '0x1002' or '1002'.
    """
    v_id = vendor_hex.lower().replace("0x", "").zfill(4)
    d_id = device_hex.lower().replace("0x", "").zfill(4)

    vendor_map = {
        "1002": "AMD / ATI",
        "10de": "NVIDIA",
        "8086": "Intel",
    }
    vendor_name = vendor_map.get(v_id, f"Vendor 0x{v_id}")
    device_name = f"Device 0x{d_id}"

    pci_path = _find_pci_ids_file()
    if pci_path is None:
        return vendor_name, device_name

    try:
        current_vendor: Optional[str] = None
        found_vendor = False
        with pci_path.open("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if not line or line.startswith("#"):
                    continue
                if not line.startswith("\t"):
                    if found_vendor:
                        break
                    parts = line.rstrip("\n").split("  ", 1)
                    if len(parts) == 2 and parts[0].strip().lower() == v_id:
                        vendor_name = parts[1].strip()
                        current_vendor = v_id
                        found_vendor = True
                elif found_vendor and current_vendor == v_id and not line.startswith("\t\t"):
                    stripped = line.lstrip("\t").rstrip("\n")
                    parts = stripped.split("  ", 1)
                    if len(parts) == 2 and parts[0].strip().lower() == d_id:
                        device_name = parts[1].strip()
                        break
    except OSError:
        pass

    return vendor_name, device_name


# --- Detected device descriptors ---

@dataclass
class DetectedGpu:
    """Metadata for a detected GPU device."""
    index: int
    device_id: str          # PCI slot like "0000:05:00.0" or "nvml:0"
    name: str
    vendor: str             # "AMD", "NVIDIA", "Intel", or vendor string
    vendor_id: str          # e.g. "0x1002"
    pci_device_id: str      # e.g. "0x15e7"
    subsystem_vendor_id: Optional[str] = None
    subsystem_device_id: Optional[str] = None
    driver: str = "unknown"
    backend: str = "sysfs"  # "amdgpu", "nvml", "i915", "xe", "sysfs"
    drm_card: Optional[str] = None
    sysfs_path: Optional[Path] = None
    hwmon_path: Optional[Path] = None
    gpu_metrics_path: Optional[Path] = None
    nvml_index: Optional[int] = None
    is_integrated: bool = False
    vbios_version: Optional[str] = None


@dataclass
class HwmonChip:
    """Discovered /sys/class/hwmon/hwmon* chip."""
    hwmon_dir: Path
    name: str
    pci_slot: Optional[str] = None


@dataclass
class HardwareCapabilities:
    """Summary of detected hardware and monitoring interfaces."""
    cpu_model: str = "Unknown CPU"
    cpu_vendor: str = "Unknown"
    cpu_arch: str = "x86_64"
    cpu_physical_cores: int = 1
    cpu_logical_cores: int = 1
    cpu_l1_cache: Optional[str] = None
    cpu_l2_cache: Optional[str] = None
    cpu_l3_cache: Optional[str] = None
    cpu_hwmon_paths: List[HwmonChip] = field(default_factory=list)
    rapl_available: bool = False
    rapl_note: Optional[str] = None

    gpus: List[DetectedGpu] = field(default_factory=list)
    hwmon_chips: List[HwmonChip] = field(default_factory=list)

    nvml_available: bool = False
    nvml_note: Optional[str] = None
    pyamdgpuinfo_available: bool = False
    sensors_cli_available: bool = False
    glxinfo_available: bool = False
    vulkaninfo_available: bool = False


class HardwareDetector:
    """Detects CPU, GPUs, hwmon chips, RAPL, and external telemetry backends."""

    def __init__(self) -> None:
        self._caps: Optional[HardwareCapabilities] = None

    def detect(self, force_refresh: bool = False) -> HardwareCapabilities:
        """Run full hardware discovery (cached after first call unless forced)."""
        if self._caps is not None and not force_refresh:
            return self._caps

        caps = HardwareCapabilities()
        caps.sensors_cli_available = shutil.which("sensors") is not None
        caps.glxinfo_available = shutil.which("glxinfo") is not None
        caps.vulkaninfo_available = shutil.which("vulkaninfo") is not None

        try:
            import pyamdgpuinfo  # noqa: F401
            caps.pyamdgpuinfo_available = True
        except Exception:
            caps.pyamdgpuinfo_available = False

        caps.hwmon_chips = self._discover_hwmon()
        self._detect_cpu(caps)
        self._detect_rapl(caps)
        caps.gpus = self._detect_gpus(caps)

        self._caps = caps
        return caps

    def _discover_hwmon(self) -> List[HwmonChip]:
        chips: List[HwmonChip] = []
        hwmon_root = Path("/sys/class/hwmon")
        if not hwmon_root.exists():
            return chips
        for entry in sorted(hwmon_root.iterdir()):
            if not entry.name.startswith("hwmon"):
                continue
            name = read_text(entry / "name") or entry.name
            pci_slot = None
            uevent = read_text(entry / "device" / "uevent")
            if uevent:
                m = re.search(r"PCI_SLOT_NAME=([^\s]+)", uevent)
                if m:
                    pci_slot = m.group(1)
            chips.append(HwmonChip(hwmon_dir=entry, name=name, pci_slot=pci_slot))
        return chips

    def _detect_cpu(self, caps: HardwareCapabilities) -> None:
        import platform
        import psutil

        caps.cpu_arch = platform.machine() or "Unknown"
        caps.cpu_physical_cores = psutil.cpu_count(logical=False) or 1
        caps.cpu_logical_cores = psutil.cpu_count(logical=True) or 1

        cpuinfo = read_text("/proc/cpuinfo") or ""
        vendor_id = ""
        model_name = ""
        for line in cpuinfo.splitlines():
            if line.startswith("vendor_id") and not vendor_id:
                vendor_id = line.split(":", 1)[1].strip()
            elif line.startswith("model name") and not model_name:
                model_name = line.split(":", 1)[1].strip()
            if vendor_id and model_name:
                break

        if "AMD" in vendor_id:
            caps.cpu_vendor = "AMD"
        elif "Intel" in vendor_id:
            caps.cpu_vendor = "Intel"
        elif vendor_id:
            caps.cpu_vendor = vendor_id

        if model_name:
            caps.cpu_model = model_name
        else:
            caps.cpu_model = platform.processor() or "Unknown CPU"

        # Cache topology from lscpu (fast and accurate for shared vs per-core instances)
        l1, l2, l3 = self._read_cpu_caches()
        caps.cpu_l1_cache = l1
        caps.cpu_l2_cache = l2
        caps.cpu_l3_cache = l3

        cpu_chip_names = {"k10temp", "zenpower", "coretemp", "cpu_thermal", "acpitz", "amd_energy"}
        caps.cpu_hwmon_paths = [
            c for c in caps.hwmon_chips if c.name.lower() in cpu_chip_names
        ]

    @staticmethod
    def _read_cpu_caches() -> Tuple[Optional[str], Optional[str], Optional[str]]:
        try:
            out = subprocess.check_output(
                ["lscpu"], text=True, stderr=subprocess.DEVNULL, timeout=3
            )
            l1d = l1i = l2 = l3 = None
            for line in out.splitlines():
                if ":" not in line:
                    continue
                k, v = [p.strip() for p in line.split(":", 1)]
                if k == "L1d cache":
                    l1d = v
                elif k == "L1i cache":
                    l1i = v
                elif k == "L2 cache":
                    l2 = v
                elif k == "L3 cache":
                    l3 = v
            l1 = None
            if l1d and l1i:
                l1 = f"{l1d} D / {l1i} I"
            elif l1d or l1i:
                l1 = l1d or l1i
            return l1, l2, l3
        except Exception:
            return None, None, None

    @staticmethod
    def _detect_rapl(caps: HardwareCapabilities) -> None:
        rapl_root = Path("/sys/class/powercap")
        if not rapl_root.exists():
            caps.rapl_available = False
            caps.rapl_note = "powercap/RAPL not exposed by kernel"
            return

        pkg_energy = rapl_root / "intel-rapl:0" / "energy_uj"
        if not pkg_energy.exists():
            # Search any intel-rapl:*
            candidates = sorted(rapl_root.glob("intel-rapl:*/energy_uj"))
            if not candidates:
                caps.rapl_available = False
                caps.rapl_note = "No RAPL energy counters exposed"
                return
            pkg_energy = candidates[0]

        ok, reason = check_readable(pkg_energy)
        caps.rapl_available = ok
        caps.rapl_note = reason

    def _detect_gpus(self, caps: HardwareCapabilities) -> List[DetectedGpu]:
        gpus: List[DetectedGpu] = []
        nvml_by_pci: Dict[str, Tuple[int, str]] = {}

        # 1. Probe NVML (NVIDIA)
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", FutureWarning)
                import pynvml
            pynvml.nvmlInit()
            count = pynvml.nvmlDeviceGetCount()
            caps.nvml_available = True
            for i in range(count):
                handle = pynvml.nvmlDeviceGetHandleByIndex(i)
                pci_info = pynvml.nvmlDeviceGetPciInfo(handle)
                bus_id = pci_info.busId
                if isinstance(bus_id, bytes):
                    bus_id = bus_id.decode("utf-8", errors="replace")
                bus_id = bus_id.lower()
                # Normalize 00000000:01:00.0 -> 0000:01:00.0
                if len(bus_id) > 12 and bus_id.startswith("00000000:"):
                    bus_id = bus_id[4:]
                raw_name = pynvml.nvmlDeviceGetName(handle)
                if isinstance(raw_name, bytes):
                    raw_name = raw_name.decode("utf-8", errors="replace")
                nvml_by_pci[bus_id] = (i, raw_name)
        except Exception as exc:
            caps.nvml_available = False
            caps.nvml_note = f"NVML unavailable ({exc.__class__.__name__})"

        # 2. Scan /sys/class/drm/card*
        drm_root = Path("/sys/class/drm")
        seen_pci: set[str] = set()
        idx = 0

        if drm_root.exists():
            card_dirs = sorted(
                [
                    p for p in drm_root.iterdir()
                    if re.fullmatch(r"card\d+", p.name)
                ],
                key=lambda p: int(p.name[4:]),
            )
            for card in card_dirs:
                dev = card / "device"
                if not dev.exists():
                    continue
                uevent = read_text(dev / "uevent") or ""
                pci_slot = None
                driver = "unknown"
                m_slot = re.search(r"PCI_SLOT_NAME=([^\s]+)", uevent)
                if m_slot:
                    pci_slot = m_slot.group(1).lower()
                m_drv = re.search(r"DRIVER=([^\s]+)", uevent)
                if m_drv:
                    driver = m_drv.group(1)

                vendor_id = read_text(dev / "vendor") or ""
                device_id = read_text(dev / "device") or ""
                sub_vendor = read_text(dev / "subsystem_vendor")
                sub_device = read_text(dev / "subsystem_device")

                # Skip virtual/dummy devices without PCI vendor unless needed
                if not vendor_id and not pci_slot:
                    continue

                if pci_slot and pci_slot in seen_pci:
                    continue
                if pci_slot:
                    seen_pci.add(pci_slot)

                v_low = vendor_id.lower()
                if v_low == "0x1002":
                    vendor = "AMD"
                elif v_low == "0x10de":
                    vendor = "NVIDIA"
                elif v_low == "0x8086":
                    vendor = "Intel"
                else:
                    vendor, _ = lookup_pci_names(vendor_id, device_id)

                _, pci_dev_name = lookup_pci_names(vendor_id, device_id)
                display_name = pci_dev_name

                # Match hwmon under device/hwmon/hwmon*
                hwmon_path = None
                hwmon_sub = dev / "hwmon"
                if hwmon_sub.exists():
                    subs = sorted(hwmon_sub.glob("hwmon*"))
                    if subs:
                        hwmon_path = subs[0]

                nvml_idx = None
                backend = driver if driver in ("amdgpu", "i915", "xe") else "sysfs"
                if pci_slot and pci_slot in nvml_by_pci:
                    nvml_idx, display_name = nvml_by_pci[pci_slot]
                    backend = "nvml"
                elif vendor == "AMD":
                    display_name = self._refine_amd_gpu_name(pci_dev_name, caps.cpu_model)

                gpu_metrics_path = dev / "gpu_metrics"
                if not gpu_metrics_path.exists():
                    gpu_metrics_path = None

                vbios = read_text(dev / "vbios_version")

                # Heuristic for integrated GPU (APU / Intel iGPU)
                is_igpu = self._is_integrated_gpu(vendor, dev, display_name)

                gpus.append(
                    DetectedGpu(
                        index=idx,
                        device_id=pci_slot or card.name,
                        name=display_name,
                        vendor=vendor,
                        vendor_id=vendor_id,
                        pci_device_id=device_id,
                        subsystem_vendor_id=sub_vendor,
                        subsystem_device_id=sub_device,
                        driver=driver,
                        backend=backend,
                        drm_card=card.name,
                        sysfs_path=dev,
                        hwmon_path=hwmon_path,
                        gpu_metrics_path=gpu_metrics_path,
                        nvml_index=nvml_idx,
                        is_integrated=is_igpu,
                        vbios_version=vbios,
                    )
                )
                idx += 1

        # 3. Add any NVML GPUs not already matched via DRM (e.g. headless compute GPUs)
        for bus_id, (nvml_idx, raw_name) in nvml_by_pci.items():
            if bus_id not in seen_pci:
                gpus.append(
                    DetectedGpu(
                        index=idx,
                        device_id=bus_id,
                        name=raw_name,
                        vendor="NVIDIA",
                        vendor_id="0x10de",
                        pci_device_id="nvml",
                        driver="nvidia",
                        backend="nvml",
                        nvml_index=nvml_idx,
                        is_integrated=False,
                    )
                )
                idx += 1

        return gpus

    @staticmethod
    def _refine_amd_gpu_name(pci_name: str, cpu_model: str) -> str:
        # e.g., pci.ids calls Barcelo just "Barcelo"
        if "Radeon" in pci_name or "AMD" in pci_name:
            return pci_name
        if "Radeon Graphics" in cpu_model:
            return f"AMD Radeon Graphics ({pci_name})"
        return f"AMD Radeon ({pci_name})"

    @staticmethod
    def _is_integrated_gpu(vendor: str, dev_path: Path, name: str) -> bool:
        if vendor == "Intel" and "Arc" not in name:
            return True
        if vendor == "AMD":
            vram_total = read_int(dev_path / "mem_info_vram_total")
            gtt_total = read_int(dev_path / "mem_info_gtt_total")
            # Typical APU carved VRAM is <= 2 GiB while GTT is half of system RAM
            if vram_total is not None and gtt_total is not None:
                if vram_total <= 2 * 1024**3 and gtt_total > vram_total:
                    return True
        return False
