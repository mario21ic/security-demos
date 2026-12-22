# TPM 2.0

Prueba rápida de un TPM 2.0 con `tpm2-tools`. El script `main.py` hace cuatro
comprobaciones:

1. Información del chip: fabricante, vendor string y versión de firmware.
2. Algoritmos soportados: RSA, ECC, SHA256 y AES.
3. Lectura de los registros PCR 0, 7 y 10 del banco SHA256.
4. Generador de números aleatorios: pide dos valores de 16 bytes y verifica
   que sean distintos.

Funciona con un TPM físico o con uno emulado por software
([swtpm](https://github.com/stefanberger/swtpm)), así que no hace falta
hardware para probarlo.

| Archivo       | Para qué sirve                                              |
|---------------|-------------------------------------------------------------|
| `main.py`     | Las cuatro pruebas. Solo usa la librería estándar de Python |
| `emulador.sh` | Levanta swtpm, ejecuta `main.py` contra él y lo apaga       |

## Instalación

```
sudo apt install -y tpm2-tools swtpm
```

`swtpm` solo hace falta para la opción con emulador.

## Opción 1: TPM emulado (sin hardware)

```
./emulador.sh
```

El script arranca un TPM 2.0 nuevo en el puerto TCP 2321 (y 2322 para el
canal de control), ejecuta `main.py` y apaga el emulador al terminar. Si el
puerto está ocupado se puede pasar otro: `./emulador.sh 2421`.

Salida esperada (resumida):

```
TPM emulado en swtpm:host=127.0.0.1,port=2321 (estado en /tmp/swtpm-demo.Dbfd34)

===== TPM 2.0 TEST =====

[1] Información del TPM
TPM2_PT_MANUFACTURER:
  raw: 0x49424D00
  value: "IBM"
TPM2_PT_VENDOR_STRING_1:
  raw: 0x53572020
  value: "SW"
TPM2_PT_VENDOR_STRING_2:
  raw: 0x2054504D
  value: "TPM"
...

[2] Algoritmos criptográficos
RSA: OK
ECC: OK
SHA256: OK
AES: OK

[3] Registros PCR (SHA256)
sha256:
    0 : 0x0000000000000000000000000000000000000000000000000000000000000000
    7 : 0x0000000000000000000000000000000000000000000000000000000000000000
    10: 0x0000000000000000000000000000000000000000000000000000000000000000

[4] Generador aleatorio del TPM
Random 1: d3805454014af6c3659d375d86d1a100
Random 2: 09e10696f012a5ec68424eb8efdc0c57
Valores diferentes: True

===== FIN DEL TEST =====
```

Los PCR salen en cero porque el emulador arranca limpio: no hay firmware ni
kernel que hayan medido nada durante el arranque. En un equipo real el PCR 0
(firmware), el 7 (Secure Boot) y el 10 (IMA) suelen tener valores.

### Emulador a mano

Para dejar el emulador corriendo y probar otros comandos `tpm2_*`:

```
mkdir -p /tmp/mytpm
swtpm socket --tpm2 \
    --tpmstate dir=/tmp/mytpm \
    --server type=tcp,port=2321 \
    --ctrl type=tcp,port=2322 \
    --flags not-need-init,startup-clear
```

Y en otra terminal:

```
export TPM2TOOLS_TCTI="swtpm:host=127.0.0.1,port=2321"
python3 main.py
tpm2_pcrextend 10:sha256=$(echo -n hola | sha256sum | cut -d' ' -f1)
tpm2_pcrread sha256:10
```

## Opción 2: TPM físico

```
ls -l /dev/tpmrm0
sudo python3 main.py
```

Sin `sudo` también funciona si el usuario pertenece al grupo `tss`
(`sudo usermod -aG tss $USER` y volver a iniciar sesión).

## Cómo elige el script el TPM

`main.py` lee la variable `TPM2TOOLS_TCTI`, la misma que usan las
herramientas `tpm2_*`. Si no está definida usa `device:/dev/tpmrm0`, es decir
el TPM físico a través del resource manager del kernel.

| Valor de `TPM2TOOLS_TCTI`         | TPM que se usa                    |
|-----------------------------------|-----------------------------------|
| (sin definir)                     | Físico, `/dev/tpmrm0`             |
| `swtpm:host=127.0.0.1,port=2321`  | Emulador swtpm por TCP            |
| `mssim:host=127.0.0.1,port=2321`  | Simulador de referencia de IBM/MS |

## Probado con

Ubuntu 24.04, swtpm 0.7.3, tpm2-tools 5.6 y Python 3.13, usando el emulador.
Con TPM físico no se ha probado en esta revisión.
