"""Planificación, biblioteca y verificación previa. No genera medios."""

import argparse, json, subprocess, sys
from pathlib import Path
from pipeline_incremental import (
    calcular_estado_actual,
    comparar_estados,
    imprimir_resumen,
)
from marcas import obtener

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent


def leer(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def biblioteca(buscar):
    tipos = {
        "3D": "blend gltf glb fbx obj",
        "luz": "exr hdr",
        "imagen": "png jpg jpeg webp svg",
        "audio": "wav mp3 flac ogg m4a",
        "vídeo": "mp4 mov webm",
        "mapa": "geojson",
        "tipografía": "ttf otf woff2",
    }
    extensiones = {ext: k for k, v in tipos.items() for ext in v.split()}
    for f in sorted((ROOT / "recursos").rglob("*")):
        tipo = extensiones.get(f.suffix.lower()[1:])
        if not tipo or not f.is_file() or "catalogo_estilos" in f.parts:
            continue
        ruta = f.relative_to(ROOT).as_posix()
        if buscar.casefold() not in (tipo + " " + ruta).casefold():
            continue
        meta = f.with_suffix(f.suffix + ".json")
        info = leer(meta) if meta.exists() else {}
        yield dict(
            ruta=ruta,
            tipo=tipo,
            bytes=f.stat().st_size,
            autor=info.get("autor"),
            licencia=info.get("licencia", "pendiente"),
            fuente=info.get("fuente"),
        )


def mezcla(f):
    datos = leer(f)
    maestro = leer(ROOT / "recursos/catalogo_estilos/catalogo_maestro.json")
    catalogo = {x["id"]: x for x in maestro["tecnicas_mezclador"]}
    total = datos["duracion_contenido"]
    filas = datos["mezcla"]
    if (
        total <= 0
        or datos["formato"] not in ("9:16", "16:9")
        or sum(x["porcentaje"] for x in filas) != 100
        or any(x["porcentaje"] <= 0 for x in filas)
    ):
        raise ValueError("Mezcla inválida")
    for x in filas:
        estilo = catalogo[x["id"]]
        print(
            f"{total * x['porcentaje'] / 100:.2f}s",
            estilo["nombre"],
            estilo["motor"],
            estilo["guia"],
        )


def revisar(p):
    if (p / "mezcla.json").exists():
        mezcla(p / "mezcla.json")
    actual = calcular_estado_actual(p)
    manifest = p / "proyecto_manifest.json"
    imprimir_resumen(
        comparar_estados(leer(manifest) if manifest.exists() else None, actual), p.name
    )
    a = actual["archivos"]
    print("Selección", a)
    if not a["plan_escenas"]:
        raise ValueError("Falta plan de escenas")
    plan = p / a["plan_escenas"]
    from revision_plan import cargar_plan, mostrar

    d = cargar_plan(plan)

    mostrar(d)
    hf = p / (a["hf_dir"] or "hf_video")
    from estilo import comprobar
    from verificar_recursos import verificar_proyecto, formatear_reporte

    print("Cobertura visual prevista", comprobar(d))
    hechos = leer(p / a["hechos"]) if a.get("hechos") else None
    raw_bl = a.get("blender")
    scripts_blender = (
        [p / raw_bl]
        if isinstance(raw_bl, str) and raw_bl
        else [p / b for b in (raw_bl or []) if b]
    )
    rev_rec = verificar_proyecto(
        d, hf_dir=hf if hf.exists() else None, hechos=hechos, root=ROOT, scripts_extra=scripts_blender
    )
    if not rev_rec["ok"]:
        print(formatear_reporte(rev_rec, p.name))
        raise ValueError("Stop Gate de recursos/veracidad visual: corrige o pide los recursos faltantes al usuario.")
    for aviso in rev_rec["avisos"]:
        print("[AVISO VISUAL]", aviso)
    marca = obtener(d.get("marca", "ninguna"))
    if (d.get("width", 1080), d.get("height", 1920)) not in (
        (1080, 1920),
        (3840, 2160),
    ):
        raise ValueError("Resolución de entrega incorrecta")
    subprocess.run(
        [
            sys.executable,
            str(BASE / "visual_engine/compilar.py"),
            "--plan",
            str(plan),
            "--salida",
            str(hf),
            "--dry-run",
        ],
        check=True,
    )
    recursos = [marca.get("logo"), d.get("audio", "assets/audio_master.wav")]
    if d.get("subtitulos", True):
        recursos.append("compositions/subtitulos.html")
    if marca.get("outro"):
        recursos.extend(
            [
                "compositions/outro_marca.html",
                "compositions/" + marca["archivo"] + ".html",
            ]
        )
    planos = []
    for sc in d["escenas"]:
        params = sc.get("params", {})
        recursos.extend(
            [
                sc.get("src"),
                params.get("imagen"),
                params.get("fondo"),
                params.get("sujeto"),
                params.get("imagen_a"),
                params.get("imagen_b"),
                params.get("imagen_fondo"),
                params.get("svg"),
            ]
        )
        if sc.get("src"):
            planos.append((sc["start"], sc["start"] + sc["duration"]))
    for ruta in filter(None, recursos):
        f = (hf / ruta).resolve()
        if not f.is_relative_to(hf.resolve()) or not f.is_file():
            raise ValueError(f"Recurso local ausente o externo: {ruta}")
    planos.sort()
    if any(a[1] > b[0] + 0.001 for a, b in zip(planos, planos[1:])):
        raise ValueError("Solapamiento en pista de vídeo")
    print(
        "Plan y referencias locales correctos. Aprobaciones editoriales pendientes de comprobar."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--biblioteca", nargs="?", const="")
    g.add_argument("--proyecto", type=Path)
    g.add_argument("--mezcla", type=Path)
    args = parser.parse_args()
    if args.proyecto:
        revisar(args.proyecto.resolve())
    elif args.mezcla:
        mezcla(args.mezcla)
    else:
        print(
            json.dumps(list(biblioteca(args.biblioteca)), ensure_ascii=False, indent=2)
        )
