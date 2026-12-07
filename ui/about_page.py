"""About & Hardware Interface Diagnostics page."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget

from core.hardware_detection import HardwareCapabilities
from ui.components.metric_card import MetricRow, TitanCard


class AboutPage(QScrollArea):
    """Displays TITAN MONITOR version, detected telemetry backends, and non-root permissions notes."""

    def __init__(self, caps: HardwareCapabilities, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)

        root = QWidget()
        self.setWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)

        hero = TitanCard("TITAN MONITOR", "Advanced Linux CPU & GPU Monitoring Suite v1.0.0")
        desc = QLabel(
            "TITAN MONITOR reads live hardware telemetry directly from Linux kernel sysfs, "
            "hwmon, DRM/AMDGPU, NVML, powercap, procfs, and lm-sensors interfaces — with zero "
            "simulated values and no root privileges required for standard operation."
        )
        desc.setWordWrap(True)
        hero.root_layout.addWidget(desc)
        layout.addWidget(hero)

        diag = TitanCard("DETECTED TELEMETRY INTERFACES")
        r_cpu = MetricRow("Processor")
        r_cpu.set_value(f"{caps.cpu_model} ({caps.cpu_physical_cores}C / {caps.cpu_logical_cores}T)")
        diag.root_layout.addWidget(r_cpu)

        r_gpu = MetricRow("Detected GPUs")
        r_gpu.set_value(
            ", ".join(f"{g.name} [{g.backend}]" for g in caps.gpus) if caps.gpus else "None"
        )
        diag.root_layout.addWidget(r_gpu)

        r_hwmon = MetricRow("hwmon Sensor Chips")
        r_hwmon.set_value(", ".join(c.name for c in caps.hwmon_chips) if caps.hwmon_chips else "None")
        diag.root_layout.addWidget(r_hwmon)

        r_nvml = MetricRow("NVIDIA NVML (pynvml)")
        r_nvml.set_value("Active" if caps.nvml_available else (caps.nvml_note or "Not available"))
        diag.root_layout.addWidget(r_nvml)

        r_rapl = MetricRow("Intel/AMD RAPL Powercap")
        r_rapl.set_value("Readable" if caps.rapl_available else f"Restricted ({caps.rapl_note})")
        diag.root_layout.addWidget(r_rapl)

        r_tools = MetricRow("Userspace Utilities")
        tools = []
        if caps.sensors_cli_available:
            tools.append("lm-sensors")
        if caps.glxinfo_available:
            tools.append("glxinfo")
        if caps.vulkaninfo_available:
            tools.append("vulkaninfo")
        r_tools.set_value(", ".join(tools) if tools else "None")
        diag.root_layout.addWidget(r_tools)

        layout.addWidget(diag)

        perm_card = TitanCard("OPTIONAL PERMISSIONS & TROUBLESHOOTING")
        perm_lbl = QLabel(
            "• Why is RAPL energy_uj or SMBIOS/DMI memory type sometimes 'N/A'?\n"
            "  Modern Linux kernels restrict /sys/class/powercap/intel-rapl:0/energy_uj (0400 root) "
            "to mitigate side-channel attacks, and SMBIOS tables (/sys/firmware/dmi/tables) are root-only.\n"
            "  On supported AMD APUs/GPUs, TITAN MONITOR automatically uses amdgpu SMU telemetry "
            "(hwmon & gpu_metrics) without needing root.\n\n"
            "• Optional narrowly scoped RAPL read access (if desired):\n"
            "  If you want direct RAPL package energy readings without running as root, see README.md "
            "for a minimal systemd-tmpfiles rule that grants read access only to energy_uj."
        )
        perm_lbl.setWordWrap(True)
        perm_lbl.setProperty("class", "MutedLabel")
        perm_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        perm_card.root_layout.addWidget(perm_lbl)
        layout.addWidget(perm_card)

        layout.addStretch()
