"""Componentes avanzados de datos, transiciones y apuntes de estudio para HyperFrames Pro.

Amplía visual_engine con 7 componentes deterministas y seek-safe (GSAP + SVG puro,
0 filter: drop-shadow, adaptados a 9:16 zona segura y 16:9, vinculados a Look Packs):
  1. contador_pro         — Contador tabular (.num) animado + comparación opcional con corchete y delta.
  2. barras_anotadas      — Barras desde línea base con cifra montada + apunte/flecha editorial dibujada.
  3. grafico_linea_vivo   — Rejilla + trazo SVG + marcador vivo rastreando la punta (getPointAtLength) + área.
  4. grafico_donut        — Donut desde las 12 h con segmentos secuenciales (<=4) y leyenda sincronizada.
  5. tachar_reemplazar    — Strike & replace: barra tacha la afirmación anterior y sube la nueva en acento.
  6. diagrama_flujo_vivo  — Diagrama pipeline / ciclo / embudo con conectores dibujados y token viajero.
  7. cortina_antes_despues — Split wipe con clip-path, divisor móvil y crédito discreto abajo a la derecha.

Incluye además `mapear_tiempos_voz()` (voiceover pinning por anclas) para alinear beats de guion
a marcas de tiempo reales de locución.
"""

from __future__ import annotations

import json
import math
from typing import Any

from _comun import _color, _esc
from look_packs import animar_transicion, obtener_look_pack, resolver_ritmo_motion


def mapear_tiempos_voz(t_guion: float, anclas: list[tuple[float, float]]) -> float:
    """Mapea un tiempo de guion al tiempo real de locución interpolando entre anclas [(t_guion, t_voz), ...]."""
    if not anclas:
        return float(t_guion)
    ordenadas = sorted((float(a), float(b)) for a, b in anclas)
    if t_guion <= ordenadas[0][0]:
        return ordenadas[0][1] + (t_guion - ordenadas[0][0])
    for (a0, v0), (a1, v1) in zip(ordenadas, ordenadas[1:]):
        if t_guion <= a1:
            if abs(a1 - a0) < 1e-6:
                return v1
            return v0 + (t_guion - a0) * (v1 - v0) / (a1 - a0)
    a_last, v_last = ordenadas[-1]
    return v_last + (t_guion - a_last)


