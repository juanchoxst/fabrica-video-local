"""
Compilador Determinista Visual Engine (JSON -> HyperFrames Pro) — Estudio local.

Compila `plan_escenas.json` en `index.html` + `compositions/editorial.html` (solo para
gráficos puntuales de evidencia, datos, A-roll y composiciones custom/video/mapas; sin
diapositivas PowerPoint legadas ni grano SVG estático).

Uso:
  python herramientas/visual_engine/compilar.py --buscar "documento"
  python herramientas/visual_engine/compilar.py --plan proyectos/<p>/plan_escenas.json --salida proyectos/<p>/hf_video --dry-run
  python herramientas/visual_engine/compilar.py --plan proyectos/<p>/plan_escenas.json --salida proyectos/<p>/hf_video
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR.parent))

from marcas import capas, obtener
from aroll_efectos import CSS_AROLL_EFECTOS, render_aroll_efecto
from documental_pro import CSS_DOCUMENTAL_PRO, render_documental_pro
from look_packs import css_variables_look_pack, generar_font_faces, obtener_look_pack
from motion_pro import CSS_MOTION_PRO, render_motion_pro
from narrativa_2d import CSS_NARRATIVA_2D, render_narrativa_2d

CATALOGO_PATH = ENGINE_DIR / "catalogo.json"


def esc(txt: Any) -> str:
    return html.escape(str(txt), quote=True)


def cargar_catalogo() -> dict[str, dict[str, Any]]:
    data = json.loads(CATALOGO_PATH.read_text(encoding="utf-8"))
    return {c["id"]: c for c in data["componentes"]}


def buscar_catalogo(termino: str) -> None:
    data = json.loads(CATALOGO_PATH.read_text(encoding="utf-8"))
    q = termino.lower().strip()
    matches = [
        c
        for c in data["componentes"]
        if not q
        or q in c["id"].lower()
        or q in c["categoria"].lower()
        or q in c["motor"].lower()
        or q in json.dumps(c["parametros"], ensure_ascii=False).lower()
    ]
    print(f"=== VISUAL ENGINE CATÁLOGO ({len(matches)} componente(s) activos) ===")
    for c in matches:
        print(
            f"- {c['id']} (v{c['version']} | {c['categoria']} | motor={c['motor']} | "
            f"coste={c['coste_computacional']} | default={c['duracion_default']}s)"
        )
        print(f"  params: {', '.join(c['parametros'].keys())}")


def _merge_params(comp_def: dict[str, Any], user_params: dict[str, Any] | None) -> dict[str, Any]:
    obligatorios = {k for k, v in comp_def.get("parametros", {}).items() if v is None}
    merged = dict(comp_def.get("parametros", {}))
    if user_params:
        merged.update(user_params)
    faltan = [k for k in obligatorios if merged.get(k) is None or merged.get(k) == ""]
    if faltan:
        raise ValueError(f"{comp_def['id']}: faltan {faltan}")
    return merged


def render_overlay_item(
    idx: int,
    item: dict[str, Any],
    catalogo: dict[str, dict[str, Any]],
    *,
    horizontal: bool = False,
    look_pack: dict[str, Any] | None = None,
) -> tuple[str, str, str]:
    """Devuelve (html_snippet, init_js, timeline_js) para una capa dentro de editorial.html."""
    cid = item["componente"]
    if cid not in catalogo:
        raise ValueError(f"Componente desconocido o retirado '{cid}' en visual_engine/catalogo.json")
    p = _merge_params(catalogo[cid], item.get("params"))
    dom_id = f"ve_{idx:02d}_{item.get('id', cid)}"
    start = float(item["start"])
    dur = float(item.get("duration", catalogo[cid]["duracion_default"]))
    end = round(start + dur, 3)

    cat = catalogo[cid]["categoria"]
    if cat == "documental_pro":
        return render_documental_pro(cid, p, dom_id, start, dur, horizontal=horizontal, look_pack=look_pack)
    if cat == "narrativa_2d":
        return render_narrativa_2d(cid, p, dom_id, start, dur, horizontal=horizontal, look_pack=look_pack)
    if cat == "motion_pro":
        return render_motion_pro(cid, p, dom_id, start, dur, horizontal=horizontal, look_pack=look_pack)
    if cat == "aroll_efectos":
        return render_aroll_efecto(cid, p, dom_id, start, dur, horizontal=horizontal, look_pack=look_pack)
    if cid == "blackout":
        markup = f'<div class="ve-layer" id="{dom_id}" style="background:#000000;"></div>'
        fi, fo = float(p["fade_in"]), float(p["fade_out"])
        tl = f'tl.to("#{dom_id}", {{ opacity: 1, duration: {fi:.3f} }}, {start:.3f}).to("#{dom_id}", {{ opacity: 0, duration: {fo:.3f} }}, {end:.3f});'
        return markup, "", tl

    raise ValueError(f"Componente no soportado como overlay: '{cid}'")


def compilar_plan(plan_path: Path, salida_hf: Path, dry_run: bool = False) -> None:
    catalogo = cargar_catalogo()
    from revision_plan import analizar, cargar_plan

    plan = cargar_plan(plan_path)
    if not plan.get("escenas"):
        raise ValueError("Plan vacío")
    ficha = analizar(plan)
    if __name__ == "__main__" and not dry_run:
        from registro import anotar

        anotar(**ficha)
    dur_total = float(plan["duracion_total"])
    width = int(plan.get("width", 1080))
    height = int(plan.get("height", 1920))
    audio_src = plan.get("audio", "assets/audio_master.wav")
    look_pack = obtener_look_pack(plan.get("look_pack"))
    marca = obtener(plan.get("marca", "ninguna"))
    outro_dur = marca.get("segundos", 0)
    ids: set[str] = set()
    contenido_dur = round(max(0.0, dur_total - outro_dur), 3)

    track0_nodes: list[str] = []
    overlay_html: list[str] = []
    overlay_init: list[str] = []
    overlay_tl: list[str] = []

    for idx, sc in enumerate(plan.get("escenas", []), start=1):
        sid = sc.get("id", f"S{idx:02d}")
        if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", sid) or sid.lower() in ids:
            raise ValueError(f"ID inválido o duplicado: {sid}")
        ids.add(sid.lower())
        sc = {**sc, "params": dict(sc.get("params", {}))}
        motor = sc.get("motor", "visual_engine")
        start = float(sc["start"])
        dur = float(sc["duration"])
        if not (0 <= start < start + dur <= contenido_dur + 0.001):
            raise ValueError(f"Tiempo fuera del programa: {sid}")
        for recurso in (
            sc.get("src"),
            sc["params"].get("imagen"),
            sc["params"].get("fondo"),
            sc["params"].get("sujeto"),
            sc["params"].get("imagen_a"),
            sc["params"].get("imagen_b"),
            sc["params"].get("imagen_fondo"),
            sc["params"].get("svg"),
            sc["params"].get("escena_svg"),
        ):
            if recurso and (":" in recurso or Path(recurso).is_absolute() or ".." in Path(recurso).parts):
                raise ValueError("Usa recursos locales dentro del proyecto")
        if motor in ("threejs", "custom") or (
            sc.get("src", "").lower().endswith(".html") and motor in ("threejs", "svg", "visual_engine", "custom")
        ):
            comp_src = sc["src"]
            comp_id = sid
            posible_html = salida_hf / comp_src
            if posible_html.is_file():
                m_cid = re.search(
                    r'data-composition-id="([^"]+)"',
                    posible_html.read_text(encoding="utf-8-sig", errors="ignore"),
                )
                if m_cid:
                    comp_id = m_cid.group(1)
            track0_nodes.append(
                f'      <div id="{esc(sid)}" class="scene-host clip" data-composition-id="{esc(comp_id)}" '
                f'data-composition-src="{esc(comp_src)}" data-start="{start:.6f}" data-duration="{dur:.6f}" '
                f'data-track-index="0" data-track-kind="graphics" data-width="{width}" data-height="{height}" style="z-index:2"></div>'
            )
        elif motor in ("blender", "mapa", "video"):
            track0_nodes.append(
                f'      <video id="{esc(sid)}" class="clip video-clip" src="{esc(sc["src"])}" '
                f'muted playsinline data-start="{start:.6f}" data-duration="{dur:.6f}" data-track-index="0" style="z-index:1"></video>'
            )
        else:
            mh, mi, mt = render_overlay_item(idx, sc, catalogo, horizontal=width > height, look_pack=look_pack)
            overlay_html.append("    " + mh)
            if mi:
                overlay_init.append("    " + mi)
            overlay_tl.append("    " + mt)

    vars_lp = css_variables_look_pack(look_pack)
    editorial_html = f"""<template>
  <style>
{vars_lp}    #root {{ position:relative; width:{width}px; height:{height}px; overflow:hidden; background:transparent; color:var(--lp-ink,#FFF); font-family:var(--lp-font-body,"JV_Montserrat",sans-serif); pointer-events:none; }}
    .ve-layer {{ position:absolute; inset:0; opacity:0; pointer-events:none; }}
{CSS_DOCUMENTAL_PRO}
{CSS_NARRATIVA_2D}
{CSS_MOTION_PRO}
{CSS_AROLL_EFECTOS}
  </style>
  <div id="root" data-composition-id="editorial" data-width="{width}" data-height="{height}">
{chr(10).join(overlay_html)}
  </div>
  <script>
{chr(10).join(overlay_init)}
    const tl = gsap.timeline({{ paused: true }});
{chr(10).join(overlay_tl)}
    window.__timelines["editorial"] = tl;
    tl.seek(0);
  </script>
