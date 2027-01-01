#!/usr/bin/env bash
# Build dist/lumi_<version>_all.deb
set -euo pipefail
umask 022
SRC="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(python3 -B -c "import sys; sys.path.insert(0, '$SRC'); import lumi; print(lumi.__version__)")"
BUILD="$(mktemp -d)"; ROOT="$BUILD/lumi"; trap 'rm -rf "$BUILD"' EXIT
install -d "$ROOT/DEBIAN" "$ROOT/usr/lib/lumi" "$ROOT/usr/bin" "$ROOT/usr/share/applications" \
  "$ROOT/usr/share/icons/hicolor/scalable/apps" "$ROOT/usr/share/doc/lumi"
cp -r "$SRC/lumi" "$SRC/bin" "$ROOT/usr/lib/lumi/"
find "$ROOT/usr/lib/lumi" -name '__pycache__' -prune -exec rm -rf {} +
chmod 755 "$ROOT/usr/lib/lumi/bin/lumi"; find "$ROOT/usr/lib/lumi/lumi" -type f -exec chmod 644 {} +
ln -s ../lib/lumi/bin/lumi "$ROOT/usr/bin/lumi"
install -m644 "$SRC/data/lumi.svg" "$ROOT/usr/share/icons/hicolor/scalable/apps/"
install -m644 "$SRC/README.md" "$ROOT/usr/share/doc/lumi/README.md"
cat > "$ROOT/usr/share/doc/lumi/copyright" <<TXT
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: lumi

Files: *
License: MIT
TXT
cat > "$ROOT/usr/share/applications/io.github.papersciencemind.Lumi.desktop" <<TXT
[Desktop Entry]
Type=Application
Name=Lumi
Comment=Picture viewer
Exec=lumi %F
Icon=lumi
Categories=Graphics;Viewer;
MimeType=image/png;image/jpeg;image/gif;image/webp;image/bmp;image/tiff;image/svg+xml;image/avif;image/heif;image/heic;
StartupNotify=true
StartupWMClass=io.github.papersciencemind.Lumi
TXT
SIZE="$(du -sk "$ROOT/usr" | awk '{print $1}')"
cat > "$ROOT/DEBIAN/control" <<TXT
Package: lumi
Version: $VERSION
Section: graphics
Priority: optional
Architecture: all
Installed-Size: $SIZE
Depends: python3 (>= 3.10), python3-gi, python3-gi-cairo, python3-cairo, python3-numpy, python3-pil, gir1.2-gtk-4.0 (>= 4.10), gir1.2-gtk-3.0, gir1.2-gdkpixbuf-2.0
Recommends: webp-pixbuf-loader, heif-gdk-pixbuf
Maintainer: Lumi <noreply@example.invalid>
Description: Smooth picture viewer for Linux Mint Cinnamon
 Zoom and pan drawn by the graphics card, a strip of small pictures, full screen.
TXT
mkdir -p "$SRC/dist"
dpkg-deb --root-owner-group --build "$ROOT" "$SRC/dist/lumi_${VERSION}_all.deb" >/dev/null
echo "built $SRC/dist/lumi_${VERSION}_all.deb"
