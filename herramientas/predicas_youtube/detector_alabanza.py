"""Detector acústico v2 (100 % local, 0 tokens IA) para separar alabanza de predicación.

Mejoras clave v1.3.0 sobre streaming 16 kHz mono (Python 3.12 stdlib + aceleración NumPy):
  - Señal vocal pre-enfatizada (`x[i] - 0.92*x[i-1]`) para que un pad/piano suave de
    ministración NO oculte las micropausas ni la modulación silábica del predicador.
  - Modulación silábica 3–6 Hz sobre envolvente de 20 Hz + flujo espectral inter-frame
    (8 ventanas/s) para detectar también adoración suave, guitarra acústica o canto a capella
    sin bombo ni platillos.
  - Exposición de `scores_por_segundo` para cruce exacto con Whisper parcial en bordes.
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass, field
import math
from pathlib import Path
import subprocess
import sys
from typing import Any, Iterable

try:
    import numpy as _np  # type: ignore
except ImportError:  # pragma: no cover
    _np = None

_HERR_DIR = Path(__file__).resolve().parents[1]
if str(_HERR_DIR) not in sys.path:
    sys.path.insert(0, str(_HERR_DIR))
from _entorno import find_ffmpeg  # noqa: E402
from .fechas import formatear_mmss  # noqa: E402

SAMPLE_RATE = 16000
FFT_SIZE = 512
SUBFRAME_SAMPLES = 800  # 50 ms a 16 kHz -> envolvente a 20 Hz (Nyquist 10 Hz)
SUBFRAMES_PER_SEC = SAMPLE_RATE // SUBFRAME_SAMPLES
FFT_OFFSETS = (500, 2500, 4500, 6500, 8500, 10500, 12500, 14500)  # 8 ventanas/s (paso 125 ms)

# Bandas espectrales para N=512 a 16 kHz (df = 31.25 Hz por bin)
BIN_SUB_INI, BIN_SUB_FIN = 1, 6       # 31 – 156 Hz (bombo, bajo, pad grave)
BIN_VOZ_INI, BIN_VOZ_FIN = 8, 97      # 250 – 3000 Hz (formantes vocales)
BIN_AGU_INI, BIN_AGU_FIN = 115, 246   # 3594 – 7656 Hz (platillos, brillo banda)
BIN_FLUX_FIN = 161                    # hasta 5000 Hz para flujo espectral

_HANN_PY: tuple[float, ...] = tuple(
    0.5 * (1.0 - math.cos((2.0 * math.pi * i) / (FFT_SIZE - 1))) for i in range(FFT_SIZE)
)
_HANN_NP = _np.array(_HANN_PY, dtype=_np.float32) if _np is not None else None

# Bases DFT precalculadas para 3, 4, 5, 6 Hz sobre N=20 (fs_env = 20 Hz)
_DFT_SILAB_COS: tuple[tuple[float, ...], ...] = tuple(
    tuple(math.cos(2.0 * math.pi * k * n / SUBFRAMES_PER_SEC) for n in range(SUBFRAMES_PER_SEC))
    for k in (3, 4, 5, 6)
)
_DFT_SILAB_SIN: tuple[tuple[float, ...], ...] = tuple(
    tuple(math.sin(2.0 * math.pi * k * n / SUBFRAMES_PER_SEC) for n in range(SUBFRAMES_PER_SEC))
    for k in (3, 4, 5, 6)
)


@dataclass(frozen=True)
class RasgosSegundo:
    segundo: int
    rms_db: float
    ratio_sub: float
    ratio_voz: float
    ratio_agudos: float
    ratio_pausas: float
    dispersion_rms_db: float
    score_musica: float
    flujo_espectral: float = 0.5
    modulacion_silabica: float = 0.4


@dataclass(frozen=True)
class SegmentoAcustico:
    tipo: str  # "SILENCIO" | "MUSICA" | "VOZ"
    inicio_s: float
    fin_s: float
    score_medio: float


@dataclass
class ResultadoDeteccionAlabanza:
    duracion_s: float
    inicio_predica_s: float
    fin_predica_s: float
    confianza: float
    alerta_alabanza: str = ""
    tuvo_alabanza_inicial: bool = False
    tuvo_alabanza_final: bool = False
    segmentos: list[SegmentoAcustico] = field(default_factory=list)
    bloques_musica_intermedios: list[tuple[float, float]] = field(default_factory=list)
    scores_por_segundo: list[float] = field(default_factory=list)
    motor: str = "stdlib"


def _clamp01(x: float) -> float:
    return 0.0 if x <= 0.0 else (1.0 if x >= 1.0 else x)


def _rampa(valor: float, v0: float, v1: float) -> float:
    if v1 == v0:
        return 0.0
    return _clamp01((valor - v0) / (v1 - v0))


def _fft_radix2_potencia_py(frame: list[float]) -> list[float]:
    """FFT iterativa Radix-2 (N=512) en Python estándar; devuelve potencia de bins 0..N//2."""
    n = len(frame)
    a = [complex(x, 0.0) for x in frame]

    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            a[i], a[j] = a[j], a[i]

    longitud = 2
    while longitud <= n:
        ang = -2.0 * math.pi / longitud
        wlen = complex(math.cos(ang), math.sin(ang))
        mitad = longitud >> 1
        for i in range(0, n, longitud):
            w = 1.0 + 0.0j
            for k in range(mitad):
                u = a[i + k]
                v = a[i + k + mitad] * w
                a[i + k] = u + v
                a[i + k + mitad] = u - v
                w *= wlen
        longitud <<= 1

    mitad_n = n // 2 + 1
    return [(c.real * c.real + c.imag * c.imag) for c in a[:mitad_n]]


