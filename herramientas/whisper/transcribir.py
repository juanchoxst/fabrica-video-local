import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

BASE_DIR = Path(__file__).resolve().parent
MODELS_DIR = BASE_DIR / "modelos_hf"
if not MODELS_DIR.exists():
    MODELS_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "FabricaVideo/modelos" / BASE_DIR.name
os.environ["HF_HOME"] = str(MODELS_DIR)
os.environ["HUGGINGFACE_HUB_CACHE"] = str(MODELS_DIR / "hub")
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

# Registrar DLLs de NVIDIA/CUDA instaladas dentro del .venv (Windows: nvidia/* o torch/lib)
SITE_PACKAGES = Path(sys.prefix) / "Lib" / "site-packages"
for rel in ("nvidia/cublas/bin", "nvidia/cudnn/bin", "torch/lib"):
    dll_dir = SITE_PACKAGES / rel
    if dll_dir.exists():
        os.environ["PATH"] = str(dll_dir) + os.pathsep + os.environ.get("PATH", "")
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(str(dll_dir))

from faster_whisper import WhisperModel

if str(BASE_DIR.parent) not in sys.path:
    sys.path.insert(0, str(BASE_DIR.parent))
from _entorno import find_ffmpeg


def load_audio_ffmpeg(path: Path, sample_rate: int = 16000) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    cmd = [
        ffmpeg,
        "-nostdin",
        "-threads", "0",
        "-i", str(path),
        "-f", "s16le",
        "-ac", "1",
        "-acodec", "pcm_s16le",
        "-ar", str(sample_rate),
        "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg falló al decodificar {path}: {proc.stderr.decode(errors='ignore')}")
    return np.frombuffer(proc.stdout, np.int16).flatten().astype(np.float32) / 32768.0


def format_srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    hours = ms // 3_600_000
    ms %= 3_600_000
    minutes = ms // 60_000
    ms %= 60_000
    secs = ms // 1000
    ms %= 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def main():
    parser = argparse.ArgumentParser(
        description="Transcribe audio o video a .srt, .txt y .json (palabra por palabra) con Faster-Whisper en GPU."
    )
    parser.add_argument("entrada", help="Ruta al archivo de audio o video (.wav, .mp3, .mp4, .ogg, .m4a, etc.).")
    parser.add_argument(
        "--modelo",
        default="large-v3-turbo",
        help="Modelo Whisper: tiny, base, small, medium, large-v3-turbo, large-v3 (por defecto: large-v3-turbo).",
    )
    parser.add_argument("--idioma", default="es", help="Código de idioma (por defecto: es; usa 'auto' para detectar).")
    parser.add_argument("--salida-dir", help="Carpeta de salida (por defecto: la misma del archivo de entrada).")
    parser.add_argument("--device", default="cuda", choices=["cuda", "cpu"], help="Dispositivo (por defecto: cuda).")
    parser.add_argument("--compute-type", default="float16", help="Precisión: float16, int8_float16, int8.")
    args = parser.parse_args()

    input_path = Path(args.entrada).resolve()
    if not input_path.exists():
        print(f"Error: No se encontró el archivo {input_path}", file=sys.stderr)
        sys.exit(1)

    out_dir = Path(args.salida_dir).resolve() if args.salida_dir else input_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = input_path.stem

    compute_type = args.compute_type if args.device == "cuda" else "int8"
    print(f"[Whisper] Cargando modelo '{args.modelo}' en {args.device} ({compute_type})...")
    print(f"[Whisper] Caché local de modelos: {MODELS_DIR}")

    model = WhisperModel(args.modelo, device=args.device, compute_type=compute_type)
    language = None if args.idioma == "auto" else args.idioma
    audio_array = load_audio_ffmpeg(input_path, sample_rate=16000)

    segments_gen, info = model.transcribe(
        audio_array,
        language=language,
        beam_size=5,
        vad_filter=True,
        word_timestamps=True,
    )

    print(f"[Whisper] Idioma detectado: {info.language} (probabilidad: {info.language_probability:.2f})")

    srt_lines = []
    txt_parts = []
    words_data = []

    for idx, seg in enumerate(segments_gen, start=1):
        text = seg.text.strip()
        txt_parts.append(text)
        srt_lines.append(f"{idx}\n{format_srt_time(seg.start)} --> {format_srt_time(seg.end)}\n{text}\n")
        if seg.words:
            for w in seg.words:
                words_data.append(
                    {
                        "word": w.word,
                        "start": round(w.start, 3),
                        "end": round(w.end, 3),
                        "probability": round(w.probability, 3),
                    }
                )

    srt_path = out_dir / f"{stem}.srt"
    txt_path = out_dir / f"{stem}.txt"
    json_path = out_dir / f"{stem}_palabras.json"

    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
    txt_path.write_text(" ".join(txt_parts).strip() + "\n", encoding="utf-8")
    json_path.write_text(json.dumps(words_data, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[Whisper] Listo:")
    print(f"  - Subtítulos SRT (DaVinci/YouTube):  {srt_path}")
    print(f"  - Texto plano:                       {txt_path}")
    print(f"  - Palabra por palabra (HyperFrames): {json_path}")


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from registro import ejecutar, anotar
    sys.exit(ejecutar("transcripcion",main))
