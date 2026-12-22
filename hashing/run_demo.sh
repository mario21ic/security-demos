#!/usr/bin/env bash
# Ejecuta las tres partes de la demo, una tras otra.
set -euo pipefail
cd "$(dirname "$0")"

python3 01_hashes.py
python3 02_passwords.py
python3 03_hmac.py
