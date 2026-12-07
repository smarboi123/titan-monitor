#!/usr/bin/env python3
"""Entry point for TITAN MONITOR — Advanced Linux CPU & GPU Monitoring Suite."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def _ensure_venv() -> None:
    """If launched with system python3 while .venv exists, re-exec inside .venv."""
    try:
        import PySide6  # noqa: F401
        import pyqtgraph  # noqa: F401
    except ImportError:
        venv_dir = Path(__file__).resolve().parent / ".venv"
        venv_py = venv_dir / "bin" / "python3"
        if venv_py.exists() and Path(sys.prefix).resolve() != venv_dir.resolve():
            os.execv(str(venv_py), [str(venv_py), *sys.argv])


_ensure_venv()

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.config import ConfigManager  # noqa: E402
from ui.main_window import TitanMainWindow  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="TITAN MONITOR — Linux Hardware Telemetry Suite")
    parser.add_argument("--minimized", action="store_true", help="Start minimized to system tray")
    args, qt_args = parser.parse_known_args()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("TITAN MONITOR")
    app.setOrganizationName("TitanMonitor")

    cfg = ConfigManager()
    win = TitanMainWindow(cfg)

    start_min = args.minimized or cfg.settings.start_minimized
    if start_min and win.tray_icon is not None and cfg.settings.tray_enabled:
        win.hide()
    else:
        win.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
