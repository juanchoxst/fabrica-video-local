"""Motor de efectos virales en GPU (RVM FP16 + FFmpeg NVENC) para A-roll y Prédicas (Estilo #3).

Aplica efectos que requieren separación real sujeto/fondo (colocar texto gigante detrás de la
cabeza del presentador, foco apagando el fondo, punch-in rápido y freeze-frame con apunte):
  - backdrop_word : Texto gigante en el fondo detrás del presentador (usa máscara RVM FP16).
  - spotlight     : Oscurece la sala (-72 %) manteniendo al presentador iluminado y nítido.
  - lean_in       : Punch-in rápido (zoom 1.16x) centrado en rostro sobre una palabra clave.
  - pause_point   : Congela el instante clave, atenúa el fondo y dibuja flecha + nota manuscrita.

Auto-delega al entorno GPU CUDA unificado (`herramientas/qwen-tts/.venv`) si el Python actual
no tiene PyTorch instalado. Conserva intacta la pista de audio original.

Uso:
  python herramientas/mejora-aroll/efectos_aroll_gpu.py --entrada clip.mp4 --efectos fx.json --salida clip_fx.mp4
  python herramientas/mejora-aroll/efectos_aroll_gpu.py --entrada clip.mp4 --efectos fx.json --prueba-segundo 4.2 --salida preview.png
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MODEL_PATH = HERE / "rvm_mobilenetv3_fp16.torchscript"
UNIFIED_PY = ROOT / "herramientas" / "qwen-tts" / ".venv" / "Scripts" / "python.exe"
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
from _entorno import find_ffmpeg, probe_media
from _gpu_guard import GuardiaTermica, TurnoGPU, liberar_vram

EFECTOS_VALIDOS = ("backdrop_word", "spotlight", "lean_in", "pause_point")


def _buscar_ffmpeg() -> str:
    return find_ffmpeg()


def _hex_a_rgb(hex_color: str, default: tuple[int, int, int] = (250, 204, 21)) -> tuple[int, int, int]:
    c = str(hex_color or "").strip().lstrip("#")
    if len(c) != 6:
        return default
    try:
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))
    except ValueError:
        return default


def evaluar_envelope(t: float, inicio: float, fin: float, fade_in: float = 0.22, fade_out: float = 0.22) -> float:
    """Envolvente Hermite C1 suave (0..1) determinista para entrada/salida de un efecto."""
    if t < inicio or t > fin or fin <= inicio:
        return 0.0
    fi = min(max(0.01, float(fade_in)), (fin - inicio) * 0.45)
    fo = min(max(0.01, float(fade_out)), (fin - inicio) * 0.45)
    if t < inicio + fi:
        u = (t - inicio) / fi
        return u * u * (3.0 - 2.0 * u)
    if t > fin - fo:
        u = (fin - t) / fo
        return u * u * (3.0 - 2.0 * u)
    return 1.0


def validar_efectos(efectos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Valida y normaliza una lista JSON de efectos A-roll GPU."""
    if not isinstance(efectos, list) or not efectos:
        raise ValueError("La lista de efectos debe ser un arreglo JSON no vacío.")
    out: list[dict[str, Any]] = []
    for idx, raw in enumerate(efectos, 1):
        tipo = str(raw.get("tipo") or "").strip().lower()
        if tipo not in EFECTOS_VALIDOS:
            raise ValueError(f"Efecto #{idx} desconocido '{tipo}'. Válidos: {', '.join(EFECTOS_VALIDOS)}")
        ini = float(raw.get("inicio", 0.0))
        fin = float(raw.get("fin", ini + 2.0))
        if fin <= ini:
            raise ValueError(f"Efecto #{idx} ({tipo}): 'fin' ({fin}) debe ser mayor que 'inicio' ({ini}).")
        item = {
            "tipo": tipo,
            "inicio": ini,
            "fin": fin,
            "texto": str(raw.get("texto") or "").strip(),
            "color": str(raw.get("color") or "#FACC15").strip(),
            "oscuridad": max(0.0, min(0.92, float(raw.get("oscuridad", 0.72)))),
            "zoom": max(1.02, min(1.38, float(raw.get("zoom", 1.16)))),
            "cx_rel": max(0.15, min(0.85, float(raw.get("cx_rel", 0.50)))),
            "cy_rel": max(0.15, min(0.75, float(raw.get("cy_rel", 0.36)))),
            "y_rel": max(0.10, min(0.65, float(raw.get("y_rel", 0.24)))),
            "flecha_x": max(0.10, min(0.90, float(raw.get("flecha_x", 0.54)))),
            "flecha_y": max(0.15, min(0.85, float(raw.get("flecha_y", 0.46)))),
            "fade_in": float(raw.get("fade_in", 0.22)),
            "fade_out": float(raw.get("fade_out", 0.22)),
        }
        if tipo in ("backdrop_word", "pause_point") and not item["texto"]:
            raise ValueError(f"Efecto #{idx} ({tipo}) requiere 'texto'.")
        out.append(item)
    return out


