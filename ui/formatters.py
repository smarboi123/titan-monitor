"""Shared formatting helpers for telemetry display."""

from __future__ import annotations

from typing import Optional


def fmt_bytes(num_bytes: Optional[int]) -> str:
    if num_bytes is None:
        return "N/A"
    val = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if val < 1024.0 or unit == "TiB":
            return f"{val:.2f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{num_bytes} B"


def fmt_freq_mhz(mhz: Optional[float]) -> str:
    if mhz is None:
        return "N/A"
    if mhz >= 1000.0:
        return f"{mhz / 1000.0:.2f} GHz ({mhz:.0f} MHz)"
    return f"{mhz:.0f} MHz"


def fmt_freq_short(mhz: Optional[float]) -> str:
    if mhz is None:
        return "N/A"
    if mhz >= 1000.0:
        return f"{mhz / 1000.0:.2f} GHz"
    return f"{mhz:.0f} MHz"


def fmt_watts(watts: Optional[float]) -> str:
    if watts is None:
        return "N/A"
    return f"{watts:.1f} W"


def fmt_volts(volts: Optional[float]) -> str:
    if volts is None:
        return "N/A"
    return f"{volts:.3f} V"


def fmt_pct(pct: Optional[float]) -> str:
    if pct is None:
        return "N/A"
    return f"{pct:.1f}%"
