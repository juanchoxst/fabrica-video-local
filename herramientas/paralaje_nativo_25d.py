"""Motor 2.5D Multicapa Nativo (Alineación ECC + Original Pixel Grafting + Cámara Pinhole OpenCV).

Resuelve el paralaje real de 3 a 6 capas RGBA nativas (generadas desde 1 fotograma hero)
sin borrones de INPAINT_TELEA, sin deriva de rostros y sin ocupar VRAM de Blender:
  1. `verificar`: alinea cada capa contra el original mediante ECC subpíxel, iguala tono/exposición
     global en el solape visible, injerta los píxeles exactos del hero original en el interior
     opaco de las capas de sujeto/primer plano (*Original Pixel Grafting*), calcula SSIM/PSNR/MAE
     antes y después, y genera mapa de calor de diferencias + hoja macro 1:1 (`acabado_cine.py`).
  2. `render`: proyecta las capas RGBA con homografía de cámara pinhole 3D en OpenCV multiproceso
     (6 presets de cámara + protección anti-bordes negros + acabado óptico 35 mm opcional) directo
     a MP4 30/60 fps sin B-frames listo para HyperFrames.

Auto-delega al entorno `herramientas/vision_env` si el Python del sistema no tiene OpenCV.

Uso:
  python herramientas/paralaje_nativo_25d.py verificar --original hero.png --capas L1.png L2.png L3.png --salida-dir capas_ok
  python herramientas/paralaje_nativo_25d.py render --capas capas_ok/L1.png capas_ok/L2.png capas_ok/L3.png `
    --profundidades 1.85 1.28 1.0 --preset push_in --duracion 4.0 --salida clip_b3.mp4
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "herramientas") not in sys.path:
    sys.path.insert(0, str(ROOT / "herramientas"))
from _entorno import find_ffmpeg
from _gpu_guard import TurnoGPU

PRESETS_CAMARA = (
    "push_in",
    "pull_out",
    "pan_drift",
    "dolly_zoom",
    "figure8_loop",
    "arco_suave",
)


from _entorno import asegurar_cv2_en_cli, buscar_python_vision as _buscar_python_vision


def _asegurar_cv2_en_cli() -> None:
    asegurar_cv2_en_cli(__file__, ROOT)


def calcular_metricas_ssim_mae(ref_bgr, comp_bgr, mask=None) -> dict[str, float]:
    """Calcula SSIM, PSNR y MAE (0..255) entre dos imágenes BGR usando OpenCV + NumPy puro."""
    import cv2 as cv
    import numpy as np

    a = ref_bgr.astype(np.float32)
    b = comp_bgr.astype(np.float32)
    diff = np.abs(a - b)
    sq = (a - b) ** 2

    if mask is not None and np.any(mask):
        m = mask.astype(bool)
        mae = float(diff[m].mean())
        mse = float(sq[m].mean())
    else:
        mae = float(diff.mean())
        mse = float(sq.mean())
    psnr = 99.0 if mse < 1e-6 else float(10.0 * math.log10((255.0 ** 2) / mse))

    # SSIM sobre luminancia (ventana Gaussiana 11x11, constantes estándar C1/C2)
    ga = cv.cvtColor(ref_bgr, cv.COLOR_BGR2GRAY).astype(np.float32)
    gb = cv.cvtColor(comp_bgr, cv.COLOR_BGR2GRAY).astype(np.float32)
    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2
    mu1 = cv.GaussianBlur(ga, (11, 11), 1.5)
    mu2 = cv.GaussianBlur(gb, (11, 11), 1.5)
    s1 = cv.GaussianBlur(ga * ga, (11, 11), 1.5) - mu1 * mu1
    s2 = cv.GaussianBlur(gb * gb, (11, 11), 1.5) - mu2 * mu2
    s12 = cv.GaussianBlur(ga * gb, (11, 11), 1.5) - mu1 * mu2
    num = (2.0 * mu1 * mu2 + c1) * (2.0 * s12 + c2)
    den = (mu1 * mu1 + mu2 * mu2 + c1) * (np.maximum(s1, 0.0) + np.maximum(s2, 0.0) + c2)
    ssim_map = num / np.maximum(den, 1e-6)
    ssim_val = float(ssim_map[mask.astype(bool)].mean()) if (mask is not None and np.any(mask)) else float(ssim_map.mean())
    return {"ssim": round(ssim_val, 4), "psnr": round(psnr, 2), "mae": round(mae, 3)}


def _componer_capas(capas_bgra: list[Any], fondo_bgr=None):
    import numpy as np

    h, w = capas_bgra[0].shape[:2]
    acc = (
        fondo_bgr.astype(np.float32)
        if fondo_bgr is not None
        else np.zeros((h, w, 3), dtype=np.float32)
    )
    for capa in capas_bgra:
        alpha = capa[:, :, 3:4].astype(np.float32) / 255.0
        rgb = capa[:, :, :3].astype(np.float32)
        acc = rgb * alpha + acc * (1.0 - alpha)
    return np.clip(np.rint(acc), 0, 255).astype(np.uint8)


def alinear_capa_ecc(ref_bgr, capa_bgra, max_shift_px: float = 24.0):
    """Corrige desplazamientos subpíxel (dx, dy) de una capa RGBA frente a la imagen original."""
    import cv2 as cv
    import numpy as np

    h, w = ref_bgr.shape[:2]
    if capa_bgra.shape[:2] != (h, w):
        capa_bgra = cv.resize(capa_bgra, (w, h), interpolation=cv.INTER_LANCZOS4)

    alpha = capa_bgra[:, :, 3]
    mask = (alpha > 180).astype(np.uint8) * 255
    if int(np.count_nonzero(mask)) < 256:
        return capa_bgra.copy(), {"dx": 0.0, "dy": 0.0, "cc": 0.0, "aplicado": False}

    # Reducir a máx. 640 px para convergencia ECC estable y ultrarrápida
    scale = min(1.0, 640.0 / max(h, w))
    sw, sh = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
    g_ref = cv.resize(cv.cvtColor(ref_bgr, cv.COLOR_BGR2GRAY), (sw, sh), interpolation=cv.INTER_AREA)
    g_lay = cv.resize(cv.cvtColor(capa_bgra[:, :, :3], cv.COLOR_BGR2GRAY), (sw, sh), interpolation=cv.INTER_AREA)
    m_small = cv.resize(mask, (sw, sh), interpolation=cv.INTER_NEAREST)

    warp = np.eye(2, 3, dtype=np.float32)
    crit = (cv.TERM_CRITERIA_EPS | cv.TERM_CRITERIA_COUNT, 60, 1e-4)
    try:
        cc, warp = cv.findTransformECC(g_ref, g_lay, warp, cv.MOTION_TRANSLATION, crit, m_small, 5)
        dx_full = float(-warp[0, 2] / scale)
        dy_full = float(-warp[1, 2] / scale)
    except cv.error:
        return capa_bgra.copy(), {"dx": 0.0, "dy": 0.0, "cc": 0.0, "aplicado": False}

    if abs(dx_full) > max_shift_px or abs(dy_full) > max_shift_px or math.isnan(dx_full) or math.isnan(dy_full):
        return capa_bgra.copy(), {"dx": 0.0, "dy": 0.0, "cc": round(float(cc), 4), "aplicado": False}

    mat = np.array([[1.0, 0.0, dx_full], [0.0, 1.0, dy_full]], dtype=np.float32)
    warped = cv.warpAffine(
        capa_bgra,
        mat,
        (w, h),
        flags=cv.INTER_LINEAR,
        borderMode=cv.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    return warped, {"dx": round(dx_full, 2), "dy": round(dy_full, 2), "cc": round(float(cc), 4), "aplicado": True}


def bloquear_tono_capa(ref_bgr, capa_bgra, mask_visible):
    """Iguala media y desviación por canal contra el original para eliminar costuras al revelar fondo."""
    import numpy as np

    m = mask_visible.astype(bool)
    if int(np.count_nonzero(m)) < 128:
        return capa_bgra.copy()
    out = capa_bgra.astype(np.float32).copy()
    ref_f = ref_bgr.astype(np.float32)
    for ch in range(3):
        src_vals = out[:, :, ch][m]
        ref_vals = ref_f[:, :, ch][m]
        s_std = float(src_vals.std())
        r_std = float(ref_vals.std())
        gain = float(np.clip(r_std / max(s_std, 1e-3), 0.78, 1.28))
        bias = float(ref_vals.mean() - src_vals.mean() * gain)
        out[:, :, ch] = np.clip(out[:, :, ch] * gain + bias, 0.0, 255.0)
    return np.rint(out).astype(np.uint8)


def injertar_pixeles_originales(ref_bgr, capa_bgra, erosion_px: int = 4, pluma_px: int = 7):
    """Original Pixel Grafting: fija los píxeles 100 % exactos del hero en el interior opaco de la capa."""
    import cv2 as cv
    import numpy as np

    alpha = capa_bgra[:, :, 3]
    interior = (alpha >= 235).astype(np.uint8) * 255
    if erosion_px > 0:
        k = cv.getStructuringElement(cv.MORPH_ELLIPSE, (erosion_px * 2 + 1, erosion_px * 2 + 1))
        interior = cv.erode(interior, k, iterations=1)
    if not np.any(interior):
        return capa_bgra.copy()
    blur_k = max(3, int(pluma_px) | 1)
    peso = cv.GaussianBlur(interior.astype(np.float32) / 255.0, (blur_k, blur_k), 0.0)[:, :, None]
    out = capa_bgra.copy()
    bgr_new = ref_bgr.astype(np.float32) * peso + capa_bgra[:, :, :3].astype(np.float32) * (1.0 - peso)
    out[:, :, :3] = np.clip(np.rint(bgr_new), 0, 255).astype(np.uint8)
    return out


def verificar_y_reparar_capas(
    original_path: Path,
    capas_paths: list[Path],
    salida_dir: Path,
    *,
    generar_macro: bool = True,
) -> dict[str, Any]:
    """Pipeline completo: respaldo -> ECC -> color lock -> pixel grafting -> SSIM/MAE + heatmap + macro 1:1."""
    import cv2 as cv
    import numpy as np
    import acabado_cine as ac

    if len(capas_paths) < 2:
        raise ValueError("Se requieren al menos 2 capas RGBA ordenadas de fondo (L1) a frente (LN).")

    ref_bgr = cv.imread(str(original_path.resolve()), cv.IMREAD_COLOR)
    if ref_bgr is None:
        raise FileNotFoundError(f"Imagen original no legible: {original_path}")
    h, w = ref_bgr.shape[:2]

    salida_dir = Path(salida_dir).resolve()
    raw_dir = salida_dir / "capas_raw"
    clean_dir = salida_dir / "capas_limpias"
    raw_dir.mkdir(parents=True, exist_ok=True)
    clean_dir.mkdir(parents=True, exist_ok=True)

    capas_raw: list[Any] = []
    for p in capas_paths:
        img = cv.imread(str(p.resolve()), cv.IMREAD_UNCHANGED)
        if img is None:
            raise FileNotFoundError(f"Capa no legible: {p}")
        if img.ndim == 2:
            img = cv.cvtColor(img, cv.COLOR_GRAY2BGRA)
        elif img.shape[2] == 3:
            img = cv.cvtColor(img, cv.COLOR_BGR2BGRA)
        if img.shape[:2] != (h, w):
            img = cv.resize(img, (w, h), interpolation=cv.INTER_LANCZOS4)
        shutil.copy2(p, raw_dir / p.name)
        capas_raw.append(img)

    comp_antes = _componer_capas(capas_raw, fondo_bgr=ref_bgr)
    mask_fg_total = np.zeros((h, w), dtype=bool)
    for c in capas_raw[1:]:
        mask_fg_total |= c[:, :, 3] > 180
    m_antes_global = calcular_metricas_ssim_mae(ref_bgr, comp_antes)
    m_antes_fg = calcular_metricas_ssim_mae(ref_bgr, comp_antes, mask=mask_fg_total)

    capas_limpias: list[Any] = []
    reporte_capas: list[dict[str, Any]] = []
    # Calcular oclusión acumulada desde el frente hacia atrás para color-lock solo en zona visible real
    alineadas: list[tuple[Path, Any, dict[str, Any]]] = []
    for p, raw in zip(capas_paths, capas_raw):
        al, info_ecc = alinear_capa_ecc(ref_bgr, raw)
        alineadas.append((p, al, info_ecc))

    oclusion_superior = np.zeros((h, w), dtype=bool)
    visibles_por_capa: list[Any] = [None] * len(alineadas)
    for i in range(len(alineadas) - 1, -1, -1):
        alpha_i = alineadas[i][1][:, :, 3] > 180
        visibles_por_capa[i] = alpha_i & (~oclusion_superior)
        oclusion_superior |= alpha_i

    rutas_limpias: list[str] = []
    for i, (p, al, info_ecc) in enumerate(alineadas):
        corregida = bloquear_tono_capa(ref_bgr, al, visibles_por_capa[i])
        injerto = False
        if i > 0:
            # Solo injertamos píxeles exactos en capas intermedias/frontales (conservamos el fondo ocluido de L1)
            corregida = injertar_pixeles_originales(ref_bgr, corregida)
            injerto = True
        dest = clean_dir / p.name
        cv.imwrite(str(dest), corregida)
        rutas_limpias.append(str(dest))
        capas_limpias.append(corregida)
        reporte_capas.append(
            {
                "capa": p.name,
                "indice": i + 1,
                "rol": "fondo" if i == 0 else ("frente" if i == len(alineadas) - 1 else "medio"),
                "ecc": info_ecc,
                "pixel_grafting": injerto,
            }
        )

    comp_despues = _componer_capas(capas_limpias, fondo_bgr=ref_bgr)
    m_despues_global = calcular_metricas_ssim_mae(ref_bgr, comp_despues)
    m_despues_fg = calcular_metricas_ssim_mae(ref_bgr, comp_despues, mask=mask_fg_total)

    comp_path = salida_dir / "qa_composicion.png"
    cv.imwrite(str(comp_path), comp_despues)

    # Mapa de calor de error amplificado 4x para auditar costuras o restos
    diff_gray = np.mean(np.abs(ref_bgr.astype(np.float32) - comp_despues.astype(np.float32)), axis=2)
    diff_amp = np.clip(diff_gray * 4.0, 0, 255).astype(np.uint8)
    heatmap = cv.applyColorMap(diff_amp, cv.COLORMAP_INFERNO)
    heat_path = salida_dir / "qa_diff_heatmap.png"
    cv.imwrite(str(heat_path), heatmap)

    macro_info = None
    if generar_macro:
        macro_info = ac.generar_hoja_macro_1a1(comp_path, salida_dir / "qa_macro_1a1.png")

    reporte = {
        "original": str(original_path.resolve()),
        "capas_limpias": rutas_limpias,
        "antes": {"global": m_antes_global, "sujeto": m_antes_fg},
        "despues": {"global": m_despues_global, "sujeto": m_despues_fg},
        "capas": reporte_capas,
        "qa_composicion": str(comp_path),
        "qa_diff_heatmap": str(heat_path),
        "qa_macro_1a1": macro_info["hoja_macro"] if macro_info else None,
    }
    (salida_dir / "qa_reporte.json").write_text(json.dumps(reporte, ensure_ascii=False, indent=2), encoding="utf-8")
    return reporte


def _pose_camara(preset: str, u: float, fuerza: float = 1.0) -> tuple[float, float, float, float]:
    """Devuelve (tx, ty, tz, fov_scale) suaves para u en [0..1] según el preset cinematográfico."""
    s = u * u * (3.0 - 2.0 * u)  # Hermite C1
    k = float(fuerza)
    if preset == "push_in":
        return (0.012 * (s - 0.5) * k, -0.008 * (s - 0.5) * k, 0.14 * s * k, 1.0)
    if preset == "pull_out":
        return (-0.012 * (s - 0.5) * k, 0.008 * (s - 0.5) * k, 0.14 * (1.0 - s) * k, 1.0)
    if preset == "pan_drift":
        return (0.042 * (s - 0.5) * k, 0.006 * math.sin(s * math.pi) * k, 0.04 * s * k, 1.0)
    if preset == "dolly_zoom":
        # Hitchcock: la cámara avanza (tz > 0) mientras el FOV se ensancha para fijar el plano z=1.0
        tz = 0.18 * s * k
        return (0.0, 0.0, tz, 1.0 - tz)
    if preset == "figure8_loop":
        ang = 2.0 * math.pi * u
        return (0.026 * math.sin(ang) * k, 0.014 * math.sin(2.0 * ang) * k, 0.035 * (1.0 - math.cos(ang)) * k, 1.0)
    # arco_suave
    ang = (s - 0.5) * math.pi * 0.75
    return (0.036 * math.sin(ang) * k, -0.010 * math.cos(ang) * k, 0.09 * s * k, 1.0)


def calcular_homografia_plano(
    w: int,
    h: int,
    z_plano: float,
    tx: float,
    ty: float,
    tz: float,
    fov_scale: float = 1.0,
    overscan: float = 1.08,
):
    """Homografía 2.5D de cámara pinhole exacta sobre un plano a profundidad z_plano."""
    import numpy as np

    z_eff = max(0.25, float(z_plano) - float(tz))
    escala = (float(z_plano) / z_eff) * float(fov_scale) * float(overscan)
    cx, cy = w * 0.5, h * 0.5
    # Desplazamiento en píxeles inversamente proporcional a la profundidad (paralaje real)
    shift_x = -(tx / z_eff) * w * float(fov_scale)
    shift_y = -(ty / z_eff) * h * float(fov_scale)
    return np.array(
        [
            [escala, 0.0, cx * (1.0 - escala) + shift_x],
            [0.0, escala, cy * (1.0 - escala) + shift_y],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float32,
    )


def _calcular_overscan_seguro(w: int, h: int, profundidades: list[float], preset: str, fuerza: float) -> float:
    """Calcula el overscan mínimo necesario para evitar bordes negros en cualquier frame del preset."""
    import numpy as np

    ov = 1.04
    for _ in range(12):
        ok = True
        esquinas_dst = np.array([[0, 0, 1], [w - 1, 0, 1], [0, h - 1, 1], [w - 1, h - 1, 1]], dtype=np.float32).T
        for u in (0.0, 0.25, 0.5, 0.75, 1.0):
            tx, ty, tz, fs = _pose_camara(preset, u, fuerza)
            # Revisar capa de fondo (primera), que debe cubrir el 100 % del cuadro sin huecos negros
            H = calcular_homografia_plano(w, h, profundidades[0], tx, ty, tz, fs, overscan=ov)
            inv_h = np.linalg.inv(H)
            src_pts = inv_h @ esquinas_dst
            xs = src_pts[0] / src_pts[2]
            ys = src_pts[1] / src_pts[2]
            if xs.min() < 0.0 or xs.max() > (w - 1) or ys.min() < 0.0 or ys.max() > (h - 1):
                ok = False
                break
        if ok:
            return round(ov, 4)
        ov += 0.025
    return round(ov, 4)


def renderizar_paralaje_pinhole(
    capas_paths: list[Path],
    profundidades: list[float],
    salida_mp4: Path,
    *,
    preset: str = "push_in",
    duracion: float = 4.0,
    fps: int = 30,
    width: int = 1080,
    height: int = 1920,
    fuerza: float = 1.0,
    optica_35mm: bool = True,
    semilla: int = 17,
    workers: int = 4,
) -> Path:
    """Renderiza un clip MP4 2.5D pinhole multiproceso directamente desde capas RGBA limpias."""
    import cv2 as cv
    import numpy as np
    import acabado_cine as ac

    if preset not in PRESETS_CAMARA:
        raise ValueError(f"Preset desconocido '{preset}'. Válidos: {', '.join(PRESETS_CAMARA)}")
    if len(capas_paths) != len(profundidades) or len(capas_paths) < 2:
        raise ValueError("Indica el mismo número de capas RGBA y profundidades (mínimo 2).")

    capas_loaded = []
    for p in capas_paths:
        img = cv.imread(str(Path(p).resolve()), cv.IMREAD_UNCHANGED)
        if img is None:
            raise FileNotFoundError(f"No se pudo leer la capa: {p}")
        if img.shape[2] == 3:
            img = cv.cvtColor(img, cv.COLOR_BGR2BGRA)
        if img.shape[:2] != (height, width):
            img = cv.resize(img, (width, height), interpolation=cv.INTER_LANCZOS4)
        capas_loaded.append(img)

    overscan = _calcular_overscan_seguro(width, height, profundidades, preset, fuerza)
    total_frames = max(2, int(round(duracion * fps)))
    salida_mp4 = Path(salida_mp4).resolve()
    salida_mp4.parent.mkdir(parents=True, exist_ok=True)

    def _render_frame(idx: int) -> bytes:
        u = idx / max(1, total_frames - 1)
        tx, ty, tz, fs = _pose_camara(preset, u, fuerza)
        acc = np.zeros((height, width, 3), dtype=np.float32)
        for li, (capa, z) in enumerate(zip(capas_loaded, profundidades)):
            H = calcular_homografia_plano(width, height, z, tx, ty, tz, fs, overscan=overscan)
            bmode = cv.BORDER_REPLICATE if li == 0 else cv.BORDER_CONSTANT
            warped = cv.warpPerspective(capa, H, (width, height), flags=cv.INTER_LINEAR, borderMode=bmode, borderValue=(0, 0, 0, 0))
            if li == 0:
                acc = warped[:, :, :3].astype(np.float32)
            else:
                a = warped[:, :, 3:4].astype(np.float32) / 255.0
                acc = warped[:, :, :3].astype(np.float32) * a + acc * (1.0 - a)
        frame_bgr = np.clip(np.rint(acc), 0, 255).astype(np.uint8)
        if optica_35mm:
            frame_bgr = ac.aplicar_optica_35mm(frame_bgr, seed=semilla, frame_idx=idx)
        return frame_bgr.tobytes()

    ffmpeg = find_ffmpeg()
    with TurnoGPU("paralaje_25d"), tempfile.TemporaryDirectory(dir=str(salida_mp4.parent), prefix=".par25d_") as td:
        tmp_mp4 = Path(td) / "out.mp4"
        for encoder, enc_args in (
            ("h264_nvenc", ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "18", "-bf", "0", "-g", "15"]),
            ("libx264", ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-bf", "0", "-g", "15"]),
        ):
            cmd = [
                ffmpeg, "-y", "-loglevel", "error",
                "-f", "rawvideo", "-pix_fmt", "bgr24",
                "-s", f"{width}x{height}", "-r", str(fps), "-i", "pipe:0",
                *enc_args, "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp_mp4),
            ]
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            assert proc.stdin is not None
            try:
                with ThreadPoolExecutor(max_workers=max(1, int(workers))) as pool:
                    for frame_bytes in pool.map(_render_frame, range(total_frames)):
                        proc.stdin.write(frame_bytes)
                proc.stdin.close()
            except BrokenPipeError:
                pass
            stderr = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
            if proc.wait() == 0 and tmp_mp4.is_file() and tmp_mp4.stat().st_size > 0:
                shutil.move(str(tmp_mp4), str(salida_mp4))
                print(
                    f"[PARALAJE 2.5D OK] {salida_mp4} ({len(capas_loaded)} capas · {preset} · "
                    f"{width}x{height}@{fps}fps · overscan={overscan} · 35mm={'ON' if optica_35mm else 'OFF'})"
                )
                return salida_mp4
            if encoder == "libx264":
                raise RuntimeError(f"FFmpeg falló en paralaje 2.5D: {stderr.strip()}")
    return salida_mp4


def main(argv: list[str] | None = None) -> int:
    _asegurar_cv2_en_cli()
    ap = argparse.ArgumentParser(description="Motor 2.5D Multicapa Nativo (ECC + Pixel Grafting + Pinhole OpenCV).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("verificar", help="Alinea capas RGBA con ECC, bloquea color e injerta píxeles originales.")
    v.add_argument("--original", required=True, type=Path)
    v.add_argument("--capas", required=True, nargs="+", type=Path, help="Rutas de capas RGBA ordenadas de fondo a frente.")
    v.add_argument("--salida-dir", required=True, type=Path)
    v.add_argument("--sin-macro", action="store_true")

    r = sub.add_parser("render", help="Renderiza MP4 2.5D pinhole multiproceso desde capas RGBA limpias.")
    r.add_argument("--capas", required=True, nargs="+", type=Path)
    r.add_argument("--profundidades", required=True, nargs="+", type=float, help="Profundidad Z por capa (ej. 1.85 1.28 1.0).")
    r.add_argument("--salida", required=True, type=Path)
    r.add_argument("--preset", choices=PRESETS_CAMARA, default="push_in")
    r.add_argument("--duracion", type=float, default=4.0)
    r.add_argument("--fps", type=int, default=30)
    r.add_argument("--formato", choices=("9x16", "16x9"), default="9x16")
    r.add_argument("--width", type=int, default=None)
    r.add_argument("--height", type=int, default=None)
    r.add_argument("--fuerza", type=float, default=1.0)
    r.add_argument("--sin-optica-35mm", action="store_true")
    r.add_argument("--semilla", type=int, default=17)
    r.add_argument("--workers", type=int, default=4)

    args = ap.parse_args(argv)
    if args.cmd == "verificar":
        rep = verificar_y_reparar_capas(
            args.original,
            args.capas,
            args.salida_dir,
            generar_macro=not args.sin_macro,
        )
        print(
            f"[VERIFICAR 2.5D OK] Sujeto SSIM: {rep['antes']['sujeto']['ssim']} -> {rep['despues']['sujeto']['ssim']} | "
            f"MAE: {rep['antes']['sujeto']['mae']} -> {rep['despues']['sujeto']['mae']}"
        )
        return 0

    w = args.width or (1080 if args.formato == "9x16" else 1920)
    h = args.height or (1920 if args.formato == "9x16" else 1080)
    renderizar_paralaje_pinhole(
        args.capas,
        args.profundidades,
        args.salida,
        preset=args.preset,
        duracion=args.duracion,
        fps=args.fps,
        width=w,
        height=h,
        fuerza=args.fuerza,
        optica_35mm=not args.sin_optica_35mm,
        semilla=args.semilla,
        workers=args.workers,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
