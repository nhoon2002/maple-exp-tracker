#!/bin/bash
# Builds the standalone Mac app: dist/EXP-Tracker-Mac.zip, with "EXP Tracker.app" inside.
# Share the one GitHub builds: a local build may only run on this Mac's macOS version or newer.
# Needs: pip install -r requirements.txt pyinstaller
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
APP="dist/EXP Tracker.app"

mkdir -p build
"$PY" make_icon.py build/AppIcon.icns
"$PY" -m PyInstaller --noconfirm --onedir --windowed --name "EXP Tracker" --icon build/AppIcon.icns \
  --osx-bundle-identifier io.github.nhoon2002.exp-tracker --add-data "templates.json:." tracker.py

VERSION="$("$PY" -c 'from version import VERSION; print(VERSION)')"
plutil -replace CFBundleShortVersionString -string "$VERSION" "$APP/Contents/Info.plist"
plutil -replace CFBundleDevelopmentRegion -string en "$APP/Contents/Info.plist"
plutil -replace CFBundleLocalizations -json '["en","ko"]' "$APP/Contents/Info.plist"
plutil -replace CFBundleVersion -string "$VERSION" "$APP/Contents/Info.plist"
codesign --force --deep --sign - "$APP"  # editing Info.plist broke the signature
codesign --verify --deep --strict "$APP"

"$APP/Contents/MacOS/EXP Tracker" --check fixtures/hud_60480_18.65.png
rm -f dist/EXP-Tracker-Mac.zip
ditto -c -k --keepParent "$APP" dist/EXP-Tracker-Mac.zip
echo "Built dist/EXP-Tracker-Mac.zip"