</template>
"""

    usa_threejs = any(sc.get("motor") == "threejs" for sc in plan.get("escenas", []))
    importmap_tag = (
        '\n    <script type="importmap">{"imports":{"three":"./assets/vendor/three.module.js","three/addons/":"./assets/vendor/addons/"}}</script>'
        if usa_threejs
        else ""
    )

    font_faces_css = generar_font_faces(salida_hf / "assets" / "fonts", incluir_todas_si_falta_dir=False)
    gsap_plugs_dir = salida_hf / "assets" / "vendor" / "gsap_plugins"
    gsap_plug_scripts = ""
    gsap_reg_call = ""
    if gsap_plugs_dir.is_dir():
        elegidos = [
            ("CustomEase.min.js", "CustomEase"),
            ("DrawSVGPlugin.min.js", "DrawSVGPlugin"),
            ("MorphSVGPlugin.min.js", "MorphSVGPlugin"),
            ("MotionPathPlugin.min.js", "MotionPathPlugin"),
            ("SplitText.min.js", "SplitText"),
            ("ScrambleTextPlugin.min.js", "ScrambleTextPlugin"),
            ("TextPlugin.min.js", "TextPlugin"),
        ]
        presentes = [(fn, gn) for fn, gn in elegidos if (gsap_plugs_dir / fn).is_file()]
        if presentes:
            gsap_plug_scripts = "\n" + "\n".join(
                f'    <script src="assets/vendor/gsap_plugins/{fn}"></script>' for fn, _ in presentes
            )
            conds = ",".join(f'(typeof {gn}!=="undefined"?{gn}:null)' for _, gn in presentes)
            gsap_reg_call = f"\n      const _gp=[{conds}].filter(Boolean); if(_gp.length) gsap.registerPlugin(..._gp);"

    index_html = f"""<!doctype html>
