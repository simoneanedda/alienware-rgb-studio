#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ID="dev.alienrgb.Studio"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/alienrgb"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor"
SYSTEMD_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

echo "==> Installing Alienware RGB Studio into $APP_DIR"
mkdir -p "$APP_DIR/alienrgb" "$APP_DIR/bin" "$APP_DIR/data" "$BIN_DIR" "$APPS_DIR" "$ICON_ROOT/scalable/apps" "$SYSTEMD_DIR"

cp "$ROOT"/alienrgb/*.py "$APP_DIR/alienrgb/"
install -m 0755 "$ROOT/bin/alienrgb" "$APP_DIR/bin/alienrgb"
cp "$ROOT"/data/*.json "$APP_DIR/data/"
install -m 0644 "$ROOT/packaging/icons/128x128/$APP_ID.png" "$APP_DIR/data/$APP_ID.png"
ln -sf "$APP_DIR/bin/alienrgb" "$BIN_DIR/alienrgb"

# Install scalable SVG + multi-resolution PNG icons
if [ ! -f "$ICON_ROOT/index.theme" ] && [ -f /usr/share/icons/hicolor/index.theme ]; then
    install -m 0644 /usr/share/icons/hicolor/index.theme "$ICON_ROOT/index.theme"
fi
install -m 0644 "$ROOT/packaging/$APP_ID.svg" "$ICON_ROOT/scalable/apps/$APP_ID.svg"
install -m 0644 "$ROOT/packaging/icons/256x256/$APP_ID.png" "${XDG_DATA_HOME:-$HOME/.local/share}/icons/$APP_ID.png"
for sz in 48 64 128 256 512; do
    mkdir -p "$ICON_ROOT/${sz}x${sz}/apps"
    install -m 0644 "$ROOT/packaging/icons/${sz}x${sz}/$APP_ID.png" "$ICON_ROOT/${sz}x${sz}/apps/$APP_ID.png"
done

# Desktop entry (remove legacy alienrgb.desktop if present; use absolute Icon path for COSMIC/Wayland reliability)
rm -f "$APPS_DIR/alienrgb.desktop" "$ICON_ROOT/scalable/apps/alienrgb.svg"
sed -e "s|^Exec=.*|Exec=$BIN_DIR/alienrgb|" \
    -e "s|^Icon=.*|Icon=$ICON_ROOT/256x256/apps/$APP_ID.png|" \
    "$ROOT/packaging/$APP_ID.desktop" > "$APPS_DIR/$APP_ID.desktop"
chmod 0644 "$APPS_DIR/$APP_ID.desktop"
sed "s|^ExecStart=.*|ExecStart=$BIN_DIR/alienrgb monitor|" "$ROOT/packaging/alienrgb-monitor.service" > "$SYSTEMD_DIR/alienrgb-monitor.service"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q "$APPS_DIR" || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t -q "$ICON_ROOT" || true
fi

echo "==> Installing udev rules in /etc/udev/rules.d/70-alienrgb.rules (requires admin privileges)"
ELEVATE=""
if [ "$(id -u)" -eq 0 ]; then
    ELEVATE=""
elif command -v sudo >/dev/null 2>&1; then
    ELEVATE="sudo"
elif command -v pkexec >/dev/null 2>&1; then
    ELEVATE="pkexec"
else
    echo "Warning: neither sudo nor pkexec found. Copy packaging/70-alienrgb.rules to /etc/udev/rules.d/ manually." >&2
fi

if [ -n "$ELEVATE" ] || [ "$(id -u)" -eq 0 ]; then
    $ELEVATE install -m 0644 "$ROOT/packaging/70-alienrgb.rules" /etc/udev/rules.d/70-alienrgb.rules
    $ELEVATE udevadm control --reload-rules || true
    $ELEVATE udevadm trigger --subsystem-match=hidraw || true
    $ELEVATE udevadm trigger --subsystem-match=platform-profile || true
    $ELEVATE udevadm trigger --subsystem-match=hwmon || true
fi

if command -v systemctl >/dev/null 2>&1; then
    echo "==> Enabling background auto-restore service (alienrgb-monitor.service)"
    systemctl --user daemon-reload || true
    systemctl --user enable --now alienrgb-monitor.service || true
fi

echo ""
echo "Installation complete!"
echo "  Launch the GUI from your app menu (\"Alienware RGB Studio\") or run: $BIN_DIR/alienrgb"
echo "  Verify controllers: $BIN_DIR/alienrgb probe"