CSS_MOTION_PRO = """
    .mp-stage { position:absolute; inset:0; overflow:hidden; background:var(--lp-bg,#070D17); color:var(--lp-ink,#F8FAFC); font-family:var(--lp-font-body,"JV_Montserrat",sans-serif); }
    .mp-stage-tr { position:absolute; inset:0; overflow:hidden; background:transparent; color:var(--lp-ink,#F8FAFC); font-family:var(--lp-font-body,"JV_Montserrat",sans-serif); }
    .mp-wrap-v { position:absolute; top:200px; left:64px; right:64px; bottom:660px; display:flex; flex-direction:column; justify-content:center; }
    .mp-wrap-h { position:absolute; top:110px; left:140px; right:140px; bottom:110px; display:flex; flex-direction:column; justify-content:center; }
    .mp-kicker { display:inline-block; align-self:flex-start; font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:24px; font-weight:700; letter-spacing:3px; text-transform:uppercase; padding:6px 14px; border-left:5px solid var(--lp-accent,#38BDF8); background:rgba(255,255,255,0.06); margin-bottom:16px; }
    .mp-title { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:62px; line-height:1.06; font-weight:800; color:var(--lp-ink,#F8FAFC); margin-bottom:14px; }
    .mp-wrap-h .mp-title { font-size:74px; }
    .mp-sub { font-size:28px; line-height:1.3; color:var(--lp-ink-soft,#CBD5E1); margin-bottom:24px; }
    .mp-num { font-variant-numeric:tabular-nums; font-feature-settings:"tnum" 1; }
    .mp-credit { position:absolute; right:22px; bottom:20px; font-size:16px; font-weight:600; color:rgba(248,250,252,0.62); letter-spacing:0.4px; z-index:9; }
    /* Contador pro */
    .mp-cnt-box { display:flex; flex-direction:column; align-items:flex-start; gap:14px; padding:34px 38px; border-radius:16px; background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.12); }
    .mp-cnt-val { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:146px; line-height:0.96; font-weight:900; letter-spacing:-1px; }
    .mp-wrap-h .mp-cnt-val { font-size:180px; }
    .mp-cnt-cmp { display:grid; grid-template-columns:1fr auto 1fr; align-items:center; gap:26px; width:100%; }
    .mp-cnt-col { padding:26px; border-radius:14px; background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.10); }
    .mp-cnt-col-hi { background:rgba(255,255,255,0.08); border-width:2px; }
    .mp-cnt-col-lbl { font-size:24px; font-weight:700; letter-spacing:1.5px; text-transform:uppercase; color:var(--lp-ink-soft,#94A3B8); margin-bottom:8px; }
    .mp-cnt-col-num { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:94px; line-height:1; font-weight:900; }
    .mp-cnt-delta { display:flex; flex-direction:column; align-items:center; gap:8px; padding:14px 20px; border-radius:12px; font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:30px; font-weight:800; }
    /* Barras anotadas */
    .mp-chart-card { position:relative; padding:26px 28px; border-radius:16px; background:rgba(255,255,255,0.035); border:1px solid rgba(255,255,255,0.10); }
    .mp-annot-box { margin-top:16px; display:flex; align-items:center; gap:16px; }
    .mp-annot-line { width:64px; height:4px; border-radius:2px; transform-origin:0% 50%; flex-shrink:0; }
    .mp-annot-t { font-size:28px; font-weight:800; color:var(--lp-ink,#FFF); }
    .mp-annot-d { font-size:23px; font-weight:500; color:var(--lp-ink-soft,#CBD5E1); margin-top:2px; }
    /* Donut */
    .mp-donut-grid { display:flex; align-items:center; gap:36px; flex-wrap:wrap; }
    .mp-donut-leg { flex:1; min-width:280px; display:flex; flex-direction:column; gap:16px; }
    .mp-donut-row { display:flex; align-items:center; gap:14px; font-size:27px; font-weight:700; opacity:0; transform:translateY(12px); }
    .mp-donut-dot { width:18px; height:18px; border-radius:50%; flex-shrink:0; }
    .mp-donut-pct { margin-left:auto; font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-weight:800; }
    /* Tachar y reemplazar */
    .mp-sr-box { position:relative; padding:42px 36px; border-radius:18px; background:rgba(255,255,255,0.035); border:1px solid rgba(255,255,255,0.11); min-height:360px; display:flex; flex-direction:column; justify-content:center; gap:26px; }
    .mp-sr-old-wrap { position:relative; display:inline-block; align-self:flex-start; }
    .mp-sr-old { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:66px; line-height:1.1; font-weight:700; color:var(--lp-ink-soft,#94A3B8); }
    .mp-sr-bar { position:absolute; left:-8px; right:-8px; top:52%; height:9px; border-radius:5px; transform-origin:0% 50%; }
    .mp-sr-new { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:74px; line-height:1.06; font-weight:900; opacity:0; transform:translateY(34px); }
    .mp-wrap-h .mp-sr-old { font-size:78px; }
    .mp-wrap-h .mp-sr-new { font-size:88px; }
    /* Cortina antes/después */
    .mp-wipe-stage { position:relative; width:100%; height:100%; border-radius:16px; overflow:hidden; border:2px solid rgba(255,255,255,0.16); background:#0B1220; }
    .mp-wipe-layer { position:absolute; inset:0; display:flex; flex-direction:column; justify-content:flex-end; padding:32px; }
    .mp-wipe-layer img { position:absolute; inset:0; width:100%; height:100%; object-fit:cover; }
    .mp-wipe-scrim { position:absolute; inset:0; background:linear-gradient(180deg, rgba(6,10,18,0.15) 0%, rgba(6,10,18,0.78) 100%); }
    .mp-wipe-badge { position:relative; z-index:2; display:inline-block; align-self:flex-start; font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:26px; font-weight:800; padding:8px 18px; border-radius:8px; letter-spacing:1.5px; text-transform:uppercase; }
    .mp-wipe-txt { position:relative; z-index:2; margin-top:12px; font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:48px; line-height:1.1; font-weight:800; color:#FFF; }
    .mp-wipe-div { position:absolute; top:0; bottom:0; width:5px; z-index:5; }
"""


