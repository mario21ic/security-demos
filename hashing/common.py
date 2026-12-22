"""Utilidades de salida compartidas por los scripts de la demo."""


def titulo(texto: str) -> None:
    print()
    print("=" * 78)
    print(texto)
    print("=" * 78)


def tabla(cabeceras: list[str], filas: list[list[str]]) -> None:
    anchos = [
        max(len(str(c)), *(len(str(f[i])) for f in filas)) for i, c in enumerate(cabeceras)
    ]
    linea = "  ".join(str(c).ljust(a) for c, a in zip(cabeceras, anchos))
    print(linea)
    print("  ".join("-" * a for a in anchos))
    for fila in filas:
        print("  ".join(str(c).ljust(a) for c, a in zip(fila, anchos)))


def duracion(segundos: float) -> str:
    """Convierte segundos en un texto legible (ms, s, horas, años...)."""
    if segundos < 1e-3:
        return f"{segundos * 1e6:.0f} µs"
    if segundos < 1:
        return f"{segundos * 1e3:.1f} ms"
    if segundos < 120:
        return f"{segundos:.1f} s"
    if segundos < 2 * 3600:
        return f"{segundos / 60:.0f} min"
    if segundos < 2 * 86400:
        return f"{segundos / 3600:.1f} horas"
    if segundos < 2 * 365 * 86400:
        return f"{segundos / 86400:.0f} días"
    return f"{segundos / (365 * 86400):,.0f} años"
