#!/usr/bin/env bash
set -euo pipefail

PURGE=0
if [ "${1:-}" = "--purge" ]; then
    PURGE=1
fi

APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/alienrgb"
BIN_LINK="$HOME/.local/bin/alienrgb"
DESKTOP_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/applications/alienrgb.desktop"
ICON_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/alienrgb.svg"
SERVICE_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/alienrgb-monitor.service"
CFG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/alienrgb"

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user disable --now alienrgb-monitor.service 2>/dev/null || true
fi

rm -rf "$APP_DIR" "$BIN_LINK" "$DESKTOP_FILE" "$ICON_FILE" "$SERVICE_FILE"

if [ "$PURGE" -eq 1 ]; then
    rm -rf "$CFG_DIR"
fi

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload 2>/dev/null || true
fi

if [ -f /etc/udev/rules.d/70-alienrgb.rules ]; then
    echo "==> Rimozione /etc/udev/rules.d/70-alienrgb.rules (richiede privilegi amministratore)"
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

echo "Alienware RGB Studio rimosso."