def _calcular_modulacion_silabica(env_lin: list[float]) -> float:
    """Mide energía de modulación silábica en 3–6 Hz sobre la envolvente vocal de 20 Hz."""
    n = len(env_lin)
    if n < 8:
        return 0.0
    mu = sum(env_lin) / n
    if mu < 1e-6:
        return 0.0
    norm = [(v - mu) / mu for v in env_lin]
    # Si n == 20 usamos las bases precalculadas; en fragmentos cortos usamos trig directa
    energia = 0.0
    if n == SUBFRAMES_PER_SEC:
        for cos_k, sin_k in zip(_DFT_SILAB_COS, _DFT_SILAB_SIN):
            re_v = sum(norm[i] * cos_k[i] for i in range(n))
            im_v = sum(norm[i] * sin_k[i] for i in range(n))
            energia += (re_v * re_v + im_v * im_v)
    else:
        for k in (3, 4, 5, 6):
            freq = k * n / SUBFRAMES_PER_SEC
            re_v = sum(norm[i] * math.cos(2.0 * math.pi * freq * i / n) for i in range(n))
            im_v = sum(norm[i] * math.sin(2.0 * math.pi * freq * i / n) for i in range(n))
            energia += (re_v * re_v + im_v * im_v)
    return round(math.sqrt(2.0 * energia / (n * n)), 4)


