#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
uv run pyinstaller --clean --noconfirm packaging/fm-ai-assistent.spec
mkdir -p build/AppDir/usr/bin build/AppDir/usr/share/applications
cp dist/fm-ai-assistent build/AppDir/usr/bin/
cp packaging/linux/fm-ai-assistent.desktop build/AppDir/usr/share/applications/
cp packaging/linux/fm-ai-assistent.desktop build/AppDir/
if [[ -f packaging/linux/fm-ai-assistent.png ]]; then
  cp packaging/linux/fm-ai-assistent.png build/AppDir/
fi
LINUXDEPLOY="${LINUXDEPLOY:-linuxdeploy}"
if ! command -v "$LINUXDEPLOY" >/dev/null 2>&1; then
  echo "linuxdeploy is required to produce the AppImage" >&2
  exit 2
fi
OUTPUT="FM_AI_Assistent-x86_64.AppImage" "$LINUXDEPLOY" --appdir build/AppDir --output appimage
