"""Buscador y descargador de evidencia fotográfica y arte de museo verificado
(Wikimedia Commons, Cleveland Museum of Art CC0, Art Institute of Chicago CC0, NASA, Archive.org).

Descarga fotografías históricas, pinturas clásicas y grabados en dominio público (CC0/PD)
o Creative Commons libres, guardando automáticamente metadatos de autoría, licencia,
URL primaria y un crédito corto discreto listo para pantalla y descripciones.

Uso:
  python herramientas/buscar_evidencia.py --buscar "Death of Ananias" --fuente museos --limite 6
  python herramientas/buscar_evidencia.py --buscar "Saint Peter" --fuente cleveland --limite 6
  python herramientas/buscar_evidencia.py --buscar "Rembrandt biblical" --fuente artic --limite 6
  python herramientas/buscar_evidencia.py --titulo "File:Ejemplo.jpg" --salida proyectos/<p>/hf_video/assets/fotos/ejemplo.jpg
  python herramientas/buscar_evidencia.py --lote pedidos.json --destino proyectos/<p>/hf_video/assets/fotos
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HEADERS = {
    "User-Agent": "FabricaVideoDocumental/1.0 (https://commons.wikimedia.org/wiki/Commons:API)"
}
API_URL = "https://commons.wikimedia.org/w/api.php"
LICENCIAS_PERMITIDAS = (
    "cc0",
    "cc-zero",
    "public domain",
    "pd",
    "cc by",
    "cc-by",
    "gfdl",
)


def limpiar_html(texto: str) -> str:
    sin_tags = re.sub(r"<[^>]+>", " ", texto or "")
    limpio = html.unescape(sin_tags)
    return re.sub(r"\s+", " ", limpio).strip()


def licencia_valida(licencia: str) -> bool:
    low = (licencia or "").casefold()
    if any(bloq in low for bloq in ("fair use", "copyrighted", "non-free", "nc", "nd")):
        return False
    return any(ok in low for ok in LICENCIAS_PERMITIDAS)


def api_get(params: dict) -> dict:
    url = API_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def extraer_ficha(titulo: str, info: dict) -> dict:
    meta = info.get("extmetadata", {})
    autor = limpiar_html(meta.get("Artist", {}).get("value", "")) or "Wikimedia Commons"
    if len(autor) > 90:
        autor = autor[:87].rstrip() + "..."
    licencia = limpiar_html(meta.get("LicenseShortName", {}).get("value", "")) or "Verificar licencia"
    fecha = limpiar_html(meta.get("DateTimeOriginal", {}).get("value", ""))
    descripcion = limpiar_html(meta.get("ImageDescription", {}).get("value", ""))[:220]
    url_desc = info.get("descriptionurl") or info.get("url") or ""
    dl_url = info.get("thumburl") or info.get("url") or ""
    credito_corto = f"{autor} · {licencia} (Wikimedia Commons)"
    if len(credito_corto) > 78:
        credito_corto = f"{autor[:40].rstrip()} · {licencia}"
    return {
        "titulo": titulo,
        "autor": autor,
        "licencia": licencia,
        "licencia_libre": licencia_valida(licencia),
        "fecha": fecha,
        "descripcion": descripcion,
        "fuente": "Wikimedia Commons",
        "url": url_desc,
        "download_url": dl_url,
        "ancho": int(info.get("width", 0) or 0),
        "alto": int(info.get("height", 0) or 0),
        "credito_corto": credito_corto,
    }


def obtener_info(titulo: str, ancho_objetivo: int = 1920) -> dict | None:
    if not titulo.startswith("File:"):
        titulo = "File:" + titulo
    data = api_get(
        {
            "action": "query",
            "titles": titulo,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata|size|mime",
            "iiurlwidth": ancho_objetivo,
            "format": "json",
        }
    )
    for pid, page in data.get("query", {}).get("pages", {}).items():
        if str(pid) != "-1" and page.get("imageinfo"):
            return extraer_ficha(page["title"], page["imageinfo"][0])
    return None


def buscar_candidatos(
    query: str, limite: int = 6, min_ancho: int = 1000, ancho_objetivo: int = 1920
) -> list[dict]:
    data = api_get(
        {
            "action": "query",
            "list": "search",
            "srsearch": f"{query} filetype:bitmap",
            "srnamespace": 6,
            "srlimit": max(limite * 3, 12),
            "format": "json",
        }
    )
    resultados: list[dict] = []
    for item in data.get("query", {}).get("search", []):
        titulo = item.get("title", "")
        if not titulo.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            continue
        ficha = obtener_info(titulo, ancho_objetivo=ancho_objetivo)
        if not ficha:
            continue
        if ficha["ancho"] < min_ancho or not ficha["licencia_libre"]:
            continue
        resultados.append(ficha)
        if len(resultados) >= limite:
            break
    return resultados


def buscar_cleveland(query: str, limite: int = 6) -> list[dict]:
    """Busca pinturas, grabados y piezas históricas CC0 en Cleveland Museum of Art (0 API key)."""
    url = "https://openaccess-api.clevelandart.org/api/artworks/?" + urllib.parse.urlencode(
        {"q": query, "has_image": 1, "cc0": 1, "limit": max(limite * 2, 10)}
    )
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    resultados: list[dict] = []
    for item in data.get("data") or []:
        imgs = item.get("images") or {}
        web = imgs.get("print") or imgs.get("web") or {}
        img_url = web.get("url") or ""
        if not img_url:
            continue
        titulo = str(item.get("title") or "Cleveland Artwork")[:140]
        creators = item.get("creators") or []
        autor = (creators[0].get("description") if creators else "") or item.get("culture") or "Cleveland Museum of Art"
        if isinstance(autor, list):
            autor = autor[0] if autor else "Cleveland Museum of Art"
        autor = str(autor).split("(")[0].strip()[:80] or "Cleveland Museum of Art"
        fecha = str(item.get("creation_date") or "")[:40]
        medio = str(item.get("technique") or "")[:140]
        resultados.append(
            {
                "titulo": titulo,
                "autor": autor,
                "licencia": "CC0 (Public Domain)",
                "licencia_libre": True,
                "fecha": fecha,
                "descripcion": f"{titulo} — {medio}".strip(" —")[:220],
                "fuente": "Cleveland Museum of Art",
                "url": item.get("url") or img_url,
                "download_url": img_url,
                "ancho": int(web.get("width") or 1600),
                "alto": int(web.get("height") or 1600),
                "credito_corto": f"{autor[:34]} · Cleveland Museum of Art (CC0)",
            }
        )
        if len(resultados) >= limite:
            break
    return resultados


def buscar_artic(query: str, limite: int = 6) -> list[dict]:
    """Busca obras de dominio público (CC0) en Art Institute of Chicago con descarga IIIF HD (0 API key)."""
    url = "https://api.artic.edu/api/v1/artworks/search?" + urllib.parse.urlencode(
        {
            "q": query,
            "query[term][is_public_domain]": "true",
            "fields": "id,title,artist_title,date_display,image_id,medium_display,is_public_domain",
            "limit": max(limite * 3, 15),
        }
    )
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    iiif_base = (data.get("config") or {}).get("iiif_url") or "https://www.artic.edu/iiif/2"
    resultados: list[dict] = []
    for item in data.get("data") or []:
        if not item.get("is_public_domain"):
            continue
        img_id = item.get("image_id")
        if not img_id:
            continue
        aid = item.get("id")
        titulo = (item.get("title") or f"ArtIC #{aid}")[:140]
        autor = (item.get("artist_title") or "Art Institute of Chicago")[:80]
        fecha = str(item.get("date_display") or "")[:40]
        medio = str(item.get("medium_display") or "")[:140]
        resultados.append(
            {
                "titulo": titulo,
                "autor": autor,
                "licencia": "CC0 (Public Domain)",
                "licencia_libre": True,
                "fecha": fecha,
                "descripcion": f"{titulo} — {medio}".strip(" —")[:220],
                "fuente": "Art Institute of Chicago",
                "url": f"https://www.artic.edu/artworks/{aid}",
                "download_url": f"{iiif_base}/{img_id}/full/1600,/0/default.jpg",
                "ancho": 1600,
                "alto": 1600,
                "credito_corto": f"{autor[:34]} · Art Institute of Chicago (CC0)",
            }
        )
        if len(resultados) >= limite:
            break
    return resultados


def buscar_museos(query: str, limite: int = 6, min_ancho: int = 1000) -> list[dict]:
    """Combina Cleveland Museum of Art (CC0), Art Institute of Chicago (CC0) y Wikimedia Commons."""
    por_fuente = max(2, (limite + 2) // 3)
    combinados: list[dict] = []
    for fn, kwargs in (
        (buscar_cleveland, {"query": query, "limite": por_fuente}),
        (buscar_candidatos, {"query": query, "limite": por_fuente, "min_ancho": min_ancho}),
        (buscar_artic, {"query": query, "limite": por_fuente}),
    ):
        try:
            combinados.extend(fn(**kwargs))
        except Exception:
            continue
    return combinados[:limite]


def buscar_nasa(query: str, limite: int = 6) -> list[dict]:
    """Busca fotografías oficiales de dominio público en la API abierta de NASA Images (0 API key)."""
    url = "https://images-api.nasa.gov/search?" + urllib.parse.urlencode(
        {"q": query, "media_type": "image", "page_size": max(limite * 2, 10)}
    )
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    resultados: list[dict] = []
    for item in data.get("collection", {}).get("items", []):
        meta = (item.get("data") or [{}])[0]
        links = item.get("links") or []
        href = next((l.get("href") for l in links if l.get("render") == "image"), None)
        if not href:
            continue
        nasa_id = meta.get("nasa_id", "")
        titulo = meta.get("title") or nasa_id or "NASA Image"
        centro = meta.get("center") or "NASA"
        fecha = str(meta.get("date_created") or "")[:10]
        desc = limpiar_html(meta.get("description") or "")[:220]
        resultados.append(
            {
                "titulo": titulo,
                "autor": f"NASA / {centro}",
                "licencia": "Public Domain (NASA)",
                "licencia_libre": True,
                "fecha": fecha,
                "descripcion": desc,
                "fuente": "NASA Images",
                "url": f"https://images.nasa.gov/details/{nasa_id}" if nasa_id else href,
                "download_url": href,
                "ancho": 1920,
                "alto": 1080,
                "credito_corto": f"NASA ({centro}) · Dominio público",
            }
        )
        if len(resultados) >= limite:
            break
    return resultados


def buscar_archive(query: str, limite: int = 6) -> list[dict]:
    """Busca imágenes y documentos de archivo público en Internet Archive (0 API key)."""
    q_expr = f"({query}) AND mediatype:(image OR texts) AND (licenseurl:*publicdomain* OR licenseurl:*creativecommons*)"
    url = "https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(
        {
            "q": q_expr,
            "fl[]": ["identifier", "title", "creator", "date", "licenseurl"],
            "rows": max(limite * 2, 10),
            "output": "json",
        },
        doseq=True,
    )
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    resultados: list[dict] = []
    for doc in data.get("response", {}).get("docs", []):
        ident = doc.get("identifier")
        if not ident:
            continue
        titulo = str(doc.get("title") or ident)
        autor_raw = doc.get("creator")
        autor = (autor_raw[0] if isinstance(autor_raw, list) and autor_raw else str(autor_raw or "Internet Archive"))[:80]
        lic = str(doc.get("licenseurl") or "Public Domain")
        lic_corta = "CC / Dominio público" if "creativecommons" in lic.lower() else "Dominio público"
        resultados.append(
            {
                "titulo": titulo,
                "autor": autor,
                "licencia": lic_corta,
                "licencia_libre": True,
                "fecha": str(doc.get("date") or "")[:10],
                "descripcion": titulo[:220],
                "fuente": "Internet Archive",
                "url": f"https://archive.org/details/{ident}",
                "download_url": f"https://archive.org/services/img/{ident}",
                "ancho": 1200,
                "alto": 900,
                "credito_corto": f"{autor[:42]} · {lic_corta} (Archive.org)",
            }
        )
        if len(resultados) >= limite:
            break
    return resultados


def registrar_fuente(destino: Path, ficha: dict, ruta_fuentes: Path | None = None) -> None:
    sidecar = destino.with_suffix(destino.suffix + ".json")
    registro = {
        "archivo": destino.name,
        "autor": ficha["autor"],
        "licencia": ficha["licencia"],
        "fuente": ficha["fuente"],
        "titulo": ficha["titulo"],
        "url": ficha["url"],
        "fecha": ficha.get("fecha", ""),
        "ancho": ficha["ancho"],
        "alto": ficha["alto"],
        "credito_corto": ficha["credito_corto"],
        "tipo_evidencia": "fotografia_real_verificada",
    }
    sidecar.write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")

    if ruta_fuentes is None:
        for padre in destino.parents:
            if padre.parent.name == "proyectos":
                ruta_fuentes = padre / "fuentes.json"
                break
    if ruta_fuentes:
        actual = {}
        if ruta_fuentes.exists():
            try:
                actual = json.loads(ruta_fuentes.read_text(encoding="utf-8-sig"))
            except ValueError:
                actual = {}
        if not isinstance(actual, dict):
            actual = {}
        actual[destino.name] = registro
        ruta_fuentes.write_text(
            json.dumps(actual, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def descargar_ficha(ficha: dict, salida: Path, ruta_fuentes: Path | None = None) -> Path:
    if not ficha.get("licencia_libre"):
        raise ValueError(f"Licencia no apta para publicación libre: {ficha.get('licencia')}")
    dl_url = ficha.get("download_url")
    if not dl_url:
        raise ValueError("La ficha no incluye URL de descarga")
    salida.parent.mkdir(parents=True, exist_ok=True)
    dl_headers = dict(HEADERS)
    if "artic.edu" in dl_url:
        dl_headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        dl_headers["Referer"] = "https://www.artic.edu/"
    req = urllib.request.Request(dl_url, headers=dl_headers)
    with urllib.request.urlopen(req, timeout=35) as resp:
        contenido = resp.read()
    if len(contenido) < 4096:
        raise ValueError("Archivo descargado demasiado pequeño o inválido")
    salida.write_bytes(contenido)
    registrar_fuente(salida, ficha, ruta_fuentes=ruta_fuentes)
    return salida


def procesar_lote(lote_path: Path, destino: Path, min_ancho: int = 1000) -> tuple[list[str], list[str]]:
    pedidos = json.loads(lote_path.read_text(encoding="utf-8-sig"))
    if not isinstance(pedidos, dict):
        raise ValueError("El lote debe ser un objeto JSON {archivo: {titulo, buscar}}")
    ok: list[str] = []
    faltantes: list[str] = []
    for nombre, spec in pedidos.items():
        if isinstance(spec, str):
            spec = {"buscar": spec}
        ficha = None
        if spec.get("titulo"):
            ficha = obtener_info(spec["titulo"])
            if ficha and not ficha["licencia_libre"]:
                ficha = None
        if not ficha and spec.get("buscar"):
            candidatos = buscar_candidatos(spec["buscar"], limite=1, min_ancho=min_ancho)
            ficha = candidatos[0] if candidatos else None
        if not ficha:
            faltantes.append(nombre)
            print(f"[FALTANTE] {nombre} — sin resultado libre verificado. Pedir al usuario.")
            continue
        out = descargar_ficha(ficha, destino / nombre)
        ok.append(out.name)
        print(f"[OK] {out.name} ({ficha['ancho']}x{ficha['alto']} | {ficha['credito_corto']})")
    return ok, faltantes


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Busca y descarga evidencia fotográfica verificada desde Wikimedia Commons."
    )
    parser.add_argument("--buscar", help="Término de búsqueda")
    parser.add_argument(
        "--fuente",
        choices=("wikimedia", "cleveland", "artic", "museos", "nasa", "archive"),
        default="wikimedia",
        help="Banco público de evidencia (wikimedia, cleveland, artic, museos, nasa, archive — 0 API key).",
    )
    parser.add_argument("--titulo", help="Título exacto en Commons (ej. 'File:Nombre.jpg')")
    parser.add_argument("--descargar-primera", action="store_true", help="Descarga el primer resultado válido de --buscar")
    parser.add_argument("--salida", type=Path, help="Archivo destino al descargar una foto")
    parser.add_argument("--lote", type=Path, help="JSON con varios pedidos de evidencia")
    parser.add_argument("--destino", type=Path, help="Carpeta destino para --lote")
    parser.add_argument("--fuentes", type=Path, default=None, help="Archivo fuentes.json a actualizar")
    parser.add_argument("--limite", type=int, default=6)
    parser.add_argument("--min-ancho", type=int, default=1000)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    if args.lote:
        if not args.destino:
            parser.error("--destino es obligatorio con --lote")
        ok, faltantes = procesar_lote(args.lote, args.destino, min_ancho=args.min_ancho)
        print(f"Resumen lote: {len(ok)} descargadas, {len(faltantes)} faltantes.")
        return 0 if not faltantes else 2

    if args.titulo:
        ficha = obtener_info(args.titulo)
        if not ficha:
            print(f"[FALTANTE] No se encontró {args.titulo} en Wikimedia Commons.")
            return 2
        if args.salida:
            descargar_ficha(ficha, args.salida, ruta_fuentes=args.fuentes)
            print(f"[OK] {args.salida} <- {ficha['credito_corto']}")
        else:
            print(json.dumps(ficha, ensure_ascii=False, indent=2))
        return 0

    if args.buscar:
        if args.fuente == "nasa":
            candidatos = buscar_nasa(args.buscar, limite=args.limite)
        elif args.fuente == "archive":
            candidatos = buscar_archive(args.buscar, limite=args.limite)
        elif args.fuente == "cleveland":
            candidatos = buscar_cleveland(args.buscar, limite=args.limite)
        elif args.fuente == "artic":
            candidatos = buscar_artic(args.buscar, limite=args.limite)
        elif args.fuente == "museos":
            candidatos = buscar_museos(args.buscar, limite=args.limite, min_ancho=args.min_ancho)
        else:
            candidatos = buscar_candidatos(args.buscar, limite=args.limite, min_ancho=args.min_ancho)
        if not candidatos:
            print(f"[FALTANTE] Sin fotos libres (>= {args.min_ancho}px) para '{args.buscar}'.")
            return 2
        if args.descargar_primera:
            if not args.salida:
                parser.error("--salida es obligatorio con --descargar-primera")
            descargar_ficha(candidatos[0], args.salida, ruta_fuentes=args.fuentes)
            print(f"[OK] {args.salida} <- {candidatos[0]['credito_corto']}")
            return 0
        if args.as_json:
            print(json.dumps(candidatos, ensure_ascii=False, indent=2))
        else:
            for idx, c in enumerate(candidatos, 1):
                print(f"{idx}. {c['titulo']} [{c['ancho']}x{c['alto']}] — {c['credito_corto']}")
                print(f"   {c['url']}")
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
