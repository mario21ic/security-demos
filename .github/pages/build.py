#!/usr/bin/env python3
"""Prepara el sitio de GitHub Pages a partir de los .md del repo.

Los README se quedan donde están, junto al código de cada demo. Este script
los copia a una carpeta temporal con la forma que MkDocs espera y genera lo
que falta para que se lean bien como web:

- una portada con una tarjeta por demo (título y primer párrafo de su README);
- la navegación lateral, con una entrada por demo;
- los enlaces entre carpetas (`../mtls/`) convertidos en enlaces entre páginas,
  y los enlaces a archivos de código apuntando a GitHub;
- al final de cada demo, la lista de sus archivos con enlace a GitHub.

Una demo nueva aparece sola en el sitio: basta con que su carpeta tenga un
README.md.

Uso:
    python3 .github/pages/build.py            # genera .github/pages/build/
    mkdocs build --strict -f .github/pages/build/mkdocs.yml
"""

from __future__ import annotations

import argparse
import os
import posixpath
import re
import shutil
import subprocess
from pathlib import Path

import yaml

AQUI = Path(__file__).resolve().parent
REPO = AQUI.parent.parent

IMAGENES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}
ENLACE = re.compile(r"(?<=\]\()([^)\s]+)(?=(?:\s+\"[^\"]*\")?\))")
CERCA = re.compile(r"^\s*(```|~~~)")
RAMA = "main"


def archivos_del_repo() -> list[str]:
    """Archivos versionados, con rutas relativas a la raíz y separador `/`."""
    salida = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO, check=True, capture_output=True, text=True
    ).stdout
    return sorted(
        ruta
        for ruta in salida.split("\0")
        if ruta and not ruta.startswith(".") and (REPO / ruta).is_file()
    )


def es_externo(destino: str) -> bool:
    return bool(re.match(r"^([a-z][a-z0-9+.-]*:|//|#)", destino, re.IGNORECASE))


def reescribir_enlaces(texto: str, origen: str, paginas: set[str], repo_url: str) -> str:
    """Ajusta los enlaces relativos de un .md situado en `origen`."""
    carpeta = posixpath.dirname(origen)

    def cambiar(m: re.Match[str]) -> str:
        destino = m.group(1)
        if es_externo(destino):
            return destino
        ruta, sep, ancla = destino.partition("#")
        if not ruta:
            return destino
        absoluta = posixpath.normpath(posixpath.join(carpeta, ruta))
        if absoluta.startswith(".."):
            return destino
        en_disco = REPO / absoluta
        if en_disco.is_dir():
            readme = posixpath.join(absoluta, "README.md")
            if readme in paginas:
                relativo = posixpath.relpath(readme, carpeta or ".")
                return relativo + sep + ancla
            return f"{repo_url}/tree/{RAMA}/{absoluta}"
        if en_disco.is_file():
            if absoluta in paginas or en_disco.suffix.lower() in IMAGENES:
                return destino
            return f"{repo_url}/blob/{RAMA}/{absoluta}{sep}{ancla}"
        return destino

    lineas, en_codigo = [], False
    for linea in texto.split("\n"):
        if CERCA.match(linea):
            en_codigo = not en_codigo
        elif not en_codigo:
            linea = ENLACE.sub(cambiar, linea)
        lineas.append(linea)
    return "\n".join(lineas)


def titulo_y_resumen(texto: str) -> tuple[str | None, str]:
    """Primer encabezado de nivel 1 y el párrafo que lo sigue."""
    lineas = texto.split("\n")
    titulo, i = None, 0
    while i < len(lineas) and not lineas[i].strip():
        i += 1
    if i < len(lineas) and lineas[i].startswith("# "):
        titulo = lineas[i][2:].strip()
        i += 1
    else:
        return None, ""
    while i < len(lineas) and not lineas[i].strip():
        i += 1
    parrafo = []
    while i < len(lineas) and lineas[i].strip():
        if re.match(r"^(#|```|~~~|\||[-*+] |\d+\. |>)", lineas[i].lstrip()):
            break
        parrafo.append(lineas[i].strip())
        i += 1
    return titulo, " ".join(parrafo)


def texto_plano(md: str) -> str:
    """Quita enlaces y recorta, para usar el párrafo dentro de una tarjeta."""
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)
    md = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)
    md = md.strip()
    if len(md) > 220:
        md = md[:220].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return md


