"""Acabado óptico 35 mm determinista y auditoría macro 1:1 para STOP GATE #3.

Reemplaza efectos sintéticos encima de pinturas/renders (bolas blancas, luz plana)
por un pipeline fílmico limpio en float32:
  1. Halation multicapa suave en altas luces (lum > 0.70, tinte cálido).
  2. Aberración cromática radial mínima solo en esquinas (rostros centrales intactos).
  3. Viñeta óptica suave que respeta el piso de luminancia móvil (YAVG).
  4. Shoulder fílmico C1-continuo (tanh) en altas luces + leve lift de negros.
  5. Grano de haluro de plata ponderado por luminancia (orgánico en sombras, limpio en cielos).

Además genera hojas diagnósticas de auditoría 1:1 (`--macro-qa`) con el plano general +
3 recortes exactos al 100 % de píxeles (Sujeto/Rostro, Suelo/Contacto, Luz/Detalle) para
detectar halos, recortes defectuosos, pies flotantes o texturas sintéticas antes de renderizar.

Uso:
  python herramientas/acabado_cine.py --macro-qa hero.png [--salida hero_macro_qa.png]
  python herramientas/acabado_cine.py --imagen hero.png --salida hero_35mm.png
  python herramientas/acabado_cine.py --video clip.mp4 --salida clip_35mm.mp4
"""

from __future__ import annotations

import argparse
import json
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
from _entorno import find_ffmpeg, find_ffprobe
from _gpu_guard import TurnoGPU
from _entorno import asegurar_cv2_en_cli, buscar_python_vision as _buscar_python_vision


def _asegurar_cv2_en_cli() -> None:
    asegurar_cv2_en_cli(__file__, ROOT)


class _CacheMallasOpticas:
    """Cachea mallas de aberración radial y viñeta por resolución (rápido en vídeo)."""

    def __init__(self) -> None:
        self._cache: dict[tuple[int, int, float], dict[str, Any]] = {}

    def obtener(self, h: int, w: int, ca_px: float) -> dict[str, Any]:
        import numpy as np

        key = (h, w, round(float(ca_px), 3))
        hit = self._cache.get(key)
        if hit is not None:
            return hit

        ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
        cx = (w - 1) * 0.5
        cy = (h - 1) * 0.5
        nx = (xs - cx) / max(cx, 1.0)
        ny = (ys - cy) / max(cy, 1.0)
        r2 = np.clip(nx * nx + ny * ny, 0.0, 2.0)

        # Desplazamiento radial cuadrático: 0 en el centro, ca_px en las esquinas
        escala_r = float(ca_px) * 0.5
        dx = nx * r2 * escala_r
        dy = ny * r2 * escala_r

        datos = {
            "r2": r2,
            "map_rx": (xs - dx).astype(np.float32),
            "map_ry": (ys - dy).astype(np.float32),
            "map_bx": (xs + dx).astype(np.float32),
            "map_by": (ys + dy).astype(np.float32),
        }
        self._cache[key] = datos
        return datos


_CACHE_OPTICA = _CacheMallasOpticas()