def _calcular_score_musica(
    ratio_sub: float,
    ratio_voz: float,
    ratio_agudos: float,
    ratio_pausas: float,
    dispersion_rms_db: float,
    flujo_espectral: float,
    modulacion_silabica: float,
) -> float:
    """Puntúa [0.0=habla pura .. 1.0=música/alabanza sostenida].

    Combina 7 señales ortogonales:
      - Bandas espectrales (sub-graves, agudos, no-voz): capturan banda completa.
      - Envolvente vocal pre-enfatizada (pausas, dispersión, modulación 3–6 Hz) + flujo espectral:
        capturan adoración suave/acústica/a capella Y protegen al predicador sobre pad suave.
    """
    c_sub = _rampa(ratio_sub, 0.12, 0.30)
    c_agudos = _rampa(ratio_agudos, 0.12, 0.30)
    c_no_voz = _rampa(0.72 - ratio_voz, 0.0, 0.30)
    c_sin_pausas = _rampa(0.20 - ratio_pausas, 0.0, 0.17)
    c_compresion = _rampa(5.2 - dispersion_rms_db, 0.0, 3.4)
    c_bajo_flujo = _rampa(0.36 - flujo_espectral, 0.0, 0.24)
    c_baja_mod = _rampa(0.28 - modulacion_silabica, 0.0, 0.20)
    score = (
        0.16 * c_sub
        + 0.10 * c_agudos
        + 0.10 * c_no_voz
        + 0.18 * c_sin_pausas
        + 0.16 * c_compresion
        + 0.15 * c_bajo_flujo
        + 0.15 * c_baja_mod
    )
    return round(_clamp01(score), 4)


def _extraer_rasgos_segundo_py(seg_idx: int, muestras_i16: array) -> RasgosSegundo:
    n = len(muestras_i16)
    if n < SUBFRAME_SAMPLES:
        return RasgosSegundo(seg_idx, -96.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0)

    inv = 1.0 / 32768.0
    floats = [s * inv for s in muestras_i16]

    # Señal vocal pre-enfatizada: atenúa pads/sub-graves < 250 Hz para leer sílabas del predicador
    hp = [0.0] * n
    hp[0] = floats[0]
    for i in range(1, n):
        hp[i] = floats[i] - 0.92 * floats[i - 1]

    energia_total = 0.0
    sub_dbs_hp: list[float] = []
    env_lin_hp: list[float] = []
    n_sub = n // SUBFRAME_SAMPLES
    for k in range(n_sub):
        ini = k * SUBFRAME_SAMPLES
        fin = ini + SUBFRAME_SAMPLES
        s2_raw = 0.0
        s2_hp = 0.0
        for j in range(ini, fin):
            xr = floats[j]
            xh = hp[j]
            s2_raw += xr * xr
            s2_hp += xh * xh
        energia_total += s2_raw
        rms_hp = math.sqrt(s2_hp / SUBFRAME_SAMPLES)
        env_lin_hp.append(rms_hp)
        sub_dbs_hp.append(max(-65.0, 20.0 * math.log10(rms_hp + 1e-12)))

    rms_total = math.sqrt(energia_total / max(1, n_sub * SUBFRAME_SAMPLES))
    rms_db = max(-96.0, 20.0 * math.log10(rms_total + 1e-12))

    media_db = sum(sub_dbs_hp) / len(sub_dbs_hp)
    var_db = sum((d - media_db) ** 2 for d in sub_dbs_hp) / len(sub_dbs_hp)
    dispersion_db = math.sqrt(var_db)

    ordenados = sorted(sub_dbs_hp)
    p85_db = ordenados[min(len(ordenados) - 1, int(0.85 * len(ordenados)))]
    umbral_pausa = max(-52.0, p85_db - 11.5)
    ratio_pausas = sum(1 for d in sub_dbs_hp if d <= umbral_pausa) / len(sub_dbs_hp)
    mod_silab = _calcular_modulacion_silabica(env_lin_hp)

    # Espectro + flujo espectral sobre 8 ventanas de 512 muestras
    e_sub = 0.0
    e_voz = 0.0
    e_agu = 0.0
    e_tot = 1e-12
    prev_mag_norm: list[float] | None = None
    flujos: list[float] = []

    for off in FFT_OFFSETS:
        if off + FFT_SIZE > n:
            continue
        ventana = [floats[off + i] * _HANN_PY[i] for i in range(FFT_SIZE)]
        pot = _fft_radix2_potencia_py(ventana)
        e_sub += sum(pot[BIN_SUB_INI:BIN_SUB_FIN])
        e_voz += sum(pot[BIN_VOZ_INI:BIN_VOZ_FIN])
        e_agu += sum(pot[BIN_AGU_INI:BIN_AGU_FIN])
        e_tot += sum(pot[1:])

        # Flujo espectral en banda vocal/armónica (bins 8..160 = 250..5000 Hz)
        mags = [math.sqrt(p) for p in pot[BIN_VOZ_INI:BIN_FLUX_FIN]]
        s_mag = sum(mags) + 1e-12
        mag_norm = [m / s_mag for m in mags]
        if prev_mag_norm is not None:
            flujos.append(0.5 * sum(abs(a - b) for a, b in zip(mag_norm, prev_mag_norm)))
        prev_mag_norm = mag_norm

    r_sub = e_sub / e_tot
    r_voz = e_voz / e_tot
    r_agu = e_agu / e_tot
    flujo = (sum(flujos) / len(flujos)) if flujos else 0.0
    score = _calcular_score_musica(r_sub, r_voz, r_agu, ratio_pausas, dispersion_db, flujo, mod_silab)
    return RasgosSegundo(seg_idx, rms_db, r_sub, r_voz, r_agu, ratio_pausas, dispersion_db, score, round(flujo, 4), mod_silab)


