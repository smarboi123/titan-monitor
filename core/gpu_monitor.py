"""Real-time multi-vendor GPU telemetry monitor (AMD, NVIDIA, Intel)."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from core.amd_gpu_metrics import parse_amd_gpu_metrics
from core.hardware_detection import DetectedGpu, HardwareCapabilities, read_int, read_text
from core.models import GpuTelemetry


class GpuMonitor:
    """Polls telemetry for all detected GPUs across AMD, NVIDIA, and Intel backends."""

    def __init__(self, caps: HardwareCapabilities) -> None:
        self.caps = caps
        self._nvml = None
        self._nvml_driver_version: Optional[str] = None
        self._kernel_amdgpu_ver: Optional[str] = read_text("/sys/module/amdgpu/version")
        self._intel_energy_prev: Dict[str, Tuple[int, float]] = {}

        if caps.nvml_available:
            try:
                import pynvml
                self._nvml = pynvml
                drv = pynvml.nvmlSystemGetDriverVersion()
                if isinstance(drv, bytes):
                    drv = drv.decode("utf-8", errors="replace")
                self._nvml_driver_version = drv
            except Exception:
                self._nvml = None

    def poll_all(self) -> List[GpuTelemetry]:
        """Poll all detected GPUs safely."""
        results: List[GpuTelemetry] = []
        for gpu in self.caps.gpus:
            try:
                if gpu.backend == "nvml" and self._nvml is not None and gpu.nvml_index is not None:
                    results.append(self._poll_nvidia(gpu))
                elif gpu.vendor == "AMD":
                    results.append(self._poll_amd(gpu))
                elif gpu.vendor == "Intel":
                    results.append(self._poll_intel(gpu))
                else:
                    results.append(self._poll_generic_sysfs(gpu))
            except Exception:
                results.append(
                    GpuTelemetry(
                        index=gpu.index,
                        device_id=gpu.device_id,
                        name=gpu.name,
                        vendor=gpu.vendor,
                        backend=gpu.backend,
                        is_integrated=gpu.is_integrated,
                        driver_version=gpu.driver,
                    )
                )
        return results

    def _poll_amd(self, gpu: DetectedGpu) -> GpuTelemetry:
        dev = gpu.sysfs_path
        hw = gpu.hwmon_path
        t = GpuTelemetry(
            index=gpu.index,
            device_id=gpu.device_id,
            name=gpu.name,
            vendor="AMD",
            backend="amdgpu",
            is_integrated=gpu.is_integrated,
            driver_version=f"amdgpu ({self._kernel_amdgpu_ver})" if self._kernel_amdgpu_ver else "amdgpu",
        )

        # 1. Binary gpu_metrics if available
        gm = parse_amd_gpu_metrics(gpu.gpu_metrics_path) if gpu.gpu_metrics_path else None

        # 2. Utilization
        if dev is not None:
            busy = read_int(dev / "gpu_busy_percent")
            if busy is not None:
                t.utilization_pct = float(max(0, min(100, busy)))
            elif gm and gm.gfx_activity_pct is not None:
                t.utilization_pct = max(0.0, min(100.0, gm.gfx_activity_pct))

            mem_busy = read_int(dev / "mem_busy_percent")
            if mem_busy is not None:
                t.memory_utilization_pct = float(max(0, min(100, mem_busy)))

            if gm and gm.mm_activity_pct is not None:
                t.media_utilization_pct = gm.mm_activity_pct

            # VRAM & GTT (Shared) memory
            vram_tot = read_int(dev / "mem_info_vram_total")
            vram_used = read_int(dev / "mem_info_vram_used")
            gtt_tot = read_int(dev / "mem_info_gtt_total")
            gtt_used = read_int(dev / "mem_info_gtt_used")
            t.vram_total_bytes = vram_tot
            t.vram_used_bytes = vram_used
            t.shared_mem_total_bytes = gtt_tot
            t.shared_mem_used_bytes = gtt_used
            if t.memory_utilization_pct is None and vram_tot and vram_used is not None and vram_tot > 0:
                t.memory_utilization_pct = min(100.0, (vram_used / vram_tot) * 100.0)

            # DPM clocks & levels
            sclk_cur, sclk_levels = self._parse_pp_dpm(dev / "pp_dpm_sclk")
            mclk_cur, mclk_levels = self._parse_pp_dpm(dev / "pp_dpm_mclk")
            fclk_cur, _ = self._parse_pp_dpm(dev / "pp_dpm_fclk")
            t.dpm_sclk_levels = sclk_levels
            t.dpm_mclk_levels = mclk_levels
            t.core_clock_mhz = sclk_cur
            t.memory_clock_mhz = mclk_cur
            t.fclk_clock_mhz = fclk_cur

            # PCIe link
            t.pcie_link_speed = read_text(dev / "current_link_speed")
            w = read_text(dev / "current_link_width")
            t.pcie_link_width = f"x{w}" if w else None
            t.pcie_max_speed = read_text(dev / "max_link_speed")
            mw = read_text(dev / "max_link_width")
            t.pcie_max_width = f"x{mw}" if mw else None

            # Performance state
            dpm_state = read_text(dev / "power_dpm_state")
            perf_lvl = read_text(dev / "power_dpm_force_performance_level")
            if dpm_state and perf_lvl:
                t.performance_state = f"{dpm_state} ({perf_lvl})"
            else:
                t.performance_state = dpm_state or perf_lvl

        # 3. hwmon sensors (often fresher instant clocks/power/temps)
        if hw is not None:
            for tfile in sorted(hw.glob("temp*_input")):
                prefix = tfile.name[:-6]
                mc = read_int(tfile)
                if mc is None:
                    continue
                val_c = mc / 1000.0
                if val_c < -50 or val_c > 150:
                    continue
                lbl = (read_text(hw / f"{prefix}_label") or "").lower()
                if "junction" in lbl or "hotspot" in lbl:
                    t.hotspot_temp_c = val_c
                elif "mem" in lbl:
                    t.memory_temp_c = val_c
                elif "edge" in lbl or t.temperature_c is None:
                    t.temperature_c = val_c

            for ffile in sorted(hw.glob("freq*_input")):
                prefix = ffile.name[:-6]
                hz = read_int(ffile)
                if hz is None:
                    continue
                mhz = hz / 1_000_000.0
                lbl = (read_text(hw / f"{prefix}_label") or "").lower()
                if "mclk" in lbl:
                    t.memory_clock_mhz = mhz
                elif "sclk" in lbl or prefix == "freq1":
                    t.core_clock_mhz = mhz

            # Power (uW -> W)
            pwr_uw = read_int(hw / "power1_input")
            if pwr_uw is None:
                pwr_uw = read_int(hw / "power1_average")
            if pwr_uw is not None:
                t.power_w = pwr_uw / 1_000_000.0

            cap_uw = read_int(hw / "power1_cap")
            if cap_uw is not None:
                t.power_limit_w = cap_uw / 1_000_000.0

            # Voltage (vddgfx in mV -> V)
            for ifile in sorted(hw.glob("in*_input")):
                prefix = ifile.name[:-6]
                lbl = (read_text(hw / f"{prefix}_label") or "").lower()
                if "vddgfx" in lbl or prefix == "in0":
                    mv = read_int(ifile)
                    if mv is not None:
                        t.voltage_v = mv / 1000.0
                    break

            # Fan RPM & PWM %
            rpm = read_int(hw / "fan1_input")
            if rpm is not None:
                t.fan_rpm = rpm
            pwm = read_int(hw / "pwm1")
            if pwm is not None and 0 <= pwm <= 255:
                t.fan_speed_pct = (pwm / 255.0) * 100.0

        # 4. Fill remaining gaps from gpu_metrics
        if gm is not None:
            if t.temperature_c is None:
                t.temperature_c = gm.temperature_edge_c
            if t.hotspot_temp_c is None:
                t.hotspot_temp_c = gm.temperature_hotspot_c
            if t.memory_temp_c is None:
                t.memory_temp_c = gm.temperature_mem_c
            if gm.current_gfxclk_mhz is not None and t.core_clock_mhz is None:
                t.core_clock_mhz = gm.current_gfxclk_mhz
            if gm.current_uclk_mhz is not None and t.memory_clock_mhz is None:
                t.memory_clock_mhz = gm.current_uclk_mhz
            if gm.current_socclk_mhz is not None:
                t.soc_clock_mhz = gm.current_socclk_mhz
            if gm.current_fclk_mhz is not None:
                t.fclk_clock_mhz = gm.current_fclk_mhz
            if t.power_w is None:
                t.power_w = gm.gfx_power_w if gm.gfx_power_w is not None else gm.socket_power_w
            if t.fan_rpm is None and gm.fan_speed_rpm is not None:
                t.fan_rpm = gm.fan_speed_rpm
            if gm.throttle_status is not None and gm.throttle_status != 0:
                t.throttle_status = f"0x{gm.throttle_status:X}"

        return t

    @staticmethod
    def _parse_pp_dpm(path: Path) -> Tuple[Optional[float], List[str]]:
        txt = read_text(path)
        if not txt:
            return None, []
        levels: List[str] = []
        active_mhz: Optional[float] = None
        for line in txt.splitlines():
            clean = line.strip()
            if not clean:
                continue
            levels.append(clean)
            if "*" in clean:
                m = re.search(r"(\d+(?:\.\d+)?)\s*mhz", clean, re.IGNORECASE)
                if m:
                    active_mhz = float(m.group(1))
        return active_mhz, levels

    def _poll_nvidia(self, gpu: DetectedGpu) -> GpuTelemetry:
        nvml = self._nvml
        handle = nvml.nvmlDeviceGetHandleByIndex(gpu.nvml_index)
        t = GpuTelemetry(
            index=gpu.index,
            device_id=gpu.device_id,
            name=gpu.name,
            vendor="NVIDIA",
            backend="nvml",
            is_integrated=False,
            driver_version=self._nvml_driver_version or "nvidia",
        )

        def _safe(fn, *args):
            try:
                return fn(*args)
            except Exception:
                return None

        util = _safe(nvml.nvmlDeviceGetUtilizationRates, handle)
        if util is not None:
            t.utilization_pct = float(util.gpu)
            t.memory_utilization_pct = float(util.memory)

        temp = _safe(nvml.nvmlDeviceGetTemperature, handle, nvml.NVML_TEMPERATURE_GPU)
        if temp is not None:
            t.temperature_c = float(temp)

        t.core_clock_mhz = _safe(nvml.nvmlDeviceGetClockInfo, handle, nvml.NVML_CLOCK_GRAPHICS)
        if t.core_clock_mhz is not None:
            t.core_clock_mhz = float(t.core_clock_mhz)
        mem_clk = _safe(nvml.nvmlDeviceGetClockInfo, handle, nvml.NVML_CLOCK_MEM)
        if mem_clk is not None:
            t.memory_clock_mhz = float(mem_clk)

        pwr_mw = _safe(nvml.nvmlDeviceGetPowerUsage, handle)
        if pwr_mw is not None:
            t.power_w = pwr_mw / 1000.0
        plim_mw = _safe(nvml.nvmlDeviceGetEnforcedPowerLimit, handle)
        if plim_mw is not None:
            t.power_limit_w = plim_mw / 1000.0

        mem_info = _safe(nvml.nvmlDeviceGetMemoryInfo, handle)
        if mem_info is not None:
            t.vram_total_bytes = int(mem_info.total)
            t.vram_used_bytes = int(mem_info.used)
            if t.memory_utilization_pct is None and mem_info.total > 0:
                t.memory_utilization_pct = (mem_info.used / mem_info.total) * 100.0

        fan_pct = _safe(nvml.nvmlDeviceGetFanSpeed, handle)
        if fan_pct is not None:
            t.fan_speed_pct = float(fan_pct)

        gen = _safe(nvml.nvmlDeviceGetCurrPcieLinkGeneration, handle)
        width = _safe(nvml.nvmlDeviceGetCurrPcieLinkWidth, handle)
        max_gen = _safe(nvml.nvmlDeviceGetMaxPcieLinkGeneration, handle)
        max_width = _safe(nvml.nvmlDeviceGetMaxPcieLinkWidth, handle)
        if gen is not None:
            t.pcie_link_speed = f"PCIe Gen{gen}"
        if width is not None:
            t.pcie_link_width = f"x{width}"
        if max_gen is not None:
            t.pcie_max_speed = f"PCIe Gen{max_gen}"
        if max_width is not None:
            t.pcie_max_width = f"x{max_width}"

        pstate = _safe(nvml.nvmlDeviceGetPerformanceState, handle)
        if pstate is not None:
            t.performance_state = f"P{pstate}"

        return t

    def _poll_intel(self, gpu: DetectedGpu) -> GpuTelemetry:
        dev = gpu.sysfs_path
        hw = gpu.hwmon_path
        t = GpuTelemetry(
            index=gpu.index,
            device_id=gpu.device_id,
            name=gpu.name,
            vendor="Intel",
            backend=gpu.backend,
            is_integrated=gpu.is_integrated,
            driver_version=gpu.driver,
        )

        if dev is not None:
            # DRM card root is dev.parent / drm / cardX
            card_root = None
            if gpu.drm_card:
                card_root = Path("/sys/class/drm") / gpu.drm_card

            # Core GPU frequency (i915 / xe)
            freq_candidates = [
                card_root / "gt_act_freq_mhz" if card_root else None,
                card_root / "gt_cur_freq_mhz" if card_root else None,
                card_root / "gt" / "gt0" / "rps_act_freq_mhz" if card_root else None,
                card_root / "gt" / "gt0" / "rps_cur_freq_mhz" if card_root else None,
                dev / "tile0" / "gt0" / "freq0" / "act_freq" if dev else None,
                dev / "tile0" / "gt0" / "freq0" / "cur_freq" if dev else None,
            ]
            for cand in freq_candidates:
                if cand is not None and cand.exists():
                    val = read_int(cand)
                    if val is not None:
                        t.core_clock_mhz = float(val)
                        break

            # Discrete Intel Arc VRAM
            vram_tot = read_int(dev / "lmem_total") or read_int(dev / "mem_info_vram_total")
            vram_used = read_int(dev / "lmem_used") or read_int(dev / "mem_info_vram_used")
            t.vram_total_bytes = vram_tot
            t.vram_used_bytes = vram_used
            if vram_tot and vram_used is not None and vram_tot > 0:
                t.memory_utilization_pct = (vram_used / vram_tot) * 100.0

            t.pcie_link_speed = read_text(dev / "current_link_speed")
            w = read_text(dev / "current_link_width")
            t.pcie_link_width = f"x{w}" if w else None

        if hw is not None:
            for tfile in sorted(hw.glob("temp*_input")):
                mc = read_int(tfile)
                if mc is not None:
                    t.temperature_c = mc / 1000.0
                    break
            # Energy counter delta -> Watts
            e_uj = read_int(hw / "energy1_input")
            if e_uj is not None:
                now = time.time()
                prev = self._intel_energy_prev.get(gpu.device_id)
                if prev is not None and (now - prev[1]) > 0.05 and e_uj >= prev[0]:
                    t.power_w = ((e_uj - prev[0]) / 1_000_000.0) / (now - prev[1])
                self._intel_energy_prev[gpu.device_id] = (e_uj, now)
            else:
                p_uw = read_int(hw / "power1_input")
                if p_uw is not None:
                    t.power_w = p_uw / 1_000_000.0

            rpm = read_int(hw / "fan1_input")
            if rpm is not None:
                t.fan_rpm = rpm

        return t

    @staticmethod
    def _poll_generic_sysfs(gpu: DetectedGpu) -> GpuTelemetry:
        return GpuTelemetry(
            index=gpu.index,
            device_id=gpu.device_id,
            name=gpu.name,
            vendor=gpu.vendor,
            backend=gpu.backend,
            is_integrated=gpu.is_integrated,
            driver_version=gpu.driver,
        )
