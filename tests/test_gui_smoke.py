"""GUI integration smoke test using real hardware polling and all 10 pages / 6 themes."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from core.config import ConfigManager
from themes import THEMES
from ui.main_window import TitanMainWindow


def test_gui_smoke_all_pages_and_themes(tmp_path: Path):
    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"

    app = QApplication.instance() or QApplication([])
    cfg = ConfigManager(tmp_path / "settings.json")
    cfg.settings.tray_enabled = False  # avoid tray popup in test

    win = TitanMainWindow(cfg)
    win.show()

    received_snaps = []
    win.service.worker.snapshot_ready.connect(lambda s: received_snaps.append(s))

    # Cycle through all 10 pages and all 6 themes while worker ticks
    def step_pages():
        for i in range(10):
            win.switch_page(i)
            app.processEvents()
        for tkey in THEMES:
            cfg.settings.theme = tkey
            win.apply_settings(cfg.settings, save=False)
            app.processEvents()

    QTimer.singleShot(400, step_pages)
    QTimer.singleShot(1600, win.quit_application)
    app.exec()

    assert len(received_snaps) >= 1
    snap = received_snaps[-1]
    assert snap.cpu.model_name != ""
    assert snap.memory.total_bytes > 0
    print(
        f"GUI Smoke OK | snaps={len(received_snaps)} | CPU={snap.cpu.model_name} "
        f"({snap.cpu.overall_utilization_pct:.1f}%, {snap.cpu.package_temp_c}C) | "
        f"GPUs={len(snap.gpus)} | Sensors={len(snap.sensors)}"
    )
