# Una sola imagen para los cuatro contenedores de la demo.
# wireguard-go es la implementación en espacio de usuario: wg-quick la usa
# automáticamente cuando el kernel del host no trae el módulo de WireGuard.
FROM ubuntu:26.04
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      wireguard-tools wireguard-go iproute2 iptables iputils-ping curl tcpdump python3 \
 && rm -rf /var/lib/apt/lists/*
COPY scripts/ /demo/
COPY intranet.py /demo/intranet.py
CMD ["sleep", "infinity"]
