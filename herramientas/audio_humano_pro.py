"""
Pipeline 1-Comando para Voz Humana Real (Prioridad #1 del Estudio).

Toma una grabación real del narrador (micrófono PC, OBS o nota de voz `.wav/.mp3/.m4a/.ogg/.mp4`),
y en un solo flujo determinista:
  1. (Opcional) Limpia eco/reverberación/ruido en GPU con UVR (`limpiar_voz_ia.py`).
  2. Recorta silencios muertos excesivos conservando respiros humanos naturales (FFmpeg).
  3. Aplica cadena de mastering vocal a -16 LUFS (`mezclar.py voz`).
  4. Transcribe palabra por palabra en GPU CUDA (`Faster-Whisper`) generando:
     - `locucion_completa.wav`
     - `locucion_completa_palabras.json`
     - `locucion_completa.srt`
     - `locucion_completa.txt`

Uso:
  python herramientas/audio_humano_pro.py --entrada proyectos/P/voz_cruda.wav --proyecto proyectos/P
  python herramientas/audio_humano_pro.py --entrada proyectos/P/nota.m4a --proyecto proyectos/P --limpiar dereverb
  python herramientas/audio_humano_pro.py --entrada proyectos/P/voz_cruda.wav --proyecto proyectos/P --dry-run
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
HERR = ROOT / "herramientas"
if str(HERR) not in sys.path:
    sys.path.insert(0, str(HERR))
from _entorno import buscar_python_cuda, find_ffmpeg

MODOS_LIMPIEZA = ("ninguna", "dereverb", "denoise", "predica", "vocals")


def construir_filtro_silencios(
    umbral_db: float = -42.0,
    max_pausa_s: float = 0.55,
    conservar_s: float = 0.20,
) -> str:
    """Filtro FFmpeg que recorta silencios largos (> max_pausa_s) sin matar respiros humanos."""
    umbral = min(-20.0, max(-65.0, float(umbral_db)))
    max_p = max(0.25, float(max_pausa_s))
    cons = max(0.08, min(max_p, float(conservar_s)))
    return (
        f"silenceremove=start_periods=1:start_duration=0.05:start_threshold={umbral:.1f}dB,"
        f"silenceremove=stop_periods=-1:stop_duration={max_p:.2f}:stop_threshold={umbral:.1f}dB:"
        f"stop_silence={cons:.2f}:detection=rms"
    )


def planificar_pipeline_humano(
    entrada: Path,
    proyecto: Path,
    *,
    limpiar: str = "ninguna",
    recortar_silencios: bool = True,
    transcribir: bool = True,
    modelo_whisper: str = "large-v3-turbo",
    idioma: str = "es",
) -> dict[str, Any]:
    """Construye el plan ejecutable sin tocar archivos (útil para --dry-run y pruebas)."""
    if limpiar not in MODOS_LIMPIEZA:
        raise ValueError(f"Modo de limpieza inválido '{limpiar}'. Válidos: {', '.join(MODOS_LIMPIEZA)}")
    pasos: list[str] = ["normalizar_wav_48k"]
    if limpiar != "ninguna":
        pasos.append(f"uvr_{limpiar}")
    if recortar_silencios:
        pasos.append("recortar_silencios_naturales")
    pasos.append("master_voz_mezclar")
    if transcribir:
        pasos.append(f"whisper_{modelo_whisper}")
    return {
        "entrada": str(entrada),
        "proyecto": str(proyecto),
        "salida_wav": str(proyecto / "locucion_completa.wav"),
        "limpiar": limpiar,
        "recortar_silencios": recortar_silencios,
        "transcribir": transcribir,
        "idioma": idioma,
        "pasos": pasos,
    }


def _buscar_python_mezcla() -> Path:
    cand = HERR / "mezcla_audio" / ".venv" / "Scripts" / "python.exe"
    return cand if cand.is_file() else Path(sys.executable)


def procesar_voz_humana(
    entrada: Path,
    proyecto: Path,
    *,
    limpiar: str = "ninguna",
    recortar_silencios: bool = True,
    umbral_db: float = -42.0,
    max_pausa_s: float = 0.55,
    transcribir: bool = True,
    modelo_whisper: str = "large-v3-turbo",
    idioma: str = "es",
    dry_run: bool = False,
) -> dict[str, Any]:
    plan = planificar_pipeline_humano(
        entrada,
        proyecto,
        limpiar=limpiar,
        recortar_silencios=recortar_silencios,
        transcribir=transcribir,
        modelo_whisper=modelo_whisper,
        idioma=idioma,
    )
    if dry_run:
        return plan

    entrada = entrada.resolve()
    if not entrada.is_file():
        raise FileNotFoundError(f"Archivo de voz no encontrado: {entrada}")
    proyecto = proyecto.resolve()
    proyecto.mkdir(parents=True, exist_ok=True)
    salida_wav = proyecto / "locucion_completa.wav"

    ffmpeg = find_ffmpeg()
    py_cuda = buscar_python_cuda(ROOT) or Path(sys.executable)
    py_mezcla = _buscar_python_mezcla()

    with tempfile.TemporaryDirectory(prefix="voz_humana_", dir=str(proyecto)) as td:
        tmp = Path(td)
        paso_wav = tmp / "01_base_48k.wav"
        subprocess.run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(entrada), "-vn",
                "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "1",
                str(paso_wav),
            ],
            check=True,
        )
        actual = paso_wav

        if limpiar != "ninguna":
            limpio = tmp / "02_uvr_limpio.wav"
            subprocess.run(
                [
                    str(py_cuda),
                    str(HERR / "limpieza_voz" / "limpiar_voz_ia.py"),
                    "--entrada", str(actual),
                    "--modo", limpiar,
                    "--salida", str(limpio),
                ],
                check=True,
            )
            actual = limpio

        if recortar_silencios:
            recortado = tmp / "03_sin_silencios.wav"
            filtro = construir_filtro_silencios(umbral_db=umbral_db, max_pausa_s=max_pausa_s)
            subprocess.run(
                [
                    ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(actual), "-af", filtro,
                    "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "1",
                    str(recortado),
                ],
                check=True,
            )
            if recortado.is_file() and recortado.stat().st_size > 1024:
                actual = recortado

        mezclar_py = HERR / "mezcla_audio" / "mezclar.py"
        if mezclar_py.is_file():
            subprocess.run(
                [
                    str(py_mezcla),
                    str(mezclar_py),
                    "voz",
                    "--entrada", str(actual),
                    "--salida", str(salida_wav),
                ],
                check=True,
            )
        else:
            shutil.copy2(actual, salida_wav)

    if transcribir:
        subprocess.run(
            [
                str(py_cuda),
                str(HERR / "whisper" / "transcribir.py"),
                str(salida_wav),
                "--modelo", modelo_whisper,
                "--idioma", idioma,
                "--salida-dir", str(proyecto),
            ],
            check=True,
        )

    return plan


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Pipeline 1-comando para voz humana real (UVR opcional + recorte de silencios + master + Whisper)."
    )
    ap.add_argument("--entrada", required=True, type=Path, help="Grabación cruda de voz (.wav, .m4a, .mp3, .ogg, .mp4).")
    ap.add_argument("--proyecto", required=True, type=Path, help="Carpeta del proyecto (proyectos/<nombre>).")
    ap.add_argument("--limpiar", choices=MODOS_LIMPIEZA, default="ninguna", help="Limpieza neuronal UVR GPU opcional.")
    ap.add_argument("--sin-recorte-silencios", action="store_true", help="Conserva todas las pausas originales.")
    ap.add_argument("--umbral-db", type=float, default=-42.0, help="Umbral de silencio en dB (defecto -42).")
    ap.add_argument("--max-pausa", type=float, default=0.55, help="Pausa máxima permitida antes de recortar (s).")
    ap.add_argument("--sin-whisper", action="store_true", help="No ejecuta transcripción Whisper al final.")
    ap.add_argument("--modelo-whisper", default="large-v3-turbo")
    ap.add_argument("--idioma", default="es")
    ap.add_argument("--dry-run", action="store_true", help="Muestra el plan sin ejecutar GPU ni escribir archivos.")
    args = ap.parse_args()

    res = procesar_voz_humana(
        args.entrada,
        args.proyecto,
        limpiar=args.limpiar,
        recortar_silencios=not args.sin_recorte_silencios,
        umbral_db=args.umbral_db,
        max_pausa_s=args.max_pausa,
        transcribir=not args.sin_whisper,
        modelo_whisper=args.modelo_whisper,
        idioma=args.idioma,
        dry_run=args.dry_run,
    )
    print(f"[Audio Humano Pro] Pasos: {' -> '.join(res['pasos'])}")
    print(f"[Audio Humano Pro] Salida: {res['salida_wav']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
