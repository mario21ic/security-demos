"""Lo común a los servicios: usar el SVID que deja spiffe-helper para mTLS.

spiffe-helper mantiene tres archivos en /run/svid:

    svid.pem         el certificado X.509-SVID de este workload
    svid_key.pem     su llave privada
    svid_bundle.pem  las CA del dominio de confianza (para validar al otro)

Cuando el agente SPIRE entrega un SVID nuevo, spiffe-helper los reemplaza.
Aquí solo se mira si cambiaron antes de cada conexión; si cambiaron, se arma
un contexto TLS nuevo. El proceso nunca se reinicia.
"""
import ssl
import threading
from pathlib import Path

DOMINIO = "spiffe://demo.internal"
DIR_SVID = Path("/run/svid")
ARCHIVOS = ("svid.pem", "svid_key.pem", "svid_bundle.pem")


def spiffe_id(cert: dict | None) -> str | None:
    """El SPIFFE ID de un certificado: la URI de su subjectAltName."""
    for tipo, valor in (cert or {}).get("subjectAltName", ()):
        if tipo == "URI" and valor.startswith("spiffe://"):
            return valor
    return None


def resumen(cert: dict | None) -> dict:
    """Lo que la demo muestra de un SVID."""
    cert = cert or {}
    expira = cert.get("notAfter")
    return {
        "spiffe_id": spiffe_id(cert),
        "serial": cert.get("serialNumber"),
        "expira": ssl.cert_time_to_seconds(expira) if expira else None,
    }


class FuenteSVID:
    """Entrega contextos TLS que siempre usan el SVID vigente."""

    def __init__(self, nombre: str, directorio: Path = DIR_SVID) -> None:
        self.nombre = nombre
        self.directorio = directorio
        self.cargas = 0
        self._huella = None
        self._servidor = None
        self._cliente = None
        self._candado = threading.Lock()

    def _leer_huella(self) -> tuple:
        return tuple((self.directorio / a).stat().st_mtime_ns for a in ARCHIVOS)

    def _contexto(self, proposito: ssl.Purpose) -> ssl.SSLContext:
        servidor = proposito is ssl.Purpose.CLIENT_AUTH
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if servidor else ssl.PROTOCOL_TLS_CLIENT)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        # Mi identidad: el SVID y su llave.
        ctx.load_cert_chain(self.directorio / "svid.pem", self.directorio / "svid_key.pem")
        # En quién confío: solo en la CA de SPIRE, no en las del sistema.
        ctx.load_verify_locations(cafile=self.directorio / "svid_bundle.pem")
        # mTLS: los dos lados presentan certificado.
        ctx.verify_mode = ssl.CERT_REQUIRED
        # Un SVID no trae nombre DNS. Al otro lado se le reconoce por su
        # SPIFFE ID, que cada servicio compara después del handshake.
        ctx.check_hostname = False
        return ctx

    def _actualizar(self) -> None:
        with self._candado:
            try:
                huella = self._leer_huella()
                if huella == self._huella:
                    return
                servidor = self._contexto(ssl.Purpose.CLIENT_AUTH)
                cliente = self._contexto(ssl.Purpose.SERVER_AUTH)
            except (OSError, ssl.SSLError) as error:
                # spiffe-helper está a mitad de reemplazar los archivos
                # (certificado nuevo con llave vieja, por ejemplo). Se sigue
                # con el SVID anterior y se reintenta en la próxima conexión.
                if self._servidor is None:
                    raise
                print(f"[{self.nombre}] SVID a medio escribir, reintento luego: {error}")
                return
            self._huella, self._servidor, self._cliente = huella, servidor, cliente
            self.cargas += 1
            if self.cargas == 1:
                print(f"[{self.nombre}] SVID cargado")
            else:
                print(f"[{self.nombre}] SVID rotado (carga nº {self.cargas}), sin reiniciar el proceso")

    def servidor(self) -> ssl.SSLContext:
        self._actualizar()
        return self._servidor

    def cliente(self) -> ssl.SSLContext:
        self._actualizar()
        return self._cliente
