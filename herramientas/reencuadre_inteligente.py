"""Reencuadre Inteligente 16:9 -> 9:16 con Seguidor de Rostros (0 VRAM en tracking, < 200 MB RAM).

Convierte clips horizontales largos o cortos (prédicas, entrevistas, podcasts, charlas con
movimiento intenso) a vertical 9:16 (1080x1920) sin calentar ni saturar la GPU:

  Pasada 1 (CPU en streaming, O(1) RAM, 0 MB VRAM):
    - Decodifica un proxy liviano (480x270 @ 6 fps por defecto) en tubería FFmpeg.
    - Detecta cortes de cámara (histograma HSV + luma) para cortar limpio en vez de marear.
    - Detecta rostros + 5 landmarks (ojos, nariz, boca) con OpenCV YuNet ONNX (~230 KB, MIT).
      Si no hay red para bajar YuNet, cae automáticamente a Haar Cascade de OpenCV.
    - Si hay 2+ personas (podcast/entrevista), soporta corte limpio al hablante activo
      (`podcast_corte`) o pantalla dividida vertical (`split_50_50`).
    - Calcula una cámara virtual cinematográfica por toma con:
        * Look-ahead (anticipa el movimiento antes de que ocurra)
        * Zona muerta (deadzone: elimina micro-temblores cuando solo cabecea/gesticula)
        * Amortiguación crítica + velocidad máxima (sigue caminatas completas sin cortar cabeza)
        * Regla de tercios vertical por encima de los subtítulos (top: 1288 px en 9:16)
    - Guarda `*_track.json` + hoja diagnóstica `*_qa_encuadre.jpg` (6 momentos con cajas).

  Pasada 2 (FFmpeg nativo + h264_nvenc seek-exacto, 0 frames de vídeo pasando por Python):
    - Aplica `sendcmd` + filtro `crop` + `scale=1080:1920:flags=lanczos` directo en FFmpeg.
    - Exporta MP4 30 fps seek-exacto (`-g 15 -bf 0`, `yuv420p`, `+faststart`, audio 48 kHz).

Uso:
  python herramientas/reencuadre_inteligente.py --entrada charla.mp4 --salida short.mp4
  python herramientas/reencuadre_inteligente.py --entrada charla.mp4 --inicio 120.5 --fin 185.0 --salida clip01.mp4
  python herramientas/reencuadre_inteligente.py --entrada podcast.mp4 --modo podcast_corte --salida clip_pod.mp4
  python herramientas/reencuadre_inteligente.py --entrada charla.mp4 --solo-analisis --salida clip01.mp4
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _entorno import asegurar_cv2_en_cli, find_ffmpeg, probe_media
from _gpu_guard import GuardiaTermica, TurnoGPU

MODELS_DIR = HERE / "mejora-aroll" / "modelos_rostro"
YUNET_FILENAME = "face_detection_yunet_2023mar.onnx"
YUNET_URLS = (
    "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx",
)

MODOS_VALIDOS = ("auto", "principal", "podcast_corte", "split_50_50")


def escapar_ruta_filtro_ffmpeg(ruta: Path) -> str:
    """Escapa una ruta de archivo para usar dentro de `sendcmd=f='...'` en FFmpeg Windows/POSIX."""
    s = str(ruta.resolve()).replace("\\", "/")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    return s


def asegurar_modelo_yunet(models_dir: Path = MODELS_DIR) -> Path | None:
    """Devuelve ruta al ONNX local de YuNet (~230 KB), descargándolo una única vez si hace falta."""
    models_dir.mkdir(parents=True, exist_ok=True)
    destino = models_dir / YUNET_FILENAME
    if destino.is_file() and destino.stat().st_size > 50_000:
        return destino
    if os.environ.get("ESTUDIO_SIN_RED") == "1":
        return None
    tmp = destino.with_suffix(".onnx.part")
    for url in YUNET_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "FabricaVideoEstudio/3.1"})
            with urllib.request.urlopen(req, timeout=25) as resp, tmp.open("wb") as out:
                out.write(resp.read())
            if tmp.is_file() and tmp.stat().st_size > 50_000:
                tmp.replace(destino)
                print(f"[Reencuadre] Modelo YuNet descargado ({destino.stat().st_size // 1024} KB): {destino.name}", flush=True)
                return destino
        except Exception:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
            continue
    return None


def _crear_detector_rostros(scan_w: int, scan_h: int, score_threshold: float = 0.60):
    """Inicializa YuNet (preferido) o Haar Cascade (fallback offline) sobre resolución proxy."""
    import cv2

    yunet_path = asegurar_modelo_yunet()
    if yunet_path is not None and hasattr(cv2, "FaceDetectorYN"):
        det = cv2.FaceDetectorYN.create(
            str(yunet_path),
            "",
            (int(scan_w), int(scan_h)),
            float(score_threshold),
            0.30,
            20,
        )
        return ("yunet", det)

    haar_xml = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    cascade = cv2.CascadeClassifier(str(haar_xml))
    return ("haar", cascade)


def _detectar_rostros_frame(
    frame_bgr,
    detector_tuple: tuple[str, Any],
    prev_gray,
) -> tuple[list[dict[str, float]], Any]:
    """Devuelve lista de rostros normalizados en coords proxy + versión gris para actividad oral."""
    import cv2
    import numpy as np

    tipo, det = detector_tuple
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    h, w = frame_bgr.shape[:2]
    rostros: list[dict[str, float]] = []

    if tipo == "yunet":
        det.setInputSize((w, h))
        _, faces = det.detect(frame_bgr)
        if faces is not None:
            for f in faces:
                x, y, bw, bh = float(f[0]), float(f[1]), float(f[2]), float(f[3])
                if bw < 10 or bh < 10:
                    continue
                conf = float(f[14]) if len(f) > 14 else 0.8
                re_x, re_y = float(f[4]), float(f[5])
                le_x, le_y = float(f[6]), float(f[7])
                rm_x, rm_y = float(f[10]), float(f[11])
                lm_x, lm_y = float(f[12]), float(f[13])
                eye_y = 0.5 * (re_y + le_y)
                mouth_cx = 0.5 * (rm_x + lm_x)
                mouth_cy = 0.5 * (rm_y + lm_y)
                mouth_w = max(8.0, abs(lm_x - rm_x) * 1.35)
                mouth_h = max(6.0, bh * 0.24)
                lip_act = _medir_actividad_boca(gray, prev_gray, mouth_cx, mouth_cy, mouth_w, mouth_h)
                rostros.append(
                    {
                        "x": x,
                        "y": y,
                        "w": bw,
                        "h": bh,
                        "cx": x + bw * 0.5,
                        "cy": y + bh * 0.5,
                        "eye_y": eye_y,
                        "area": bw * bh,
                        "conf": conf,
                        "lip_activity": lip_act,
                    }
                )
    else:
        rects = det.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(22, 22))
        for (x, y, bw, bh) in rects:
            cx, cy = float(x + bw * 0.5), float(y + bh * 0.5)
            lip_act = _medir_actividad_boca(gray, prev_gray, cx, float(y + bh * 0.72), float(bw * 0.45), float(bh * 0.22))
            rostros.append(
                {
                    "x": float(x),
                    "y": float(y),
                    "w": float(bw),
                    "h": float(bh),
                    "cx": cx,
                    "cy": cy,
                    "eye_y": float(y + bh * 0.36),
                    "area": float(bw * bh),
                    "conf": 0.75,
                    "lip_activity": lip_act,
                }
            )

    rostros.sort(key=lambda r: r["area"] * r["conf"], reverse=True)
    return rostros, gray


def _medir_actividad_boca(gray, prev_gray, cx: float, cy: float, mw: float, mh: float) -> float:
    """Estima movimiento local en zona oral (0..1) para identificar hablante activo en entrevistas."""
    import numpy as np

    if prev_gray is None:
        return 0.0
    h, w = gray.shape[:2]
    x0 = max(0, int(round(cx - mw * 0.5)))
    x1 = min(w, int(round(cx + mw * 0.5)))
    y0 = max(0, int(round(cy - mh * 0.5)))
    y1 = min(h, int(round(cy + mh * 0.5)))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return 0.0
    roi_cur = gray[y0:y1, x0:x1].astype(np.float32)
    roi_prev = prev_gray[y0:y1, x0:x1].astype(np.float32)
    diff = float(np.mean(np.abs(roi_cur - roi_prev)))
    return min(1.0, diff / 28.0)


def _es_corte_escena(frame_bgr, prev_hist, prev_gray) -> tuple[bool, Any]:
    """Detecta cambios de plano usando histograma HSV + diferencia media de luma."""
    import cv2
    import numpy as np

    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    if prev_hist is None or prev_gray is None:
        return False, hist
    bhatt = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA))
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    mad = float(np.mean(np.abs(gray.astype(np.float32) - prev_gray.astype(np.float32))))
    es_corte = (bhatt > 0.37 and mad > 14.0) or (mad > 32.0 and bhatt > 0.24)
    return es_corte, hist


def _centro_movimiento_respaldo(gray, prev_gray, prev_cx_norm: float) -> float | None:
    """Si el sujeto se gira de espaldas, sigue su masa de movimiento en la mitad superior."""
    import numpy as np

    if prev_gray is None:
        return None
    h, w = gray.shape[:2]
    diff = np.abs(gray[: int(h * 0.72), :].astype(np.float32) - prev_gray[: int(h * 0.72), :].astype(np.float32))
    mask = diff > 16.0
    ratio = float(mask.mean())
    # Ignorar si está totalmente quieto o si toda la cámara se movió (paneo global)
    if ratio < 0.004 or ratio > 0.45:
        return None
    xs = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
    # Ponderar cerca de la última posición conocida para ignorar público/fondo lejano
    prox = np.exp(-0.5 * ((xs - prev_cx_norm) / 0.24) ** 2)
    pesos = (diff * mask) * prox
    suma = float(pesos.sum())
    if suma < 250.0:
        return None
    return float((pesos * xs).sum() / suma)


def calcular_dimensiones_crop(
    src_w: int,
    src_h: int,
    target_ar: float = 9.0 / 16.0,
    zoom_extra: float = 1.0,
) -> tuple[int, int]:
    """Calcula (crop_w, crop_h) pares dentro de (src_w, src_h) respetando aspect ratio y zoom."""
    zoom = max(1.0, min(2.0, float(zoom_extra)))
    src_ar = src_w / float(max(1, src_h))
    if src_ar >= target_ar:
        base_h = float(src_h)
        base_w = base_h * target_ar
    else:
        base_w = float(src_w)
        base_h = base_w / target_ar
    crop_w = int(round(base_w / zoom))
    crop_h = int(round(base_h / zoom))
    crop_w = max(2, min(src_w, crop_w - (crop_w % 2)))
    crop_h = max(2, min(src_h, crop_h - (crop_h % 2)))
    return crop_w, crop_h


def _interp_1d(xs_out: list[float], xs_ref: list[float], ys_ref: list[float]) -> list[float]:
    """Interpolación lineal 1D pura en Python (equivalente a np.interp, 0 dependencias)."""
    if not xs_ref:
        return [0.0] * len(xs_out)
    n_ref = len(xs_ref)
    if n_ref == 1:
        return [float(ys_ref[0])] * len(xs_out)
    out: list[float] = []
    j = 0
    for x in xs_out:
        if x <= xs_ref[0]:
            out.append(float(ys_ref[0]))
            continue
        if x >= xs_ref[-1]:
            out.append(float(ys_ref[-1]))
            continue
        while j + 1 < n_ref and xs_ref[j + 1] < x:
            j += 1
        x0, x1 = xs_ref[j], xs_ref[j + 1]
        y0, y1 = ys_ref[j], ys_ref[j + 1]
        t = (x - x0) / max(1e-9, x1 - x0)
        out.append(float(y0 + t * (y1 - y0)))
    return out


def planificar_camara_virtual(
    muestras: list[dict[str, Any]],
    *,
    src_w: int,
    src_h: int,
    crop_w: int,
    crop_h: int,
    fps_salida: float = 30.0,
    duracion_s: float | None = None,
    modo: str = "auto",
    deadzone_frac: float = 0.08,
    lookahead_s: float = 0.22,
    max_vel_frac_s: float = 0.42,
    suavizado_hz: float = 2.6,
    min_hold_hablante_s: float = 1.4,
    eye_target_rel: float = 0.32,
) -> dict[str, Any]:
    """Convierte muestras dispersas (pasada 1) en trayectoria cinematográfica 30 fps por toma.

    100 % Python puro: determinista, sin dependencias externas ni GPU.
    """
    if modo not in MODOS_VALIDOS:
        raise ValueError(f"Modo inválido '{modo}'. Válidos: {', '.join(MODOS_VALIDOS)}")

    if not muestras:
        n_frames = max(1, int(round((duracion_s or 1.0) * fps_salida)))
        cx0 = src_w * 0.5
        cy0 = src_h * 0.5
        return {
            "modo_efectivo": "principal",
            "n_frames": n_frames,
            "fps": fps_salida,
            "cortes_frame": [0],
            "cx": [round(cx0, 2)] * n_frames,
            "cy": [round(cy0, 2)] * n_frames,
            "split_top_cx": None,
            "split_bot_cx": None,
        }

    t_fin = float(duracion_s) if (duracion_s and duracion_s > 0) else max(float(muestras[-1]["t"]) + 0.2, 0.5)
    n_frames = max(1, int(round(t_fin * fps_salida)))
    tiempos_out = [i / float(fps_salida) for i in range(n_frames)]

    # Detectar si el clip tiene 2 rostros grandes persistentes (para modo auto / split)
    frames_dos_rostros = sum(
        1
        for m in muestras
        if len(m.get("rostros") or []) >= 2
        and abs(m["rostros"][0]["cx_norm"] - m["rostros"][1]["cx_norm"]) > 0.18
        and m["rostros"][1]["area_norm"] >= m["rostros"][0]["area_norm"] * 0.35
    )
    ratio_dos = frames_dos_rostros / max(1, len(muestras))
    modo_efectivo = modo
    if modo == "auto":
        modo_efectivo = "podcast_corte" if ratio_dos >= 0.40 else "principal"

    # Identificar índices de corte de escena en muestras
    cortes_idx = [0]
    for idx, m in enumerate(muestras):
        if idx > 0 and m.get("corte"):
            cortes_idx.append(idx)
    cortes_idx.append(len(muestras))

    # Si es split_50_50, calculamos dos trayectorias independientes (izquierda arriba, derecha abajo)
    if modo_efectivo == "split_50_50":
        top_raw_t: list[float] = []
        top_raw_x: list[float] = []
        bot_raw_t: list[float] = []
        bot_raw_x: list[float] = []
        for m in muestras:
            rs = sorted(m.get("rostros") or [], key=lambda r: r["cx_norm"])
            if len(rs) >= 2:
                top_raw_t.append(float(m["t"]))
                top_raw_x.append(float(rs[0]["cx_norm"]) * src_w)
                bot_raw_t.append(float(m["t"]))
                bot_raw_x.append(float(rs[-1]["cx_norm"]) * src_w)
            elif len(rs) == 1:
                r = rs[0]
                if r["cx_norm"] < 0.5:
                    top_raw_t.append(float(m["t"]))
                    top_raw_x.append(float(r["cx_norm"]) * src_w)
                else:
                    bot_raw_t.append(float(m["t"]))
                    bot_raw_x.append(float(r["cx_norm"]) * src_w)

        def _interp_suave(ts: list[float], xs: list[float], default_x: float) -> list[float]:
            if not ts:
                return [float(default_x)] * n_frames
            arr = _interp_1d(tiempos_out, ts, xs)
            return _aplicar_camara_tramo(
                arr,
                fps=fps_salida,
                deadzone_px=crop_w * deadzone_frac,
                lookahead_s=lookahead_s,
                max_vel_px_s=src_w * max_vel_frac_s,
                suavizado_hz=suavizado_hz,
            )

        top_cx = _interp_suave(top_raw_t, top_raw_x, src_w * 0.28)
        bot_cx = _interp_suave(bot_raw_t, bot_raw_x, src_w * 0.72)
        return {
            "modo_efectivo": "split_50_50",
            "n_frames": n_frames,
            "fps": fps_salida,
            "cortes_frame": sorted({int(round(muestras[i]["t"] * fps_salida)) for i in cortes_idx[:-1]}),
            "cx": [round(float(src_w * 0.5), 2)] * n_frames,
            "cy": [round(float(src_h * 0.5), 2)] * n_frames,
            "split_top_cx": [round(float(v), 2) for v in top_cx],
            "split_bot_cx": [round(float(v), 2) for v in bot_cx],
        }

    # Trayectoria principal o podcast_corte: procesamos toma a toma (cada corte reinicia cámara)
    cx_out = [src_w * 0.5] * n_frames
    cy_out = [src_h * 0.5] * n_frames
    cortes_frame: list[int] = [0]

    for seg_i in range(len(cortes_idx) - 1):
        a = cortes_idx[seg_i]
        b = cortes_idx[seg_i + 1]
        tramo = muestras[a:b]
        if not tramo:
            continue
        t0 = float(tramo[0]["t"]) if seg_i > 0 else 0.0
        t1 = float(muestras[b]["t"]) if b < len(muestras) else t_fin
        f0 = max(0, min(n_frames - 1, int(round(t0 * fps_salida))))
        f1 = max(f0 + 1, min(n_frames, int(round(t1 * fps_salida))))
        if f0 > 0 and f0 not in cortes_frame:
            cortes_frame.append(f0)

        if modo_efectivo == "podcast_corte":
            subtramos = _dividir_por_hablante(tramo, min_hold_s=min_hold_hablante_s)
        else:
            subtramos = [(tramo, None)]

        for sub_idx, (sub, lado_fijo) in enumerate(subtramos):
            st0 = float(sub[0]["t"]) if (seg_i > 0 or sub_idx > 0) else 0.0
            st1 = float(subtramos[sub_idx + 1][0][0]["t"]) if (sub_idx + 1 < len(subtramos)) else t1
            sf0 = max(f0, min(f1 - 1, int(round(st0 * fps_salida))))
            sf1 = max(sf0 + 1, min(f1, int(round(st1 * fps_salida))))
            if sf0 > 0 and sf0 not in cortes_frame:
                cortes_frame.append(sf0)

            ts_det: list[float] = []
            xs_det: list[float] = []
            ys_det: list[float] = []
            prev_x = src_w * 0.5
            for m in sub:
                elegido = _elegir_rostro_tramo(m.get("rostros") or [], prev_x / float(src_w), lado_fijo=lado_fijo)
                if elegido is not None:
                    rx = float(elegido["cx_norm"]) * src_w
                    eye_y_px = float(elegido.get("eye_y_norm", elegido["cy_norm"])) * src_h
                    ry = eye_y_px + (0.5 - eye_target_rel) * crop_h
                    ts_det.append(float(m["t"]))
                    xs_det.append(rx)
                    ys_det.append(ry)
                    prev_x = rx
                elif m.get("motion_cx_norm") is not None and lado_fijo is None:
                    rx = float(m["motion_cx_norm"]) * src_w
                    ts_det.append(float(m["t"]))
                    xs_det.append(rx)
                    ys_det.append(ys_det[-1] if ys_det else src_h * 0.5)
                    prev_x = rx

            t_seg = tiempos_out[sf0:sf1]
            if ts_det:
                raw_x = _interp_1d(t_seg, ts_det, xs_det)
                raw_y = _interp_1d(t_seg, ts_det, ys_det)
                cx_seg = _aplicar_camara_tramo(
                    raw_x,
                    fps=fps_salida,
                    deadzone_px=crop_w * deadzone_frac,
                    lookahead_s=lookahead_s,
                    max_vel_px_s=src_w * max_vel_frac_s,
                    suavizado_hz=suavizado_hz,
                )
                cy_seg = _aplicar_camara_tramo(
                    raw_y,
                    fps=fps_salida,
                    deadzone_px=crop_h * (deadzone_frac * 1.15),
                    lookahead_s=lookahead_s,
                    max_vel_px_s=src_h * (max_vel_frac_s * 0.6),
                    suavizado_hz=suavizado_hz * 0.85,
                )
                cx_out[sf0:sf1] = cx_seg
                cy_out[sf0:sf1] = cy_seg
            else:
                cx_out[sf0:sf1] = [src_w * 0.5] * (sf1 - sf0)
                cy_out[sf0:sf1] = [src_h * 0.5] * (sf1 - sf0)

    # Acotar centros para que la ventana [cx - crop_w/2, cx + crop_w/2] nunca salga del vídeo
    min_cx = crop_w * 0.5
    max_cx = max(min_cx, src_w - crop_w * 0.5)
    min_cy = crop_h * 0.5
    max_cy = max(min_cy, src_h - crop_h * 0.5)
    cx_clamped = [round(max(min_cx, min(max_cx, v)), 2) for v in cx_out]
    cy_clamped = [round(max(min_cy, min(max_cy, v)), 2) for v in cy_out]

    return {
        "modo_efectivo": modo_efectivo,
        "n_frames": n_frames,
        "fps": fps_salida,
        "cortes_frame": sorted(set(cortes_frame)),
        "cx": cx_clamped,
        "cy": cy_clamped,
        "split_top_cx": None,
        "split_bot_cx": None,
    }


def _elegir_rostro_tramo(
    rostros: list[dict[str, float]],
    prev_cx_norm: float,
    lado_fijo: str | None = None,
) -> dict[str, float] | None:
    if not rostros:
        return None
    candidatos = rostros
    if lado_fijo == "izq":
        izq = [r for r in rostros if r["cx_norm"] <= 0.55]
        if izq:
            candidatos = izq
    elif lado_fijo == "der":
        der = [r for r in rostros if r["cx_norm"] >= 0.45]
        if der:
            candidatos = der

    best = None
    best_score = -1e9
    for r in candidatos:
        dist_prev = abs(float(r["cx_norm"]) - prev_cx_norm)
        # Priorizar área grande + confianza + cercanía temporal (sin penalizar extremos de tarima)
        score = float(r["area_norm"]) * 100.0 * float(r.get("conf", 0.8)) - dist_prev * 2.2
        if score > best_score:
            best_score = score
            best = r
    return best


def _dividir_por_hablante(
    tramo: list[dict[str, Any]],
    min_hold_s: float = 1.4,
) -> list[tuple[list[dict[str, Any]], str | None]]:
    """En planos de 2 personas, alterna cortes limpios entre lado izq y der según actividad oral."""
    if len(tramo) < 4:
        return [(tramo, None)]

    # Comprobar si en este tramo realmente coexisten 2 personas
    con_dos = sum(1 for m in tramo if len(m.get("rostros") or []) >= 2)
    if con_dos < max(2, int(len(tramo) * 0.25)):
        return [(tramo, None)]

    lados: list[str] = []
    actual = "izq"
    ultimo_cambio_t = float(tramo[0]["t"])
    acum_izq = 0.0
    acum_der = 0.0

    for m in tramo:
        rs = sorted(m.get("rostros") or [], key=lambda r: r["cx_norm"])
        t = float(m["t"])
        if len(rs) >= 2:
            act_l = float(rs[0].get("lip_activity", 0.0)) + float(rs[0]["area_norm"]) * 0.15
            act_r = float(rs[-1].get("lip_activity", 0.0)) + float(rs[-1]["area_norm"]) * 0.15
            acum_izq = acum_izq * 0.65 + act_l * 0.35
            acum_der = acum_der * 0.65 + act_r * 0.35
            deseado = "izq" if acum_izq >= acum_der else "der"
            margen = abs(acum_izq - acum_der)
            if deseado != actual and margen > 0.04 and (t - ultimo_cambio_t) >= min_hold_s:
                actual = deseado
                ultimo_cambio_t = t
        elif len(rs) == 1:
            deseado = "izq" if rs[0]["cx_norm"] < 0.5 else "der"
            if deseado != actual and (t - ultimo_cambio_t) >= min_hold_s:
                actual = deseado
                ultimo_cambio_t = t
        lados.append(actual)

    grupos: list[tuple[list[dict[str, Any]], str | None]] = []
    ini = 0
    for i in range(1, len(tramo)):
        if lados[i] != lados[ini]:
            grupos.append((tramo[ini:i], lados[ini]))
            ini = i
    grupos.append((tramo[ini:], lados[ini]))
    return grupos


def _aplicar_camara_tramo(
    raw_pos: list[float],
    *,
    fps: float,
    deadzone_px: float,
    lookahead_s: float,
    max_vel_px_s: float,
    suavizado_hz: float,
) -> list[float]:
    """Simula un operador de cámara real: look-ahead + deadzone + resorte amortiguado con vel máx."""
    n = len(raw_pos)
    if n <= 1:
        return list(raw_pos)

    dt = 1.0 / max(1.0, float(fps))
    shift = int(round(max(0.0, float(lookahead_s)) * fps))
    if 0 < shift < n:
        objetivo = list(raw_pos[shift:]) + [float(raw_pos[-1])] * shift
    else:
        objetivo = list(raw_pos)

    cam: list[float] = [0.0] * n
    pos = float(raw_pos[0])
    vel = 0.0
    omega = 2.0 * math.pi * max(0.35, float(suavizado_hz))
    dz = max(0.0, float(deadzone_px))
    max_v = max(20.0, float(max_vel_px_s))

    for i in range(n):
        tgt = float(objetivo[i])
        err = tgt - pos
        if abs(err) <= dz:
            eff_tgt = pos
        else:
            eff_tgt = tgt - math.copysign(dz, err)

        acc = (omega * omega) * (eff_tgt - pos) - (2.0 * omega) * vel
        vel = max(-max_v, min(max_v, vel + acc * dt))
        pos = pos + vel * dt
        cam[i] = pos

    return cam


def construir_sendcmd(
    cx_list: list[float],
    cy_list: list[float],
    *,
    src_w: int,
    src_h: int,
    crop_w: int,
    crop_h: int,
    fps: float = 30.0,
    target_filter: str = "crop@rc",
    min_delta_px: int = 1,
) -> str:
    """Genera archivo de comandos `sendcmd` compacto para FFmpeg `crop` (0 copias Python)."""
    max_x = max(0, src_w - crop_w)
    max_y = max(0, src_h - crop_h)
    lineas: list[str] = []
    last_x: int | None = None
    last_y: int | None = None

    for idx, (cx, cy) in enumerate(zip(cx_list, cy_list)):
        x = max(0, min(max_x, int(round(cx - crop_w * 0.5))))
        y = max(0, min(max_y, int(round(cy - crop_h * 0.5))))
        if last_x is None:
            lineas.append(f"0.0000 {target_filter} x {x}, {target_filter} y {y};")
            last_x, last_y = x, y
            continue
        cambios = []
        if abs(x - last_x) >= min_delta_px:
            cambios.append(f"{target_filter} x {x}")
            last_x = x
        if abs(y - last_y) >= min_delta_px:
            cambios.append(f"{target_filter} y {y}")
            last_y = y
        if cambios:
            t_s = idx / float(fps)
            lineas.append(f"{t_s:.4f} {', '.join(cambios)};")

    return "\n".join(lineas) + "\n"


def analizar_video_streaming(
    entrada: Path,
    *,
    inicio: float = 0.0,
    fin: float | None = None,
    scan_fps: float = 6.0,
    scan_w: int = 480,
    score_threshold: float = 0.60,
) -> dict[str, Any]:
    """Pasada 1: lee vídeo en streaming a baja resolución en CPU (0 VRAM, < 150 MB RAM)."""
    import numpy as np

    info = probe_media(entrada)
    if not info["has_video"] or info["width"] <= 0 or info["height"] <= 0:
        raise ValueError(f"El archivo no contiene vídeo válido: {entrada}")

    src_w, src_h = int(info["width"]), int(info["height"])
    dur_total = float(info["duration"])
    t_ini = max(0.0, float(inicio))
    t_fin = min(dur_total, float(fin)) if (fin is not None and dur_total > 0) else (float(fin) if fin is not None else dur_total)
    dur_tramo = max(0.2, t_fin - t_ini) if t_fin > t_ini else dur_total

    sw = min(int(scan_w), src_w)
    sw = max(160, sw - (sw % 2))
    sh = int(round(sw * src_h / float(src_w)))
    sh = max(90, sh - (sh % 2))

    detector = _crear_detector_rostros(sw, sh, score_threshold=score_threshold)
    ffmpeg = find_ffmpeg()

    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error"]
    if t_ini > 0:
        cmd.extend(["-ss", f"{t_ini:.3f}"])
    cmd.extend(["-i", str(entrada)])
    if fin is not None and t_fin > t_ini:
        cmd.extend(["-t", f"{t_fin - t_ini:.3f}"])
    cmd.extend(
        [
            "-vf",
            f"scale={sw}:{sh},fps={float(scan_fps):.3f}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-",
        ]
    )

    frame_bytes = sw * sh * 3
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdout is not None

    muestras: list[dict[str, Any]] = []
    prev_hist = None
    prev_gray = None
    prev_cx_norm = 0.5
    ultimo_corte_t = -99.0
    k = 0

    try:
        while True:
            chunk = proc.stdout.read(frame_bytes)
            if len(chunk) < frame_bytes:
                break
            frame = np.frombuffer(chunk, dtype=np.uint8).reshape(sh, sw, 3)
            t_rel = k / float(scan_fps)
            corte, hist = _es_corte_escena(frame, prev_hist, prev_gray)
            if corte and (t_rel - ultimo_corte_t) < 0.55:
                corte = False
            if corte:
                ultimo_corte_t = t_rel
                prev_gray_for_lip = None
            else:
                prev_gray_for_lip = prev_gray

            rostros_px, gray = _detectar_rostros_frame(frame, detector, prev_gray_for_lip)
            rostros_norm = [
                {
                    "cx_norm": round(r["cx"] / sw, 4),
                    "cy_norm": round(r["cy"] / sh, 4),
                    "eye_y_norm": round(r["eye_y"] / sh, 4),
                    "x_norm": round(r["x"] / sw, 4),
                    "y_norm": round(r["y"] / sh, 4),
                    "w_norm": round(r["w"] / sw, 4),
                    "h_norm": round(r["h"] / sh, 4),
                    "area_norm": round(r["area"] / float(sw * sh), 5),
                    "conf": round(r["conf"], 3),
                    "lip_activity": round(r["lip_activity"], 3),
                }
                for r in rostros_px
            ]

            motion_cx = None
            if rostros_norm:
                prev_cx_norm = rostros_norm[0]["cx_norm"]
            elif not corte:
                motion_cx = _centro_movimiento_respaldo(gray, prev_gray, prev_cx_norm)
                if motion_cx is not None:
                    prev_cx_norm = motion_cx

            muestras.append(
                {
                    "t": round(t_rel, 3),
                    "corte": corte,
                    "rostros": rostros_norm,
                    "motion_cx_norm": round(motion_cx, 4) if motion_cx is not None else None,
                }
            )
            prev_hist = hist
            prev_gray = gray
            k += 1
    finally:
        proc.stdout.close()
        proc.wait()

    return {
        "entrada": str(entrada),
        "detector": detector[0],
        "src_w": src_w,
        "src_h": src_h,
        "src_fps": info["fps"],
        "has_audio": info["has_audio"],
        "inicio": round(t_ini, 3),
        "duracion": round(dur_tramo, 3),
        "scan_fps": float(scan_fps),
        "scan_size": [sw, sh],
        "muestras": muestras,
    }


def generar_hoja_qa(
    entrada: Path,
    analisis: dict[str, Any],
    trayectoria: dict[str, Any],
    crop_w: int,
    crop_h: int,
    salida_jpg: Path,
    *,
    n_paneles: int = 6,
) -> Path | None:
    """Genera hoja de contacto 3x2 con el rectángulo 9:16 y guías de subtítulos dibujadas."""
    import cv2
    import numpy as np

    dur = float(analisis["duracion"])
    inicio = float(analisis["inicio"])
    src_w, src_h = int(analisis["src_w"]), int(analisis["src_h"])
    fps = float(trayectoria["fps"])
    n_frames = int(trayectoria["n_frames"])
    modo = trayectoria["modo_efectivo"]
    ffmpeg = find_ffmpeg()

    if n_frames <= 0 or dur <= 0:
        return None

    fracs = [0.05, 0.22, 0.40, 0.58, 0.76, 0.92][: max(1, n_paneles)]
    pw, ph = 640, int(round(640 * src_h / float(src_w)))
    paneles: list[Any] = []

    for frac in fracs:
        t_rel = dur * frac
        t_abs = inicio + t_rel
        f_idx = max(0, min(n_frames - 1, int(round(t_rel * fps))))
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{t_abs:.3f}", "-i", str(entrada),
            "-frames:v", "1", "-vf", f"scale={pw}:{ph}",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-",
        ]
        raw = subprocess.run(cmd, capture_output=True, check=False).stdout
        if len(raw) < pw * ph * 3:
            continue
        img = np.frombuffer(raw[: pw * ph * 3], dtype=np.uint8).reshape(ph, pw, 3).copy()
        sx = pw / float(src_w)
        sy = ph / float(src_h)

        if modo == "split_50_50" and trayectoria.get("split_top_cx") and trayectoria.get("split_bot_cx"):
            cw_s = int(round(crop_w * sx))
            ch_s = int(round(crop_h * sy))
            for idx_b, (arr_cx, col, etq) in enumerate(
                [(trayectoria["split_top_cx"], (80, 255, 120), "TOP"), (trayectoria["split_bot_cx"], (255, 210, 80), "BOT")]
            ):
                cx_p = arr_cx[f_idx]
                x0 = max(0, min(pw - cw_s, int(round((cx_p - crop_w * 0.5) * sx))))
                y0 = max(0, (ph - ch_s) // 2)
                cv2.rectangle(img, (x0, y0), (x0 + cw_s, y0 + ch_s), col, 2)
                cv2.putText(img, etq, (x0 + 6, y0 + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, col, 2, cv2.LINE_AA)
        else:
            cx_p = float(trayectoria["cx"][f_idx])
            cy_p = float(trayectoria["cy"][f_idx])
            x0 = max(0, min(src_w - crop_w, int(round(cx_p - crop_w * 0.5))))
            y0 = max(0, min(src_h - crop_h, int(round(cy_p - crop_h * 0.5))))
            rx0, ry0 = int(round(x0 * sx)), int(round(y0 * sy))
            rx1, ry1 = int(round((x0 + crop_w) * sx)), int(round((y0 + crop_h) * sy))
            cv2.rectangle(img, (rx0, ry0), (rx1, ry1), (70, 245, 130), 2)
            # Guía tercio superior (ojos) y línea de subtítulos V3 (1288/1920 = 0.671)
            y_eye = int(round(ry0 + (ry1 - ry0) * 0.32))
            y_sub = int(round(ry0 + (ry1 - ry0) * 0.671))
            cv2.line(img, (rx0, y_eye), (rx1, y_eye), (255, 220, 90), 1)
            cv2.line(img, (rx0, y_sub), (rx1, y_sub), (80, 210, 255), 1)

        # Dibujar rostros detectados más cercanos en tiempo
        muestra_cerca = min(analisis["muestras"], key=lambda m: abs(m["t"] - t_rel)) if analisis["muestras"] else None
        if muestra_cerca:
            for r in muestra_cerca.get("rostros") or []:
                fx0 = int(round(r["x_norm"] * pw))
                fy0 = int(round(r["y_norm"] * ph))
                fx1 = int(round((r["x_norm"] + r["w_norm"]) * pw))
                fy1 = int(round((r["y_norm"] + r["h_norm"]) * ph))
                cv2.rectangle(img, (fx0, fy0), (fx1, fy1), (255, 190, 60), 1)

        cv2.putText(
            img,
            f"t={t_rel:.1f}s ({modo})",
            (10, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.62,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
        paneles.append(img)

    if not paneles:
        return None
    while len(paneles) < 6:
        paneles.append(np.zeros_like(paneles[0]))
    fila1 = np.hstack(paneles[:3])
    fila2 = np.hstack(paneles[3:6])
    grid = np.vstack([fila1, fila2])
    salida_jpg.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(salida_jpg), grid, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    return salida_jpg


def _codificar_ffmpeg_sendcmd(
    entrada: Path,
    salida: Path,
    trayectoria: dict[str, Any],
    *,
    src_w: int,
    src_h: int,
    crop_w: int,
    crop_h: int,
    out_w: int,
    out_h: int,
    fps: float,
    inicio: float = 0.0,
    duracion: float | None = None,
    has_audio: bool = True,
    realce_suave: bool = False,
    usar_nvenc: bool = True,
    cq: int = 18,
) -> None:
    """Pasada 2: recorte dinámico 100 % nativo en FFmpeg + h264_nvenc seek-exacto."""
    ffmpeg = find_ffmpeg()
    salida.parent.mkdir(parents=True, exist_ok=True)
    modo = trayectoria["modo_efectivo"]

    with tempfile.TemporaryDirectory(prefix="reencuadre_cmd_", dir=str(salida.parent)) as td:
        td_p = Path(td)
        post = ""
        if realce_suave:
            post = ",eq=contrast=1.05:saturation=1.05:gamma=0.98,unsharp=3:3:0.35:3:3:0.0"

        if modo == "split_50_50":
            half_h = out_h // 2
            cw_s, ch_s = calcular_dimensiones_crop(src_w, src_h, target_ar=out_w / float(half_h))
            y_mid = (src_h - ch_s) // 2
            top_cmd = construir_sendcmd(
                trayectoria["split_top_cx"],
                [src_h * 0.5] * len(trayectoria["split_top_cx"]),
                src_w=src_w, src_h=src_h, crop_w=cw_s, crop_h=ch_s, fps=fps, target_filter="crop@top",
            )
            bot_cmd = construir_sendcmd(
                trayectoria["split_bot_cx"],
                [src_h * 0.5] * len(trayectoria["split_bot_cx"]),
                src_w=src_w, src_h=src_h, crop_w=cw_s, crop_h=ch_s, fps=fps, target_filter="crop@bot",
            )
            cmd_f = td_p / "split.cmd"
            cmd_f.write_text(top_cmd + bot_cmd, encoding="utf-8")
            esc_f = escapar_ruta_filtro_ffmpeg(cmd_f)
            x0_t = max(0, min(src_w - cw_s, int(round(trayectoria["split_top_cx"][0] - cw_s * 0.5))))
            x0_b = max(0, min(src_w - cw_s, int(round(trayectoria["split_bot_cx"][0] - cw_s * 0.5))))
            fc = (
                f"[0:v]fps={fps:.3f},setpts=PTS-STARTPTS,split=2[vt][vb];"
                f"[vt]sendcmd=f='{esc_f}',crop@top=w={cw_s}:h={ch_s}:x={x0_t}:y={y_mid}:exact=1,"
                f"scale={out_w}:{half_h}:flags=lanczos{post}[top];"
                f"[vb]sendcmd=f='{esc_f}',crop@bot=w={cw_s}:h={ch_s}:x={x0_b}:y={y_mid}:exact=1,"
                f"scale={out_w}:{half_h}:flags=lanczos{post}[bot];"
                f"[top][bot]vstack=inputs=2[vout]"
            )
            vf_args = ["-filter_complex", fc, "-map", "[vout]"]
        else:
            cmd_txt = construir_sendcmd(
                trayectoria["cx"],
                trayectoria["cy"],
                src_w=src_w, src_h=src_h, crop_w=crop_w, crop_h=crop_h, fps=fps, target_filter="crop@rc",
            )
            cmd_f = td_p / "camara.cmd"
            cmd_f.write_text(cmd_txt, encoding="utf-8")
            esc_f = escapar_ruta_filtro_ffmpeg(cmd_f)
            x0 = max(0, min(src_w - crop_w, int(round(trayectoria["cx"][0] - crop_w * 0.5))))
            y0 = max(0, min(src_h - crop_h, int(round(trayectoria["cy"][0] - crop_h * 0.5))))
            vf = (
                f"fps={fps:.3f},setpts=PTS-STARTPTS,"
                f"sendcmd=f='{esc_f}',"
                f"crop@rc=w={crop_w}:h={crop_h}:x={x0}:y={y0}:exact=1,"
                f"scale={out_w}:{out_h}:flags=lanczos{post}"
            )
            vf_args = ["-vf", vf, "-map", "0:v:0"]

        def _build_cmd(codec_args: list[str]) -> list[str]:
            cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
            if inicio > 0:
                cmd.extend(["-ss", f"{inicio:.3f}"])
            cmd.extend(["-i", str(entrada)])
            if duracion is not None and duracion > 0:
                cmd.extend(["-t", f"{duracion:.3f}"])
            cmd.extend(vf_args)
            if has_audio:
                cmd.extend(["-map", "0:a:0?", "-c:a", "aac", "-ar", "48000", "-b:a", "192k"])
            else:
                cmd.append("-an")
            cmd.extend(codec_args)
            cmd.extend(["-pix_fmt", "yuv420p", "-movflags", "+faststart", str(salida)])
            return cmd

        nvenc_args = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", str(int(cq)), "-g", "15", "-bf", "0"]
        x264_args = ["-c:v", "libx264", "-preset", "medium", "-crf", str(int(cq)), "-g", "15", "-bf", "0"]

        if usar_nvenc:
            proc = subprocess.run(_build_cmd(nvenc_args), capture_output=True, text=True, encoding="utf-8", errors="ignore")
            if proc.returncode == 0 and salida.is_file() and salida.stat().st_size > 0:
                return
            print("[Reencuadre] Aviso: h264_nvenc no disponible; usando fallback libx264...", flush=True)

        proc = subprocess.run(_build_cmd(x264_args), capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg falló al reencuadrar {entrada}: {proc.stderr.strip()}")


def reencuadrar_video(
    entrada: Path,
    salida: Path,
    *,
    inicio: float = 0.0,
    fin: float | None = None,
    modo: str = "auto",
    out_w: int = 1080,
    out_h: int = 1920,
    fps: float = 30.0,
    scan_fps: float = 6.0,
    zoom_extra: float = 1.0,
    deadzone: float = 0.08,
    lookahead: float = 0.22,
    realce_suave: bool = False,
    solo_analisis: bool = False,
    sin_qa: bool = False,
    usar_nvenc: bool = True,
    cq: int = 18,
) -> dict[str, Any]:
    """Pipeline completo Pasada 1 (CPU streaming) + QA + Pasada 2 (FFmpeg NVENC)."""
    entrada = Path(entrada).resolve()
    salida = Path(salida).resolve()
    if not entrada.is_file():
        raise FileNotFoundError(f"Vídeo de entrada no encontrado: {entrada}")

    print(f"[Reencuadre] Pasada 1 (CPU streaming @ {scan_fps:g} fps, 0 VRAM): {entrada.name}", flush=True)
    analisis = analizar_video_streaming(
        entrada,
        inicio=inicio,
        fin=fin,
        scan_fps=scan_fps,
    )
    src_w, src_h = int(analisis["src_w"]), int(analisis["src_h"])
    target_ar = out_w / float(out_h)
    crop_w, crop_h = calcular_dimensiones_crop(src_w, src_h, target_ar=target_ar, zoom_extra=zoom_extra)

    trayectoria = planificar_camara_virtual(
        analisis["muestras"],
        src_w=src_w,
        src_h=src_h,
        crop_w=crop_w,
        crop_h=crop_h,
        fps_salida=fps,
        duracion_s=analisis["duracion"],
        modo=modo,
        deadzone_frac=deadzone,
        lookahead_s=lookahead,
    )

    salida.parent.mkdir(parents=True, exist_ok=True)
    track_path = salida.with_name(salida.stem + "_track.json")
    track_payload = {
        "entrada": str(entrada),
        "salida": str(salida),
        "detector": analisis["detector"],
        "src_size": [src_w, src_h],
        "crop_size": [crop_w, crop_h],
        "out_size": [out_w, out_h],
        "inicio": analisis["inicio"],
        "duracion": analisis["duracion"],
        "modo_solicitado": modo,
        "modo_efectivo": trayectoria["modo_efectivo"],
        "cortes_frame": trayectoria["cortes_frame"],
        "fps": trayectoria["fps"],
        "n_frames": trayectoria["n_frames"],
        "cx": trayectoria["cx"],
        "cy": trayectoria["cy"],
    }
    track_path.write_text(json.dumps(track_payload, ensure_ascii=False), encoding="utf-8")

    qa_path = None
    if not sin_qa:
        qa_cand = salida.with_name(salida.stem + "_qa_encuadre.jpg")
        qa_path = generar_hoja_qa(entrada, analisis, trayectoria, crop_w, crop_h, qa_cand)

    print(
        f"[Reencuadre] Detector={analisis['detector']} | modo={trayectoria['modo_efectivo']} | "
        f"cortes={len(trayectoria['cortes_frame'])} | crop={crop_w}x{crop_h} -> {out_w}x{out_h}",
        flush=True,
    )

    if not solo_analisis:
        guardia = GuardiaTermica(etiqueta="reencuadre")
        guardia.revisar(forzar=True)
        with TurnoGPU("reencuadre", desactivado=not usar_nvenc):
            print(f"[Reencuadre] Pasada 2 (FFmpeg sendcmd + {'NVENC' if usar_nvenc else 'x264'}): {salida.name}", flush=True)
            _codificar_ffmpeg_sendcmd(
                entrada,
                salida,
                trayectoria,
                src_w=src_w,
                src_h=src_h,
                crop_w=crop_w,
                crop_h=crop_h,
                out_w=out_w,
                out_h=out_h,
                fps=fps,
                inicio=inicio,
                duracion=analisis["duracion"] if fin is not None else None,
                has_audio=bool(analisis["has_audio"]),
                realce_suave=realce_suave,
                usar_nvenc=usar_nvenc,
                cq=cq,
            )

    return {
        "ok": True,
        "entrada": str(entrada),
        "salida": str(salida) if not solo_analisis else None,
        "track_json": str(track_path),
        "qa_jpg": str(qa_path) if qa_path else None,
        "detector": analisis["detector"],
        "modo_efectivo": trayectoria["modo_efectivo"],
        "cortes": len(trayectoria["cortes_frame"]),
        "duracion": analisis["duracion"],
    }


def main(argv: list[str] | None = None) -> int:
    asegurar_cv2_en_cli(__file__, root=ROOT)
    ap = argparse.ArgumentParser(
        description="Seguidor de rostros y reencuadre inteligente 16:9 -> 9:16 (CPU streaming + FFmpeg NVENC)."
    )
    ap.add_argument("--entrada", required=True, type=Path, help="Vídeo horizontal de entrada (.mp4/.mov/.mkv).")
    ap.add_argument("--salida", required=True, type=Path, help="Vídeo vertical 9:16 de salida (.mp4).")
    ap.add_argument("--inicio", type=float, default=0.0, help="Segundo inicial de recorte opcional.")
    ap.add_argument("--fin", type=float, default=None, help="Segundo final de recorte opcional.")
    ap.add_argument("--modo", choices=MODOS_VALIDOS, default="auto", help="Estrategia de encuadre (default: auto).")
    ap.add_argument("--width", type=int, default=1080, help="Ancho de salida (default: 1080).")
    ap.add_argument("--height", type=int, default=1920, help="Alto de salida (default: 1920).")
    ap.add_argument("--fps", type=float, default=30.0, help="FPS de salida (default: 30).")
    ap.add_argument("--scan-fps", type=float, default=6.0, help="FPS del análisis ligero CPU (default: 6).")
    ap.add_argument("--zoom", type=float, default=1.0, help="Zoom extra sobre el recorte (1.0..1.5, útil en 4K o planos muy abiertos).")
    ap.add_argument("--deadzone", type=float, default=0.08, help="Zona muerta anti-temblor como fracción del recorte (default: 0.08).")
    ap.add_argument("--lookahead", type=float, default=0.22, help="Anticipación de cámara en segundos (default: 0.22).")
    ap.add_argument("--realce-suave", action="store_true", help="Aplica micro-contraste y nitidez óptica sutil en FFmpeg.")
    ap.add_argument("--solo-analisis", action="store_true", help="Ejecuta solo Pasada 1 (track JSON + hoja QA) sin codificar vídeo.")
    ap.add_argument("--sin-qa", action="store_true", help="Omite la hoja diagnóstica JPG.")
    ap.add_argument("--cpu-encode", action="store_true", help="Fuerza libx264 en lugar de h264_nvenc.")
    ap.add_argument("--cq", type=int, default=18, help="Calidad NVENC/x264 (default: 18).")
    args = ap.parse_args(argv)

    res = reencuadrar_video(
        args.entrada,
        args.salida,
        inicio=args.inicio,
        fin=args.fin,
        modo=args.modo,
        out_w=args.width,
        out_h=args.height,
        fps=args.fps,
        scan_fps=args.scan_fps,
        zoom_extra=args.zoom,
        deadzone=args.deadzone,
        lookahead=args.lookahead,
        realce_suave=args.realce_suave,
        solo_analisis=args.solo_analisis,
        sin_qa=args.sin_qa,
        usar_nvenc=not args.cpu_encode,
        cq=args.cq,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
