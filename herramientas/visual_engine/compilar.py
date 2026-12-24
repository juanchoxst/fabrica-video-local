"""
Compilador Determinista Visual Engine (JSON -> HyperFrames 0.10.37) — Fábrica de vídeo.

Evita escribir cientos de líneas de HTML/GSAP/SVG desde cero en cada vídeo.
A partir de un `plan_escenas.json` compacto, genera:
  - `compositions/editorial.html` (<template> válido con window.__timelines["editorial"])
  - Sub-composiciones técnicas (`trajectory_comparison`, `object_measurement`)
  - `index.html` completo con IDs estables, audio, subtítulos y marca oficial.

Uso:
  python herramientas/visual_engine/compilar.py --buscar trajectory
  python herramientas/visual_engine/compilar.py --plan proyectos/<p>/plan_escenas.json --salida proyectos/<p>/hf_video --dry-run
  python herramientas/visual_engine/compilar.py --plan proyectos/<p>/plan_escenas.json --salida proyectos/<p>/hf_video
"""

from __future__ import annotations

import argparse, sys, re
import html
import json
from pathlib import Path
from typing import Any

ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0,str(ENGINE_DIR.parent))
from marcas import obtener, capas
from editorial import panel
from documental_pro import CSS_DOCUMENTAL_PRO, render_documental_pro
from narrativa_2d import CSS_NARRATIVA_2D, render_narrativa_2d
from motion_pro import CSS_MOTION_PRO, render_motion_pro
from aroll_efectos import CSS_AROLL_EFECTOS, render_aroll_efecto
from look_packs import css_variables_look_pack, generar_font_faces, obtener_look_pack
CATALOGO_PATH = ENGINE_DIR / "catalogo.json"


def esc(txt: Any) -> str:
    return html.escape(str(txt), quote=True)


def cargar_catalogo() -> dict[str, dict[str, Any]]:
    data = json.loads(CATALOGO_PATH.read_text(encoding="utf-8"))
    return {c["id"]: c for c in data["componentes"]}


def buscar_catalogo(termino: str, incluir_legado: bool = False) -> None:
    data = json.loads(CATALOGO_PATH.read_text(encoding="utf-8"))
    q = termino.lower().strip()
    matches = [
        c
        for c in data["componentes"]
        if (incluir_legado or not c.get("legado"))
        and (
            not q
            or q in c["id"].lower()
            or q in c["categoria"].lower()
            or q in c["motor"].lower()
            or q in json.dumps(c["parametros"], ensure_ascii=False).lower()
        )
    ]
    print(f"=== VISUAL ENGINE CATÁLOGO ({len(matches)} resultado(s)) ===")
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