def lista_de_archivos(demo: str, rutas: list[str], repo_url: str) -> str:
    propios = [r for r in rutas if r.startswith(demo + "/") and not r.endswith("/README.md")]
    if not propios:
        return ""
    filas = "\n".join(
        f"- [`{r[len(demo) + 1:]}`]({repo_url}/blob/{RAMA}/{r})" for r in propios
    )
    return (
        "\n\n---\n\n## Archivos de esta demo\n\n"
        f"El código está en la carpeta [`{demo}/`]({repo_url}/tree/{RAMA}/{demo}) del repositorio.\n\n"
        f"{filas}\n"
    )


def construir(destino: Path) -> None:
    config = yaml.safe_load((AQUI / "mkdocs.yml").read_text(encoding="utf-8"))
    repo_url = config["repo_url"].rstrip("/")

    docs = destino / "docs"
    if destino.exists():
        shutil.rmtree(destino)
    (docs / "assets").mkdir(parents=True)
    shutil.copy(AQUI / "extra.css", docs / "assets" / "extra.css")

    rutas = archivos_del_repo()
    paginas = {r for r in rutas if r.lower().endswith(".md")}
    demos = sorted(
        posixpath.dirname(r) for r in paginas if r.count("/") == 1 and r.endswith("/README.md")
    )

    tarjetas, nav_demos = [], []
    for ruta in rutas:
        origen = REPO / ruta
        copia = docs / ruta
        if ruta in paginas:
            if ruta == "README.md":
                continue  # la portada se genera más abajo
            texto = origen.read_text(encoding="utf-8")
            texto = reescribir_enlaces(texto, ruta, paginas, repo_url)
            demo = posixpath.dirname(ruta)
            if demo in demos and ruta == f"{demo}/README.md":
                titulo, resumen = titulo_y_resumen(texto)
                if titulo is None:
                    # README sin encabezado: la carpeta hace de título.
                    titulo = demo
                    texto = f"# {demo}\n\n{texto}"
                texto = texto.rstrip("\n") + lista_de_archivos(demo, rutas, repo_url)
                tarjetas.append((demo, titulo, texto_plano(resumen)))
                nav_demos.append({titulo: ruta})
            copia.parent.mkdir(parents=True, exist_ok=True)
            copia.write_text(texto, encoding="utf-8")
        elif origen.suffix.lower() in IMAGENES:
            copia.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(origen, copia)

    # Portada: lo que diga el README de la raíz y, debajo, una tarjeta por demo.
    raiz = (REPO / "README.md").read_text(encoding="utf-8") if (REPO / "README.md").exists() else ""
    raiz = reescribir_enlaces(raiz, "README.md", paginas, repo_url).strip()
    if not raiz.startswith("# "):
        raiz = f"# {config['site_name']}\n\n{raiz}".strip()
    portada = [raiz, "", f"{config['site_description']} Hay {len(demos)} demos:", ""]
    portada.append('<div class="grid cards" markdown>')
    portada.append("")
    for demo, titulo, resumen in tarjetas:
        portada.append(f"-   **[{titulo}]({demo}/README.md)**")
        portada.append("")
        if resumen:
            portada.append(f"    {resumen}")
            portada.append("")
        portada.append(f"    `{demo}/`")
        portada.append("")
    portada.append("</div>")
    if "todo.md" in paginas:
        portada += ["", "Las demos que faltan por hacer están en [Pendientes](todo.md)."]
    (docs / "index.md").write_text("\n".join(portada) + "\n", encoding="utf-8")

    nav: list[dict] = [{"Inicio": "index.md"}, {"Demos": nav_demos}]
    if "todo.md" in paginas:
        nav.append({"Pendientes": "todo.md"})
    config["nav"] = nav
    config["docs_dir"] = "docs"
    config["site_dir"] = "site"
    # Los .md que no son README de una demo se publican igual, sin estar en el menú.
    config.setdefault("validation", {}).setdefault("nav", {})["omitted_files"] = "ignore"
    (destino / "mkdocs.yml").write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    print(f"{len(demos)} demos preparadas en {os.path.relpath(destino)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=AQUI / "build", help="carpeta de salida")
    construir(parser.parse_args().out.resolve())
