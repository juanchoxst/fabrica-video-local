import argparse
import hashlib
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


def resolve_model_source(model_id: str) -> str:
    repo_dir = MODELS_DIR / "hub" / f"models--{model_id.replace('/', '--')}" / "snapshots"
    if repo_dir.exists():
        snaps = [p for p in repo_dir.iterdir() if p.is_dir()]
        if snaps:
            return str(sorted(snaps)[-1])
    return model_id


def smooth_clip(wav: np.ndarray, sr: int, fade_in_s: float = 0.015, fade_out_s: float = 0.055) -> np.ndarray:
    audio = np.asarray(wav, dtype=np.float32).copy()
    fi = min(int(sr * fade_in_s), len(audio) // 4)
    fo = min(int(sr * fade_out_s), len(audio) // 4)
    if fi > 0:
        audio[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 0:
        audio[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    return audio


def block_hash(texto: str, perfil: str, idioma: str, ref_archivo: str, ref_text: str) -> str:
    payload = json.dumps(
        {
            "texto": texto.strip(),
            "perfil": perfil,
            "idioma": idioma,
            "ref_archivo": ref_archivo,
            "ref_text": ref_text,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def generar_pausa_natural(sr: int, segundos: float, piso_db: float = -68.0, seed: int = 17) -> np.ndarray:
    """Genera una pausa con piso de sala casi inaudible (evita cortes digitales muertos a 0.0)."""
    n = int(sr * max(0.0, float(segundos)))
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    if piso_db <= -100.0:
        return np.zeros(n, dtype=np.float32)
    rng = np.random.default_rng(int(seed))
    amp = float(10.0 ** (piso_db / 20.0))
    ruido = rng.standard_normal(n).astype(np.float32)
    # Suavizado paso-bajo simple para timbre cálido de habitación (sin hiss agudo)
    if n >= 5:
        kernel = np.array([0.1, 0.2, 0.4, 0.2, 0.1], dtype=np.float32)
        ruido = np.convolve(ruido, kernel, mode="same").astype(np.float32)
    return ruido * amp


def detectar_perfiles_duplicados(plan: list[dict]) -> list[str]:
    """Detecta si el guion pide distintos perfiles vocales que apuntan al mismo audio de referencia."""
    por_archivo: dict[str, set[str]] = {}
    for item in plan:
        ref = str(Path(item["ref_audio"]).resolve())
        por_archivo.setdefault(ref, set()).add(item["perfil"])
    avisos = []
    for ref, perfiles in por_archivo.items():
        if len(perfiles) > 1:
            lista = ", ".join(sorted(perfiles))
            avisos.append(
                f"Los perfiles ({lista}) usan el MISMO audio de referencia ({Path(ref).name}). "
                "La voz sonará monótona; graba muestras separadas (ver recursos/voces_referencia/GUIA_GRABAR_MI_VOZ.md) "
                "o graba tu voz real con audio_humano_pro.py."
            )
    return avisos


def main():
    parser = argparse.ArgumentParser(
        description="Locuta un guion JSON multi-bloque con caché selectiva por hash (solo sintetiza bloques modificados)."
    )
    parser.add_argument("--guion", required=True, help="Ruta al archivo guion.json.")
    parser.add_argument("--salida", required=True, help="Ruta del .wav final unido.")
    parser.add_argument("--idioma", default="Spanish", help="Idioma (por defecto: Spanish).")
    parser.add_argument(
        "--guardar-bloques",
        action="store_true",
        help="Guarda también copias numeradas 01_perfil.wav en 'bloques_voz/'.",
    )
    parser.add_argument(
        "--forzar",
        action="store_true",
        help="Ignora la caché y regenera todos los bloques.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Informa qué bloques se reutilizarían y cuáles se regenerarían, sin cargar GPU ni escribir audio.",
    )
    parser.add_argument("--banco", type=Path, help="Banco autorizado para el proyecto. Por defecto busca banco_voces.json junto al guion.")
    parser.add_argument("--piso-sala-db", type=float, default=-68.0, help="Nivel del piso de sala en pausas en dB (defecto -68; usar -120 para silencio digital puro).")
    args = parser.parse_args()

    guion_path = Path(args.guion).resolve()
    bloques = json.loads(guion_path.read_text(encoding="utf-8-sig"))
    banco = (args.banco or guion_path.with_name("banco_voces.json")).resolve()
    if not banco.exists():
        parser.error("Indica --banco con la ruta del banco de voces autorizado para este proyecto")
    bank = json.loads(banco.read_text(encoding="utf-8-sig"))

    out_path = Path(args.salida).resolve()
    clips_dir = out_path.parent / "bloques_voz"
    cache_index_path = clips_dir / "cache_voz.json"

    plan = []
    pendientes = 0
    reutilizados = 0

    for idx, bloque in enumerate(bloques, start=1):
        perfil = bloque.get("perfil", "narrador")
        texto = bloque["texto"].strip()
        pausa = float(bloque.get("pausa", 0.32))

        if perfil not in bank:
            raise ValueError(f"Bloque {idx}: perfil '{perfil}' no existe en {banco}")

        ref_archivo = bank[perfil]["archivo"]
        ref_text = bank[perfil]["ref_text"]
        referencia=(banco.parent / ref_archivo).resolve()
        if not referencia.is_file():raise FileNotFoundError(referencia)
        clave=hashlib.sha256(referencia.read_bytes()).hexdigest()
        legacy=banco.with_name("referencias_legacy.json")
        if banco==VOICE_BANK_PATH.resolve() and legacy.is_file() and json.loads(legacy.read_text(encoding="utf-8")).get(ref_archivo)==clave:
            clave=ref_archivo
        b_hash = block_hash(texto, perfil, args.idioma, clave, ref_text)
        cache_wav = clips_dir / f"cache_{b_hash}.wav"
        hit = (not args.forzar) and cache_wav.exists() and cache_wav.stat().st_size > 44
        if hit:
            reutilizados += 1
        else:
            pendientes += 1

        plan.append(
            {
                "idx": idx,
                "id": bloque.get("id", f"B{idx:02d}"),
                "perfil": perfil,
                "texto": texto,
                "pausa": pausa,
                "visual": bloque.get("visual", ""),
                "ref_audio": str(banco.parent / ref_archivo),
                "ref_text": ref_text,
                "hash": b_hash,
                "cache_wav": cache_wav,
                "hit": hit,
            }
        )

    print(
        f"[Qwen3-TTS Caché] Bloques totales: {len(plan)} | "
        f"REUTILIZADOS: {reutilizados} | REGENERAR: {pendientes}"
    )
    for item in plan:
        estado = "REUTILIZAR" if item["hit"] else "REGENERAR "
        print(f"  - [{item['id']}] {estado} ({item['perfil']}, {item['hash'][:8]}) {item['texto'][:58]}")

    for aviso in detectar_perfiles_duplicados(plan):
        print(f"[AVISO VOZ MONÓTONA] {aviso}")

    if args.dry_run:
        print("[Qwen3-TTS] Dry-run completado (0 GPU usada, sin escritura).")
        return

    if __name__=="__main__":anotar(bloques=len(plan),reutilizados=reutilizados,pendientes=pendientes)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    clips_dir.mkdir(parents=True, exist_ok=True)

    model = None
    if pendientes > 0:
        from sox_local import configurar
        configurar()
        import torch
        from qwen_tts import Qwen3TTSModel

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        dtype = torch.bfloat16 if torch.cuda.is_available() else torch.float32
        model_id = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
        model_source = resolve_model_source(model_id)
        print(f"[Qwen3-TTS] Cargando {model_source} en {device} ({dtype}) solo para {pendientes} bloque(s)...")
        model = Qwen3TTSModel.from_pretrained(model_source, device_map=device, dtype=dtype)
    else:
        print("[Qwen3-TTS] 100 % acierto de caché: ensamblando sin cargar modelo en GPU.")

    full_audio = []
    manifest = []
    cache_index = {}
    if cache_index_path.exists():
        try:
            cache_index = json.loads(cache_index_path.read_text(encoding="utf-8"))
        except Exception:
            cache_index = {}

    cursor_s = 0.0
    sample_rate = None

    for item in plan:
        if item["hit"]:
            clip, sr = sf.read(str(item["cache_wav"]), dtype="float32")
            if clip.ndim > 1:
                clip = clip.mean(axis=1)
        else:
            print(f"[Bloque {item['idx']}/{len(plan)}] Sintetizando ({item['perfil']}): {item['texto'][:70]}...")
            wavs, sr = model.generate_voice_clone(
                text=item["texto"],
                language=args.idioma,
                ref_audio=item["ref_audio"],
                ref_text=item["ref_text"],
            )
            clip = smooth_clip(wavs[0], sr)
            sf.write(str(item["cache_wav"]), clip, sr)

        sample_rate = sr
        speech_dur = len(clip) / sr

        if args.guardar_bloques:
            sf.write(str(clips_dir / f"{item['idx']:02d}_{item['perfil']}.wav"), clip, sr)

        cache_index[item["hash"]] = {
            "id": item["id"],
            "perfil": item["perfil"],
            "archivo": item["cache_wav"].name,
            "duracion_s": round(speech_dur, 3),
        }

        pause_samples = generar_pausa_natural(sr, item["pausa"], piso_db=args.piso_sala_db, seed=item["idx"] * 31)
        full_audio.append(clip)
        if len(pause_samples) > 0:
            full_audio.append(pause_samples)

        manifest.append(
            {
                "id": item["id"],
                "bloque": item["idx"],
                "hash": item["hash"],
                "perfil": item["perfil"],
                "texto": item["texto"],
                "start": round(cursor_s, 3),
                "speech_end": round(cursor_s + speech_dur, 3),
                "end": round(cursor_s + speech_dur + max(0.0, item["pausa"]), 3),
                "pausa": item["pausa"],
                "visual": item["visual"],
                "cache_hit": item["hit"],
            }
        )
        cursor_s += speech_dur + max(0.0, item["pausa"])

    combined = np.concatenate(full_audio) if full_audio else np.zeros(1, dtype=np.float32)
    sf.write(str(out_path), combined, sample_rate)

    manifest_path = out_path.with_name(out_path.stem + "_bloques.json")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    cache_index_path.write_text(json.dumps(cache_index, ensure_ascii=False, indent=2), encoding="utf-8")

    if __name__=="__main__":anotar(duracion_s=round(cursor_s,3))
    print(f"[Qwen3-TTS] Locución guardada: {out_path} ({cursor_s:.2f} s)")
    print(f"[Qwen3-TTS] Tiempos por bloque: {manifest_path}")


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from registro import ejecutar, anotar
    sys.exit(ejecutar("voz_bloques",main))
