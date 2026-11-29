#!/usr/bin/env bash
# Broker Eclipse Mosquitto, cổng 1883, cho WLAN lab 192.168.1.0/24.
set -euo pipefail
DIR=$(cd "$(dirname "$0")" && pwd)
CONF="$DIR/mosquitto.conf"
NAME=smartbin-mosquitto

if ip -4 addr show wlo1 2>/dev/null | grep -q "inet 192.168.1."; then
  echo "wlo1 nam trong 192.168.1.0/24"
else
  echo "Canh bao: wlo1 khong thay dia chi 192.168.1.0/24. Broker van lang nghe 1883." >&2
fi

if command -v mosquitto >/dev/null 2>&1; then
  exec mosquitto -c "$CONF"
fi

if command -v docker >/dev/null 2>&1; then
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  exec docker run --name "$NAME" --rm \
    -p 0.0.0.0:1883:1883 \
    -v "$CONF:/mosquitto/config/mosquitto.conf:ro" \
    eclipse-mosquitto:2
fi

echo "Khong co lenh mosquitto hay docker." >&2
exit 1
