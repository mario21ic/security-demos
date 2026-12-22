#!/usr/bin/env bash
# Captura unos segundos de tráfico en una interfaz y cuenta en cuántos paquetes
# aparece un texto. Uso: capturar.sh <ip-de-la-interfaz> <segundos> <texto>
set -uo pipefail
ip_addr="$1"; segundos="$2"; texto="$3"
iface=$(ip -o -4 addr show | awk -v ip="$ip_addr" '$4 ~ "^"ip"/" {print $2; exit}')
salida="/tmp/captura-$iface.txt"
timeout "$segundos" tcpdump -i "$iface" -n -A -l \
  'udp port 51820 or tcp port 8080' > "$salida" 2>/dev/null
paquetes=$(grep -c ' IP ' "$salida")
coincidencias=$(grep -c -- "$texto" "$salida")
echo "$iface: $paquetes paquetes capturados, \"$texto\" aparece $coincidencias veces"
grep ' IP ' "$salida" | head -n 3 | sed 's/^/    /'