def render_motion_pro(
    cid: str,
    p: dict[str, Any],
    dom_id: str,
    start: float,
    dur: float,
    *,
    horizontal: bool = False,
    look_pack: dict[str, Any] | None = None,
) -> tuple[str, str, str]:
    """Compila cualquiera de los 7 componentes motion_pro en (html, init_js, timeline_js)."""
    pack = look_pack or obtener_look_pack("radar_tecnico")
    acento = _color(p.get("acento") or pack["acento"], pack["acento"])
    acento_2 = _color(p.get("acento_2") or pack["acento_2"], pack["acento_2"])
    ritmo = resolver_ritmo_motion(p.get("nivel_motion", "medio"))
    dm = ritmo["dur_mul"]
    sm = ritmo["stagger_mul"]
    tr = str(p.get("transicion") or pack["transicion"]).strip().lower()
    ent_tl, sal_tl = animar_transicion(dom_id, start, dur, tr)
    wrap_cls = "mp-wrap-h" if horizontal else "mp-wrap-v"
    fuente = str(p.get("fuente") or p.get("credito") or "").strip()
    cred_html = f'<div class="mp-credit">{_esc(fuente)}</div>' if fuente else ""

    # 1. CONTADOR PRO — número tabular animado (+ comparación opcional con delta/corchete)
    if cid == "contador_pro":
        valor = float(p["valor"])
        prefijo = str(p.get("prefijo") or "")
        sufijo = str(p.get("sufijo") or "")
        decimales = max(0, int(p.get("decimales", 0)))
        etiqueta = str(p.get("etiqueta") or "")
        subtitulo = str(p.get("subtitulo") or "")
        cmp_val = p.get("comparar_valor")
        cmp_lbl = str(p.get("comparar_etiqueta") or "ANTES")
        delta_txt = str(p.get("delta") or "")
        num_id = f"{dom_id}_num"
        num_a_id = f"{dom_id}_numa"
        delta_id = f"{dom_id}_delta"
        t_cnt = round(min(1.45 * dm, max(0.55, dur * 0.42)), 3)

        kicker_html = f'<div class="mp-kicker" style="border-color:{acento};color:{acento};">{_esc(etiqueta)}</div>' if etiqueta else ""
        sub_html = f'<div class="mp-sub">{_esc(subtitulo)}</div>' if subtitulo else ""

        if cmp_val is not None and str(cmp_val) != "":
            v_cmp = float(cmp_val)
            if not delta_txt:
                diff = valor - v_cmp
                signo = "+" if diff >= 0 else ""
                delta_txt = f"{signo}{diff:.{decimales}f}{sufijo}"
            body = (
                f'<div class="mp-cnt-cmp">'
                f'<div class="mp-cnt-col"><div class="mp-cnt-col-lbl">{_esc(cmp_lbl)}</div>'
                f'<div id="{num_a_id}" class="mp-cnt-col-num mp-num" style="color:var(--lp-ink-soft,#94A3B8);">0</div></div>'
                f'<div id="{delta_id}" class="mp-cnt-delta" style="background:{acento}22;border:2px solid {acento};color:{acento};opacity:0;">{_esc(delta_txt)}</div>'
                f'<div class="mp-cnt-col mp-cnt-col-hi" style="border-color:{acento};"><div class="mp-cnt-col-lbl" style="color:{acento};">{_esc(etiqueta or "AHORA")}</div>'
                f'<div id="{num_id}" class="mp-cnt-col-num mp-num" style="color:{acento};">0</div></div>'
                f"</div>"
            )
            init = (
                f'const _fmt_{dom_id}=(v)=>({json.dumps(prefijo)}+Number(v).toLocaleString("es-ES",{{minimumFractionDigits:{decimales},maximumFractionDigits:{decimales}}})+{json.dumps(sufijo)});'
                f'const _st_{dom_id}={{a:0,b:0}};'
            )
            tl = (
                f"{ent_tl}"
                f'.to(_st_{dom_id},{{a:{v_cmp},b:{valor},duration:{t_cnt},ease:"power3.out",'
                f'onUpdate:()=>{{document.getElementById("{num_a_id}").textContent=_fmt_{dom_id}(_st_{dom_id}.a);'
                f'document.getElementById("{num_id}").textContent=_fmt_{dom_id}(_st_{dom_id}.b);}}}},{start + 0.12:.3f})'
                f'.fromTo("#{delta_id}",{{opacity:0,scale:0.75}},{{opacity:1,scale:1,duration:{0.35*dm:.3f},ease:"back.out(1.7)"}},{start + t_cnt * 0.72:.3f})'
                f"{sal_tl}"
            )
        else:
            body = (
                f'<div class="mp-cnt-box">{kicker_html}'
                f'<div id="{num_id}" class="mp-cnt-val mp-num" style="color:{acento};">0</div>'
                f"{sub_html}</div>"
            )
            init = (
                f'const _fmt_{dom_id}=(v)=>({json.dumps(prefijo)}+Number(v).toLocaleString("es-ES",{{minimumFractionDigits:{decimales},maximumFractionDigits:{decimales}}})+{json.dumps(sufijo)});'
                f'const _st_{dom_id}={{v:0}};'
            )
            tl = (
                f"{ent_tl}"
                f'.to(_st_{dom_id},{{v:{valor},duration:{t_cnt},ease:"power3.out",'
                f'onUpdate:()=>{{document.getElementById("{num_id}").textContent=_fmt_{dom_id}(_st_{dom_id}.v);}}}},{start + 0.12:.3f})'
                f"{sal_tl}"
            )
        markup = f'<div class="ve-layer mp-stage" id="{dom_id}"><div class="{wrap_cls}">{body}</div>{cred_html}</div>'
        return markup, init, tl

    # 2. BARRAS ANOTADAS — barras desde base + etiqueta montada + apunte editorial
    if cid == "barras_anotadas":
        titulo = str(p["titulo"])
        barras = list(p["barras"])
        if not barras:
            raise ValueError("barras_anotadas requiere al menos una barra en 'barras'")
        subtitulo = str(p.get("subtitulo") or "")
        apunte_t = str(p.get("apunte_titulo") or "")
        apunte_d = str(p.get("apunte_detalle") or "")
        sufijo = str(p.get("sufijo") or "")
        vmax = max(float(b.get("valor", 0)) for b in barras) or 1.0
        n = len(barras)
        svg_w = 940 if not horizontal else 1480
        svg_h = 460 if not horizontal else 520
        base_y = svg_h - 64
        max_h = svg_h - 140
        pad_x = 36
        slot_w = (svg_w - pad_x * 2) / n
        bar_w = min(130, slot_w * 0.56)

        rects = []
        tl_parts = [ent_tl]
        init_parts = []
        stagger = round(0.18 * sm, 3)
        bar_dur = round(min(0.85 * dm, max(0.35, dur * 0.28)), 3)

        for i, b in enumerate(barras):
            val = float(b.get("valor", 0))
            lbl = str(b.get("etiqueta", f"B{i+1}"))
            val_txt = str(b.get("valor_texto") or f"{val:g}{sufijo}")
            dest = bool(b.get("destacado", False))
            bh = max(12.0, (val / vmax) * max_h)
            cx = pad_x + slot_w * (i + 0.5)
            bx = cx - bar_w * 0.5
            by = base_y - bh
            fill = acento if dest else "#475569"
            rid = f"{dom_id}_b{i}"
            tid = f"{dom_id}_v{i}"
            rects.append(
                f'<rect id="{rid}" x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="8" fill="{fill}"/>'
                f'<text id="{tid}" x="{cx:.1f}" y="{by - 14:.1f}" text-anchor="middle" fill="{"#FFFFFF" if dest else "#CBD5E1"}" '
                f'font-family="JV_JetBrainsMono" font-size="26" font-weight="800">{_esc(val_txt)}</text>'
                f'<text x="{cx:.1f}" y="{base_y + 38:.1f}" text-anchor="middle" fill="#CBD5E1" '
                f'font-family="JV_Montserrat" font-size="24" font-weight="700">{_esc(lbl)}</text>'
            )
            init_parts.append(
                f'gsap.set("#{rid}",{{scaleY:0,transformOrigin:"50% 100%"}});'
                f'gsap.set("#{tid}",{{opacity:0,y:{bh * 0.45:.1f}}});'
            )
            t0 = start + 0.16 + i * stagger
            tl_parts.append(f'.to("#{rid}",{{scaleY:1,duration:{bar_dur},ease:"power3.out"}},{t0:.3f})')
            tl_parts.append(f'.to("#{tid}",{{opacity:1,y:0,duration:{bar_dur},ease:"power3.out"}},{t0:.3f})')

        annot_html = ""
        if apunte_t or apunte_d:
            al_id = f"{dom_id}_al"
            at_id = f"{dom_id}_at"
            annot_html = (
                f'<div class="mp-annot-box">'
                f'<div id="{al_id}" class="mp-annot-line" style="background:{acento};"></div>'
                f'<div id="{at_id}" style="opacity:0;"><div class="mp-annot-t">{_esc(apunte_t)}</div>'
                f'<div class="mp-annot-d">{_esc(apunte_d)}</div></div></div>'
            )
            init_parts.append(f'gsap.set("#{al_id}",{{scaleX:0}});')
            t_an = start + 0.25 + n * stagger + bar_dur * 0.5
            tl_parts.append(f'.to("#{al_id}",{{scaleX:1,duration:{0.38*dm:.3f},ease:"power3.out"}},{t_an:.3f})')
            tl_parts.append(f'.to("#{at_id}",{{opacity:1,duration:{0.32*dm:.3f},ease:"power2.out"}},{t_an + 0.12:.3f})')

        tl_parts.append(sal_tl)
        grid = "".join(
            f'<line x1="20" y1="{base_y - k * (max_h / 3):.1f}" x2="{svg_w - 20}" y2="{base_y - k * (max_h / 3):.1f}" '
            f'stroke="rgba(255,255,255,0.10)" stroke-width="1.5" stroke-dasharray="6 6"/>'
            for k in (1, 2, 3)
        )
        markup = (
            f'<div class="ve-layer mp-stage" id="{dom_id}"><div class="{wrap_cls}">'
            f'<div class="mp-title">{_esc(titulo)}</div>'
            f'{f"<div class=mp-sub>{_esc(subtitulo)}</div>" if subtitulo else ""}'
            f'<div class="mp-chart-card"><svg viewBox="0 0 {svg_w} {svg_h}" width="100%" height="auto">'
            f'{grid}<line x1="20" y1="{base_y}" x2="{svg_w - 20}" y2="{base_y}" stroke="rgba(255,255,255,0.35)" stroke-width="3"/>'
            f'{"".join(rects)}</svg>{annot_html}</div></div>{cred_html}</div>'
        )
        return markup, " ".join(init_parts), "".join(tl_parts)

    # 3. GRÁFICO DE LÍNEA VIVO — rejilla + curva + marcador viajando por getPointAtLength + área
    if cid == "grafico_linea_vivo":
        titulo = str(p["titulo"])
        puntos = list(p["puntos"])
        if len(puntos) < 2:
            raise ValueError("grafico_linea_vivo requiere al menos 2 puntos en 'puntos'")
        subtitulo = str(p.get("subtitulo") or "")
        unidad = str(p.get("unidad") or "")
        svg_w = 940 if not horizontal else 1480
        svg_h = 470 if not horizontal else 520
        pad_l, pad_r, pad_t, pad_b = 54, 72, 54, 68
        plot_w = svg_w - pad_l - pad_r
        plot_h = svg_h - pad_t - pad_b
        vals = [float(pt.get("valor", 0)) for pt in puntos]
        vmin = min(0.0, min(vals))
        vmax = max(vals) if max(vals) > vmin else vmin + 1.0

        coords = []
        x_labels = []
        for i, pt in enumerate(puntos):
            x = pad_l + (i / (len(puntos) - 1)) * plot_w
            y = pad_t + (1.0 - (float(pt["valor"]) - vmin) / (vmax - vmin)) * plot_h
            coords.append((x, y, str(pt.get("etiqueta", "")), float(pt["valor"])))
            x_labels.append(
                f'<text x="{x:.1f}" y="{svg_h - 22}" text-anchor="middle" fill="#94A3B8" '
                f'font-family="JV_JetBrainsMono" font-size="22" font-weight="700">{_esc(pt.get("etiqueta",""))}</text>'
            )

        path_d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y, _, _ in coords)
        area_d = path_d + f" L {coords[-1][0]:.1f} {pad_t + plot_h:.1f} L {coords[0][0]:.1f} {pad_t + plot_h:.1f} Z"
        pid = f"{dom_id}_line"
        aid = f"{dom_id}_area"
        mid = f"{dom_id}_mk"
        lid = f"{dom_id}_end"
        grad_id = f"{dom_id}_g"
        lx, ly, _, lval = coords[-1]
        t_draw = round(min(2.1 * dm, max(0.8, dur * 0.52)), 3)

        grid = "".join(
            f'<line x1="{pad_l}" y1="{pad_t + k * plot_h / 3:.1f}" x2="{svg_w - pad_r}" y2="{pad_t + k * plot_h / 3:.1f}" '
            f'stroke="rgba(255,255,255,0.12)" stroke-width="1.5"/>'
            for k in range(4)
        )
        markup = (
            f'<div class="ve-layer mp-stage" id="{dom_id}"><div class="{wrap_cls}">'
            f'<div class="mp-title">{_esc(titulo)}</div>'
            f'{f"<div class=mp-sub>{_esc(subtitulo)}</div>" if subtitulo else ""}'
            f'<div class="mp-chart-card"><svg viewBox="0 0 {svg_w} {svg_h}" width="100%" height="auto">'
            f'<defs><linearGradient id="{grad_id}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0%" stop-color="{acento}" stop-opacity="0.34"/>'
            f'<stop offset="100%" stop-color="{acento}" stop-opacity="0.0"/></linearGradient></defs>'
            f'{grid}{"".join(x_labels)}'
            f'<path id="{aid}" d="{area_d}" fill="url(#{grad_id})" opacity="0"/>'
            f'<path id="{pid}" d="{path_d}" fill="none" stroke="{acento}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<circle id="{mid}" cx="{coords[0][0]:.1f}" cy="{coords[0][1]:.1f}" r="11" fill="#FFFFFF" stroke="{acento}" stroke-width="5"/>'
            f'<g id="{lid}" opacity="0"><rect x="{max(pad_l, lx - 125):.1f}" y="{max(8, ly - 54):.1f}" width="142" height="40" rx="8" fill="{acento}"/>'
            f'<text x="{max(pad_l, lx - 125) + 71:.1f}" y="{max(8, ly - 54) + 28:.1f}" text-anchor="middle" fill="#0B1220" '
            f'font-family="JV_JetBrainsMono" font-size="24" font-weight="900">{_esc(f"{lval:g}{unidad}")}</text></g>'
            f"</svg></div></div>{cred_html}</div>"
        )
        init = (
            f'const _p_{dom_id}=document.getElementById("{pid}");'
            f'const _l_{dom_id}=_p_{dom_id}.getTotalLength();'
            f'const _m_{dom_id}=document.getElementById("{mid}");'
            f'const _pr_{dom_id}={{k:0}};'
            f'gsap.set(_p_{dom_id},{{strokeDasharray:_l_{dom_id},strokeDashoffset:_l_{dom_id}}});'
        )
        tl = (
            f"{ent_tl}"
            f'.to(_pr_{dom_id},{{k:1,duration:{t_draw},ease:"power2.inOut",onUpdate:()=>{{'
            f'const d=_l_{dom_id}*_pr_{dom_id}.k;'
            f'_p_{dom_id}.style.strokeDashoffset=(_l_{dom_id}-d);'
            f'const pt=_p_{dom_id}.getPointAtLength(d);'
            f'_m_{dom_id}.setAttribute("cx",pt.x);_m_{dom_id}.setAttribute("cy",pt.y);}}}},{start + 0.22:.3f})'
            f'.to("#{aid}",{{opacity:1,duration:{0.45*dm:.3f},ease:"power2.out"}},{start + 0.22 + t_draw * 0.72:.3f})'
            f'.to("#{lid}",{{opacity:1,duration:{0.32*dm:.3f},ease:"power2.out"}},{start + 0.22 + t_draw * 0.90:.3f})'
            f"{sal_tl}"
        )
        return markup, init, tl

    # 4. GRÁFICO DONUT — segmentos desde las 12 en punto + leyenda secuencial (máx 4)
    if cid == "grafico_donut":
        titulo = str(p["titulo"])
        segmentos = list(p["segmentos"])[:4]
        if not segmentos:
            raise ValueError("grafico_donut requiere al menos un segmento")
        centro_val = str(p.get("centro_valor") or "")
        centro_lbl = str(p.get("centro_etiqueta") or "")
        total = sum(max(0.0, float(s.get("valor", 0))) for s in segmentos) or 1.0
        paleta = [acento, acento_2, "#F59E0B", "#94A3B8"]
        r = 152.0
        circ = 2.0 * math.pi * r
        acum = 0.0
        svg_segs = []
        leg_rows = []
        init_parts = []
        tl_parts = [ent_tl]
        seg_dur = round(min(0.65 * dm, max(0.28, (dur * 0.55) / len(segmentos))), 3)

        for i, seg in enumerate(segmentos):
            frac = max(0.0, float(seg.get("valor", 0))) / total
            col = _color(seg.get("color") or paleta[i % len(paleta)], paleta[i % len(paleta)])
            seg_len = circ * frac
            sid = f"{dom_id}_s{i}"
            lid = f"{dom_id}_l{i}"
            rot = -90.0 + acum * 360.0
            svg_segs.append(
                f'<circle id="{sid}" cx="210" cy="210" r="{r:.1f}" fill="none" stroke="{col}" stroke-width="46" '
                f'stroke-dasharray="0 {circ:.2f}" transform="rotate({rot:.2f} 210 210)"/>'
            )
            leg_rows.append(
                f'<div id="{lid}" class="mp-donut-row"><span class="mp-donut-dot" style="background:{col};"></span>'
                f'<span>{_esc(seg.get("etiqueta", f"Parte {i+1}"))}</span>'
                f'<span class="mp-donut-pct mp-num" style="color:{col};">{frac*100:.0f}%</span></div>'
            )
            t0 = start + 0.20 + i * (seg_dur * 0.85)
            init_parts.append(f'const _ds_{sid}={{l:0}};')
            tl_parts.append(
                f'.to(_ds_{sid},{{l:{seg_len:.2f},duration:{seg_dur},ease:"power2.out",'
                f'onUpdate:()=>{{document.getElementById("{sid}").setAttribute("stroke-dasharray",_ds_{sid}.l.toFixed(1)+" {circ:.1f}");}}}},{t0:.3f})'
                f'.to("#{lid}",{{opacity:1,y:0,duration:{0.32*dm:.3f},ease:"power2.out"}},{t0 + seg_dur * 0.45:.3f})'
            )
            acum += frac

        tl_parts.append(sal_tl)
        markup = (
            f'<div class="ve-layer mp-stage" id="{dom_id}"><div class="{wrap_cls}">'
            f'<div class="mp-title">{_esc(titulo)}</div>'
            f'<div class="mp-chart-card mp-donut-grid">'
            f'<svg viewBox="0 0 420 420" width="380" height="380" style="flex-shrink:0;">'
            f'<circle cx="210" cy="210" r="{r:.1f}" fill="none" stroke="rgba(255,255,255,0.09)" stroke-width="46"/>'
            f'{"".join(svg_segs)}'
            f'<text x="210" y="206" text-anchor="middle" fill="#FFFFFF" font-family="JV_Oswald" font-size="62" font-weight="900">{_esc(centro_val)}</text>'
            f'<text x="210" y="244" text-anchor="middle" fill="#94A3B8" font-family="JV_Montserrat" font-size="22" font-weight="700">{_esc(centro_lbl)}</text>'
            f'</svg><div class="mp-donut-leg">{"".join(leg_rows)}</div></div></div>{cred_html}</div>'
        )
        return markup, " ".join(init_parts), "".join(tl_parts)

    # 5. TACHAR Y REEMPLAZAR — Strike & Replace (ideal para desmentidos y contrastes)
    if cid == "tachar_reemplazar":
        viejo = str(p["antes"])
        nuevo = str(p["despues"])
        etiqueta = str(p.get("etiqueta") or "")
        bar_id = f"{dom_id}_bar"
        old_id = f"{dom_id}_old"
        new_id = f"{dom_id}_new"
        color_tacha = _color(p.get("color_tacha") or acento_2, acento_2)
        t_strike = start + min(0.85 * dm, dur * 0.28)
        t_new = t_strike + 0.36 * dm

        kicker_html = f'<div class="mp-kicker" style="border-color:{acento};color:{acento};">{_esc(etiqueta)}</div>' if etiqueta else ""
        markup = (
            f'<div class="ve-layer mp-stage" id="{dom_id}"><div class="{wrap_cls}">{kicker_html}'
            f'<div class="mp-sr-box">'
            f'<div id="{old_id}" class="mp-sr-old-wrap"><div class="mp-sr-old">{_esc(viejo)}</div>'
            f'<div id="{bar_id}" class="mp-sr-bar" style="background:{color_tacha};"></div></div>'
            f'<div id="{new_id}" class="mp-sr-new" style="color:{acento};">{_esc(nuevo)}</div>'
            f"</div></div>{cred_html}</div>"
        )
        init = f'gsap.set("#{bar_id}",{{scaleX:0}});'
        tl = (
            f"{ent_tl}"
            f'.to("#{bar_id}",{{scaleX:1,duration:{0.42*dm:.3f},ease:"power4.out"}},{t_strike:.3f})'
            f'.to("#{old_id}",{{opacity:0.42,duration:{0.30*dm:.3f}}}, {t_new:.3f})'
            f'.to("#{new_id}",{{opacity:1,y:0,duration:{0.45*dm:.3f},ease:"power3.out"}},{t_new:.3f})'
            f"{sal_tl}"
        )
        return markup, init, tl

    # 6. DIAGRAMA DE FLUJO VIVO — pipeline / ciclo / embudo con conectores + token viajero
    if cid == "diagrama_flujo_vivo":
        titulo = str(p["titulo"])
        nodos = list(p["nodos"])
        if len(nodos) < 2:
            raise ValueError("diagrama_flujo_vivo requiere al menos 2 nodos")
        modo = str(p.get("modo") or "pipeline").strip().lower()
        n = len(nodos)
        svg_w = 940 if not horizontal else 1480
        svg_h = 560 if not horizontal else 540
        pos: list[tuple[float, float]] = []
        if modo == "ciclo":
            cx, cy = svg_w * 0.5, svg_h * 0.52
            rx, ry = svg_w * 0.31, svg_h * 0.32
            for i in range(n):
                ang = -math.pi * 0.5 + i * (2.0 * math.pi / n)
                pos.append((cx + rx * math.cos(ang), cy + ry * math.sin(ang)))
        else:
            if horizontal:
                for i in range(n):
                    x = 160 + (i / (n - 1)) * (svg_w - 320)
                    pos.append((x, svg_h * 0.50))
            else:
                for i in range(n):
                    y = 92 + (i / (n - 1)) * (svg_h - 184)
                    pos.append((svg_w * 0.50, y))

        elems = []
        lines_svg = []
        init_parts = []
        tl_parts = [ent_tl]
        tok_id = f"{dom_id}_tok"
        step_dur = round(max(0.35, (dur * 0.68) / n), 3)

        pares = [(i, i + 1) for i in range(n - 1)]
        if modo == "ciclo":
            pares.append((n - 1, 0))

        for k, (i0, i1) in enumerate(pares):
            x0, y0 = pos[i0]
            x1, y1 = pos[i1]
            cid_line = f"{dom_id}_e{k}"
            lines_svg.append(
                f'<line id="{cid_line}" x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" '
                f'stroke="{acento}" stroke-width="5" stroke-linecap="round" opacity="0.75"/>'
            )
            dist = math.hypot(x1 - x0, y1 - y0)
            init_parts.append(
                f'gsap.set("#{cid_line}",{{strokeDasharray:{dist:.1f},strokeDashoffset:{dist:.1f}}});'
            )

        for i, nd in enumerate(nodos):
            if isinstance(nd, str):
                ntit, ndet = nd, ""
            else:
                ntit = str(nd.get("titulo", f"Paso {i+1}"))
                ndet = str(nd.get("detalle", ""))
            x, y = pos[i]
            bw = 250 if modo == "ciclo" else (300 if horizontal else (680 - i * 65 if modo == "embudo" else 640))
            bh = 92 if ndet else 68
            nid = f"{dom_id}_n{i}"
            elems.append(
                f'<g id="{nid}" opacity="0.38">'
                f'<rect x="{x - bw/2:.1f}" y="{y - bh/2:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="14" '
                f'fill="#0F172A" stroke="{acento}" stroke-width="3"/>'
                f'<text x="{x:.1f}" y="{y - (6 if ndet else -8):.1f}" text-anchor="middle" fill="#FFFFFF" '
                f'font-family="JV_Oswald" font-size="30" font-weight="700">{_esc(ntit)}</text>'
                + (
                    f'<text x="{x:.1f}" y="{y + 24:.1f}" text-anchor="middle" fill="#CBD5E1" '
                    f'font-family="JV_Montserrat" font-size="20" font-weight="600">{_esc(ndet)}</text>'
                    if ndet
                    else ""
                )
                + "</g>"
            )
            t_node = start + 0.18 + i * step_dur
            tl_parts.append(f'.to("#{nid}",{{opacity:1,duration:{0.30*dm:.3f},ease:"power2.out"}},{t_node:.3f})')
            if i < len(pares):
                x1, y1 = pos[pares[i][1]]
                tl_parts.append(
                    f'.to("#{dom_id}_e{i}",{{strokeDashoffset:0,duration:{step_dur*0.65:.3f},ease:"power2.inOut"}},{t_node + 0.14:.3f})'
                    f'.to("#{tok_id}",{{attr:{{cx:{x1:.1f},cy:{y1:.1f}}},duration:{step_dur*0.65:.3f},ease:"power2.inOut"}},{t_node + 0.14:.3f})'
                )

        tl_parts.append(sal_tl)
        markup = (
            f'<div class="ve-layer mp-stage" id="{dom_id}"><div class="{wrap_cls}">'
            f'<div class="mp-title">{_esc(titulo)}</div>'
            f'<div class="mp-chart-card"><svg viewBox="0 0 {svg_w} {svg_h}" width="100%" height="auto">'
            f'{"".join(lines_svg)}{"".join(elems)}'
            f'<circle id="{tok_id}" cx="{pos[0][0]:.1f}" cy="{pos[0][1]:.1f}" r="11" fill="#FFFFFF" stroke="{acento}" stroke-width="4"/>'
            f"</svg></div></div>{cred_html}</div>"
        )
        return markup, " ".join(init_parts), "".join(tl_parts)

    # 7. CORTINA ANTES / DESPUÉS — Split wipe con clip-path y barra divisoria móvil
    if cid == "cortina_antes_despues":
        img_a = str(p.get("imagen_a") or "")
        img_b = str(p.get("imagen_b") or "")
        lbl_a = str(p["etiqueta_a"])
        lbl_b = str(p["etiqueta_b"])
        txt_a = str(p.get("texto_a") or "")
        txt_b = str(p.get("texto_b") or "")
        titulo = str(p.get("titulo") or "")
        layer_b = f"{dom_id}_lb"
        div_id = f"{dom_id}_div"
        t_wipe = round(min(1.6 * dm, max(0.65, dur * 0.48)), 3)

        media_a = f'<img src="{_esc(img_a)}" alt=""/>' if img_a else ""
        media_b = f'<img src="{_esc(img_b)}" alt=""/>' if img_b else ""
        markup = (
            f'<div class="ve-layer mp-stage" id="{dom_id}"><div class="{wrap_cls}">'
            f'{f"<div class=mp-title>{_esc(titulo)}</div>" if titulo else ""}'
            f'<div class="mp-wipe-stage" style="height:{"620px" if horizontal else "780px"};">'
            f'<div class="mp-wipe-layer" style="background:#162032;">{media_a}<div class="mp-wipe-scrim"></div>'
            f'<div class="mp-wipe-badge" style="background:rgba(15,23,42,0.88);color:#CBD5E1;border:1px solid #475569;">{_esc(lbl_a)}</div>'
            f'{f"<div class=mp-wipe-txt>{_esc(txt_a)}</div>" if txt_a else ""}</div>'
            f'<div id="{layer_b}" class="mp-wipe-layer" style="background:#1A2438;">{media_b}<div class="mp-wipe-scrim"></div>'
            f'<div class="mp-wipe-badge" style="background:{acento};color:#0B1220;">{_esc(lbl_b)}</div>'
            f'{f"<div class=mp-wipe-txt>{_esc(txt_b)}</div>" if txt_b else ""}</div>'
            f'<div id="{div_id}" class="mp-wipe-div" style="background:{acento};left:0%;"></div>'
            f"</div></div>{cred_html}</div>"
        )
        init = f'gsap.set("#{layer_b}",{{clipPath:"inset(0% 100% 0% 0%)"}});gsap.set("#{div_id}",{{left:"0%"}});'
        tl = (
            f"{ent_tl}"
            f'.to("#{layer_b}",{{clipPath:"inset(0% 0% 0% 0%)",duration:{t_wipe},ease:"power3.inOut"}},{start + 0.45:.3f})'
            f'.to("#{div_id}",{{left:"100%",duration:{t_wipe},ease:"power3.inOut"}},{start + 0.45:.3f})'
            f"{sal_tl}"
        )
        return markup, init, tl

    raise ValueError(f"Componente motion_pro no soportado: {cid}")
