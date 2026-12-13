#!/bin/bash
# Rebuild the macOS package for a UI workstream from this checkout and the pinned FreeCAD 1.1.4 disk image, then
# verify the bundle's signature. Usage: tools/ui_package.sh <workstream>   (for example UI1)
# The package lands in artifacts/release/ui-<workstream>/macos/FormaMill.app (git-ignored).
set -euo pipefail
ws="$1"
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
dmg="${FORMAMILL_ENGINE_DMG:-$root/artifacts/release/final-macos/FreeCAD-1.1.4-macOS-arm64.dmg}"
expected=071343b4abb70492b75c973f41eaf1d2528f9b9c7ea018d22a4f46ae14d27ac0
[ "$(shasum -a 256 "$dmg" | cut -d' ' -f1)" = "$expected" ] || { echo "Engine image checksum mismatch" >&2; exit 3; }
mount="$(mktemp -d "${TMPDIR:-/tmp}/formamill-engine.XXXXXX")"
hdiutil attach -readonly -nobrowse -mountpoint "$mount" "$dmg" > /dev/null
trap 'hdiutil detach "$mount" > /dev/null 2>&1 || hdiutil detach -force "$mount" > /dev/null 2>&1 || true' EXIT
engine="$(find "$mount" -maxdepth 1 -name '*.app' | head -1)"
stage="$root/artifacts/release/ui-$ws/macos"
if [ -d "$stage" ]; then
    # macOS App Management can refuse to change a built bundle's files; move the old stage aside instead.
    mkdir -p "$root/artifacts/release/old"
    mv "$stage" "$root/artifacts/release/old/ui-$ws-$(date +%s)"
fi
FORMAMILL_ENGINE_APP="$engine" bash tools/package_desktop.sh macos "$stage"
codesign --verify --deep --strict "$stage/FormaMill.app"
echo "Packaged $stage/FormaMill.app"
