#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=== TITAN MONITOR Uninstaller ==="

rm -f "$HOME/.local/share/applications/titan-monitor.desktop"
rm -f "$HOME/.local/share/icons/hicolor/scalable/apps/titan-monitor.svg"
rm -f "$HOME/.local/bin/titan-monitor"
rm -f "$HOME/.config/autostart/titan-monitor.desktop"

read -r -p "Remove virtual environment ($PROJECT_DIR/.venv)? [y/N] " REPLY
if [[ "${REPLY:-N}" =~ ^[Yy]$ ]]; then
    rm -rf "$PROJECT_DIR/.venv"
    echo "Removed .venv"
fi

read -r -p "Remove saved settings and logs (~/.config/titan-monitor and ~/.local/share/titan-monitor)? [y/N] " REPLY2
if [[ "${REPLY2:-N}" =~ ^[Yy]$ ]]; then
    rm -rf "$HOME/.config/titan-monitor" "$HOME/.local/share/titan-monitor"
    echo "Removed configuration and logs"
fi

echo "TITAN MONITOR uninstalled."
