"""Efectos editoriales y apuntes virales sobre cámara (A-roll y Prédicas — Estilo #3) para HyperFrames.

Diseñados para superponerse limpiamente sobre un presentador hablando sin tapar el rostro
ni invadir la zona de subtítulos (`top: 1288px` en 9:16). 100 % deterministas y seek-safe
en GSAP (0 filter: drop-shadow):
  1. aroll_checklist       — Lista interactiva que marca cada paso en verde al ritmo del discurso.
  2. aroll_sello_impacto   — Sello editorial (MITO / CLAVE / REAL) con golpe elástico.
  3. aroll_apunte_flecha   — Flecha curva dibujada a mano + nota manuscrita (Caveat) hacia (x, y).
  4. aroll_cuenta_flip     — Contador mecánico flip-clock (3, 2, 1) sobre zona segura superior.
  5. aroll_tarjeta_cristal — Tarjeta translúcida liquid-glass con minigráfica viva y cifra.
  6. aroll_comentario_pop  — Burbuja de comentario social que aparece con texto tipeado.
  7. aroll_titular_split   — Banner titular limpio de 1–2 líneas que entra sin tapar ojos.
"""

from __future__ import annotations

import json
from typing import Any

from _comun import _color, _esc
from look_packs import animar_transicion, obtener_look_pack, resolver_ritmo_motion


CSS_AROLL_EFECTOS = """
    .ae-stage { position:absolute; inset:0; overflow:hidden; background:transparent; pointer-events:none; font-family:var(--lp-font-body,"JV_Montserrat",sans-serif); }
    .ae-glass { background:rgba(12,18,30,0.78); border:1.5px solid rgba(255,255,255,0.22); border-radius:18px; backdrop-filter:blur(14px); -webkit-backdrop-filter:blur(14px); box-shadow:0 16px 38px rgba(0,0,0,0.38); }
    /* Checklist */
    .ae-chk-box { position:absolute; width:460px; padding:22px 26px; color:#F8FAFC; }
    .ae-chk-v { left:56px; top:220px; }
    .ae-chk-h { right:90px; top:160px; width:540px; }
    .ae-chk-hdr { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:21px; font-weight:800; letter-spacing:2px; text-transform:uppercase; margin-bottom:14px; }
    .ae-chk-item { display:flex; align-items:center; gap:14px; font-size:26px; font-weight:700; padding:8px 0; color:#E2E8F0; }
    .ae-chk-ico { width:30px; height:30px; border-radius:8px; border:2px solid rgba(255,255,255,0.35); display:flex; align-items:center; justify-content:center; flex-shrink:0; font-size:19px; font-weight:900; color:#0B1220; }
    /* Sello impacto */
    .ae-stamp-wrap { position:absolute; left:50%; top:290px; transform:translateX(-50%); }
    .ae-stamp { display:inline-block; padding:18px 40px; border:7px solid #EF4444; border-radius:14px; background:rgba(15,10,12,0.72); font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:84px; line-height:1; font-weight:900; letter-spacing:5px; text-transform:uppercase; text-align:center; }
    .ae-stamp-sub { margin-top:8px; font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:22px; font-weight:800; letter-spacing:2px; text-align:center; color:#F8FAFC; }
    /* Flip clock */
    .ae-flip-wrap { position:absolute; left:50%; top:215px; transform:translateX(-50%); display:flex; flex-direction:column; align-items:center; gap:10px; }
    .ae-flip-card { position:relative; width:190px; height:190px; border-radius:20px; background:linear-gradient(180deg, #1E293B 0%, #0F172A 50%, #172033 50.5%, #0B1220 100%); border:2px solid rgba(255,255,255,0.22); display:flex; align-items:center; justify-content:center; box-shadow:0 18px 34px rgba(0,0,0,0.45); }
    .ae-flip-card::after { content:""; position:absolute; left:0; right:0; top:50%; height:3px; background:rgba(0,0,0,0.65); }
    .ae-flip-val { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:122px; font-weight:900; color:#FFF; font-variant-numeric:tabular-nums; }
    .ae-flip-lbl { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:22px; font-weight:800; letter-spacing:3px; text-transform:uppercase; color:#F8FAFC; background:rgba(9,14,24,0.78); padding:6px 16px; border-radius:8px; }
    /* Tarjeta cristal liquid-glass */
    .ae-lg-card { position:absolute; width:440px; padding:22px 24px; color:#FFF; }
    .ae-lg-v { right:56px; top:220px; }
    .ae-lg-h { right:96px; top:160px; width:500px; }
    .ae-lg-top { display:flex; align-items:center; justify-content:space-between; gap:12px; }
    .ae-lg-lbl { font-size:22px; font-weight:700; color:#CBD5E1; text-transform:uppercase; letter-spacing:1.2px; }
    .ae-lg-delta { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:21px; font-weight:800; padding:4px 10px; border-radius:8px; }
    .ae-lg-val { margin-top:6px; font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:74px; line-height:1; font-weight:900; font-variant-numeric:tabular-nums; }
    /* Comentario pop */
    .ae-cmt { position:absolute; left:56px; right:56px; top:225px; max-width:740px; padding:22px 26px; display:flex; align-items:flex-start; gap:18px; color:#F8FAFC; }
    .ae-cmt-av { width:58px; height:58px; border-radius:50%; display:flex; align-items:center; justify-content:center; font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:28px; font-weight:900; color:#0B1220; flex-shrink:0; }
    .ae-cmt-user { font-size:23px; font-weight:800; color:#94A3B8; margin-bottom:4px; }
    .ae-cmt-txt { font-size:29px; line-height:1.25; font-weight:700; color:#FFFFFF; }
    /* Titular split */
    .ae-hed { position:absolute; left:56px; right:56px; top:210px; padding:22px 28px; border-left:8px solid var(--lp-accent,#38BDF8); color:#FFF; }
    .ae-hed-h { left:110px; right:auto; width:820px; top:120px; }
    .ae-hed-tag { font-family:var(--lp-font-mono,"JV_JetBrainsMono",monospace); font-size:21px; font-weight:800; letter-spacing:2.5px; text-transform:uppercase; margin-bottom:6px; }
    .ae-hed-t { font-family:var(--lp-font-title,"JV_Oswald",sans-serif); font-size:58px; line-height:1.06; font-weight:900; }
    .ae-hed-s { margin-top:8px; font-size:25px; font-weight:600; color:#CBD5E1; }
    /* Apunte flecha manuscrita */
    .ae-note-txt { position:absolute; font-family:var(--lp-font-hand,"JV_Caveat",cursive); font-size:54px; line-height:1.05; font-weight:700; padding:8px 16px; border-radius:10px; background:rgba(8,12,20,0.68); }
"""


