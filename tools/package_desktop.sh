#!/usr/bin/env bash
set -euo pipefail
mode="$1"
stage="$2"
mkdir -p "$stage"
stage="$(cd "$stage" && pwd)"
req="$stage/requirements-runtime.txt"
uv export --frozen --no-dev --no-hashes --no-emit-project --extra mcp > "$req"
if [ "$mode" = macos ]; then
    app="$stage/FormaMill.app"
    base="$app/Contents/Resources"
    mkdir -p "$app/Contents/MacOS" "$base"
    cp desktop/packaging/macos-launch "$app/Contents/MacOS/FormaMill"
    cp desktop/packaging/macos-worker "$base/worker"
    cp desktop/packaging/macos-mcp "$base/mcp"
    cp desktop/packaging/macos-engine "$base/engine"
    chmod +x "$app/Contents/MacOS/FormaMill" "$base/worker" "$base/mcp"
    cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>FormaMill</string>
<key>CFBundleIdentifier</key><string>local.formamill.desktop</string>
<key>CFBundleName</key><string>FormaMill</string>
<key>CFBundleDisplayName</key><string>FormaMill</string>
<key>CFBundleIconFile</key><string>FormaMill.icns</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.1.0</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
</dict></plist>
PLIST
    platform=aarch64-apple-darwin
elif [ "$mode" = windows ]; then
    # The official FreeCAD 1.1.4 portable archive, unpacked unmodified into engine\ (tools/stage_windows_engine.py).
    # tools/package_portable.py then reduces it (tools/slim_windows.py).
    [ -n "${FORMAMILL_ENGINE_7Z:-}" ] || { printf '%s\n' "Set FORMAMILL_ENGINE_7Z to FreeCAD_1.1.4-Windows-x86_64-py311.7z." >&2; exit 2; }
    base="$stage"
    cp desktop/packaging/Launch-FormaMill.cmd desktop/packaging/Launch-Low-Space.cmd desktop/packaging/Run-Windows-Verification.cmd "$base/"
    cp desktop/packaging/Try-FormaMill.cmd "$base/"
    platform=x86_64-pc-windows-msvc
else
    printf '%s\n' "Expected macos or windows." >&2
    exit 2
fi
root="$base/root"
mkdir -p "$root/formamill" "$root/desktop/FormaMill" "$root/desktop/connectors" "$root/desktop/packaging" "$root/tools" "$root/docs"
# tar copies without rsync, which Git for Windows lacks, so the Windows package can also be staged on Windows.
tar -c --exclude __pycache__ --exclude "*.pyc" -C formamill . | tar -x -C "$root/formamill"
tar -c --exclude __pycache__ -C desktop/connectors . | tar -x -C "$root/desktop/connectors"
cp desktop/FormaMill/InitGui.py "$root/desktop/FormaMill/"
mkdir -p "$root/desktop/FormaMill/assets"
cp -R desktop/FormaMill/assets/formamill.png desktop/FormaMill/assets/splash.png desktop/FormaMill/assets/splash@2x.png \
    desktop/FormaMill/assets/icons "$root/desktop/FormaMill/assets/"
uv run --frozen python tools/desktop_brand_assets.py "$mode" "$root/desktop/FormaMill/assets" "$base"
cp desktop/packaging/start.FCMacro "$root/desktop/packaging/"
if [ "$mode" = windows ]; then
    cp desktop/packaging/make-shortcuts.ps1 "$root/desktop/packaging/"
fi
cp tools/offline_workflow.FCMacro tools/start_agent_mcp.py tools/agent_gui.FCMacro tools/render_examples.py "$root/tools/"
cp LICENSE THIRD_PARTY_NOTICES.md "$root/"
cp docs/operator-manual.md docs/rendering.md docs/agent-*.md "$root/docs/"
mkdir -p "$root/docs/licenses"
cp docs/licenses/OIDN-*.txt "$root/docs/licenses/"
mkdir -p "$root/docs/adr"
cp docs/adr/ADR-002-design-assistant.md "$root/docs/adr/"
if [ "$mode" = windows ]; then
    uv run --frozen python -m tools.stage_render_runtime "$req" "$base"
else
    uv pip install --target "$base/site" --python-version 3.11 --python-platform "$platform" -r "$req"
fi
# The worker uses FreeCAD's embedded Python. Drop build-host launchers with absolute shebangs.
rm -f "$base/site/.lock"
if [ -d "$base/site/bin" ]; then
    find "$base/site/bin" -maxdepth 1 -type f -delete
    rmdir "$base/site/bin"
fi
cp docs/operator-manual.md "$stage/START-HERE.txt"
rm -rf "$stage/FormaMill User Manual"
cp -R docs/manual "$stage/FormaMill User Manual"
contact="${FORMAMILL_SOURCE_CONTACT:-https://github.com/iamsikun/formamill-desktop/issues}"
uv run --frozen python -m tools.release_metadata "$mode" "$stage" --contact "$contact" "${@:3}"
if [ "$mode" = windows ]; then
    uv run --frozen python -m tools.stage_windows_engine "$FORMAMILL_ENGINE_7Z" "$stage"
fi
# Drop Finder and AppleDouble metadata and extended attributes (quarantine, provenance) before signing.
find "$stage" \( -name .DS_Store -o -name '._*' \) -delete
if [ "$mode" = macos ]; then
    /usr/bin/xattr -cr "$stage"
    # Nothing may be written into the signed app, so without bytecode every worker compiles its libraries again.
    # Hash-based files stay valid whatever happens to file times.
    uv run --no-project --python 3.11 python -I -m compileall -q -f -j 4 --invalidation-mode unchecked-hash -s "$base/site" "$base/site"
    uv run --no-project --python 3.11 python -I -m compileall -q -f -j 4 --invalidation-mode checked-hash -s "$root" "$root/formamill"
    # Bundle the unmodified, Developer-ID-signed FreeCAD engine. It is copied after the attribute clean-up:
    # FreeCAD signs Contents/packages.txt through extended attributes, which must survive.
    if [ -n "${FORMAMILL_ENGINE_APP:-}" ]; then
        engine_name="$(/usr/libexec/PlistBuddy -c 'Print CFBundleName' "$FORMAMILL_ENGINE_APP/Contents/Info.plist")"
        [ "$engine_name" = FreeCAD_1.1.4 ] || { printf '%s\n' "Expected FreeCAD 1.1.4, got $engine_name" >&2; exit 4; }
        mkdir -p "$app/Contents/Helpers"
        /usr/bin/ditto "$FORMAMILL_ENGINE_APP" "$app/Contents/Helpers/FreeCAD.app"
        /usr/bin/xattr -dr com.apple.quarantine "$app/Contents/Helpers/FreeCAD.app" 2>/dev/null || true
        /usr/bin/xattr -dr com.apple.provenance "$app/Contents/Helpers/FreeCAD.app" 2>/dev/null || true
        # The engine runs Python with ignore_environment, so PYTHONDONTWRITEBYTECODE has no effect and the first
        # launch would write __pycache__ folders into the signed bundle, breaking its seal. Read-only folders make
        # Python skip those writes; the code signature does not cover permission bits.
        chmod -R a-w "$app/Contents/Helpers/FreeCAD.app"
    fi
    /usr/bin/codesign --force --sign - "$app"
    /usr/bin/codesign --verify --deep --strict "$app"
fi
