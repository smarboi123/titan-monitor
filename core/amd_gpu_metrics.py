"""Parser for Linux amdgpu sysfs binary gpu_metrics (v1.x and v2.x)."""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional


@dataclass
class AmdGpuMetricsData:
    """Decoded fields from /sys/class/drm/card*/device/gpu_metrics."""
    format_revision: int
    content_revision: int
    temperature_edge_c: Optional[float] = None
    temperature_hotspot_c: Optional[float] = None
    temperature_mem_c: Optional[float] = None
    temperature_gfx_c: Optional[float] = None
    temperature_soc_c: Optional[float] = None
    temperature_cores_c: List[Optional[float]] = field(default_factory=list)
    gfx_activity_pct: Optional[float] = None
    mm_activity_pct: Optional[float] = None
    socket_power_w: Optional[float] = None
    cpu_power_w: Optional[float] = None
    soc_power_w: Optional[float] = None
    gfx_power_w: Optional[float] = None
    core_powers_w: List[Optional[float]] = field(default_factory=list)
    current_gfxclk_mhz: Optional[float] = None
    current_socclk_mhz: Optional[float] = None
    current_uclk_mhz: Optional[float] = None
    current_fclk_mhz: Optional[float] = None
    current_coreclks_mhz: List[Optional[float]] = field(default_factory=list)
    throttle_status: Optional[int] = None
    fan_speed_rpm: Optional[int] = None


def _valid_u16(val: int) -> Optional[int]:
    return None if val == 0xFFFF else val