def render_overlay_item(idx: int, item: dict[str, Any], catalogo: dict[str, dict[str, Any]], *, horizontal: bool = False, look_pack: dict[str, Any] | None = None) -> tuple[str, str, str]:
    """Devuelve (html_snippet, init_js, timeline_js) para una capa dentro de editorial.html."""
    cid = item["componente"]
    if cid not in catalogo:
        raise ValueError(f"Componente desconocido '{cid}' en visual_engine/catalogo.json")
    p = _merge_params(catalogo[cid], item.get("params"))
    dom_id = f"ve_{idx:02d}_{item.get('id', cid)}"
    start = float(item["start"])
    dur = float(item.get("duration", catalogo[cid]["duracion_default"]))
    end = round(start + dur, 3)

    if catalogo[cid]["categoria"]=="editorial":
        return panel(cid,p,dom_id,start,dur,horizontal=horizontal)
    if catalogo[cid]["categoria"]=="documental_pro":
        return render_documental_pro(cid,p,dom_id,start,dur,horizontal=horizontal,look_pack=look_pack)
    if catalogo[cid]["categoria"]=="narrativa_2d":
        return render_narrativa_2d(cid,p,dom_id,start,dur,horizontal=horizontal,look_pack=look_pack)
    if catalogo[cid]["categoria"]=="motion_pro":
        return render_motion_pro(cid,p,dom_id,start,dur,horizontal=horizontal,look_pack=look_pack)
    if catalogo[cid]["categoria"]=="aroll_efectos":
        return render_aroll_efecto(cid,p,dom_id,start,dur,horizontal=horizontal,look_pack=look_pack)
    if cid == "dramatic_counter":
        markup = (
            f'<div class="ve-layer ve-center-dark" id="{dom_id}" style="background:rgba(3,6,12,{p["fondo_opacidad"]});">'
            f'<div class="ve-big-num" style="color:{esc(p["color"])};">{esc(p["valor"])}</div>'
            f'<div class="ve-big-sub">{esc(p["subtitulo"])}</div></div>'
        )
        tl = (
            f'tl.fromTo("#{dom_id}", {{ opacity: 0, scale: 0.94, y: 18 }}, {{ opacity: 1, scale: 1, y: 0, duration: 0.32, ease: "power3.out" }}, {start:.3f})'
            f'.to("#{dom_id}", {{ opacity: 0, y: -10, duration: 0.20, ease: "power2.in" }}, {max(start, end - 0.20):.3f});'
        )
        return markup, "", tl

    if cid == "historical_date":
        markup = (
            f'<div class="ve-layer" id="{dom_id}"><div class="ve-top-safe">'
            f'<div class="ve-tag" style="background:{esc(p["color_tag"])};">{esc(p["etiqueta"])}</div>'
            f'<div class="ve-h1">{esc(p["titulo"])}</div></div></div>'
        )
        tl = (
            f'tl.fromTo("#{dom_id}", {{ opacity: 0, y: 20 }}, {{ opacity: 1, y: 0, duration: 0.34, ease: "power3.out" }}, {start:.3f})'
            f'.to("#{dom_id}", {{ opacity: 0, y: -8, duration: 0.22, ease: "power2.in" }}, {max(start, end - 0.22):.3f});'
        )
        return markup, "", tl

    if cid == "callout_metric":
        markup = (
            f'<div class="ve-layer" id="{dom_id}"><div class="ve-top-safe">'
            f'<div class="ve-h1">{esc(p["titulo"])}</div>'
            f'<div class="ve-sub-accent" style="color:{esc(p["color_acento"])};">{esc(p["subtitulo"])}</div></div></div>'
        )
        tl = (
            f'tl.fromTo("#{dom_id}", {{ opacity: 0, y: 20 }}, {{ opacity: 1, y: 0, duration: 0.34, ease: "power3.out" }}, {start:.3f})'
            f'.to("#{dom_id}", {{ opacity: 0, y: -8, duration: 0.22, ease: "power2.in" }}, {max(start, end - 0.22):.3f});'
        )
        return markup, "", tl

    if cid == "archive_photo_card":
        pos_css = "top:225px;left:64px;" if p.get("posicion") == "top-left" else "top:225px;right:136px;"
        markup = (
            f'<div class="ve-layer" id="{dom_id}"><div class="ve-photo-card" style="{pos_css}width:{int(p["ancho"])}px;">'
            f'<img src="{esc(p["imagen"])}" alt="Archivo"/><div class="ve-photo-credit">{esc(p["credito"])}</div></div></div>'
        )
        tl = (
            f'tl.fromTo("#{dom_id}", {{ opacity: 0, y: 20 }}, {{ opacity: 1, y: 0, duration: 0.34, ease: "power3.out" }}, {start:.3f})'
            f'.to("#{dom_id}", {{ opacity: 0, y: -8, duration: 0.22, ease: "power2.in" }}, {max(start, end - 0.22):.3f});'
        )
        return markup, "", tl

    if cid == "archive_photo_full":
        img_id = f"{dom_id}_img"
        markup = (
            f'<div class="ve-layer ve-photo-full" id="{dom_id}">'
            f'<img id="{img_id}" src="{esc(p["imagen"])}" alt="Archivo"/>'
            f'<div class="ve-scrim"></div><div class="ve-full-credit">{esc(p["credito"])}</div></div>'
        )
        init = f'gsap.set("#{img_id}", {{ scale: {float(p["zoom_inicio"]):.3f} }});'
        tl = (
            f'tl.to("#{dom_id}", {{ opacity: 1, duration: 0.18 }}, {start:.3f})'
            f'.to("#{img_id}", {{ scale: {float(p["zoom_fin"]):.3f}, duration: {dur:.3f}, ease: "sine.inOut" }}, {start:.3f})'
            f'.to("#{dom_id}", {{ opacity: 0, duration: 0.15 }}, {max(start, end - 0.15):.3f});'
        )
        return markup, init, tl

    if cid == "radio_communication":
        bars = "".join(
            f'<rect x="{20 + i*26}" y="{42 - (i%4)*8}" width="14" height="{18 + (i%4)*16}" rx="4" fill="{esc(p["color"])}"/>'
            for i in range(18)
        )
        markup = (
            f'<div class="ve-layer" id="{dom_id}"><div class="ve-radio-box">'
            f'<div class="ve-radio-hdr" style="color:{esc(p["color"])};">{esc(p["emisor"])}</div>'
            f'<svg viewBox="0 0 520 84" width="520" height="84">{bars}</svg>'
            f'<div class="ve-radio-msg">{esc(p["mensaje"])}</div></div></div>'
        )
        tl = f'tl.to("#{dom_id}", {{ opacity: 1, duration: 0.20 }}, {start:.3f}).to("#{dom_id}", {{ opacity: 0, duration: 0.20 }}, {max(start, end - 0.20):.3f});'
        return markup, "", tl

    if cid == "route_overlay":
        arc_id = f"{dom_id}_arc"
        o, d = p["origen"], p["destino"]
        markup = (
            f'<div class="ve-layer" id="{dom_id}"><svg viewBox="0 0 1080 1920" width="100%" height="100%" style="position:absolute;inset:0;">'
            f'<g transform="{esc(p["transform"])}">'
            f'<path id="{arc_id}" d="{esc(p["path_d"])}" fill="none" stroke="#FACC15" stroke-width="5" stroke-dasharray="12 8" stroke-linecap="round"/>'
            f'<circle cx="{o["x"]}" cy="{o["y"]}" r="8" fill="#38BDF8" stroke="#FFFFFF" stroke-width="2"/>'
            f'<circle cx="{d["x"]}" cy="{d["y"]}" r="9" fill="#EF4444" stroke="#FFFFFF" stroke-width="2"/></g>'
            f'<rect x="610" y="255" width="320" height="48" rx="8" fill="rgba(8,12,22,0.88)" stroke="#FACC15" stroke-width="2"/>'
            f'<text x="630" y="289" fill="#FACC15" font-family="JV_Montserrat" font-size="28" font-weight="900">{esc(p["etiqueta_ruta"])}</text>'
            f'<text x="{o["lx"]}" y="{o["ly"]}" fill="#BAE6FD" font-family="JV_Oswald" font-size="36" font-weight="700">{esc(o["label"])}</text>'
            f'<text x="{d["lx"]}" y="{d["ly"]}" fill="#FECACA" font-family="JV_Oswald" font-size="36" font-weight="700">{esc(d["label"])}</text>'
            f'</svg></div>'
        )
        init = f'const _{arc_id}=document.getElementById("{arc_id}"); const _{arc_id}_l=_{arc_id}.getTotalLength(); gsap.set(_{arc_id}, {{ strokeDasharray: _{arc_id}_l, strokeDashoffset: _{arc_id}_l }});'
        tl = (
            f'tl.to("#{dom_id}", {{ opacity: 1, duration: 0.22 }}, {start:.3f})'
            f'.to(_{arc_id}, {{ strokeDashoffset: 0, duration: {min(2.4, dur*0.6):.3f}, ease: "power2.inOut" }}, {start + 0.2:.3f})'
            f'.to("#{dom_id}", {{ opacity: 0, duration: 0.22 }}, {max(start, end - 0.22):.3f});'
        )
        return markup, init, tl

    if cid == "distance_marker":
        p1, p2 = p["p1"], p["p2"]
        markup = (
            f'<div class="ve-layer" id="{dom_id}"><svg viewBox="0 0 1080 1920" width="100%" height="100%" style="position:absolute;inset:0;">'
            f'<g transform="{esc(p["transform"])}">'
            f'<circle cx="{p2["x"]}" cy="{p2["y"]}" r="10" fill="#38BDF8" stroke="#FFFFFF" stroke-width="2.5"/>'
            f'<circle cx="{p1["x"]}" cy="{p1["y"]}" r="10" fill="#EF4444" stroke="#FFFFFF" stroke-width="2.5"/>'
            f'<line x1="{p1["x"]}" y1="{p1["y"]}" x2="{p2["x"]}" y2="{p2["y"]}" stroke="#FACC15" stroke-width="4" stroke-dasharray="10 6"/></g>'
            f'<rect x="64" y="220" width="420" height="58" rx="10" fill="rgba(127,29,29,0.92)" stroke="#EF4444" stroke-width="2"/>'
            f'<text x="86" y="260" fill="#FFFFFF" font-family="JV_Oswald" font-size="38" font-weight="700">{esc(p["badge_superior"])}</text>'
            f'<rect x="610" y="1145" width="315" height="54" rx="10" fill="rgba(12,74,110,0.92)" stroke="#38BDF8" stroke-width="2"/>'
            f'<text x="632" y="1183" fill="#FFFFFF" font-family="JV_Oswald" font-size="36" font-weight="700">{esc(p["badge_inferior"])}</text>'
            f'</svg></div>'
        )
        tl = f'tl.to("#{dom_id}", {{ opacity: 1, duration: 0.20 }}, {start:.3f}).to("#{dom_id}", {{ opacity: 0, duration: 0.20 }}, {max(start, end - 0.20):.3f});'
        return markup, "", tl

    if cid == "blackout":
        markup = f'<div class="ve-layer" id="{dom_id}" style="background:#000000;"></div>'
        fi, fo = float(p["fade_in"]), float(p["fade_out"])
        tl = f'tl.to("#{dom_id}", {{ opacity: 1, duration: {fi:.3f} }}, {start:.3f}).to("#{dom_id}", {{ opacity: 0, duration: {fo:.3f} }}, {end:.3f});'
        return markup, "", tl

    if cid == "memorial_plate":
        markup = (
            f'<div class="ve-layer ve-memorial" id="{dom_id}">'
            f'<div class="ve-mem-bar"></div>'
            f'<div class="ve-mem-title">{esc(p["linea_1"])}<br>{esc(p["linea_2"])}</div>'
            f'<div class="ve-mem-date">{esc(p["fecha"])}</div></div>'
        )
        tl = f'tl.to("#{dom_id}", {{ opacity: 1, duration: 0.55 }}, {start:.3f}).to("#{dom_id}", {{ opacity: 0, duration: 0.35 }}, {max(start, end - 0.35):.3f});'
        return markup, "", tl

    raise ValueError(f"Componente '{cid}' se compila como sub-composición dedicada, no como overlay.")


