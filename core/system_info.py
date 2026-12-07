"""Static & semi-static hardware information collector for the HARDWARE tab."""

from __future__ import annotations

import json
import platform
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import psutil

from core.hardware_detection import HardwareCapabilities, read_int, read_text
from core.models import HardwareField


@dataclass
class StorageDeviceInfo:
    name: str
    model: str
    size_bytes: int
    transport: str
    media_type: str  # SSD / HDD / NVMe


@dataclass
class GpuStaticInfo:
    index: int
    name: str
    fields: List[HardwareField] = field(default_factory=list)


@dataclass
class SystemHardwareReport:
    cpu_fields: List[HardwareField] = field(default_factory=list)
    cpu_flags: List[str] = field(default_factory=list)
    gpus: List[GpuStaticInfo] = field(default_factory=list)
    system_fields: List[HardwareField] = field(default_factory=list)
    storage_devices: List[StorageDeviceInfo] = field(default_factory=list)


def _fmt_bytes(num_bytes: int) -> str:
    val = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if val < 1024.0 or unit == "TiB":
            return f"{val:.2f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{num_bytes} B"


def _infer_cpu_microarchitecture(vendor: str, family: Optional[int], model: Optional[int]) -> Optional[str]:
    if vendor == "AMD" and family is not None:
        if family == 23:  # 0x17
            if model is not None and model >= 48:
                return "Zen 2"
            return "Zen / Zen+"
        if family == 25:  # 0x19
            if model in (80,):
                return "Zen 3 (Cezanne / Barcelo)"
            if model in (33, 64, 68):
                return "Zen 3 / Zen 3+"
            if model in (97, 116, 117):
                return "Zen 4"
            return "Zen 3 / Zen 4 (Family 19h)"
        if family == 26:  # 0x1A
            return "Zen 5 (Family 1Ah)"
    if vendor == "Intel" and family == 6 and model is not None:
        intel_map = {
            142: "Kaby Lake / Whiskey Lake / Comet Lake",
            158: "Kaby Lake / Coffee Lake",
            140: "Tiger Lake",
            141: "Tiger Lake-H",
            167: "Rocket Lake",
            151: "Alder Lake",
            154: "Alder Lake-P/U",
            183: "Raptor Lake",
            186: "Raptor Lake-P",
            170: "Meteor Lake",
            198: "Arrow Lake",
        }
        return intel_map.get(model, f"Intel Core (Family 6, Model {model})")
    return None


