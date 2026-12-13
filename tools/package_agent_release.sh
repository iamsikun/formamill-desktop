#!/usr/bin/env bash
# Stage both launchers with bundled FreeCAD and the offline renderer, then verify archive contents.
set -euo pipefail
# A release must be rebuildable from a commit: refuse uncommitted or untracked (non-ignored) files.
if [ -n "$(git status --porcelain)" ] && [ "${FORMAMILL_ALLOW_DIRTY:-}" != 1 ]; then
    printf '%s\n' "Refusing to package: the working tree has uncommitted changes. Commit first." >&2
    git status --short >&2
    exit 3
fi
verify_flags=(--assistant)
if [ "${FORMAMILL_ALLOW_DIRTY:-}" = 1 ]; then verify_flags+=(--allow-dirty); fi
out="$1"
pinned_mac="$2"
pinned_win="$3"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
pinned_mac="$(cd "$pinned_mac" && pwd)"
pinned_win="$(cd "$pinned_win" && pwd)"
mac="$out/macos"
win="$out/windows"
freecad_mac="$pinned_mac/FreeCAD-1.1.4-macOS-arm64.dmg"
freecad_win="$pinned_win/FreeCAD_1.1.4-Windows-x86_64-py311.7z"

# Mount the pinned FreeCAD image read-only and bundle its app inside FormaMill.app.
printf '%s  %s\n' 071343b4abb70492b75c973f41eaf1d2528f9b9c7ea018d22a4f46ae14d27ac0 "$freecad_mac" | shasum -a 256 -c
engine_mount="$(mktemp -d "${TMPDIR:-/tmp}/formamill-freecad.XXXXXX")"
hdiutil attach -nobrowse -readonly -noautoopen -quiet -mountpoint "$engine_mount" "$freecad_mac"
trap 'hdiutil detach -quiet "$engine_mount" 2>/dev/null || hdiutil detach -quiet -force "$engine_mount" 2>/dev/null; rmdir "$engine_mount" 2>/dev/null || true' EXIT
FORMAMILL_ENGINE_APP="$engine_mount/FreeCAD.app" bash tools/package_desktop.sh macos "$mac"
hdiutil detach -quiet "$engine_mount" && rmdir "$engine_mount" && trap - EXIT
FORMAMILL_ENGINE_7Z="$freecad_win" bash tools/package_desktop.sh windows "$win"
mac_conda=()
if [ -n "${FORMAMILL_FREECAD_APP:-}" ] && [ -d "$FORMAMILL_FREECAD_APP/Contents/Resources/conda-meta" ]; then
    mac_conda=(--conda "$FORMAMILL_FREECAD_APP/Contents/Resources/conda-meta")
fi
uv run --frozen python -m tools.sbom "$mac/FormaMill.app/Contents/Resources/site" "$mac/metadata" \
    "${mac_conda[@]}" --binary "$freecad_mac"
uv run --frozen python -m tools.sbom "$win/site" "$win/metadata" --binary "$freecad_win"
bash tools/assemble_desktop_previews.sh "$mac" "$win" "$out" "$freecad_mac" "$freecad_win"
uv run --frozen python -m tools.verify_release_archives "$out" "${verify_flags[@]}"
