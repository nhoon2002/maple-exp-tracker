#!/bin/bash
# Builds "EXP Tracker.app" in ~/Applications (launches the overlay without a Terminal window)
# and adds it to the Dock. Re-run after moving this folder.
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/Applications/EXP Tracker.app"

if [ ! -x "$DIR/.venv/bin/python" ]; then
  python3 -m venv "$DIR/.venv" && "$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"
fi

mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cat > "$APP/Contents/MacOS/EXPTracker" <<SH
#!/bin/bash
# Launches the MapleStory EXP tracker overlay. Logs go to tracker.log.
DIR="$DIR"
if pgrep -f "python.*-u .*tracker.py" >/dev/null; then exit 0; fi  # already running
cd "\$DIR" || exit 1
exec "\$DIR/.venv/bin/python" -u "\$DIR/tracker.py" >>"\$DIR/tracker.log" 2>&1
SH
chmod +x "$APP/Contents/MacOS/EXPTracker"

cat > "$APP/Contents/Info.plist" <<'PL'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
 <key>CFBundleName</key><string>EXP Tracker</string>
 <key>CFBundleDisplayName</key><string>EXP Tracker</string>
 <key>CFBundleIdentifier</key><string>local.maple-exp-tracker</string>
 <key>CFBundleExecutable</key><string>EXPTracker</string>
 <key>CFBundleIconFile</key><string>AppIcon</string>
 <key>CFBundlePackageType</key><string>APPL</string>
 <key>CFBundleShortVersionString</key><string>1.0</string>
 <key>LSUIElement</key><true/>
 <key>NSScreenCaptureUsageDescription</key><string>Reads the EXP number from the MapleStory window.</string>
</dict></plist>
PL

"$DIR/.venv/bin/python" "$DIR/make_icon.py" "$APP/Contents/Resources/AppIcon.icns"
touch "$APP"

if ! defaults read com.apple.dock persistent-apps | grep -q "EXP%20Tracker"; then
  URL="file://$(python3 -c 'import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1]))' "$APP")/"
  defaults write com.apple.dock persistent-apps -array-add \
    "<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>$URL</string><key>_CFURLStringType</key><integer>15</integer></dict></dict></dict>"
  killall Dock
fi
echo "Built $APP"
