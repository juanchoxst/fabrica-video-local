"""Buscador y descargador de clips de VÍDEO REALES en movimiento (CC0 / Dominio Público / Stock).

Sustituye el abuso de fotos congeladas con zoom por clips de vídeo reales verificados:
  - Internet Archive (`mediatype:movies` — 0 API key, dominio público / CC0 / archivo histórico)
  - Wikimedia Commons (`File:` vídeo `.webm`/`.ogv` — 0 API key, CC0 / CC-BY)
  - Pexels Video API (opcional si existe `PEXELS_API_KEY` en entorno — stock HD/4K moderno)

Al descargar normaliza automáticamente a MP4 `30 fps`, `yuv420p`, seek-exacto (`-g 15 -bf 0`)
listo tanto para HyperFrames como para DaVinci Resolve, y escribe atribución `.mp4.json`.

Uso:
  python herramientas/buscar_video_real.py --buscar "amazon river aerial" --fuente todas --limite 6
  python herramientas/buscar_video_real.py --descargar "https://..." --salida proyectos/P/clips/rio.mp4 --fuente "Internet Archive" --licencia "Public Domain"
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
HERR = ROOT / "herramientas"
if str(HERR) not in sys.path:
    sys.path.insert(0, str(HERR))
from _entorno import find_ffmpeg

HEADERS = {"User-Agent": "FabricaVideoEstudio/3.0 (Real Motion Video Finder)"}


def _get_json(url: str, extra_headers: dict[str, str] | None = None, timeout: int = 25) -> dict[str, Any]:
    hdrs = dict(HEADERS)
    if extra_headers:
        hdrs.update(extra_headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def buscar_archive_videos(query: str, limite: int = 6) -> list[dict[str, Any]]:
    """Busca vídeos de dominio público / CC en Internet Archive (0 API key)."""
    q = f"({query}) AND mediatype:movies"
    params = urllib.parse.urlencode(
        {
            "q": q,
            "fl[]": ["identifier", "title", "creator", "licenseurl", "year"],
            "rows": max(1, min(20, int(limite))),
            "page": 1,
            "output": "json",
        },
        doseq=True,
    )
    data = _get_json(f"https://archive.org/advancedsearch.php?{params}")
    docs = data.get("response", {}).get("docs", [])
    resultados: list[dict[str, Any]] = []
    for doc in docs:
        ident = doc.get("identifier")
        if not ident:
            continue
        resultados.append(
            {
                "fuente": "Internet Archive",
                "id": ident,
                "titulo": doc.get("title") or ident,
                "autor": doc.get("creator") or "Internet Archive",
                "licencia": doc.get("licenseurl") or "Public Domain / verificar ficha",
                "pagina": f"https://archive.org/details/{ident}",
                "metadata_url": f"https://archive.org/metadata/{ident}",
            }
        )
    return resultados


def resolver_mp4_archive(identifier: str) -> str | None:
    """Obtiene la mejor URL .mp4 directa de un item de Internet Archive."""
    meta = _get_json(f"https://archive.org/metadata/{urllib.parse.quote(identifier)}")
    candidatos = []
    for f in meta.get("files", []):
        name = str(f.get("name") or "")
        if name.lower().endswith(".mp4") and not name.lower().endswith(".ia.mp4"):
            size = int(f.get("size") or 0)
            candidatos.append((size, name))
    if not candidatos:
        for f in meta.get("files", []):
            name = str(f.get("name") or "")
            if name.lower().endswith(".mp4"):
                candidatos.append((int(f.get("size") or 0), name))
    if not candidatos:
        return None
    # Elegir un archivo de tamaño razonable (preferir <= 80 MB si hay varios)
    pequenos = [c for c in candidatos if 0 < c[0] <= 80 * 1024 * 1024]
    elegido = sorted(pequenos or candidatos, key=lambda x: x[0], reverse=True)[0][1]
    return f"https://archive.org/download/{urllib.parse.quote(identifier)}/{urllib.parse.quote(elegido)}"


def buscar_wikimedia_videos(query: str, limite: int = 6) -> list[dict[str, Any]]:
    """Busca vídeos libres (.webm/.ogv) en Wikimedia Commons (0 API key)."""
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrnamespace": 6,
            "gsrlimit": max(1, min(20, int(limite) * 2)),
            "gsrsearch": f"{query} filetype:video",
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
        }
    )
    data = _get_json(f"https://commons.wikimedia.org/w/api.php?{params}")
    pages = (data.get("query") or {}).get("pages", {})
    out: list[dict[str, Any]] = []
    for page in pages.values():
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        ii = infos[0]
        mime = str(ii.get("mime") or "")
        if not mime.startswith("video/"):
            continue
        ext = ii.get("extmetadata") or {}
        lic = (ext.get("LicenseShortName") or {}).get("value") or "Wikimedia Commons"
        autor = (ext.get("Artist") or {}).get("value") or "Wikimedia Commons"
        out.append(
            {
                "fuente": "Wikimedia Commons",
                "id": page.get("title"),
                "titulo": page.get("title"),
                "autor": autor,
                "licencia": lic,
                "url": ii.get("url"),
                "mime": mime,
                "width": ii.get("width"),
                "height": ii.get("height"),
            }
        )
        if len(out) >= limite:
            break
    return out


def buscar_pexels_videos(query: str, limite: int = 6, orientacion: str = "") -> list[dict[str, Any]]:
    """Busca stock moderno HD/4K en Pexels Video API (requiere PEXELS_API_KEY opcional)."""
    api_key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not api_key:
        return []
    q = {"query": query, "per_page": max(1, min(20, int(limite)))}
    if orientacion in ("portrait", "landscape", "square"):
        q["orientation"] = orientacion
    data = _get_json(
        f"https://api.pexels.com/videos/search?{urllib.parse.urlencode(q)}",
        extra_headers={"Authorization": api_key},
    )
    out: list[dict[str, Any]] = []
    for v in data.get("videos", []):
        files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4"]
        if not files:
            continue
        files.sort(key=lambda x: abs(int(x.get("height") or 0) - 1080))
        best = files[0]
        out.append(
            {
                "fuente": "Pexels",
                "id": str(v.get("id")),
                "titulo": f"Pexels #{v.get('id')} ({v.get('duration')}s)",
                "autor": (v.get("user") or {}).get("name") or "Pexels",
                "licencia": "Pexels License (Free commercial use)",
                "url": best.get("link"),
                "pagina": v.get("url"),
                "width": best.get("width"),
                "height": best.get("height"),
                "duracion_s": v.get("duration"),
            }
        )
    return out


def construir_cmd_normalizar_clip(
    entrada: Path,
    salida: Path,
    *,
    fps: int = 30,
    max_duracion: float | None = None,
    inicio: float = 0.0,
    sin_audio: bool = True,
) -> list[str]:
    """Construye comando FFmpeg para dejar cualquier clip seek-exacto (HyperFrames + DaVinci)."""
    cmd = [find_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error"]
    if inicio > 0:
        cmd.extend(["-ss", f"{float(inicio):.3f}"])
    cmd.extend(["-i", str(entrada)])
    if max_duracion is not None and max_duracion > 0:
        cmd.extend(["-t", f"{float(max_duracion):.3f}"])
    cmd.extend(
        [
            "-r", str(int(fps)),
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-g", "15", "-bf", "0", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
        ]
    )
    if sin_audio:
        cmd.append("-an")
    else:
        cmd.extend(["-c:a", "aac", "-ar", "48000", "-b:a", "192k"])
    cmd.append(str(salida))
    return cmd


def descargar_y_normalizar(
    url: str,
    salida: Path,
    *,
    fuente: str = "Archivo verificado",
    autor: str = "",
    licencia: str = "Verificar licencia",
    inicio: float = 0.0,
    duracion: float | None = None,
    con_audio: bool = False,
) -> Path:
    salida = salida.resolve()
    salida.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vid_real_", dir=str(salida.parent)) as td:
        bruto = Path(td) / "descarga.bin"
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=180) as resp, bruto.open("wb") as f:
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
        cmd = construir_cmd_normalizar_clip(
            bruto,
            salida,
            fps=30,
            max_duracion=duracion,
            inicio=inicio,
            sin_audio=not con_audio,
        )
        subprocess.run(cmd, check=True)

    meta = salida.with_suffix(salida.suffix + ".json")
    meta.write_text(
        json.dumps(
            {
                "fuente": fuente,
                "autor": autor or fuente,
                "licencia": licencia,
                "url_origen": url,
                "fps": 30,
                "seek_exacto": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return salida


def main() -> int:
    ap = argparse.ArgumentParser(description="Buscador y normalizador de clips de vídeo reales (CC0/Archivo/Pexels).")
    ap.add_argument("--buscar", default=None, help="Consulta en inglés o español para buscar vídeos reales.")
    ap.add_argument("--fuente", choices=("todas", "archive", "wikimedia", "pexels"), default="todas")
    ap.add_argument("--orientacion", choices=("", "portrait", "landscape"), default="")
    ap.add_argument("--limite", type=int, default=6)
    ap.add_argument("--resolver-archive", default=None, help="Devuelve URL MP4 directa de un ID de Internet Archive.")
    ap.add_argument("--descargar", default=None, help="URL directa de vídeo a descargar y normalizar a 30fps MP4.")
    ap.add_argument("--salida", type=Path, default=None, help="Ruta MP4 destino para --descargar.")
    ap.add_argument("--autor", default="")
    ap.add_argument("--licencia", default="Public Domain / CC0")
    ap.add_argument("--inicio", type=float, default=0.0, help="Segundo inicial de recorte opcional.")
    ap.add_argument("--duracion", type=float, default=None, help="Duración máxima en segundos.")
    ap.add_argument("--con-audio", action="store_true", help="Conserva pista de audio del clip original.")
    args = ap.parse_args()

    if args.resolver_archive:
        url = resolver_mp4_archive(args.resolver_archive)
        print(json.dumps({"id": args.resolver_archive, "mp4_url": url}, ensure_ascii=False, indent=2))
        return 0 if url else 1

    if args.descargar:
        if not args.salida:
            raise SystemExit("Indica --salida ruta/clip.mp4 junto con --descargar.")
        out = descargar_y_normalizar(
            args.descargar,
            args.salida,
            fuente=args.fuente,
            autor=args.autor,
            licencia=args.licencia,
            inicio=args.inicio,
            duracion=args.duracion,
            con_audio=args.con_audio,
        )
        print(f"[Video Real OK] {out} (+ {out.name}.json)")
        return 0

    if not args.buscar:
        raise SystemExit("Usa --buscar \"consulta\" o --descargar URL --salida clip.mp4")

    resultados: list[dict[str, Any]] = []
    if args.fuente in ("todas", "pexels"):
        resultados.extend(buscar_pexels_videos(args.buscar, limite=args.limite, orientacion=args.orientacion))
    if args.fuente in ("todas", "archive"):
        resultados.extend(buscar_archive_videos(args.buscar, limite=args.limite))
    if args.fuente in ("todas", "wikimedia"):
        resultados.extend(buscar_wikimedia_videos(args.buscar, limite=args.limite))

    print(json.dumps(resultados, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
