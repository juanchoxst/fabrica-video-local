"""
Limpieza automática de silencios y tomas fallidas (retakes / falsos comienzos) en A-roll crudo.
Inspirado en ghost-editor, adaptado 100% a Windows + Faster-Whisper CUDA + FFmpeg NVENC (RTX 5070).

Uso típico:
  1) Analizar primero en modo simulación (crea plan_cortes.json sin renderizar):
     python herramientas/mejora-aroll/limpiar_tomas_aroll.py --entrada crudo.mp4 --transcribir --dry-run
  2) Revisar/editar plan_cortes.json si hace falta y renderizar con GPU NVENC:
     python herramientas/mejora-aroll/limpiar_tomas_aroll.py --entrada crudo.mp4 --plan plan_cortes.json --salida limpio.mp4
"""

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path


STUDIO_ROOT = Path(__file__).resolve().parents[2]
if str(STUDIO_ROOT / "herramientas") not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT / "herramientas"))
from _entorno import buscar_python_cuda, find_ffmpeg

WHISPER_PY = buscar_python_cuda(STUDIO_ROOT) or (STUDIO_ROOT / "herramientas" / "qwen-tts" / ".venv" / "Scripts" / "python.exe")
WHISPER_SCRIPT = STUDIO_ROOT / "herramientas" / "whisper" / "transcribir.py"


def normalize_text(text: str) -> list[str]:
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return [tok for tok in text.split() if tok]


def build_utterances(words: list[dict], silencio_min: float) -> list[dict]:
    """Agrupa palabras consecutivas en frases separadas por pausas >= silencio_min."""
    if not words:
        return []
    utterances = []
    cur = [words[0]]
    for w in words[1:]:
        gap = float(w["start"]) - float(cur[-1]["end"])
        if gap >= silencio_min:
            utterances.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        utterances.append(cur)

    result = []
    for idx, chunk in enumerate(utterances):
        text = "".join(w["word"] for w in chunk).strip()
        tokens = normalize_text(text)
        result.append(
            {
                "id": idx,
                "start": round(float(chunk[0]["start"]), 3),
                "end": round(float(chunk[-1]["end"]), 3),
                "text": text,
                "tokens": tokens,
                "keep": True,
                "reason": "ok",
            }
        )
    return result


def is_retake_of(prev_tokens: list[str], next_tokens: list[str], umbral: float) -> tuple[bool, str]:
    """Detecta si prev_tokens es un falso comienzo o toma repetida sustituida por next_tokens."""
    if not prev_tokens or not next_tokens:
        return False, ""

    # 1) Falso comienzo muy corto cuyas palabras iniciales se repiten al empezar la siguiente toma
    if len(prev_tokens) <= 5 and len(next_tokens) >= len(prev_tokens):
        prefix_ratio = difflib.SequenceMatcher(None, prev_tokens, next_tokens[: len(prev_tokens)]).ratio()
        if prefix_ratio >= max(0.75, umbral):
            return True, f"falso_comienzo ({prefix_ratio:.2f})"

    # 2) Misma apertura (primeras 3-5 palabras coinciden) -> la toma siguiente corrige/continúa
    k = min(4, len(prev_tokens), len(next_tokens))
    if k >= 3:
        head_ratio = difflib.SequenceMatcher(None, prev_tokens[:k], next_tokens[:k]).ratio()
        if head_ratio >= 0.80:
            return True, f"misma_apertura ({head_ratio:.2f})"

    # 3) Alta similitud global (repetición casi idéntica de la frase)
    full_ratio = difflib.SequenceMatcher(None, prev_tokens, next_tokens).ratio()
    if full_ratio >= umbral:
        return True, f"repeticion_global ({full_ratio:.2f})"

    return False, ""


