#!/bin/sh
# Builds "Task Relay.app" into ~/Applications. Needs Xcode's swiftc; no Xcode project.
set -eu

SRC="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/Applications/Task Relay.app"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

mkdir -p "$WORK/Task Relay.app/Contents/MacOS"
xcrun swiftc -O -swift-version 5 -parse-as-library -target arm64-apple-macos14.0 \
    -o "$WORK/Task Relay.app/Contents/MacOS/TaskRelay" "$SRC"/*.swift
cp "$SRC/Info.plist" "$WORK/Task Relay.app/Contents/Info.plist"
codesign -s - --force --deep "$WORK/Task Relay.app"

mkdir -p "$HOME/Applications"
rm -rf "$APP"
mv "$WORK/Task Relay.app" "$APP"
echo "Built $APP"
