"""Persistent configuration management for TITAN MONITOR."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


DEFAULT_VISIBLE_METRICS: Dict[str, bool] = {
    "cpu_package_temp": True,
    "cpu_core_temps": True,
    "cpu_clocks": True,
    "cpu_power": True,
    "cpu_voltage": True,
    "cpu_per_core_bars": True,
    "gpu_hotspot_temp": True,
    "gpu_memory_temp": True,
    "gpu_clocks": True,
    "gpu_power": True,
    "gpu_voltage": True,
    "gpu_fan": True,
    "gpu_pcie": True,
    "memory_swap": True,
    "memory_hardware": True,
    "performance_overview": True,
}


@dataclass
class AppSettings:
    """User-configurable persistent application settings."""
    theme: str = "cyberpunk"
    custom_accent_color: Optional[str] = None
    custom_graph_colors: Dict[str, str] = field(default_factory=dict)
    window_opacity: float = 1.0
    animations_enabled: bool = True
    layout_mode: str = "detailed"  # "detailed" or "compact"

    refresh_interval_ms: int = 1000
    graph_history_seconds: int = 300
    temperature_unit: str = "C"  # "C" or "F"
    power_unit: str = "W"

    tray_enabled: bool = True
    minimize_to_tray: bool = True
    start_minimized: bool = False
    autostart_enabled: bool = False
    tray_metrics: List[str] = field(
        default_factory=lambda: ["cpu_util", "gpu_util", "cpu_temp", "gpu_temp"]
    )

    visible_metrics: Dict[str, bool] = field(
        default_factory=lambda: dict(DEFAULT_VISIBLE_METRICS)
    )

    csv_export_dir: str = field(
        default_factory=lambda: str(Path.home() / "Documents" / "titan-monitor" / "exports")
    )
    json_export_dir: str = field(
        default_factory=lambda: str(Path.home() / "Documents" / "titan-monitor" / "exports")
    )
    log_dir: str = field(
        default_factory=lambda: str(Path.home() / ".local" / "share" / "titan-monitor" / "logs")
    )
    auto_start_logging: bool = False
    selected_gpu_index: int = 0

    def format_temp(self, temp_c: Optional[float], precision: int = 1) -> str:
        """Format a Celsius temperature according to user unit preference."""
        if temp_c is None:
            return "N/A"
        if self.temperature_unit == "F":
            val = (temp_c * 9.0 / 5.0) + 32.0
            return f"{val:.{precision}f} °F"
        return f"{temp_c:.{precision}f} °C"

    def convert_temp(self, temp_c: Optional[float]) -> Optional[float]:
        """Convert Celsius temperature to user-selected unit."""
        if temp_c is None:
            return None
        if self.temperature_unit == "F":
            return (temp_c * 9.0 / 5.0) + 32.0
        return temp_c

    @property
    def temp_unit_label(self) -> str:
        return "°F" if self.temperature_unit == "F" else "°C"


class ConfigManager:
    """Loads and saves AppSettings to ~/.config/titan-monitor/settings.json."""

    def __init__(self, config_path: Optional[Path] = None) -> None:
        self.config_path = config_path or (
            Path.home() / ".config" / "titan-monitor" / "settings.json"
        )
        self.settings = self.load()

    def load(self) -> AppSettings:
        """Load settings from disk, falling back to defaults on error."""
        if not self.config_path.exists():
            return AppSettings()
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            defaults = AppSettings()
            merged_visible = dict(DEFAULT_VISIBLE_METRICS)
            if isinstance(raw.get("visible_metrics"), dict):
                merged_visible.update(raw["visible_metrics"])

            return AppSettings(
                theme=str(raw.get("theme", defaults.theme)),
                custom_accent_color=raw.get("custom_accent_color", defaults.custom_accent_color),
                custom_graph_colors=dict(raw.get("custom_graph_colors") or {}),
                window_opacity=float(raw.get("window_opacity", defaults.window_opacity)),
                animations_enabled=bool(raw.get("animations_enabled", defaults.animations_enabled)),
                layout_mode=str(raw.get("layout_mode", defaults.layout_mode)),
                refresh_interval_ms=int(raw.get("refresh_interval_ms", defaults.refresh_interval_ms)),
                graph_history_seconds=int(raw.get("graph_history_seconds", defaults.graph_history_seconds)),
                temperature_unit=str(raw.get("temperature_unit", defaults.temperature_unit)),
                power_unit=str(raw.get("power_unit", defaults.power_unit)),
                tray_enabled=bool(raw.get("tray_enabled", defaults.tray_enabled)),
                minimize_to_tray=bool(raw.get("minimize_to_tray", defaults.minimize_to_tray)),
                start_minimized=bool(raw.get("start_minimized", defaults.start_minimized)),
                autostart_enabled=bool(raw.get("autostart_enabled", defaults.autostart_enabled)),
                tray_metrics=list(raw.get("tray_metrics") or defaults.tray_metrics),
                visible_metrics=merged_visible,
                csv_export_dir=str(raw.get("csv_export_dir", defaults.csv_export_dir)),
                json_export_dir=str(raw.get("json_export_dir", defaults.json_export_dir)),
                log_dir=str(raw.get("log_dir", defaults.log_dir)),
                auto_start_logging=bool(raw.get("auto_start_logging", defaults.auto_start_logging)),
                selected_gpu_index=int(raw.get("selected_gpu_index", defaults.selected_gpu_index)),
            )
        except Exception:
            return AppSettings()

    def save(self, settings: Optional[AppSettings] = None) -> bool:
        """Persist settings to disk."""
        if settings is not None:
            self.settings = settings
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text(
                json.dumps(asdict(self.settings), indent=2),
                encoding="utf-8",
            )
            return True
        except Exception:
            return False
