#!/bin/bash
# ============================================================
# Build NoiseFeedback macOS .app bundle with PyInstaller
# Run this script on a Mac with Python 3.10+ installed.
# ============================================================
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== NoiseFeedback macOS Build ==="

# 1. Create virtual environment
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

source venv/bin/activate

# 2. Install dependencies
echo "Installing dependencies..."
pip install --upgrade pip
pip install -r requirements.txt
pip install pyinstaller

# 3. Run PyInstaller
echo "Building .app bundle..."
pyinstaller --noconfirm NoiseFeedback.spec

# 4. Copy alert.wav into .app bundle Resources
if [ -f "alert.wav" ]; then
    mkdir -p "dist/NoiseFeedback.app/Contents/Resources"
    cp alert.wav "dist/NoiseFeedback.app/Contents/Resources/"
fi

echo "=== Build complete: dist/NoiseFeedback.app ==="
echo "To create DMG, run: ./create_dmg.sh"
