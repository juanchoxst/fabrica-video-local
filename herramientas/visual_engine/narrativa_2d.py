"""Componentes de Ilustración Narrativa 2D/2.5D y Objetos Diegéticos para HyperFrames Pro.

Basado en la gramática visual de crónicas ilustradas de alta retención:
- Un solo universo visual ilustrado coherente (escenas vectoriales SVG/HTML con personajes vivos).
- Datos integrados dentro de objetos del mundo (tickets impresos, facturas/pergaminos sobre mesa,
  relojes/celulares, pantallas de datos) en lugar de diapositivas planas.
- Pastillas limpias de alto contraste arriba a la izquierda (máximo 2, sin tapar a los personajes).
- 0 filter: drop-shadow() (rendimiento GPU limpio en Chromium/HyperFrames).
- 100 % determinista y seek-safe con GSAP en 9:16 (zona segura) y 16:9 (YouTube 4K).
"""

from __future__ import annotations

from typing import Any

from _comun import _color, _esc
from look_packs import animar_transicion, obtener_look_pack


def _render_pastillas(pastillas: list[dict[str, Any]], acento: str, dom_id: str, horizontal: bool) -> tuple[str, str]:
    """Pastillas limpias blancas con barra lateral de color (estilo crónica ilustrada viral)."""
    if not pastillas:
        return "", ""
    items_html: list[str] = []
    for i, item in enumerate(pastillas[:2]):
        etq = _esc(item.get("etiqueta") or "")
        val = _esc(item.get("valor") or item.get("texto") or "")
        bar = _color(item.get("color") or acento, acento)
        if not etq and not val:
            continue
        etq_html = f'<div class="n2d-pill-k">{etq}</div>' if etq else ""
        items_html.append(
            f'<div class="n2d-pill" data-n2d-pill="{dom_id}" style="border-left-color:{bar};">'
            f'{etq_html}<div class="n2d-pill-v">{val}</div></div>'
        )
    if not items_html:
        return "", ""
    cls = "n2d-pills n2d-pills-h" if horizontal else "n2d-pills n2d-pills-v"
    return f'<div id="{dom_id}_pills" class="{cls}">{"".join(items_html)}</div>', f'[data-n2d-pill="{dom_id}"]'


def _render_atmosfera(atmosfera: str, dom_id: str) -> str:
    atm = (atmosfera or "ninguna").strip().lower()
    if atm == "lluvia":
        lineas = "".join(
            f'<line x1="{(i * 73) % 1080}" y1="{(i * 119) % 1600}" '
            f'x2="{((i * 73) % 1080) - 18}" y2="{((i * 119) % 1600) + 54}" '
            f'stroke="rgba(220,235,255,0.42)" stroke-width="2.5" stroke-linecap="round"/>'
            for i in range(44)
        )
        return (
            f'<svg id="{dom_id}_atm" class="n2d-atm" viewBox="0 0 1080 1920" preserveAspectRatio="none">'
            f'{lineas}</svg>'
        )
    if atm == "calor":
        return (
            f'<div id="{dom_id}_atm" class="n2d-atm" '
            f'style="background:radial-gradient(circle at 78% 18%, rgba(255,214,132,0.34) 0%, rgba(235,148,54,0.12) 38%, rgba(0,0,0,0) 70%);"></div>'
        )
    if atm == "luz":
        return (
            f'<div id="{dom_id}_atm" class="n2d-atm" '
            f'style="background:radial-gradient(ellipse at 50% 10%, rgba(255,241,196,0.42) 0%, rgba(240,196,102,0.14) 44%, rgba(0,0,0,0) 74%);"></div>'
        )
    return ""


