#!/bin/bash
set -u

SHIELD_IP="${1:-}"
PORT="${2:-5555}"
ADB="${ADB:-/usr/bin/adb}"
KEYCODE_SLEEP=223

if [ -z "$SHIELD_IP" ]; then
  echo "Usage: $0 <shield_ip> [port]" >&2
  exit 2
fi

# Retry because network may not be ready right after power returns.
for attempt in 1 2 3 4 5; do
  if "$ADB" connect "$SHIELD_IP:$PORT" | grep -q -E "connected|already"; then
    "$ADB" -s "$SHIELD_IP:$PORT" shell input keyevent "$KEYCODE_SLEEP" && break
  fi
  sleep 5
done

"$ADB" disconnect "$SHIELD_IP:$PORT" >/dev/null 2>&1 || true