def generar_subcomp_tecnica(comp_id: str, item: dict[str, Any], catalogo: dict[str, dict[str, Any]]) -> str:
    cid = item["componente"]
    p = _merge_params(catalogo[cid], item.get("params"))
    if cid == "object_measurement":
        return f"""<template>
  <style>
    #root {{ position:relative; width:1080px; height:1920px; overflow:hidden; background:#060B14; color:#F8FAFC; font-family:"JV_Montserrat",sans-serif; }}
    .om-hdr {{ position:absolute; top:200px; left:64px; width:880px; }}
    .om-title {{ font-family:"JV_Oswald",sans-serif; font-size:66px; color:#FFF; }}
    .om-note {{ margin-top:8px; font-size:28px; font-weight:700; color:#94A3B8; }}
    .om-stage {{ position:absolute; top:380px; left:64px; width:880px; height:760px; background:rgba(11,18,32,0.92); border:2px solid rgba(56,189,248,0.25); border-radius:18px; }}
  </style>
  <div id="root" data-composition-id="{esc(comp_id)}" data-width="1080" data-height="1920">
    <div class="om-hdr"><div class="om-title">{esc(p["titulo"])}</div><div class="om-note">{esc(p["nota"])}</div></div>
    <div class="om-stage">
      <svg viewBox="0 0 880 760" width="880" height="760">
        <line x1="60" y1="670" x2="820" y2="670" stroke="#475569" stroke-width="5"/>
        <rect id="om_bar" x="380" y="130" width="120" height="540" fill="#EF4444" rx="8"/>
        <text x="530" y="420" fill="#FACC15" font-family="JV_Oswald" font-size="92" font-weight="700">{esc(p["altura"])} {esc(p["unidad"]).upper()}</text>
        <text x="80" y="728" fill="#CBD5E1" font-family="JV_Montserrat" font-size="30" font-weight="700">{esc(p["referencia"])}</text>
      </svg>
    </div>
  </div>
  <script>
    gsap.set("#om_bar", {{ scaleY: 0, transformOrigin: "50% 100%" }});
    const tl = gsap.timeline({{ paused: true }});
    tl.to("#om_bar", {{ scaleY: 1, duration: 1.2, ease: "power3.out" }}, 0.15);
    window.__timelines["{esc(comp_id)}"] = tl;
    tl.seek(0);
  </script>
</template>
"""
    # trajectory_comparison
    return f"""<template>
  <style>
    #root {{ position:relative; width:1080px; height:1920px; overflow:hidden; background:#060B14; color:#F8FAFC; font-family:"JV_Montserrat",sans-serif; }}
    .dp-hdr {{ position:absolute; top:195px; left:64px; width:880px; }}
    .dp-k {{ font-size:28px; font-weight:700; letter-spacing:3px; color:#38BDF8; }}
    .dp-t {{ font-family:"JV_Oswald",sans-serif; font-size:66px; color:#FFF; margin-top:8px; }}
    .dp-n {{ font-size:28px; font-weight:700; color:#94A3B8; margin-top:8px; }}
    .dp-box {{ position:absolute; top:385px; left:64px; width:880px; height:610px; background:rgba(11,18,32,0.92); border:2px solid rgba(56,189,248,0.25); border-radius:18px; padding:20px; }}
    .dp-card {{ position:absolute; top:1020px; left:64px; width:880px; background:rgba(15,23,42,0.96); border-left:8px solid #EF4444; border-radius:14px; padding:24px 30px; }}
    .dp-m {{ font-family:"JV_Oswald",sans-serif; font-size:46px; color:#FFF; }}
    .dp-s {{ margin-top:8px; font-size:28px; font-weight:700; color:#CBD5E1; }}
    .dp-f {{ margin-top:8px; font-size:28px; font-weight:700; color:#64748B; }}
  </style>
  <div id="root" data-composition-id="{esc(comp_id)}" data-width="1080" data-height="1920">
    <div class="dp-hdr"><div class="dp-k">{esc(p["kicker"])}</div><div class="dp-t">{esc(p["titulo"])}</div><div class="dp-n">{esc(p["nota_escala"])}</div></div>
    <div class="dp-box">
      <svg viewBox="0 0 840 570" width="840" height="570">
        <rect x="20" y="485" width="800" height="65" fill="#0F172A" rx="6"/>
        <line x1="20" y1="485" x2="820" y2="485" stroke="#475569" stroke-width="4"/>
        <rect x="650" y="478" width="160" height="14" fill="#E2E8F0" rx="3"/>
        <text x="645" y="535" fill="#E2E8F0" font-family="JV_Oswald" font-size="30" font-weight="700">{esc(p["destino"])}</text>
        <line x1="400" y1="485" x2="400" y2="320" stroke="#EF4444" stroke-width="8"/>
        <circle cx="400" cy="316" r="12" fill="#EF4444"/>
        <text x="424" y="328" fill="#F87171" font-family="JV_Oswald" font-size="34" font-weight="700">{esc(p["etiqueta_obstaculo"])}</text>
        <path id="tc_safe" d="M 40 70 L 670 478" fill="none" stroke="#38BDF8" stroke-width="7" stroke-dasharray="16 12"/>
        <path id="tc_real" d="M 40 205 Q 240 275 400 335" fill="none" stroke="#EF4444" stroke-width="9"/>
        <rect x="462" y="388" width="136" height="42" rx="8" fill="#1E293B" stroke="#FACC15" stroke-width="2"/>
        <text x="480" y="420" fill="#FACC15" font-family="JV_Oswald" font-size="32" font-weight="700">{esc(p["distancia"])}</text>
      </svg>
    </div>
    <div class="dp-card"><div class="dp-m">{esc(p["resumen_principal"])}</div><div class="dp-s">{esc(p["resumen_sub"])}</div><div class="dp-f">{esc(p["fuente"])}</div></div>
  </div>
  <script>
    const s=document.getElementById("tc_safe"), r=document.getElementById("tc_real");
    const ls=s.getTotalLength(), lr=r.getTotalLength();
    gsap.set(s, {{ strokeDasharray: ls, strokeDashoffset: ls }});
    gsap.set(r, {{ strokeDasharray: lr, strokeDashoffset: lr }});
    const tl = gsap.timeline({{ paused: true }});
    tl.to(s, {{ strokeDashoffset: 0, duration: 1.8, ease: "power2.inOut" }}, 0.4)
      .to(r, {{ strokeDashoffset: 0, duration: 1.8, ease: "power2.inOut" }}, 1.8);
    window.__timelines["{esc(comp_id)}"] = tl;
    tl.seek(0);
  </script>
</template>
"""


