#!/bin/bash
set -euo pipefail
version=$(plutil -extract CFBundleShortVersionString raw -o - "$1/Contents/Info.plist")
bundle="$1/Contents/PlugIns/LocalBenchWidget.appex/Contents"
mkdir -p "$bundle/MacOS"
xcrun swiftc -parse-as-library -application-extension -O -target arm64-apple-macos15.0 \
  -framework WidgetKit -framework SwiftUI Tools/LocalBenchWidget.swift -o "$bundle/MacOS/LocalBenchWidget"
cat >"$bundle/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
    <key>CFBundleIdentifier</key><string>com.flamingoff.LocalBench.memory</string>
    <key>CFBundleName</key><string>LocalBenchWidget</string>
    <key>CFBundleDisplayName</key><string>LocalBench</string>
    <key>CFBundleExecutable</key><string>LocalBenchWidget</string>
    <key>CFBundlePackageType</key><string>XPC!</string>
    <key>CFBundleVersion</key><string>$version</string>
    <key>CFBundleShortVersionString</key><string>$version</string>
    <key>LSMinimumSystemVersion</key><string>15.0</string>
    <key>NSExtension</key><dict>
        <key>NSExtensionPointIdentifier</key><string>com.apple.widgetkit-extension</string>
    </dict>
</dict></plist>
PLIST
plutil -lint "$bundle/Info.plist"
