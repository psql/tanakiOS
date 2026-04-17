#!/usr/bin/env bash
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$DIR/.watcher.pid"

if [[ -f "$PID_FILE" ]]; then
  PID=$(cat "$PID_FILE")
  if kill -0 "$PID" 2>/dev/null; then
    echo "Watcher is running (PID $PID)."
  else
    echo "Watcher is NOT running (stale PID file)."
    rm -f "$PID_FILE"
  fi
else
  echo "Watcher is NOT running."
fi

echo ""
echo "--- Last 20 log lines ---"
tail -n 20 "$DIR/log.txt" 2>/dev/null || echo "(no log yet)"
