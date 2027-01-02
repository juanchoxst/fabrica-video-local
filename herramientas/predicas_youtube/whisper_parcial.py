"""Refinamiento de cortes, salto de anuncios y extracto inicial con Whisper local (libera 100 % VRAM).

NUNCA transcribe cultos completos de 2 horas:
  1. Ventana inicial inteligente (desde `inicio_acustico - 20 s` hasta `+8–10 min`):
     clava la primera frase real del predicador cruzando `scores_acusticos` (jamás retrocede
     hacia segundos con música >= 0.45) y detecta si hubo anuncios/ofrenda al inicio.
  2. Ventana corta en el borde final: cierra en fin de frase antes de la alabanza final.
  3. Caché de intérprete Whisper por proceso + `beam_size=1` para alta velocidad en RTX 3070.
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
from .biblia_titulos import detectar_transicion_anuncios_a_predica  # noqa: E402
from .fechas import formatear_mmss  # noqa: E402

_RE_NO_HABLA = re.compile(
    r"^\s*(?:[♪♫]+|\[(?:música|musica|aplausos|risas|canto|coro|silencio|music|applause)\]|"
    r"\((?:música|musica|aplausos|canto|coro|music)\)|gracias por ver|suscr[ií]bete)\s*$",
    re.IGNORECASE,
)

_CACHE_PY_WHISPER: dict[str, Path | None] = {}


@dataclass
class ResultadoWhisperParcial:
    usado: bool
    inicio_refinado_s: float
    fin_refinado_s: float
    extracto_texto: str = ""
    texto_inicio: str = ""
    texto_fin: str = ""
    alerta_anuncios: str = ""
    segmentos_inicio: list[dict[str, Any]] = field(default_factory=list)
    segmentos_fin: list[dict[str, Any]] = field(default_factory=list)
    nota: str = ""


def localizar_python_whisper(root: Path = ROOT, *, usar_cache: bool = True) -> Path | None:
    """Localiza un intérprete Python con `faster_whisper` disponible (cacheado por sesión)."""
    clave_root = str(root.resolve()).lower()
    if usar_cache and clave_root in _CACHE_PY_WHISPER:
        return _CACHE_PY_WHISPER[clave_root]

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
    encontrado: Path | None = None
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
                encontrado = py
                break
        except Exception:
            continue

    _CACHE_PY_WHISPER[clave_root] = encontrado
    return encontrado


def _es_segmento_habla_predicador(seg: dict[str, Any]) -> bool:
    txt = str(seg.get("text") or "").strip()
    if not txt or "♪" in txt or "♫" in txt:
        return False
    if _RE_NO_HABLA.match(txt):
        return False
    palabras = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{2,}", txt)
    return len(palabras) >= 3


def _tramo_libre_de_musica(t0: float, t1: float, scores_acusticos: list[float] | None, umbral: float = 0.45) -> bool:
    """Confirma que ningún segundo del rango `[t0, t1]` tenga score musical >= umbral."""
    if not scores_acusticos:
        return False
    i0 = max(0, int(t0))
    i1 = min(len(scores_acusticos), max(i0 + 1, int(t1) + 1))
    if i0 >= len(scores_acusticos):
        return False
    return all(scores_acusticos[k] < umbral for k in range(i0, i1))


def refinar_inicio_con_segmentos(
    segmentos: list[dict[str, Any]],
    inicio_acustico_s: float,
    fin_acustico_s: float,
    *,
    tuvo_alabanza_inicial: bool = True,
    scores_acusticos: list[float] | None = None,
) -> float:
    """Clava el inicio exacto del predicador sin retroceder nunca hacia música real.

    Si se pasan `scores_acusticos`, permite recuperar hasta 18 s de saludo del predicador
    que hubieran caído dentro del margen conservador SOLO cuando esos segundos tienen
    `score_acustico < 0.45` (habla limpia confirmada). Sin `scores_acusticos`, mantiene el
    piso estricto `inicio_acustico_s` cuando hubo alabanza inicial.
    """
    if not segmentos:
        return inicio_acustico_s

    if tuvo_alabanza_inicial:
        piso_busqueda = max(0.0, inicio_acustico_s - 18.0) if scores_acusticos else inicio_acustico_s
    else:
        piso_busqueda = max(0.0, inicio_acustico_s - 6.0)

    validos = []
    for s in segmentos:
        if not _es_segmento_habla_predicador(s):
            continue
        st = float(s.get("start", 0.0))
        en = float(s.get("end", 0.0))
        if en <= piso_busqueda or st >= fin_acustico_s - 10.0:
            continue
        if tuvo_alabanza_inicial and st < inicio_acustico_s:
            # Solo retroceder antes de inicio_acustico_s si los scores acústicos confirman 0 música
            if not _tramo_libre_de_musica(st, inicio_acustico_s, scores_acusticos):
                continue
        validos.append(s)

    if not validos:
        return inicio_acustico_s

    primero = min(validos, key=lambda s: float(s["start"]))
    t_inicio = float(primero["start"])
    piso_efectivo = piso_busqueda if (scores_acusticos or not tuvo_alabanza_inicial) else inicio_acustico_s
    refinado = max(piso_efectivo, t_inicio - 0.4)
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
    scores_acusticos: list[float] | None = None,
) -> float:
    """Clava el fin exacto de la última frase del predicador sin incluir alabanza final."""
    if not segmentos:
        return fin_acustico_s

    if tuvo_alabanza_final:
        techo_busqueda = min(duracion_total_s, fin_acustico_s + 10.0) if scores_acusticos else fin_acustico_s
    else:
        techo_busqueda = min(duracion_total_s, fin_acustico_s + 6.0)

    validos = []
    for s in segmentos:
        if not _es_segmento_habla_predicador(s):
            continue
        st = float(s.get("start", 0.0))
        en = float(s.get("end", 0.0))
        if st < inicio_refinado_s + 5.0 or st >= techo_busqueda:
            continue
        if tuvo_alabanza_final and en > fin_acustico_s:
            if not _tramo_libre_de_musica(fin_acustico_s, en, scores_acusticos):
                continue
        validos.append(s)

    if not validos:
        return fin_acustico_s

    ultimo = max(validos, key=lambda s: float(s["end"]))
    techo_efectivo = techo_busqueda if (scores_acusticos or not tuvo_alabanza_final) else fin_acustico_s
    t_fin = min(techo_efectivo, float(ultimo["end"]) + 0.6)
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


def _ejecutar_worker_whisper(
    py_exe: Path,
    ventanas_req: list[dict[str, Any]],
    tmp: Path,
    *,
    modelo: str,
    device: str,
    compute_type: str,
    idioma: str,
    beam_size: int = 1,
    sin_guardia_termica: bool = False,
) -> dict[str, Any] | None:
    worker_script = Path(__file__).resolve().with_name("whisper_worker.py")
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
                "--beam-size",
                str(max(1, int(beam_size))),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            check=False,
        )

    if proc.returncode != 0 or not salida_json.is_file():
        return None
    return json.loads(salida_json.read_text(encoding="utf-8"))


def refinar_y_extraer_con_whisper(
    ruta_media: str | Path,
    *,
    inicio_acustico_s: float,
    fin_acustico_s: float,
    duracion_total_s: float,
    tuvo_alabanza_inicial: bool = True,
    tuvo_alabanza_final: bool = True,
    scores_acusticos: list[float] | None = None,
    ventana_borde_s: float = 90.0,
    extracto_inicio_s: float = 540.0,
    saltar_anuncios_auto: bool = True,
    modelo: str = "large-v3-turbo",
    device: str = "auto",
    compute_type: str = "int8_float16",
    idioma: str = "es",
    beam_size: int = 1,
    python_whisper: Path | None = None,
    sin_guardia_termica: bool = False,
) -> ResultadoWhisperParcial:
    """Ejecuta Whisper SOLO en bordes + tramo inicial vía subproceso GPU aislado."""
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

    # Ventana 1: arranca 20 s antes si tenemos scores_acusticos para no perder la primera frase del pastor
    pre_roll = 20.0 if (scores_acusticos or not tuvo_alabanza_inicial) else 0.0
    ini_v1 = max(0.0, inicio_acustico_s - pre_roll)
    dur_v1 = min(float(extracto_inicio_s) + pre_roll, max(1.0, fin_acustico_s - ini_v1))

    # Ventana 2: borde final
    ini_v2 = max(ini_v1 + dur_v1, fin_acustico_s - float(ventana_borde_s))
    post_roll = 10.0 if (scores_acusticos or not tuvo_alabanza_final) else 0.0
    fin_v2_lim = min(duracion_total_s, fin_acustico_s + post_roll)
    dur_v2 = max(0.0, fin_v2_lim - ini_v2)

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

        data = _ejecutar_worker_whisper(
            py_exe,
            ventanas_req,
            tmp,
            modelo=modelo,
            device=device,
            compute_type=compute_type,
            idioma=idioma,
            beam_size=beam_size,
            sin_guardia_termica=sin_guardia_termica,
        )
        if data is None:
            return ResultadoWhisperParcial(
                usado=False,
                inicio_refinado_s=inicio_acustico_s,
                fin_refinado_s=fin_acustico_s,
                nota="Whisper parcial no devolvió salida; se conserva corte acústico.",
            )

        segs_inicio = data.get("ventanas", {}).get("inicio_extracto") or []
        segs_fin = data.get("ventanas", {}).get("borde_fin") or segs_inicio

        ini_ref = refinar_inicio_con_segmentos(
            segs_inicio,
            inicio_acustico_s,
            fin_acustico_s,
            tuvo_alabanza_inicial=tuvo_alabanza_inicial,
            scores_acusticos=scores_acusticos,
        )
        fin_ref = refinar_fin_con_segmentos(
            segs_fin,
            ini_ref,
            fin_acustico_s,
            duracion_total_s,
            tuvo_alabanza_final=tuvo_alabanza_final,
            scores_acusticos=scores_acusticos,
        )

        # Detectar si el arranque eran anuncios/ofrenda antes del sermón real
        alerta_anuncios = ""
        trans = detectar_transicion_anuncios_a_predica(segs_inicio, inicio_bloque_s=ini_ref)
        if trans["detectado"] and trans["inicio_sugerido_s"] < fin_ref - 60.0:
            t_nuevo = float(trans["inicio_sugerido_s"])
            if saltar_anuncios_auto:
                ini_ref = t_nuevo
                alerta_anuncios = (
                    f"Anuncios/ofrenda omitidos antes de {formatear_mmss(ini_ref)}; verificar en reporte_revision.html"
                )
                # Si el salto dejó menos de 180 s transcritos del sermón real, leer 5 min extra desde el inicio real
                fin_transcrito = ini_v1 + dur_v1
                if (fin_transcrito - ini_ref) < 180.0 and (fin_ref - fin_transcrito) > 60.0:
                    dur_extra = min(300.0, fin_ref - fin_transcrito)
                    wav_extra = tmp / "extracto_post_anuncios.wav"
                    _extraer_ventana_wav(origen, fin_transcrito, dur_extra, wav_extra)
                    data_ex = _ejecutar_worker_whisper(
                        py_exe,
                        [{"clave": "extra", "ruta": str(wav_extra), "offset_s": round(fin_transcrito, 3)}],
                        tmp,
                        modelo=modelo,
                        device=device,
                        compute_type=compute_type,
                        idioma=idioma,
                        beam_size=beam_size,
                        sin_guardia_termica=sin_guardia_termica,
                    )
                    if data_ex:
                        segs_inicio = [*segs_inicio, *(data_ex.get("ventanas", {}).get("extra") or [])]
            else:
                alerta_anuncios = (
                    f"Posibles anuncios/ofrenda hasta {formatear_mmss(t_nuevo)}; revisar inicio_mmss"
                )

    segs_validos_ini = [
        s for s in segs_inicio if _es_segmento_habla_predicador(s) and float(s.get("end", 0.0)) >= ini_ref
    ]
    segs_validos_fin = [
        s for s in segs_fin if _es_segmento_habla_predicador(s) and float(s.get("start", 0.0)) <= fin_ref
    ]

    extracto = " ".join(str(s.get("text") or "").strip() for s in segs_validos_ini).strip()
    texto_inicio = " ".join(str(s.get("text") or "").strip() for s in segs_validos_ini[:3]).strip()[:260]
    texto_fin = " ".join(str(s.get("text") or "").strip() for s in segs_validos_fin[-3:]).strip()[:260]

    return ResultadoWhisperParcial(
        usado=True,
        inicio_refinado_s=ini_ref,
        fin_refinado_s=fin_ref,
        extracto_texto=extracto,
        texto_inicio=texto_inicio,
        texto_fin=texto_fin,
        alerta_anuncios=alerta_anuncios,
        segmentos_inicio=segs_inicio,
        segmentos_fin=segs_fin,
        nota=f"Whisper ({data.get('modelo')}/{data.get('device')}) sobre {int(dur_v1 + dur_v2)} s",
    )
