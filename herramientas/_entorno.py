"""Utilidades compartidas de entorno local para los scripts del estudio.

Centraliza la detección de FFmpeg/FFprobe, inspección de medios (`probe_video`),
entornos Python especializados (OpenCV/Visión, CUDA unificado Qwen/Whisper/RVM/SAM2/UVR)
y Blender (`bpy`) para evitar código duplicado en múltiples scripts.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def find_ffmpeg() -> str:
    """Devuelve la ruta de ffmpeg.exe desde PATH o instalación WinGet."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        pkg_root = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
        if pkg_root.exists():
            matches = list(pkg_root.glob("Gyan.FFmpeg*/**/ffmpeg.exe"))
            if matches:
                return str(matches[0])
    raise FileNotFoundError("No se encontró ffmpeg.exe en PATH ni en WinGet.")


def find_ffprobe() -> str:
    """Devuelve la ruta de ffprobe.exe desde PATH, hermano de ffmpeg o WinGet."""
    try:
        ff = Path(find_ffmpeg())
        hermano = ff.with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if os.path.isfile(str(hermano)):
            return str(hermano)
    except Exception:
        pass
    exe = shutil.which("ffprobe")
    if exe:
        return exe
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        pkg_root = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
        if os.path.isdir(str(pkg_root)):
            matches = list(pkg_root.glob("Gyan.FFmpeg*/**/ffprobe.exe"))
            if matches:
                return str(matches[0])
    raise FileNotFoundError("No se encontró ffprobe.exe en PATH ni en WinGet.")


def _parse_rate(rate_str: str | None, default: float = 30.0) -> float:
    txt = str(rate_str or "").strip()
    if not txt or txt == "0/0":
        return default
    if "/" in txt:
        a, b = txt.split("/", 1)
        try:
            den = float(b)
            return float(a) / den if den > 0 else default
        except ValueError:
            return default
    try:
        val = float(txt)
        return val if val > 0 else default
    except ValueError:
        return default


def probe_media(ruta: str | Path) -> dict[str, Any]:
    """Inspecciona un archivo multimedia con ffprobe devolviendo metadatos normalizados."""
    ffprobe = find_ffprobe()
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,pix_fmt,sample_rate,channels,duration",
            "-of",
            "json",
            str(ruta),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        check=True,
    )
    info = json.loads(proc.stdout or "{}")
    streams = info.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = info.get("format") or {}

    dur = 0.0
    for cand in (
        fmt.get("duration"),
        (v_stream or {}).get("duration"),
        (a_stream or {}).get("duration"),
    ):
        try:
            if cand is not None and float(cand) > 0:
                dur = float(cand)
                break
        except (TypeError, ValueError):
            continue

    fps = 30.0
    if v_stream:
        fps = _parse_rate(v_stream.get("avg_frame_rate"), 0.0) or _parse_rate(
            v_stream.get("r_frame_rate"), 30.0
        )

    return {
        "has_video": v_stream is not None,
        "has_audio": a_stream is not None,
        "width": int(v_stream.get("width", 0)) if v_stream else 0,
        "height": int(v_stream.get("height", 0)) if v_stream else 0,
        "fps": round(fps, 4),
        "r_frame_rate": str((v_stream or {}).get("r_frame_rate") or ""),
        "pix_fmt": str((v_stream or {}).get("pix_fmt") or ""),
        "video_codec": str((v_stream or {}).get("codec_name") or ""),
        "sample_rate": int(a_stream.get("sample_rate", 0)) if (a_stream and a_stream.get("sample_rate")) else 0,
        "channels": int(a_stream.get("channels", 0)) if (a_stream and a_stream.get("channels")) else 0,
        "duration": round(dur, 4),
        "size_bytes": int(fmt.get("size", 0) or 0),
    }


def buscar_python_vision(root: Path = ROOT) -> Path | None:
    """Localiza el Python con OpenCV/NumPy (prioridad local, fallback runtime-v1)."""
    candidatos = [
        root / "herramientas" / "vision_env" / "Scripts" / "python.exe",
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "FabricaVideo"
        / "runtime-v1"
        / "vision"
        / "Scripts"
        / "python.exe",
    ]
    for cand in candidatos:
        if cand.is_file():
            return cand
    return None


def buscar_python_cuda(root: Path = ROOT) -> Path | None:
    """Localiza el Python CUDA unificado (Qwen3-TTS, Faster-Whisper, RVM, SAM 2.1, UVR)."""
    candidatos = [
        root / "herramientas" / "qwen-tts" / ".venv" / "Scripts" / "python.exe",
        root / "herramientas" / "whisper" / ".venv" / "Scripts" / "python.exe",
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "FabricaVideo"
        / "runtime-v1"
        / "voz"
        / "Scripts"
        / "python.exe",
    ]
    for cand in candidatos:
        if cand.is_file():
            return cand
    return None


def buscar_python_predicas(root: Path = ROOT) -> Path | None:
    """Localiza el Python ligero del pipeline de prédicas (NumPy + YouTube Data API v3)."""
    candidatos = [
        root / "herramientas" / "predicas_youtube" / ".venv" / "Scripts" / "python.exe",
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "FabricaVideo"
        / "runtime-v1"
        / "predicas"
        / "Scripts"
        / "python.exe",
    ]
    for cand in candidatos:
        if cand.is_file():
            return cand
    return None


def asegurar_cv2_en_cli(script_file: str | Path, root: Path = ROOT) -> None:
    """Si falta cv2/numpy en el Python actual, re-ejecuta el script en vision_env."""
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except ImportError:
        vpy = buscar_python_vision(root)
        if vpy and Path(sys.executable).resolve() != vpy.resolve():
            raise SystemExit(
                subprocess.call([str(vpy), str(Path(script_file).resolve()), *sys.argv[1:]])
            )
        raise


def require_bpy() -> Any:
    """Importa bpy cuando el script corre dentro de Blender."""
    try:
        import bpy  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Este módulo requiere ejecutarse dentro de Blender (`blender --background --python ...`)."
        ) from exc
    return bpy
