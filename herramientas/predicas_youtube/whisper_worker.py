"""Worker aislado de Faster-Whisper (se ejecuta en subproceso para liberar 100 % la VRAM al salir)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import wave
from typing import Any


def _configurar_entorno_cuda() -> None:
    herr_dir = Path(__file__).resolve().parents[1]
    models_dir = herr_dir / "whisper" / "modelos_hf"
    if not models_dir.exists():
        models_dir = (
            Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
            / "FabricaVideo"
            / "modelos"
            / "whisper"
        )
    os.environ.setdefault("HF_HOME", str(models_dir))
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(models_dir / "hub"))
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

    site_packages = Path(sys.prefix) / "Lib" / "site-packages"
    for rel in ("nvidia/cublas/bin", "nvidia/cudnn/bin", "torch/lib"):
        dll_dir = site_packages / rel
        if dll_dir.exists():
            os.environ["PATH"] = str(dll_dir) + os.pathsep + os.environ.get("PATH", "")
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(str(dll_dir))


def _leer_wav_float32(ruta_wav: Path):
    import numpy as np

    with wave.open(str(ruta_wav), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def main() -> int:
    parser = argparse.ArgumentParser(description="Transcribe ventanas cortas de audio con Faster-Whisper.")
    parser.add_argument("--manifiesto", required=True, help="JSON con lista de ventanas WAV a transcribir.")
    parser.add_argument("--salida", required=True, help="Ruta del JSON de salida.")
    parser.add_argument("--modelo", default="large-v3-turbo")
    parser.add_argument("--idioma", default="es")
    parser.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    parser.add_argument("--compute-type", default="int8_float16")
    parser.add_argument("--beam-size", type=int, default=1)
    args = parser.parse_args()

    _configurar_entorno_cuda()

    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError as exc:
        print(f"Falta faster-whisper en este intérprete: {exc}", file=sys.stderr)
        return 2

    device = args.device
    compute_type = args.compute_type
    if device == "auto":
        try:
            import ctranslate2  # type: ignore

            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            device = "cpu"
    if device == "cpu":
        compute_type = "int8"

    manifiesto = json.loads(Path(args.manifiesto).read_text(encoding="utf-8"))
    model = WhisperModel(args.modelo, device=device, compute_type=compute_type)
    idioma = None if args.idioma == "auto" else args.idioma

    salida: dict[str, Any] = {
        "device": device,
        "modelo": args.modelo,
        "ventanas": {},
    }

    for item in manifiesto.get("ventanas", []):
        clave = str(item["clave"])
        ruta_wav = Path(item["ruta"])
        offset_s = float(item.get("offset_s", 0.0))
        if not ruta_wav.is_file():
            salida["ventanas"][clave] = []
            continue
        audio_arr = _leer_wav_float32(ruta_wav)
        if audio_arr.size == 0:
            salida["ventanas"][clave] = []
            continue
        segs_gen, _info = model.transcribe(
            audio_arr,
            language=idioma,
            beam_size=max(1, int(args.beam_size)),
            vad_filter=True,
            word_timestamps=False,
        )
        segmentos = []
        for seg in segs_gen:
            txt = (seg.text or "").strip()
            if not txt:
                continue
            segmentos.append(
                {
                    "start": round(offset_s + float(seg.start), 2),
                    "end": round(offset_s + float(seg.end), 2),
                    "text": txt,
                }
            )
        salida["ventanas"][clave] = segmentos

    Path(args.salida).write_text(json.dumps(salida, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
