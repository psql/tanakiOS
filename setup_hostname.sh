#!/usr/bin/env bash
# Adds 'tanaki.dev' to /etc/hosts so http://tanaki.dev:4040 works locally.
set -euo pipefail

ENTRY="127.0.0.1  tanaki.dev"

if grep -q "tanaki.dev" /etc/hosts 2>/dev/null; then
  echo "tanaki.dev is already in /etc/hosts — nothing to do."
else
  echo "$ENTRY" | sudo tee -a /etc/hosts > /dev/null
  echo "Added '$ENTRY' to /etc/hosts."
  echo "Open http://tanaki.dev:4040 in your browser."
fi