def _extraer_rasgos_segundo_np(seg_idx: int, raw_bytes: bytes) -> RasgosSegundo:
    assert _np is not None and _HANN_NP is not None
    arr = _np.frombuffer(raw_bytes, dtype=_np.int16).astype(_np.float32) * (1.0 / 32768.0)
    n = arr.shape[0]
    if n < SUBFRAME_SAMPLES:
        return RasgosSegundo(seg_idx, -96.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0)

    # Pre-énfasis vocal
    hp = _np.empty_like(arr)
    hp[0] = arr[0]
    hp[1:] = arr[1:] - 0.92 * arr[:-1]

    n_sub = n // SUBFRAME_SAMPLES
    bloques_hp = hp[: n_sub * SUBFRAME_SAMPLES].reshape(n_sub, SUBFRAME_SAMPLES)
    rms_sub_hp = _np.sqrt(_np.mean(bloques_hp * bloques_hp, axis=1) + 1e-12)
    sub_dbs_hp = _np.maximum(-65.0, 20.0 * _np.log10(rms_sub_hp))

    rms_total = float(_np.sqrt(_np.mean(arr * arr) + 1e-12))
    rms_db = max(-96.0, 20.0 * math.log10(rms_total))
    dispersion_db = float(_np.std(sub_dbs_hp))
    p85_db = float(_np.percentile(sub_dbs_hp, 85))
    umbral_pausa = max(-52.0, p85_db - 11.5)
    ratio_pausas = float(_np.mean(sub_dbs_hp <= umbral_pausa))
    mod_silab = _calcular_modulacion_silabica(rms_sub_hp.tolist())

    e_sub = 0.0
    e_voz = 0.0
    e_agu = 0.0
    e_tot = 1e-12
    prev_mag_norm = None
    flujos: list[float] = []

    for off in FFT_OFFSETS:
        if off + FFT_SIZE > n:
            continue
        spec = _np.fft.rfft(arr[off : off + FFT_SIZE] * _HANN_NP)
        pot = (spec.real * spec.real) + (spec.imag * spec.imag)
        e_sub += float(_np.sum(pot[BIN_SUB_INI:BIN_SUB_FIN]))
        e_voz += float(_np.sum(pot[BIN_VOZ_INI:BIN_VOZ_FIN]))
        e_agu += float(_np.sum(pot[BIN_AGU_INI:BIN_AGU_FIN]))
        e_tot += float(_np.sum(pot[1:]))

        mags = _np.sqrt(pot[BIN_VOZ_INI:BIN_FLUX_FIN])
        mag_norm = mags / (float(_np.sum(mags)) + 1e-12)
        if prev_mag_norm is not None:
            flujos.append(0.5 * float(_np.sum(_np.abs(mag_norm - prev_mag_norm))))
        prev_mag_norm = mag_norm

    r_sub = e_sub / e_tot
    r_voz = e_voz / e_tot
    r_agu = e_agu / e_tot
    flujo = (sum(flujos) / len(flujos)) if flujos else 0.0
    score = _calcular_score_musica(r_sub, r_voz, r_agu, ratio_pausas, dispersion_db, flujo, mod_silab)
    return RasgosSegundo(seg_idx, rms_db, r_sub, r_voz, r_agu, ratio_pausas, dispersion_db, score, round(flujo, 4), mod_silab)