def parse_amd_gpu_metrics(path: Path | str) -> Optional[AmdGpuMetricsData]:
    """Read and parse amdgpu binary gpu_metrics file safely."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None

    if len(data) < 4:
        return None

    _struct_size, fmt_rev, content_rev = struct.unpack_from("<HBB", data, 0)
    res = AmdGpuMetricsData(format_revision=fmt_rev, content_revision=content_rev)

    # Format v1.x (dGPU: Navi1x/Navi2x/Vega/etc.)
    if fmt_rev == 1 and len(data) >= 84:
        # v1.0+: temps edge, hotspot, mem, vrgfx, vrsoc, vrmem (6 * uint16 at offset 4)
        temps = struct.unpack_from("<6H", data, 4)
        # Note: in v1.x temperatures are in whole degrees Celsius (or 0xFFFF)
        # Wait: on some v1.x ASICs they are whole C; check magnitude
        def _t1(v: int) -> Optional[float]:
            if v == 0xFFFF:
                return None
            return float(v) / 100.0 if v > 250 else float(v)

        res.temperature_edge_c = _t1(temps[0])
        res.temperature_hotspot_c = _t1(temps[1])
        res.temperature_mem_c = _t1(temps[2])

        # avg_gfx_activity, avg_umc_activity, avg_mm_activity at offset 16 (3 * H)
        acts = struct.unpack_from("<3H", data, 16)
        if _valid_u16(acts[0]) is not None:
            res.gfx_activity_pct = float(acts[0]) / 100.0 if acts[0] > 100 else float(acts[0])
        if _valid_u16(acts[2]) is not None:
            res.mm_activity_pct = float(acts[2]) / 100.0 if acts[2] > 100 else float(acts[2])

        # energy_accumulator (Q) at 22, system_clock_counter (Q) at 30? Actually v1 has pad/u16s:
        # avg_socket_power (H) at 22, energy_accumulator (Q) at 24, system_clock_counter (Q) at 32
        avg_pwr = struct.unpack_from("<H", data, 22)[0]
        if _valid_u16(avg_pwr) is not None:
            res.socket_power_w = float(avg_pwr)

        # Clocks in v1.x start around offset 40 (avg 4H) and 48 (cur 4H), fan_speed at 60
        if len(data) >= 72:
            cur_clks = struct.unpack_from("<4H", data, 48)
            res.current_gfxclk_mhz = float(cur_clks[0]) if _valid_u16(cur_clks[0]) else None
            res.current_socclk_mhz = float(cur_clks[1]) if _valid_u16(cur_clks[1]) else None
            res.current_uclk_mhz = float(cur_clks[2]) if _valid_u16(cur_clks[2]) else None
            fan_rpm = struct.unpack_from("<H", data, 60)[0]
            if _valid_u16(fan_rpm) is not None and fan_rpm < 15000:
                res.fan_speed_rpm = fan_rpm
            throttle = struct.unpack_from("<I", data, 64)[0]
            if throttle != 0xFFFFFFFF:
                res.throttle_status = throttle
        return res

    # Format v2.x (APUs: Renoir/Cezanne/Barcelo/Rembrandt/Phoenix/etc.)
    if fmt_rev == 2 and len(data) >= 112:
        # Offset 4: temp_gfx, temp_soc, temp_core[8], temp_l3[2] (centi-Celsius)
        temps = struct.unpack_from("<12H", data, 4)
        res.temperature_gfx_c = None if temps[0] == 0xFFFF else temps[0] / 100.0
        res.temperature_edge_c = res.temperature_gfx_c
        res.temperature_soc_c = None if temps[1] == 0xFFFF else temps[1] / 100.0
        res.temperature_cores_c = [
            None if (t == 0xFFFF or t == 0 or t > 15000) else t / 100.0
            for t in temps[2:10]
        ]

        # Offset 28: average_gfx_activity (H), average_mm_activity (H), system_clock_counter (Q)
        gfx_act, mm_act, _clk_cnt = struct.unpack_from("<HHQ", data, 28)
        if _valid_u16(gfx_act) is not None:
            res.gfx_activity_pct = gfx_act / 100.0 if gfx_act > 100 else float(gfx_act)
        if _valid_u16(mm_act) is not None:
            res.mm_activity_pct = mm_act / 100.0 if mm_act > 100 else float(mm_act)

        # Offset 40: socket_power (W), cpu_power (mW), soc_power (mW), gfx_power (mW), core_power[8] (mW)
        pwrs = struct.unpack_from("<12H", data, 40)
        if _valid_u16(pwrs[0]) is not None:
            res.socket_power_w = float(pwrs[0])
        if _valid_u16(pwrs[1]) is not None:
            res.cpu_power_w = pwrs[1] / 1000.0
        if _valid_u16(pwrs[2]) is not None:
            res.soc_power_w = pwrs[2] / 1000.0
        if _valid_u16(pwrs[3]) is not None:
            res.gfx_power_w = pwrs[3] / 1000.0
        res.core_powers_w = [
            None if p == 0xFFFF else p / 1000.0 for p in pwrs[4:12]
        ]

        # Offset 64: avg clocks (6H), Offset 76: current clocks (6H), Offset 88: coreclk[8] (8H)
        cur_clks = struct.unpack_from("<6H", data, 76)
        res.current_gfxclk_mhz = float(cur_clks[0]) if _valid_u16(cur_clks[0]) else None
        res.current_socclk_mhz = float(cur_clks[1]) if _valid_u16(cur_clks[1]) else None
        # cur_clks[2] = uclk (mem clk), cur_clks[3] = fclk
        if _valid_u16(cur_clks[2]) and cur_clks[2] > 50:
            res.current_uclk_mhz = float(cur_clks[2])
        if _valid_u16(cur_clks[3]) and cur_clks[3] > 50:
            res.current_fclk_mhz = float(cur_clks[3])

        core_clks = struct.unpack_from("<8H", data, 88)
        res.current_coreclks_mhz = [
            None if (c == 0xFFFF or c == 0) else float(c) for c in core_clks
        ]

        # Offset 108: throttle_status (uint32)
        throttle = struct.unpack_from("<I", data, 108)[0]
        if throttle != 0xFFFFFFFF:
            res.throttle_status = throttle

    return res
