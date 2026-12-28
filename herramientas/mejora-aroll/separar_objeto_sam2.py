r"""
Separación / rotoscopia de objetos, productos o manos en video usando SAM 2.1 local (GPU RTX 5070).
Inspirado en Barty-Bart/motion-graphics (object-separation), calibrado para 8 GB VRAM (base_plus).

Cuándo usar ESTE script vs mejorar_aroll_gpu.py (RVM FP16):
  - Presentador hablando a cámara + bokeh óptico -> usar mejorar_aroll_gpu.py (RVM FP16, más rápido).
  - Un objeto concreto, producto, libro, celular, mano o poner texto 3D detrás de algo -> usar ESTE script (SAM 2.1).

Uso:
  1) Preview del frame inicial con puntos marcados (sin procesar todo el video):
     .\herramientas\qwen-tts\.venv\Scripts\python.exe .\herramientas\mejora-aroll\separar_objeto_sam2.py `
       --entrada clip.mp4 --puntos-pos "540,960" --preview-frame 0 --salida-dir .\proyectos\<p>\sam2_out

  2) Procesar todo el clip (exporta máscaras PNG + mascara_luma.mp4 en NVENC + preview):
     .\herramientas\qwen-tts\.venv\Scripts\python.exe .\herramientas\mejora-aroll\separar_objeto_sam2.py `
       --entrada clip.mp4 --puntos-pos "540,960;580,920" --puntos-neg "100,100" --salida-dir .\proyectos\<p>\sam2_out
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
MODELS_DIR = BASE_DIR / "modelos_sam2"
MODELS_DIR.mkdir(parents=True, exist_ok=True)
os.environ["HF_HOME"] = str(MODELS_DIR)

MODEL_CATALOG = {
    "tiny": (
        "sam2.1_hiera_tiny.pt",
        "configs/sam2.1/sam2.1_hiera_t.yaml",
        "https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_tiny.pt",
    ),
    "base_plus": (
        "sam2.1_hiera_base_plus.pt",
        "configs/sam2.1/sam2.1_hiera_b+.yaml",
        "https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_base_plus.pt",
    ),
    "large": (
        "sam2.1_hiera_large.pt",
        "configs/sam2.1/sam2.1_hiera_l.yaml",
        "https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_large.pt",
    ),
}


if str(BASE_DIR.parent) not in sys.path:
    sys.path.insert(0, str(BASE_DIR.parent))
from _entorno import find_ffmpeg
from _gpu_guard import GuardiaTermica, TurnoGPU, liberar_vram


def parse_points(spec: str | None) -> list[list[float]]:
    if not spec:
        return []
    pts = []
    for item in spec.split(";"):
        item = item.strip()
        if not item:
            continue
        x_s, y_s = item.split(",")
        pts.append([float(x_s.strip()), float(y_s.strip())])
    return pts


def ensure_checkpoint(size: str) -> tuple[Path, str]:
    fname, cfg, url = MODEL_CATALOG[size]
    ckpt = MODELS_DIR / fname
    if not ckpt.exists():
        print(f"[SAM 2.1] Descargando checkpoint {fname} en {MODELS_DIR}...")
        urllib.request.urlretrieve(url, ckpt)
    return ckpt, cfg


def main():
    parser = argparse.ArgumentParser(description="Separación de objetos/productos en video con SAM 2.1 en GPU local.")
    parser.add_argument("--entrada", required=True, help="Video de entrada (.mp4/.mov).")
    parser.add_argument("--salida-dir", required=True, help="Carpeta de salida para máscaras y videos.")
    parser.add_argument("--puntos-pos", required=True, help="Puntos positivos 'x,y;x2,y2' sobre el objeto.")
    parser.add_argument("--puntos-neg", default="", help="Puntos negativos opcionales 'x,y;x2,y2' en el fondo.")
    parser.add_argument("--frame-ancla", type=int, default=0, help="Índice del frame donde se colocan los puntos (default: 0).")
    parser.add_argument("--modelo", default="base_plus", choices=["tiny", "base_plus", "large"], help="Tamaño SAM 2.1 (default: base_plus para RTX 5070 8 GB).")
    parser.add_argument("--preview-frame", type=int, default=None, help="Solo genera preview PNG del índice de frame indicado y sale.")
    parser.add_argument("--fps", type=float, default=30.0, help="FPS para exportar mascara_luma.mp4 (default: 30).")
    parser.add_argument("--no-offload", action="store_true", help="Desactiva offload a CPU RAM (solo recomendado en clips muy cortos < 8 s).")
    args = parser.parse_args()

    try:
        import numpy as np
        import torch
        from PIL import Image
        from sam2.build_sam import build_sam2_video_predictor
    except ImportError as exc:
        print(
            "[SAM 2.1] Falta instalar el paquete 'sam2' en tu entorno CUDA.\n"
            "Ejecuta una sola vez:\n"
            "  .\\herramientas\\qwen-tts\\.venv\\Scripts\\pip.exe install git+https://github.com/facebookresearch/sam2.git\n"
            f"Detalle: {exc}",
            file=sys.stderr,
        )
        sys.exit(2)

    video_path = Path(args.entrada).resolve()
    out_dir = Path(args.salida_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    masks_dir = out_dir / "mascaras"
    masks_dir.mkdir(parents=True, exist_ok=True)

    pos_pts = parse_points(args.puntos_pos)
    neg_pts = parse_points(args.puntos_neg)
    points = np.array(pos_pts + neg_pts, dtype=np.float32)
    labels = np.array([1] * len(pos_pts) + [0] * len(neg_pts), dtype=np.int32)

    ckpt, cfg = ensure_checkpoint(args.modelo)
    ffmpeg = find_ffmpeg()

    with tempfile.TemporaryDirectory(prefix="sam2_frames_") as tmp:
        frames_dir = Path(tmp)
        print("[SAM 2.1] Extrayendo frames JPEG temporales...")
        subprocess.run(
            [ffmpeg, "-y", "-i", str(video_path), "-q:v", "2", str(frames_dir / "%05d.jpg")],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        device = "cuda" if torch.cuda.is_available() else "cpu"
        offload = not args.no_offload
        guardia = GuardiaTermica(etiqueta="sam2")

        with TurnoGPU("sam2"):
            predictor = build_sam2_video_predictor(cfg, str(ckpt), device=device)

            amp_ctx = (
                torch.autocast("cuda", dtype=torch.bfloat16)
                if device == "cuda"
                else torch.inference_mode()
            )
            with torch.inference_mode(), amp_ctx:
                try:
                    state = predictor.init_state(
                        video_path=str(frames_dir),
                        offload_video_to_cpu=offload,
                        offload_state_to_cpu=offload,
                    )
                except TypeError:
                    state = predictor.init_state(video_path=str(frames_dir))
                _, _, out_mask_logits = predictor.add_new_points_or_box(
                    inference_state=state,
                    frame_idx=args.frame_ancla,
                    obj_id=1,
                    points=points,
                    labels=labels,
                )

                if args.preview_frame is not None:
                    objetivo_idx = max(0, int(args.preview_frame))
                    if objetivo_idx == int(args.frame_ancla):
                        mask = (out_mask_logits[0] > 0.0).cpu().numpy().squeeze()
                    else:
                        mask = None
                        reverse = objetivo_idx < int(args.frame_ancla)
                        for f_idx, _, mask_logits in predictor.propagate_in_video(
                            state,
                            start_frame_idx=int(args.frame_ancla),
                            max_frame_num_to_track=abs(objetivo_idx - int(args.frame_ancla)) + 1,
                            reverse=reverse,
                        ):
                            if f_idx == objetivo_idx:
                                mask = (mask_logits[0] > 0.0).cpu().numpy().squeeze()
                                break
                        if mask is None:
                            mask = (out_mask_logits[0] > 0.0).cpu().numpy().squeeze()
                            objetivo_idx = int(args.frame_ancla)
                    frame_file = frames_dir / f"{objetivo_idx + 1:05d}.jpg"
                    if not frame_file.is_file():
                        frame_file = frames_dir / f"{args.frame_ancla + 1:05d}.jpg"
                    frame_img = np.array(Image.open(frame_file).convert("RGB"))
                    overlay = frame_img.copy()
                    overlay[mask] = (overlay[mask] * 0.55 + np.array([255, 200, 70]) * 0.45).astype(np.uint8)
                    prev_path = out_dir / f"preview_frame_{objetivo_idx:05d}.png"
                    Image.fromarray(overlay).save(prev_path)
                    print(f"[SAM 2.1] Preview guardado para validación visual (frame {objetivo_idx}): {prev_path}")
                    del predictor, state
                    liberar_vram()
                    return

                print(f"[SAM 2.1] Propagando máscara por todo el video en GPU (offload_cpu={offload})...")
                for frame_idx, _, mask_logits in predictor.propagate_in_video(state):
                    mask = ((mask_logits[0] > 0.0).cpu().numpy().squeeze().astype(np.uint8)) * 255
                    Image.fromarray(mask, mode="L").save(masks_dir / f"{frame_idx:05d}.png")
                    if frame_idx % 45 == 0:
                        guardia.revisar()
            del predictor, state
            liberar_vram()

    luma_mp4 = out_dir / f"{video_path.stem}_mascara_luma.mp4"
    print("[SAM 2.1] Codificando máscara luma en h264_nvenc (seek-exacto)...")
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-framerate",
            str(args.fps),
            "-i",
            str(masks_dir / "%05d.png"),
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p4",
            "-cq",
            "16",
            "-g",
            "15",
            "-bf",
            "0",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(luma_mp4),
        ],
        check=True,
    )
    print(f"[SAM 2.1] Listo:\n  - Máscaras PNG: {masks_dir}\n  - Luma matte MP4 (HyperFrames/Blender): {luma_mp4}")


if __name__ == "__main__":
    main()
