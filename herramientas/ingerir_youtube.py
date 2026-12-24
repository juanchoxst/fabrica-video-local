"""Ingesta ultrarrápida de transcripción y metadatos de YouTube (sin descargar vídeo).

Absorbe lo mejor de `ingest-youtube` adaptado al estudio local:
  - Usa `herramientas/yt-dlp/yt-dlp.exe` local (o `yt-dlp` en PATH).
  - Descarga únicamente subtítulos VTT (manuales prioritarios, o automáticos) + JSON de metadatos.
  - Limpia timestamps, etiquetas `<c>` y líneas duplicadas típicas del VTT de YouTube.
  - Genera un Markdown limpio con frontmatter YAML y metadatos verificables para investigación
    de guiones y estudio de referencias. Si el vídeo no tiene subtítulos, indica el comando exacto
    de fallback local con Whisper CUDA + `qa_referencia.py decupar`.

Uso:
  python herramientas/ingerir_youtube.py "https://www.youtube.com/watch?v=ID" --salida-dir proyectos/P/referencias
  python herramientas/ingerir_youtube.py "URL" --lang es,en
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from html import unescape
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent


def localizar_ytdlp() -> Path:
    local = BASE / "yt-dlp" / "yt-dlp.exe"
    if local.is_file():
        return local
    en_path = shutil.which("yt-dlp")
    if en_path:
        return Path(en_path)
    raise FileNotFoundError("No se encontró yt-dlp en herramientas/yt-dlp/yt-dlp.exe ni en PATH.")


def validar_url_youtube(url: str) -> str:
    limpia = url.strip()
    parsed = urlparse(limpia)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("La URL debe comenzar por http:// o https://")
    host = (parsed.hostname or "").lower()
    permitidos = ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com")
    if host not in permitidos:
        raise ValueError(f"Dominio no reconocido como YouTube: {host}")
    return limpia


def limpiar_vtt(texto_vtt: str) -> str:
    """Elimina cabeceras WebVTT, tiempos, etiquetas inline y líneas repetidas consecutivas."""
    lineas_limpias: list[str] = []
    ultima = ""
    for raw in texto_vtt.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        if "-->" in line or re.fullmatch(r"\d+", line):
            continue
        # Elimina etiquetas inline <00:00:01.000><c>...</c>
        sin_tags = re.sub(r"<[^>]+>", "", line)
        sin_tags = unescape(sin_tags).strip()
        sin_tags = re.sub(r"\s+", " ", sin_tags)
        if not sin_tags or sin_tags == ultima:
            continue
        # Evita duplicación progresiva típica de subtítulos automáticos de YouTube
        if ultima and sin_tags.startswith(ultima):
            if lineas_limpias:
                lineas_limpias[-1] = sin_tags
            else:
                lineas_limpias.append(sin_tags)
        elif ultima and ultima.endswith(sin_tags):
            continue
        else:
            lineas_limpias.append(sin_tags)
        ultima = sin_tags

    # Agrupa en párrafos legibles cada ~4 frases o ~420 caracteres
    parrafos: list[str] = []
    actual: list[str] = []
    largo = 0
    for frag in lineas_limpias:
        actual.append(frag)
        largo += len(frag) + 1
        if largo >= 420 or frag.endswith((".", "?", "!")):
            if largo >= 240:
                parrafos.append(" ".join(actual))
                actual = []
                largo = 0
    if actual:
        parrafos.append(" ".join(actual))
    return "\n\n".join(parrafos)


def _slug(texto: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9]+", "-", texto.lower()).strip("-")
    return base[:64] or "video"


def ingerir_youtube(
    url: str,
    *,
    salida_dir: Path,
    langs: str = "es,en",
) -> dict[str, Any]:
    url_ok = validar_url_youtube(url)
    ytdlp = localizar_ytdlp()
    salida_dir = salida_dir.resolve()
    salida_dir.mkdir(parents=True, exist_ok=True)

    # 1. Metadatos sin descargar vídeo
    meta_proc = subprocess.run(
        [str(ytdlp), "--ignore-config", "--no-playlist", "--dump-single-json", "--skip-download", "--", url_ok],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=60,
    )
    if meta_proc.returncode != 0 or not meta_proc.stdout.strip():
        raise RuntimeError(f"No se pudieron obtener metadatos: {(meta_proc.stderr or meta_proc.stdout).strip()}")
    meta = json.loads(meta_proc.stdout)

    video_id = str(meta.get("id") or "sin_id")
    titulo = str(meta.get("title") or "Sin título")
    canal = str(meta.get("channel") or meta.get("uploader") or "Desconocido")
    duracion = int(meta.get("duration") or 0)
    fecha_raw = str(meta.get("upload_date") or "")
    fecha_iso = (
        f"{fecha_raw[:4]}-{fecha_raw[4:6]}-{fecha_raw[6:8]}"
        if len(fecha_raw) == 8 and fecha_raw.isdigit()
        else "desconocida"
    )

    # 2. Subtítulos VTT (manual primero, luego auto)
    texto_limpio = ""
    fuente_sub = "none"
    idioma_hallado = "none"
    with tempfile.TemporaryDirectory(prefix="yt_sub_") as tmpdir:
        tmp = Path(tmpdir)
        plantilla = str(tmp / "sub.%(ext)s")
        for modo, flag in (("manual", "--write-sub"), ("auto", "--write-auto-sub")):
            proc = subprocess.run(
                [
                    str(ytdlp),
                    "--ignore-config",
                    "--no-playlist",
                    "--skip-download",
                    flag,
                    "--sub-langs",
                    langs,
                    "--sub-format",
                    "vtt",
                    "-o",
                    plantilla,
                    "--",
                    url_ok,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=60,
            )
            vtts = sorted(tmp.glob("*.vtt"))
            if vtts:
                elegido = vtts[0]
                partes = elegido.name.split(".")
                idioma_hallado = partes[-2] if len(partes) >= 3 else langs.split(",")[0]
                texto_limpio = limpiar_vtt(elegido.read_text(encoding="utf-8", errors="ignore"))
                fuente_sub = modo
                break

    palabras = len(texto_limpio.split()) if texto_limpio else 0
    nombre_md = f"{fecha_iso}_{_slug(titulo)}_{video_id}.md"
    destino = salida_dir / nombre_md
    cuerpo = texto_limpio if texto_limpio else (
        "_Este vídeo no devolvió subtítulos VTT en YouTube._\n\n"
        "Fallback local GPU recomendado:\n"
        f"1. Descarga audio/vídeo con `herramientas/yt-dlp/yt-dlp.exe -f \"best[height<=720]\" \"{url_ok}\"`\n"
        "2. Transcribe con `herramientas/qwen-tts/.venv/Scripts/python.exe herramientas/whisper/transcribir.py <archivo> --modelo large-v3-turbo`\n"
        "3. Mide cortes/cámara con `herramientas/vision_env/Scripts/python.exe herramientas/qa_referencia.py decupar <video.mp4> --salida decupagem.csv`"
    )

    contenido_md = (
        "---\n"
        "tipo: referencia_youtube\n"
        f"video_id: {video_id}\n"
        f"url: {url_ok}\n"
        f"canal: {json.dumps(canal, ensure_ascii=False)}\n"
        f"titulo: {json.dumps(titulo, ensure_ascii=False)}\n"
        f"fecha_publicacion: {fecha_iso}\n"
        f"duracion_segundos: {duracion}\n"
        f"idioma_subtitulos: {idioma_hallado}\n"
        f"origen_subtitulos: {fuente_sub}\n"
        f"palabras: {palabras}\n"
        f"ingerido_utc: {datetime.now(timezone.utc).isoformat(timespec='seconds')}\n"
        "---\n\n"
        f"# {titulo}\n\n"
        f"**Canal:** {canal} · **Duración:** {duracion} s · **Subtítulos:** `{fuente_sub}` (`{idioma_hallado}`)\n\n"
        "> Nota: transcripción de referencia tratada exclusivamente como cita de investigación; verificar siempre en fuente primaria antes de guionizar.\n\n"
        f"{cuerpo}\n"
    )
    destino.write_text(contenido_md, encoding="utf-8")
    return {
        "ok": True,
        "archivo": str(destino),
        "video_id": video_id,
        "titulo": titulo,
        "canal": canal,
        "duracion_s": duracion,
        "origen_subtitulos": fuente_sub,
        "idioma": idioma_hallado,
        "palabras": palabras,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Ingesta rápida de subtítulos y metadatos de YouTube.")
    ap.add_argument("url", help="URL de YouTube (watch o youtu.be)")
    ap.add_argument("--salida-dir", required=True, type=Path, help="Carpeta destino para el Markdown.")
    ap.add_argument("--lang", default="es,en", help="Orden de idiomas preferidos (default: es,en).")
    args = ap.parse_args()

    res = ingerir_youtube(args.url, salida_dir=args.salida_dir, langs=args.lang)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
