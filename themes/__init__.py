"""Theme palettes and QSS stylesheet loader for TITAN MONITOR."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional


THEMES_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class ThemePalette:
    """Color tokens for a TITAN MONITOR UI theme."""
    key: str
    display_name: str
    qss_file: str
    is_light: bool
    bg_primary: str
    bg_secondary: str
    bg_card: str
    bg_input: str
    border: str
    text_primary: str
    text_secondary: str
    accent: str
    accent_secondary: str
    glow: str
    success: str
    warning: str
    danger: str
    default_graph_colors: Dict[str, str]


THEMES: Dict[str, ThemePalette] = {
    "cyberpunk": ThemePalette(
        key="cyberpunk",
        display_name="Cyberpunk",
        qss_file="cyberpunk.qss",
        is_light=False,
        bg_primary="#0B0C16",
        bg_secondary="#111326",
        bg_card="#161932",
        bg_input="#1C2040",
        border="#312E6B",
        text_primary="#F1F5FF",
        text_secondary="#9BA4D0",
        accent="#B84DFF",
        accent_secondary="#00E5FF",
        glow="#FF2EC4",
        success="#00F59B",
        warning="#FFB800",
        danger="#FF3366",
        default_graph_colors={
            "cpu_util": "#00E5FF",
            "cpu_temp": "#FF2EC4",
            "cpu_clock": "#B84DFF",
            "cpu_power": "#FFB800",
            "gpu_util": "#FF2EC4",
            "gpu_temp": "#FF5E7E",
            "gpu_clock": "#00E5FF",
            "gpu_power": "#C8FF00",
            "gpu_mem": "#B84DFF",
            "ram_util": "#00F59B",
        },
    ),
    "nvidia": ThemePalette(
        key="nvidia",
        display_name="NVIDIA Green",
        qss_file="nvidia.qss",
        is_light=False,
        bg_primary="#111315",
        bg_secondary="#171A1D",
        bg_card="#1D2126",
        bg_input="#24292F",
        border="#2F3840",
        text_primary="#F0F4F8",
        text_secondary="#95A2AE",
        accent="#76B900",
        accent_secondary="#9EE41A",
        glow="#76B900",
        success="#76B900",
        warning="#F5A623",
        danger="#E5484D",
        default_graph_colors={
            "cpu_util": "#9EE41A",
            "cpu_temp": "#F5A623",
            "cpu_clock": "#4CC38A",
            "cpu_power": "#FFB224",
            "gpu_util": "#76B900",
            "gpu_temp": "#E5484D",
            "gpu_clock": "#A8F028",
            "gpu_power": "#53D769",
            "gpu_mem": "#36C2CE",
            "ram_util": "#4CC38A",
        },
    ),
    "amd": ThemePalette(
        key="amd",
        display_name="AMD Red",
        qss_file="amd.qss",
        is_light=False,
        bg_primary="#09090B",
        bg_secondary="#121014",
        bg_card="#191418",
        bg_input="#241C21",
        border="#461D24",
        text_primary="#FAF4F5",
        text_secondary="#B49AA0",
        accent="#ED1C24",
        accent_secondary="#FF5A36",
        glow="#9E0B1C",
        success="#2ECC71",
        warning="#FF9F1A",
        danger="#FF2A4D",
        default_graph_colors={
            "cpu_util": "#FF5A36",
            "cpu_temp": "#ED1C24",
            "cpu_clock": "#FF8C42",
            "cpu_power": "#FFC857",
            "gpu_util": "#ED1C24",
            "gpu_temp": "#FF2A4D",
            "gpu_clock": "#FF6B6B",
            "gpu_power": "#F4A261",
            "gpu_mem": "#C9184A",
            "ram_util": "#4EA8DE",
        },
    ),
    "arctic": ThemePalette(
        key="arctic",
        display_name="Arctic",
        qss_file="arctic.qss",
        is_light=True,
        bg_primary="#F4F7FB",
        bg_secondary="#EAEFF7",
        bg_card="#FFFFFF",
        bg_input="#E2E8F2",
        border="#CBD5E1",
        text_primary="#0F172A",
        text_secondary="#475569",
        accent="#0284C7",
        accent_secondary="#0EA5E9",
        glow="#38BDF8",
        success="#059669",
        warning="#D97706",
        danger="#DC2626",
        default_graph_colors={
            "cpu_util": "#0284C7",
            "cpu_temp": "#E11D48",
            "cpu_clock": "#2563EB",
            "cpu_power": "#D97706",
            "gpu_util": "#0EA5E9",
            "gpu_temp": "#DC2626",
            "gpu_clock": "#4F46E5",
            "gpu_power": "#0D9488",
            "gpu_mem": "#7C3AED",
            "ram_util": "#059669",
        },
    ),
    "midnight": ThemePalette(
        key="midnight",
        display_name="Midnight",
        qss_file="midnight.qss",
        is_light=False,
        bg_primary="#0A0D12",
        bg_secondary="#0F141C",
        bg_card="#141B26",
        bg_input="#1B2433",
        border="#233044",
        text_primary="#E6EDF7",
        text_secondary="#8597B0",
        accent="#4C8BF5",
        accent_secondary="#6BA3FF",
        glow="#3B82F6",
        success="#34D399",
        warning="#FBBF24",
        danger="#F87171",
        default_graph_colors={
            "cpu_util": "#4C8BF5",
            "cpu_temp": "#F87171",
            "cpu_clock": "#60A5FA",
            "cpu_power": "#FBBF24",
            "gpu_util": "#38BDF8",
            "gpu_temp": "#FB7185",
            "gpu_clock": "#818CF8",
            "gpu_power": "#34D399",
            "gpu_mem": "#A78BFA",
            "ram_util": "#2DD4BF",
        },
    ),
    "amoled": ThemePalette(
        key="amoled",
        display_name="AMOLED",
        qss_file="amoled.qss",
        is_light=False,
        bg_primary="#000000",
        bg_secondary="#050507",
        bg_card="#0B0B0F",
        bg_input="#121218",
        border="#262632",
        text_primary="#FFFFFF",
        text_secondary="#9A9AA8",
        accent="#00F0FF",
        accent_secondary="#7B61FF",
        glow="#00F0FF",
        success="#00FF88",
        warning="#FFD600",
        danger="#FF2E54",
        default_graph_colors={
            "cpu_util": "#00F0FF",
            "cpu_temp": "#FF2E54",
            "cpu_clock": "#7B61FF",
            "cpu_power": "#FFD600",
            "gpu_util": "#00FF88",
            "gpu_temp": "#FF6B00",
            "gpu_clock": "#00B8FF",
            "gpu_power": "#FFE600",
            "gpu_mem": "#C471FF",
            "ram_util": "#22D3EE",
        },
    ),
}


def get_theme_palette(theme_key: str, custom_accent: Optional[str] = None) -> ThemePalette:
    """Return ThemePalette with optional custom accent color applied."""
    base = THEMES.get(theme_key, THEMES["cyberpunk"])
    if not custom_accent:
        return base
    return ThemePalette(
        key=base.key,
        display_name=base.display_name,
        qss_file=base.qss_file,
        is_light=base.is_light,
        bg_primary=base.bg_primary,
        bg_secondary=base.bg_secondary,
        bg_card=base.bg_card,
        bg_input=base.bg_input,
        border=base.border,
        text_primary=base.text_primary,
        text_secondary=base.text_secondary,
        accent=custom_accent,
        accent_secondary=custom_accent,
        glow=custom_accent,
        success=base.success,
        warning=base.warning,
        danger=base.danger,
        default_graph_colors=base.default_graph_colors,
    )


def load_theme_qss(theme_key: str, custom_accent: Optional[str] = None) -> str:
    """Load the theme's QSS stylesheet and apply custom accent color if specified."""
    base = THEMES.get(theme_key, THEMES["cyberpunk"])
    qss_path = THEMES_DIR / base.qss_file
    if not qss_path.exists():
        return ""
    qss = qss_path.read_text(encoding="utf-8")
    if custom_accent and custom_accent.startswith("#") and len(custom_accent) in (4, 7):
        qss = qss.replace(base.accent, custom_accent).replace(base.accent.lower(), custom_accent)
    return qss