def render_aroll_efecto(
    cid: str,
    p: dict[str, Any],
    dom_id: str,
    start: float,
    dur: float,
    *,
    horizontal: bool = False,
    look_pack: dict[str, Any] | None = None,
) -> tuple[str, str, str]:
    """Compila un efecto A-roll (categoria aroll_efectos) en (html, init_js, timeline_js)."""
    pack = look_pack or obtener_look_pack("impacto_viral")
    acento = _color(p.get("acento") or pack["acento"], pack["acento"])
    ritmo = resolver_ritmo_motion(p.get("nivel_motion", "medio"))
    dm = ritmo["dur_mul"]
    tr = str(p.get("transicion") or "zoom_snap").strip().lower()
    ent_tl, sal_tl = animar_transicion(dom_id, start, dur, tr)

    # 1. AROLL CHECKLIST
    if cid == "aroll_checklist":
        items = list(p["items"])
        if not items:
            raise ValueError("aroll_checklist requiere al menos un elemento en 'items'")
        titulo = str(p.get("titulo") or "CLAVES")
        tiempos = p.get("tiempos") or []
        pos_cls = "ae-chk-h" if horizontal else "ae-chk-v"
        rows = []
        init_parts = []
        tl_parts = [ent_tl]
        step = max(0.35, (dur * 0.70) / len(items))
        for i, txt in enumerate(items):
            iid = f"{dom_id}_i{i}"
            bid = f"{dom_id}_b{i}"
            rows.append(
                f'<div id="{iid}" class="ae-chk-item" style="opacity:0.45;">'
                f'<span id="{bid}" class="ae-chk-ico"></span><span>{_esc(txt)}</span></div>'
            )
            t_hit = float(tiempos[i]) if i < len(tiempos) else (start + 0.25 + i * step)
            tl_parts.append(
                f'.to("#{iid}",{{opacity:1,duration:{0.24*dm:.3f}}}, {t_hit:.3f})'
                f'.to("#{bid}",{{backgroundColor:"#22C55E",borderColor:"#22C55E",scale:1.12,duration:{0.20*dm:.3f},ease:"back.out(2)"}},{t_hit:.3f})'
                f'.to("#{bid}",{{scale:1,duration:0.14}},{t_hit + 0.20:.3f})'
            )
            init_parts.append(f'document.getElementById("{bid}").textContent="✓";')
        tl_parts.append(sal_tl)
        markup = (
            f'<div class="ve-layer ae-stage" id="{dom_id}">'
            f'<div class="ae-glass ae-chk-box {pos_cls}">'
            f'<div class="ae-chk-hdr" style="color:{acento};">{_esc(titulo)}</div>'
            f'{"".join(rows)}</div></div>'
        )
        return markup, " ".join(init_parts), "".join(tl_parts)

    # 2. AROLL SELLO IMPACTO (reject-stamp)
    if cid == "aroll_sello_impacto":
        texto = str(p["texto"])
        subtexto = str(p.get("subtexto") or "")
        col = _color(p.get("color") or "#EF4444", "#EF4444")
        rot = float(p.get("rotacion_deg", -8.0))
        sid = f"{dom_id}_st"
        markup = (
            f'<div class="ve-layer ae-stage" id="{dom_id}"><div class="ae-stamp-wrap">'
            f'<div id="{sid}" class="ae-stamp" style="color:{col};border-color:{col};">{_esc(texto)}'
            f'{f"<div class=ae-stamp-sub>{_esc(subtexto)}</div>" if subtexto else ""}</div></div></div>'
        )
        init = f'gsap.set("#{sid}",{{scale:2.4,opacity:0,rotation:{rot - 10:.1f}}});'
        tl = (
            f"{ent_tl}"
            f'.to("#{sid}",{{scale:1,opacity:1,rotation:{rot:.1f},duration:{0.26*dm:.3f},ease:"back.out(2.1)"}},{start + 0.06:.3f})'
            f"{sal_tl}"
        )
        return markup, init, tl

    # 3. AROLL APUNTE FLECHA (pause-point / scribble)
    if cid == "aroll_apunte_flecha":
        texto = str(p["texto"])
        tx = float(p.get("objetivo_x", 0.56))
        ty = float(p.get("objetivo_y", 0.44))
        nx = float(p.get("nota_x", 0.14))
        ny = float(p.get("nota_y", 0.22))
        w_vb = 1920 if horizontal else 1080
        h_vb = 1080 if horizontal else 1920
        x1, y1 = nx * w_vb + 140, ny * h_vb + 65
        x2, y2 = tx * w_vb, ty * h_vb
        cx, cy = (x1 + x2) * 0.5 + 45, min(y1, y2) - 50
        pid = f"{dom_id}_arr"
        tid = f"{dom_id}_nt"
        path_d = f"M {x1:.1f} {y1:.1f} Q {cx:.1f} {cy:.1f} {x2:.1f} {y2:.1f}"
        markup = (
            f'<div class="ve-layer ae-stage" id="{dom_id}">'
            f'<svg viewBox="0 0 {w_vb} {h_vb}" width="100%" height="100%" style="position:absolute;inset:0;">'
            f'<path id="{pid}" d="{path_d}" fill="none" stroke="{acento}" stroke-width="8" stroke-linecap="round"/>'
            f'<circle cx="{x2:.1f}" cy="{y2:.1f}" r="14" fill="none" stroke="{acento}" stroke-width="6"/>'
            f"</svg>"
            f'<div id="{tid}" class="ae-note-txt" style="left:{nx*100:.1f}%;top:{ny*100:.1f}%;color:{acento};opacity:0;">{_esc(texto)}</div>'
            f"</div>"
        )
        init = (
            f'const _a_{dom_id}=document.getElementById("{pid}");'
            f'const _al_{dom_id}=_a_{dom_id}.getTotalLength();'
            f'gsap.set(_a_{dom_id},{{strokeDasharray:_al_{dom_id},strokeDashoffset:_al_{dom_id}}});'
        )
        tl = (
            f"{ent_tl}"
            f'.to("#{tid}",{{opacity:1,duration:{0.25*dm:.3f},ease:"power2.out"}},{start + 0.08:.3f})'
            f'.to(_a_{dom_id},{{strokeDashoffset:0,duration:{0.55*dm:.3f},ease:"power3.out"}},{start + 0.16:.3f})'
            f"{sal_tl}"
        )
        return markup, init, tl

    # 4. AROLL CUENTA FLIP (countdown-flip)
    if cid == "aroll_cuenta_flip":
        pasos = [str(x) for x in (p.get("pasos") or ["3", "2", "1"])]
        etiqueta = str(p.get("etiqueta") or "")
        vid = f"{dom_id}_fv"
        cid_card = f"{dom_id}_fc"
        step = max(0.35, dur / len(pasos))
        markup = (
            f'<div class="ve-layer ae-stage" id="{dom_id}"><div class="ae-flip-wrap">'
            f'<div id="{cid_card}" class="ae-flip-card"><div id="{vid}" class="ae-flip-val" style="color:{acento};">{_esc(pasos[0])}</div></div>'
            f'{f"<div class=ae-flip-lbl>{_esc(etiqueta)}</div>" if etiqueta else ""}</div></div>'
        )
        init = f'const _fp_{dom_id}={json.dumps(pasos)};const _fe_{dom_id}=document.getElementById("{vid}");const _fs_{dom_id}={{i:0}};'
        tl = (
            f"{ent_tl}"
            f'.to(_fs_{dom_id},{{i:{len(pasos) - 0.01:.2f},duration:{dur:.3f},ease:"none",'
            f'onUpdate:()=>{{const k=Math.min({len(pasos)-1},Math.floor(_fs_{dom_id}.i));_fe_{dom_id}.textContent=_fp_{dom_id}[k];}}}},{start:.3f})'
        )
        for i in range(len(pasos)):
            t_hit = start + i * step
            tl += f'.fromTo("#{cid_card}",{{scaleY:0.78}},{{scaleY:1,duration:0.18,ease:"back.out(2)"}},{t_hit:.3f})'
        tl += sal_tl
        return markup, init, tl

    # 5. AROLL TARJETA CRISTAL (liquid-glass-graph)
    if cid == "aroll_tarjeta_cristal":
        titulo = str(p["titulo"])
        valor = float(p["valor"])
        sufijo = str(p.get("sufijo") or "")
        prefijo = str(p.get("prefijo") or "")
        delta = str(p.get("delta") or "")
        serie = [float(v) for v in (p.get("serie") or [18, 26, 24, 42, 65, 88])]
        smin, smax = min(serie), max(serie)
        sran = (smax - smin) or 1.0
        pts = [
            (16 + (i / max(1, len(serie) - 1)) * 360, 108 - ((v - smin) / sran) * 86)
            for i, v in enumerate(serie)
        ]
        path_d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        pid = f"{dom_id}_sp"
        vid = f"{dom_id}_vl"
        pos_cls = "ae-lg-h" if horizontal else "ae-lg-v"
        t_anim = round(min(1.4 * dm, dur * 0.55), 3)
        delta_html = (
            f'<span class="ae-lg-delta" style="background:{acento}28;color:{acento};">{_esc(delta)}</span>'
            if delta
            else ""
        )
        markup = (
            f'<div class="ve-layer ae-stage" id="{dom_id}"><div class="ae-glass ae-lg-card {pos_cls}">'
            f'<div class="ae-lg-top"><div class="ae-lg-lbl">{_esc(titulo)}</div>{delta_html}</div>'
            f'<div id="{vid}" class="ae-lg-val" style="color:{acento};">0</div>'
            f'<svg viewBox="0 0 392 122" width="100%" height="118" style="margin-top:8px;">'
            f'<path id="{pid}" d="{path_d}" fill="none" stroke="{acento}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>'
            f"</svg></div></div>"
        )
        init = (
            f'const _sp_{dom_id}=document.getElementById("{pid}");'
            f'const _sl_{dom_id}=_sp_{dom_id}.getTotalLength();'
            f'gsap.set(_sp_{dom_id},{{strokeDasharray:_sl_{dom_id},strokeDashoffset:_sl_{dom_id}}});'
            f'const _sv_{dom_id}={{v:0}};'
        )
        tl = (
            f"{ent_tl}"
            f'.to(_sp_{dom_id},{{strokeDashoffset:0,duration:{t_anim},ease:"power2.out"}},{start + 0.14:.3f})'
            f'.to(_sv_{dom_id},{{v:{valor},duration:{t_anim},ease:"power3.out",'
            f'onUpdate:()=>{{document.getElementById("{vid}").textContent={json.dumps(prefijo)}+Math.round(_sv_{dom_id}.v).toLocaleString("es-ES")+{json.dumps(sufijo)};}}}},{start + 0.14:.3f})'
            f"{sal_tl}"
        )
        return markup, init, tl

    # 6. AROLL COMENTARIO POP (comment-box)
    if cid == "aroll_comentario_pop":
        autor = str(p["autor"])
        texto = str(p["texto"])
        iniciales = str(p.get("avatar_texto") or autor.lstrip("@")[:2].upper())
        tid = f"{dom_id}_ct"
        t_type = round(min(1.5 * dm, dur * 0.48), 3)
        markup = (
            f'<div class="ve-layer ae-stage" id="{dom_id}"><div class="ae-glass ae-cmt">'
            f'<div class="ae-cmt-av" style="background:{acento};">{_esc(iniciales)}</div>'
            f'<div><div class="ae-cmt-user">{_esc(autor)}</div>'
            f'<div id="{tid}" class="ae-cmt-txt"></div></div></div></div>'
        )
        init = f'const _cm_{dom_id}={json.dumps(texto)};const _cs_{dom_id}={{n:0}};'
        tl = (
            f"{ent_tl}"
            f'.to(_cs_{dom_id},{{n:{len(texto)},duration:{t_type},ease:"none",'
            f'onUpdate:()=>{{document.getElementById("{tid}").textContent=_cm_{dom_id}.slice(0,Math.round(_cs_{dom_id}.n));}}}},{start + 0.14:.3f})'
            f"{sal_tl}"
        )
        return markup, init, tl

    # 7. AROLL TITULAR SPLIT (headline-box)
    if cid == "aroll_titular_split":
        titular = str(p["titular"])
        etiqueta = str(p.get("etiqueta") or "")
        subtitulo = str(p.get("subtitulo") or "")
        bid = f"{dom_id}_hb"
        h_cls = "ae-hed-h" if horizontal else ""
        markup = (
            f'<div class="ve-layer ae-stage" id="{dom_id}">'
            f'<div id="{bid}" class="ae-glass ae-hed {h_cls}" style="border-left-color:{acento};">'
            f'{f"<div class=ae-hed-tag style=color:{acento};>{_esc(etiqueta)}</div>" if etiqueta else ""}'
            f'<div class="ae-hed-t">{_esc(titular)}</div>'
            f'{f"<div class=ae-hed-s>{_esc(subtitulo)}</div>" if subtitulo else ""}'
            f"</div></div>"
        )
        init = f'gsap.set("#{bid}",{{y:-48,opacity:0}});'
        tl = (
            f"{ent_tl}"
            f'.to("#{bid}",{{y:0,opacity:1,duration:{0.32*dm:.3f},ease:"power3.out"}},{start + 0.06:.3f})'
            f"{sal_tl}"
        )
        return markup, init, tl

    raise ValueError(f"Componente aroll_efectos no soportado: {cid}")
