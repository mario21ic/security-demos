#!/usr/bin/env python3

import os
import subprocess

# Por defecto usamos el TPM físico y el resource manager del kernel.
# Para usar otro TPM (por ejemplo el emulador swtpm) basta con exportar
# TPM2TOOLS_TCTI antes de ejecutar el script, ver README.md
env = os.environ.copy()
env.setdefault("TPM2TOOLS_TCTI", "device:/dev/tpmrm0")


def ejecutar(comando):
    try:
        resultado = subprocess.run(
            comando,
            capture_output=True,
            text=True,
            timeout=15,
            env=env,
            check=True
        )
        return resultado.stdout.strip()

    except (subprocess.CalledProcessError,
            subprocess.TimeoutExpired,
            FileNotFoundError) as error:
        print(f"ERROR: {error}")
        if isinstance(error, subprocess.CalledProcessError):
            print(error.stderr.strip())
        return None


print("\n===== TPM 2.0 TEST =====\n")

# TEST 1: Información del hardware
print("[1] Información del TPM")
info = ejecutar(["tpm2_getcap", "properties-fixed"])

if info:
    propiedades = {
        "TPM2_PT_MANUFACTURER",
        "TPM2_PT_VENDOR_STRING_1",
        "TPM2_PT_VENDOR_STRING_2",
        "TPM2_PT_VENDOR_STRING_3",
        "TPM2_PT_VENDOR_STRING_4",
        "TPM2_PT_FIRMWARE_VERSION_1",
        "TPM2_PT_FIRMWARE_VERSION_2",
    }

    mostrar = False

    for linea in info.splitlines():
        if linea.startswith("TPM2_PT_"):
            mostrar = linea.rstrip(":") in propiedades

        if mostrar:
            print(linea)


# TEST 2: Algoritmos soportados
print("\n[2] Algoritmos criptográficos")
algoritmos = ejecutar(["tpm2_getcap", "algorithms"])

if algoritmos:
    for algoritmo in ("rsa", "ecc", "sha256", "aes"):
        soportado = algoritmo in algoritmos.lower()
        print(f"{algoritmo.upper()}: {'OK' if soportado else 'No detectado'}")

# TEST 3: Leer PCR
print("\n[3] Registros PCR (SHA256)")
pcr = ejecutar(["tpm2_pcrread", "sha256:0,7,10"])

if pcr:
    print(pcr)

# TEST 4: Generador de números aleatorios
print("\n[4] Generador aleatorio del TPM")
random1 = ejecutar(["tpm2_getrandom", "16", "--hex"])
random2 = ejecutar(["tpm2_getrandom", "16", "--hex"])

if random1 and random2:
    print(f"Random 1: {random1}")
    print(f"Random 2: {random2}")
    print(f"Valores diferentes: {random1 != random2}")

print("\n===== FIN DEL TEST =====")
