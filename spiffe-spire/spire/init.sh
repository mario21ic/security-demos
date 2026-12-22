#!/bin/sh
# Contenedor de un solo uso: prepara el arranque del agente y registra los
# workloads en el SPIRE Server. Es lo único que hace una persona (o un
# pipeline); a partir de aquí los certificados se emiten y rotan solos.
set -eu

BOOTSTRAP=/run/spire/bootstrap
DOMINIO=spiffe://demo.internal
NODO="$DOMINIO/nodo-demo"
TTL="${SVID_TTL:-60}"

if [ -s "$BOOTSTRAP/join_token" ]; then
    echo "SPIRE ya estaba inicializado; no hay nada que hacer."
    exit 0
fi

# 1. El bundle (certificado de la CA) con el que el agente valida al servidor.
spire-server bundle show > "$BOOTSTRAP/bundle.crt"

# 2. Las entradas de registro: "el contenedor con ESTA etiqueta es ESTE
#    SPIFFE ID". No hay ninguna para el servicio "intruso".
for workload in orders inventory billing; do
    spire-server entry create \
        -parentID "$NODO" \
        -spiffeID "$DOMINIO/$workload" \
        -selector "docker:label:com.docker.compose.service:$workload" \
        -x509SVIDTTL "$TTL"
done

# 3. Un token de un solo uso para que el agente se presente como "nodo-demo".
#    Va al final: el agente arranca cuando este archivo existe.
spire-server token generate -spiffeID "$NODO" -ttl 600 \
    | sed 's/^Token: //' > "$BOOTSTRAP/join_token.tmp"
mv "$BOOTSTRAP/join_token.tmp" "$BOOTSTRAP/join_token"

echo "Listo: 3 workloads registrados con SVID de ${TTL}s."