def aplicar_optica_35mm(
    img_bgr,
    *,
    halation: float = 0.14,
    grain: float = 0.016,
    ca_px: float = 0.55,
    vignette: float = 0.11,
    black_lift: float = 0.008,
    knee: float = 0.82,
    ceiling: float = 0.975,
    seed: int = 17,
    frame_idx: int = 0,
):
    """Aplica acabado óptico 35 mm determinista en float32 sobre un frame BGR uint8."""
    import cv2 as cv
    import numpy as np

    if img_bgr is None or img_bgr.ndim != 3 or img_bgr.shape[2] < 3:
        raise ValueError("Se esperaba una imagen BGR de 3 canales.")

    h, w = img_bgr.shape[:2]
    rgb = cv.cvtColor(img_bgr[:, :, :3], cv.COLOR_BGR2RGB).astype(np.float32) / 255.0

    # 1. Halation multicapa cálida en altas luces (sin lavar sombras)
    if halation > 0.0:
        lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
        hi_mask = np.clip((lum - 0.70) / 0.30, 0.0, 1.0) ** 1.6
        hi_rgb = rgb * hi_mask[:, :, None]
        scale = max(h, w) / 1920.0
        s1 = max(1.0, 6.5 * scale)
        s2 = max(2.0, 22.0 * scale)
        s3 = max(4.0, 56.0 * scale)
        b1 = cv.GaussianBlur(hi_rgb, (0, 0), sigmaX=s1, borderType=cv.BORDER_REFLECT_101)
        b2 = cv.GaussianBlur(hi_rgb, (0, 0), sigmaX=s2, borderType=cv.BORDER_REFLECT_101)
        b3 = cv.GaussianBlur(hi_rgb, (0, 0), sigmaX=s3, borderType=cv.BORDER_REFLECT_101)
        halo = 0.45 * b1 + 0.35 * b2 + 0.20 * b3
        tinte = np.array([1.00, 0.84, 0.64], dtype=np.float32)
        halo_add = np.clip(halo * tinte * float(halation), 0.0, 0.55)
        # Screen blend suave
        rgb = 1.0 - (1.0 - rgb) * (1.0 - halo_add)

    mallas = _CACHE_OPTICA.obtener(h, w, ca_px)

    # 2. Aberración cromática radial muy sutil solo hacia esquinas
    if ca_px > 0.0:
        r_ch = cv.remap(
            rgb[:, :, 0],
            mallas["map_rx"],
            mallas["map_ry"],
            interpolation=cv.INTER_LINEAR,
            borderMode=cv.BORDER_REFLECT_101,
        )
        b_ch = cv.remap(
            rgb[:, :, 2],
            mallas["map_bx"],
            mallas["map_by"],
            interpolation=cv.INTER_LINEAR,
            borderMode=cv.BORDER_REFLECT_101,
        )
        rgb[:, :, 0] = r_ch
        rgb[:, :, 2] = b_ch

    # 3. Viñeta óptica suave (conserva legibilidad móvil)
    if vignette > 0.0:
        vig = np.clip(1.0 - float(vignette) * (mallas["r2"] ** 1.35), 0.65, 1.0)
        rgb *= vig[:, :, None]

    # 4. Black lift suave + shoulder fílmico C1-continuo (tanh) sobre altas luces
    if black_lift > 0.0:
        bl = float(black_lift)
        rgb = bl + rgb * (1.0 - bl)
    span = max(float(ceiling) - float(knee), 1e-4)
    over = np.maximum(rgb - float(knee), 0.0)
    rgb = np.where(rgb > float(knee), float(knee) + span * np.tanh(over / span), rgb)

    # 5. Grano fílmico de haluro de plata ponderado por luminancia (determinista por frame)
    if grain > 0.0:
        lum_post = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
        env = np.clip(1.12 - 0.95 * (np.clip(lum_post, 0.0, 1.0) ** 1.55), 0.12, 1.12)
        rng = np.random.default_rng(int(seed) + int(frame_idx) * 10007)
        mono = rng.standard_normal((h, w), dtype=np.float32)
        mono = cv.GaussianBlur(mono, (0, 0), sigmaX=0.55, borderType=cv.BORDER_REFLECT_101)
        chroma = rng.standard_normal((h, w, 3), dtype=np.float32) * 0.22
        ruido = (mono[:, :, None] * 0.85 + chroma) * (float(grain) * env[:, :, None])
        rgb = rgb + ruido

    out_u8 = np.clip(np.rint(rgb * 255.0), 0, 255).astype(np.uint8)
    return cv.cvtColor(out_u8, cv.COLOR_RGB2BGR)


def procesar_imagen_35mm(entrada: Path, salida: Path, **kwargs: Any) -> Path:
    import cv2 as cv

    img = cv.imread(str(entrada), cv.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"No se pudo leer la imagen: {entrada}")
    out = aplicar_optica_35mm(img, **kwargs)
    salida.parent.mkdir(parents=True, exist_ok=True)
    ext = salida.suffix.lower()
    if ext in (".jpg", ".jpeg"):
        cv.imwrite(str(salida), out, [int(cv.IMWRITE_JPEG_QUALITY), 95])
    else:
        cv.imwrite(str(salida), out)
    return salida


