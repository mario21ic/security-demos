#!/usr/bin/env bash
# Levanta wg0 y deja el contenedor vivo. Al pararlo, baja la interfaz.
set -euo pipefail
trap 'wg-quick down wg0 || true; exit 0' TERM INT
wg-quick up wg0
sleep infinity &
wait $!
