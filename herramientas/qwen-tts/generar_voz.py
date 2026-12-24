import argparse
import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
WORKSPACE_DIR = BASE_DIR.parent.parent
MODELS_DIR = BASE_DIR / "modelos_hf"
if not MODELS_DIR.exists():
    MODELS_DIR=Path(os.environ["LOCALAPPDATA"])/"FabricaVideo/modelos"/BASE_DIR.name
VOICE_BANK_PATH = WORKSPACE_DIR / "recursos" / "voces_referencia" / "banco_voces.json"

os.environ["HF_HOME"] = str(MODELS_DIR)
os.environ["HUGGINGFACE_HUB_CACHE"] = str(MODELS_DIR / "hub")
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

import numpy as np
import soundfile as sf
from sox_local import configurar
configurar()
import torch
from qwen_tts import Qwen3TTSModel


MODEL_MAP = {
    "custom": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
    "design": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
    "clone": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
}


def load_voice_profile(profile_name: str):
    if not VOICE_BANK_PATH.exists():
        raise FileNotFoundError(f"No se encontró el banco de voces en {VOICE_BANK_PATH}")
    bank = json.loads(VOICE_BANK_PATH.read_text(encoding="utf-8"))
    if profile_name not in bank:
        disponibles = ", ".join(bank.keys())
        raise ValueError(f"Perfil '{profile_name}' no existe. Disponibles: {disponibles}")
    entry = bank[profile_name]
    ref_audio = VOICE_BANK_PATH.parent / entry["archivo"]
    if not ref_audio.exists():
        raise FileNotFoundError(f"No existe el audio de referencia: {ref_audio}")
    return str(ref_audio), entry["ref_text"]


def main():
    parser = argparse.ArgumentParser(
        description="Genera voces en español usando Qwen3-TTS local en GPU."
    )
    parser.add_argument("--modo", choices=["custom", "design", "clone"], default="clone")
    parser.add_argument(
        "--perfil",
        help="Perfil guardado en recursos/voces_referencia/banco_voces.json (narrador, energico, documental, cercano). Activa modo clone automáticamente.",
    )
    parser.add_argument("--texto", required=True, help="Texto a locutar.")
    parser.add_argument("--salida", required=True, help="Ruta del archivo .wav de salida.")
    parser.add_argument("--idioma", default="Spanish", help="Idioma (por defecto: Spanish).")
    parser.add_argument(
        "--instruccion",
        default="Voz masculina cálida, clara y enérgica de narrador profesional en español.",
        help="Descripción de voz (modo design) o emoción/estilo (modo custom).",
    )
    parser.add_argument(
        "--speaker",
        default="Ryan",
        help="Locutor predefinido (solo para modo custom).",
    )
    parser.add_argument("--ref-audio", help="Audio de referencia manual (solo modo clone).")
    parser.add_argument("--ref-texto", help="Transcripción exacta del audio de referencia (solo modo clone).")
    parser.add_argument(
        "--pausa-final",
        type=float,
        default=0.45,
        help="Segundos de silencio natural al final para evitar corte brusco (por defecto: 0.45).",
    )
    args = parser.parse_args()

    modo = "clone" if args.perfil else args.modo
    ref_audio = args.ref_audio
    ref_text = args.ref_texto

    if args.perfil:
        ref_audio, ref_text = load_voice_profile(args.perfil)

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
    model_id = MODEL_MAP[modo]
    repo_dir = MODELS_DIR / "hub" / f"models--{model_id.replace('/', '--')}" / "snapshots"
    if repo_dir.exists():
        snaps = [p for p in repo_dir.iterdir() if p.is_dir()]
        model_source = str(sorted(snaps)[-1]) if snaps else model_id
    else:
        model_source = model_id

    print(f"[Qwen3-TTS] Cargando {model_source} en {device} ({dtype})...")
    print(f"[Qwen3-TTS] Carpeta de caché local: {MODELS_DIR}")

    model = Qwen3TTSModel.from_pretrained(
        model_source,
        device_map=device,
        dtype=dtype,
    )

    if modo == "design":
        wavs, sr = model.generate_voice_design(
            text=args.texto,
            language=args.idioma,
            instruct=args.instruccion,
        )
    elif modo == "custom":
        wavs, sr = model.generate_custom_voice(
            text=args.texto,
            language=args.idioma,
            speaker=args.speaker,
            instruct=args.instruccion,
        )
    else:
        if not ref_audio or not ref_text:
            raise ValueError("En modo 'clone' debes pasar --perfil o bien --ref-audio y --ref-texto.")
        wavs, sr = model.generate_voice_clone(
            text=args.texto,
            language=args.idioma,
            ref_audio=ref_audio,
            ref_text=ref_text,
        )

    audio = np.asarray(wavs[0], dtype=np.float32)
    # Suavizado natural al inicio/final + cola de silencio para evitar corte brusco de Qwen3-TTS
    fade_in = min(int(sr * 0.015), len(audio) // 4)
    fade_out = min(int(sr * 0.050), len(audio) // 4)
    if fade_in > 0:
        audio[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
    if fade_out > 0:
        audio[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)
    if args.pausa_final > 0:
        tail = np.zeros(int(sr * args.pausa_final), dtype=np.float32)
        audio = np.concatenate([audio, tail])

    out_path = Path(args.salida)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_path), audio, sr)
    print(f"[Qwen3-TTS] Audio generado con éxito: {out_path}")


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from registro import ejecutar, anotar
    sys.exit(ejecutar("voz",main))
