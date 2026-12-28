"""
Scaffolder oficial de proyectos HyperFrames Pro del estudio Fábrica de vídeo.
Crea un proyecto 100% offline con fuentes locales, GSAP local, Three.js local y kit de marca listo.
"""

import argparse, os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
KIT = Path(__file__).resolve().parent
FONTS_SRC = ROOT / "recursos" / "fuentes"
RUNTIME = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "FabricaVideo/runtime-v1"
VENDOR = KIT / "vendor" if (KIT / "vendor/gsap.min.js").exists() else RUNTIME / "vendor"
if not (FONTS_SRC / "Montserrat-Variable.ttf").exists():
    FONTS_SRC = RUNTIME / "fuentes"


import sys

sys.path.insert(0, str(ROOT / "herramientas"))
sys.path.insert(0, str(ROOT / "herramientas" / "visual_engine"))
from marcas import MARCAS, capas
from look_packs import FUENTES_ESTUDIO, LOOK_PACKS, generar_font_faces, obtener_look_pack


def instalar_marca(perfil, destino):
    if not perfil:
        return
    componentes = KIT / "componentes"
    copias = [
        (
            componentes / perfil["plantilla_cierre"],
            destino / "compositions/outro_marca.html",
        ),
        (
            componentes / perfil["plantilla_capa"],
            destino / "compositions" / (perfil["archivo"] + ".html"),
        ),
    ]
    if perfil.get("carpeta_svg"):
        carpeta = ROOT / "recursos/marca" / perfil["carpeta_svg"]
        logos = list(carpeta.glob("*.svg"))
        if not logos:
            raise FileNotFoundError("Faltan los SVG del perfil de marca")
        copias.extend((f, destino / "assets/marca" / f.name) for f in logos)
    for fuente, salida in copias:
        if not fuente.resolve().is_relative_to(
            ROOT
        ) or not salida.resolve().is_relative_to(destino.resolve()):
            raise ValueError("Ruta de marca fuera del estudio")
        if not fuente.is_file():
            raise FileNotFoundError(fuente)
    for fuente, salida in copias:
        salida.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fuente, salida)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Crea un nuevo proyecto HyperFrames Pro listo para producir."
    )
    parser.add_argument(
        "--dir",
        required=True,
        help="Carpeta del proyecto HyperFrames (ej. proyectos/mi_video/hf_proyecto)",
    )
    parser.add_argument("--formato", choices=["9x16", "16x9"], default="9x16")
    parser.add_argument("--marca", choices=list(MARCAS), default="ninguna")
    parser.add_argument(
        "--duracion", type=float, default=45.0, help="Duración total en segundos"
    )
    parser.add_argument(
        "--threejs",
        action="store_true",
        help="Incluir escena 2.5D Three.js de arranque",
    )
    parser.add_argument(
        "--look-pack",
        choices=sorted(LOOK_PACKS),
        default="codice_sacro",
        help="Look Pack de dirección de arte inicial",
    )
    args = parser.parse_args()

    if (
        not (VENDOR / "gsap.min.js").is_file()
        or not (FONTS_SRC / "Montserrat-Variable.ttf").is_file()
    ):
        parser.error("Ejecuta Instalar.cmd antes de crear proyectos")
    dest = Path(args.dir)
    if not dest.is_absolute():
        dest = ROOT / dest

    (dest / "compositions").mkdir(parents=True, exist_ok=True)
    (dest / "assets" / "fonts").mkdir(parents=True, exist_ok=True)
    (dest / "assets" / "vendor").mkdir(parents=True, exist_ok=True)
    (dest / "assets" / "fotos").mkdir(parents=True, exist_ok=True)
    (dest / "assets" / "clips_3d").mkdir(parents=True, exist_ok=True)

    # Fuentes locales aprobadas (banco completo OFL, sin Bangers)
    for finfo in FUENTES_ESTUDIO:
        src = FONTS_SRC / finfo["archivo"]
        if src.exists():
            shutil.copy2(src, dest / "assets" / "fonts" / finfo["archivo"])

    # Vendor 100% local (GSAP + 9 plugins gratuitos de vídeo + Three.js + addons)
    for vname in ("gsap.min.js", "three.module.js", "three.core.js"):
        src = VENDOR / vname
        if src.exists():
            shutil.copy2(src, dest / "assets" / "vendor" / vname)
    gsap_plugins_src = VENDOR / "gsap_plugins"
    if gsap_plugins_src.is_dir():
        shutil.copytree(
            gsap_plugins_src, dest / "assets" / "vendor" / "gsap_plugins", dirs_exist_ok=True
        )
    addons_src = VENDOR / "addons"
    if args.threejs and addons_src.exists():
        shutil.copytree(
            addons_src, dest / "assets" / "vendor" / "addons", dirs_exist_ok=True
        )

    instalar_marca(MARCAS[args.marca], dest)

    if args.threejs:
        shutil.copy2(
            KIT / "componentes" / "escena_25d_threejs.html",
            dest / "compositions" / "escena_25d_threejs.html",
        )

    w, h = (1080, 1920) if args.formato == "9x16" else (3840, 2160)
    outro_dur = MARCAS[args.marca].get("segundos", 0)
    cuerpo_dur = max(1.0, round(args.duracion - outro_dur, 2))

    importmap_tag = (
        '\n    <script type="importmap">{"imports":{"three":"./assets/vendor/three.module.js","three/addons/":"./assets/vendor/addons/"}}</script>'
        if args.threejs
        else ""
    )

    gsap_plug_scripts = ""
    gsap_reg_call = ""
    gsap_plugs_dst = dest / "assets" / "vendor" / "gsap_plugins"
    if gsap_plugs_dst.is_dir():
        elegidos = [
            ("CustomEase.min.js", "CustomEase"),
            ("DrawSVGPlugin.min.js", "DrawSVGPlugin"),
            ("MorphSVGPlugin.min.js", "MorphSVGPlugin"),
            ("MotionPathPlugin.min.js", "MotionPathPlugin"),
            ("SplitText.min.js", "SplitText"),
            ("ScrambleTextPlugin.min.js", "ScrambleTextPlugin"),
            ("TextPlugin.min.js", "TextPlugin"),
        ]
        presentes = [(fn, gn) for fn, gn in elegidos if (gsap_plugs_dst / fn).is_file()]
        if presentes:
            gsap_plug_scripts = "\n" + "\n".join(
                f'    <script src="assets/vendor/gsap_plugins/{fn}"></script>' for fn, _ in presentes
            )
            conds = ",".join(f'(typeof {gn}!=="undefined"?{gn}:null)' for _, gn in presentes)
            gsap_reg_call = f"\n      const _gp=[{conds}].filter(Boolean); if(_gp.length) gsap.registerPlugin(..._gp);"

    pack = obtener_look_pack(args.look_pack)
    font_faces = generar_font_faces(dest / "assets" / "fonts")
    index_html = f"""<!doctype html>
<html lang="es">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={w}, height={h}" />
    <script src="assets/vendor/gsap.min.js"></script>{gsap_plug_scripts}{importmap_tag}
    <style>
{font_faces}
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body, #root {{ width: {w}px; height: {h}px; overflow: hidden; background: {pack["fondo"]}; font-family: {pack["fuente_cuerpo"]}; }}
      #root {{ position: relative; }}
      .scene-host {{ position: absolute; inset: 0; width: {w}px; height: {h}px; }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{args.duracion:.2f}" data-width="{w}" data-height="{h}">
      <!-- Coloca aquí tus actos, clips MP4 de Blender EEVEE/Cycles (<video class="clip">) o escenas Three.js 2.5D -->
      {f'<div id="escena_25d_threejs" class="scene-host clip" data-composition-id="escena_25d_threejs" data-composition-src="compositions/escena_25d_threejs.html" data-start="0" data-duration="5.0" data-track-index="0" data-track-kind="graphics" data-width="{w}" data-height="{h}" style="z-index:10"></div>' if args.threejs else ""}
      {capas(MARCAS[args.marca], w, h, args.duracion)}
    </div>
    <script>{gsap_reg_call}
      const tl = gsap.timeline({{ paused: true }});
      window.__timelines["main"] = tl;
      tl.seek(0);
    </script>
  </body>
</html>
"""
    (dest / "index.html").write_text(index_html, encoding="utf-8")
    print(
        f"OK: Proyecto HyperFrames Pro creado en {dest} ({args.formato}, marca={args.marca})"
    )


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from registro import ejecutar, anotar

    sys.exit(ejecutar("base_visual", main))
