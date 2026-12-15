#!/usr/bin/env bash
# Restart the QA app server on the chat's preview port.
# Only processes whose first argument is the .venv python binary are stopped,
# so this script never matches its own shell command line.
set -u
cd "$(dirname "$0")/.."

PORT="${1:-3000}"
OFFLINE="${2:-false}"

for pid in $(ls /proc | grep -E '^[0-9]+$'); do
  [ -r "/proc/$pid/cmdline" ] || continue
  first=$(tr '\0' '\n' < "/proc/$pid/cmdline" 2>/dev/null | head -1)
  case "$first" in
    */.venv/bin/python|.venv/bin/python) ;;
    *) continue ;;
  esac
  env_port=$(tr '\0' '\n' < "/proc/$pid/environ" 2>/dev/null | grep -m1 '^AB_PORT=')
  if [ "$env_port" = "AB_PORT=$PORT" ]; then
    kill "$pid" 2>/dev/null
  fi
done

sleep 3
setsid env AB_HOST=0.0.0.0 AB_PORT="$PORT" AB_OFFLINE_MODE="$OFFLINE" \
  .venv/bin/python run.py > "/tmp/app${PORT}.log" 2>&1 < /dev/null &
for _ in $(seq 1 40); do
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/" 2>/dev/null)
  if [ "$code" = "200" ]; then echo "ready:$PORT"; exit 0; fi
  sleep 1
done
echo "not-ready:$PORT"; tail -5 "/tmp/app${PORT}.log"; exit 1
