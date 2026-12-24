"""Utilidades compartidas de entorno local para los scripts del estudio.

Centraliza la detección de FFmpeg, entornos Python especializados (OpenCV/Visión,
CUDA unificado Qwen/Whisper/RVM/SAM2/UVR) y Blender (`bpy`) para evitar código
duplicado en múltiples scripts.
"""

from __future__ import annotations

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
