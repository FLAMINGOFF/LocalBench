#!/bin/sh
# Development builds use an external CLI. build-dmg.sh supplies a private stage
# and embeds its CLI before signing the complete app.
set -eu
cd "$(dirname "$0")"
swift build -c release
bin=$(swift build -c release --show-bin-path)
app=${1:-"$PWD/.build/LocalBench.app"}
version=$(sed -n 's/^version = "\(.*\)"/\1/p' ../pyproject.toml)
test -n "$version"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
# 'LocalBench' and 'localbench' are the same filename on default macOS volumes.
# Replace only the old development binary when upgrading a local build.
if [ -f "$app/Contents/MacOS/LocalBench" ] && [ -z "${1:-}" ]; then
    mv "$app/Contents/MacOS/LocalBench" "$app/Contents/MacOS/LocalBenchApp"
fi
cp "$bin/LocalBench" "$app/Contents/MacOS/LocalBenchApp"
cp Resources/LocalBench.icns "$app/Contents/Resources/"
cat > "$app/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0">
<dict>
    <key>CFBundleIdentifier</key><string>com.flamingoff.LocalBench</string>
    <key>CFBundleName</key><string>LocalBench</string>
    <key>CFBundleExecutable</key><string>LocalBenchApp</string>
    <key>CFBundleIconFile</key><string>LocalBench.icns</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>$version</string>
    <key>CFBundleVersion</key><string>$version</string>
    <key>LSMinimumSystemVersion</key><string>${2:-13.0}</string>
    <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST
plutil -lint "$app/Contents/Info.plist"
if [ -z "${1:-}" ]; then
    codesign --force --sign - "$app"
    printf 'Built %s\n' "$app"
fi
