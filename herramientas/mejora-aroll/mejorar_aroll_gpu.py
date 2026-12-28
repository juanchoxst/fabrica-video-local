"""
Mejorador Cinematográfico de A-Roll en GPU (RTX 5070 — PyTorch CUDA + RobustVideoMatting FP16 + FFmpeg NVENC)
- Separa al presentador del fondo sin parpadeos (recorte de pelo real)
- Aplica bokeh óptico f/1.4 al fondo + oscurecimiento y tono frío cinematográfico (separación de profundidad)
- Aplica color grading documental al sujeto (curva S suave, calidez natural en piel, micro-suavizado + nitidez ojos)
- Exporta directo con h264_nvenc (GPU NVIDIA)

Uso:
  python mejorar_aroll_gpu.py --entrada video.mp4 --prueba-frame 150 --salida antes_despues.jpg
  python mejorar_aroll_gpu.py --entrada video.mp4 --salida video_cine_gpu.mp4
"""

import argparse
import glob
import math
import os
import subprocess
import sys
import numpy as np
from PIL import Image
import torch
import torch.nn.functional as F

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(SCRIPT_DIR, "rvm_mobilenetv3_fp16.torchscript")
_HERR_DIR = os.path.dirname(SCRIPT_DIR)
if _HERR_DIR not in sys.path:
    sys.path.insert(0, _HERR_DIR)
from _entorno import find_ffmpeg, probe_media
from _gpu_guard import GuardiaTermica, TurnoGPU, liberar_vram


def make_gaussian_kernel1d(radius, sigma, device, dtype):
    x = torch.arange(-radius, radius + 1, device=device, dtype=dtype)
    k = torch.exp(-0.5 * (x / sigma) ** 2)
    k = k / k.sum()
    return k


def gaussian_blur_gpu(img_nchw, kernel1d):
    """Blur separable ultra-rápido en GPU (1xCxHxW)."""
    c = img_nchw.shape[1]
    r = kernel1d.shape[0] // 2
    kx = kernel1d.view(1, 1, 1, -1).expand(c, 1, 1, -1)
    ky = kernel1d.view(1, 1, -1, 1).expand(c, 1, -1, 1)
    out = F.pad(img_nchw, (r, r, 0, 0), mode="reflect")
    out = F.conv2d(out, kx, groups=c)
    out = F.pad(out, (0, 0, r, r), mode="reflect")
    out = F.conv2d(out, ky, groups=c)
    return out


def make_vignette(h, w, device, dtype):
    yy = torch.linspace(-1.0, 1.0, h, device=device, dtype=dtype).view(1, 1, h, 1)
    xx = torch.linspace(-1.0, 1.0, w, device=device, dtype=dtype).view(1, 1, 1, w)
    dist2 = (xx ** 2) * 0.85 + (yy ** 2) * 1.05
    vig = torch.clamp(1.0 - 0.30 * (dist2 ** 1.35), 0.65, 1.0)
    return vig


def s_curve(x, strength=0.18):
    """Curva S cinematográfica suave que enriquece sombras y medios tonos sin quemar luces."""
    return torch.clamp(x + strength * (x - 0.5) * (1.0 - 4.0 * (x - 0.5) ** 2) * 0.85, 0.0, 1.0)


