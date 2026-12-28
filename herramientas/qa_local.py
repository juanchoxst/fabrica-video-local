"""
Control de Calidad Local y Filtro de Logs (0 tokens de IA) — Fábrica de vídeo.

Valida determinísticamente proyectos HyperFrames, MP4 renderizados y logs de Blender
antes de consumir contexto o capturas con un modelo de lenguaje.

Uso:
  python herramientas/qa_local.py --hf proyectos/<p>/hf_video
  python herramientas/qa_local.py --mp4 "<carpeta de exportaciones>/<p>/<p>_short.mp4" --formato short
  python herramientas/qa_local.py --macro-qa proyectos/<p>/snapshots/hero.png
  python herramientas/qa_local.py --filtrar-log ruta/al/log_blender.txt
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

if __package__:
    from ._entorno import buscar_python_vision, find_ffmpeg, find_ffprobe
    from .registro import anotar, ejecutar
else:
    from _entorno import buscar_python_vision, find_ffmpeg, find_ffprobe
    from registro import anotar, ejecutar


WORKSPACE_DIR = Path(__file__).resolve().parent.parent
HYPERFRAMES_CMD = (
    WORKSPACE_DIR
    / "herramientas"
    / "hyperframes"
    / "node_modules"
    / ".bin"
    / "hyperframes.cmd"
)


if not HYPERFRAMES_CMD.exists():
    import os

    HYPERFRAMES_CMD = (
        Path(os.environ["LOCALAPPDATA"])
        / "FabricaVideo/runtime-v1/hyperframes/node_modules/.bin/hyperframes.cmd"
    )


def verificar_hf(hf_dir: Path) -> tuple[bool, list[str]]:
    errores: list[str] = []
    avisos: list[str] = []
    index_p = hf_dir / "index.html"
    if not index_p.exists():
        return False, [f"Falta {index_p}"]

    # 1. Recursos faltantes y reglas prohibidas en HTML
    archivos_html = (
        [index_p] + sorted((hf_dir / "compositions").glob("*.html"))
        if (hf_dir / "compositions").exists()
        else [index_p]
    )
    for fhtml in archivos_html:
        txt = fhtml.read_text(encoding="utf-8", errors="ignore")
        if "drop-shadow(" in txt:
            errores.append(
                f"{fhtml.name}: usa filter: drop-shadow(...) (prohibido en HyperFrames GPU)"
            )
        if "THREE.WebGLRenderer" in txt and ("RoomEnvironment" not in txt or "EffectComposer" not in txt):
            avisos.append(
                f"{fhtml.name}: Three.js sin RoomEnvironment/EffectComposer (revisar ESTANDAR_GRAFICO_PRO.md)"
            )
        if 'data-estilo="clasico_caja"' in txt:
            avisos.append(
                f"{fhtml.name}: subtítulos con caja CapCut clásica (se recomienda --estilo cine_editorial)"
            )
        for attr in ("src", "data-composition-src"):
            for m in re.finditer(rf'{attr}\s*=\s*"([^"]+)"', txt):
                rel = m.group(1)
                if rel.startswith(("http://", "https://", "data:")):
                    continue
                target = (hf_dir / rel).resolve()
                if not target.exists():
                    # También revisar relativo al propio archivo HTML (../assets/...)
                    alt = (fhtml.parent / rel).resolve()
                    if not alt.exists():
                        errores.append(f"{fhtml.name}: recurso ausente -> {rel}")

    idx_txt = index_p.read_text(encoding="utf-8-sig")
    for tag in re.findall(r"<div\b[^>]*data-composition-src=[^>]*>", idx_txt):
        m_id = re.search(r'data-composition-id="([^"]+)"', tag)
        m_src = re.search(r'data-composition-src="([^"]+)"', tag)
        if not (m_id and m_src):
            continue
        target, cid = m_id.group(1), m_src.group(1)
        file = hf_dir / cid
        if file.is_file() and f'data-composition-id="{target}"' not in file.read_text(
            encoding="utf-8-sig"
        ):
            errores.append(f"ID de composición incorrecto en {cid}: {target}")
    # 2. HyperFrames Lint filtrado (sin ruido de telemetría)
    warn_c = None
    if not HYPERFRAMES_CMD.exists():
        errores.append("Instala la base con instalar.py")
    if HYPERFRAMES_CMD.exists():
        proc = subprocess.run(
            [str(HYPERFRAMES_CMD), "lint", str(hf_dir), "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        out = proc.stdout or ""
        idx = out.find("{")
        if idx != -1:
            try:
                data = json.loads(out[idx:])
                err_c = int(data.get("errorCount", 0))
                warn_c = int(data.get("warningCount", 0))
                avisos.append(f"HyperFrames lint: {err_c} error(es), {warn_c} aviso(s)")
                if err_c:
                    errores.append(f"Lint detectó {err_c} errores")
                for finding in data.get("findings", []):
                    if finding.get("severity") == "error":
                        errores.append(
                            f"LINT [{finding.get('code')}]: {finding.get('message')}"
                        )
            except Exception as e:
                errores.append(f"No se pudo parsear JSON de lint: {e}")
        elif proc.returncode != 0:
            errores.append(f"hyperframes lint falló con código {proc.returncode}")

    anotar(errores_hf=len(errores), avisos_lint=warn_c)
    print(f"=== QA HYPERFRAMES ({hf_dir.name}) ===")
    for a in avisos:
        print(f"  [INFO] {a}")
    for e in errores:
        print(f"  [FAIL] {e}")
    ok = len(errores) == 0
    print(f"  ESTADO HF: {'OK' if ok else 'FALLOS DETECTADOS'}")
    return ok, errores


def verificar_mp4(mp4_path: Path, formato: str) -> tuple[bool, list[str]]:
    errores: list[str] = []
    if not mp4_path.exists():
        return False, [f"No existe {mp4_path}"]

    size_mib = mp4_path.stat().st_size / (1024 * 1024)
    ffprobe_bin = find_ffprobe()
    ffmpeg_bin = find_ffmpeg()
    probe = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt,sample_rate",
            "-of",
            "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode != 0:
        return False, [f"ffprobe falló: {probe.stderr.strip()}"]

    info = json.loads(probe.stdout)
    dur = float(info.get("format", {}).get("duration", 0.0))
    v_stream = next(
        (s for s in info.get("streams", []) if s.get("codec_type") == "video"), None
    )
    a_stream = next(
        (s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None
    )

    if not v_stream:
        errores.append("No se encontró pista de video")
    else:
        w, h = int(v_stream.get("width", 0)), int(v_stream.get("height", 0))
        fps = v_stream.get("r_frame_rate", "")
        pix = v_stream.get("pix_fmt", "")
        if formato == "short" and (w, h) != (1080, 1920):
            errores.append(f"Resolución Short inválida: {w}x{h} (esperado 1080x1920)")
        if formato == "youtube" and (w, h) != (3840, 2160):
            errores.append(
                f"Resolución YouTube 4K inválida: {w}x{h} (esperado 3840x2160)"
            )
        if fps not in ("30/1", "30"):
            errores.append(f"FPS no nativo 30: {fps}")
        if pix != "yuv420p":
            errores.append(f"Formato de píxel inesperado: {pix} (esperado yuv420p)")

    if not a_stream:
        errores.append("No se encontró pista de audio")
    elif str(a_stream.get("sample_rate")) != "48000":
        errores.append(
            f"Sample rate audio inesperado: {a_stream.get('sample_rate')} Hz (esperado 48000)"
        )

    # Análisis rápido en 1 pasada: negros > 1.25s + congelados > 4.0s + luminancia media/P10 + loudness ebur128
    chk = subprocess.run(
        [
            ffmpeg_bin,
            "-hide_banner",
            "-i",
            str(mp4_path),
            "-vf",
            "blackdetect=d=1.25:pix_th=0.05,freezedetect=n=0.002:d=4.0,signalstats,metadata=mode=print:key=lavfi.signalstats.YAVG:file=-",
            "-af",
            "ebur128=framelog=quiet",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    stderr = chk.stderr or ""
    stdout = chk.stdout or ""
    blacks = re.findall(
        r"black_start:([\d.]+)\s+black_end:([\d.]+)\s+black_duration:([\d.]+)", stderr
    )
    freezes = re.findall(r"freeze_duration:\s*([\d.]+)", stderr)
    lufs_m = re.findall(r"I:\s*(-?[\d.]+)\s*LUFS", stderr)
    lufs = float(lufs_m[-1]) if lufs_m else None
    yavg_vals = [float(v) for v in re.findall(r"lavfi\.signalstats\.YAVG=([\d.]+)", stdout)]
    yavg_mean = round(sum(yavg_vals) / len(yavg_vals), 1) if yavg_vals else None
    yavg_p10 = None
    if yavg_vals:
        ordenados = sorted(yavg_vals)
        yavg_p10 = round(ordenados[max(0, int(len(ordenados) * 0.10) - 1)], 1)

    if lufs is None:
        errores.append("LUFS sin medición")
    elif not (-15 <= lufs <= -13):
        errores.append(
            f"Loudness fuera de rango YouTube/Shorts: {lufs:.1f} LUFS (objetivo -14.0 ± 1.0)"
        )
    if yavg_mean is not None and yavg_mean < 45.0:
        errores.append(
            f"Vídeo demasiado oscuro para móvil: YAVG={yavg_mean}/255 (mínimo absoluto 45; recomendado >= 65 noche / >= 95 general)"
        )

    anotar(
        duracion_s=round(dur, 3),
        peso_mib=round(size_mib, 3),
        lufs=lufs,
        yavg=yavg_mean,
        yavg_p10=yavg_p10,
        negros=len(blacks),
        congelados=len(freezes),
        errores_mp4=len(errores),
        ancho=(v_stream or {}).get("width"),
        alto=(v_stream or {}).get("height"),
        fps=(v_stream or {}).get("r_frame_rate"),
        hz=(a_stream or {}).get("sample_rate"),
    )
    print(f"=== QA MP4 ({mp4_path.name}) ===")
    if v_stream:
        print(
            f"  [INFO] {v_stream.get('width')}x{v_stream.get('height')} | {v_stream.get('r_frame_rate')} fps | "
            f"{v_stream.get('pix_fmt')} | {dur:.2f} s | {size_mib:.2f} MiB | "
            f"YAVG: {yavg_mean if yavg_mean is not None else 'N/D'} (P10: {yavg_p10 if yavg_p10 is not None else 'N/D'})/255 | "
            f"Loudness: {lufs if lufs is not None else 'N/D'} LUFS"
        )
    if formato == "short" and size_mib > 150.0:
        print(f"  [AVISO] Peso alto para Short: {size_mib:.2f} MiB (recomendado <= 150 MiB; no bloquea la entrega)")
    if yavg_mean is not None and 45.0 <= yavg_mean < 65.0:
        print(f"  [AVISO] Luminancia baja para móvil: YAVG={yavg_mean}/255 (recomendado >= 65 en nocturnas, >= 95 general)")
    if yavg_p10 is not None and yavg_p10 < 40.0 and (yavg_mean is None or yavg_mean >= 45.0):
        print(f"  [AVISO] Tramo oscuro detectado (P10={yavg_p10}/255 < 40): revisar escenas más sombrías en móvil")
    if blacks:
        print(f"  [AVISO] Segmentos negros >1.25s detectados: {blacks}")
    if freezes:
        print(f"  [AVISO] Segmentos estáticos >4.0s detectados (s): {freezes}")
    for e in errores:
        print(f"  [FAIL] {e}")
    ok = len(errores) == 0
    print(f"  ESTADO MP4: {'OK' if ok else 'FALLOS DETECTADOS'}")
    return ok, errores


def filtrar_log(log_path: Path) -> None:
    if not log_path.exists():
        raise SystemExit(f"No existe log: {log_path}")
    lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    frames = sum(1 for l in lines if "Video append frame" in l)
    hitos = [
        l.strip()
        for l in lines
        if any(k in l for k in ("[MP4", "[HERO", "Saved:", "Blender quit"))
    ]
    err_lines = [
        l.strip()
        for l in lines
        if re.search(
            r"\b(Error|Traceback|Exception|AttributeError|KeyError|TypeError|FAILED)\b",
            l,
        )
        and "DeprecationWarning" not in l
    ]
    print(
        f"=== RESUMEN LOG FILTRADO ({log_path.name} | {len(lines)} líneas -> compacto) ==="
    )
    print(f"  Frames de video escritos: {frames}")
    if hitos:
        print("  Hitos:")
        for h in hitos[-12:]:
            print(f"    - {h}")
    if err_lines:
        print(f"  Errores detectados ({len(err_lines)}):")
        for e in err_lines[:12]:
            print(f"    ! {e}")
    else:
        print("  Errores críticos: 0")


def verificar_macro_1a1(imagen_path: Path) -> tuple[bool, list[str]]:
    """Genera hoja diagnóstica 1:1 (STOP GATE #3) delegando en herramientas/acabado_cine.py."""
    errores: list[str] = []
    if not imagen_path.is_file():
        return False, [f"No existe la imagen hero: {imagen_path}"]
    script = WORKSPACE_DIR / "herramientas" / "acabado_cine.py"
    if not script.is_file():
        return False, [f"Falta {script}"]
    proc = subprocess.run(
        [sys.executable, str(script), "--macro-qa", str(imagen_path), "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    if proc.returncode != 0:
        return False, [f"Error en macro-qa 1:1: {(proc.stderr or proc.stdout).strip()}"]
    info = json.loads(proc.stdout)
    yavg = float(info.get("yavg_255", 0.0))
    print(f"=== QA MACRO 1:1 ({imagen_path.name}) ===")
    print(
        f"  [INFO] {info.get('ancho')}x{info.get('alto')} | YAVG={yavg:.1f}/255 | "
        f"quemado={info.get('pct_quemado')}% | aplastado={info.get('pct_aplastado')}%"
    )
    print(f"  [INFO] Hoja 2x2: {info.get('hoja_macro')}")
    if yavg < 65.0:
        errores.append(f"Imagen demasiado oscura para móvil (YAVG={yavg:.1f}/255 < 65)")
    for e in errores:
        print(f"  [FAIL] {e}")
    anotar(macro_yavg=yavg, macro_hoja=info.get("hoja_macro"), errores_macro=len(errores))
    return len(errores) == 0, errores


def generar_guia_zonas_seguras(imagen_path: Path, salida_path: Path | None = None) -> tuple[bool, Path]:
    """Superpone zonas de UI reales (Shorts/Reels/TikTok) sobre un fotograma 9:16 para STOP GATE #2."""
    if not imagen_path.is_file():
        raise FileNotFoundError(f"No existe la imagen: {imagen_path}")
    out = salida_path or imagen_path.with_name(imagen_path.stem + "_zonas_seguras.jpg")
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        vpy = buscar_python_vision(WORKSPACE_DIR)
        if vpy and Path(sys.executable).resolve() != vpy.resolve():
            subprocess.run(
                [str(vpy), str(Path(__file__).resolve()), "--zonas-seguras", str(imagen_path)],
                check=True,
            )
            return out.is_file(), out
        raise

    img = Image.open(imagen_path).convert("RGBA")
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    if h > w:
        # 9:16: cabecera superior, botones derechos (like/comentar/compartir) y pie de caption
        top_ui = int(round(h * (180 / 1920)))
        right_ui = int(round(w * (920 / 1080)))
        bot_ui = int(round(h * (1520 / 1920)))
        sub_y = int(round(h * (1288 / 1920)))
        draw.rectangle([0, 0, w, top_ui], fill=(220, 45, 45, 68))
        draw.rectangle([right_ui, int(h * 0.42), w, bot_ui], fill=(220, 45, 45, 72))
        draw.rectangle([0, bot_ui, w, h], fill=(220, 45, 45, 84))
        draw.rectangle([int(w * 0.06), top_ui, right_ui, bot_ui], outline=(70, 240, 140, 210), width=3)
        draw.line([(0, sub_y), (w, sub_y)], fill=(250, 210, 60, 220), width=3)
    else:
        # 16:9: margen seguro 5 % + barra inferior YouTube
        mx, my = int(w * 0.05), int(h * 0.05)
        draw.rectangle([0, int(h * 0.88), w, h], fill=(220, 45, 45, 72))
        draw.rectangle([mx, my, w - mx, int(h * 0.88)], outline=(70, 240, 140, 210), width=3)

    comp = Image.alpha_composite(img, overlay).convert("RGB")
    comp.save(out, quality=92)
    print(f"=== QA ZONAS SEGURAS UI ({imagen_path.name}) ===")
    print(f"  [INFO] Guía guardada en: {out}")
    return True, out


def main():
    parser = argparse.ArgumentParser(
        description="Control de calidad local y filtro de logs (0 tokens)."
    )
    parser.add_argument("--hf", default=None, help="Carpeta HyperFrames a validar.")
    parser.add_argument("--mp4", default=None, help="Archivo MP4 a validar.")
    parser.add_argument(
        "--formato",
        choices=("short", "youtube"),
        default="short",
        help="Perfil de resolución/peso.",
    )
    parser.add_argument(
        "--macro-qa",
        default=None,
        help="Genera hoja diagnóstica 2x2 con 3 recortes 1:1 de un fotograma hero.",
    )
    parser.add_argument(
        "--zonas-seguras",
        default=None,
        help="Superpone malla de zonas seguras UI (Shorts/Reels/TikTok) sobre una captura PNG/JPG.",
    )
    parser.add_argument(
        "--filtrar-log", default=None, help="Filtra un log largo de Blender/FFmpeg."
    )
    args = parser.parse_args()

    ok_all = True
    if args.hf:
        ok, _ = verificar_hf(Path(args.hf).resolve())
        ok_all = ok_all and ok
    if args.mp4:
        ok, _ = verificar_mp4(Path(args.mp4).resolve(), args.formato)
        ok_all = ok_all and ok
    if args.macro_qa:
        ok, _ = verificar_macro_1a1(Path(args.macro_qa).resolve())
        ok_all = ok_all and ok
    if args.zonas_seguras:
        ok, _ = generar_guia_zonas_seguras(Path(args.zonas_seguras).resolve())
        ok_all = ok_all and ok
    if args.filtrar_log:
        filtrar_log(Path(args.filtrar_log).resolve())
    if not any([args.hf, args.mp4, args.macro_qa, args.zonas_seguras, args.filtrar_log]):
        parser.print_help()
        sys.exit(1)
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    import sys

    sys.exit(ejecutar("control_tecnico", main))
