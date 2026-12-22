#!/bin/sh
# Arranca spiffe-helper en segundo plano, espera el primer SVID y lanza el
# servicio. Si el agente no reconoce a este contenedor, no hay SVID que valga.
set -eu

ESPERA="${SVID_ESPERA:-30}"

spiffe-helper -config /app/helper.conf &

i=0
while [ ! -s /run/svid/svid.pem ] || [ ! -s /run/svid/svid_key.pem ] || [ ! -s /run/svid/svid_bundle.pem ]; do
    i=$((i + 1))
    if [ "$i" -gt "$ESPERA" ]; then
        echo "SIN IDENTIDAD: tras ${ESPERA}s el agente SPIRE no entregó ningún SVID a este contenedor."
        exit 1
    fi
    sleep 1
done

exec python3 -u "$@"
