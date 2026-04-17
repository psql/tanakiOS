#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

stop_proc() {
  local label="$1"
  local pid_file="$2"
  if [[ ! -f "$pid_file" ]]; then
    echo "$label: not running."
    return
  fi
  local pid
  pid=$(cat "$pid_file")
  if kill -0 "$pid" 2>/dev/null; then
    kill "$pid"
    rm -f "$pid_file"
    echo "$label stopped (was PID $pid)."
  else
    rm -f "$pid_file"
    echo "$label: already stopped (stale PID $pid)."
  fi
}

stop_proc "Watcher"    "$DIR/.watcher.pid"
stop_proc "Web server" "$DIR/.web.pid"
