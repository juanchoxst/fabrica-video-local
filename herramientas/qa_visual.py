"""Muestreo orientativo. Ejecutar con vision_env después de qa_local."""

import cv2 as cv, numpy as np, argparse, json, time
from pathlib import Path

if __package__:
    from .registro import anotar, ejecutar
else:
    from registro import anotar, ejecutar


def medir(video, intervalo):
    cap = cv.VideoCapture(str(video))
    fps = cap.get(cv.CAP_PROP_FPS)
    if not cap.isOpened() or fps <= 0 or intervalo <= 0:
        raise ValueError("Vídeo o intervalo inválido")
    t = time.monotonic()
    paso = max(1, round(fps * intervalo))
    muestras = []
    n = 0
    anterior = None
    while cap.grab():
        if n % paso == 0:
            ok, frame = cap.retrieve()
            if not ok:
                raise ValueError(f"No se puede leer el fotograma {n}")
            y = cv.cvtColor(
                cv.resize(
                    frame,
                    (180, 320) if frame.shape[0] > frame.shape[1] else (320, 180),
                    interpolation=cv.INTER_AREA,
                ),
                cv.COLOR_BGR2GRAY,
            )
            motivos = []
            if np.mean(y < 32) > 0.76:
                motivos.append("sombras")
            if np.mean(y > 245) > 0.55:
                motivos.append("altas luces")
            if y.std() < 16:
                motivos.append("contraste bajo")
            if anterior is not None and cv.absdiff(anterior, y).mean() < 1.2:
                motivos.append("poco cambio")
            muestras.append(
                dict(
                    s=round(n / fps, 2), luma=round(float(y.mean()), 1), revisar=motivos
                )
            )
            anterior = y
        n += 1
    cap.release()
    if not muestras:
        raise ValueError("Archivo sin muestras")
    return dict(
        archivo=video.name,
        segundos_analisis=round(time.monotonic() - t, 2),
        fotogramas=n,
        muestras=muestras,
    )


def main():
    a = argparse.ArgumentParser()
    a.add_argument("video", type=Path)
    a.add_argument("--intervalo", type=float, default=1)
    a.add_argument("--salida", type=Path)
    args = a.parse_args()
    r = medir(args.video, args.intervalo)
    anotar(
        fotogramas=r["fotogramas"],
        revisar_s=[x["s"] for x in r["muestras"] if x["revisar"]],
    )
    if args.salida:
        if args.salida.suffix != ".json":
            raise ValueError("Salida JSON requerida")
        args.salida.write_text(json.dumps(r, indent=2), encoding="utf-8")
    print(r["fotogramas"], "fotogramas en", r["segundos_analisis"], "s")
    print(
        "Revisar manualmente (segundos)",
        [x["s"] for x in r["muestras"] if x["revisar"]],
    )


if __name__ == "__main__":
    import sys

    sys.exit(ejecutar("analisis_visual", main))
