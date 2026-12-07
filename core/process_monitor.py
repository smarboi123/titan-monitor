"""Real-time OS & GPU process monitor (read-only; never terminates processes)."""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import psutil

from core.hardware_detection import HardwareCapabilities
from core.models import ProcessInfo


_SIZE_UNITS = {
    "b": 1,
    "kib": 1024,
    "kb": 1000,
    "mib": 1024**2,
    "mb": 1000**2,
    "gib": 1024**3,
    "gb": 1000**3,
}


def _parse_size_to_bytes(raw: str) -> Optional[int]:
    m = re.match(r"^\s*(\d+)\s*([a-zA-Z]+)?", raw)
    if not m:
        return None
    val = int(m.group(1))
    unit = (m.group(2) or "b").lower()
    return val * _SIZE_UNITS.get(unit, 1)


class ProcessMonitor:
    """Collects live process CPU, RAM, and per-process GPU usage where exposed."""

    def __init__(self, caps: HardwareCapabilities) -> None:
        self.caps = caps
        self._uid = os.getuid()
        self._nvml = None
        self._nvml_handles: List[object] = []
        self._prev_drm_ns: Dict[Tuple[int, str], Tuple[int, float]] = {}
        self._proc_cache: Dict[int, psutil.Process] = {}

        if caps.nvml_available:
            try:
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", FutureWarning)
                    import pynvml
                self._nvml = pynvml
                for g in caps.gpus:
                    if g.nvml_index is not None:
                        self._nvml_handles.append(
                            pynvml.nvmlDeviceGetHandleByIndex(g.nvml_index)
                        )
            except Exception:
                self._nvml = None

    def poll(self) -> List[ProcessInfo]:
        """Collect current process list with CPU, RAM, and optional GPU telemetry."""
        gpu_mem_by_pid, gpu_pct_by_pid = self._collect_gpu_process_usage()
        logical_cpus = max(1, self.caps.cpu_logical_cores)

        procs: List[ProcessInfo] = []
        current_pids = set(psutil.pids())
        # Evict dead PIDs from cache
        for dead in list(self._proc_cache):
            if dead not in current_pids:
                del self._proc_cache[dead]

        for pid in current_pids:
            try:
                proc = self._proc_cache.get(pid)
                if proc is None:
                    proc = psutil.Process(pid)
                    proc.cpu_percent(interval=None)
                    self._proc_cache[pid] = proc

                with proc.oneshot():
                    name = proc.name() or f"pid-{pid}"
                    username = proc.username() or "?"
                    status = proc.status() or "unknown"
                    raw_cpu = proc.cpu_percent(interval=None) or 0.0
                    mem_info = proc.memory_info()
                    rss = mem_info.rss if mem_info else 0
                    mem_pct = proc.memory_percent() or 0.0
                    num_threads = proc.num_threads() or 0
                    create_time = proc.create_time() or 0.0
                    try:
                        cmdline_list = proc.cmdline()
                        cmdline = " ".join(cmdline_list) if cmdline_list else name
                    except (psutil.AccessDenied, psutil.ZombieProcess):
                        cmdline = name

                norm_cpu = min(100.0, raw_cpu / logical_cpus)
                procs.append(
                    ProcessInfo(
                        pid=pid,
                        name=name,
                        username=username,
                        status=status,
                        cpu_pct=norm_cpu,
                        memory_bytes=rss,
                        memory_pct=mem_pct,
                        gpu_pct=gpu_pct_by_pid.get(pid),
                        gpu_memory_bytes=gpu_mem_by_pid.get(pid),
                        cmdline=cmdline,
                        num_threads=num_threads,
                        create_time=create_time,
                    )
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                self._proc_cache.pop(pid, None)
                continue
        return procs

    def _collect_gpu_process_usage(self) -> Tuple[Dict[int, int], Dict[int, float]]:
        mem_map: Dict[int, int] = {}
        pct_map: Dict[int, float] = {}

        # 1. NVML per-process GPU memory & SM utilization
        if self._nvml is not None and self._nvml_handles:
            for handle in self._nvml_handles:
                for fn_name in (
                    "nvmlDeviceGetComputeRunningProcesses",
                    "nvmlDeviceGetGraphicsRunningProcesses",
                ):
                    fn = getattr(self._nvml, fn_name, None)
                    if fn is None:
                        continue
                    try:
                        for item in fn(handle):
                            used = getattr(item, "usedGpuMemory", None)
                            if used is not None and used > 0:
                                mem_map[item.pid] = mem_map.get(item.pid, 0) + int(used)
                    except Exception:
                        pass
                try:
                    samples = self._nvml.nvmlDeviceGetProcessUtilization(handle, 0)
                    for s in samples:
                        pct_map[s.pid] = max(pct_map.get(s.pid, 0.0), float(s.smUtil))
                except Exception:
                    pass

        # 2. Linux DRM fdinfo (AMD / Intel) for accessible processes
        now = time.time()
        try:
            proc_root = Path("/proc")
            for pid_dir in proc_root.iterdir():
                if not pid_dir.name.isdigit():
                    continue
                try:
                    if pid_dir.stat().st_uid != self._uid:
                        continue
                except OSError:
                    continue

                pid = int(pid_dir.name)
                fdinfo_dir = pid_dir / "fdinfo"
                if not fdinfo_dir.is_dir():
                    continue

                clients_seen: Dict[str, Tuple[int, Optional[int]]] = {}
                try:
                    for fd_file in fdinfo_dir.iterdir():
                        try:
                            txt = fd_file.read_text(encoding="utf-8", errors="ignore")
                        except OSError:
                            continue
                        if "drm-driver:" not in txt:
                            continue
                        client_id = None
                        vram_b = 0
                        gtt_b = 0
                        gfx_ns: Optional[int] = None
                        for line in txt.splitlines():
                            if line.startswith("drm-client-id:"):
                                client_id = line.split(":", 1)[1].strip()
                            elif line.startswith("drm-resident-vram:") or line.startswith("drm-total-vram:"):
                                val = _parse_size_to_bytes(line.split(":", 1)[1])
                                if val and line.startswith("drm-resident-vram:"):
                                    vram_b = val
                                elif val and vram_b == 0:
                                    vram_b = val
                            elif line.startswith("drm-resident-gtt:"):
                                val = _parse_size_to_bytes(line.split(":", 1)[1])
                                if val:
                                    gtt_b = val
                            elif line.startswith("drm-engine-gfx:"):
                                m = re.search(r"(\d+)\s*ns", line)
                                if m:
                                    gfx_ns = int(m.group(1))
                        key = client_id or fd_file.name
                        total_mem = vram_b if vram_b > 0 else gtt_b
                        if key not in clients_seen:
                            clients_seen[key] = (total_mem, gfx_ns)
                except OSError:
                    continue

                if clients_seen:
                    tot_mem = sum(v[0] for v in clients_seen.values())
                    if tot_mem > 0:
                        mem_map[pid] = mem_map.get(pid, 0) + tot_mem
                    total_ns = sum(v[1] for v in clients_seen.values() if v[1] is not None)
                    if total_ns > 0:
                        prev = self._prev_drm_ns.get((pid, "gfx"))
                        if prev is not None and now > prev[1]:
                            dt_ns = (now - prev[1]) * 1e9
                            dns = total_ns - prev[0]
                            if dns >= 0 and dt_ns > 0:
                                pct_map[pid] = min(100.0, (dns / dt_ns) * 100.0)
                        self._prev_drm_ns[(pid, "gfx")] = (total_ns, now)
        except Exception:
            pass

        return mem_map, pct_map
