# TITAN MONITOR — Advanced Linux CPU & GPU Monitoring Suite

TITAN MONITOR is a real-time Linux hardware monitoring desktop application built with Python 3.11+, PySide6, PyQtGraph, psutil, NVML (`pynvml`), `lm-sensors`, and Linux kernel `sysfs` / `hwmon` / `drm` interfaces.

All displayed metrics come directly from actual OS and hardware interfaces — zero simulated or placeholder readings.

## Features

- **10-Page Navigation**: Dashboard, CPU, GPU, Memory, Processes, Sensors, Hardware Information, Performance History, Settings, and About.
- **CPU Monitoring**: Model, overall & per-core utilization (with animated circular gauge and horizontal core bars), package & core temperatures (`k10temp`, `coretemp`, `zenpower`, AMD APU `gpu_metrics`), current/min/max/avg clocks, package power (RAPL or AMD SMU), scaling driver & governor, cache sizes, and throttling indicators.
- **Multi-GPU Monitoring**:
  - **AMD Radeon (`amdgpu`)**: `gpu_busy_percent`, `gpu_metrics` v1/v2 binary telemetry, `hwmon` edge/hotspot/memory temps, `PPT` power & caps, `vddgfx` voltage, SCLK/MCLK/FCLK DPM states, dedicated VRAM & shared GTT memory, fan RPM/PWM, PCIe link speed/width.
  - **NVIDIA GeForce (`pynvml`)**: GPU/memory utilization, temperature, core/mem clocks, power draw & limit, VRAM, fan %, PCIe Gen/width, P-state, per-process CUDA/graphics usage.
  - **Intel Graphics (`i915` / `xe`)**: GPU frequency, hwmon temps/power/fan, discrete VRAM where applicable.
- **Real-Time PyQtGraph Suite**: 10 live graphs with circular buffers (`15,000` samples max), selectable time ranges (`30s`, `1m`, `5m`, `15m`, `30m`, `1h`), hover crosshair tooltips, Cur/Min/Max/Avg stats, pause/resume, and CSV export.
- **Categorized Sensor Explorer**: CPU, GPU, Motherboard, Fans, Voltage, Power, and Storage sensors with session Min/Max tracking and explicit availability status.
- **Read-Only Process Monitor**: Search and sort by CPU, RAM, or GPU usage (via NVML & `/proc/<pid>/fdinfo` DRM clients). Never kills processes.
- **6 Gaming-Grade Themes + Full Customization**: Cyberpunk, NVIDIA Green, AMD Red, Arctic, Midnight, AMOLED, plus custom accent color, custom graph colors, opacity slider, compact/detailed layout, and persistent settings.
- **System Tray & Logging**: Live tray tooltip metrics, minimize-to-tray, CSV/JSON session logging, and saved session viewer.

## Installation

### Quick One-Command Setup

```bash
chmod +x install.sh
./install.sh
```

### Launch

```bash
python3 main.py
```

Or launch minimized to the system tray:

```bash
python3 main.py --minimized
```

### Uninstall

```bash
chmod +x uninstall.sh
./uninstall.sh
```

## Optional System Tools (Ubuntu / Debian / Zorin OS)

For complete hardware identification (OpenGL, Vulkan, and `lm-sensors`):

```bash
sudo apt install lm-sensors mesa-utils vulkan-tools python3-venv
```

## Troubleshooting & Permissions

TITAN MONITOR never requests root privileges for standard operation. Some Linux kernel interfaces are restricted to `root` by default:

1. **RAPL Energy Counter (`/sys/class/powercap/intel-rapl:0/energy_uj`)**:
   Modern kernels set permissions to `0400 root:root` to mitigate side-channel attacks.
   - On supported AMD APUs/GPUs, TITAN MONITOR automatically reads CPU/Socket power from `amdgpu` SMU telemetry without root.
   - If you wish to expose RAPL energy read-only to your user on a personal workstation, you can optionally create a `systemd-tmpfiles` rule:
     ```bash
     echo 'z /sys/class/powercap/intel-rapl:0/energy_uj 0444 root root -' | sudo tee /etc/tmpfiles.d/rapl.conf
     sudo systemd-tmpfiles --create
     ```
2. **SMBIOS Memory Type & Speed (`dmidecode`)**:
   `/sys/firmware/dmi/tables/smbios_entry_point` is readable only by `root`, so Memory Type/Speed displays `N/A` unless exposed via `udevadm` or run with elevated privileges.
3. **Headless / Wayland Tray**:
   On GNOME/Zorin OS, ensure the AppIndicator extension is enabled if you want system tray icons visible in the top bar.
