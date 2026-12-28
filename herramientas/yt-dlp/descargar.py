r"""
Wrapper limpio sobre yt-dlp open source para el estudio local.
Descarga videos en máxima calidad MP4 (1080p/4K) o solo audio WAV 48kHz usando FFmpeg local.
Uso:
  python herramientas/yt-dlp/descargar.py <URL> --salida-dir ".\proyectos\mi_video"
  python herramientas/yt-dlp/descargar.py <URL> --solo-audio --salida-dir ".\proyectos\mi_video"
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def resolver_ytdlp() -> str:
    local = HERE / "yt-dlp.exe"
    if local.is_file():
        return str(local)
    en_path = shutil.which("yt-dlp")
    if en_path:
        return en_path
    raise FileNotFoundError(
        "No se encontró yt-dlp en herramientas/yt-dlp/yt-dlp.exe ni en PATH. "
        "Instálalo con: winget install -e --id yt-dlp.yt-dlp (o pip install yt-dlp)."
    )


def main():
    p = argparse.ArgumentParser(description="Descarga videos o audios con yt-dlp open source.")
    p.add_argument("url", help="URL de YouTube, TikTok, Instagram, etc.")
    p.add_argument("--salida-dir", default=".", help="Carpeta destino.")
    p.add_argument("--solo-audio", action="store_true", help="Extraer solo WAV 48kHz.")
    p.add_argument("--max-altura", type=int, default=1080, help="Altura máxima de video (1080 o 2160).")
    args = p.parse_args()

    ytdlp = resolver_ytdlp()
    out_dir = Path(args.salida_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    tmpl = str(out_dir / "%(title).80B [%(id)s].%(ext)s")

    if args.solo_audio:
        cmd = [
            ytdlp, "--no-playlist", "-x", "--audio-format", "wav",
            "--postprocessor-args", "ffmpeg:-ar 48000",
            "-o", tmpl, args.url,
        ]
    else:
        fmt = f"bv*[height<={args.max_altura}][ext=mp4]+ba[ext=m4a]/bv*[height<={args.max_altura}]+ba/b[height<={args.max_altura}]/b"
        cmd = [
            ytdlp, "--no-playlist", "-f", fmt, "--merge-output-format", "mp4",
            "-o", tmpl, args.url,
        ]

    print("[yt-dlp] Ejecutando:", " ".join(cmd), flush=True)
    res = subprocess.run(cmd)
    sys.exit(res.returncode)


if __name__ == "__main__":
    main()