class SystemInfoCollector:
    """Collects detailed CPU, GPU, Motherboard, OS, and Storage specs."""

    def __init__(self, caps: HardwareCapabilities) -> None:
        self.caps = caps

    def collect(self) -> SystemHardwareReport:
        report = SystemHardwareReport()
        report.cpu_fields, report.cpu_flags = self._collect_cpu()
        report.gpus = self._collect_gpus()
        report.system_fields = self._collect_system()
        report.storage_devices = self._collect_storage()
        return report

    def _collect_cpu(self) -> tuple[List[HardwareField], List[str]]:
        cpuinfo = read_text("/proc/cpuinfo") or ""
        family: Optional[int] = None
        model_num: Optional[int] = None
        stepping: Optional[str] = None
        microcode: Optional[str] = None
        flags: List[str] = []

        for line in cpuinfo.splitlines():
            if ":" not in line:
                continue
            k, v = [p.strip() for p in line.split(":", 1)]
            if k == "cpu family" and family is None:
                try:
                    family = int(v)
                except ValueError:
                    pass
            elif k == "model" and model_num is None:
                try:
                    model_num = int(v)
                except ValueError:
                    pass
            elif k == "stepping" and stepping is None:
                stepping = v
            elif k == "microcode" and microcode is None:
                microcode = v
            elif k == "flags" and not flags:
                flags = v.split()

        uarch = _infer_cpu_microarchitecture(self.caps.cpu_vendor, family, model_num)

        cpufreq0 = Path("/sys/devices/system/cpu/cpu0/cpufreq")
        cur_khz = read_int(cpufreq0 / "scaling_cur_freq")
        max_khz = read_int(cpufreq0 / "cpuinfo_max_freq")
        min_khz = read_int(cpufreq0 / "cpuinfo_min_freq")
        driver = read_text(cpufreq0 / "scaling_driver")
        gov = read_text(cpufreq0 / "scaling_governor")
        avail_gov = read_text(cpufreq0 / "scaling_available_governors")
        epp = read_text(cpufreq0 / "energy_performance_preference")
        boost_raw = read_int("/sys/devices/system/cpu/cpufreq/boost")

        fields = [
            HardwareField("Full Identification", self.caps.cpu_model),
            HardwareField("Manufacturer", self.caps.cpu_vendor),
            HardwareField("Architecture", self.caps.cpu_arch),
            HardwareField(
                "Microarchitecture",
                uarch,
                status="available" if uarch else "unavailable",
                reason=None if uarch else f"Not in lookup table (Family={family}, Model={model_num})",
            ),
            HardwareField(
                "Core / Thread Config",
                f"{self.caps.cpu_physical_cores} Physical Cores / {self.caps.cpu_logical_cores} Logical Threads",
            ),
            HardwareField(
                "Family / Model / Stepping",
                f"Family {family}, Model {model_num}, Stepping {stepping}"
                if family is not None else None,
                status="available" if family is not None else "unavailable",
            ),
            HardwareField(
                "Microcode Revision",
                microcode,
                status="available" if microcode else "unavailable",
            ),
            HardwareField(
                "L1 Cache",
                self.caps.cpu_l1_cache,
                status="available" if self.caps.cpu_l1_cache else "unavailable",
            ),
            HardwareField(
                "L2 Cache",
                self.caps.cpu_l2_cache,
                status="available" if self.caps.cpu_l2_cache else "unavailable",
            ),
            HardwareField(
                "L3 Cache",
                self.caps.cpu_l3_cache,
                status="available" if self.caps.cpu_l3_cache else "unavailable",
            ),
            HardwareField(
                "Base / Min Clock",
                f"{min_khz / 1000.0:.0f} MHz" if min_khz else None,
                status="available" if min_khz else "unavailable",
            ),
            HardwareField(
                "Max Boost Clock",
                f"{max_khz / 1000.0:.0f} MHz" if max_khz else None,
                status="available" if max_khz else "unavailable",
            ),
            HardwareField(
                "Current Clock (CPU 0)",
                f"{cur_khz / 1000.0:.0f} MHz" if cur_khz else None,
                status="available" if cur_khz else "unavailable",
            ),
            HardwareField(
                "Scaling Driver",
                driver,
                status="available" if driver else "unavailable",
            ),
            HardwareField(
                "Active Governor",
                gov,
                status="available" if gov else "unavailable",
            ),
            HardwareField(
                "Available Governors",
                avail_gov,
                status="available" if avail_gov else "unavailable",
            ),
            HardwareField(
                "Energy Performance Pref",
                epp,
                status="available" if epp else "unsupported",
                reason=None if epp else "EPP only exposed on amd-pstate-epp / intel_pstate",
            ),
            HardwareField(
                "Turbo / Frequency Boost",
                ("Enabled" if boost_raw else "Disabled") if boost_raw is not None else None,
                status="available" if boost_raw is not None else "unavailable",
            ),
            HardwareField(
                "Instruction Sets",
                f"{len(flags)} flags detected (see badge grid below)" if flags else None,
                status="available" if flags else "unavailable",
            ),
        ]
        return fields, flags

    def _collect_gpus(self) -> List[GpuStaticInfo]:
        gl_info = self._query_glxinfo()
        vk_devices = self._query_vulkaninfo()

        result: List[GpuStaticInfo] = []
        for gpu in self.caps.gpus:
            fields: List[HardwareField] = [
                HardwareField("Full Identification", gpu.name),
                HardwareField("Vendor", gpu.vendor),
                HardwareField("Type", "Integrated GPU (APU/iGPU)" if gpu.is_integrated else "Discrete GPU"),
                HardwareField("PCI Slot", gpu.device_id),
                HardwareField("PCI Vendor ID", gpu.vendor_id or None, status="available" if gpu.vendor_id else "unavailable"),
                HardwareField("PCI Device ID", gpu.pci_device_id or None, status="available" if gpu.pci_device_id else "unavailable"),
                HardwareField(
                    "Subsystem IDs",
                    f"{gpu.subsystem_vendor_id}:{gpu.subsystem_device_id}"
                    if gpu.subsystem_vendor_id and gpu.subsystem_device_id else None,
                    status="available" if (gpu.subsystem_vendor_id and gpu.subsystem_device_id) else "unavailable",
                ),
                HardwareField("Kernel Driver", gpu.driver),
                HardwareField(
                    "VBIOS Version",
                    gpu.vbios_version,
                    status="available" if gpu.vbios_version else "unavailable",
                    reason=None if gpu.vbios_version else "Not exposed by driver sysfs",
                ),
            ]

            # VRAM Capacity
            vram_bytes: Optional[int] = None
            gtt_bytes: Optional[int] = None
            if gpu.sysfs_path:
                vram_bytes = read_int(gpu.sysfs_path / "mem_info_vram_total") or read_int(gpu.sysfs_path / "lmem_total")
                gtt_bytes = read_int(gpu.sysfs_path / "mem_info_gtt_total")
            elif gpu.nvml_index is not None and self.caps.nvml_available:
                try:
                    import pynvml
                    h = pynvml.nvmlDeviceGetHandleByIndex(gpu.nvml_index)
                    vram_bytes = int(pynvml.nvmlDeviceGetMemoryInfo(h).total)
                except Exception:
                    pass

            fields.append(
                HardwareField(
                    "Dedicated VRAM Capacity",
                    _fmt_bytes(vram_bytes) if vram_bytes else None,
                    status="available" if vram_bytes else ("unsupported" if gpu.is_integrated else "unavailable"),
                    reason=None if vram_bytes else ("Uses shared system memory" if gpu.is_integrated else "Not reported"),
                )
            )
            if gtt_bytes:
                fields.append(HardwareField("Shared GTT Memory", _fmt_bytes(gtt_bytes)))

            # Architecture / OpenGL / Vulkan matching
            vk_match = None
            for vd in vk_devices:
                if gpu.vendor_id and vd.get("vendorID", "").lower() == gpu.vendor_id.lower():
                    if not gpu.pci_device_id or vd.get("deviceID", "").lower() == gpu.pci_device_id.lower():
                        vk_match = vd
                        break
            if vk_match is None and len(vk_devices) == 1:
                vk_match = vk_devices[0]

            arch_val = None
            if gl_info.get("renderer_arch"):
                arch_val = gl_info["renderer_arch"]
            elif gpu.backend == "nvml":
                arch_val = self._query_nvml_arch(gpu.nvml_index)

            fields.append(
                HardwareField(
                    "GPU Architecture",
                    arch_val,
                    status="available" if arch_val else "unavailable",
                    reason=None if arch_val else "Architecture string not exposed by driver",
                )
            )

            fields.append(
                HardwareField(
                    "OpenGL Version",
                    gl_info.get("opengl_version"),
                    status="available" if gl_info.get("opengl_version") else "unavailable",
                    reason=gl_info.get("error") if not gl_info.get("opengl_version") else None,
                )
            )
            if gl_info.get("mesa_version"):
                fields.append(HardwareField("Mesa / Renderer", gl_info["mesa_version"]))

            fields.append(
                HardwareField(
                    "Vulkan Support & Version",
                    f"Supported — API {vk_match['apiVersion']} ({vk_match.get('driverName', 'unknown')})"
                    if vk_match else None,
                    status="available" if vk_match else "unavailable",
                    reason=None if vk_match else "vulkaninfo unavailable or no matching Vulkan ICD",
                )
            )

            # Compute capabilities
            compute_str, compute_status, compute_reason = self._query_compute_capability(gpu, vk_match)
            fields.append(
                HardwareField(
                    "Compute Capabilities",
                    compute_str,
                    status=compute_status,
                    reason=compute_reason,
                )
            )

            result.append(GpuStaticInfo(index=gpu.index, name=gpu.name, fields=fields))
        return result

    @staticmethod
    def _query_nvml_arch(nvml_index: Optional[int]) -> Optional[str]:
        if nvml_index is None:
            return None
        try:
            import pynvml
            h = pynvml.nvmlDeviceGetHandleByIndex(nvml_index)
            arch_id = pynvml.nvmlDeviceGetArchitecture(h)
            arch_map = {
                2: "Kepler", 3: "Maxwell", 4: "Pascal", 5: "Volta",
                6: "Turing", 7: "Ampere", 8: "Ada Lovelace", 9: "Hopper", 10: "Blackwell",
            }
            return arch_map.get(arch_id, f"NVML Arch {arch_id}")
        except Exception:
            return None

    @staticmethod
    def _query_compute_capability(gpu, vk_match) -> tuple[Optional[str], str, Optional[str]]:
        if gpu.backend == "nvml" and gpu.nvml_index is not None:
            try:
                import pynvml
                h = pynvml.nvmlDeviceGetHandleByIndex(gpu.nvml_index)
                major, minor = pynvml.nvmlDeviceGetCudaComputeCapability(h)
                return f"CUDA Compute Capability {major}.{minor}", "available", None
            except Exception:
                pass
        caps = []
        if vk_match:
            caps.append(f"Vulkan {vk_match.get('apiVersion', '')} Compute")
        if Path("/dev/kfd").exists() and gpu.vendor == "AMD":
            caps.append("ROCm/KFD node present")
        if caps:
            return ", ".join(caps), "available", None
        return None, "unavailable", "No CUDA/ROCm/Vulkan compute metadata detected"

    @staticmethod
    def _query_glxinfo() -> Dict[str, str]:
        res: Dict[str, str] = {}
        try:
            proc = subprocess.run(
                ["glxinfo", "-B"], capture_output=True, text=True, timeout=3
            )
            if proc.returncode != 0:
                res["error"] = "glxinfo failed (no active X/GLX display)"
                return res
            core = compat = mesa = renderer_arch = None
            for line in proc.stdout.splitlines():
                s = line.strip()
                if s.startswith("Max core profile version:"):
                    core = s.split(":", 1)[1].strip()
                elif s.startswith("Max compat profile version:"):
                    compat = s.split(":", 1)[1].strip()
                elif s.startswith("Device:"):
                    m = re.search(r"\(([^)]+)\)", s)
                    if m:
                        renderer_arch = m.group(1)
                elif s.startswith("Version:") and "Mesa" not in (mesa or ""):
                    mesa = f"Mesa {s.split(':', 1)[1].strip()}"
            if core or compat:
                res["opengl_version"] = f"Core {core or 'N/A'} / Compat {compat or 'N/A'}"
            if mesa:
                res["mesa_version"] = mesa
            if renderer_arch:
                res["renderer_arch"] = renderer_arch
        except FileNotFoundError:
            res["error"] = "glxinfo not installed (mesa-utils)"
        except Exception as exc:
            res["error"] = str(exc)
        return res

    @staticmethod
    def _query_vulkaninfo() -> List[Dict[str, str]]:
        devices: List[Dict[str, str]] = []
        try:
            proc = subprocess.run(
                ["vulkaninfo", "--summary"], capture_output=True, text=True, timeout=4
            )
            if proc.returncode != 0:
                return devices
            current: Optional[Dict[str, str]] = None
            for line in proc.stdout.splitlines():
                s = line.strip()
                if re.match(r"^GPU\d+:$", s):
                    if current:
                        devices.append(current)
                    current = {}
                elif current is not None and "=" in s:
                    k, v = [p.strip() for p in s.split("=", 1)]
                    current[k] = v
            if current:
                devices.append(current)
            # Exclude CPU llvmpipe device unless no hardware GPU
            hw = [d for d in devices if d.get("deviceType") != "PHYSICAL_DEVICE_TYPE_CPU"]
            return hw if hw else devices
        except Exception:
            return []

    def _collect_system(self) -> List[HardwareField]:
        dmi = Path("/sys/class/dmi/id")
        board_vendor = read_text(dmi / "board_vendor")
        board_name = read_text(dmi / "board_name")
        sys_vendor = read_text(dmi / "sys_vendor")
        product_name = read_text(dmi / "product_name")
        bios_ver = read_text(dmi / "bios_version")
        bios_date = read_text(dmi / "bios_date")

        distro_name = None
        os_rel = read_text("/etc/os-release")
        if os_rel:
            for line in os_rel.splitlines():
                if line.startswith("PRETTY_NAME="):
                    distro_name = line.split("=", 1)[1].strip().strip('"')
                    break

        uptime_sec = max(0, int(time.time() - psutil.boot_time()))
        days, rem = divmod(uptime_sec, 86400)
        hrs, rem = divmod(rem, 3600)
        mins, secs = divmod(rem, 60)
        uptime_str = f"{days}d {hrs:02d}h {mins:02d}m {secs:02d}s"

        vm = psutil.virtual_memory()

        return [
            HardwareField(
                "System / Product",
                f"{sys_vendor or ''} {product_name or ''}".strip() or None,
                status="available" if (sys_vendor or product_name) else "unavailable",
            ),
            HardwareField(
                "Motherboard Manufacturer",
                board_vendor,
                status="available" if board_vendor else "unavailable",
            ),
            HardwareField(
                "Motherboard Model",
                board_name,
                status="available" if board_name else "unavailable",
            ),
            HardwareField(
                "BIOS / UEFI Version",
                f"{bios_ver} ({bios_date})" if bios_ver and bios_date else bios_ver,
                status="available" if bios_ver else "unavailable",
            ),
            HardwareField("Linux Kernel", f"{platform.release()} ({platform.machine()})"),
            HardwareField(
                "Distribution",
                distro_name or platform.platform(),
            ),
            HardwareField("System Uptime", uptime_str),
            HardwareField("Total Physical RAM", _fmt_bytes(vm.total)),
        ]

    @staticmethod
    def _collect_storage() -> List[StorageDeviceInfo]:
        devices: List[StorageDeviceInfo] = []
        try:
            proc = subprocess.run(
                ["lsblk", "-J", "-b", "-d", "-o", "NAME,MODEL,SIZE,TYPE,TRAN,ROTA"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if proc.returncode == 0:
                data = json.loads(proc.stdout)
                for blk in data.get("blockdevices", []):
                    if blk.get("type") != "disk":
                        continue
                    name = str(blk.get("name") or "")
                    if name.startswith("loop") or name.startswith("zram"):
                        continue
                    size = int(blk.get("size") or 0)
                    tran = (blk.get("tran") or "").upper() or "Unknown"
                    rota = blk.get("rota")
                    if tran == "NVME":
                        mtype = "NVMe SSD"
                    elif rota is False or str(rota) == "0":
                        mtype = "SSD"
                    elif rota is True or str(rota) == "1":
                        mtype = "HDD"
                    else:
                        mtype = "Disk"
                    devices.append(
                        StorageDeviceInfo(
                            name=f"/dev/{name}",
                            model=(blk.get("model") or "Generic Disk").strip(),
                            size_bytes=size,
                            transport=tran,
                            media_type=mtype,
                        )
                    )
        except Exception:
            pass
        return devices
