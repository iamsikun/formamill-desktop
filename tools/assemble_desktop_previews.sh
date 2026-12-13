#!/usr/bin/env bash
set -euo pipefail
mac="$1"
win="$2"
out="$3"
freecad_mac="$4"
freecad_win="$5"
mkdir -p "$out"
verify() {
    printf '%s  %s\n' "$1" "$2" | shasum -a 256 -c
}
verify 071343b4abb70492b75c973f41eaf1d2528f9b9c7ea018d22a4f46ae14d27ac0 "$freecad_mac"
verify 4828741fc91ee37fafcdb97a1abacb18b04ba451ac4372d9ff7a7349b36f4d6d "$freecad_win"
if compgen -G "$mac/Blender-*.dmg" >/dev/null || compgen -G "$win/Blender-*.msi" >/dev/null; then
    echo "Found legacy installers. Use an empty staging folder." >&2
    exit 2
fi
# macOS: FreeCAD is bundled inside FormaMill.app.
rm -f "$mac/FreeCAD-1.1.4-macOS-arm64.dmg"
ln -sfn /Applications "$mac/Applications"
# Windows: FreeCAD is unpacked into engine\ (see package_desktop.sh); no installer ships.
rm -f "$win/FreeCAD-1.1.4-Windows-x64.exe"
find "$mac" "$win" \( -name .DS_Store -o -name '._*' \) -delete
# macOS ships as a disk image: it keeps the bundled engine's signature attributes intact (a zip cannot
# without AppleDouble ._ files) and gives the usual drag-to-Applications install.
rm -f "$out/FormaMill-0.1.0-macOS-arm64-preview.dmg" "$out/FormaMill-0.1.0-macOS-arm64-preview.zip"
hdiutil create -quiet -volname "FormaMill 0.1.0" -srcfolder "$mac" -fs HFS+ -format ULFO \
    "$out/FormaMill-0.1.0-macOS-arm64-preview.dmg"
out="$(cd "$out" && pwd)"
scratch="$(mktemp -d "$out/windows-zip.XXXXXX")"
trap 'rmdir "$scratch" 2>/dev/null || true' EXIT
(cd "$win" && zip -X -q -r "$scratch/preview.zip" . -x '*/.DS_Store' '.DS_Store' '*/._*' '._*')
mv "$scratch/preview.zip" "$out/FormaMill-0.1.0-Windows-x64-preview.zip"
(cd "$out" && shasum -a 256 FormaMill-0.1.0-macOS-arm64-preview.dmg FormaMill-0.1.0-Windows-x64-preview.zip > SHA256SUMS)
cat "$out/SHA256SUMS"
