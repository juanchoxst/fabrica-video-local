"""Arma una línea de tiempo local desde un listado de medios sin generar vídeo."""

import json, subprocess, argparse, math
from pathlib import Path

if __package__:
    from .registro import anotar, ejecutar
else:
    from registro import anotar, ejecutar

try:
    if __package__:
        from ._entorno import find_ffprobe
    else:
        from _entorno import find_ffprobe
except ImportError:
    def find_ffprobe() -> str:
        return "ffprobe"

from marcas import obtener


def archivo(hf, ruta):
    f = (hf / ruta).resolve()
    if not f.is_relative_to(hf.resolve()) or not f.is_file():
        raise ValueError(f"Archivo inválido {ruta}")
    return f


def sondeo(f, tipo):
    data = json.loads(
        subprocess.check_output(
            [
                find_ffprobe(),
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(f),
            ]
        )
    )
    stream = next((x for x in data["streams"] if x["codec_type"] == tipo), None)
    if not stream:
        raise ValueError(f"Falta pista {tipo} en {f}")
    return stream, data["format"]


def preparar(d, hf):
    if d["formato"] not in ("9:16", "16:9"):
        raise ValueError("Formato desconocido")
    w, h = (1080, 1920) if d["formato"] == "9:16" else (3840, 2160)
    marca = d.get("marca", "ninguna")
    perfil = obtener(marca)
    if "logo" in perfil:
        archivo(hf, perfil["logo"])
    audio = d.get("audio")
    escenas = []
    reloj = 0
    for i, t in enumerate(d["tomas"], 1):
        sc = {"id": t.get("id", f"S{i:03}"), "start": round(reloj / 30, 6)}
        dur = t.get("duration")
        if "src" in t:
            f = archivo(hf, t["src"])
            if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
                if not t.get("credito"):
                    raise ValueError(f"Falta crédito en {sc['id']}")
                sc.update(
                    motor="visual_engine",
                    componente="foto_25d",
                    params={"fondo": t["src"], "credito": t["credito"]},
                )
            elif f.suffix.lower() == ".html":
                if dur is None:
                    raise ValueError(f"Indica duración para subcomposición HTML en {sc['id']}")
                sc.update(motor=t.get("motor", "threejs"), src=t["src"])
            else:
                stream, meta = sondeo(f, "video")
                frames = math.floor(
                    float(stream.get("duration", meta.get("duration"))) * 30 + 0.001
                )
                if dur is None:
                    dur = frames / 30
                if round(dur * 30) > frames:
                    raise ValueError(f"Toma más larga que {f}")
                sc.update(motor="video", src=t["src"])
        else:
            sc.update(
                motor="visual_engine", componente=t["componente"], params=t["params"]
            )
        if dur is None or round(dur * 30) < 1:
            raise ValueError("Indica duración positiva")
        n = round(dur * 30)
        sc["duration"] = round(n / 30, 6)
        reloj += n
        for campo in ("visual", "capas", "paralaje", "render", "motor", "assets_3d", "entorno", "recurso_faltante", "estado"):
            if campo in t:
                sc[campo] = t[campo]
        escenas.append(sc)
    if not escenas:
        raise ValueError("No hay tomas")
    total = round(reloj / 30 + perfil.get("segundos", 0), 6)
    if audio:
        a, meta = sondeo(archivo(hf, audio), "audio")
        if abs(float(a.get("duration", meta.get("duration"))) - total) > 0.05:
            raise ValueError(
                "El máster debe incluir el cierre y ajustarse a la duración total"
            )
    return dict(
        estilo=d.get("estilo"),
        minimo_visual=d.get("minimo_visual", 50),
        paleta=d.get("paleta", "oceano"),
        duracion_total=total,
        width=w,
        height=h,
        marca=marca,
        audio=audio,
        subtitulos=d.get("subtitulos", False),
        escenas=escenas,
    )


def main():
    a = argparse.ArgumentParser()
    a.add_argument("lista", type=Path)
    a.add_argument("--hf", required=True, type=Path)
    a.add_argument("--guardar", type=Path)
    args = a.parse_args()
    plan = preparar(json.loads(args.lista.read_text(encoding="utf-8-sig")), args.hf)
    anotar(tomas=len(plan["escenas"]), duracion_s=plan["duracion_total"])
    out = json.dumps(plan, ensure_ascii=False, indent=2)
    if args.guardar:
        if args.guardar.suffix != ".json":
            raise ValueError("Usa un archivo JSON nuevo")
        with args.guardar.open("x", encoding="utf-8") as f:
            f.write(out)
    else:
        print(out)


if __name__ == "__main__":
    import sys

    sys.exit(ejecutar("montaje", main))