def detect_retakes(utterances: list[dict], ventana: int = 3, umbral: float = 0.68) -> list[dict]:
    """Marca tomas fallidas comparando cada frase con las siguientes en una ventana cercana."""
    n = len(utterances)
    for i in range(n):
        for j in range(i + 1, min(n, i + 1 + ventana)):
            retake, why = is_retake_of(utterances[i]["tokens"], utterances[j]["tokens"], umbral)
            if retake:
                utterances[i]["keep"] = False
                utterances[i]["reason"] = f"descartada_por_toma_{j}: {why}"
                break
    return utterances


def build_segments(utterances: list[dict], pad_inicio: float, pad_fin: float, fusion_gap: float) -> list[dict]:
    """Convierte frases conservadas en intervalos [start, end] con respiros naturales."""
    kept = [u for u in utterances if u["keep"]]
    if not kept:
        return []
    merged = []
    for u in kept:
        s = max(0.0, round(u["start"] - pad_inicio, 3))
        e = round(u["end"] + pad_fin, 3)
        if merged and s <= merged[-1]["end"] + fusion_gap:
            merged[-1]["end"] = max(merged[-1]["end"], e)
            merged[-1]["texts"].append(u["text"])
        else:
            merged.append({"start": s, "end": e, "texts": [u["text"]]})
    return merged


def run_whisper(video_path: Path, out_dir: Path, modelo: str) -> Path:
    if not WHISPER_PY.exists() or not WHISPER_SCRIPT.exists():
        raise FileNotFoundError(f"No se encontró Whisper en {WHISPER_SCRIPT}")
    cmd = [
        str(WHISPER_PY),
        str(WHISPER_SCRIPT),
        str(video_path),
        "--modelo",
        modelo,
        "--idioma",
        "es",
        "--salida-dir",
        str(out_dir),
    ]
    print("[A-Roll] Transcribiendo en GPU con Faster-Whisper...")
    subprocess.run(cmd, check=True)
    return out_dir / f"{video_path.stem}_palabras.json"


def render_cut_nvenc(video_path: Path, segments: list[dict], output_path: Path, cq: int = 19) -> None:
    ffmpeg = find_ffmpeg()
    n = len(segments)
    if n == 0:
        raise ValueError("No hay segmentos para renderizar.")

    filter_parts = []
    concat_inputs = []
    for i, seg in enumerate(segments):
        s, e = seg["start"], seg["end"]
        dur = max(0.05, e - s)
        fade_d = min(0.015, dur / 4.0)
        fade_out_st = max(0.0, dur - fade_d)
        filter_parts.append(f"[0:v]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS[v{i}]")
        filter_parts.append(
            f"[0:a]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d={fade_d:.3f},afade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f}[a{i}]"
        )
        concat_inputs.append(f"[v{i}][a{i}]")

    filter_parts.append(f"{''.join(concat_inputs)}concat=n={n}:v=1:a=1[vout][aout]")
    filter_script = output_path.with_suffix(".filter.txt")
    filter_script.write_text(";\n".join(filter_parts), encoding="utf-8")

    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(video_path),
        "-/filter_complex",
        str(filter_script),
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "h264_nvenc",
        "-preset",
        "p4",
        "-cq",
        str(cq),
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "256k",
        "-ar",
        "48000",
        str(output_path),
    ]
    print(f"[A-Roll] Renderizando {n} segmentos limpios con h264_nvenc...")
    try:
        subprocess.run(cmd, check=True)
    finally:
        if filter_script.exists():
            filter_script.unlink()


