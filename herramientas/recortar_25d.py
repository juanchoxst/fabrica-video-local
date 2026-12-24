"""Separa una fotografía real en dos capas 2.5D listas para paralaje en HyperFrames.

Genera:
  - <prefijo>_sujeto.png (primer plano recortado con canal alfa suave)
  - <prefijo>_fondo.jpg  (fondo limpio con inpainting en la zona del sujeto)

Motores soportados:
  - grabcut (OpenCV en herramientas/vision_env, funciona en CPU para objetos, edificios o personas)
  - rvm     (RobustVideoMatting TorchScript FP16 en GPU/CPU, ideal para retratos y personas)

Uso:
  herramientas/vision_env/Scripts/python.exe herramientas/recortar_25d.py `
    --entrada foto.jpg --salida-dir proyectos/<p>/hf_video/assets/fotos --prefijo escena01
  herramientas/vision_env/Scripts/python.exe herramientas/recortar_25d.py `
    --entrada foto.jpg --salida-dir proyectos/<p>/hf_video/assets/fotos --caja 0.18,0.12,0.64,0.84
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RVM_MODEL = ROOT / "herramientas" / "mejora-aroll" / "rvm_mobilenetv3_fp16.torchscript"
QWEN_PY = ROOT / "herramientas" / "qwen-tts" / ".venv" / "Scripts" / "python.exe"


def _mascara_rvm(img_bgr, ruta_entrada: Path | None = None):
    import cv2 as cv
    import numpy as np

    if not RVM_MODEL.is_file():
        raise FileNotFoundError(f"No existe modelo RVM en {RVM_MODEL}")
    try:
        import torch
    except ImportError:
        # Delega la inferencia GPU al venv de qwen-tts (que ya tiene PyTorch CUDA 12.8)
        if ruta_entrada is None or not QWEN_PY.is_file():
            raise
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory(prefix="rvm25d_") as td:
            alpha_out = Path(td) / "alpha.png"
            helper = (
                "import sys, torch, numpy as np; from PIL import Image; "
                "img = Image.open(sys.argv[1]).convert('RGB'); "
                "arr = np.asarray(img, dtype=np.float32) / 255.0; "
                "dev = 'cuda' if torch.cuda.is_available() else 'cpu'; "
                "m = torch.jit.load(sys.argv[2], map_location=dev).eval(); "
                "t = torch.from_numpy(arr).permute(2,0,1).unsqueeze(0).to(dev); "
                "t = t.half() if dev == 'cuda' else t; "
                "h, w = arr.shape[:2]; ratio = min(1.0, 1024.0 / max(h, w)); "
                "with torch.inference_mode(): _, pha, *_ = m(t, None, None, None, None, downsample_ratio=ratio); "
                "a = np.clip(pha[0,0].float().cpu().numpy() * 255.0, 0, 255).astype(np.uint8); "
                "Image.fromarray(a, mode='L').save(sys.argv[3])"
            )
            subprocess.run(
                [str(QWEN_PY), "-c", helper, str(ruta_entrada), str(RVM_MODEL), str(alpha_out)],
                check=True,
                capture_output=True,
                text=True,
            )
            alpha = cv.imread(str(alpha_out), cv.IMREAD_GRAYSCALE)
            if alpha is None:
                raise RuntimeError("No se pudo leer la máscara generada por RVM GPU.")
            return alpha

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = torch.jit.load(str(RVM_MODEL), map_location=device).eval()
    rgb = cv.cvtColor(img_bgr, cv.COLOR_BGR2RGB).astype(np.float32) / 255.0
    tensor = torch.from_numpy(rgb).permute(2, 0, 1).unsqueeze(0).to(device)
    if device == "cuda":
        tensor = tensor.half()
    h, w = img_bgr.shape[:2]
    ratio = min(1.0, 1024.0 / max(h, w))
    with torch.inference_mode():
        _, pha, *_ = model(tensor, None, None, None, None, downsample_ratio=ratio)
    alpha = pha[0, 0].float().cpu().numpy()
    return np.clip(alpha * 255.0, 0, 255).astype(np.uint8)


def _mascara_grabcut(img_bgr, caja_rel: tuple[float, float, float, float], iteraciones: int = 6):
    import cv2 as cv
    import numpy as np

    h, w = img_bgr.shape[:2]
    rx, ry, rw, rh = caja_rel
    x = max(1, min(w - 3, int(round(rx * w))))
    y = max(1, min(h - 3, int(round(ry * h))))
    bw = max(2, min(w - x - 1, int(round(rw * w))))
    bh = max(2, min(h - y - 1, int(round(rh * h))))

    mask = np.zeros((h, w), np.uint8)
    bg_model = np.zeros((1, 65), np.float64)
    fg_model = np.zeros((1, 65), np.float64)
    cv.grabCut(img_bgr, mask, (x, y, bw, bh), bg_model, fg_model, iteraciones, cv.GC_INIT_WITH_RECT)

    binaria = np.where((mask == cv.GC_FGD) | (mask == cv.GC_PR_FGD), 255, 0).astype(np.uint8)
    kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (5, 5))
    binaria = cv.morphologyEx(binaria, cv.MORPH_CLOSE, kernel)
    binaria = cv.morphologyEx(binaria, cv.MORPH_OPEN, kernel)
    suave = cv.GaussianBlur(binaria, (7, 7), 0)
    return suave


def separar_capas_25d(
    entrada: Path,
    salida_dir: Path,
    prefijo: str | None = None,
    motor: str = "auto",
    caja: tuple[float, float, float, float] = (0.14, 0.08, 0.72, 0.88),
) -> tuple[Path, Path]:
    import cv2 as cv
    import numpy as np

    img_bgr = cv.imread(str(entrada), cv.IMREAD_COLOR)
    if img_bgr is None:
        raise ValueError(f"No se pudo leer la imagen: {entrada}")

    elegido = motor
    if elegido == "auto":
        if RVM_MODEL.is_file() and QWEN_PY.is_file():
            elegido = "rvm"
        else:
            try:
                import torch  # noqa: F401
                elegido = "rvm" if RVM_MODEL.is_file() else "grabcut"
            except ImportError:
                elegido = "grabcut"

    if elegido == "rvm":
        try:
            alpha = _mascara_rvm(img_bgr, ruta_entrada=entrada)
            cobertura_rvm = float(np.mean(alpha > 128))
            if cobertura_rvm < 0.04 or cobertura_rvm > 0.94:
                # Si la ilustración no es fotografía humana estándar, cae suavemente a GrabCut
                if motor == "auto":
                    alpha = _mascara_grabcut(img_bgr, caja)
        except Exception:
            if motor == "auto":
                alpha = _mascara_grabcut(img_bgr, caja)
            else:
                raise
    elif elegido == "grabcut":
        alpha = _mascara_grabcut(img_bgr, caja)
    else:
        raise ValueError(f"Motor no soportado: {elegido}")

    # Suavizado ligero de borde para eliminar halos duros al mover cámara 2.5D
    alpha = cv.GaussianBlur(alpha, (5, 5), 0)

    cobertura = float(np.mean(alpha > 128))
    if cobertura < 0.02 or cobertura > 0.96:
        raise ValueError(
            f"Recorte poco fiable (cobertura {cobertura * 100:.1f}%). "
            "Ajusta --caja x,y,w,h (valores 0..1) o prueba otro motor."
        )

    salida_dir.mkdir(parents=True, exist_ok=True)
    stem = prefijo or entrada.stem
    out_sujeto = salida_dir / f"{stem}_sujeto.png"
    out_fondo = salida_dir / f"{stem}_fondo.jpg"

    # Sujeto con canal alfa limpio
    bgra = cv.cvtColor(img_bgr, cv.COLOR_BGR2BGRA)
    bgra[:, :, 3] = alpha
    cv.imwrite(str(out_sujeto), bgra)

    # Fondo reconstruido con inpainting donde estaba el sujeto para evitar halos al mover cámara
    hueco = (alpha > 48).astype(np.uint8) * 255
    dil = cv.getStructuringElement(cv.MORPH_ELLIPSE, (17, 17))
    hueco = cv.dilate(hueco, dil, iterations=1)
    fondo = cv.inpaint(img_bgr, hueco, inpaintRadius=7, flags=cv.INPAINT_TELEA)
    cv.imwrite(str(out_fondo), fondo, [int(cv.IMWRITE_JPEG_QUALITY), 93])
    return out_sujeto, out_fondo


def _parse_caja(raw: str) -> tuple[float, float, float, float]:
    partes = [float(x.strip()) for x in raw.split(",")]
    if len(partes) != 4 or any(not 0 <= v <= 1 for v in partes) or partes[2] <= 0 or partes[3] <= 0:
        raise ValueError("Usa --caja x,y,w,h con valores relativos entre 0 y 1")
    return partes[0], partes[1], partes[2], partes[3]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Separa una fotografía real en capas 2.5D (sujeto PNG + fondo inpainted)."
    )
    parser.add_argument("--entrada", required=True, type=Path)
    parser.add_argument("--salida-dir", required=True, type=Path)
    parser.add_argument("--prefijo", default=None)
    parser.add_argument("--motor", choices=("auto", "grabcut", "rvm"), default="auto")
    parser.add_argument(
        "--caja",
        default="0.14,0.08,0.72,0.88",
        help="Caja relativa x,y,w,h (0..1) del sujeto para GrabCut.",
    )
    args = parser.parse_args()
    sujeto, fondo = separar_capas_25d(
        args.entrada.resolve(),
        args.salida_dir.resolve(),
        prefijo=args.prefijo,
        motor=args.motor,
        caja=_parse_caja(args.caja),
    )
    print(f"[2.5D OK] Sujeto: {sujeto.name} | Fondo limpio: {fondo.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
