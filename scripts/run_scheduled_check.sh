#!/bin/bash

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3}"
CONFIG_JSON="${CONFIG_JSON:-$REPO_ROOT/examples/announcement-automation-config.sample.json}"
OUTPUT_DIR="${OUTPUT_DIR:-$REPO_ROOT/out}"
PREPARED_JSON="${PREPARED_JSON:-$OUTPUT_DIR/latest-announcement.json}"
STATE_FILE="${STATE_FILE:-$OUTPUT_DIR/last-announcement.sha256}"
LOG_FILE="${LOG_FILE:-$OUTPUT_DIR/scheduler.log}"

mkdir -p "$OUTPUT_DIR"

exec >>"$LOG_FILE" 2>&1

echo "[$(/bin/date '+%Y-%m-%d %H:%M:%S')] scheduled check started"

if [ ! -f "$CONFIG_JSON" ]; then
  echo "Automation config not found: $CONFIG_JSON"
  exit 1
fi

"$PYTHON_BIN" "$REPO_ROOT/scripts/generate_email_draft.py" prepare-latest "$CONFIG_JSON" -o "$PREPARED_JSON"

CURRENT_HASH="$(/usr/bin/shasum -a 256 "$PREPARED_JSON" | /usr/bin/awk '{print $1}')"
PREVIOUS_HASH=""

if [ -f "$STATE_FILE" ]; then
  PREVIOUS_HASH="$(/bin/cat "$STATE_FILE")"
fi

if [ "$CURRENT_HASH" = "$PREVIOUS_HASH" ]; then
  echo "No new announcement input detected"
  exit 0
fi

"$PYTHON_BIN" "$REPO_ROOT/scripts/generate_email_draft.py" render "$PREPARED_JSON" -o "$OUTPUT_DIR/draft.txt"
"$PYTHON_BIN" "$REPO_ROOT/scripts/generate_email_draft.py" render-eml "$PREPARED_JSON" -o "$OUTPUT_DIR/draft.eml"
"$PYTHON_BIN" "$REPO_ROOT/scripts/generate_email_draft.py" render-ics "$PREPARED_JSON" -o "$OUTPUT_DIR/apple-security-deadline.ics"

/usr/bin/printf '%s' "$CURRENT_HASH" > "$STATE_FILE"

/usr/bin/osascript <<EOF
display notification "New Apple security release draft is ready in $OUTPUT_DIR." with title "Apple Security Updates Ready" sound name "Glass"
EOF

/usr/bin/open "$OUTPUT_DIR/draft.eml"

echo "Draft artifacts generated in $OUTPUT_DIR"