@torch.no_grad()
def procesar_frame_gpu(frame_rgb_u8, model, rec, kernels, vignette, device):
    """Recibe HxWx3 uint8 -> devuelve HxWx3 uint8 mejorado cinematográficamente en GPU."""
    src = torch.from_numpy(frame_rgb_u8).to(device=device, dtype=torch.float16).permute(2, 0, 1).unsqueeze(0) / 255.0
    h, w = src.shape[2], src.shape[3]

    # 1) Segmentación RVM en GPU (downsample_ratio=0.30 para 1080p súper rápido y nítido)
    _, pha, *rec_out = model(src, *rec, downsample_ratio=0.30)

    # Suavizar mínimamente el borde de la máscara (1.5 px) para integración óptica real sin halo
    alpha = gaussian_blur_gpu(pha.float(), kernels["edge"]).clamp(0.0, 1.0)
    src_f = src.float()

    # 2) FONDO: Bokeh óptico (blur en media resolución para suavidad de lente real + velocidad brutal)
    bg_small = F.interpolate(src_f, scale_factor=0.5, mode="bilinear", align_corners=False)
    bg_blur = gaussian_blur_gpu(bg_small, kernels["bokeh"])
    bg_blur = gaussian_blur_gpu(bg_blur, kernels["bokeh"])
    bg = F.interpolate(bg_blur, size=(h, w), mode="bilinear", align_corners=False)

    # Oscurecer fondo (-22%) y darle tinte cinematográfico ligeramente más frío/slate
    bg_luma = 0.299 * bg[:, 0:1] + 0.587 * bg[:, 1:2] + 0.114 * bg[:, 2:3]
    bg = bg_luma * 0.22 + bg * 0.78  # desaturación sutil del fondo
    bg_tint = torch.tensor([0.74, 0.78, 0.86], device=device, dtype=torch.float32).view(1, 3, 1, 1)
    bg = (bg * bg_tint).clamp(0.0, 1.0)

    # 3) SUJETO (presentador): Color grading cinematográfico + piel limpia natural + micro-nitidez ojos
    fg = src_f
    # Balance cálido sutil + riqueza de contraste cinematográfico
    fg_wb = torch.tensor([1.03, 1.00, 0.96], device=device, dtype=torch.float32).view(1, 3, 1, 1)
    fg = (fg * fg_wb).clamp(0.0, 1.0)
    fg = s_curve(fg, strength=0.22)

    # Micro-suavizado sutil solo de ruido/compresión (mezcla 20% suave) + nitidez fina (unsharp mask 28%)
    fg_smooth = gaussian_blur_gpu(fg, kernels["skin"])
    fg_fine = gaussian_blur_gpu(fg, kernels["sharp"])
    # Detectar zonas de piel aproximadas (R > G > B y saturación moderada) para suavizar solo piel sin perder nitidez en pelo/ojos
    r, g, b = fg[:, 0:1], fg[:, 1:2], fg[:, 2:3]
    skin_mask = ((r > 0.30) & (g > 0.18) & (r > g * 1.06) & (g > b * 1.02)).float()
    skin_mask = gaussian_blur_gpu(skin_mask, kernels["skin"])
    fg_clean = fg * (1.0 - 0.22 * skin_mask) + fg_smooth * (0.22 * skin_mask)
    # Realce de micro-contraste y nitidez (ojos, cejas, textura natural)
    fg_final = (fg_clean + 0.30 * (fg_clean - fg_fine)).clamp(0.0, 1.0)

    # Saturación natural +6% en sujeto
    fg_luma = 0.299 * fg_final[:, 0:1] + 0.587 * fg_final[:, 1:2] + 0.114 * fg_final[:, 2:3]
    fg_final = (fg_luma + (fg_final - fg_luma) * 1.06).clamp(0.0, 1.0)

    # 4) Composición final + viñeta óptica sutil
    comp = (fg_final * alpha + bg * (1.0 - alpha)) * vignette
    comp = comp.clamp(0.0, 1.0)

    out_u8 = (comp.squeeze(0).permute(1, 2, 0) * 255.0).round().to(torch.uint8).cpu().numpy()
    return out_u8, rec_out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--entrada", required=True)
    parser.add_argument("--salida", required=True)
    parser.add_argument("--prueba-frame", type=int, default=-1, help="Si >=0, guarda comparativa antes/después de ese segundo")
    parser.add_argument("--width", type=int, default=None, help="Ancho salida (defecto: preserva el de entrada)")
    parser.add_argument("--height", type=int, default=None, help="Alto salida (defecto: preserva el de entrada)")
    parser.add_argument("--fps", type=int, default=None, help="FPS salida (defecto: 30 o el nativo redondeado)")
    parser.add_argument("--umbral-corte", type=float, default=26.0, help="Diferencia media RGB para resetear memoria RVM en cortes de escena.")
    args = parser.parse_args()

    info = probe_media(args.entrada)
    width = int(args.width or info.get("width") or 1920)
    height = int(args.height or info.get("height") or 1080)
    # Asegurar dimensiones pares para yuv420p/NVENC
    width -= width % 2
    height -= height % 2
    fps = int(args.fps or 30)

    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    print(f"[Mejora A-Roll GPU] Dispositivo: {device} | Resolución: {width}x{height} @ {fps} fps")
    ffmpeg = find_ffmpeg()
    guardia = GuardiaTermica(etiqueta="aroll_rvm")

    with TurnoGPU("aroll_rvm"):
        model = torch.jit.load(MODEL_PATH, map_location=device).eval()

        kernels = {
            "bokeh": make_gaussian_kernel1d(14, 7.5, device, torch.float32),
            "edge": make_gaussian_kernel1d(2, 1.1, device, torch.float32),
            "skin": make_gaussian_kernel1d(4, 2.0, device, torch.float32),
            "sharp": make_gaussian_kernel1d(2, 0.9, device, torch.float32),
        }
        vignette = make_vignette(height, width, device, torch.float32)

        if args.prueba_frame >= 0:
            # Extraer 6 frames consecutivos desde el segundo indicado para que RVM estabilice la memoria temporal
            ss = max(0, args.prueba_frame)
            cmd_in = [
                ffmpeg, "-y", "-ss", str(ss), "-i", args.entrada,
                "-frames:v", "6", "-vf", f"scale={width}:{height}",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-"
            ]
            raw = subprocess.run(cmd_in, capture_output=True).stdout
            frame_bytes = width * height * 3
            rec = [None, None, None, None]
            orig = None
            out = None
            for i in range(len(raw) // frame_bytes):
                arr = np.frombuffer(raw[i * frame_bytes : (i + 1) * frame_bytes], dtype=np.uint8).reshape(height, width, 3).copy()
                orig = arr
                out, rec = procesar_frame_gpu(arr, model, rec, kernels, vignette, device)
            # Crear comparativa lado a lado (mitad izq original, mitad der mejorado, con línea divisoria)
            mitad = width // 2
            comp_img = np.concatenate([orig[:, :mitad], out[:, mitad:]], axis=1)
            comp_img[:, mitad - 2 : mitad + 2] = [255, 220, 60]
            Image.fromarray(comp_img).save(args.salida, quality=94)
            # Guardar también el frame completo mejorado al lado
            full_path = os.path.splitext(args.salida)[0] + "_completo.jpg"
            Image.fromarray(out).save(full_path, quality=94)
            print(f"[OK] Comparativa guardada: {args.salida}")
            print(f"[OK] Frame mejorado completo: {full_path}")
            del model
            liberar_vram()
            return

        # Procesamiento de video completo en streaming GPU -> NVENC (seek-exacto: -g 15 -bf 0)
        cmd_dec = [
            ffmpeg, "-i", args.entrada,
            "-vf", f"scale={width}:{height},fps={fps}",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"
        ]
        cmd_enc = [
            ffmpeg, "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps), "-i", "-",
            "-i", args.entrada,
            "-map", "0:v:0", "-map", "1:a:0?",
            "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "18", "-g", "15", "-bf", "0", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
            args.salida
        ]
        p_dec = subprocess.Popen(cmd_dec, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        p_enc = subprocess.Popen(cmd_enc, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

        frame_bytes = width * height * 3
        rec = [None, None, None, None]
        prev_thumb = None
        count = 0
        cortes_reset = 0
        try:
            while True:
                chunk = p_dec.stdout.read(frame_bytes)
                if len(chunk) < frame_bytes:
                    break
                arr = np.frombuffer(chunk, dtype=np.uint8).reshape(height, width, 3).copy()
                thumb = arr[::16, ::16].astype(np.float32)
                if prev_thumb is not None:
                    diff = float(np.mean(np.abs(thumb - prev_thumb)))
                    if diff > args.umbral_corte:
                        # Reiniciar estado temporal RVM en cortes de cámara para evitar fantasmas
                        rec = [None, None, None, None]
                        cortes_reset += 1
                prev_thumb = thumb
                out, rec = procesar_frame_gpu(arr, model, rec, kernels, vignette, device)
                p_enc.stdin.write(out.tobytes())
                count += 1
                if count % 60 == 0:
                    guardia.revisar()
                if count % 300 == 0:
                    print(f"[Mejora A-Roll GPU] {count} frames procesados...", flush=True)
        finally:
            p_dec.stdout.close()
            p_enc.stdin.close()
            p_dec.wait()
            rc_enc = p_enc.wait()
            del model
            liberar_vram()

        if rc_enc != 0:
            raise RuntimeError(f"Error al codificar vídeo mejorado en GPU (rc={rc_enc}).")
        print(f"[OK] Video cinematográfico GPU guardado: {args.salida} ({count} frames, {cortes_reset} resets en corte)")


if __name__ == "__main__":
    main()