def render_narrativa_2d(
    cid: str,
    p: dict[str, Any],
    dom_id: str,
    start: float,
    dur: float,
    *,
    horizontal: bool = False,
    look_pack: dict[str, Any] | None = None,
) -> tuple[str, str, str]:
    """Devuelve (markup_html, init_js, timeline_js) para componentes narrativa_2d."""
    pack = look_pack or obtener_look_pack("editorial_claro")
    acento = _color(p.get("acento") or pack["acento"], pack["acento"])
    acento2 = _color(p.get("acento_2") or pack["acento_2"], pack["acento_2"])
    transicion = str(p.get("transicion") or pack["transicion"]).strip().lower()
    ent_tl, sal_tl = animar_transicion(dom_id, start, dur, transicion)

    # 1. NARRATIVA_ESCENA_SVG — Escena ilustrada 2D/2.5D con movimiento suave y pastillas limpias
    if cid == "narrativa_escena_svg":
        escena = _esc(p["escena_svg"])
        mov = str(p.get("movimiento") or "zoom_suave").strip().lower()
        atmosfera = str(p.get("atmosfera") or "ninguna").strip().lower()
        pastillas = p.get("pastillas") or []
        pie = str(p.get("pie") or "").strip()

        img_id = f"{dom_id}_art"
        pills_html, pills_sel = _render_pastillas(pastillas, acento, dom_id, horizontal)
        atm_html = _render_atmosfera(atmosfera, dom_id)
        pie_html = (
            f'<div class="n2d-pie {"n2d-pie-h" if horizontal else "n2d-pie-v"}">{_esc(pie)}</div>'
            if pie
            else ""
        )

        if mov == "pan_izq":
            m_from, m_to = "{scale:1.09,x:24}", "{scale:1.12,x:-24}"
        elif mov == "pan_der":
            m_from, m_to = "{scale:1.09,x:-24}", "{scale:1.12,x:24}"
        elif mov == "dolly_out":
            m_from, m_to = "{scale:1.12,y:-8}", "{scale:1.02,y:6}"
        elif mov == "estatico":
            m_from, m_to = "{scale:1.0}", "{scale:1.02}"
        else:
            m_from, m_to = "{scale:1.01,y:6}", "{scale:1.08,y:-8}"

        markup = (
            f'<div class="ve-layer n2d-stage" id="{dom_id}">'
            f'<img id="{img_id}" class="n2d-art" src="{escena}" alt="" />'
            f'{atm_html}'
            f'{pills_html}'
            f'{pie_html}'
            f'</div>'
        )
        tl_parts = [
            ent_tl,
            f'.fromTo("#{img_id}",{m_from},{{{m_to[1:-1]},duration:{dur:.3f},ease:"sine.inOut"}},{start:.3f})',
        ]
        if atmosfera == "lluvia":
            tl_parts.append(
                f'.fromTo("#{dom_id}_atm",{{y:-40,x:14}},{{y:75,x:-24,duration:{dur:.3f},ease:"sine.inOut"}},{start:.3f})'
            )
        if pills_sel:
            tl_parts.append(
                f'.from("{pills_sel}",{{opacity:0,x:-28,duration:0.36,stagger:0.22,ease:"power3.out"}},{start + 0.14:.3f})'
            )
        tl_parts.append(sal_tl)
        return markup, "", "".join(tl_parts)

    # 2. NARRATIVA_NIVEL — Separador limpio de nivel / acto / capítulo (círculo central + número)
    if cid == "narrativa_nivel":
        etiqueta = _esc(p.get("etiqueta") or "NIVEL")
        numero = _esc(p["numero"])
        titulo = _esc(p["titulo"])
        subtitulo = _esc(p.get("subtitulo") or "")
        fondo = _color(p.get("color_fondo") or "#D5DAE1", "#D5DAE1")
        circ_id = f"{dom_id}_circ"
        num_id = f"{dom_id}_num"
        txt_id = f"{dom_id}_txt"

        markup = (
            f'<div class="ve-layer n2d-stage n2d-nivel-stage" id="{dom_id}" style="background:{fondo};">'
            f'<div id="{circ_id}" class="n2d-nivel-circle {"n2d-nc-h" if horizontal else "n2d-nc-v"}">'
            f'<div class="n2d-nivel-lbl">{etiqueta}</div>'
            f'<div id="{num_id}" class="n2d-nivel-num" style="color:{acento};">{numero}</div>'
            f'<div id="{txt_id}" class="n2d-nivel-tit">{titulo}</div>'
            f'{f"<div class=n2d-nivel-sub>{subtitulo}</div>" if subtitulo else ""}'
            f'</div></div>'
        )
        tl = (
            f'{ent_tl}'
            f'.from("#{circ_id}",{{scale:0.78,opacity:0,duration:0.46,ease:"back.out(1.4)"}},{start + 0.04:.3f})'
            f'.from("#{num_id}",{{scale:0.65,opacity:0,duration:0.38,ease:"power3.out"}},{start + 0.14:.3f})'
            f'.from("#{txt_id}",{{y:14,opacity:0,duration:0.34,ease:"power2.out"}},{start + 0.24:.3f})'
            f'{sal_tl}'
        )
        return markup, "", tl

    # 3. NARRATIVA_TICKET — Ticket térmico impreso línea por línea con sello final estampado
    if cid == "narrativa_ticket":
        titulo = _esc(p["titulo"])
        subtitulo = _esc(p.get("subtitulo") or "")
        encabezado_izq = _esc(p.get("encabezado_izq") or "")
        encabezado_der = _esc(p.get("encabezado_der") or "")
        filas = p.get("filas") or []
        resumen_etq = _esc(p.get("resumen_etiqueta") or "RESULTADO")
        sello_texto = _esc(p["sello_texto"])
        sello_sub = _esc(p.get("sello_sub") or "")
        sello_color = _color(p.get("sello_color") or acento2, acento2)
        nota_pie = _esc(p.get("nota_pie") or "")
        imagen_fondo = str(p.get("imagen_fondo") or "").strip()

        bg_html = (
            f'<img class="n2d-art n2d-bg-dim" src="{_esc(imagen_fondo)}" alt="" />'
            if imagen_fondo
            else '<div class="n2d-desk-bg"></div>'
        )
        head_row = (
            f'<div class="n2d-tk-top"><span>{encabezado_izq}</span><span>{encabezado_der}</span></div>'
            if (encabezado_izq or encabezado_der)
            else ""
        )
        filas_html = "".join(
            f'<div class="n2d-tk-row" data-tk-row="{dom_id}">'
            f'<span class="n2d-tk-k">{_esc(f.get("etiqueta", ""))}</span>'
            f'<span class="n2d-tk-dots"></span>'
            f'<span class="n2d-tk-v">{_esc(f.get("valor", ""))}</span></div>'
            for f in filas[:8]
        )
        paper_id = f"{dom_id}_paper"
        stamp_id = f"{dom_id}_stamp"

        markup = (
            f'<div class="ve-layer n2d-stage n2d-ticket-stage" id="{dom_id}">'
            f'{bg_html}<div class="n2d-dark-veil"></div>'
            f'<div class="n2d-tk-machine {"n2d-tk-horiz" if horizontal else "n2d-tk-vert"}">'
            f'<div class="n2d-tk-viewport">'
            f'<div id="{paper_id}" class="n2d-tk-paper">'
            f'<div class="n2d-tk-hdr">{titulo}</div>'
            f'{f"<div class=n2d-tk-sub>{subtitulo}</div>" if subtitulo else ""}'
            f'{head_row}'
            f'<div class="n2d-tk-list">{filas_html}</div>'
            f'<div class="n2d-tk-res-lbl">{resumen_etq}</div>'
            f'<div id="{stamp_id}" class="n2d-tk-stamp" style="border-color:{sello_color};color:{sello_color};">'
            f'<div>{sello_texto}</div>'
            f'{f"<div class=n2d-tk-stamp-sub>{sello_sub}</div>" if sello_sub else ""}'
            f'</div>'
            f'{f"<div class=n2d-tk-foot>{nota_pie}</div>" if nota_pie else ""}'
            f'</div></div>'
            f'<div class="n2d-tk-slot"><span class="n2d-tk-led"></span></div>'
            f'</div></div>'
        )
        n_rows = max(1, len(filas[:8]))
        row_step = round(min(0.45, max(0.18, (dur * 0.48) / n_rows)), 3)
        stamp_t = round(start + min(dur * 0.68, 0.55 + n_rows * row_step), 3)
        tl = (
            f'{ent_tl}'
            f'.fromTo("#{paper_id}",{{yPercent:42}},{{yPercent:0,duration:{min(1.1, dur * 0.34):.3f},ease:"power2.out"}},{start + 0.06:.3f})'
            f'.from("[data-tk-row=\\"{dom_id}\\"]",{{opacity:0,y:10,duration:0.24,stagger:{row_step},ease:"power2.out"}},{start + 0.25:.3f})'
            f'.fromTo("#{stamp_id}",{{opacity:0,scale:1.7,rotation:-12}},{{opacity:1,scale:1,rotation:-3.5,duration:0.32,ease:"back.out(1.9)"}},{stamp_t:.3f})'
            f'{sal_tl}'
        )
        return markup, "", tl

    # 4. NARRATIVA_FACTURA_SPLIT — Dos documentos/facturas/pergaminos sobre mesa con sellos estampados
    if cid == "narrativa_factura_split":
        titulo = _esc(p.get("titulo") or "")
        doc_a = p["doc_a"]
        doc_b = p["doc_b"]
        a_id = f"{dom_id}_a"
        b_id = f"{dom_id}_b"
        sa_id = f"{dom_id}_sa"
        sb_id = f"{dom_id}_sb"

        def _card_doc(d: dict[str, Any], cid_dom: str, sid_dom: str, default_col: str) -> str:
            col = _color(d.get("color") or default_col, default_col)
            badge = _esc(d.get("badge") or "")
            cab = _esc(d.get("cabecera") or "")
            sub = _esc(d.get("subtitulo") or "")
            filas = d.get("filas") or []
            sello = _esc(d.get("sello") or "")
            total_k = _esc(d.get("total_etiqueta") or "")
            total_v = _esc(d.get("total_valor") or "")
            f_html = "".join(
                f'<div class="n2d-doc-row {"n2d-doc-hl" if row.get("destacado") else ""}" '
                f'style="{"background:" + col + "1C;color:" + col + ";" if row.get("destacado") else ""}">'
                f'<span>{_esc(row.get("etiqueta", ""))}</span><strong>{_esc(row.get("valor", ""))}</strong></div>'
                for row in filas[:4]
            )
            tot_html = (
                f'<div class="n2d-doc-tot"><span>{total_k}</span><strong>{total_v}</strong></div>'
                if (total_k or total_v)
                else ""
            )
            sello_html = (
                f'<div id="{sid_dom}" class="n2d-doc-stamp" style="border-color:{col};color:{col};">{sello}</div>'
                if sello
                else ""
            )
            return (
                f'<div id="{cid_dom}" class="n2d-doc-card">'
                f'<div class="n2d-doc-hdr">'
                f'<div><div class="n2d-doc-h1">{cab}</div><div class="n2d-doc-h2">{sub}</div></div>'
                f'{f"<div class=n2d-doc-badge style=background:{col};>{badge}</div>" if badge else ""}'
                f'</div>'
                f'<div class="n2d-doc-body">{f_html}{tot_html}{sello_html}</div>'
                f'</div>'
            )

        card_a = _card_doc(doc_a, a_id, sa_id, acento2)
        card_b = _card_doc(doc_b, b_id, sb_id, acento)
        tit_html = f'<div class="n2d-split-hdr {"n2d-sh-h" if horizontal else "n2d-sh-v"}">{titulo}</div>' if titulo else ""

        markup = (
            f'<div class="ve-layer n2d-stage n2d-wood-stage" id="{dom_id}">'
            f'<div class="n2d-wood-lines"></div>'
            f'{tit_html}'
            f'<div class="n2d-docs-grid {"n2d-dg-h" if horizontal else "n2d-dg-v"}">{card_a}{card_b}</div>'
            f'</div>'
        )
        tl_parts = [
            ent_tl,
            f'.from("#{a_id}",{{opacity:0,y:28,rotation:-4,duration:0.42,ease:"power3.out"}},{start + 0.08:.3f})',
            f'.from("#{b_id}",{{opacity:0,y:28,rotation:4,duration:0.42,ease:"power3.out"}},{start + 0.28:.3f})',
        ]
        if doc_a.get("sello"):
            tl_parts.append(
                f'.fromTo("#{sa_id}",{{opacity:0,scale:1.6,rotation:-12}},{{opacity:1,scale:1,rotation:-5,duration:0.30,ease:"back.out(1.8)"}},{start + min(0.85, dur * 0.34):.3f})'
            )
        if doc_b.get("sello"):
            tl_parts.append(
                f'.fromTo("#{sb_id}",{{opacity:0,scale:1.6,rotation:12}},{{opacity:1,scale:1,rotation:-4,duration:0.30,ease:"back.out(1.8)"}},{start + min(1.35, dur * 0.52):.3f})'
            )
        tl_parts.append(sal_tl)
        return markup, "", "".join(tl_parts)

    # 5. NARRATIVA_RELOJ — Reloj / celular / sol diegético marcando la hora o punto de quiebre
    if cid == "narrativa_reloj":
        hora = _esc(p["hora"])
        etiqueta = _esc(p.get("etiqueta") or "MOMENTO CLAVE")
        subtitulo = _esc(p.get("subtitulo") or "")
        modo = str(p.get("modo") or "celular").strip().lower()
        atmosfera = str(p.get("atmosfera") or "ninguna").strip().lower()
        pastillas = p.get("pastillas") or []

        pills_html, pills_sel = _render_pastillas(pastillas, acento, dom_id, horizontal)
        atm_html = _render_atmosfera(atmosfera, dom_id)
        dev_id = f"{dom_id}_dev"
        ring_id = f"{dom_id}_ring"

        if modo == "sol":
            bg_style = "background:linear-gradient(180deg, #C76D2E 0%, #E3A04C 55%, #C48B4B 100%);"
            core = (
                f'<div id="{dev_id}" class="n2d-sun-dial">'
                f'<div id="{ring_id}" class="n2d-sun-halo"></div>'
                f'<div class="n2d-sun-core">'
                f'<div class="n2d-sun-lbl">{etiqueta}</div>'
                f'<div class="n2d-sun-hr">{hora}</div>'
                f'{f"<div class=n2d-sun-sub>{subtitulo}</div>" if subtitulo else ""}'
                f'</div></div>'
            )
        else:
            bg_style = "background:linear-gradient(160deg, #273240 0%, #1B232E 100%);"
            core = (
                f'<div id="{dev_id}" class="n2d-phone-card">'
                f'<div class="n2d-phone-notch"></div>'
                f'<div class="n2d-phone-lbl">{etiqueta}</div>'
                f'<div class="n2d-phone-hr">{hora}</div>'
                f'{f"<div class=n2d-phone-sub>{subtitulo}</div>" if subtitulo else ""}'
                f'<div id="{ring_id}" class="n2d-phone-btn" style="background:{acento};">●</div>'
                f'</div>'
            )

        markup = (
            f'<div class="ve-layer n2d-stage n2d-reloj-stage" id="{dom_id}" style="{bg_style}">'
            f'{atm_html}{pills_html}{core}</div>'
        )
        tl_parts = [
            ent_tl,
            f'.from("#{dev_id}",{{opacity:0,scale:0.86,y:26,duration:0.45,ease:"back.out(1.3)"}},{start + 0.06:.3f})',
            f'.to("#{ring_id}",{{scale:1.12,duration:0.55,repeat:2,yoyo:true,ease:"sine.inOut"}},{start + 0.45:.3f})',
        ]
        if pills_sel:
            tl_parts.append(
                f'.from("{pills_sel}",{{opacity:0,x:-24,duration:0.35,stagger:0.18,ease:"power3.out"}},{start + 0.18:.3f})'
            )
        tl_parts.append(sal_tl)
        return markup, "", "".join(tl_parts)

    # 6. NARRATIVA_PANTALLA_DATOS — Gráfica de barras integrada dentro de una pantalla/pizarra diegética
    if cid == "narrativa_pantalla_datos":
        titulo = _esc(p["titulo"])
        pie = _esc(p.get("pie") or "")
        barras = p.get("barras") or []
        max_v = max((float(b.get("valor_num", 1)) for b in barras), default=1.0) or 1.0
        bars_html = []
        for i, b in enumerate(barras[:4]):
            pct = max(8.0, min(100.0, (float(b.get("valor_num", 1)) / max_v) * 100.0))
            col = _color(b.get("color") or (acento if i % 2 == 0 else acento2), acento)
            bars_html.append(
                f'<div class="n2d-bar-col">'
                f'<div class="n2d-bar-val">{_esc(b.get("valor_texto") or b.get("valor_num", ""))}</div>'
                f'<div class="n2d-bar-track"><div class="n2d-bar-fill" data-bar="{dom_id}" style="height:{pct:.1f}%;background:{col};"></div></div>'
                f'<div class="n2d-bar-lbl">{_esc(b.get("etiqueta", ""))}</div>'
                f'</div>'
            )
        scr_id = f"{dom_id}_scr"
        markup = (
            f'<div class="ve-layer n2d-stage n2d-screen-stage" id="{dom_id}">'
            f'<div id="{scr_id}" class="n2d-screen-frame {"n2d-sf-h" if horizontal else "n2d-sf-v"}">'
            f'<div class="n2d-screen-inner">'
            f'<div class="n2d-screen-title">{titulo}</div>'
            f'<div class="n2d-bars-wrap">{"".join(bars_html)}</div>'
            f'{f"<div class=n2d-screen-foot>{pie}</div>" if pie else ""}'
            f'</div></div></div>'
        )
        tl = (
            f'{ent_tl}'
            f'.from("#{scr_id}",{{opacity:0,scale:0.93,y:20,duration:0.42,ease:"power3.out"}},{start + 0.06:.3f})'
            f'.from("[data-bar=\\"{dom_id}\\"]",{{scaleY:0,transformOrigin:"50% 100%",duration:0.75,stagger:0.18,ease:"power3.out"}},{start + 0.30:.3f})'
            f'{sal_tl}'
        )
        return markup, "", tl

    raise ValueError(f"Componente narrativa_2d desconocido: {cid}")


