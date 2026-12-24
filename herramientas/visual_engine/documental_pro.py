"""Componentes documentales y narrativos cinematográficos 2.5D/archivo para HyperFrames Pro.

Diseñados para eliminar el aspecto de diapositivas planas: siempre anclan la narración
en evidencia visual real (fotos con paralaje 2.5D, documentos resaltados tipo prensa,
comparaciones visuales reales, datos sobre fotografía, cronologías vectoriales,
notas manuscritas con flecha SVG, fichas de expediente y cortinillas de chicote).

Reglas técnicas:
- 0 filter: drop-shadow() (GPU rápida en Chromium/HyperFrames).
- Animaciones puramente deterministas y seek-safe vía GSAP.
- Adaptación real a 9:16 (respetando zona segura y subtítulos en top: 1288px) y 16:9.
- Conectado a Look Packs (variables CSS --lp-*) y transiciones dinámicas.
"""

from __future__ import annotations

from typing import Any

from _comun import _color, _esc
from look_packs import animar_transicion, obtener_look_pack


def render_documental_pro(
    cid: str,
    p: dict[str, Any],
    dom_id: str,
    start: float,
    dur: float,
    *,
    horizontal: bool = False,
    look_pack: dict[str, Any] | None = None,
) -> tuple[str, str, str]:
    """Devuelve (markup_html, init_js, timeline_js) para componentes documental_pro."""
    pack = look_pack or obtener_look_pack("prensa_archivo")
    acento = _color(p.get("acento") or pack["acento"], pack["acento"])
    transicion = str(p.get("transicion") or pack["transicion"]).strip().lower()
    ent_tl, sal_tl = animar_transicion(dom_id, start, dur, transicion)

    # 1. FOTO 2.5D — Paralaje real con fondo fotográfico + sujeto recortado opcional + nota manuscrita
    if cid == "foto_25d":
        fondo = _esc(p["fondo"])
        sujeto = str(p.get("sujeto") or "").strip()
        credito = _esc(p["credito"])
        etiqueta = str(p.get("etiqueta") or "").strip()
        titular = str(p.get("titular") or "").strip()
        nota_margen = str(p.get("nota_margen") or "").strip()
        direccion = str(p.get("direccion") or "acercar").strip().lower()

        bg_id = f"{dom_id}_bg"
        fg_id = f"{dom_id}_fg"
        hdr_id = f"{dom_id}_hdr"
        nota_id = f"{dom_id}_nota"

        if direccion == "pan_izq":
            bg_from, bg_to = "{scale:1.14,x:24}", "{scale:1.18,x:-24}"
            fg_from, fg_to = "{scale:1.02,x:-18,y:8}", "{scale:1.10,x:28,y:-4}"
        elif direccion == "pan_der":
            bg_from, bg_to = "{scale:1.14,x:-24}", "{scale:1.18,x:24}"
            fg_from, fg_to = "{scale:1.02,x:18,y:8}", "{scale:1.10,x:-28,y:-4}"
        elif direccion == "dolly_out":
            bg_from, bg_to = "{scale:1.18,x:8,y:-6}", "{scale:1.05,x:-8,y:6}"
            fg_from, fg_to = "{scale:1.14,x:-12,y:-8}", "{scale:1.00,x:12,y:12}"
        elif direccion == "orbita":
            bg_from, bg_to = "{scale:1.13,x:-20,rotation:-0.6}", "{scale:1.19,x:20,rotation:0.6}"
            fg_from, fg_to = "{scale:1.02,x:22,y:10}", "{scale:1.12,x:-24,y:-6}"
        else:
            bg_from, bg_to = "{scale:1.06,x:-10,y:6}", "{scale:1.14,x:10,y:-6}"
            fg_from, fg_to = "{scale:1.00,x:14,y:16}", "{scale:1.13,x:-18,y:-8}"

        fg_html = (
            f'<img id="{fg_id}" class="dp-25d-fg {"dp-fg-h" if horizontal else "dp-fg-v"}" src="{_esc(sujeto)}" alt="" />'
            if sujeto
            else ""
        )
        hdr_inner = ""
        if etiqueta:
            hdr_inner += f'<div class="dp-kicker" style="border-color:{acento};color:{acento};">{_esc(etiqueta)}</div>'
        if titular:
            hdr_inner += f'<div class="dp-headline">{_esc(titular)}</div>'
        hdr_html = (
            f'<div id="{hdr_id}" class="dp-25d-hdr {"dp-h" if horizontal else "dp-v"}">{hdr_inner}</div>'
            if hdr_inner
            else ""
        )
        nota_html = (
            f'<div id="{nota_id}" class="dp-margin-note {"dp-mn-h" if horizontal else "dp-mn-v"}" style="color:{acento};">{_esc(nota_margen)}</div>'
            if nota_margen
            else ""
        )

        markup = (
            f'<div class="ve-layer dp-stage" id="{dom_id}">'
            f'<img id="{bg_id}" class="dp-25d-bg" src="{fondo}" alt="" />'
            f'<div class="dp-atmo-glow" style="background:radial-gradient(ellipse at 50% 32%, {acento}28 0%, rgba(5,10,18,0) 62%);"></div>'
            f"{fg_html}"
            f'<div class="dp-cine-scrim"></div>'
            f"{hdr_html}"
            f"{nota_html}"
            f'<div class="dp-credit-pill {"dp-credit-h" if horizontal else "dp-credit-v"}" style="border-left-color:{acento};">{credito}</div>'
            f"</div>"
        )
        tl_parts = [
            ent_tl,
            f'.fromTo("#{bg_id}",{bg_from},{{{bg_to[1:-1]},duration:{dur:.3f},ease:"sine.inOut"}},{start:.3f})',
        ]
        if sujeto:
            tl_parts.append(
                f'.fromTo("#{fg_id}",{fg_from},{{{fg_to[1:-1]},duration:{dur:.3f},ease:"sine.inOut"}},{start:.3f})'
            )
        if hdr_inner:
            tl_parts.append(
                f'.from("#{hdr_id}",{{opacity:0,y:22,duration:{min(0.42, dur * 0.25):.3f},ease:"power3.out"}},{start + 0.08:.3f})'
            )
        if nota_margen:
            tl_parts.append(
                f'.from("#{nota_id}",{{opacity:0,y:12,rotation:-3,duration:{min(0.45, dur * 0.22):.3f},ease:"power2.out"}},{start + 0.24:.3f})'
            )
        tl_parts.append(sal_tl)
        return markup, "", "".join(tl_parts)

    # 2. DOCUMENTO RESALTADO — Recorte de archivo/prensa con marcador animado estilo documental
    if cid == "documento_resaltado":
        fuente = _esc(p["fuente"])
        frase = _esc(p["frase_clave"])
        antes = _esc(p.get("extracto_antes") or "")
        despues = _esc(p.get("extracto_despues") or "")
        fecha = _esc(p.get("fecha") or "")
        img_bg = str(p.get("imagen_fondo") or "").strip()
        color_mark = _color(p.get("color_resaltado") or pack["resaltado"], pack["resaltado"])

        card_id = f"{dom_id}_card"
        hl_id = f"{dom_id}_hl"
        bg_node = (
            f'<img class="dp-doc-bgimg" src="{_esc(img_bg)}" alt="" />'
            if img_bg
            else '<div class="dp-doc-desk"></div>'
        )
        meta_row = (
            f'<div class="dp-doc-meta"><span>{fuente}</span>'
            + (f'<span>{fecha}</span>' if fecha else "")
            + "</div>"
        )
        cuerpo_doc = (
            (f'<span class="dp-doc-muted">{antes} </span>' if antes else "")
            + f'<span id="{hl_id}" class="dp-hl-inline" style="background-image:linear-gradient(90deg,{color_mark},{color_mark});">{frase}</span>'
            + (f'<span class="dp-doc-muted"> {despues}</span>' if despues else "")
        )
        markup = (
            f'<div class="ve-layer dp-stage dp-doc-stage" id="{dom_id}">'
            f"{bg_node}"
            f'<div class="dp-doc-vignette"></div>'
            f'<div id="{card_id}" class="dp-paper {"dp-paper-h" if horizontal else "dp-paper-v"}">'
            f"{meta_row}"
            f'<div class="dp-doc-rule"></div>'
            f'<div class="dp-doc-body">{cuerpo_doc}</div>'
            f"</div></div>"
        )
        t_hl = round(start + min(0.45, dur * 0.18), 3)
        dur_hl = round(min(0.85, max(0.35, dur * 0.32)), 3)
        tl = (
            ent_tl
            + f'.fromTo("#{card_id}",{{scale:0.94,y:26,rotation:-1.2}},{{scale:1.03,y:-6,rotation:0.35,duration:{dur:.3f},ease:"power1.out"}},{start:.3f})'
            + f'.fromTo("#{hl_id}",{{backgroundSize:"0% 88%"}},{{backgroundSize:"100% 88%",duration:{dur_hl},ease:"power2.inOut"}},{t_hl:.3f})'
            + sal_tl
        )
        return markup, "", tl

    # 3. EVIDENCIA SPLIT — Comparación visual con 2 imágenes reales y créditos verificados
    if cid == "evidencia_split":
        img_a, img_b = _esc(p["imagen_a"]), _esc(p["imagen_b"])
        et_a, et_b = _esc(p["etiqueta_a"]), _esc(p["etiqueta_b"])
        cr_a, cr_b = _esc(p["credito_a"]), _esc(p["credito_b"])
        titulo = str(p.get("titulo") or "").strip()

        id_a, id_b, id_div = f"{dom_id}_a", f"{dom_id}_b", f"{dom_id}_div"
        orient = "dp-split-h" if horizontal else "dp-split-v"
        top_title = (
            f'<div class="dp-split-title" style="border-bottom-color:{acento};">{_esc(titulo)}</div>'
            if titulo
            else ""
        )
        markup = (
            f'<div class="ve-layer dp-stage dp-split {orient}" id="{dom_id}">'
            f"{top_title}"
            f'<div class="dp-split-grid {orient}">'
            f'<div class="dp-pane" id="{id_a}"><img src="{img_a}" alt="" />'
            f'<div class="dp-pane-scrim"></div>'
            f'<div class="dp-pane-label" style="border-left-color:{acento};">{et_a}</div>'
            f'<div class="dp-pane-cred">{cr_a}</div></div>'
            f'<div class="dp-pane" id="{id_b}"><img src="{img_b}" alt="" />'
            f'<div class="dp-pane-scrim"></div>'
            f'<div class="dp-pane-label" style="border-left-color:{acento};">{et_b}</div>'
            f'<div class="dp-pane-cred">{cr_b}</div></div>'
            f"</div>"
            f'<div id="{id_div}" class="dp-split-bar {orient}" style="background:{acento};"></div>'
            f"</div>"
        )
        div_prop = "scaleY" if horizontal else "scaleX"
        tl = (
            ent_tl
            + f'.fromTo("#{id_a} img",{{scale:1.06}},{{scale:1.13,duration:{dur:.3f},ease:"sine.inOut"}},{start:.3f})'
            + f'.fromTo("#{id_b} img",{{scale:1.12}},{{scale:1.05,duration:{dur:.3f},ease:"sine.inOut"}},{start:.3f})'
            + f'.from("#{id_b}",{{opacity:0,duration:{min(0.28, dur * 0.14):.3f},ease:"power2.out"}},{start + 0.08:.3f})'
            + f'.fromTo("#{id_div}",{{{div_prop}:0}},{{{div_prop}:1,duration:{min(0.38, dur * 0.18):.3f},ease:"power3.out"}},{start + 0.06:.3f})'
            + sal_tl
        )
        return markup, "", tl

    # 4. DATO SOBRE EVIDENCIA — Cifra/titular brutal anclado sobre fotografía real
    if cid == "dato_sobre_evidencia":
        img = _esc(p["imagen"])
        credito = _esc(p["credito"])
        valor = _esc(p["valor"])
        contexto = _esc(p["contexto"])
        etiqueta = str(p.get("etiqueta") or "").strip()

        img_id = f"{dom_id}_img"
        box_id = f"{dom_id}_box"
        bar_id = f"{dom_id}_bar"
        kicker_html = (
            f'<div class="dp-kicker" style="border-color:{acento};color:{acento};">{_esc(etiqueta)}</div>'
            if etiqueta
            else ""
        )
        markup = (
            f'<div class="ve-layer dp-stage" id="{dom_id}">'
            f'<img id="{img_id}" class="dp-25d-bg" src="{img}" alt="" />'
            f'<div class="dp-dato-scrim"></div>'
            f'<div id="{box_id}" class="dp-dato-box {"dp-dato-h" if horizontal else "dp-dato-v"}">'
            f"{kicker_html}"
            f'<div class="dp-dato-val" style="color:{acento};">{valor}</div>'
            f'<div id="{bar_id}" class="dp-dato-rule" style="background:{acento};"></div>'
            f'<div class="dp-dato-ctx">{contexto}</div>'
            f"</div>"
            f'<div class="dp-credit-pill {"dp-credit-h" if horizontal else "dp-credit-v"}" style="border-left-color:{acento};">{credito}</div>'
            f"</div>"
        )
        tl = (
            ent_tl
            + f'.fromTo("#{img_id}",{{scale:1.04}},{{scale:1.12,duration:{dur:.3f},ease:"sine.inOut"}},{start:.3f})'
            + f'.from("#{box_id}",{{opacity:0,y:26,duration:{min(0.42, dur * 0.24):.3f},ease:"power3.out"}},{start + 0.06:.3f})'
            + f'.fromTo("#{bar_id}",{{scaleX:0}},{{scaleX:1,duration:{min(0.48, dur * 0.25):.3f},ease:"power2.out"}},{start + 0.14:.3f})'
            + sal_tl
        )
        return markup, "", tl

    # 5. CRONOLOGIA VISUAL — Línea de tiempo SVG progresiva sobre fondo real o archivo
    if cid == "cronologia_visual":
        hitos = p["hitos"]
        if not isinstance(hitos, list) or not 2 <= len(hitos) <= 4:
            raise ValueError("cronologia_visual requiere entre 2 y 4 hitos")
        titulo = str(p.get("titulo") or "").strip()
        img_bg = str(p.get("imagen_fondo") or "").strip()
        credito = str(p.get("credito") or "").strip()
        if img_bg and not credito:
            raise ValueError("cronologia_visual con imagen_fondo requiere credito")

        line_id = f"{dom_id}_line"
        nodos_html: list[str] = []
        for h in hitos:
            if not isinstance(h, dict) or not h.get("fecha") or not h.get("texto"):
                raise ValueError("Cada hito de cronologia_visual necesita 'fecha' y 'texto'")
            nodos_html.append(
                f'<div class="dp-tl-item" data-hito>'
                f'<div class="dp-tl-dot" style="border-color:{acento};background:var(--lp-bg,#0B1422);"></div>'
                f'<div class="dp-tl-date" style="color:{acento};">{_esc(h["fecha"])}</div>'
                f'<div class="dp-tl-txt">{_esc(h["texto"])}</div>'
                f"</div>"
            )
        bg_html = (
            f'<img class="dp-doc-bgimg" src="{_esc(img_bg)}" alt="" />'
            if img_bg
            else '<div class="dp-doc-desk"></div>'
        )
        cred_html = (
            f'<div class="dp-credit-pill {"dp-credit-h" if horizontal else "dp-credit-v"}" style="border-left-color:{acento};">{_esc(credito)}</div>'
            if credito
            else ""
        )
        title_html = (
            f'<div class="dp-tl-title">{_esc(titulo)}</div>' if titulo else ""
        )
        markup = (
            f'<div class="ve-layer dp-stage" id="{dom_id}">'
            f"{bg_html}"
            f'<div class="dp-dato-scrim"></div>'
            f'<div class="dp-tl-wrap {"dp-tl-h" if horizontal else "dp-tl-v"}">'
            f"{title_html}"
            f'<div class="dp-tl-track">'
            f'<div id="{line_id}" class="dp-tl-spine" style="background:{acento};"></div>'
            f"{''.join(nodos_html)}"
            f"</div></div>"
            f"{cred_html}</div>"
        )
        spine_prop = "scaleX" if horizontal else "scaleY"
        stagger_t = round(min(0.65, max(0.25, dur * 0.35)), 3)
        tl = (
            ent_tl
            + f'.fromTo("#{line_id}",{{{spine_prop}:0}},{{{spine_prop}:1,duration:{min(0.9, dur * 0.45):.3f},ease:"power2.inOut"}},{start + 0.08:.3f})'
            + f'.from("#{dom_id} [data-hito]",{{opacity:0,y:20,duration:0.35,stagger:{{amount:{stagger_t}}},ease:"power2.out"}},{start + 0.14:.3f})'
            + sal_tl
        )
        return markup, "", tl

    # 6. NOTA MANUSCRITA — Señalizador editorial con flecha SVG animada sobre vídeo/mapa/foto
    if cid == "nota_manuscrita":
        texto = _esc(p["texto"])
        subtexto = str(p.get("subtexto") or "").strip()
        posicion = str(p.get("posicion") or "arriba-izq").strip().lower()
        img_bg = str(p.get("imagen") or "").strip()
        credito = str(p.get("credito") or "").strip()
        if img_bg and not credito:
            raise ValueError("nota_manuscrita con imagen requiere credito")

        pos_map = {
            "arriba-izq": ("top:12.5%;left:6.5%;", "M 22 18 Q 92 26 142 96"),
            "arriba-der": ("top:12.5%;right:13%;text-align:right;", "M 148 18 Q 76 26 28 96"),
            "centro": ("top:32%;left:8%;right:14%;", "M 26 20 Q 95 45 148 92"),
        }
        pos_css, path_d = pos_map.get(posicion, pos_map["arriba-izq"])
        arrow_id = f"{dom_id}_arr"
        txt_id = f"{dom_id}_txt"

        bg_part = (
            f'<img class="dp-25d-bg" src="{_esc(img_bg)}" alt="" /><div class="dp-cine-scrim"></div>'
            if img_bg
            else ""
        )
        cred_part = (
            f'<div class="dp-credit-pill {"dp-credit-h" if horizontal else "dp-credit-v"}" style="border-left-color:{acento};">{_esc(credito)}</div>'
            if credito
            else ""
        )
        sub_part = f'<div class="dp-hand-sub">{_esc(subtexto)}</div>' if subtexto else ""
        stage_cls = "dp-stage" if img_bg else "dp-overlay-transparent"
        markup = (
            f'<div class="ve-layer {stage_cls}" id="{dom_id}">'
            f"{bg_part}"
            f'<div id="{txt_id}" class="dp-hand-box" style="{pos_css}">'
            f'<div class="dp-hand-main" style="color:{acento};">{texto}</div>'
            f"{sub_part}"
            f'<svg class="dp-hand-svg" viewBox="0 0 176 116" width="176" height="116">'
            f'<path id="{arrow_id}" d="{path_d}" fill="none" stroke="{acento}" stroke-width="5.5" stroke-linecap="round"/>'
            f"</svg></div>"
            f"{cred_part}</div>"
        )
        init = (
            f'const _{arrow_id}=document.getElementById("{arrow_id}");'
            f'const _{arrow_id}_l=_{arrow_id}.getTotalLength();'
            f'gsap.set(_{arrow_id},{{strokeDasharray:_{arrow_id}_l,strokeDashoffset:_{arrow_id}_l}});'
        )
        tl = (
            ent_tl
            + f'.from("#{txt_id}",{{opacity:0,y:16,rotation:-2.5,duration:{min(0.35, dur * 0.25):.3f},ease:"power3.out"}},{start + 0.04:.3f})'
            + f'.to(_{arrow_id},{{strokeDashoffset:0,duration:{min(0.65, dur * 0.4):.3f},ease:"power2.inOut"}},{start + 0.14:.3f})'
            + sal_tl
        )
        return markup, init, tl

    # 7. FICHA EXPEDIENTE — Dossier técnico/investigativo con mono y 1-3 datos sobre evidencia
    if cid == "ficha_expediente":
        codigo = _esc(p["codigo"])
        titulo = _esc(p["titulo"])
        datos = p["datos"]
        if not isinstance(datos, list) or not 1 <= len(datos) <= 3:
            raise ValueError("ficha_expediente requiere entre 1 y 3 pares {etiqueta, valor}")
        sello = str(p.get("sello") or "VERIFICADO").strip()
        img_bg = str(p.get("imagen") or "").strip()
        credito = str(p.get("credito") or "").strip()
        if img_bg and not credito:
            raise ValueError("ficha_expediente con imagen requiere credito")

        filas_html = []
        for item in datos:
            if not isinstance(item, dict) or not item.get("etiqueta") or not item.get("valor"):
                raise ValueError("Cada dato de ficha_expediente necesita 'etiqueta' y 'valor'")
            filas_html.append(
                f'<div class="dp-exp-row" data-exp-row>'
                f'<span class="dp-exp-k">{_esc(item["etiqueta"])}</span>'
                f'<span class="dp-exp-v" style="color:{acento};">{_esc(item["valor"])}</span>'
                f"</div>"
            )
        bg_html = (
            f'<img class="dp-doc-bgimg" src="{_esc(img_bg)}" alt="" />'
            if img_bg
            else '<div class="dp-doc-desk"></div>'
        )
        cred_html = (
            f'<div class="dp-credit-pill {"dp-credit-h" if horizontal else "dp-credit-v"}" style="border-left-color:{acento};">{_esc(credito)}</div>'
            if credito
            else ""
        )
        card_id = f"{dom_id}_exp"
        markup = (
            f'<div class="ve-layer dp-stage dp-doc-stage" id="{dom_id}">'
            f"{bg_html}<div class=\"dp-dato-scrim\"></div>"
            f'<div id="{card_id}" class="dp-exp-card {"dp-exp-h" if horizontal else "dp-exp-v"}" style="border-top-color:{acento};">'
            f'<div class="dp-exp-top"><span class="dp-exp-code">{codigo}</span>'
            f'<span class="dp-exp-stamp" style="border-color:{acento};color:{acento};">{_esc(sello)}</span></div>'
            f'<div class="dp-exp-title">{titulo}</div>'
            f'<div class="dp-exp-grid">{"".join(filas_html)}</div>'
            f"</div>{cred_html}</div>"
        )
        tl = (
            ent_tl
            + f'.from("#{card_id}",{{opacity:0,y:28,scale:0.96,duration:{min(0.4, dur * 0.25):.3f},ease:"power3.out"}},{start + 0.04:.3f})'
            + f'.from("#{dom_id} [data-exp-row]",{{opacity:0,x:-18,duration:0.32,stagger:0.12,ease:"power2.out"}},{start + 0.18:.3f})'
            + sal_tl
        )
        return markup, "", tl

    # 8. CORTINILLA CHICOTE — Separador cinético de acto sin caída a negro (0.4-1.2 s)
    if cid == "cortinilla_chicote":
        titular = _esc(p["titular"])
        etiqueta = str(p.get("etiqueta") or "").strip()
        dir_w = str(p.get("direccion") or "izq").strip().lower()
        x_ini = 105 if dir_w == "izq" else -105
        x_fin = -105 if dir_w == "izq" else 105
        panel_id = f"{dom_id}_pan"
        lbl_html = f'<div class="dp-whip-tag">{_esc(etiqueta)}</div>' if etiqueta else ""
        markup = (
            f'<div class="ve-layer dp-overlay-transparent" id="{dom_id}">'
            f'<div id="{panel_id}" class="dp-whip-panel" style="background:linear-gradient(125deg,{acento} 0%, var(--lp-bg-sec,#0E1826) 88%);">'
            f"{lbl_html}<div class=\"dp-whip-title\">{titular}</div>"
            f"</div></div>"
        )
        t_in = round(min(0.24, dur * 0.34), 3)
        t_out_w = round(max(start + t_in, start + dur - min(0.24, dur * 0.34)), 3)
        tl = (
            f'tl.set("#{dom_id}",{{opacity:1}},{start:.3f})'
            f'.fromTo("#{panel_id}",{{xPercent:{x_ini}}},{{xPercent:0,duration:{t_in},ease:"power4.out"}},{start:.3f})'
            f'.to("#{panel_id}",{{xPercent:{x_fin},duration:{t_in},ease:"power4.in"}},{t_out_w:.3f})'
            f'.set("#{dom_id}",{{opacity:0}},{start + dur + 0.02:.3f});'
        )
        return markup, "", tl

    # 9. PLANO TECNICO SVG — Blueprint vectorial (Sculta `draw` o esquema técnico SVG)
    if cid == "plano_tecnico_svg":
        svg_src = _esc(p["svg"])
        titulo = _esc(p["titulo"])
        credito = _esc(p["credito"])
        codigo = str(p.get("codigo") or "PLANO TÉCNICO · SCULTA").strip()
        escala = str(p.get("escala") or "").strip()

        frame_id = f"{dom_id}_bp"
        svg_id = f"{dom_id}_svg"
        meta_right = f"<span>{_esc(escala)}</span>" if escala else ""
        markup = (
            f'<div class="ve-layer dp-stage dp-bp-stage" id="{dom_id}">'
            f'<div class="dp-bp-grid"></div>'
            f'<div class="dp-doc-vignette"></div>'
            f'<div id="{frame_id}" class="dp-bp-card {"dp-bp-h" if horizontal else "dp-bp-v"}" style="border-color:{acento}66;">'
            f'<div class="dp-bp-top" style="color:{acento};"><span>{_esc(codigo)}</span>{meta_right}</div>'
            f'<div class="dp-bp-title">{titulo}</div>'
            f'<div class="dp-bp-canvas"><img id="{svg_id}" src="{svg_src}" alt="" /></div>'
            f"</div>"
            f'<div class="dp-credit-pill {"dp-credit-h" if horizontal else "dp-credit-v"}" style="border-left-color:{acento};">{credito}</div>'
            f"</div>"
        )
        tl = (
            ent_tl
            + f'.from("#{frame_id}",{{opacity:0,y:24,scale:0.96,duration:{min(0.42, dur * 0.24):.3f},ease:"power3.out"}},{start + 0.04:.3f})'
            + f'.fromTo("#{svg_id}",{{clipPath:"inset(0% 100% 0% 0%)",scale:0.98}},{{clipPath:"inset(0% 0% 0% 0%)",scale:1.03,duration:{min(1.1, dur * 0.55):.3f},ease:"power2.inOut"}},{start + 0.14:.3f})'
            + sal_tl
        )
        return markup, "", tl

    raise ValueError(f"Componente documental_pro desconocido: {cid}")


