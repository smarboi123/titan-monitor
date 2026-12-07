"""Real-time CPU telemetry monitor using psutil, sysfs, hwmon, RAPL, and AMD APU metrics."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import psutil

from core.amd_gpu_metrics import parse_amd_gpu_metrics
from core.hardware_detection import HardwareCapabilities, read_int, read_text
from core.models import CoreTelemetry, CpuTelemetry


class CpuMonitor:
    """Collects actual CPU utilization, clocks, temperatures, power, and throttling state."""

    def __init__(self, caps: HardwareCapabilities) -> None:
        self.caps = caps
        self._last_rapl_uj: Optional[int] = None
        self._last_rapl_ts: Optional[float] = None
        self._rapl_max_uj: Optional[int] = None
        self._core_id_map: Dict[int, int] = self._build_core_id_map()
        # Prime psutil cpu_percent so first poll is non-blocking and meaningful
        psutil.cpu_percent(interval=None, percpu=True)

        # Find AMD APU gpu_metrics path if present (provides per-core temps & CPU power on Ryzen APUs)
        self._apu_metrics_path: Optional[Path] = None
        for gpu in caps.gpus:
            if gpu.vendor == "AMD" and gpu.is_integrated and gpu.gpu_metrics_path:
                self._apu_metrics_path = gpu.gpu_metrics_path
                break

        if caps.rapl_available:
            rapl_dir = Path("/sys/class/powercap/intel-rapl:0")
            self._rapl_max_uj = read_int(rapl_dir / "max_energy_range_uj")

    @staticmethod
    def _build_core_id_map() -> Dict[int, int]:
        """Map logical CPU index -> dense physical core index (0..N-1)."""
        mapping: Dict[int, int] = {}
        seen_phys: List[Tuple[int, int]] = []
        cpu_root = Path("/sys/devices/system/cpu")
        for i in range(os.cpu_count() or 1):
            pkg = read_int(cpu_root / f"cpu{i}" / "topology" / "physical_package_id") or 0
            cid = read_int(cpu_root / f"cpu{i}" / "topology" / "core_id")
            if cid is None:
                mapping[i] = i
                continue
            key = (pkg, cid)
            if key not in seen_phys:
                seen_phys.append(key)
            mapping[i] = seen_phys.index(key)
        return mapping

    def poll(self) -> CpuTelemetry:
        """Read current CPU metrics from Linux interfaces."""
        now = time.time()
        per_cpu_pct = psutil.cpu_percent(interval=None, percpu=True)
        overall_pct = (
            sum(per_cpu_pct) / len(per_cpu_pct) if per_cpu_pct else psutil.cpu_percent(interval=None)
        )

        # Per-core frequencies from cpufreq sysfs (more reliable per-core than psutil on some kernels)
        cur_freqs, min_freqs, max_freqs = self._read_cpufreq_per_core(len(per_cpu_pct))

        # Scaling info from cpu0
        scaling_driver, scaling_gov, avail_govs, boost = self._read_scaling_info()

        # Temperatures from hwmon
        pkg_temp, core_temps = self._read_cpu_hwmon_temps()

        # Optional AMD APU gpu_metrics fallback/enrichment for per-core temps & CPU power
        apu_data = parse_amd_gpu_metrics(self._apu_metrics_path) if self._apu_metrics_path else None
        if apu_data is not None:
            if not core_temps and apu_data.temperature_cores_c:
                for phys_idx in range(min(self.caps.cpu_physical_cores, len(apu_data.temperature_cores_c))):
                    t = apu_data.temperature_cores_c[phys_idx]
                    if t is not None:
                        core_temps[f"Core {phys_idx}"] = t

        # Package power (RAPL -> amd_energy -> APU gpu_metrics)
        pkg_power_w, pkg_power_note = self._read_cpu_power(now, apu_data)

        # Voltage (only if explicitly exposed CPU Vcore sensor exists)
        voltage_v = self._read_cpu_voltage()

        # Build per-core telemetry objects
        per_core: List[CoreTelemetry] = []
        for idx, pct in enumerate(per_cpu_pct):
            phys_idx = self._core_id_map.get(idx, idx)
            c_temp = core_temps.get(f"Core {phys_idx}")
            c_pwr = None
            if apu_data and phys_idx < len(apu_data.core_powers_w):
                c_pwr = apu_data.core_powers_w[phys_idx]

            per_core.append(
                CoreTelemetry(
                    index=idx,
                    utilization_pct=pct,
                    freq_mhz=cur_freqs[idx] if idx < len(cur_freqs) else None,
                    min_freq_mhz=min_freqs[idx] if idx < len(min_freqs) else None,
                    max_freq_mhz=max_freqs[idx] if idx < len(max_freqs) else None,
                    temp_c=c_temp,
                    power_w=c_pwr,
                )
            )

        valid_cur = [f for f in cur_freqs if f is not None]
        valid_min = [f for f in min_freqs if f is not None]
        valid_max = [f for f in max_freqs if f is not None]

        avg_clk = sum(valid_cur) / len(valid_cur) if valid_cur else None
        # Display current clock as average across cores (or max active if preferred)
        cur_clk = avg_clk
        min_clk = min(valid_min) if valid_min else (min(valid_cur) if valid_cur else None)
        max_clk = max(valid_max) if valid_max else (max(valid_cur) if valid_cur else None)

        # Load average
        try:
            l1, l5, l15 = os.getloadavg()
        except OSError:
            l1 = l5 = l15 = 0.0

        # Throttling indicators
        thermal_throt, throt_cnt, freq_throt, throt_reason = self._read_throttling(
            len(per_cpu_pct), pkg_temp
        )

        return CpuTelemetry(
            timestamp=now,
            model_name=self.caps.cpu_model,
            vendor=self.caps.cpu_vendor,
            architecture=self.caps.cpu_arch,
            physical_cores=self.caps.cpu_physical_cores,
            logical_processors=self.caps.cpu_logical_cores,
            overall_utilization_pct=overall_pct,
            per_core=per_core,
            package_temp_c=pkg_temp,
            core_temps_c=core_temps,
            current_clock_mhz=cur_clk,
            min_clock_mhz=min_clk,
            max_clock_mhz=max_clk,
            avg_clock_mhz=avg_clk,
            package_power_w=pkg_power_w,
            package_power_note=pkg_power_note,
            voltage_v=voltage_v,
            l1_cache=self.caps.cpu_l1_cache,
            l2_cache=self.caps.cpu_l2_cache,
            l3_cache=self.caps.cpu_l3_cache,
            scaling_driver=scaling_driver,
            scaling_governor=scaling_gov,
            available_governors=avail_govs,
            boost_enabled=boost,
            load_avg_1m=l1,
            load_avg_5m=l5,
            load_avg_15m=l15,
            thermal_throttling=thermal_throt,
            thermal_throttle_count=throt_cnt,
            freq_throttling=freq_throt,
            throttle_reason=throt_reason,
        )

    def _read_cpufreq_per_core(
        self, count: int
    ) -> Tuple[List[Optional[float]], List[Optional[float]], List[Optional[float]]]:
        cur_list: List[Optional[float]] = []
        min_list: List[Optional[float]] = []
        max_list: List[Optional[float]] = []
        base = Path("/sys/devices/system/cpu")

        for i in range(count):
            cpufreq = base / f"cpu{i}" / "cpufreq"
            cur_khz = read_int(cpufreq / "scaling_cur_freq")
            min_khz = read_int(cpufreq / "cpuinfo_min_freq") or read_int(cpufreq / "scaling_min_freq")
            max_khz = read_int(cpufreq / "cpuinfo_max_freq") or read_int(cpufreq / "scaling_max_freq")
            cur_list.append(cur_khz / 1000.0 if cur_khz is not None else None)
            min_list.append(min_khz / 1000.0 if min_khz is not None else None)
            max_list.append(max_khz / 1000.0 if max_khz is not None else None)

        # Fallback to psutil if cpufreq sysfs is unavailable (e.g. VM)
        if all(v is None for v in cur_list):
            try:
                freqs = psutil.cpu_freq(percpu=True)
                if freqs:
                    cur_list = [f.current for f in freqs]
                    min_list = [f.min if f.min > 0 else None for f in freqs]
                    max_list = [f.max if f.max > 0 else None for f in freqs]
            except Exception:
                pass

        return cur_list, min_list, max_list

    @staticmethod
    def _read_scaling_info() -> Tuple[Optional[str], Optional[str], List[str], Optional[bool]]:
        cpufreq0 = Path("/sys/devices/system/cpu/cpu0/cpufreq")
        driver = read_text(cpufreq0 / "scaling_driver")
        gov = read_text(cpufreq0 / "scaling_governor")
        avail_raw = read_text(cpufreq0 / "scaling_available_governors")
        avail = avail_raw.split() if avail_raw else []
        boost_val = read_int(Path("/sys/devices/system/cpu/cpufreq/boost"))
        if boost_val is None:
            boost_val = read_int(cpufreq0 / "boost")
        boost = bool(boost_val) if boost_val is not None else None
        return driver, gov, avail, boost

    def _read_cpu_hwmon_temps(self) -> Tuple[Optional[float], Dict[str, float]]:
        pkg_temp: Optional[float] = None
        core_temps: Dict[str, float] = {}
        fallback_acpitz: Optional[float] = None

        for chip in self.caps.cpu_hwmon_paths:
            cname = chip.name.lower()
            for tfile in sorted(chip.hwmon_dir.glob("temp*_input")):
                prefix = tfile.name[:-6]  # e.g. "temp1"
                val_mc = read_int(tfile)
                if val_mc is None:
                    continue
                val_c = val_mc / 1000.0
                if val_c < -50.0 or val_c > 150.0:
                    continue
                label = read_text(chip.hwmon_dir / f"{prefix}_label") or prefix

                if cname in ("k10temp", "zenpower"):
                    lbl_low = label.lower()
                    if "tdie" in lbl_low:
                        pkg_temp = val_c
                    elif "tctl" in lbl_low and pkg_temp is None:
                        pkg_temp = val_c
                    elif "tccd" in lbl_low:
                        core_temps[label] = val_c
                    elif pkg_temp is None:
                        pkg_temp = val_c
                elif cname == "coretemp":
                    if "package" in label.lower():
                        pkg_temp = val_c
                    elif "core" in label.lower():
                        core_temps[label] = val_c
                elif cname == "cpu_thermal":
                    if pkg_temp is None:
                        pkg_temp = val_c
                elif cname == "acpitz" and fallback_acpitz is None:
                    fallback_acpitz = val_c

        if pkg_temp is None:
            pkg_temp = fallback_acpitz

        return pkg_temp, core_temps

    def _read_cpu_power(self, now: float, apu_data) -> Tuple[Optional[float], Optional[str]]:
        # 1. RAPL energy counter
        if self.caps.rapl_available:
            uj = read_int("/sys/class/powercap/intel-rapl:0/energy_uj")
            if uj is not None:
                power_w = None
                if self._last_rapl_uj is not None and self._last_rapl_ts is not None:
                    dt = now - self._last_rapl_ts
                    if dt > 0.05:
                        duj = uj - self._last_rapl_uj
                        if duj < 0 and self._rapl_max_uj:
                            duj += self._rapl_max_uj
                        if duj >= 0:
                            power_w = (duj / 1_000_000.0) / dt
                self._last_rapl_uj = uj
                self._last_rapl_ts = now
                if power_w is not None:
                    return power_w, "RAPL powercap"

        # 2. amd_energy / zenpower hwmon power
        for chip in self.caps.cpu_hwmon_paths:
            if chip.name.lower() in ("amd_energy", "zenpower"):
                for pfile in sorted(chip.hwmon_dir.glob("power*_input")):
                    uw = read_int(pfile)
                    if uw is not None:
                        return uw / 1_000_000.0, f"hwmon ({chip.name})"

        # 3. AMD APU gpu_metrics average_cpu_power
        if apu_data is not None and apu_data.cpu_power_w is not None:
            return apu_data.cpu_power_w, "amdgpu SMU (APU CPU power)"

        return None, self.caps.rapl_note or "CPU power sensor not exposed"

    def _read_cpu_voltage(self) -> Optional[float]:
        for chip in self.caps.hwmon_chips:
            cname = chip.name.lower()
            if cname in ("zenpower", "k10temp", "nct6775", "it87", "asus-ec-sensors", "thinkpad"):
                for ifile in sorted(chip.hwmon_dir.glob("in*_input")):
                    prefix = ifile.name[:-6]
                    lbl = (read_text(chip.hwmon_dir / f"{prefix}_label") or "").lower()
                    if any(k in lbl for k in ("vcore", "svi2_core", "vddcr_cpu", "cpu core")):
                        mv = read_int(ifile)
                        if mv is not None and 200 <= mv <= 2000:
                            return mv / 1000.0
        return None

    @staticmethod
    def _read_throttling(
        cpu_count: int, pkg_temp: Optional[float]
    ) -> Tuple[Optional[bool], Optional[int], Optional[bool], Optional[str]]:
        base = Path("/sys/devices/system/cpu")
        pkg_cnt = read_int(base / "cpu0" / "thermal_throttle" / "package_throttle_count")
        core_cnt = read_int(base / "cpu0" / "thermal_throttle" / "core_throttle_count")
        throttle_count: Optional[int] = pkg_cnt if pkg_cnt is not None else core_cnt
        thermal_throt: Optional[bool] = None
        if throttle_count is not None:
            thermal_throt = throttle_count > 0

        # Check frequency cap vs hardware max across cpu0
        freq_throt: Optional[bool] = None
        reason: Optional[str] = None
        hw_max = read_int(base / "cpu0" / "cpufreq" / "cpuinfo_max_freq")
        sc_max = read_int(base / "cpu0" / "cpufreq" / "scaling_max_freq")
        if hw_max and sc_max:
            freq_throt = sc_max < int(hw_max * 0.98)
            if freq_throt:
                reason = f"Scaling max ({sc_max // 1000} MHz) capped below CPU max ({hw_max // 1000} MHz)"

        if pkg_temp is not None and pkg_temp >= 95.0:
            thermal_throt = True
            reason = f"High CPU temperature ({pkg_temp:.1f} °C)"

        return thermal_throt, throttle_count, freq_throt, reason
