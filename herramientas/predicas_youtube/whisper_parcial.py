"""Refinamiento de cortes y extracto inicial con Whisper local en subproceso (libera 100 % VRAM).

NUNCA transcribe cultos completos de 2 horas: solo extrae 3 ventanas cortas:
  1. Ventana corta en el borde inicial del corte (para clavar inicio exacto del predicador sin música)
  2. Primeros ~8 minutos de la prédica (para extraer título anunciado y citas bíblicas sin LLMs)
  3. Ventana corta en el borde final del corte (para cerrar en fin de frase antes de la alabanza final)
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any

_HERR_DIR = Path(__file__).resolve().parents[1]
if str(_HERR_DIR) not in sys.path:
    sys.path.insert(0, str(_HERR_DIR))
from _entorno import ROOT, buscar_python_cuda, find_ffmpeg  # noqa: E402
from _gpu_guard import GuardiaTermica, TurnoGPU  # noqa: E402

_RE_NO_HABLA = re.compile(
    r"^\s*(?:[♪♫]+|\[(?:música|musica|aplausos|risas|canto|coro|silencio|music|applause)\]|"
    r"\((?:música|musica|aplausos|canto|coro|music)\)|gracias por ver|suscr[ií]bete)\s*$",
    re.IGNORECASE,
)


@dataclass
class ResultadoWhisperParcial:
    usado: bool
    inicio_refinado_s: float
    fin_refinado_s: float
    extracto_texto: str = ""
    segmentos_inicio: list[dict[str, Any]] = field(default_factory=list)
    segmentos_fin: list[dict[str, Any]] = field(default_factory=list)
    nota: str = ""


def localizar_python_whisper(root: Path = ROOT) -> Path | None:
    """Localiza un intérprete Python que tenga `faster_whisper` disponible."""
    candidatos: list[Path] = []
    cuda_py = buscar_python_cuda(root)
    if cuda_py is not None:
        candidatos.append(cuda_py)

    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidatos.append(Path(local_app) / "FabricaVideo" / "runtime-v1" / "whisper" / "Scripts" / "python.exe")
        candidatos.append(Path(local_app) / "FabricaVideo" / "runtime-v1" / "voz" / "Scripts" / "python.exe")

    candidatos.append(root / "herramientas" / "whisper" / ".venv" / "Scripts" / "python.exe")
    candidatos.append(Path(sys.executable))

    vistos: set[str] = set()
    for py in candidatos:
        if not py.is_file():
            continue
        clave = str(py.resolve()).lower()
        if clave in vistos:
            continue
        vistos.add(clave)
        try:
            chk = subprocess.run(
                [str(py), "-c", "import faster_whisper"],
                capture_output=True,
                timeout=10,
                check=False,
            )
            if chk.returncode == 0:
                return py
        except Exception:
            continue
    return None


def _es_segmento_habla_predicador(seg: dict[str, Any]) -> bool:
    txt = str(seg.get("text") or "").strip()
    if not txt or "♪" in txt or "♫" in txt:
        return False
    if _RE_NO_HABLA.match(txt):
        return False
    palabras = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{2,}", txt)
    return len(palabras) >= 3


def refinar_inicio_con_segmentos(
    segmentos: list[dict[str, Any]],
    inicio_acustico_s: float,
    fin_acustico_s: float,
    *,
    tuvo_alabanza_inicial: bool = True,
) -> float:
    """Clava el inicio exacto del predicador sin retroceder nunca hacia la alabanza."""
    if not segmentos:
        return inicio_acustico_s

    # Si hubo alabanza inicial, JAMÁS retroceder antes del punto acústico anti-alabanza
    piso_seguro = inicio_acustico_s if tuvo_alabanza_inicial else max(0.0, inicio_acustico_s - 5.0)
    validos = [
        s
        for s in segmentos
        if _es_segmento_habla_predicador(s)
        and float(s.get("end", 0.0)) > piso_seguro
        and float(s.get("start", 0.0)) < fin_acustico_s - 10.0
    ]
    if not validos:
        return inicio_acustico_s

    primero = min(validos, key=lambda s: float(s["start"]))
    t_inicio = float(primero["start"])
    # Dejar 0.4 s de respiro previo respetando el piso anti-alabanza
    refinado = max(piso_seguro, t_inicio - 0.4)
    # No saltar demasiado hacia adelante (> 45 s) si ya había voz válida
    if refinado - inicio_acustico_s > 45.0:
        return inicio_acustico_s
    return round(refinado, 2)


def refinar_fin_con_segmentos(
    segmentos: list[dict[str, Any]],
    inicio_refinado_s: float,
    fin_acustico_s: float,
    duracion_total_s: float,
    *,
    tuvo_alabanza_final: bool = True,
) -> float:
    """Clava el fin exacto de la última frase del predicador sin incluir alabanza final."""
    if not segmentos:
        return fin_acustico_s

    techo_seguro = fin_acustico_s if tuvo_alabanza_final else min(duracion_total_s, fin_acustico_s + 5.0)
    validos = [
        s
        for s in segmentos
        if _es_segmento_habla_predicador(s)
        and float(s.get("start", 0.0)) >= inicio_refinado_s + 5.0
        and float(s.get("start", 0.0)) < techo_seguro
    ]
    if not validos:
        return fin_acustico_s

    ultimo = max(validos, key=lambda s: float(s["end"]))
    t_fin = min(techo_seguro, float(ultimo["end"]) + 0.6)
    if fin_acustico_s - t_fin > 45.0:
        return fin_acustico_s
    return round(max(inicio_refinado_s + 5.0, t_fin), 2)


def _extraer_ventana_wav(ruta_media: Path, inicio_s: float, duracion_s: float, destino_wav: Path) -> None:
    ffmpeg = find_ffmpeg()
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{max(0.0, inicio_s):.3f}",
            "-t",
            f"{max(1.0, duracion_s):.3f}",
            "-i",
            str(ruta_media),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(destino_wav),
        ],
        check=True,
        capture_output=True,
    )


def refinar_y_extraer_con_whisper(
    ruta_media: str | Path,
    *,
    inicio_acustico_s: float,
    fin_acustico_s: float,
    duracion_total_s: float,
    tuvo_alabanza_inicial: bool = True,
    tuvo_alabanza_final: bool = True,
    ventana_borde_s: float = 90.0,
    extracto_inicio_s: float = 480.0,
    modelo: str = "large-v3-turbo",
    device: str = "auto",
    compute_type: str = "int8_float16",
    idioma: str = "es",
    python_whisper: Path | None = None,
    sin_guardia_termica: bool = False,
) -> ResultadoWhisperParcial:
    """Ejecuta Whisper SOLO en bordes + primeros ~8 min vía subproceso GPU aislado."""
    py_exe = python_whisper or localizar_python_whisper()
    if py_exe is None:
        return ResultadoWhisperParcial(
            usado=False,
            inicio_refinado_s=inicio_acustico_s,
            fin_refinado_s=fin_acustico_s,
            nota="Faster-Whisper no instalado; se conserva el corte acústico (instala con `python herramientas/instalar.py whisper`).",
        )

    origen = Path(ruta_media)
    dur_corte = max(0.0, fin_acustico_s - inicio_acustico_s)
    if dur_corte < 5.0:
        return ResultadoWhisperParcial(
            usado=False,
            inicio_refinado_s=inicio_acustico_s,
            fin_refinado_s=fin_acustico_s,
            nota="Corte demasiado corto para refinamiento Whisper.",
        )

    # Ventana 1 (inicio + extracto inicial combinados si solapan para NO transcribir dos veces el mismo audio)
    ini_v1 = inicio_acustico_s if tuvo_alabanza_inicial else max(0.0, inicio_acustico_s - 6.0)
    dur_extracto = min(float(extracto_inicio_s), max(float(ventana_borde_s), fin_acustico_s - ini_v1))
    dur_v1 = min(dur_extracto, max(1.0, fin_acustico_s - ini_v1))

    # Ventana 2 (borde final, solo si el corte es más largo que la ventana inicial)
    ini_v2 = max(ini_v1 + dur_v1, fin_acustico_s - float(ventana_borde_s))
    fin_v2_lim = fin_acustico_s if tuvo_alabanza_final else min(duracion_total_s, fin_acustico_s + 6.0)
    dur_v2 = max(0.0, fin_v2_lim - ini_v2)

    worker_script = Path(__file__).resolve().with_name("whisper_worker.py")

    with tempfile.TemporaryDirectory(prefix="predica_whisper_") as tmpdir:
        tmp = Path(tmpdir)
        ventanas_req: list[dict[str, Any]] = []

        wav_inicio = tmp / "inicio_extracto.wav"
        _extraer_ventana_wav(origen, ini_v1, dur_v1, wav_inicio)
        ventanas_req.append({"clave": "inicio_extracto", "ruta": str(wav_inicio), "offset_s": round(ini_v1, 3)})

        if dur_v2 >= 8.0:
            wav_fin = tmp / "borde_fin.wav"
            _extraer_ventana_wav(origen, ini_v2, dur_v2, wav_fin)
            ventanas_req.append({"clave": "borde_fin", "ruta": str(wav_fin), "offset_s": round(ini_v2, 3)})

        manifiesto = tmp / "manifiesto.json"
        salida_json = tmp / "resultado.json"
        manifiesto.write_text(json.dumps({"ventanas": ventanas_req}, ensure_ascii=False), encoding="utf-8")

        guardia = GuardiaTermica(etiqueta="whisper-predica", desactivada=sin_guardia_termica)
        guardia.revisar(forzar=True)

        with TurnoGPU("whisper-predica"):
            proc = subprocess.run(
                [
                    str(py_exe),
                    "-B",
                    str(worker_script),
                    "--manifiesto",
                    str(manifiesto),
                    "--salida",
                    str(salida_json),
                    "--modelo",
                    modelo,
                    "--idioma",
                    idioma,
                    "--device",
                    device,
                    "--compute-type",
                    compute_type,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                check=False,
            )

        if proc.returncode != 0 or not salida_json.is_file():
            err = (proc.stderr or proc.stdout or "").strip()[-240:]
            return ResultadoWhisperParcial(
                usado=False,
                inicio_refinado_s=inicio_acustico_s,
                fin_refinado_s=fin_acustico_s,
                nota=f"Whisper parcial falló ({err}); se conserva corte acústico.",
            )

        data = json.loads(salida_json.read_text(encoding="utf-8"))

    segs_inicio = data.get("ventanas", {}).get("inicio_extracto") or []
    segs_fin = data.get("ventanas", {}).get("borde_fin") or segs_inicio

    ini_ref = refinar_inicio_con_segmentos(
        segs_inicio,
        inicio_acustico_s,
        fin_acustico_s,
        tuvo_alabanza_inicial=tuvo_alabanza_inicial,
    )
    fin_ref = refinar_fin_con_segmentos(
        segs_fin,
        ini_ref,
        fin_acustico_s,
        duracion_total_s,
        tuvo_alabanza_final=tuvo_alabanza_final,
    )
    extracto = " ".join(
        str(s.get("text") or "").strip()
        for s in segs_inicio
        if _es_segmento_habla_predicador(s) and float(s.get("end", 0.0)) >= ini_ref
    ).strip()

    return ResultadoWhisperParcial(
        usado=True,
        inicio_refinado_s=ini_ref,
        fin_refinado_s=fin_ref,
        extracto_texto=extracto,
        segmentos_inicio=segs_inicio,
        segmentos_fin=segs_fin,
        nota=f"Whisper ({data.get('modelo')}/{data.get('device')}) sobre {int(dur_v1 + dur_v2)} s",
    )