CSS_NARRATIVA_2D = """
    .n2d-stage { position:absolute; inset:0; overflow:hidden; background:var(--lp-bg,#EAE4D9); container-type:size; color:var(--lp-ink,#18212F); font-family:var(--lp-font-body,"JV_PlusJakarta",sans-serif); }
    .n2d-art { position:absolute; inset:-2%; width:104%; height:104%; object-fit:cover; display:block; transform-origin:center center; }
    .n2d-bg-dim { opacity:0.35; }
    .n2d-atm { position:absolute; inset:0; width:100%; height:100%; pointer-events:none; z-index:4; }
    .n2d-dark-veil { position:absolute; inset:0; background:rgba(16,22,30,0.46); z-index:2; }
    .n2d-desk-bg { position:absolute; inset:0; background:linear-gradient(155deg, #2D3846 0%, #1B232E 100%); }

    .n2d-pills { position:absolute; z-index:8; display:flex; flex-direction:column; gap:1.5cqmin; }
    .n2d-pills-v { top:15.6%; left:5.5%; max-width:74%; }
    .n2d-pills-h { top:7.5%; left:4.5%; max-width:34%; }
    .n2d-pill { background:rgba(255,253,248,0.97); color:#152033; border-left:0.9cqmin solid #E09F3E; border-radius:0.8cqmin; padding:1.45cqmin 2.3cqmin 1.55cqmin 2.1cqmin; box-shadow:0 1.2cqmin 2.8cqmin rgba(10,16,28,0.28); }
    .n2d-pill-k { font-family:var(--lp-font-body,"JV_PlusJakarta",sans-serif); font-size:2.35cqmin; font-weight:700; color:#5A6678; line-height:1.15; margin-bottom:0.4cqmin; }
    .n2d-pill-v { font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:4.5cqmin; font-weight:800; color:#111B2E; line-height:1.06; }

    .n2d-pie { position:absolute; z-index:8; background:rgba(18,24,34,0.82); color:#F6F1E7; font-size:2.35cqmin; font-weight:700; padding:0.75cqmin 1.7cqmin; border-radius:0.6cqmin; }
    .n2d-pie-v { bottom:35.5%; left:5.5%; }
    .n2d-pie-h { bottom:4.5%; left:4.5%; }

    .n2d-nivel-stage { display:flex; align-items:center; justify-content:center; }
    .n2d-nivel-circle { border-radius:50%; background:rgba(255,255,255,0.68); display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center; padding:4cqmin; box-shadow:0 2cqmin 5cqmin rgba(15,23,42,0.12); }
    .n2d-nc-v { width:62cqmin; height:62cqmin; margin-bottom:24cqh; }
    .n2d-nc-h { width:48cqmin; height:48cqmin; }
    .n2d-nivel-lbl { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.5cqmin; font-weight:800; letter-spacing:0.35cqmin; color:#5B6575; text-transform:uppercase; }
    .n2d-nivel-num { font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:18cqmin; font-weight:800; line-height:0.95; margin:0.8cqmin 0; }
    .n2d-nivel-tit { font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:5.0cqmin; font-weight:800; color:#1A2433; line-height:1.08; }
    .n2d-nivel-sub { margin-top:1.1cqmin; font-size:2.55cqmin; font-weight:700; color:#4A5568; max-width:85%; }

    .n2d-ticket-stage { display:flex; align-items:center; justify-content:center; }
    .n2d-tk-machine { position:relative; z-index:6; display:flex; flex-direction:column; align-items:center; }
    .n2d-tk-vert { width:82%; margin-bottom:24cqh; }
    .n2d-tk-horiz { width:44%; }
    .n2d-tk-viewport { width:100%; overflow:hidden; padding:0.6cqmin 0.6cqmin 0 0.6cqmin; }
    .n2d-tk-paper { background:#FAF8F2; color:#18202C; border-radius:0.8cqmin 0.8cqmin 0 0; padding:3.4cqmin 3.8cqmin 3.2cqmin; box-shadow:0 1.8cqmin 4.2cqmin rgba(0,0,0,0.45); border:0.18cqmin solid rgba(20,28,40,0.12); }
    .n2d-tk-hdr { font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:4.4cqmin; font-weight:800; text-align:center; letter-spacing:0.06cqmin; color:#141C2B; }
    .n2d-tk-sub { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.1cqmin; font-weight:700; text-align:center; color:#64748B; letter-spacing:0.14cqmin; margin-top:0.5cqmin; text-transform:uppercase; }
    .n2d-tk-top { display:flex; justify-content:space-between; font-size:2.9cqmin; font-weight:800; border-top:0.25cqmin dashed #94A3B8; border-bottom:0.25cqmin dashed #94A3B8; padding:1.2cqmin 0; margin:1.8cqmin 0; color:#0F172A; }
    .n2d-tk-list { display:flex; flex-direction:column; gap:1.15cqmin; margin:1.4cqmin 0 2.0cqmin; }
    .n2d-tk-row { display:flex; align-items:baseline; gap:1cqmin; font-size:2.75cqmin; font-weight:700; color:#2A3444; }
    .n2d-tk-dots { flex:1; border-bottom:0.22cqmin dotted #94A3B8; margin-bottom:0.5cqmin; }
    .n2d-tk-v { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-weight:800; color:#141C2B; }
    .n2d-tk-res-lbl { text-align:center; font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.35cqmin; font-weight:800; letter-spacing:0.22cqmin; color:#334155; border-top:0.28cqmin solid #1E293B; padding-top:1.4cqmin; }
    .n2d-tk-stamp { margin:1.2cqmin auto 0.6cqmin; width:fit-content; min-width:56%; text-align:center; border:0.55cqmin solid #DC2626; border-radius:0.7cqmin; padding:0.9cqmin 2.4cqmin; font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:4.6cqmin; font-weight:900; line-height:1.05; }
    .n2d-tk-stamp-sub { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.0cqmin; font-weight:700; margin-top:0.35cqmin; opacity:0.88; }
    .n2d-tk-foot { margin-top:1.4cqmin; text-align:center; font-size:1.85cqmin; font-weight:600; color:#64748B; }
    .n2d-tk-slot { width:108%; height:3.6cqmin; background:#232B38; border-radius:1.1cqmin; border-top:0.5cqmin solid #0F172A; display:flex; align-items:center; justify-content:flex-end; padding-right:2.4cqmin; box-shadow:0 1.4cqmin 3.2cqmin rgba(0,0,0,0.55); }
    .n2d-tk-led { width:1.1cqmin; height:1.1cqmin; border-radius:50%; background:#22C55E; }

    .n2d-wood-stage { background:linear-gradient(160deg, #8B6947 0%, #6E5035 100%); display:flex; flex-direction:column; align-items:center; justify-content:center; }
    .n2d-wood-lines { position:absolute; inset:0; background-image:repeating-linear-gradient(0deg, rgba(45,28,14,0.12) 0px, rgba(45,28,14,0.12) 2px, transparent 2px, transparent 34px); pointer-events:none; }
    .n2d-split-hdr { position:relative; z-index:5; background:rgba(255,253,248,0.96); color:#162030; border-left:0.9cqmin solid var(--lp-accent,#E09F3E); border-radius:0.8cqmin; padding:1.1cqmin 2.4cqmin; font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:4.0cqmin; font-weight:800; box-shadow:0 1cqmin 2.4cqmin rgba(0,0,0,0.25); }
    .n2d-sh-v { margin-bottom:2.2cqmin; margin-top:-20cqh; }
    .n2d-sh-h { margin-bottom:2.6cqmin; }
    .n2d-docs-grid { position:relative; z-index:5; display:grid; gap:2.4cqmin; }
    .n2d-dg-v { grid-template-columns:1fr; width:84%; }
    .n2d-dg-h { grid-template-columns:1fr 1fr; width:82%; }
    .n2d-doc-card { background:#FCFBF7; color:#18212F; border-radius:1.0cqmin; overflow:hidden; box-shadow:0 1.8cqmin 4.2cqmin rgba(15,10,5,0.42); border:0.18cqmin solid rgba(25,20,14,0.12); }
    .n2d-doc-hdr { background:#1F2B3D; color:#FFFFFF; padding:2.0cqmin 2.4cqmin; display:flex; justify-content:space-between; align-items:center; gap:1.5cqmin; }
    .n2d-doc-h1 { font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:3.2cqmin; font-weight:800; line-height:1.08; }
    .n2d-doc-h2 { font-size:2.1cqmin; font-weight:600; color:#CBD5E1; margin-top:0.35cqmin; }
    .n2d-doc-badge { padding:0.75cqmin 1.5cqmin; border-radius:0.6cqmin; font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:2.5cqmin; font-weight:900; color:#FFF; white-space:nowrap; }
    .n2d-doc-body { padding:2.1cqmin 2.4cqmin 2.4cqmin; display:flex; flex-direction:column; gap:1.0cqmin; }
    .n2d-doc-row { display:flex; justify-content:space-between; align-items:center; gap:1.4cqmin; font-size:2.55cqmin; font-weight:700; padding:0.7cqmin 1.0cqmin; border-radius:0.5cqmin; color:#273447; }
    .n2d-doc-tot { display:flex; justify-content:space-between; align-items:center; border-top:0.28cqmin solid #1F2B3D; margin-top:0.8cqmin; padding-top:1.1cqmin; font-size:3.1cqmin; font-weight:900; color:#0F172A; }
    .n2d-doc-stamp { margin-top:0.9cqmin; align-self:flex-end; border:0.45cqmin solid; border-radius:0.6cqmin; padding:0.55cqmin 1.8cqmin; font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:2.8cqmin; font-weight:900; letter-spacing:0.1cqmin; text-transform:uppercase; }

    .n2d-reloj-stage { display:flex; align-items:center; justify-content:center; }
    .n2d-phone-card { position:relative; z-index:6; width:46cqmin; min-height:66cqmin; background:#151F2E; border:1.1cqmin solid #334155; border-radius:4.5cqmin; padding:3.2cqmin 2.8cqmin; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:1.6cqmin; color:#F8FAFC; box-shadow:0 2.5cqmin 6cqmin rgba(0,0,0,0.52); margin-bottom:14cqh; }
    .n2d-phone-notch { position:absolute; top:1.8cqmin; width:14cqmin; height:1.1cqmin; border-radius:999px; background:#0B111A; }
    .n2d-phone-lbl { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.3cqmin; font-weight:700; color:#94A3B8; letter-spacing:0.12em; text-transform:uppercase; }
    .n2d-phone-hr { font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:11.5cqmin; font-weight:800; line-height:1.0; color:#FFFFFF; }
    .n2d-phone-sub { font-size:2.7cqmin; font-weight:700; color:#CBD5E1; text-align:center; }
    .n2d-phone-btn { margin-top:1.4cqmin; width:7.5cqmin; height:7.5cqmin; border-radius:50%; display:flex; align-items:center; justify-content:center; font-size:2.8cqmin; color:#FFF; }
    .n2d-sun-dial { position:relative; z-index:6; display:flex; align-items:center; justify-content:center; margin-bottom:16cqh; }
    .n2d-sun-halo { position:absolute; width:58cqmin; height:58cqmin; border-radius:50%; background:rgba(255,233,172,0.28); }
    .n2d-sun-core { position:relative; width:46cqmin; height:46cqmin; border-radius:50%; background:#FFF6DE; color:#3B2311; display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center; padding:3cqmin; box-shadow:0 2cqmin 5cqmin rgba(90,42,10,0.35); }
    .n2d-sun-lbl { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.2cqmin; font-weight:800; color:#9A4B16; letter-spacing:0.15em; }
    .n2d-sun-hr { font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:8.2cqmin; font-weight:900; line-height:1.02; margin:0.8cqmin 0; color:#2B170A; }
    .n2d-sun-sub { font-size:2.5cqmin; font-weight:700; color:#6D3E1C; }

    .n2d-screen-stage { background:linear-gradient(180deg, #E8DFD1 0%, #D4C7B4 100%); display:flex; align-items:center; justify-content:center; }
    .n2d-screen-frame { background:#3B2B1E; border:1.1cqmin solid #6E5035; border-radius:1.4cqmin; padding:1.6cqmin; box-shadow:0 2.2cqmin 5.4cqmin rgba(20,14,8,0.42); }
    .n2d-sf-v { width:86%; margin-bottom:22cqh; }
    .n2d-sf-h { width:72%; }
    .n2d-screen-inner { background:#1D2939; color:#F8FAFC; border-radius:0.8cqmin; padding:3.0cqmin 3.4cqmin; }
    .n2d-screen-title { font-family:var(--lp-font-title,"JV_Bricolage",sans-serif); font-size:3.6cqmin; font-weight:800; text-align:center; margin-bottom:2.8cqmin; color:#F8FAFC; }
    .n2d-bars-wrap { display:flex; align-items:flex-end; justify-content:space-around; gap:2.4cqmin; height:32cqmin; padding:0 2cqmin; }
    .n2d-bar-col { flex:1; height:100%; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; gap:1.0cqmin; }
    .n2d-bar-val { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:2.6cqmin; font-weight:800; color:#F8FAFC; text-align:center; }
    .n2d-bar-track { width:62%; flex:1; display:flex; align-items:flex-end; }
    .n2d-bar-fill { width:100%; border-radius:0.6cqmin 0.6cqmin 0 0; }
    .n2d-bar-lbl { font-size:2.25cqmin; font-weight:700; color:#CBD5E1; text-align:center; line-height:1.15; }
    .n2d-screen-foot { margin-top:2.2cqmin; padding-top:1.2cqmin; border-top:0.18cqmin solid rgba(255,255,255,0.16); text-align:center; font-size:2.1cqmin; font-weight:600; color:#CBD5E1; }
"""