def main():
    parser = argparse.ArgumentParser(
        description="Elimina silencios muertos y tomas fallidas/repetidas de A-roll usando Whisper + FFmpeg NVENC."
    )
    parser.add_argument("--entrada", required=True, help="Video A-roll crudo (.mp4/.mov/.mkv).")
    parser.add_argument("--palabras-json", help="Ruta al *_palabras.json de Faster-Whisper.")
    parser.add_argument("--transcribir", action="store_true", help="Ejecuta Faster-Whisper GPU si no pasas --palabras-json.")
    parser.add_argument("--modelo-whisper", default="large-v3-turbo", help="Modelo Whisper (default: large-v3-turbo).")
    parser.add_argument("--plan", help="Usar un plan_cortes.json existente (permite edición manual previa).")
    parser.add_argument("--salida", help="Ruta del video limpio final (.mp4).")
    parser.add_argument("--silencio-min", type=float, default=0.55, help="Pausa mínima en segundos para separar tomas (default: 0.55).")
    parser.add_argument("--pad-inicio", type=float, default=0.08, help="Respiro antes de cada frase en s (default: 0.08).")
    parser.add_argument("--pad-fin", type=float, default=0.14, help="Respiro tras cada frase en s (default: 0.14).")
    parser.add_argument("--fusion-gap", type=float, default=0.22, help="Unir segmentos si quedan a menos de X s (default: 0.22).")
    parser.add_argument("--umbral-repeticion", type=float, default=0.68, help="Similitud 0..1 para marcar toma repetida (default: 0.68).")
    parser.add_argument("--solo-silencios", action="store_true", help="Recorta solo silencios muertos sin descartar repeticiones.")
    parser.add_argument("--dry-run", action="store_true", help="Solo analiza y guarda plan_cortes.json sin renderizar.")
    parser.add_argument("--cq", type=int, default=19, help="Calidad NVENC CQ (menor = mayor calidad, default: 19).")
    args = parser.parse_args()

    video_path = Path(args.entrada).resolve()
    if not video_path.exists():
        print(f"Error: no existe {video_path}", file=sys.stderr)
        sys.exit(1)

    out_dir = video_path.parent
    plan_path = Path(args.plan).resolve() if args.plan else (out_dir / f"{video_path.stem}_plan_cortes.json")

    if args.plan and plan_path.exists():
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        segments = plan["segments"]
        utterances = plan.get("utterances", [])
        print(f"[A-Roll] Plan cargado desde {plan_path} ({len(segments)} segmentos).")
    else:
        if args.palabras_json:
            words_json = Path(args.palabras_json).resolve()
        elif args.transcribir:
            words_json = run_whisper(video_path, out_dir, args.modelo_whisper)
        else:
            candidate = out_dir / f"{video_path.stem}_palabras.json"
            if candidate.exists():
                words_json = candidate
            else:
                print("Error: pasa --palabras-json o añade --transcribir.", file=sys.stderr)
                sys.exit(1)

        words = json.loads(words_json.read_text(encoding="utf-8"))
        utterances = build_utterances(words, args.silencio_min)
        if not args.solo_silencios:
            utterances = detect_retakes(utterances, ventana=3, umbral=args.umbral_repeticion)
        segments = build_segments(utterances, args.pad_inicio, args.pad_fin, args.fusion_gap)

        plan_data = {
            "entrada": str(video_path),
            "utterances": [{k: v for k, v in u.items() if k != "tokens"} for u in utterances],
            "segments": segments,
        }
        plan_path.write_text(json.dumps(plan_data, ensure_ascii=False, indent=2), encoding="utf-8")

        discarded = [u for u in utterances if not u["keep"]]
        kept_dur = sum(s["end"] - s["start"] for s in segments)
        print(f"\n[A-Roll] Plan generado: {plan_path}")
        print(f"  - Frases detectadas: {len(utterances)} | Descartadas (tomas fallidas): {len(discarded)}")
        print(f"  - Segmentos finales: {len(segments)} | Duración limpia estimada: {kept_dur:.1f} s\n")
        for u in discarded:
            print(f"  [DESCARTADA {u['start']:.2f}-{u['end']:.2f}s] ({u['reason']}): {u['text']}")

    if args.dry_run:
        print("\n[A-Roll] Modo --dry-run finalizado. Revisa el plan y ejecuta con --plan para renderizar.")
        return

    out_path = Path(args.salida).resolve() if args.salida else (out_dir / f"{video_path.stem}_tomas_limpias.mp4")
    render_cut_nvenc(video_path, segments, out_path, cq=args.cq)
    print(f"[A-Roll] Video limpio listo: {out_path}")


if __name__ == "__main__":
    main()
