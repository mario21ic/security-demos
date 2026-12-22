# Dos imágenes desde un mismo Dockerfile (ver docker-compose.yml):
#   - "spire":    spire-server y spire-agent sobre Alpine.
#   - "workload": Python + spiffe-helper + los servicios de la demo.
#
# Los binarios son los oficiales de GitHub Releases, verificados por SHA-256.
# Al subir de versión hay que actualizar también los cuatro checksums.
ARG SPIRE_VERSION=1.17.0
ARG HELPER_VERSION=0.12.4

FROM alpine:3.25 AS descarga-amd64
ARG SPIRE_VERSION
ARG HELPER_VERSION
ADD --checksum=sha256:2ffa4098362be3206c59c6c9a3bea0a04ad16f72f69075e864c1559a3aafa318 \
    https://github.com/spiffe/spire/releases/download/v${SPIRE_VERSION}/spire-${SPIRE_VERSION}-linux-amd64-musl.tar.gz \
    /tmp/spire.tar.gz
ADD --checksum=sha256:51cf32dc28e604fbf88fe6d3b5719009d867d33f94a1bca68d3d7937afb0b4fe \
    https://github.com/spiffe/spiffe-helper/releases/download/v${HELPER_VERSION}/spiffe-helper_v${HELPER_VERSION}_Linux-x86_64.tar.gz \
    /tmp/helper.tar.gz

FROM alpine:3.25 AS descarga-arm64
ARG SPIRE_VERSION
ARG HELPER_VERSION
ADD --checksum=sha256:4344a8ebebdcb99f87d23ce2c9cae9461fc3b80671a360ae6c4534eef56cc150 \
    https://github.com/spiffe/spire/releases/download/v${SPIRE_VERSION}/spire-${SPIRE_VERSION}-linux-arm64-musl.tar.gz \
    /tmp/spire.tar.gz
ADD --checksum=sha256:498e9cd7a0c20bf05095d37e54dc843cd1563b03c85f346bf2eb99e4b56b308c \
    https://github.com/spiffe/spiffe-helper/releases/download/v${HELPER_VERSION}/spiffe-helper_v${HELPER_VERSION}_Linux-arm64.tar.gz \
    /tmp/helper.tar.gz

# TARGETARCH lo pone BuildKit: amd64 en PC, arm64 en Mac con Apple Silicon.
FROM descarga-${TARGETARCH} AS binarios
RUN mkdir /out \
    && tar -xzf /tmp/spire.tar.gz -C /tmp \
    && cp /tmp/spire-*/bin/spire-server /tmp/spire-*/bin/spire-agent /out/ \
    && tar -xzf /tmp/helper.tar.gz -C /out spiffe-helper

FROM alpine:3.25 AS spire
COPY --from=binarios /out/spire-server /out/spire-agent /usr/local/bin/

FROM python:3.14-alpine AS workload
COPY --from=binarios /out/spiffe-helper /usr/local/bin/
COPY workload/ /app/
WORKDIR /app
# Sin root: el SVID y su llave viven en un tmpfs que solo lee este usuario.
USER 10001
ENTRYPOINT ["/bin/sh", "/app/entrypoint.sh"]
