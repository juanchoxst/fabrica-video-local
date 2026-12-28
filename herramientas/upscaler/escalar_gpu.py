"""
Upscaler Open Source en GPU Vulkan (Real-ESRGAN) + FFmpeg NVENC para el estudio local.
- Escala imágenes (fotos históricas, capturas, texturas) 2x o 4x con realesrgan-ncnn-vulkan en la RTX 5070.
- Escala clips de video cortos cuadro por cuadro en Vulkan GPU y re-codifica con h264_nvenc conservando audio.

Uso:
  python herramientas/upscaler/escalar_gpu.py --entrada foto.jpg --salida foto_4k.png --escala 4
  python herramientas/upscaler/escalar_gpu.py --entrada clip.mp4 --salida clip_up.mp4 --escala 2 --modelo realesr-animevideov3
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BIN = HERE / "realesrgan-ncnn-vulkan.exe"
MODELS = HERE / "models"
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
from _entorno import find_ffmpeg, find_ffprobe
from _gpu_guard import GuardiaTermica, TurnoGPU


def upscale_image(src: Path, dst: Path, scale: int, model: str):
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN), "-i", str(src), "-o", str(dst),
        "-s", str(scale), "-n", model, "-m", str(MODELS), "-g", "0",
    ]
    with TurnoGPU("upscaler_img"):
        subprocess.run(cmd, check=True)
    print(f"[Upscaler GPU] Imagen guardada: {dst}")


def upscale_video(src: Path, dst: Path, scale: int, model: str):
    dst.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = find_ffmpeg()
    ffprobe = find_ffprobe()
    fps = subprocess.check_output(
        [ffprobe, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=r_frame_rate", "-of", "default=noprint_wrappers=1:nokey=1", str(src)],
        text=True,
    ).strip()

    guardia = GuardiaTermica(etiqueta="upscaler_vid")
    with TurnoGPU("upscaler_vid"), tempfile.TemporaryDirectory(prefix="esrgan_vid_", dir=str(dst.parent)) as tmp:
        in_dir = Path(tmp) / "in"
        out_dir = Path(tmp) / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        print("[Upscaler GPU] 1/3 Extrayendo fotogramas...", flush=True)
        subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-qscale:v", "2", str(in_dir / "f_%06d.jpg")],
            check=True,
        )

        guardia.revisar(forzar=True)
        print(f"[Upscaler GPU] 2/3 Escalando {scale}x en GPU Vulkan ({model})...", flush=True)
        subprocess.run(
            [str(BIN), "-i", str(in_dir), "-o", str(out_dir),
             "-s", str(scale), "-n", model, "-m", str(MODELS), "-f", "jpg", "-g", "0"],
            check=True,
        )

        guardia.revisar(forzar=True)
        print("[Upscaler GPU] 3/3 Re-codificando con h264_nvenc (seek-exacto)...", flush=True)
        subprocess.run(
            [
                ffmpeg, "-y", "-loglevel", "error",
                "-framerate", fps, "-i", str(out_dir / "f_%06d.jpg"),
                "-i", str(src), "-map", "0:v:0", "-map", "1:a:0?",
                "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "18", "-g", "15", "-bf", "0", "-pix_fmt", "yuv420p",
                "-c:a", "copy", "-movflags", "+faststart", str(dst),
            ],
            check=True,
        )
    print(f"[Upscaler GPU] Video guardado: {dst}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--entrada", required=True)
    p.add_argument("--salida", required=True)
    p.add_argument("--escala", type=int, default=4, choices=[2, 3, 4])
    p.add_argument("--modelo", default="realesrgan-x4plus", help="realesrgan-x4plus (fotos) o realesr-animevideov3 (video 2x/4x rápido)")
    args = p.parse_args()

    src = Path(args.entrada).resolve()
    dst = Path(args.salida).resolve()
    if src.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"}:
        upscale_video(src, dst, args.escala, args.modelo)
    else:
        upscale_image(src, dst, args.escala, args.modelo)


if __name__ == "__main__":
    main()
