#!/usr/bin/env python3
"""Resume reportes JSON de Trivy: conteo por severidad, o lo que bloquea la puerta."""
import json
import sys
from collections import Counter

SEVERIDADES = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]


def contar(ruta):
    with open(ruta, encoding="utf-8") as f:
        reporte = json.load(f)
    vulns, con_fix, secretos = Counter(), 0, 0
    for resultado in reporte.get("Results") or []:
        for v in resultado.get("Vulnerabilities") or []:
            vulns[v.get("Severity", "UNKNOWN")] += 1
            if v.get("FixedVersion"):
                con_fix += 1
        secretos += len(resultado.get("Secrets") or [])
    return reporte.get("ArtifactName", ruta), vulns, con_fix, secretos


def bloqueos(ruta, maximo=5):
    """Lista en pocas líneas qué hallazgos hicieron fallar la puerta."""
    with open(ruta, encoding="utf-8") as f:
        reporte = json.load(f)
    lineas = []
    for resultado in reporte.get("Results") or []:
        for v in resultado.get("Vulnerabilities") or []:
            lineas.append(
                f"{v['Severity']:<8} {v['VulnerabilityID']:<16} {v['PkgName']} "
                f"{v['InstalledVersion']} -> {v.get('FixedVersion', '?')}"
            )
        for s in resultado.get("Secrets") or []:
            lineas.append(f"{s['Severity']:<8} secreto: {s['Title']} en {resultado['Target']}")
    orden = {s: i for i, s in enumerate(SEVERIDADES)}
    lineas.sort(key=lambda linea: orden.get(linea.split()[0], 99))
    for linea in lineas[:maximo]:
        print(f"      {linea}")
    if len(lineas) > maximo:
        print(f"      ... y {len(lineas) - maximo} más")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--bloqueos":
        return bloqueos(sys.argv[2])
    if len(sys.argv) < 2:
        sys.exit("uso: resumen.py reporte1.json [reporte2.json ...] | --bloqueos reporte.json")
    filas = [contar(ruta) for ruta in sys.argv[1:]]
    ancho = max(len(nombre) for nombre, *_ in filas)
    cabecera = ["TOTAL", *SEVERIDADES, "CON FIX", "SECRETOS"]
    print(f"{'IMAGEN':<{ancho}}  " + "  ".join(f"{c:>8}" for c in cabecera))
    for nombre, vulns, con_fix, secretos in filas:
        valores = [sum(vulns.values()), *(vulns[s] for s in SEVERIDADES), con_fix, secretos]
        print(f"{nombre:<{ancho}}  " + "  ".join(f"{v:>8}" for v in valores))


if __name__ == "__main__":
    main()