def _probe_video(ruta: Path) -> tuple[int, int, float, bool]:
    res = subprocess.run(
        [
            find_ffprobe(),
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height,r_frame_rate",
            "-of",
            "json",
            str(ruta),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    streams = json.loads(res.stdout).get("streams") or []
    vs = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not vs:
        raise RuntimeError(f"Sin pista de vídeo en {ruta}")
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    w, h = int(vs["width"]), int(vs["height"])
    rate = str(vs.get("r_frame_rate") or "30/1")
    if "/" in rate:
        num, den = rate.split("/", 1)
        fps = float(num) / max(float(den), 1.0)
    else:
        fps = float(rate)
    return w, h, fps, has_audio


def procesar_video_35mm(entrada_mp4: Path, salida_mp4: Path, **kwargs: Any) -> Path:
    """Aplica acabado 35 mm cuadro a cuadro a un MP4 sin B-frames (listo para HyperFrames)."""
    import cv2 as cv

    entrada_mp4 = Path(entrada_mp4).resolve()
    salida_mp4 = Path(salida_mp4).resolve()
    if not entrada_mp4.is_file():
        raise FileNotFoundError(f"Vídeo no encontrado: {entrada_mp4}")

    w, h, fps, has_audio = _probe_video(entrada_mp4)
    salida_mp4.parent.mkdir(parents=True, exist_ok=True)

    ffmpeg = find_ffmpeg()
    with TurnoGPU("acabado_cine"), tempfile.TemporaryDirectory(dir=str(salida_mp4.parent), prefix=".opt35_") as td:
        tmp_out = Path(td) / "out.mp4"
        for encoder, enc_args in (
            ("h264_nvenc", ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "19", "-bf", "0", "-g", "15"]),
            ("libx264", ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-bf", "0", "-g", "15"]),
        ):
            cmd = [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "bgr24",
                "-s",
                f"{w}x{h}",
                "-r",
                f"{fps:.6f}",
                "-i",
                "pipe:0",
            ]
            if has_audio:
                cmd.extend(["-i", str(entrada_mp4), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy"])
            else:
                cmd.extend(["-map", "0:v:0"])
            cmd.extend([*enc_args, "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp_out)])

            cap = cv.VideoCapture(str(entrada_mp4))
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            idx = 0
            try:
                assert proc.stdin is not None
                while True:
                    ok, frame = cap.read()
                    if not ok:
                        break
                    finished = aplicar_optica_35mm(frame, frame_idx=idx, **kwargs)
                    proc.stdin.write(finished.tobytes())
                    idx += 1
                proc.stdin.close()
            except BrokenPipeError:
                pass
            finally:
                cap.release()
            stderr = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
            rc = proc.wait()
            if rc == 0 and tmp_out.is_file() and tmp_out.stat().st_size > 0:
                shutil.move(str(tmp_out), str(salida_mp4))
                return salida_mp4
            if encoder == "libx264":
                raise RuntimeError(f"FFmpeg falló al aplicar óptica 35 mm: {stderr.strip()}")
    return salida_mp4


def _recorte_clamped(img, cx_rel: float, cy_rel: float, cw: int, ch: int):
    h, w = img.shape[:2]
    cw = min(cw, w)
    ch = min(ch, h)
    x0 = int(round(cx_rel * w - cw * 0.5))
    y0 = int(round(cy_rel * h - ch * 0.5))
    x0 = max(0, min(w - cw, x0))
    y0 = max(0, min(h - ch, y0))
    return img[y0 : y0 + ch, x0 : x0 + cw].copy(), (x0, y0, x0 + cw, y0 + ch)


def _auto_zona_luz_detalle(img_bgr, evitar: list[tuple[int, int, int, int]]) -> tuple[float, float]:
    """Localiza una zona de luz/borde arquitectónico representativa sin solapar los otros recortes."""
    import cv2 as cv
    import numpy as np

    h, w = img_bgr.shape[:2]
    gray = cv.cvtColor(img_bgr, cv.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    gx = cv.Sobel(gray, cv.CV_32F, 1, 0, ksize=3)
    gy = cv.Sobel(gray, cv.CV_32F, 0, 1, ksize=3)
    grad = np.hypot(gx, gy)
    score = 0.55 * gray + 0.45 * np.clip(grad * 2.0, 0.0, 1.0)

    mejor = (0.74, 0.28)
    mejor_val = -1.0
    for gy_i in range(4):
        for gx_i in range(4):
            cx = (gx_i + 0.5) / 4.0
            cy = (gy_i + 0.5) / 4.0
            px, py = int(cx * w), int(cy * h)
            if any(x0 <= px <= x1 and y0 <= py <= y1 for x0, y0, x1, y1 in evitar):
                continue
            y0, y1 = int(gy_i * h / 4), int((gy_i + 1) * h / 4)
            x0, x1 = int(gx_i * w / 4), int((gx_i + 1) * w / 4)
            val = float(score[y0:y1, x0:x1].mean())
            if val > mejor_val:
                mejor_val = val
                mejor = (cx, cy)
    return mejor


def generar_hoja_macro_1a1(
    imagen_path: Path,
    salida_path: Path | None = None,
    *,
    crop_w: int = 600,
    crop_h: int = 450,
    zonas: list[tuple[str, float, float]] | None = None,
) -> dict[str, Any]:
    """Genera hoja diagnóstica 2x2: plano completo + 3 recortes reales 1:1 (sin escalar)."""
    import cv2 as cv
    import numpy as np

    imagen_path = Path(imagen_path).resolve()
    img = cv.imread(str(imagen_path), cv.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"No se pudo leer la imagen: {imagen_path}")

    h, w = img.shape[:2]
    b, g, r = img[:, :, 0].astype(np.float32), img[:, :, 1].astype(np.float32), img[:, :, 2].astype(np.float32)
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    yavg = float(lum.mean())
    pct_hi = float((lum > 250.0).mean() * 100.0)
    pct_lo = float((lum < 8.0).mean() * 100.0)

    cw = min(int(crop_w), w)
    ch = min(int(crop_h), h)
    colores_bgr = [(80, 215, 255), (90, 230, 120), (255, 165, 85)]

    cajas: list[tuple[int, int, int, int]] = []
    recortes: list[tuple[str, Any, tuple[int, int, int, int], tuple[int, int, int]]] = []

    if zonas:
        lista_zonas = zonas[:3]
    else:
        _, box1 = _recorte_clamped(img, 0.45, 0.30, cw, ch)
        _, box2 = _recorte_clamped(img, 0.50, 0.80, cw, ch)
        cx3, cy3 = _auto_zona_luz_detalle(img, [box1, box2])
        lista_zonas = [
            ("1:1 SUJETO / ROSTRO", 0.45, 0.30),
            ("1:1 SUELO / CONTACTO", 0.50, 0.80),
            ("1:1 LUZ / BORDE / TEXTURA", cx3, cy3),
        ]

    for idx, (titulo, cx, cy) in enumerate(lista_zonas):
        crop, box = _recorte_clamped(img, cx, cy, cw, ch)
        cajas.append(box)
        recortes.append((titulo, crop, box, colores_bgr[idx % len(colores_bgr)]))

    # Paneles 2x2 de tamaño uniforme (header 34 px + área útil cw x ch)
    hdr_h = 34
    pw, ph = max(cw, 480), max(ch, 360)
    panel_h = ph + hdr_h
    hoja = np.full((panel_h * 2, pw * 2, 3), (18, 20, 24), dtype=np.uint8)

    def _poner_header(dest, texto: str, color_bgr: tuple[int, int, int]):
        dest[:hdr_h, :] = (24, 27, 33)
        cv.rectangle(dest, (0, 0), (8, hdr_h - 1), color_bgr, -1)
        cv.putText(dest, texto, (16, 23), cv.FONT_HERSHEY_SIMPLEX, 0.56, (235, 238, 244), 1, cv.LINE_AA)

    # Panel 0 (arriba izquierda): plano general con marcas exactas de los 3 recortes 1:1
    overview = img.copy()
    grosor = max(3, int(round(max(h, w) / 420.0)))
    for idx, (_, _, (x0, y0, x1, y1), col) in enumerate(recortes, 1):
        cv.rectangle(overview, (x0, y0), (x1, y1), col, grosor)
        cv.putText(overview, f"#{idx}", (x0 + 10, y0 + 36), cv.FONT_HERSHEY_SIMPLEX, 1.0, col, 2, cv.LINE_AA)

    escala = min(pw / w, ph / h)
    nw, nh = max(1, int(round(w * escala))), max(1, int(round(h * escala)))
    ov_res = cv.resize(overview, (nw, nh), interpolation=cv.INTER_AREA)
    p0 = hoja[0:panel_h, 0:pw]
    _poner_header(p0, f"PLANO COMPLETO ({w}x{h}) | YAVG {yavg:.1f}/255", (200, 208, 220))
    ox = (pw - nw) // 2
    oy = hdr_h + (ph - nh) // 2
    p0[oy : oy + nh, ox : ox + nw] = ov_res

    posiciones = [(0, pw), (panel_h, 0), (panel_h, pw)]
    for idx, ((titulo, crop, (x0, y0, x1, y1), col), (py, px)) in enumerate(zip(recortes, posiciones), 1):
        panel = hoja[py : py + panel_h, px : px + pw]
        _poner_header(panel, f"#{idx} {titulo} [{x0}:{x1}, {y0}:{y1}]", col)
        ch_r, cw_r = crop.shape[:2]
        cx0 = (pw - cw_r) // 2
        cy0 = hdr_h + (ph - ch_r) // 2
        panel[cy0 : cy0 + ch_r, cx0 : cx0 + cw_r] = crop

    out_p = Path(salida_path).resolve() if salida_path else imagen_path.with_name(f"{imagen_path.stem}_macro_qa.png")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    cv.imwrite(str(out_p), hoja)

    return {
        "imagen": str(imagen_path),
        "hoja_macro": str(out_p),
        "ancho": w,
        "alto": h,
        "yavg_255": round(yavg, 2),
        "pct_quemado": round(pct_hi, 3),
        "pct_aplastado": round(pct_lo, 3),
        "recortes": [
            {"etiqueta": t, "caja_px": list(b)} for t, _, b, _ in recortes
        ],
    }


def main(argv: list[str] | None = None) -> int:
    _asegurar_cv2_en_cli()
    ap = argparse.ArgumentParser(description="Acabado óptico 35 mm y auditoría macro 1:1 (STOP GATE #3).")
    ap.add_argument("--macro-qa", type=Path, help="Genera hoja diagnóstica 2x2 con 3 recortes 1:1 de la imagen.")
    ap.add_argument("--imagen", type=Path, help="Aplica acabado óptico 35 mm a una imagen PNG/JPG.")
    ap.add_argument("--video", type=Path, help="Aplica acabado óptico 35 mm cuadro a cuadro a un MP4.")
    ap.add_argument("--salida", type=Path, default=None, help="Ruta de salida.")
    ap.add_argument("--halation", type=float, default=0.14)
    ap.add_argument("--grain", type=float, default=0.016)
    ap.add_argument("--ca-px", type=float, default=0.55)
    ap.add_argument("--vignette", type=float, default=0.11)
    ap.add_argument("--semilla", type=int, default=17)
    ap.add_argument("--crop-w", type=int, default=600)
    ap.add_argument("--crop-h", type=int, default=450)
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args(argv)

    opt_kw = dict(
        halation=args.halation,
        grain=args.grain,
        ca_px=args.ca_px,
        vignette=args.vignette,
        seed=args.semilla,
    )

    if args.macro_qa:
        info = generar_hoja_macro_1a1(args.macro_qa, args.salida, crop_w=args.crop_w, crop_h=args.crop_h)
        if args.as_json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        else:
            print(f"[MACRO QA 1:1 OK] {info['hoja_macro']} | YAVG={info['yavg_255']}/255 | quemado={info['pct_quemado']}% | aplastado={info['pct_aplastado']}%")
        return 0

    if args.imagen:
        dst = args.salida or args.imagen.with_name(f"{args.imagen.stem}_35mm{args.imagen.suffix}")
        out = procesar_imagen_35mm(args.imagen, dst, **opt_kw)
        print(f"[35MM IMG OK] {out}")
        return 0

    if args.video:
        dst = args.salida or args.video
        out = procesar_video_35mm(args.video, dst, **opt_kw)
        print(f"[35MM VIDEO OK] {out}")
        return 0

    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
