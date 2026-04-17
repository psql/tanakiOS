#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WATCHER_PID="$DIR/.watcher.pid"
WEB_PID="$DIR/.web.pid"
LOG_FILE="$DIR/log.txt"
VENV="$DIR/.venv"

# Create virtualenv if needed
if [[ ! -d "$VENV" ]]; then
  echo "Creating virtualenv..."
  python3 -m venv "$VENV"
fi

"$VENV/bin/pip" install -q -r "$DIR/requirements.txt"

# Verify Ollama is reachable
if ! curl -sf http://localhost:11434/api/tags > /dev/null 2>&1; then
  echo "Error: Ollama is not running at localhost:11434. Start it with: ollama serve"
  exit 1
fi

# --- Watcher ---
if [[ -f "$WATCHER_PID" ]] && kill -0 "$(cat "$WATCHER_PID")" 2>/dev/null; then
  echo "Watcher already running (PID $(cat "$WATCHER_PID"))."
else
  rm -f "$WATCHER_PID"
  nohup "$VENV/bin/python3" "$DIR/freewrite_watcher.py" > /dev/null 2>&1 &
  echo $! > "$WATCHER_PID"
  echo "Watcher started (PID $(cat "$WATCHER_PID"))."
fi

# --- Web server ---
if [[ -f "$WEB_PID" ]] && kill -0 "$(cat "$WEB_PID")" 2>/dev/null; then
  echo "Web server already running (PID $(cat "$WEB_PID"))."
else
  rm -f "$WEB_PID"
  nohup "$VENV/bin/python3" "$DIR/web_server.py" > /dev/null 2>&1 &
  echo $! > "$WEB_PID"
  echo "Web server started (PID $(cat "$WEB_PID"))."
fi

echo ""
echo "Dashboard → http://tanaki.dev:4040  (or http://localhost:4040)"
echo "Logs      → $LOG_FILE"
