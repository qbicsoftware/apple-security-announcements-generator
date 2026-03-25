#!/bin/bash

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TEMPLATE_PATH="$REPO_ROOT/launchd/com.qbic.apple-security-announcements.plist.template"
TARGET_DIR="$HOME/Library/LaunchAgents"
TARGET_PATH="$TARGET_DIR/com.qbic.apple-security-announcements.plist"

mkdir -p "$REPO_ROOT/out"
mkdir -p "$TARGET_DIR"

if [ ! -f "$TEMPLATE_PATH" ]; then
  echo "Template not found: $TEMPLATE_PATH" >&2
  exit 1
fi

/usr/bin/sed "s|__REPO_ROOT__|$REPO_ROOT|g" "$TEMPLATE_PATH" > "$TARGET_PATH"
/usr/bin/plutil -lint "$TARGET_PATH" >/dev/null

if /bin/launchctl print "gui/$(id -u)/com.qbic.apple-security-announcements" >/dev/null 2>&1; then
  /bin/launchctl bootout "gui/$(id -u)" "$TARGET_PATH" >/dev/null 2>&1 || true
fi

/bin/launchctl bootstrap "gui/$(id -u)" "$TARGET_PATH"
/bin/launchctl enable "gui/$(id -u)/com.qbic.apple-security-announcements"

echo "Installed LaunchAgent at: $TARGET_PATH"
echo "Repo root resolved to: $REPO_ROOT"
echo "Run once now with: launchctl kickstart -k gui/$(id -u)/com.qbic.apple-security-announcements"
