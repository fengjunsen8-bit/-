#!/bin/bash
# ============================================================
# Create NoiseFeedback DMG from .app bundle
# Run AFTER build_macos.sh has completed successfully.
# Requires: create-dmg (brew install create-dmg)
# ============================================================
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_PATH="$SCRIPT_DIR/dist/NoiseFeedback.app"

if [ ! -d "$APP_PATH" ]; then
    echo "Error: $APP_PATH not found. Run build_macos.sh first."
    exit 1
fi

echo "=== Creating DMG ==="

# Option A: Using create-dmg (recommended, better appearance)
if command -v create-dmg &> /dev/null; then
    create-dmg \
        --volname "????" \
        --volicon "" \
        --hide-extension "NoiseFeedback.app" \
        --window-pos 200 200 \
        --window-size 600 450 \
        --icon-size 100 \
        --icon "NoiseFeedback.app" 150 200 \
        --app-drop-link 430 200 \
        "$SCRIPT_DIR/NoiseFeedback.dmg" \
        "$SCRIPT_DIR/dist/"

# Option B: Using hdiutil (built-in, simpler)
else
    echo "create-dmg not found, using hdiutil instead..."
    DMG_TMP="$SCRIPT_DIR/NoiseFeedback_tmp.dmg"
    DMG_FINAL="$SCRIPT_DIR/NoiseFeedback.dmg"

    # Create a temporary directory with a symlink to /Applications
    mkdir -p "$SCRIPT_DIR/_dmg"
    cp -R "$APP_PATH" "$SCRIPT_DIR/_dmg/"
    ln -s /Applications "$SCRIPT_DIR/_dmg/Applications"

    # Create DMG
    hdiutil create -volname "????" -srcfolder "$SCRIPT_DIR/_dmg" \
        -ov -format UDZO -imagekey zlib-level=9 "$DMG_FINAL"

    # Clean up
    rm -rf "$SCRIPT_DIR/_dmg"
fi

echo "=== DMG created: NoiseFeedback.dmg ==="