def compilar_plan(plan_path: Path, salida_hf: Path, dry_run: bool = False) -> None:
    catalogo = cargar_catalogo()
    from revision_plan import analizar, cargar_plan
    plan = cargar_plan(plan_path)
    if not plan.get("escenas"): raise ValueError("Plan vacío")
    ficha=analizar(plan)
    if __name__=="__main__" and not dry_run:
        from registro import anotar
        anotar(**ficha)
    dur_total = float(plan["duracion_total"])
    width = int(plan.get("width", 1080))
    height = int(plan.get("height", 1920))
    audio_src = plan.get("audio", "assets/audio_master.wav")
    look_pack = obtener_look_pack(plan.get("look_pack"))
    marca = obtener(plan.get("marca", "ninguna"))
    outro_dur = marca.get("segundos",0)
    ids=set()
    contenido_dur = round(max(0.0, dur_total - outro_dur), 3)

    track0_nodes: list[str] = []
    overlay_html: list[str] = []
    overlay_init: list[str] = []
    overlay_tl: list[str] = []
    subcomps_a_escribir: dict[str, str] = {}

    for idx, sc in enumerate(plan.get("escenas", []), start=1):
        sid = sc.get("id", f"S{idx:02d}")
        if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*",sid) or sid.lower() in ids: raise ValueError(f"ID inválido o duplicado: {sid}")
        ids.add(sid.lower())
        sc = {**sc, "params": dict(sc.get("params", {}))}
        if catalogo.get(sc.get("componente"),{}).get("categoria")=="editorial":
            sc["params"].setdefault("paleta",plan.get("paleta", look_pack.get("paleta_editorial", "oceano")))
        motor = sc.get("motor", "visual_engine")
        start = float(sc["start"])
        dur = float(sc["duration"])
        if not (0<=start<start+dur<=contenido_dur+0.001): raise ValueError(f"Tiempo fuera del programa: {sid}")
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
        if motor in ("threejs", "custom") or (sc.get("src", "").lower().endswith(".html") and motor in ("threejs", "svg", "visual_engine", "custom")):
            comp_src = sc["src"]
            comp_id = sid
            posible_html = salida_hf / comp_src
            if posible_html.is_file():
                m_cid = re.search(r'data-composition-id="([^"]+)"', posible_html.read_text(encoding="utf-8-sig", errors="ignore"))
                if m_cid:
                    comp_id = m_cid.group(1)
            track0_nodes.append(
                f'      <div id="{esc(sid)}" class="scene-host clip" data-composition-id="{esc(comp_id)}" '
                f'data-composition-src="{esc(comp_src)}" data-start="{start:.6f}" data-duration="{dur:.6f}" '
                f'data-track-index="0" data-track-kind="graphics" data-width="{width}" data-height="{height}" style="z-index:2"></div>'
            )
        elif motor in ("blender", "cel3d", "mapa", "video"):
            track0_nodes.append(
                f'      <video id="{esc(sid)}" class="clip video-clip" src="{esc(sc["src"])}" '
                f'muted playsinline data-start="{start:.6f}" data-duration="{dur:.6f}" data-track-index="0" style="z-index:1"></video>'
            )
        elif sc.get("componente") in ("trajectory_comparison", "object_measurement"):
            comp_id = f"tech_{sid.lower()}"
            fname = f"{comp_id}.html"
            subcomps_a_escribir[fname] = generar_subcomp_tecnica(comp_id, sc, catalogo)
            track0_nodes.append(
                f'      <div id="{esc(comp_id)}" class="scene-host clip" data-composition-id="{esc(comp_id)}" '
                f'data-composition-src="compositions/{fname}" data-start="{start:.6f}" data-duration="{dur:.6f}" '
                f'data-track-index="0" data-track-kind="graphics" data-width="{width}" data-height="{height}" style="z-index:2"></div>'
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
    .ve-center-dark {{ display:flex; flex-direction:column; align-items:center; justify-content:center; padding-bottom:240px; }}
    .ve-big-num {{ font-family:"JV_Oswald",sans-serif; font-size:168px; line-height:0.95; letter-spacing:2px; }}
    .ve-big-sub {{ margin-top:16px; font-size:38px; font-weight:900; letter-spacing:4px; color:#E2E8F0; text-transform:uppercase; }}
    .ve-top-safe {{ position:absolute; top:215px; left:64px; right:136px; background:linear-gradient(90deg, rgba(6,10,18,0.78) 0%, rgba(6,10,18,0.42) 72%, rgba(6,10,18,0) 100%); padding:14px 20px; border-radius:10px; }}
    .ve-tag {{ display:inline-block; color:#FFF; font-size:28px; font-weight:900; padding:8px 18px; border-radius:6px; letter-spacing:2px; }}
    .ve-h1 {{ margin-top:12px; font-family:"JV_Oswald",sans-serif; font-size:74px; line-height:1.02; color:#FFF; text-shadow:0 4px 20px rgba(0,0,0,0.9); }}
    .ve-sub-accent {{ margin-top:8px; font-size:30px; font-weight:900; letter-spacing:1px; text-shadow:0 2px 10px rgba(0,0,0,0.9); }}
    .ve-photo-card {{ position:absolute; background:rgba(8,12,22,0.94); border:2px solid rgba(255,255,255,0.22); border-radius:12px; overflow:hidden; }}
    .ve-photo-card img {{ width:100%; height:290px; object-fit:cover; display:block; }}
    .ve-photo-credit {{ padding:10px 14px; font-size:28px; font-weight:700; color:#CBD5E1; line-height:1.2; }}
    .ve-photo-full {{ background:#05080F; }}
    .ve-photo-full img {{ position:absolute; inset:0; width:100%; height:100%; object-fit:cover; opacity:0.92; }}
    .ve-scrim {{ position:absolute; inset:0; background:linear-gradient(180deg, rgba(0,0,0,0.65) 0%, rgba(0,0,0,0.15) 45%, rgba(0,0,0,0.85) 100%); }}
    .ve-full-credit {{ position:absolute; top:215px; left:64px; background:rgba(6,10,18,0.86); padding:10px 18px; border-radius:8px; border-left:5px solid #FACC15; font-size:28px; font-weight:700; color:#F8FAFC; }}
    .ve-radio-box {{ position:absolute; top:250px; left:64px; width:640px; background:rgba(6,12,22,0.92); border:2px solid rgba(34,197,94,0.45); border-radius:14px; padding:20px 24px; }}
    .ve-radio-hdr {{ font-size:28px; font-weight:900; letter-spacing:2px; margin-bottom:10px; }}
    .ve-radio-msg {{ margin-top:10px; font-size:28px; font-weight:700; color:#E2E8F0; }}
    .ve-memorial {{ display:flex; flex-direction:column; align-items:center; justify-content:center; padding:0 84px 320px 84px; text-align:center; background:linear-gradient(180deg, rgba(4,7,14,0.55) 0%, rgba(4,7,14,0.82) 100%); }}
    .ve-mem-bar {{ width:120px; height:4px; background:#FACC15; margin-bottom:28px; }}
    .ve-mem-title {{ font-family:"JV_Oswald",sans-serif; font-size:56px; line-height:1.15; color:#F8FAFC; letter-spacing:1px; }}
    .ve-mem-date {{ margin-top:22px; font-size:30px; font-weight:700; color:#94A3B8; letter-spacing:2px; }}
{CSS_DOCUMENTAL_PRO}
{CSS_NARRATIVA_2D}
{CSS_MOTION_PRO}
{CSS_AROLL_EFECTOS}
  </style>
  <div id="root" data-composition-id="editorial" data-width="{width}" data-height="{height}">
{chr(10).join(overlay_html)}
    <div class="dp-grain"></div>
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
      {capas(marca,width,height,dur_total,plan.get("inicio_marca",0))}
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
        index_html = re.sub(r' +<div id="subtitulos".*', '', index_html)
    if audio_src is None:
        index_html = re.sub(r' +<audio id="audio_master".*', '', index_html)
    if width>height:
        editorial_html=editorial_html.replace("</style>", """.ve-top-safe{left:7%;top:12%;right:12%}
        .ve-h1{font-size:114px}.ve-tag{font-size:42px}.ve-photo-credit,.ve-full-credit{font-size:17px;opacity:0.62;bottom:20px;right:24px;left:auto}
        .ve-radio-box{left:7%;width:1120px}.ve-radio-msg,.ve-radio-hdr{font-size:48px}
        .ve-mem-title{font-size:94px}.ve-mem-date{font-size:54px}</style>""")
        for name,body in subcomps_a_escribir.items():
            body=body.replace('data-width="1080" data-height="1920"', f'data-width="{width}" data-height="{height}"')
            body=body.replace('</style>', f'#root {{ margin:auto; transform-origin:top center; transform:scale({height/1920}); }}</style>')
            subcomps_a_escribir[name]=body
    print(
        f"[Visual Engine] Plan: {plan_path.name} | Videos/Diagramas: {len(track0_nodes)} | "
        f"Overlays 2D/SVG: {len(overlay_html)} | Subcomps técnicas: {len(subcomps_a_escribir)}"
    )
    if dry_run:
        print("[Visual Engine] Dry-run OK (sin escribir archivos).")
        return

    comp_dir = salida_hf / "compositions"
    comp_dir.mkdir(parents=True, exist_ok=True)
    def actualizar(path,contenido):
        if not path.exists() or path.read_text(encoding="utf-8")!=contenido:
            path.write_text(contenido, encoding="utf-8")
    actualizar(salida_hf / "index.html",index_html)
    actualizar(comp_dir / "editorial.html",editorial_html)
    for fname, body in subcomps_a_escribir.items():
        actualizar(comp_dir / fname,body)
    print(f"[Visual Engine] Compilado correctamente en {salida_hf}")


def main():
    parser = argparse.ArgumentParser(description="Compilador y buscador de componentes visual_engine.")
    parser.add_argument("--buscar", nargs="?", const="", default=None, help="Busca o lista componentes activos en catalogo.json.")
    parser.add_argument("--incluir-legado", action="store_true", help="Incluye componentes legados al usar --buscar.")
    parser.add_argument("--plan", default=None, help="Ruta a plan_escenas.json.")
    parser.add_argument("--salida", default=None, help="Carpeta destino HyperFrames (ej. proyectos/<p>/hf_video).")
    parser.add_argument("--dry-run", action="store_true", help="Valida y resume sin escribir archivos.")
    args = parser.parse_args()

    if args.buscar is not None:
        buscar_catalogo(args.buscar, incluir_legado=args.incluir_legado)
        return
    if not args.plan or not args.salida:
        raise SystemExit("Uso: --buscar <texto>  o  --plan <plan_escenas.json> --salida <hf_dir> [--dry-run]")
    compilar_plan(Path(args.plan).resolve(), Path(args.salida).resolve(), dry_run=args.dry_run)


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from registro import ejecutar, anotar
    sys.exit(ejecutar("composicion",main))
