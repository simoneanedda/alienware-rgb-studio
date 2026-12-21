#!/usr/bin/env bash
set -euo pipefail

PURGE=0
if [ "${1:-}" = "--purge" ]; then
    PURGE=1
fi

APP_ID="dev.alienrgb.Studio"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/alienrgb"
BIN_LINK="$HOME/.local/bin/alienrgb"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor"
SERVICE_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/alienrgb-monitor.service"
CFG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/alienrgb"

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user disable --now alienrgb-monitor.service 2>/dev/null || true
fi

rm -rf "$APP_DIR" "$BIN_LINK" "$APPS_DIR/$APP_ID.desktop" "$APPS_DIR/alienrgb.desktop" "$SERVICE_FILE"
rm -f "$ICON_ROOT/scalable/apps/$APP_ID.svg" "$ICON_ROOT/scalable/apps/alienrgb.svg" "${XDG_DATA_HOME:-$HOME/.local/share}/icons/$APP_ID.png"
for sz in 48 64 128 256 512; do
    rm -f "$ICON_ROOT/${sz}x${sz}/apps/$APP_ID.png"
done

if [ "$PURGE" -eq 1 ]; then
    rm -rf "$CFG_DIR"
fi

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload 2>/dev/null || true
fi

if [ -f /etc/udev/rules.d/70-alienrgb.rules ]; then
    echo "==> Removing /etc/udev/rules.d/70-alienrgb.rules (requires admin privileges)"
    if [ "$(id -u)" -eq 0 ]; then
        rm -f /etc/udev/rules.d/70-alienrgb.rules
        udevadm control --reload-rules || true
    elif command -v sudo >/dev/null 2>&1; then
        sudo rm -f /etc/udev/rules.d/70-alienrgb.rules
        sudo udevadm control --reload-rules || true
    elif command -v pkexec >/dev/null 2>&1; then
        pkexec rm -f /etc/udev/rules.d/70-alienrgb.rules
        pkexec udevadm control --reload-rules || true
    fi
fi

echo "Alienware RGB Studio removed."
