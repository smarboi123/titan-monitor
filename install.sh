#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$PROJECT_DIR/.venv"
APP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
BIN_DIR="$HOME/.local/bin"

echo "=== TITAN MONITOR Installer ==="

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required." >&2
    exit 1
fi

PY_VER=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
echo "Detected Python $PY_VER"

if ! python3 -m venv --help >/dev/null 2>&1; then
    echo "Error: python3-venv is missing. Install it with: sudo apt install python3-venv" >&2
    exit 1
fi

# Check optional Linux tools
for tool in sensors glxinfo vulkaninfo lsblk; do
    if command -v "$tool" >/dev/null 2>&1; then
        echo "[OK] Optional tool found: $tool"
    else
        echo "[INFO] Optional tool missing: $tool (some Hardware/Sensor details may be unavailable)"
    fi
done

if [ ! -d "$VENV_DIR" ]; then
    echo "Creating virtual environment in $VENV_DIR..."
    python3 -m venv "$VENV_DIR"
fi

echo "Installing Python dependencies..."
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install -r "$PROJECT_DIR/requirements.txt"

read -r -p "Install desktop launcher and 'titan-monitor' command in ~/.local? [Y/n] " REPLY
REPLY=${REPLY:-Y}
if [[ "$REPLY" =~ ^[Yy]$ ]]; then
    mkdir -p "$APP_DIR" "$ICON_DIR" "$BIN_DIR"
    cp "$PROJECT_DIR/assets/icons/titan-monitor.svg" "$ICON_DIR/titan-monitor.svg"

    cat > "$BIN_DIR/titan-monitor" <<EOF
#!/usr/bin/env bash
exec "$VENV_DIR/bin/python3" "$PROJECT_DIR/main.py" "\$@"
EOF
    chmod +x "$BIN_DIR/titan-monitor"

    cat > "$APP_DIR/titan-monitor.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=TITAN MONITOR
Comment=Advanced Linux CPU & GPU Monitoring Suite
Exec=$VENV_DIR/bin/python3 $PROJECT_DIR/main.py
Icon=$ICON_DIR/titan-monitor.svg
Terminal=false
Categories=System;Monitor;Utility;
Keywords=CPU;GPU;Temperature;Monitor;Hardware;Sensors;
EOF
    chmod +x "$APP_DIR/titan-monitor.desktop"
    echo "Desktop launcher installed to $APP_DIR/titan-monitor.desktop"
fi

echo ""
echo "Installation complete! Launch with:"
echo "  python3 $PROJECT_DIR/main.py"
