#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p .build/Xuming.iconset dist
stage="$(mktemp -d "$PWD/.build/package.XXXXXX")"
app="$stage/续命.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/relay"
swift mac/Icon.swift .build/Xuming.iconset
iconutil -c icns .build/Xuming.iconset -o "$app/Contents/Resources/Xuming.icns"
cp mac/Info.plist "$app/Contents/"
cp relayctl reader.py "$app/Contents/Resources/"
cp relay/*.py "$app/Contents/Resources/relay/"
xcrun swiftc -swift-version 5 -parse-as-library -target arm64-apple-macos14.0 \
  mac/{App,Model,Dialog,Pages}.swift -o "$app/Contents/MacOS/Xuming"
codesign --force --sign - --timestamp=none "$app"
RELAY_HOME="$stage/empty" "$app/Contents/Resources/relayctl" list > /dev/null
codesign --verify --strict "$app"
ditto -c -k --sequesterRsrc --keepParent "$app" "$stage/Xuming-macOS-arm64.zip"
if [[ -e dist/续命.app ]]; then mv dist/续命.app "$stage/previous.app"; fi
mv "$app" dist/
mv "$stage/Xuming-macOS-arm64.zip" dist/Xuming-macOS-arm64.zip
echo "完成 $PWD/dist/续命.app"
