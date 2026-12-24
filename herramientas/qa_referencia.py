"""QA de Referencia, Decupagem, Comparador Lado a Lado y Hoja Ciega (0 tokens IA).

Ejecutar con `herramientas/vision_env/Scripts/python.exe herramientas/qa_referencia.py ...`
Compatible con 9:16 y 16:9 en Windows. Adaptado e integrado desde las métricas visuales
de estilo-zelva para todos los estilos del estudio (Documental, 2.5D/3D, Cámara, Técnico y Cel 3D).

Subcomandos:
  medir      Mide valor, saturación, paleta, contorno, ritmo y compara contra una referencia.
  comparar   Genera comparativas PNG lado a lado (referencia | nuestro) por segundos o frames.
  hoja-ciega Genera hojas de contacto neutras numeradas para el revisor `lector-ciego`.
  decupar    Exporta CSV cuadro a cuadro de flujo óptico, escala, rotación, luz y color.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import sys
import tempfile
from typing import Any

import cv2 as cv
import numpy as np


def _leer_frames_muestra(objetivo: Path, n: int = 24) -> list[np.ndarray]:
    """Lee hasta n fotogramas BGR distribuidos uniformemente de un MP4 o carpeta de imágenes."""
    if objetivo.is_dir():
        imgs = sorted(
            [
                f
                for f in objetivo.iterdir()
                if f.is_file() and f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
            ]
        )
        if not imgs:
            raise ValueError(f"No se encontraron imágenes en {objetivo}")
        paso = max(1, len(imgs) // max(1, n))
        res = []
        for f in imgs[::paso][:n]:
            im = cv.imread(str(f))
            if im is not None:
                res.append(im)
        if not res:
            raise ValueError(f"No se pudieron decodificar imágenes en {objetivo}")
        return res

    if not objetivo.is_file():
        raise ValueError(f"Archivo o carpeta inexistente: {objetivo}")
    if objetivo.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
        im = cv.imread(str(objetivo))
        if im is None:
            raise ValueError(f"Imagen inválida: {objetivo}")
        return [im]

    cap = cv.VideoCapture(str(objetivo))
    total = int(cap.get(cv.CAP_PROP_FRAME_COUNT) or 0)
    if not cap.isOpened():
        raise ValueError(f"No se pudo abrir vídeo: {objetivo}")
    frames: list[np.ndarray] = []
    if total > 0:
        indices = sorted({min(total - 1, int(round(i * (total - 1) / max(1, n - 1)))) for i in range(n)})
        for idx in indices:
            cap.set(cv.CAP_PROP_POS_FRAMES, idx)
            ok, im = cap.read()
            if ok and im is not None:
                frames.append(im)
    else:
        i = 0
        while len(frames) < n:
            ok, im = cap.read()
            if not ok:
                break
            if i % 10 == 0:
                frames.append(im)
            i += 1
    cap.release()
    if not frames:
        raise ValueError(f"No se pudieron leer fotogramas de {objetivo}")
    return frames


def medir_frame_estilo(im: np.ndarray) -> dict[str, float]:
    """Calcula perfil visual (excluyendo la franja inferior de subtítulos en 9:16)."""
    h, w = im.shape[:2]
    vertical = h > w
    tw, th = (270, 480) if vertical else (480, 270)
    peq = cv.resize(im, (tw, th), interpolation=cv.INTER_AREA)
    # En 9:16 recortamos el 25 % inferior para que subtítulos no distorsionen color/brillo
    zona = peq[: int(th * 0.75)] if vertical else peq[: int(th * 0.88)]
    hsv = cv.cvtColor(zona, cv.COLOR_BGR2HSV).astype(np.float32)
    h_deg = hsv[:, :, 0] * 2.0  # OpenCV H está en [0, 179]
    s = hsv[:, :, 1] / 255.0
    v = hsv[:, :, 2] / 255.0

    frios = (h_deg > 190) & (h_deg < 255) & (s > 0.16) & (v > 0.16)
    calidos = ((h_deg < 50) | (h_deg > 330)) & (s > 0.22) & (v > 0.45)
    sombras = v < 0.22
    altas = v > 0.88

    gris = cv.cvtColor(cv.resize(im, (tw * 2, th * 2), interpolation=cv.INTER_AREA), cv.COLOR_BGR2GRAY)
    bordes = cv.Canny(gris, 70, 160)
    trazo_oscuro = gris < 42

    return {
        "valor": round(float(np.median(v)), 4),
        "saturacion": round(float(np.median(s)), 4),
        "contraste": round(float(gris.std() / 255.0), 4),
        "tonos_frios": round(float(frios.mean()), 4),
        "luz_calida": round(float(calidos.mean()), 4),
        "sombras": round(float(sombras.mean()), 4),
        "altas_luces": round(float(altas.mean()), 4),
        "densidad_bordes": round(float((bordes > 0).mean() * 100.0), 3),
        "trazo_oscuro_pm": round(float(trazo_oscuro.mean() * 1000.0), 2),
    }


def medir_objetivo(objetivo: Path, n: int = 24) -> dict[str, Any]:
    if objetivo.is_file() and objetivo.suffix.lower() == ".json":
        data = json.loads(objetivo.read_text(encoding="utf-8-sig"))
        return data.get("mediana", data)
    frames = _leer_frames_muestra(objetivo, n=n)
    lista = [medir_frame_estilo(im) for im in frames]
    claves = list(lista[0].keys())
    mediana = {k: round(float(np.median([x[k] for x in lista])), 4) for k in claves}
    return {"fuente": str(objetivo), "muestras": len(lista), "mediana": mediana}


def comparar_perfil(nuestro: dict[str, float], ref: dict[str, float]) -> list[dict[str, Any]]:
    filas = []
    tolerancias = {
        "valor": 0.10,
        "saturacion": 0.12,
        "contraste": 0.08,
        "tonos_frios": 0.15,
        "luz_calida": 0.12,
        "sombras": 0.12,
        "altas_luces": 0.12,
        "densidad_bordes": 3.5,
        "trazo_oscuro_pm": 80.0,
    }
    for k, val in nuestro.items():
        rv = ref.get(k)
        if rv is None:
            filas.append({"medida": k, "referencia": None, "nuestro": val, "dif": None, "estado": "-"})
            continue
        dif = round(val - rv, 4)
        tol = tolerancias.get(k, 0.12)
        if abs(dif) <= tol:
            est = "OK"
        else:
            est = "ALTO" if dif > 0 else "BAJO"
        filas.append({"medida": k, "referencia": rv, "nuestro": val, "dif": dif, "estado": est})
    return filas


def _flujo_optico(anterior: np.ndarray | None, actual: np.ndarray) -> list[Any]:
    salida: list[Any] = [0.0, 0, None, None, None, None, None]
    if anterior is None:
        return salida
    salida[0] = round(float(cv.absdiff(anterior, actual).mean()), 2)
    pts = cv.goodFeaturesToTrack(anterior, 100, 0.012, 7)
    if pts is None or len(pts) < 8:
        return salida
    fim, valido, erro = cv.calcOpticalFlowPyrLK(anterior, actual, pts, None, winSize=(17, 17), maxLevel=2)
    if fim is None:
        return salida
    usar = (valido[:, 0] == 1) & (erro[:, 0] < 27)
    if int(usar.sum()) < 8:
        return salida
    M, acuerdo = cv.estimateAffinePartial2D(pts[usar], fim[usar], ransacReprojThreshold=1.6)
    if M is None:
        return salida
    n = int(acuerdo.sum())
    salida[1:3] = [n, round(n / len(pts), 3)]
    if n >= 8 and n / len(pts) >= 0.36:
        cy, cx = anterior.shape[0] / 2.0, anterior.shape[1] / 2.0
        dx, dy = M @ np.array([cx, cy, 1.0]) - np.array([cx, cy])
        escala = (math.hypot(float(M[0, 0]), float(M[1, 0])) - 1.0) * 100.0
        giro = math.degrees(math.atan2(float(M[1, 0]), float(M[0, 0])))
        salida[3:] = [round(float(x), 3) for x in (dx, dy, escala, giro)]
    return salida


def decupar_video(video: Path, csv_salida: Path) -> dict[str, Any]:
    if not video.is_file():
        raise ValueError(f"Vídeo inexistente: {video}")
    cap = cv.VideoCapture(str(video))
    fps = float(cap.get(cv.CAP_PROP_FPS) or 0.0)
    if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
        raise ValueError(f"Vídeo o FPS inválido: {video}")

    csv_salida.parent.mkdir(parents=True, exist_ok=True)
    anterior = None
    cortes = []
    i = 0
    try:
        with csv_salida.open("w", newline="", encoding="utf-8") as out:
            w = csv.writer(out)
            w.writerow(
                [
                    "cuadro",
                    "segundos",
                    "dif_luma",
                    "puntos",
                    "consenso",
                    "dx_px",
                    "dy_px",
                    "escala_pct",
                    "giro_grados",
                    "luma",
                    "saturacion",
                    "color_mediana",
                ]
            )
            while True:
                ok, im = cap.read()
                if not ok:
                    break
                h, w_px = im.shape[:2]
                if h > w_px:
                    peq = cv.resize(im, (180, 320), interpolation=cv.INTER_AREA)[:226]
                else:
                    peq = cv.resize(im, (320, 180), interpolation=cv.INTER_AREA)[:158]
                actual = cv.cvtColor(peq, cv.COLOR_BGR2GRAY)
                sat = cv.cvtColor(peq, cv.COLOR_BGR2HSV)[:, :, 1]
                rgb = np.median(peq[::3, ::3, ::-1], axis=(0, 1)).astype(int)
                mov = _flujo_optico(anterior, actual)
                if i > 0 and mov[0] >= 26.0:
                    cortes.append(round(i / fps, 2))
                w.writerow(
                    [
                        i,
                        round(i / fps, 4),
                        *mov,
                        round(float(actual.mean()), 2),
                        round(float(sat.mean() / 2.55), 2),
                        "#%02x%02x%02x" % tuple(rgb),
                    ]
                )
                anterior = actual
                i += 1
    finally:
        cap.release()
    dur = round(i / fps, 2) if fps else 0.0
    return {
        "video": video.name,
        "fps": round(fps, 3),
        "cuadros": i,
        "duracion_s": dur,
        "cortes_estimados": len(cortes),
        "segundos_cortes": cortes[:60],
        "csv": str(csv_salida),
    }


def _obtener_frame_en(cap: cv.VideoCapture, fps: float, valor: float, por_segundo: bool) -> np.ndarray:
    idx = max(0, int(round(valor * fps))) if por_segundo else max(0, int(round(valor)))
    cap.set(cv.CAP_PROP_POS_FRAMES, idx)
    ok, im = cap.read()
    if not ok or im is None:
        raise ValueError(f"No se pudo leer cuadro {idx}")
    return im


def generar_lado_a_lado(
    referencia: Path,
    nuestro: Path,
    salida_dir: Path,
    pares: list[tuple[float, float]],
    *,
    por_segundo: bool = True,
) -> list[Path]:
    cap_a = cv.VideoCapture(str(referencia))
    cap_b = cv.VideoCapture(str(nuestro))
    fps_a = float(cap_a.get(cv.CAP_PROP_FPS) or 30.0)
    fps_b = float(cap_b.get(cv.CAP_PROP_FPS) or 30.0)
    if not cap_a.isOpened() or not cap_b.isOpened():
        raise ValueError("No se pudo abrir el vídeo de referencia o el piloto.")
    salida_dir.mkdir(parents=True, exist_ok=True)
    creados: list[Path] = []
    try:
        for k, (ta, tb) in enumerate(pares, 1):
            fa = _obtener_frame_en(cap_a, fps_a, ta, por_segundo)
            fb = _obtener_frame_en(cap_b, fps_b, tb, por_segundo)
            vertical = fb.shape[0] > fb.shape[1]
            size = (360, 640) if vertical else (640, 360)
            ra = cv.resize(fa, size, interpolation=cv.INTER_AREA)
            rb = cv.resize(fb, size, interpolation=cv.INTER_AREA)
            banner = np.full((42, size[0] * 2 + 8, 3), 18, dtype=np.uint8)
            uni = "s" if por_segundo else "f"
            cv.putText(banner, f"REFERENCIA ({ta:g}{uni})", (14, 28), cv.FONT_HERSHEY_SIMPLEX, 0.7, (230, 210, 120), 2)
            cv.putText(banner, f"NUESTRO ({tb:g}{uni})", (size[0] + 22, 28), cv.FONT_HERSHEY_SIMPLEX, 0.7, (140, 235, 190), 2)
            sep = np.full((size[1], 8, 3), 40, dtype=np.uint8)
            par_img = np.vstack([banner, np.hstack([ra, sep, rb])])
            out = salida_dir / f"comparativa_{k:02d}.png"
            cv.imwrite(str(out), par_img)
            creados.append(out)
    finally:
        cap_a.release()
        cap_b.release()
    return creados


def generar_hoja_ciega(
    video: Path,
    salida_dir: Path,
    *,
    paso_s: float = 0.5,
    cols: int = 4,
    filas: int = 3,
) -> dict[str, Any]:
    """Crea hojas de contacto neutras (hoja_1.png...) sin nombres del proyecto para `lector-ciego`."""
    cap = cv.VideoCapture(str(video))
    fps = float(cap.get(cv.CAP_PROP_FPS) or 0.0)
    if not cap.isOpened() or fps <= 0:
        raise ValueError(f"Vídeo inválido: {video}")

    hojas_dir = salida_dir / "hojas_neutras"
    hojas_dir.mkdir(parents=True, exist_ok=True)
    paso_f = max(1, int(round(fps * paso_s)))
    por_hoja = cols * filas
    capturas: list[tuple[int, float, np.ndarray]] = []
    idx = 0
    while True:
        ok, im = cap.read()
        if not ok:
            break
        if idx % paso_f == 0:
            capturas.append((idx, round(idx / fps, 3), im))
        idx += 1
    cap.release()
    if not capturas:
        raise ValueError("No se extrajeron fotogramas.")

    vertical = capturas[0][2].shape[0] > capturas[0][2].shape[1]
    cw, ch = (270, 480) if vertical else (420, 236)
    mapa = []
    archivos = []
    num_global = 1
    for h_idx in range(0, len(capturas), por_hoja):
        lote = capturas[h_idx : h_idx + por_hoja]
        lienzo = np.full((filas * (ch + 36), cols * (cw + 12) + 12, 3), 16, dtype=np.uint8)
        for pos, (f_idx, seg, im) in enumerate(lote):
            r, c = divmod(pos, cols)
            x0 = 12 + c * (cw + 12)
            y0 = 32 + r * (ch + 36)
            tile = cv.resize(im, (cw, ch), interpolation=cv.INTER_AREA)
            lienzo[y0 : y0 + ch, x0 : x0 + cw] = tile
            cv.putText(lienzo, f"#{num_global}", (x0 + 6, y0 - 8), cv.FONT_HERSHEY_SIMPLEX, 0.72, (240, 240, 240), 2)
            mapa.append({"numero": num_global, "cuadro": f_idx, "segundo": seg})
            num_global += 1
        hoja_p = hojas_dir / f"hoja_{len(archivos) + 1}.png"
        cv.imwrite(str(hoja_p), lienzo)
        archivos.append(str(hoja_p))

    # La tabla de traducción se guarda FUERA de hojas_neutras para no filtrar pistas al lector cego
    mapa_p = salida_dir / "mapa_cuadros_privado.json"
    mapa_p.write_text(json.dumps({"cuadros": mapa}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"hojas": archivos, "total_cuadros": len(mapa), "mapa_privado": str(mapa_p)}


def main() -> int:
    ap = argparse.ArgumentParser(description="QA visual de referencia, decupagem y hoja ciega.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_med = sub.add_parser("medir", help="Mide estilo visual y opcionalmente compara contra referencia.")
    p_med.add_argument("objetivo", type=Path)
    p_med.add_argument("--referencia", type=Path, default=None)
    p_med.add_argument("--muestras", type=int, default=24)
    p_med.add_argument("--salida", type=Path, default=None)

    p_dec = sub.add_parser("decupar", help="Analiza movimiento de cámara, cortes y color cuadro a cuadro.")
    p_dec.add_argument("video", type=Path)
    p_dec.add_argument("--salida", required=True, type=Path)

    p_cmp = sub.add_parser("comparar", help="Genera imágenes lado a lado (referencia | nuestro).")
    p_cmp.add_argument("referencia", type=Path)
    p_cmp.add_argument("nuestro", type=Path)
    p_cmp.add_argument("--pares", required=True, help="Ej: 0:0,2.5:2.5,5.0:5.0")
    p_cmp.add_argument("--salida", required=True, type=Path)
    p_cmp.add_argument("--por-cuadro", action="store_true", help="Interpreta pares como índices de cuadro en vez de segundos.")

    p_hc = sub.add_parser("hoja-ciega", help="Genera hojas de contacto neutras para revisión ciega.")
    p_hc.add_argument("video", type=Path)
    p_hc.add_argument("--salida", required=True, type=Path)
    p_hc.add_argument("--paso", type=float, default=0.5, help="Intervalo en segundos entre cuadros.")
    p_hc.add_argument("--cols", type=int, default=4)
    p_hc.add_argument("--filas", type=int, default=3)

    args = ap.parse_args()

    if args.cmd == "medir":
        res = medir_objetivo(args.objetivo.resolve(), n=args.muestras)
        salida_data: dict[str, Any] = {"nuestro": res}
        if args.referencia:
            ref = medir_objetivo(args.referencia.resolve(), n=args.muestras)
            ref_med = ref["mediana"] if "mediana" in ref else ref
            tabla = comparar_perfil(res["mediana"], ref_med)
            salida_data["referencia"] = ref
            salida_data["comparacion"] = tabla
            print(f"{'Medida':<18} {'Referencia':>10} {'Nuestro':>10} {'Dif':>10}  Estado")
            for f in tabla:
                r_txt = f"{f['referencia']:.3f}" if f["referencia"] is not None else "-"
                d_txt = f"{f['dif']:+.3f}" if f["dif"] is not None else "-"
                print(f"{f['medida']:<18} {r_txt:>10} {f['nuestro']:>10.3f} {d_txt:>10}  {f['estado']}")
        else:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        if args.salida:
            args.salida.parent.mkdir(parents=True, exist_ok=True)
            args.salida.write_text(json.dumps(salida_data, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0

    if args.cmd == "decupar":
        info = decupar_video(args.video.resolve(), args.salida.resolve())
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "comparar":
        pares = []
        for item in args.pares.split(","):
            a, b = item.split(":")
            pares.append((float(a), float(b)))
        creados = generar_lado_a_lado(
            args.referencia.resolve(),
            args.nuestro.resolve(),
            args.salida.resolve(),
            pares,
            por_segundo=not args.por_cuadro,
        )
        print(json.dumps({"comparativas": [str(p) for p in creados]}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "hoja-ciega":
        info = generar_hoja_ciega(
            args.video.resolve(),
            args.salida.resolve(),
            paso_s=args.paso,
            cols=args.cols,
            filas=args.filas,
        )
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
