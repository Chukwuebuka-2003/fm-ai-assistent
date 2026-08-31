#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

uv run pyinstaller --clean --noconfirm packaging/fm-ai-assistent.spec
rm -rf build/AppDir
install -Dm755 dist/fm-ai-assistent build/AppDir/usr/bin/fm-ai-assistent
install -Dm644 packaging/linux/fm-ai-assistent.desktop \
  build/AppDir/usr/share/applications/fm-ai-assistent.desktop
install -Dm644 packaging/linux/fm-ai-assistent.svg \
  build/AppDir/usr/share/icons/hicolor/scalable/apps/fm-ai-assistent.svg
install -Dm644 packaging/linux/fm-ai-assistent.metainfo.xml \
  build/AppDir/usr/share/metainfo/fm-ai-assistent.metainfo.xml
cp packaging/linux/fm-ai-assistent.desktop build/AppDir/
cp packaging/linux/fm-ai-assistent.svg build/AppDir/

LINUXDEPLOY="${LINUXDEPLOY:-linuxdeploy}"
if ! command -v "$LINUXDEPLOY" >/dev/null 2>&1; then
  echo "linuxdeploy is required to produce the AppImage" >&2
  exit 2
fi
ARCH=x86_64 OUTPUT="FM_AI_Assistent-x86_64.AppImage" \
  "$LINUXDEPLOY" --appdir build/AppDir --desktop-file packaging/linux/fm-ai-assistent.desktop \
  --icon-file packaging/linux/fm-ai-assistent.svg --output appimage
