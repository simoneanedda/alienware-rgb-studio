#!/usr/bin/env bash
set -euo pipefail
umask 022

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PKG="alienware-rgb-studio"
APP_ID="dev.alienrgb.Studio"
VERSION="$(python3 -c "import re; print(re.search(r'__version__\s*=\s*\"([^\"]+)\"', open('$ROOT/alienrgb/__init__.py').read()).group(1))")"
ARCH="all"
DIST_DIR="$ROOT/dist"
OUT_DEB="$DIST_DIR/${PKG}_${VERSION}_${ARCH}.deb"

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

mkdir -p \
    "$STAGE/DEBIAN" \
    "$STAGE/usr/lib/alienrgb/alienrgb" \
    "$STAGE/usr/lib/alienrgb/bin" \
    "$STAGE/usr/lib/alienrgb/data" \
    "$STAGE/usr/bin" \
    "$STAGE/usr/share/applications" \
    "$STAGE/usr/share/icons/hicolor/scalable/apps" \
    "$STAGE/usr/share/pixmaps" \
    "$STAGE/usr/lib/udev/rules.d" \
    "$STAGE/usr/lib/systemd/user" \
    "$STAGE/usr/share/doc/$PKG"

# Application files
install -m 0644 "$ROOT"/alienrgb/*.py "$STAGE/usr/lib/alienrgb/alienrgb/"
install -m 0755 "$ROOT/bin/alienrgb" "$STAGE/usr/lib/alienrgb/bin/alienrgb"
install -m 0644 "$ROOT"/data/*.json "$STAGE/usr/lib/alienrgb/data/"
install -m 0644 "$ROOT/packaging/icons/128x128/$APP_ID.png" "$STAGE/usr/lib/alienrgb/data/$APP_ID.png"
ln -s ../lib/alienrgb/bin/alienrgb "$STAGE/usr/bin/alienrgb"

# Desktop integration & multi-resolution icons
install -m 0644 "$ROOT/packaging/$APP_ID.desktop" "$STAGE/usr/share/applications/$APP_ID.desktop"
install -m 0644 "$ROOT/packaging/$APP_ID.svg" "$STAGE/usr/share/icons/hicolor/scalable/apps/$APP_ID.svg"
install -m 0644 "$ROOT/packaging/icons/256x256/$APP_ID.png" "$STAGE/usr/share/pixmaps/$APP_ID.png"
for sz in 48 64 128 256 512; do
    mkdir -p "$STAGE/usr/share/icons/hicolor/${sz}x${sz}/apps"
    install -m 0644 "$ROOT/packaging/icons/${sz}x${sz}/$APP_ID.png" "$STAGE/usr/share/icons/hicolor/${sz}x${sz}/apps/$APP_ID.png"
done

# udev rules, systemd user service, docs
install -m 0644 "$ROOT/packaging/70-alienrgb.rules" "$STAGE/usr/lib/udev/rules.d/70-alienrgb.rules"
install -m 0644 "$ROOT/packaging/alienrgb-monitor.service" "$STAGE/usr/lib/systemd/user/alienrgb-monitor.service"
install -m 0644 "$ROOT/README.md" "$STAGE/usr/share/doc/$PKG/README.md"
install -m 0644 "$ROOT/LICENSE" "$STAGE/usr/share/doc/$PKG/copyright"

INSTALLED_KB="$(du -sk "$STAGE/usr" | awk '{print $1}')"

cat > "$STAGE/DEBIAN/control" <<EOF
Package: $PKG
Version: $VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Installed-Size: $INSTALLED_KB
Maintainer: Simone Anedda <simoneanedda02@gmail.com>
Depends: python3 (>= 3.10), python3-gi, python3-cairo, gir1.2-gtk-4.0, gir1.2-adw-1, gir1.2-graphene-1.0, udev
Recommends: polkitd | policykit-1
Suggests: acpi-call-dkms
Description: Native GTK4 RGB controller for Alienware laptops (AW-ELC + Darfon)
 Alienware RGB Studio provides native Linux control over Alienware AW-ELC
 chassis lighting controllers (187c:0550/0551) and Darfon per-key RGB
 keyboards (0d62:*), verified on Alienware 16 Area-51 (AA16250, 134 LEDs).
 .
 Features an interactive GTK4/Libadwaita UI with per-key & per-LED painting,
 hardware animations, custom scene profiles, CLI automation, BIOS/WMI
 touchpad backlight control, and automatic login/resume restore daemon.
EOF

cat > "$STAGE/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e

if command -v python3 >/dev/null 2>&1; then
    python3 -m compileall -q /usr/lib/alienrgb/alienrgb || true
fi

if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
    udevadm trigger --subsystem-match=hidraw || true
    udevadm trigger --subsystem-match=platform-profile || true
    udevadm trigger --subsystem-match=hwmon || true
fi

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t -q /usr/share/icons/hicolor || true
fi

if command -v systemctl >/dev/null 2>&1; then
    systemctl --global enable alienrgb-monitor.service || true
fi

exit 0
EOF
chmod 0755 "$STAGE/DEBIAN/postinst"

cat > "$STAGE/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e

find /usr/lib/alienrgb -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true

if [ "$1" = "remove" ] && command -v systemctl >/dev/null 2>&1; then
    systemctl --global disable alienrgb-monitor.service || true
fi

exit 0
EOF
chmod 0755 "$STAGE/DEBIAN/prerm"

cat > "$STAGE/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e

if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t -q /usr/share/icons/hicolor || true
fi

exit 0
EOF
chmod 0755 "$STAGE/DEBIAN/postrm"

mkdir -p "$DIST_DIR"
find "$STAGE" -type d -exec chmod 0755 {} +
dpkg-deb --root-owner-group --build "$STAGE" "$OUT_DEB"
echo ""
echo "Package built: $OUT_DEB"
ls -lh "$OUT_DEB"
