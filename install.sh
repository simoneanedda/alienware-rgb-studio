#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/alienrgb"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
SYSTEMD_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

echo "==> Installazione Alienware RGB Studio in $APP_DIR"
mkdir -p "$APP_DIR/alienrgb" "$APP_DIR/bin" "$APP_DIR/data" "$BIN_DIR" "$APPS_DIR" "$ICON_DIR" "$SYSTEMD_DIR"

cp "$ROOT"/alienrgb/*.py "$APP_DIR/alienrgb/"
install -m 0755 "$ROOT/bin/alienrgb" "$APP_DIR/bin/alienrgb"
cp "$ROOT"/data/*.json "$APP_DIR/data/"
ln -sf "$APP_DIR/bin/alienrgb" "$BIN_DIR/alienrgb"

install -m 0644 "$ROOT/packaging/alienrgb.svg" "$ICON_DIR/alienrgb.svg"
sed "s|^Exec=.*|Exec=$BIN_DIR/alienrgb|" "$ROOT/packaging/alienrgb.desktop" > "$APPS_DIR/alienrgb.desktop"
sed "s|^ExecStart=.*|ExecStart=$BIN_DIR/alienrgb monitor|" "$ROOT/packaging/alienrgb-monitor.service" > "$SYSTEMD_DIR/alienrgb-monitor.service"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q "$APPS_DIR" || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" || true
fi

echo "==> Installazione regole udev in /etc/udev/rules.d/70-alienrgb.rules (richiede privilegi amministratore)"
ELEVATE=""
if [ "$(id -u)" -eq 0 ]; then
    ELEVATE=""
elif command -v sudo >/dev/null 2>&1; then
    ELEVATE="sudo"
elif command -v pkexec >/dev/null 2>&1; then
    ELEVATE="pkexec"
else
    echo "Attenzione: né sudo né pkexec trovati. Copia manualmente packaging/70-alienrgb.rules in /etc/udev/rules.d/." >&2
fi

if [ -n "$ELEVATE" ] || [ "$(id -u)" -eq 0 ]; then
    $ELEVATE install -m 0644 "$ROOT/packaging/70-alienrgb.rules" /etc/udev/rules.d/70-alienrgb.rules
    $ELEVATE udevadm control --reload-rules || true
    $ELEVATE udevadm trigger --subsystem-match=hidraw || true
    $ELEVATE udevadm trigger --subsystem-match=platform-profile || true
    $ELEVATE udevadm trigger --subsystem-match=hwmon || true
fi

if command -v systemctl >/dev/null 2>&1; then
    echo "==> Attivazione servizio ripristino automatico (alienrgb-monitor.service)"
    systemctl --user daemon-reload || true
    systemctl --user enable --now alienrgb-monitor.service || true
fi

echo ""
echo "Installazione completata!"
echo "  Avvia la GUI dal menu applicazioni («Alienware RGB Studio») oppure esegui: $BIN_DIR/alienrgb"
echo "  Verifica hardware: $BIN_DIR/alienrgb probe"
