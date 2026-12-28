r"""
Limpieza Vocal Neuronal Open Source en GPU (audio-separator / UVR MDX-Net & VR Arch)
para la Fábrica de vídeo.
- Caché de modelos 100% local en herramientas/limpieza_voz/modelos/ (no ensucia %USERPROFILE%).
- Modos disponibles:
  * dereverb : Quita eco y reverberación de iglesias, auditorios o habitaciones vacías (UVR-De-Echo-De-Reverb).
  * vocals   : Aísla voz limpia eliminando música de fondo o ruido del público (Kim_Vocal_2).
  * denoise  : Elimina ruido constante de calle, aire acondicionado o micrófono (UVR-DeNoise).
  * predica  : Doble pasada pro (1. dereverb + 2. denoise) para dejar prédicas grabadas en vivo con sonido de cabina de estudio.

Uso (entorno GPU unificado con Qwen3-TTS, o directo con python):
  .\herramientas\qwen-tts\.venv\Scripts\python.exe .\herramientas\limpieza_voz\limpiar_voz_ia.py `
    --entrada ".\proyectos\mi_predica\voz_cruda.wav" `
    --modo dereverb `
    --salida ".\proyectos\mi_predica\voz_sin_eco.wav"
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL_DIR = HERE / "modelos"
MODEL_DIR.mkdir(parents=True, exist_ok=True)
os.environ["AUDIO_SEPARATOR_MODEL_DIR"] = str(MODEL_DIR)

if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
from _entorno import find_ffmpeg
from _gpu_guard import GuardiaTermica, TurnoGPU, liberar_vram

# Auto-delegación transparente al entorno GPU CUDA unificado (herramientas/qwen-tts/.venv)
UNIFIED_PY = HERE.parent / "qwen-tts" / ".venv" / "Scripts" / "python.exe"
try:
    from audio_separator.separator import Separator
except ImportError:
    if UNIFIED_PY.is_file() and Path(sys.executable).resolve() != UNIFIED_PY.resolve():
        raise SystemExit(subprocess.call([str(UNIFIED_PY), str(Path(__file__).resolve()), *sys.argv[1:]]))
    raise

MODELOS = {
    "dereverb": ("UVR-DeEcho-DeReverb.pth", "No Echo"),
    "vocals":   ("model_bs_roformer_ep_317_sdr_12.9755.ckpt", "Vocals"),
    "denoise":  ("UVR-DeNoise.pth", "No Noise"),
}


def pick_stem(files: list[str], keyword: str) -> Path:
    for f in files:
        if keyword.lower() in Path(f).name.lower():
            return Path(f)
    # Fallback al primer archivo que no sea Echo/Noise/Instrumental
    for f in files:
        n = Path(f).name.lower()
        if not any(bad in n for bad in ("(echo)", "(noise)", "(instrumental)", "(reverb)")):
            return Path(f)
    return Path(files[0])


def run_pass(src: Path, model_name: str, keyword: str, work_dir: Path) -> Path:
    sep = Separator(
        model_file_dir=str(MODEL_DIR),
        output_dir=str(work_dir),
        output_format="WAV",
        sample_rate=48000,
    )
    sep.load_model(model_filename=model_name)
    out_files = sep.separate(str(src))
    abs_files = [str(work_dir / f) if not Path(f).is_absolute() else f for f in out_files]
    chosen = pick_stem(abs_files, keyword)
    print(f"[Limpieza Voz IA] Modelo {model_name} -> seleccionado: {chosen.name}", flush=True)
    return chosen


def main():
    p = argparse.ArgumentParser(description="Limpieza vocal neuronal GPU open source (UVR / audio-separator).")
    p.add_argument("--entrada", required=True, help="Audio o video de entrada (.wav, .mp3, .mp4).")
    p.add_argument("--salida", required=True, help="WAV limpio 48kHz de salida.")
    p.add_argument("--modo", default="dereverb", choices=["dereverb", "vocals", "denoise", "predica"])
    args = p.parse_args()

    src = Path(args.entrada).resolve()
    dst = Path(args.salida).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg = find_ffmpeg()
    guardia = GuardiaTermica(etiqueta="uvr_voz")
    with TurnoGPU("uvr_voz"), tempfile.TemporaryDirectory(prefix="uvr_", dir=str(dst.parent)) as tmp:
        tmp_dir = Path(tmp)
        # Asegurar WAV 48kHz estéreo limpio de entrada (acepta MP4 directo también)
        in_wav = tmp_dir / "entrada_48k.wav"
        subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-vn", "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "2", str(in_wav)],
            check=True,
        )

        guardia.revisar(forzar=True)
        if args.modo == "predica":
            (tmp_dir / "p1").mkdir(exist_ok=True)
            step1 = run_pass(in_wav, *MODELOS["dereverb"], tmp_dir / "p1")
            liberar_vram()
            guardia.revisar(forzar=True)
            (tmp_dir / "p2").mkdir(exist_ok=True)
            final_stem = run_pass(step1, *MODELOS["denoise"], tmp_dir / "p2")
        else:
            (tmp_dir / "p1").mkdir(exist_ok=True)
            final_stem = run_pass(in_wav, *MODELOS[args.modo], tmp_dir / "p1")

        shutil.copy2(final_stem, dst)
        liberar_vram()
    print(f"[OK] Audio limpio guardado en: {dst}")


if __name__ == "__main__":
    main()