CSS_DOCUMENTAL_PRO = """
    .dp-stage { position:absolute; inset:0; overflow:hidden; background:var(--lp-bg,#070D17); container-type:size; color:var(--lp-ink,#F8FAFC); }
    .dp-overlay-transparent { position:absolute; inset:0; overflow:hidden; background:transparent; container-type:size; }
    .dp-25d-bg { position:absolute; inset:-4%; width:108%; height:108%; object-fit:cover; transform-origin:center center; }
    .dp-25d-fg { position:absolute; inset:-4%; width:108%; height:108%; object-fit:cover; transform-origin:center center; }
    .dp-25d-fg.dp-fg-v { width:108%; height:108%; }
    .dp-atmo-glow { position:absolute; inset:0; pointer-events:none; }
    .dp-cine-scrim { position:absolute; inset:0; background:linear-gradient(180deg, rgba(5,9,16,0.78) 0%, rgba(5,9,16,0.12) 34%, rgba(5,9,16,0.14) 58%, rgba(5,9,16,0.88) 100%); }
    .dp-25d-hdr { position:absolute; z-index:4; }
    .dp-25d-hdr.dp-v { top:11.2%; left:6%; right:12.6%; }
    .dp-25d-hdr.dp-h { top:7.5%; left:6%; right:18%; }
    .dp-kicker { display:inline-block; align-self:flex-start; font-family:var(--lp-font-mono,"JV_Montserrat",sans-serif); font-size:2.45cqmin; font-weight:800; letter-spacing:0.22cqmin; text-transform:uppercase; padding:0.7cqmin 1.7cqmin; border:0.22cqmin solid; background:rgba(7,13,23,0.80); border-radius:var(--lp-radius,0.5cqmin); margin-bottom:1.5cqmin; }
    .dp-headline { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:7.0cqmin; font-weight:700; line-height:1.04; color:#F8FAFC; text-shadow:0 0.4cqmin 2.2cqmin rgba(0,0,0,0.85); }
    .dp-margin-note { position:absolute; z-index:6; font-family:var(--lp-font-hand,"JV_Caveat",cursive); font-size:5.2cqmin; font-weight:700; line-height:1.05; text-shadow:0 0.35cqmin 1.4cqmin rgba(0,0,0,0.9); transform:rotate(-2.2deg); }
    .dp-mn-v { bottom:41.5%; left:6.5%; right:14%; }
    .dp-mn-h { bottom:14%; right:6%; max-width:42%; text-align:right; }
    .dp-credit-pill { position:absolute; z-index:6; bottom:20px; right:22px; background:rgba(6,11,20,0.42); padding:3px 8px; border-radius:4px; font-family:var(--lp-font-body,"JV_Montserrat",sans-serif); font-size:16px; font-weight:500; color:rgba(241,245,249,0.62); letter-spacing:0.02em; max-width:56%; text-align:right; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
    .dp-credit-v { bottom:20px; right:22px; }
    .dp-credit-h { bottom:22px; right:26px; font-size:17px; }

    .dp-doc-stage { display:flex; align-items:center; justify-content:center; }
    .dp-doc-bgimg { position:absolute; inset:-4%; width:108%; height:108%; object-fit:cover; opacity:0.38; }
    .dp-doc-desk { position:absolute; inset:0; background:radial-gradient(circle at 50% 40%, var(--lp-bg-sec,#192231) 0%, var(--lp-bg,#0A0F18) 75%); }
    .dp-doc-vignette { position:absolute; inset:0; background:radial-gradient(circle at 50% 45%, rgba(0,0,0,0.06) 32%, rgba(3,6,12,var(--lp-vignette,0.86)) 100%); }
    .dp-paper { position:relative; z-index:3; background:linear-gradient(165deg, var(--lp-paper,#F8F3E6) 0%, var(--lp-paper-end,#EDE3CE) 100%); color:var(--lp-paper-ink,#181613); border:0.25cqmin solid rgba(40,32,20,0.22); border-radius:var(--lp-radius,0.7cqmin); box-shadow:0 2.6cqmin 7.4cqmin rgba(0,0,0,0.68); }
    .dp-paper-v { width:82%; margin-bottom:24%; padding:4.0cqmin 4.4cqmin 4.6cqmin 4.4cqmin; }
    .dp-paper-h { width:72%; padding:5.2cqmin 6.2cqmin 5.8cqmin 6.2cqmin; }
    .dp-doc-meta { display:flex; justify-content:space-between; gap:2cqmin; font-family:var(--lp-font-mono,"JV_Montserrat",sans-serif); font-size:2.45cqmin; font-weight:800; letter-spacing:0.12cqmin; text-transform:uppercase; color:#5A4B37; }
    .dp-doc-rule { height:0.4cqmin; background:#231D15; margin:1.8cqmin 0 2.6cqmin 0; }
    .dp-doc-body { font-family:var(--lp-font-serif,Georgia,"Times New Roman",serif); font-size:4.2cqmin; line-height:1.44; color:var(--lp-paper-ink,#1B1814); }
    .dp-doc-muted { color:#4E463C; }
    .dp-hl-inline { display:inline; padding:0.15cqmin 0.7cqmin; border-radius:0.35cqmin; font-weight:700; color:#11100D; background-repeat:no-repeat; background-position:left 68%; background-size:0% 88%; -webkit-box-decoration-break:clone; box-decoration-break:clone; }

    .dp-split-title { position:absolute; z-index:8; font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:4.8cqmin; font-weight:700; color:#F8FAFC; background:rgba(6,11,20,0.90); padding:0.9cqmin 2.2cqmin; border-bottom:0.45cqmin solid; }
    .dp-split-v .dp-split-title { top:10.4%; left:6%; right:12.6%; }
    .dp-split-h .dp-split-title { top:5.5%; left:5%; }
    .dp-split-grid { position:absolute; inset:0; display:grid; }
    .dp-split-grid.dp-split-v { grid-template-rows:1fr 1fr; top:16.2%; bottom:35.2%; }
    .dp-split-grid.dp-split-h { grid-template-columns:1fr 1fr; }
    .dp-pane { position:relative; overflow:hidden; background:#09111E; }
    .dp-pane img { position:absolute; inset:0; width:100%; height:100%; object-fit:cover; }
    .dp-pane-scrim { position:absolute; inset:0; background:linear-gradient(180deg, rgba(4,8,15,0.22) 0%, rgba(4,8,15,0.12) 52%, rgba(4,8,15,0.88) 100%); }
    .dp-pane-label { position:absolute; left:6%; bottom:12%; right:10%; z-index:4; font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:4.3cqmin; font-weight:700; color:#FFFFFF; padding-left:1.7cqmin; border-left:0.6cqmin solid; text-shadow:0 0.3cqmin 1.5cqmin rgba(0,0,0,0.9); }
    .dp-pane-cred { position:absolute; left:6%; bottom:3.4%; right:10%; z-index:4; font-size:2.5cqmin; font-weight:600; color:#CBD5E1; }
    .dp-split-bar { position:absolute; z-index:7; }
    .dp-split-bar.dp-split-v { left:0; right:0; top:calc(40.5% - 0.35cqmin); height:0.7cqmin; transform-origin:left center; }
    .dp-split-bar.dp-split-h { top:0; bottom:0; left:calc(50% - 0.35cqmin); width:0.7cqmin; transform-origin:top center; }

    .dp-dato-scrim { position:absolute; inset:0; background:linear-gradient(180deg, rgba(5,10,18,0.82) 0%, rgba(5,10,18,0.58) 48%, rgba(5,10,18,0.90) 100%); }
    .dp-dato-box { position:absolute; z-index:4; display:flex; flex-direction:column; justify-content:center; }
    .dp-dato-v { top:13.5%; left:6%; right:12.6%; bottom:35%; }
    .dp-dato-h { top:11%; left:7%; right:10%; bottom:14%; }
    .dp-dato-val { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:13.8cqmin; font-weight:700; line-height:0.98; letter-spacing:0.1cqmin; text-shadow:0 0.8cqmin 3.2cqmin rgba(0,0,0,0.85); }
    .dp-dato-rule { width:16cqmin; height:0.8cqmin; margin:2.4cqmin 0; transform-origin:left center; }
    .dp-dato-ctx { font-family:var(--lp-font-body,"JV_Montserrat",sans-serif); font-size:4.1cqmin; font-weight:700; line-height:1.25; color:#F1F5F9; max-width:88%; }

    .dp-tl-wrap { position:absolute; z-index:4; display:flex; flex-direction:column; justify-content:center; }
    .dp-tl-v { top:12%; left:6.5%; right:12.6%; bottom:35%; }
    .dp-tl-h { top:10%; left:6.5%; right:6.5%; bottom:14%; }
    .dp-tl-title { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:6.0cqmin; font-weight:700; color:#F8FAFC; margin-bottom:3.8cqmin; }
    .dp-tl-track { position:relative; display:flex; flex-direction:column; gap:3.4cqmin; padding-left:4.4cqmin; }
    .dp-tl-h .dp-tl-track { flex-direction:row; justify-content:space-between; gap:4cqmin; padding-left:0; padding-top:4.8cqmin; }
    .dp-tl-spine { position:absolute; left:1.15cqmin; top:1.4cqmin; bottom:1.4cqmin; width:0.55cqmin; transform-origin:top center; }
    .dp-tl-h .dp-tl-spine { left:1.2cqmin; right:1.2cqmin; top:1.5cqmin; bottom:auto; width:auto; height:0.55cqmin; transform-origin:left center; }
    .dp-tl-item { position:relative; flex:1; }
    .dp-tl-dot { position:absolute; left:-4.4cqmin; top:0.8cqmin; width:2.6cqmin; height:2.6cqmin; border-radius:50%; border:0.55cqmin solid; }
    .dp-tl-h .dp-tl-dot { left:0; top:-4.6cqmin; width:2.8cqmin; height:2.8cqmin; border-width:0.55cqmin; }
    .dp-tl-date { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:4.6cqmin; font-weight:700; line-height:1.05; margin-bottom:0.8cqmin; }
    .dp-tl-txt { font-family:var(--lp-font-body,"JV_Montserrat",sans-serif); font-size:3.2cqmin; font-weight:600; line-height:1.25; color:#E2E8F0; }

    .dp-hand-box { position:absolute; z-index:7; max-width:76%; background:rgba(6,11,20,0.72); padding:1.6cqmin 2.2cqmin; border-radius:0.8cqmin; }
    .dp-hand-main { font-family:var(--lp-font-hand,"JV_Caveat",cursive); font-size:7.6cqmin; font-weight:700; line-height:1.02; text-shadow:0 0.4cqmin 1.8cqmin rgba(0,0,0,0.92); }
    .dp-hand-sub { margin-top:0.8cqmin; display:inline-block; background:rgba(6,11,20,0.82); padding:0.6cqmin 1.4cqmin; border-radius:0.4cqmin; font-family:var(--lp-font-body,"JV_Montserrat",sans-serif); font-size:2.9cqmin; font-weight:700; color:#F8FAFC; }
    .dp-hand-svg { display:block; margin-top:0.6cqmin; width:18cqmin; height:auto; }

    .dp-exp-card { position:relative; z-index:4; background:rgba(10,16,26,0.92); border:0.22cqmin solid rgba(255,255,255,0.16); border-top:0.75cqmin solid; border-radius:var(--lp-radius,0.7cqmin); padding:3.6cqmin 4.0cqmin; box-shadow:0 2.4cqmin 6.4cqmin rgba(0,0,0,0.72); }
    .dp-exp-v { width:84%; margin-bottom:24%; }
    .dp-exp-h { width:68%; }
    .dp-exp-top { display:flex; justify-content:space-between; align-items:center; gap:2cqmin; margin-bottom:2.0cqmin; }
    .dp-exp-code { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.6cqmin; font-weight:700; color:#94A3B8; letter-spacing:0.12cqmin; }
    .dp-exp-stamp { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.4cqmin; font-weight:800; padding:0.45cqmin 1.3cqmin; border:0.25cqmin solid; border-radius:0.35cqmin; letter-spacing:0.14cqmin; text-transform:uppercase; }
    .dp-exp-title { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:5.6cqmin; font-weight:700; line-height:1.08; color:#FFFFFF; margin-bottom:2.8cqmin; }
    .dp-exp-grid { display:flex; flex-direction:column; gap:1.8cqmin; }
    .dp-exp-row { display:flex; justify-content:space-between; align-items:baseline; gap:2.2cqmin; padding-top:1.4cqmin; border-top:0.18cqmin solid rgba(255,255,255,0.14); }
    .dp-exp-k { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.6cqmin; font-weight:600; color:#CBD5E1; text-transform:uppercase; }
    .dp-exp-v { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:4.2cqmin; font-weight:700; text-align:right; }

    .dp-whip-panel { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; padding:10% 9% 28% 9%; text-align:center; }
    .dp-whip-tag { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.8cqmin; font-weight:800; letter-spacing:0.25cqmin; color:#090B10; background:rgba(255,255,255,0.88); padding:0.7cqmin 2.0cqmin; border-radius:0.4cqmin; margin-bottom:2.2cqmin; text-transform:uppercase; }
    .dp-whip-title { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:9.2cqmin; font-weight:800; line-height:1.02; color:#FFFFFF; text-shadow:0 0.5cqmin 2.4cqmin rgba(0,0,0,0.65); }

    .dp-bp-stage { display:flex; align-items:center; justify-content:center; }
    .dp-bp-grid { position:absolute; inset:0; background-image:linear-gradient(rgba(148,163,184,0.09) 1px, transparent 1px), linear-gradient(90deg, rgba(148,163,184,0.09) 1px, transparent 1px); background-size:48px 48px; }
    .dp-bp-card { position:relative; z-index:4; background:rgba(8,14,24,0.92); border:0.24cqmin solid; border-radius:var(--lp-radius,0.7cqmin); padding:3.0cqmin 3.4cqmin; box-shadow:0 2.4cqmin 6.4cqmin rgba(0,0,0,0.72); display:flex; flex-direction:column; gap:1.8cqmin; }
    .dp-bp-v { width:86%; margin-bottom:36%; }
    .dp-bp-h { width:76%; max-height:78%; }
    .dp-bp-top { display:flex; justify-content:space-between; font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.4cqmin; font-weight:800; letter-spacing:0.14cqmin; text-transform:uppercase; }
    .dp-bp-title { font-family:var(--lp-font-title,"JV_SpaceGrotesk","JV_Oswald",sans-serif); font-size:5.0cqmin; font-weight:700; line-height:1.06; color:#FFFFFF; }
    .dp-bp-canvas { background:#0b1220; border-radius:0.45cqmin; padding:0.8cqmin; overflow:hidden; }
    .dp-bp-canvas img { width:100%; height:auto; display:block; max-height:38cqh; object-fit:contain; }

    .dp-grain { position:absolute; inset:0; pointer-events:none; z-index:12; opacity:var(--lp-grain,0.045); background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='180' height='180'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.82' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='0.9'/%3E%3C/svg%3E"); background-size:180px 180px; mix-blend-mode:overlay; }
"""
