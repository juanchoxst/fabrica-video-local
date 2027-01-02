"""Buscador y descargador multi-directorio de clips de VÍDEO REALES en movimiento + BajaYa local.

Sustituye el abuso de fotos congeladas con zoom por clips de vídeo reales verificados en 8 directorios:
  - Mixkit          (0 API key — stock HD moderno sin marca de agua, Mixkit Free License)
  - YouTube         (0 API key — búsqueda CC/libre vía yt-dlp + descarga con BajaYa local / yt-dlp)
  - NASA Video      (0 API key — biblioteca HD/4K de dominio público de la NASA)
  - Wikimedia       (0 API key — Wikimedia Commons vídeo libre CC0 / CC-BY)
  - Internet Archive(0 API key — archivo histórico / dominio público)
  - Pexels          (opcional `PEXELS_API_KEY` — stock HD/4K moderno)
  - Pixabay         (opcional `PIXABAY_API_KEY` — stock HD/4K libre)
  - Coverr          (opcional `COVERR_API_KEY` — clips cinematográficos libres)

Descarga inteligente:
  - Si pasas una URL de plataforma (YouTube, Vimeo, TikTok, etc.), usa primero **BajaYa local**
    (`BAJAYA_URL`, defecto `http://192.168.1.5:8899`) para extraer autor/metadatos y descargar MP4,
    con respaldo automático a `herramientas/yt-dlp/yt-dlp.exe`.
  - Si pasas una URL directa `.mp4`/`.webm`, descarga directamente por HTTP.
  - Siempre normaliza a MP4 `30 fps`, `yuv420p`, seek-exacto (`-g 15 -bf 0`) para HyperFrames y
    DaVinci Resolve, y escribe `.mp4.json` con `autor`, `fuente`, `licencia` y `credito_corto` listo
    para el crédito discreto abajo a la derecha (`15-18 px`, opacidad `0.55-0.65`).

Uso:
  python herramientas/buscar_video_real.py --listar-directorios
  python herramientas/buscar_video_real.py --buscar "family dinner candles" --fuente todas --limite 4
  python herramientas/buscar_video_real.py --buscar "family dinner" --fuente youtube --limite 5
  python herramientas/buscar_video_real.py --descargar "https://www.youtube.com/watch?v=..." --salida proyectos/P/clips/cena.mp4 --duracion 8
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
HERR = ROOT / "herramientas"
if str(HERR) not in sys.path:
    sys.path.insert(0, str(HERR))
from _entorno import find_ffmpeg

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) FabricaVideoEstudio/3.1 (Real Motion Video Finder)"
}
BAJAYA_DEFAULT_URL = os.environ.get("BAJAYA_URL", "http://192.168.1.5:8899").rstrip("/")
DIRECT_MEDIA_EXTS = (".mp4", ".webm", ".mov", ".m4v", ".ogv", ".mkv")


def _limpiar_html(texto: str) -> str:
    limpio = re.sub(r"<[^>]+>", " ", str(texto or ""))
    limpio = html_lib.unescape(limpio)
    return re.sub(r"\s+", " ", limpio).strip()


def _get_json(url: str, extra_headers: dict[str, str] | None = None, timeout: int = 25) -> Any:
    hdrs = dict(HEADERS)
    if extra_headers:
        hdrs.update(extra_headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post_json(url: str, payload: dict[str, Any], timeout: int = 30) -> Any:
    data = json.dumps(payload).encode("utf-8")
    hdrs = dict(HEADERS)
    hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _resolver_ytdlp() -> str | None:
    local = HERR / "yt-dlp" / "yt-dlp.exe"
    if local.is_file():
        return str(local)
    return shutil.which("yt-dlp")


def _es_url_media_directa(url: str) -> bool:
    path = urllib.parse.urlparse(url).path.lower()
    return any(path.endswith(ext) for ext in DIRECT_MEDIA_EXTS)


def bajaya_disponible(bajaya_url: str = BAJAYA_DEFAULT_URL, timeout: float = 2.5) -> dict[str, Any] | None:
    """Comprueba rápidamente si el servicio local BajaYa responde."""
    base = (bajaya_url or "").strip().rstrip("/")
    if not base:
        return None
    try:
        cfg = _get_json(f"{base}/api/config", timeout=timeout)
        if isinstance(cfg, dict) and cfg.get("server_downloads"):
            return cfg
    except Exception:
        return None
    return None


def descargar_con_bajaya(
    url: str,
    destino_bruto: Path,
    *,
    bajaya_url: str = BAJAYA_DEFAULT_URL,
    calidad: str = "1080p",
    timeout: int = 240,
) -> dict[str, Any]:
    """Consulta metadatos y descarga un vídeo MP4 usando el servidor BajaYa local."""
    base = bajaya_url.rstrip("/")
    meta_info: dict[str, Any] = {}
    try:
        meta_info = _post_json(f"{base}/api/info", {"url": url, "no_playlist": True}, timeout=35)
    except Exception:
        meta_info = {}

    job = _post_json(
        f"{base}/api/jobs",
        {
            "url": url,
            "kind": "video",
            "format": "mp4",
            "quality": calidad,
            "embed": False,
            "playlist": False,
        },
        timeout=30,
    )
    job_id = job.get("id")
    if not job_id:
        raise RuntimeError(f"BajaYa no devolvió job id: {job}")

    job_url = f"{base}/api/jobs/{urllib.parse.quote(str(job_id))}"
    t0 = time.monotonic()
    try:
        while job.get("status") in ("queued", "running"):
            if time.monotonic() - t0 > timeout:
                raise TimeoutError(f"BajaYa excedió {timeout}s descargando {url}")
            time.sleep(1.2)
            job = _get_json(job_url, timeout=20)
        if job.get("status") != "done":
            raise RuntimeError(job.get("error") or f"Error en BajaYa: {job}")

        req = urllib.request.Request(f"{job_url}/file", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=180) as resp, destino_bruto.open("wb") as f:
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
    except Exception:
        try:
            urllib.request.urlopen(urllib.request.Request(job_url, headers=HEADERS, method="DELETE"), timeout=5)
        except Exception:
            pass
        raise

    return {
        "titulo": meta_info.get("title") or job.get("title") or "",
        "autor": meta_info.get("uploader") or meta_info.get("channel") or "",
        "duracion_s": meta_info.get("duration"),
        "bajaya_url": base,
    }


def descargar_con_ytdlp(url: str, destino_bruto: Path, max_altura: int = 1080) -> dict[str, Any]:
    """Respaldo local con yt-dlp.exe si BajaYa no está encendido."""
    ytdlp = _resolver_ytdlp()
    if not ytdlp:
        raise FileNotFoundError("Ni BajaYa ni herramientas/yt-dlp/yt-dlp.exe están disponibles.")
    meta: dict[str, Any] = {}
    try:
        info_out = subprocess.check_output(
            [ytdlp, "--no-playlist", "--dump-single-json", "--no-warnings", url],
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=35,
        )
        raw = json.loads(info_out)
        meta = {
            "titulo": raw.get("title") or "",
            "autor": raw.get("uploader") or raw.get("channel") or "",
            "licencia": raw.get("license") or "",
            "duracion_s": raw.get("duration"),
        }
    except Exception:
        pass

    fmt = f"bv*[height<={max_altura}][ext=mp4]+ba[ext=m4a]/bv*[height<={max_altura}]+ba/b[height<={max_altura}]/b"
    out_tmpl = str(destino_bruto.with_suffix(".%(ext)s"))
    subprocess.run(
        [ytdlp, "--no-playlist", "--no-warnings", "-f", fmt, "--merge-output-format", "mp4", "-o", out_tmpl, url],
        check=True,
    )
    mp4_cand = destino_bruto.with_suffix(".mp4")
    if mp4_cand.is_file() and mp4_cand != destino_bruto:
        shutil.move(str(mp4_cand), str(destino_bruto))
    return meta


def buscar_mixkit_videos(query: str, limite: int = 6) -> list[dict[str, Any]]:
    """Busca clips de vídeo stock modernos gratis en Mixkit (0 API key, sin marca de agua)."""
    q_slug = urllib.parse.quote_plus(query.strip())
    url = f"https://mixkit.co/free-stock-video/discover/{q_slug}/"
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            page_html = resp.read().decode("utf-8", "ignore")
    except Exception:
        return []

    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for m in re.finditer(r'href="(/free-stock-video/[^"]+-(\d+)/)"[^>]*>([^<]+)<', page_html):
        rel, vid, raw_title = m.group(1), m.group(2), _limpiar_html(m.group(3))
        if not raw_title or vid in seen:
            continue
        seen.add(vid)
        mp4_url = f"https://assets.mixkit.co/videos/{vid}/{vid}-720.mp4"
        out.append(
            {
                "fuente": "Mixkit",
                "id": vid,
                "titulo": raw_title,
                "autor": "Mixkit",
                "licencia": "Mixkit Stock Video Free License",
                "url": mp4_url,
                "pagina": f"https://mixkit.co{rel}",
                "width": 1280,
                "height": 720,
            }
        )
        if len(out) >= limite:
            break
    return out


def buscar_youtube_videos(query: str, limite: int = 6, solo_cc: bool = True) -> list[dict[str, Any]]:
    """Busca clips en YouTube (por defecto Creative Commons) vía yt-dlp local; descargables con BajaYa."""
    ytdlp = _resolver_ytdlp()
    if not ytdlp:
        return []
    q = urllib.parse.quote_plus(query.strip())
    if solo_cc:
        search_target = f"https://www.youtube.com/results?search_query={q}&sp=EgIwAQ%253D%253D"
    else:
        search_target = f"ytsearch{max(1, min(15, int(limite)))}:{query.strip()}"
    try:
        proc = subprocess.run(
            [ytdlp, "--flat-playlist", "--dump-json", "--no-warnings", "--playlist-end", str(max(1, min(15, int(limite)))), search_target],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=25,
        )
    except Exception:
        return []

    out: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        vid = obj.get("id")
        if not vid:
            continue
        autor = obj.get("uploader") or obj.get("channel") or "YouTube"
        watch_url = obj.get("url") if str(obj.get("url") or "").startswith("http") else f"https://www.youtube.com/watch?v={vid}"
        out.append(
            {
                "fuente": "YouTube CC" if solo_cc else "YouTube",
                "id": str(vid),
                "titulo": obj.get("title") or str(vid),
                "autor": autor,
                "licencia": "Creative Commons Attribution (YouTube CC)" if solo_cc else "YouTube (verificar permiso / citar autor)",
                "url": watch_url,
                "pagina": watch_url,
                "duracion_s": obj.get("duration"),
            }
        )
        if len(out) >= limite:
            break
    return out


def buscar_nasa_videos(query: str, limite: int = 6) -> list[dict[str, Any]]:
    """Busca vídeos HD/4K de dominio público en NASA Images & Video Library (0 API key)."""
    params = urllib.parse.urlencode({"q": query.strip(), "media_type": "video", "page_size": max(1, min(15, int(limite)))})
    try:
        data = _get_json(f"https://images-api.nasa.gov/search?{params}", timeout=18)
    except Exception:
        return []
    items = (data.get("collection") or {}).get("items") or []
    out: list[dict[str, Any]] = []
    for item in items:
        d0 = (item.get("data") or [{}])[0]
        href = item.get("href")
        if not href:
            continue
        mp4_url = None
        try:
            assets = _get_json(href, timeout=12)
            mp4s = [u for u in assets if isinstance(u, str) and u.lower().endswith(".mp4")]
            # Preferir ~medium / ~large / ~orig (evitar 4GB raw si hay ~large)
            for tag in ("~large.mp4", "~medium.mp4", "~orig.mp4"):
                cand = [u for u in mp4s if u.lower().endswith(tag)]
                if cand:
                    mp4_url = cand[0].replace("http://", "https://")
                    break
            if not mp4_url and mp4s:
                mp4_url = mp4s[0].replace("http://", "https://")
        except Exception:
            continue
        if not mp4_url:
            continue
        nasa_id = d0.get("nasa_id") or ""
        out.append(
            {
                "fuente": "NASA",
                "id": nasa_id,
                "titulo": d0.get("title") or nasa_id,
                "autor": d0.get("center") or "NASA",
                "licencia": "Public Domain (NASA)",
                "url": mp4_url,
                "pagina": f"https://images.nasa.gov/details/{urllib.parse.quote(str(nasa_id))}" if nasa_id else mp4_url,
            }
        )
        if len(out) >= limite:
            break
    return out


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
    try:
        data = _get_json(f"https://archive.org/advancedsearch.php?{params}")
    except Exception:
        return []
    docs = data.get("response", {}).get("docs", [])
    resultados: list[dict[str, Any]] = []
    for doc in docs:
        ident = doc.get("identifier")
        if not ident:
            continue
        creator = doc.get("creator") or "Internet Archive"
        if isinstance(creator, list):
            creator = ", ".join(str(c) for c in creator[:2])
        resultados.append(
            {
                "fuente": "Internet Archive",
                "id": ident,
                "titulo": doc.get("title") or ident,
                "autor": str(creator),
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
    try:
        data = _get_json(f"https://commons.wikimedia.org/w/api.php?{params}")
    except Exception:
        return []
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
        lic = _limpiar_html((ext.get("LicenseShortName") or {}).get("value") or "Wikimedia Commons")
        autor = _limpiar_html((ext.get("Artist") or {}).get("value") or "Wikimedia Commons")
        out.append(
            {
                "fuente": "Wikimedia Commons",
                "id": page.get("title"),
                "titulo": page.get("title"),
                "autor": autor or "Wikimedia Commons",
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
    try:
        data = _get_json(
            f"https://api.pexels.com/videos/search?{urllib.parse.urlencode(q)}",
            extra_headers={"Authorization": api_key},
        )
    except Exception:
        return []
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
                "licencia": "Pexels License (Free use)",
                "url": best.get("link"),
                "pagina": v.get("url"),
                "width": best.get("width"),
                "height": best.get("height"),
                "duracion_s": v.get("duration"),
            }
        )
    return out


def buscar_pixabay_videos(query: str, limite: int = 6) -> list[dict[str, Any]]:
    """Busca stock HD/4K en Pixabay Video API (requiere PIXABAY_API_KEY opcional)."""
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        return []
    params = urllib.parse.urlencode(
        {"key": api_key, "q": query.strip(), "per_page": max(3, min(20, int(limite))), "safesearch": "true"}
    )
    try:
        data = _get_json(f"https://pixabay.com/api/videos/?{params}")
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    for h in data.get("hits", []):
        vids = h.get("videos") or {}
        best = vids.get("large") or vids.get("medium") or vids.get("small") or {}
        if not best.get("url"):
            continue
        out.append(
            {
                "fuente": "Pixabay",
                "id": str(h.get("id")),
                "titulo": h.get("tags") or f"Pixabay #{h.get('id')}",
                "autor": h.get("user") or "Pixabay",
                "licencia": "Pixabay Content License (Free use)",
                "url": best.get("url"),
                "pagina": h.get("pageURL"),
                "width": best.get("width"),
                "height": best.get("height"),
                "duracion_s": h.get("duration"),
            }
        )
        if len(out) >= limite:
            break
    return out


def buscar_coverr_videos(query: str, limite: int = 6) -> list[dict[str, Any]]:
    """Busca clips cinematográficos en Coverr API (requiere COVERR_API_KEY opcional)."""
    api_key = os.environ.get("COVERR_API_KEY", "").strip()
    if not api_key:
        return []
    params = urllib.parse.urlencode({"query": query.strip(), "page_size": max(1, min(20, int(limite))), "urls": "true"})
    try:
        data = _get_json(f"https://api.coverr.co/videos?{params}", extra_headers={"Authorization": f"Bearer {api_key}"})
    except Exception:
        return []
    hits = data.get("hits") if isinstance(data, dict) else []
    out: list[dict[str, Any]] = []
    for v in hits or []:
        urls = v.get("urls") or {}
        mp4 = urls.get("mp4_download") or urls.get("mp4")
        if not mp4:
            continue
        out.append(
            {
                "fuente": "Coverr",
                "id": str(v.get("id") or ""),
                "titulo": v.get("title") or "Coverr clip",
                "autor": "Coverr",
                "licencia": "Coverr Free License",
                "url": mp4,
                "pagina": v.get("page_url") or mp4,
                "duracion_s": v.get("duration"),
            }
        )
        if len(out) >= limite:
            break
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


def construir_credito_corto(autor: str, fuente: str) -> str:
    """Genera texto compacto para crédito discreto abajo a la derecha (15-18 px, opacidad 0.55-0.65)."""
    a = _limpiar_html(autor)
    f = _limpiar_html(fuente)
    if a and f and a.lower() != f.lower():
        return f"Vídeo: {a} · {f}"
    return f"Vídeo: {a or f or 'Archivo libre'}"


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
    bajaya_url: str | None = BAJAYA_DEFAULT_URL,
    calidad: str = "1080p",
) -> Path:
    salida = salida.resolve()
    salida.parent.mkdir(parents=True, exist_ok=True)
    extra_meta: dict[str, Any] = {}
    motor_descarga = "http_directo"

    with tempfile.TemporaryDirectory(prefix="vid_real_", dir=str(salida.parent)) as td:
        bruto = Path(td) / "descarga.mp4"
        es_directa = _es_url_media_directa(url)

        if not es_directa:
            if bajaya_url and bajaya_disponible(bajaya_url):
                extra_meta = descargar_con_bajaya(url, bruto, bajaya_url=bajaya_url, calidad=calidad)
                motor_descarga = f"BajaYa ({bajaya_url})"
            else:
                extra_meta = descargar_con_ytdlp(url, bruto)
                motor_descarga = "yt-dlp local"
        else:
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

    autor_final = _limpiar_html(autor or extra_meta.get("autor") or fuente)
    fuente_final = fuente if fuente not in ("todas", "") else (
        "YouTube" if "youtu" in url.lower() else ("Mixkit" if "mixkit" in url.lower() else "Archivo verificado")
    )
    meta = salida.with_suffix(salida.suffix + ".json")
    meta.write_text(
        json.dumps(
            {
                "fuente": fuente_final,
                "autor": autor_final,
                "credito_corto": construir_credito_corto(autor_final, fuente_final),
                "titulo": extra_meta.get("titulo") or "",
                "licencia": licencia,
                "url_origen": url,
                "motor_descarga": motor_descarga,
                "fps": 30,
                "seek_exacto": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return salida


def estado_directorios(bajaya_url: str = BAJAYA_DEFAULT_URL) -> dict[str, Any]:
    bj = bajaya_disponible(bajaya_url)
    return {
        "bajaya_local": {
            "url": bajaya_url,
            "activo": bool(bj),
            "version": (bj or {}).get("version"),
            "ytdlp_version": (bj or {}).get("ytdlp_version"),
        },
        "ytdlp_respaldo": bool(_resolver_ytdlp()),
        "directorios": {
            "mixkit": {"activo": True, "requiere_api_key": False, "nota": "Stock HD moderno sin marca de agua"},
            "youtube": {"activo": bool(_resolver_ytdlp()), "requiere_api_key": False, "nota": "Búsqueda CC por defecto + descarga con BajaYa"},
            "wikimedia": {"activo": True, "requiere_api_key": False, "nota": "Vídeos libres CC0/CC-BY"},
            "nasa": {"activo": True, "requiere_api_key": False, "nota": "Vídeos HD/4K de dominio público NASA"},
            "archive": {"activo": True, "requiere_api_key": False, "nota": "Archivo histórico / dominio público"},
            "pexels": {"activo": bool(os.environ.get("PEXELS_API_KEY", "").strip()), "requiere_api_key": True, "env": "PEXELS_API_KEY"},
            "pixabay": {"activo": bool(os.environ.get("PIXABAY_API_KEY", "").strip()), "requiere_api_key": True, "env": "PIXABAY_API_KEY"},
            "coverr": {"activo": bool(os.environ.get("COVERR_API_KEY", "").strip()), "requiere_api_key": True, "env": "COVERR_API_KEY"},
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Buscador multi-directorio y descargador (BajaYa local + 8 bancos de vídeo) normalizado a 30fps."
    )
    ap.add_argument("--listar-directorios", action="store_true", help="Muestra estado de BajaYa local y los 8 directorios.")
    ap.add_argument("--buscar", default=None, help="Consulta en inglés o español para buscar vídeos reales.")
    ap.add_argument(
        "--fuente",
        choices=("todas", "mixkit", "youtube", "wikimedia", "nasa", "archive", "pexels", "pixabay", "coverr"),
        default="todas",
    )
    ap.add_argument("--orientacion", choices=("", "portrait", "landscape"), default="")
    ap.add_argument("--limite", type=int, default=6)
    ap.add_argument("--todo-youtube", action="store_true", help="En YouTube busca en todo el catálogo (por defecto solo Creative Commons).")
    ap.add_argument("--resolver-archive", default=None, help="Devuelve URL MP4 directa de un ID de Internet Archive.")
    ap.add_argument("--descargar", default=None, help="URL directa o enlace de YouTube/Vimeo/etc. a descargar y normalizar a 30fps MP4.")
    ap.add_argument("--salida", type=Path, default=None, help="Ruta MP4 destino para --descargar.")
    ap.add_argument("--autor", default="")
    ap.add_argument("--licencia", default="Public Domain / CC0 / Stock Libre")
    ap.add_argument("--inicio", type=float, default=0.0, help="Segundo inicial de recorte opcional.")
    ap.add_argument("--duracion", type=float, default=None, help="Duración máxima en segundos.")
    ap.add_argument("--con-audio", action="store_true", help="Conserva pista de audio del clip original.")
    ap.add_argument("--bajaya", default=BAJAYA_DEFAULT_URL, help=f"URL de BajaYa local (defecto: {BAJAYA_DEFAULT_URL}).")
    ap.add_argument("--sin-bajaya", action="store_true", help="Omite BajaYa y usa yt-dlp local para enlaces de plataforma.")
    ap.add_argument("--calidad", default="1080p", help="Calidad solicitada a BajaYa (defecto: 1080p).")
    args = ap.parse_args()

    bajaya = None if args.sin_bajaya else args.bajaya

    if args.listar_directorios:
        print(json.dumps(estado_directorios(args.bajaya), ensure_ascii=False, indent=2))
        return 0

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
            bajaya_url=bajaya,
            calidad=args.calidad,
        )
        print(f"[Video Real OK] {out} (+ {out.name}.json)")
        return 0

    if not args.buscar:
        raise SystemExit("Usa --buscar \"consulta\", --descargar URL --salida clip.mp4 o --listar-directorios")

    resultados: list[dict[str, Any]] = []
    if args.fuente in ("todas", "pexels"):
        resultados.extend(buscar_pexels_videos(args.buscar, limite=args.limite, orientacion=args.orientacion))
    if args.fuente in ("todas", "pixabay"):
        resultados.extend(buscar_pixabay_videos(args.buscar, limite=args.limite))
    if args.fuente in ("todas", "coverr"):
        resultados.extend(buscar_coverr_videos(args.buscar, limite=args.limite))
    if args.fuente in ("todas", "mixkit"):
        resultados.extend(buscar_mixkit_videos(args.buscar, limite=args.limite))
    if args.fuente in ("todas", "youtube"):
        resultados.extend(buscar_youtube_videos(args.buscar, limite=args.limite, solo_cc=not args.todo_youtube))
    if args.fuente in ("todas", "wikimedia"):
        resultados.extend(buscar_wikimedia_videos(args.buscar, limite=args.limite))
    if args.fuente in ("todas", "nasa"):
        resultados.extend(buscar_nasa_videos(args.buscar, limite=args.limite))
    if args.fuente in ("todas", "archive"):
        resultados.extend(buscar_archive_videos(args.buscar, limite=args.limite))

    print(json.dumps(resultados, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