def _cargar_fuente(tamano_px: int, manuscrita: bool = False):
    from PIL import ImageFont

    fuentes_dir = ROOT / "recursos" / "fuentes"
    candidatas = (
        ["Caveat-Variable.ttf", "Montserrat-Variable.ttf"]
        if manuscrita
        else ["Anton-Regular.ttf", "ArchivoBlack-Regular.ttf", "Oswald-Variable.ttf", "Montserrat-Variable.ttf"]
    )
    for nombre in candidatas:
        p = fuentes_dir / nombre
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=tamano_px)
            except Exception:
                continue
    return ImageFont.load_default()


def _dibujar_backdrop_word(bg_u8, texto: str, color_hex: str, y_rel: float, env: float):
    import numpy as np
    from PIL import Image, ImageDraw

    h, w = bg_u8.shape[:2]
    capa = Image.fromarray(bg_u8, mode="RGB").convert("RGBA")
    over = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(over)
    tam = int(min(w, h) * (0.21 if len(texto) <= 7 else 0.14))
    font = _cargar_fuente(max(48, tam), manuscrita=False)
    bbox = draw.textbbox((0, 0), texto.upper(), font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = int((w - tw) * 0.5)
    y = int(h * y_rel - th * 0.5 + (1.0 - env) * 34.0)
    rgb = _hex_a_rgb(color_hex)
    a = int(round(242 * env))
    draw.text((x + 6, y + 8), texto.upper(), font=font, fill=(0, 0, 0, int(a * 0.45)))
    draw.text((x, y), texto.upper(), font=font, fill=(*rgb, a))
    comp = Image.alpha_composite(capa, over).convert("RGB")
    return np.asarray(comp, dtype=np.uint8)


def _dibujar_pause_point(frame_u8, texto: str, color_hex: str, fx: float, fy: float, env: float):
    import numpy as np
    from PIL import Image, ImageDraw

    h, w = frame_u8.shape[:2]
    capa = Image.fromarray(frame_u8, mode="RGB").convert("RGBA")
    over = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(over)
    rgb = _hex_a_rgb(color_hex)
    a = int(round(255 * env))
    tx, ty = int(fx * w), int(fy * h)
    nx = int(w * (0.12 if fx > 0.45 else 0.58))
    ny = int(h * 0.22)
    font = _cargar_fuente(max(42, int(min(w, h) * 0.06)), manuscrita=True)
    bbox = draw.textbbox((0, 0), texto, font=font)
    pad = 14
    draw.rounded_rectangle(
        [nx - pad, ny - pad, nx + (bbox[2] - bbox[0]) + pad, ny + (bbox[3] - bbox[1]) + pad],
        radius=12,
        fill=(10, 14, 22, int(a * 0.78)),
        outline=(*rgb, a),
        width=3,
    )
    draw.text((nx, ny), texto, font=font, fill=(*rgb, a))

    # Flecha curva cuadrática hacia el objetivo
    sx = nx + (bbox[2] - bbox[0]) // 2
    sy = ny + (bbox[3] - bbox[1]) + pad
    cx, cy = int((sx + tx) * 0.5 + 40), int(min(sy, ty) - 25)
    pts = []
    for k in range(25):
        u = (k / 24.0) * env
        px = (1 - u) ** 2 * sx + 2 * (1 - u) * u * cx + u ** 2 * tx
        py = (1 - u) ** 2 * sy + 2 * (1 - u) * u * cy + u ** 2 * ty
        pts.append((px, py))
    if len(pts) >= 2:
        draw.line(pts, fill=(*rgb, a), width=7)
    r = 16
    draw.ellipse([tx - r, ty - r, tx + r, ty + r], outline=(*rgb, a), width=5)
    comp = Image.alpha_composite(capa, over).convert("RGB")
    return np.asarray(comp, dtype=np.uint8)


def _aplicar_zoom(frame_u8, zoom: float, cx_rel: float = 0.50, cy_rel: float = 0.38):
    import numpy as np
    from PIL import Image

    if zoom <= 1.001:
        return frame_u8
    h, w = frame_u8.shape[:2]
    nw = max(2, int(round(w / zoom)))
    nh = max(2, int(round(h / zoom)))
    x0 = max(0, min(w - nw, int(round(cx_rel * w - nw * 0.5))))
    y0 = max(0, min(h - nh, int(round(cy_rel * h - nh * 0.5))))
    crop = Image.fromarray(frame_u8[y0 : y0 + nh, x0 : x0 + nw], mode="RGB")
    resized = crop.resize((w, h), resample=Image.Resampling.BICUBIC)
    return np.asarray(resized, dtype=np.uint8)


def _asegurar_torch_en_cli() -> None:
    try:
        import torch  # noqa: F401
    except ImportError:
        if UNIFIED_PY.is_file() and Path(sys.executable).resolve() != UNIFIED_PY.resolve():
            raise SystemExit(subprocess.call([str(UNIFIED_PY), str(Path(__file__).resolve()), *sys.argv[1:]]))
        raise


def _probe_video(ruta: Path) -> tuple[int, int, float]:
    info = probe_media(ruta)
    return int(info["width"]), int(info["height"]), float(info["fps"] or 30.0)


def aplicar_efectos_video_gpu(
    entrada: Path,
    salida: Path,
    efectos: list[dict[str, Any]],
    *,
    width: int | None = None,
    height: int | None = None,
    fps: int | None = None,
    prueba_segundo: float | None = None,
) -> Path:
    import numpy as np
    from PIL import Image
    import torch

    entrada = Path(entrada).resolve()
    salida = Path(salida).resolve()
    lista = validar_efectos(efectos)
    vw, vh, vfps = _probe_video(entrada)
    w = int(width or vw)
    h = int(height or vh)
    fps_out = float(fps or round(vfps))
    ffmpeg = _buscar_ffmpeg()

    usa_rvm = any(fx["tipo"] in ("backdrop_word", "spotlight", "pause_point") for fx in lista)
    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    model = torch.jit.load(str(MODEL_PATH), map_location=device).eval() if (usa_rvm and MODEL_PATH.is_file()) else None
    rec = [None, None, None, None]
    last_rvm_t: list[float] = [-99.0]

    @torch.no_grad()
    def _alpha_rvm(frame_rgb_u8, t_now: float):
        nonlocal rec
        if model is None:
            return np.zeros((h, w, 1), dtype=np.float32)
        # Si hubo salto temporal > 0.15 s sin correr RVM, reiniciar memoria recurrente para evitar fantasmas
        if (t_now - last_rvm_t[0]) > 0.15:
            rec = [None, None, None, None]
        last_rvm_t[0] = t_now
        src = torch.from_numpy(frame_rgb_u8).to(device=device, dtype=torch.float16 if device.type == "cuda" else torch.float32)
        src = src.permute(2, 0, 1).unsqueeze(0) / 255.0
        _, pha, *rec = model(src, *rec, downsample_ratio=min(0.45, 512.0 / max(h, w)))
        return pha[0, 0].float().clamp(0.0, 1.0).cpu().numpy()[:, :, None]

    freeze_cache: dict[int, tuple[Any, Any]] = {}

    def _procesar_frame(frame_u8, t: float):
        activos = [(idx, fx, evaluar_envelope(t, fx["inicio"], fx["fin"], fx["fade_in"], fx["fade_out"])) for idx, fx in enumerate(lista)]
        activos = [(idx, fx, env) for idx, fx, env in activos if env > 0.001]
        if not activos:
            return frame_u8

        out = frame_u8
        necesita_matte = any(fx["tipo"] in ("backdrop_word", "spotlight", "pause_point") for _, fx, _ in activos)
        pause_hit = next(((idx, fx, env) for idx, fx, env in activos if fx["tipo"] == "pause_point"), None)

        if pause_hit is not None:
            pidx, pfx, penv = pause_hit
            if pidx not in freeze_cache:
                freeze_cache[pidx] = (frame_u8.copy(), _alpha_rvm(frame_u8, t))
            base_f, alpha = freeze_cache[pidx]
            bg = (base_f.astype(np.float32) * (1.0 - 0.55 * penv)).astype(np.uint8)
            comp = np.clip(base_f.astype(np.float32) * alpha + bg.astype(np.float32) * (1.0 - alpha), 0, 255).astype(np.uint8)
            return _dibujar_pause_point(comp, pfx["texto"], pfx["color"], pfx["flecha_x"], pfx["flecha_y"], penv)

        if necesita_matte:
            alpha = _alpha_rvm(out, t)
            bg = out.astype(np.float32)
            for _, fx, env in activos:
                if fx["tipo"] == "spotlight":
                    bg *= 1.0 - fx["oscuridad"] * env
            bg_u8 = np.clip(bg, 0, 255).astype(np.uint8)
            for _, fx, env in activos:
                if fx["tipo"] == "backdrop_word":
                    bg_u8 = _dibujar_backdrop_word(bg_u8, fx["texto"], fx["color"], fx["y_rel"], env)
            out = np.clip(out.astype(np.float32) * alpha + bg_u8.astype(np.float32) * (1.0 - alpha), 0, 255).astype(np.uint8)

        zoom_total = 1.0
        zoom_cx, zoom_cy = 0.50, 0.36
        for _, fx, env in activos:
            if fx["tipo"] == "lean_in":
                cand_z = 1.0 + (fx["zoom"] - 1.0) * env
                if cand_z > zoom_total:
                    zoom_total = cand_z
                    zoom_cx = fx.get("cx_rel", 0.50)
                    zoom_cy = fx.get("cy_rel", 0.36)
        if zoom_total > 1.001:
            out = _aplicar_zoom(out, zoom_total, cx_rel=zoom_cx, cy_rel=zoom_cy)
        return out

    salida.parent.mkdir(parents=True, exist_ok=True)
    frame_bytes = w * h * 3

    if prueba_segundo is not None:
        ss = max(0.0, float(prueba_segundo) - 0.2)
        cmd_in = [
            ffmpeg, "-y", "-ss", f"{ss:.3f}", "-i", str(entrada),
            "-frames:v", "8", "-vf", f"scale={w}:{h},fps={fps_out}",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ]
        raw = subprocess.run(cmd_in, capture_output=True, check=True).stdout
        ultimo = None
        for i in range(len(raw) // frame_bytes):
            arr = np.frombuffer(raw[i * frame_bytes : (i + 1) * frame_bytes], dtype=np.uint8).reshape(h, w, 3).copy()
            ultimo = _procesar_frame(arr, ss + i / fps_out)
        if ultimo is None:
            raise RuntimeError("No se pudo extraer fotograma de prueba.")
        Image.fromarray(ultimo).save(str(salida))
        print(f"[AROLL FX PREVIEW OK] {salida}")
        return salida

    # Si hay pause_point, atenuar brevemente el audio en la ventana congelada si no se pidió mantenerlo vivo
    audio_filters = []
    for fx in lista:
        if fx["tipo"] == "pause_point" and not fx.get("mantener_audio", False):
            audio_filters.append(f"volume=enable='between(t,{fx['inicio']:.3f},{fx['fin']:.3f})':volume=0.12")

    cmd_dec = [
        ffmpeg, "-i", str(entrada),
        "-vf", f"scale={w}:{h},fps={fps_out}",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    cmd_enc = [
        ffmpeg, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{w}x{h}", "-pix_fmt", "rgb24", "-r", f"{fps_out}", "-i", "-",
        "-i", str(entrada),
        "-map", "0:v:0", "-map", "1:a:0?",
        "-c:v", "h264_nvenc", "-preset", "p5", "-cq", "18", "-g", "15", "-bf", "0", "-pix_fmt", "yuv420p",
    ]
    if audio_filters:
        cmd_enc.extend(["-af", ",".join(audio_filters), "-c:a", "aac", "-ar", "48000", "-b:a", "192k"])
    else:
        cmd_enc.extend(["-c:a", "copy"])
    cmd_enc.extend(["-movflags", "+faststart", str(salida)])

    guardia = GuardiaTermica(etiqueta="efectos_aroll")
    with TurnoGPU("efectos_aroll"):
        p_dec = subprocess.Popen(cmd_dec, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        p_enc = subprocess.Popen(cmd_enc, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        assert p_dec.stdout is not None and p_enc.stdin is not None
        idx = 0
        try:
            while True:
                chunk = p_dec.stdout.read(frame_bytes)
                if len(chunk) < frame_bytes:
                    break
                arr = np.frombuffer(chunk, dtype=np.uint8).reshape(h, w, 3).copy()
                out_f = _procesar_frame(arr, idx / fps_out)
                p_enc.stdin.write(out_f.tobytes())
                idx += 1
                if idx % 60 == 0:
                    guardia.revisar()
        finally:
            p_dec.stdout.close()
            p_enc.stdin.close()
            p_dec.wait()
            rc_enc = p_enc.wait()
            del model
            liberar_vram()
    if rc_enc != 0:
        raise RuntimeError("Error codificando vídeo con efectos A-roll GPU.")
    print(f"[AROLL FX GPU OK] {salida} ({idx} frames @ {fps_out:.0f} fps)")
    return salida


def main(argv: list[str] | None = None) -> int:
    _asegurar_torch_en_cli()
    ap = argparse.ArgumentParser(description="Efectos virales GPU (RVM FP16) para A-roll y prédicas.")
    ap.add_argument("--entrada", required=True, type=Path)
    ap.add_argument("--efectos", required=True, type=Path, help="JSON con lista de efectos (backdrop_word, spotlight, lean_in, pause_point).")
    ap.add_argument("--salida", required=True, type=Path)
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--fps", type=int, default=None)
    ap.add_argument("--prueba-segundo", type=float, default=None, help="Renderiza solo 1 PNG en ese segundo para validar encuadre.")
    args = ap.parse_args(argv)
    efectos = json.loads(args.efectos.read_text(encoding="utf-8-sig"))
    aplicar_efectos_video_gpu(
        args.entrada,
        args.salida,
        efectos,
        width=args.width,
        height=args.height,
        fps=args.fps,
        prueba_segundo=args.prueba_segundo,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