<html lang="es">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={width}, height={height}" />
    <script src="assets/vendor/gsap.min.js"></script>{gsap_plug_scripts}{importmap_tag}
    <style>
{font_faces_css}
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body, #root {{ width: {width}px; height: {height}px; overflow: hidden; background: {look_pack["fondo"]}; font-family: {look_pack["fuente_cuerpo"]}; }}
      #root {{ position: relative; }}
      .video-clip {{ position: absolute; inset: 0; width: {width}px; height: {height}px; object-fit: cover; }}
      .scene-host {{ position: absolute; inset: 0; width: {width}px; height: {height}px; }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{dur_total:.6f}" data-width="{width}" data-height="{height}">
{chr(10).join(track0_nodes)}
      <div id="editorial" class="scene-host clip" data-composition-id="editorial" data-composition-src="compositions/editorial.html" data-start="0.00" data-duration="{contenido_dur:.6f}" data-track-index="1" data-track-kind="graphics" data-width="{width}" data-height="{height}" style="z-index:15"></div>
      <div id="subtitulos" class="scene-host clip" data-composition-id="subtitulos" data-composition-src="compositions/subtitulos.html" data-start="0.00" data-duration="{contenido_dur:.6f}" data-track-index="2" data-track-kind="captions" data-width="{width}" data-height="{height}" style="z-index:40"></div>
      {capas(marca, width, height, dur_total, plan.get("inicio_marca", 0))}
      <audio id="audio_master" class="clip" src="{esc(audio_src)}" data-start="0.00" data-duration="{dur_total:.6f}" data-track-index="4"></audio>
    </div>
    <script>{gsap_reg_call}
      const tl = gsap.timeline({{ paused: true }});
      window.__timelines["main"] = tl;
      tl.seek(0);
    </script>
  </body>
</html>
"""

    if not plan.get("subtitulos", True):
        index_html = re.sub(r' +<div id="subtitulos".*', "", index_html)
    if audio_src is None:
        index_html = re.sub(r' +<audio id="audio_master".*', "", index_html)

    print(
        f"[Visual Engine] Plan: {plan_path.name} | Clips/Escenas: {len(track0_nodes)} | "
        f"Overlays puntuales: {len(overlay_html)}"
    )
    if dry_run:
        print("[Visual Engine] Dry-run OK (sin escribir archivos).")
        return

    comp_dir = salida_hf / "compositions"
    comp_dir.mkdir(parents=True, exist_ok=True)

    def actualizar(path: Path, contenido: str) -> None:
        if not path.exists() or path.read_text(encoding="utf-8") != contenido:
            path.write_text(contenido, encoding="utf-8")

    actualizar(salida_hf / "index.html", index_html)
    actualizar(comp_dir / "editorial.html", editorial_html)
    print(f"[Visual Engine] Compilado correctamente en {salida_hf}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Compilador y buscador de componentes visual_engine.")
    parser.add_argument("--buscar", nargs="?", const="", default=None, help="Busca o lista componentes activos en catalogo.json.")
    parser.add_argument("--plan", default=None, help="Ruta a plan_escenas.json.")
    parser.add_argument("--salida", default=None, help="Carpeta destino HyperFrames (ej. proyectos/<p>/hf_video).")
    parser.add_argument("--dry-run", action="store_true", help="Valida y resume sin escribir archivos.")
    args = parser.parse_args()

    if args.buscar is not None:
        buscar_catalogo(args.buscar)
        return
    if not args.plan or not args.salida:
        raise SystemExit("Uso: --buscar <texto>  o  --plan <plan_escenas.json> --salida <hf_dir> [--dry-run]")
    compilar_plan(Path(args.plan).resolve(), Path(args.salida).resolve(), dry_run=args.dry_run)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from registro import anotar, ejecutar

    sys.exit(ejecutar("composicion", main))