def _suavizar_scores(rasgos: list[RasgosSegundo], umbral_silencio_db: float) -> list[float]:
    n = len(rasgos)
    if n == 0:
        return []
    radio = max(1, min(4, n // 12))
    suav: list[float] = []
    for i in range(n):
        if rasgos[i].rms_db < umbral_silencio_db:
            suav.append(0.0)
            continue
        lo = max(0, i - radio)
        hi = min(n, i + radio + 1)
        activos = [rasgos[j].score_musica for j in range(lo, hi) if rasgos[j].rms_db >= umbral_silencio_db]
        suav.append(round(sum(activos) / len(activos), 4) if activos else 0.0)
    return suav


def _clasificar_con_histeresis(
    rasgos: list[RasgosSegundo],
    suavizados: list[float],
    umbral_silencio_db: float,
    *,
    umbral_entrar_musica: float = 0.52,
    umbral_salir_musica: float = 0.40,
) -> list[str]:
    """Clasifica cada segundo en SILENCIO / MUSICA / VOZ con histéresis anti-rebote."""
    etiquetas: list[str] = []
    en_musica = False
    for r, sc in zip(rasgos, suavizados):
        if r.rms_db < umbral_silencio_db:
            etiquetas.append("SILENCIO")
            continue
        if en_musica:
            if sc <= umbral_salir_musica:
                en_musica = False
        else:
            if sc >= umbral_entrar_musica:
                en_musica = True
        etiquetas.append("MUSICA" if en_musica else "VOZ")

    # Rellenar pausas cortas de silencio (<= 12 s) entre dos bloques del mismo tipo
    n = len(etiquetas)
    i = 0
    while i < n:
        if etiquetas[i] != "SILENCIO":
            i += 1
            continue
        j = i
        while j < n and etiquetas[j] == "SILENCIO":
            j += 1
        izq = etiquetas[i - 1] if i > 0 else None
        der = etiquetas[j] if j < n else None
        if izq and der and izq == der and (j - i) <= 12:
            for k in range(i, j):
                etiquetas[k] = izq
        i = j

    # Eliminar micro-picos musicales aislados (< 6 s) rodeados de voz (ej. aplauso breve)
    i = 0
    while i < n:
        if etiquetas[i] != "MUSICA":
            i += 1
            continue
        j = i
        while j < n and etiquetas[j] == "MUSICA":
            j += 1
        izq = etiquetas[i - 1] if i > 0 else None
        der = etiquetas[j] if j < n else None
        if izq == "VOZ" and der == "VOZ" and (j - i) < 6:
            for k in range(i, j):
                etiquetas[k] = "VOZ"
        i = j
    return etiquetas


def _agrupar_segmentos(etiquetas: list[str], suavizados: list[float]) -> list[SegmentoAcustico]:
    if not etiquetas:
        return []
    segs: list[SegmentoAcustico] = []
    tipo_act = etiquetas[0]
    ini = 0
    for idx in range(1, len(etiquetas) + 1):
        if idx == len(etiquetas) or etiquetas[idx] != tipo_act:
            sc = sum(suavizados[ini:idx]) / max(1, idx - ini)
            segs.append(SegmentoAcustico(tipo_act, float(ini), float(idx), round(sc, 3)))
            if idx < len(etiquetas):
                tipo_act = etiquetas[idx]
                ini = idx
    return segs


def detectar_desde_rasgos(
    rasgos: list[RasgosSegundo],
    *,
    margen_inicio_anti_alabanza_s: float = 4.0,
    margen_fin_anti_alabanza_s: float = 4.0,
    min_duracion_predica_s: float = 300.0,
    bloque_musica_intermedia_alerta_s: float = 45.0,
    motor: str = "stdlib",
) -> ResultadoDeteccionAlabanza:
    """Ejecuta suavizado, histéresis, selección de prédica y alertas detalladas sobre rasgos."""
    duracion_total = float(len(rasgos))
    if not rasgos:
        return ResultadoDeteccionAlabanza(
            duracion_s=0.0,
            inicio_predica_s=0.0,
            fin_predica_s=0.0,
            confianza=0.0,
            alerta_alabanza="Audio vacío o ilegible; revisar manualmente.",
            motor=motor,
        )

    activos_db = sorted(r.rms_db for r in rasgos if r.rms_db > -70.0)
    if activos_db:
        p80 = activos_db[min(len(activos_db) - 1, int(0.80 * len(activos_db)))]
        umbral_silencio = max(-54.0, min(-42.0, p80 - 22.0))
    else:
        umbral_silencio = -48.0

    suav = _suavizar_scores(rasgos, umbral_silencio)
    etiquetas = _clasificar_con_histeresis(rasgos, suav, umbral_silencio)
    segmentos = _agrupar_segmentos(etiquetas, suav)

    candidatos: list[dict[str, Any]] = []
    actual: dict[str, Any] | None = None

    for seg in segmentos:
        dur = seg.fin_s - seg.inicio_s
        if seg.tipo == "VOZ":
            if actual is None:
                actual = {"inicio": seg.inicio_s, "fin": seg.fin_s, "voz_s": dur, "musica_int": []}
            else:
                actual["fin"] = seg.fin_s
                actual["voz_s"] += dur
        elif seg.tipo == "SILENCIO":
            if actual is not None and dur <= 25.0:
                actual["fin"] = seg.fin_s
            elif actual is not None:
                candidatos.append(actual)
                actual = None
        else:  # MUSICA
            if actual is not None:
                if dur < 12.0:
                    actual["fin"] = seg.fin_s
                    actual["musica_int"].append((seg.inicio_s, seg.fin_s))
                else:
                    candidatos.append(actual)
                    actual = None

    if actual is not None:
        candidatos.append(actual)

    if not candidatos:
        return ResultadoDeteccionAlabanza(
            duracion_s=duracion_total,
            inicio_predica_s=0.0,
            fin_predica_s=duracion_total,
            confianza=0.1,
            alerta_alabanza="No se detectó habla clara (posible grabación solo de música/alabanza o silencio); revisar manualmente.",
            tuvo_alabanza_inicial=any(s.tipo == "MUSICA" for s in segmentos),
            tuvo_alabanza_final=False,
            segmentos=segmentos,
            scores_por_segundo=suav,
            motor=motor,
        )

    mejor = max(candidatos, key=lambda c: c["voz_s"])
    ini_raw = float(mejor["inicio"])
    fin_raw = float(mejor["fin"])

    tuvo_musica_antes = any(
        s.tipo == "MUSICA" and s.fin_s <= ini_raw + 30.0 and (s.fin_s - s.inicio_s) >= 8.0
        for s in segmentos
    )
    tuvo_musica_despues = any(
        s.tipo == "MUSICA" and s.inicio_s >= fin_raw - 30.0 and (s.fin_s - s.inicio_s) >= 8.0
        for s in segmentos
    )

    margen_ini = float(margen_inicio_anti_alabanza_s) if tuvo_musica_antes else 0.0
    margen_fin = float(margen_fin_anti_alabanza_s) if tuvo_musica_despues else 0.0
    dur_bloque = fin_raw - ini_raw
    if margen_ini + margen_fin >= dur_bloque * 0.5:
        escala = (dur_bloque * 0.25) / max(1e-6, margen_ini + margen_fin)
        margen_ini *= escala
        margen_fin *= escala

    ini_final = round(min(duracion_total, max(0.0, ini_raw + margen_ini)), 2)
    fin_final = round(min(duracion_total, max(ini_final + 1.0, fin_raw - margen_fin)), 2)

    alertas: list[str] = []
    bloques_intermedios: list[tuple[float, float]] = []

    otros_largos = [
        c
        for c in candidatos
        if c is not mejor and c["voz_s"] >= max(15.0, min(min_duracion_predica_s * 0.4, mejor["voz_s"] * 0.35))
    ]
    for otro in otros_largos:
        es_antes = otro["fin"] <= mejor["inicio"]
        a, b = (otro["fin"], mejor["inicio"]) if es_antes else (mejor["fin"], otro["inicio"])
        mus_entre = [
            (s.inicio_s, s.fin_s)
            for s in segmentos
            if s.tipo == "MUSICA" and s.inicio_s >= a - 2.0 and s.fin_s <= b + 2.0
        ]
        bloques_intermedios.extend(mus_entre)
        if mus_entre:
            rangos_m = ", ".join(f"{formatear_mmss(x)}-{formatear_mmss(y)}" for x, y in mus_entre[:2])
            lado = "previo (posibles anuncios/ofrenda)" if es_antes else "posterior (posible llamado/testimonio)"
            alertas.append(
                f"Bloque {lado} en {formatear_mmss(otro['inicio'])}-{formatear_mmss(otro['fin'])} "
                f"separado por música ({rangos_m})"
            )

    for s in segmentos:
        if (
            s.tipo == "MUSICA"
            and s.inicio_s >= ini_final
            and s.fin_s <= fin_final
            and (s.fin_s - s.inicio_s) >= float(bloque_musica_intermedia_alerta_s)
        ):
            bloques_intermedios.append((s.inicio_s, s.fin_s))
            alertas.append(
                f"Música sostenida dentro de la prédica ({formatear_mmss(s.inicio_s)}-{formatear_mmss(s.fin_s)})"
            )

    i0 = max(0, int(ini_final))
    i1 = min(len(suav), max(i0 + 1, int(fin_final)))
    scores_dentro = [suav[k] for k in range(i0, i1) if rasgos[k].rms_db >= umbral_silencio]
    score_medio_voz = sum(scores_dentro) / len(scores_dentro) if scores_dentro else 0.5
    pureza_voz = _clamp01(1.0 - (score_medio_voz / 0.55))

    dur_final = fin_final - ini_final
    factor_dur = _clamp01(dur_final / max(1.0, min_duracion_predica_s)) if min_duracion_predica_s > 0 else 1.0
    confianza = round(_clamp01(0.75 * pureza_voz + 0.25 * (0.4 + 0.6 * factor_dur)), 3)
    if bloques_intermedios:
        confianza = round(max(0.25, confianza - 0.12), 3)

    if dur_final < float(min_duracion_predica_s):
        alertas.append(
            f"Corte corto ({formatear_mmss(dur_final)} < {formatear_mmss(min_duracion_predica_s)}); verificar inicio/fin"
        )
    if confianza < 0.65:
        alertas.append(f"Confianza moderada/baja ({confianza:.2f}); verificar ausencia de alabanza")

    return ResultadoDeteccionAlabanza(
        duracion_s=duracion_total,
        inicio_predica_s=ini_final,
        fin_predica_s=fin_final,
        confianza=confianza,
        alerta_alabanza="; ".join(dict.fromkeys(alertas)),
        tuvo_alabanza_inicial=tuvo_musica_antes,
        tuvo_alabanza_final=tuvo_musica_despues,
        segmentos=segmentos,
        bloques_musica_intermedios=bloques_intermedios,
        scores_por_segundo=suav,
        motor=motor,
    )


def analizar_pcm_stream(
    bloques_pcm_s16le: Iterable[bytes],
    *,
    usar_numpy: bool | None = None,
    margen_inicio_anti_alabanza_s: float = 4.0,
    margen_fin_anti_alabanza_s: float = 4.0,
    min_duracion_predica_s: float = 300.0,
    bloque_musica_intermedia_alerta_s: float = 45.0,
) -> ResultadoDeteccionAlabanza:
    """Analiza un flujo de bytes PCM s16le 16 kHz mono (en bloques arbitrarios)."""
    con_np = (_np is not None) if usar_numpy is None else (bool(usar_numpy) and _np is not None)
    motor = "numpy" if con_np else "stdlib"

    bytes_por_seg = SAMPLE_RATE * 2
    buf = bytearray()
    rasgos: list[RasgosSegundo] = []
    seg_idx = 0

    for chunk in bloques_pcm_s16le:
        if not chunk:
            continue
        buf.extend(chunk)
        while len(buf) >= bytes_por_seg:
            ventana_bytes = bytes(buf[:bytes_por_seg])
            del buf[:bytes_por_seg]
            if con_np:
                rasgos.append(_extraer_rasgos_segundo_np(seg_idx, ventana_bytes))
            else:
                muestras = array("h")
                muestras.frombytes(ventana_bytes)
                if sys.byteorder != "little":
                    muestras.byteswap()
                rasgos.append(_extraer_rasgos_segundo_py(seg_idx, muestras))
            seg_idx += 1

    if len(buf) >= bytes_por_seg // 2:
        resto = bytes(buf[: (len(buf) // 2) * 2])
        if con_np:
            rasgos.append(_extraer_rasgos_segundo_np(seg_idx, resto))
        else:
            muestras = array("h")
            muestras.frombytes(resto)
            if sys.byteorder != "little":
                muestras.byteswap()
            rasgos.append(_extraer_rasgos_segundo_py(seg_idx, muestras))

    return detectar_desde_rasgos(
        rasgos,
        margen_inicio_anti_alabanza_s=margen_inicio_anti_alabanza_s,
        margen_fin_anti_alabanza_s=margen_fin_anti_alabanza_s,
        min_duracion_predica_s=min_duracion_predica_s,
        bloque_musica_intermedia_alerta_s=bloque_musica_intermedia_alerta_s,
        motor=motor,
    )


def analizar_archivo_audio(
    ruta_media: str | Path,
    *,
    usar_numpy: bool | None = None,
    margen_inicio_anti_alabanza_s: float = 4.0,
    margen_fin_anti_alabanza_s: float = 4.0,
    min_duracion_predica_s: float = 300.0,
    bloque_musica_intermedia_alerta_s: float = 45.0,
) -> ResultadoDeteccionAlabanza:
    """Extrae audio 16 kHz mono en streaming con FFmpeg y detecta el bloque de prédica."""
    ffmpeg = find_ffmpeg()
    cmd = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(ruta_media),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE),
        "-f",
        "s16le",
        "-acodec",
        "pcm_s16le",
        "pipe:1",
    ]

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdout is not None

    def _leer_chunks() -> Iterable[bytes]:
        tam_lectura = SAMPLE_RATE * 2 * 4  # 128 KB por lectura
        while True:
            data = proc.stdout.read(tam_lectura)
            if not data:
                break
            yield data

    try:
        res = analizar_pcm_stream(
            _leer_chunks(),
            usar_numpy=usar_numpy,
            margen_inicio_anti_alabanza_s=margen_inicio_anti_alabanza_s,
            margen_fin_anti_alabanza_s=margen_fin_anti_alabanza_s,
            min_duracion_predica_s=min_duracion_predica_s,
            bloque_musica_intermedia_alerta_s=bloque_musica_intermedia_alerta_s,
        )
    finally:
        if proc.stdout:
            proc.stdout.close()
        stderr_data = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
        if proc.stderr:
            proc.stderr.close()
        rc = proc.wait()

    if rc != 0 and res.duracion_s <= 0:
        raise RuntimeError(f"FFmpeg falló al decodificar audio de {ruta_media}: {stderr_data.strip()[:300]}")
    return res
