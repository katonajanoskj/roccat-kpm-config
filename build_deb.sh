#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_NAME="roccat-kpm-config"
VERSION="1.0.2"
ARCH="all"
BUILD_ROOT="${SCRIPT_DIR}/build/${PKG_NAME}_${VERSION}_${ARCH}"
DIST_DIR="${SCRIPT_DIR}/dist"
OUT_DEB="${DIST_DIR}/${PKG_NAME}_${VERSION}_${ARCH}.deb"

rm -rf "${BUILD_ROOT}"
mkdir -p \
  "${BUILD_ROOT}/DEBIAN" \
  "${BUILD_ROOT}/usr/bin" \
  "${BUILD_ROOT}/usr/lib/${PKG_NAME}/roccat_kpm" \
  "${BUILD_ROOT}/usr/share/applications" \
  "${BUILD_ROOT}/usr/share/icons/hicolor/scalable/apps" \
  "${BUILD_ROOT}/usr/share/doc/${PKG_NAME}" \
  "${BUILD_ROOT}/etc/udev/rules.d" \
  "${DIST_DIR}"

# Python modulok
install -m 0644 "${SCRIPT_DIR}/roccat_kpm/__init__.py" "${BUILD_ROOT}/usr/lib/${PKG_NAME}/roccat_kpm/__init__.py"
install -m 0644 "${SCRIPT_DIR}/roccat_kpm/protocol.py" "${BUILD_ROOT}/usr/lib/${PKG_NAME}/roccat_kpm/protocol.py"
install -m 0644 "${SCRIPT_DIR}/roccat_kpm/gui.py" "${BUILD_ROOT}/usr/lib/${PKG_NAME}/roccat_kpm/gui.py"
install -m 0755 "${SCRIPT_DIR}/roccat_kpm_config.py" "${BUILD_ROOT}/usr/lib/${PKG_NAME}/roccat_kpm_config.py"

# Indító wrapper /usr/bin alatt
cat << 'EOF' > "${BUILD_ROOT}/usr/bin/roccat-kpm-config"
#!/usr/bin/env sh
export PYTHONPATH="/usr/lib/roccat-kpm-config${PYTHONPATH:+:$PYTHONPATH}"
exec python3 /usr/lib/roccat-kpm-config/roccat_kpm_config.py "$@"
EOF
chmod 0755 "${BUILD_ROOT}/usr/bin/roccat-kpm-config"

# udev szabály (70-es sorszám, hogy a 73-seat-late.rules feldolgozza a TAG+="uaccess"-t)
install -m 0644 "${SCRIPT_DIR}/70-roccat-kpm.rules" "${BUILD_ROOT}/etc/udev/rules.d/70-roccat-kpm.rules"

# Ikon és dokumentáció
install -m 0644 "${SCRIPT_DIR}/assets/${PKG_NAME}.svg" \
  "${BUILD_ROOT}/usr/share/icons/hicolor/scalable/apps/${PKG_NAME}.svg"
install -m 0644 "${SCRIPT_DIR}/README.md" "${BUILD_ROOT}/usr/share/doc/${PKG_NAME}/README.md"
install -m 0644 "${SCRIPT_DIR}/LICENSE" "${BUILD_ROOT}/usr/share/doc/${PKG_NAME}/copyright"

# Start menü bejegyzés
cat << 'EOF' > "${BUILD_ROOT}/usr/share/applications/${PKG_NAME}.desktop"
[Desktop Entry]
Type=Application
Name=ROCCAT Kone Pure Military Beállító
Name[en]=ROCCAT Kone Pure Military Config
Comment=DPI, Polling Rate, RGB LED és gombok beállítása ROCCAT Kone Pure Military egérhez
Comment[en]=Configure DPI, Polling Rate, RGB LED and buttons for ROCCAT Kone Pure Military
Exec=/usr/bin/roccat-kpm-config
Icon=roccat-kpm-config
Terminal=false
Categories=Settings;HardwareSettings;Utility;
Keywords=roccat;mouse;dpi;polling;gaming;kone;
StartupNotify=false
EOF
chmod 0644 "${BUILD_ROOT}/usr/share/applications/${PKG_NAME}.desktop"

# DEBIAN/control
INSTALLED_SIZE=$(du -sk "${BUILD_ROOT}/usr" "${BUILD_ROOT}/etc" | awk '{s+=$1} END {print s}')
cat << EOF > "${BUILD_ROOT}/DEBIAN/control"
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${INSTALLED_SIZE}
Maintainer: Katona <jk.github@icloud.com>
Depends: python3, python3-gi, gir1.2-gtk-3.0
Description: ROCCAT Kone Pure Military (1e7d:2dbf) beállító alkalmazás Linuxra
 Natív GTK3 grafikus és parancssori konfigurációs eszköz ROCCAT Kone Pure
 Military és Optical Black gamer egerekhez (DPI, polling rate, RGB LED,
 szenzor és gombkiosztás).
EOF

# DEBIAN/postinst
cat << 'EOF' > "${BUILD_ROOT}/DEBIAN/postinst"
#!/bin/sh
set -e
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
    udevadm trigger --action=change --subsystem-match=hidraw || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
exit 0
EOF
chmod 0755 "${BUILD_ROOT}/DEBIAN/postinst"

# DEBIAN/postrm
cat << 'EOF' > "${BUILD_ROOT}/DEBIAN/postrm"
#!/bin/sh
set -e
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
exit 0
EOF
chmod 0755 "${BUILD_ROOT}/DEBIAN/postrm"

find "${BUILD_ROOT}" -type d -exec chmod 0755 {} +
dpkg-deb --root-owner-group --build "${BUILD_ROOT}" "${OUT_DEB}"
echo "Elkészült: ${OUT_DEB}"
