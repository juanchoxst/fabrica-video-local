"""Paneles adaptables. Todos los textos proceden del plan."""

from html import escape
import re

PALETAS = {
    "oceano": ("#14263A", "#080F1A", "#FFFFFF", "#86F5CC", "#354459"),
    "marfil": ("#FFFDF6", "#F4EADB", "#191D28", "#913D21", "#D1C4AE"),
    "tinta": ("#221A30", "#101018", "#FFF8EF", "#F8C774", "#4C425C"),
    "glaciar": ("#EFF8FC", "#DCEAF7", "#09213B", "#134FA4", "#AEC7DD"),
    "carbon": ("#161412", "#0B0A09", "#F7F2E9", "#F06A5E", "#332D28"),
    "pergamino": ("#1E1710", "#0E0A06", "#FAF3E4", "#ECC76E", "#443625"),
    "vanguardia": ("#121218", "#060608", "#FFFFFF", "#D4FF3E", "#2C2D3A"),
    "cel_pizarra": ("#1D2E42", "#101B29", "#FFF9EB", "#FFE047", "#364C66"),
}


def luminancia(color):
    canales = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return sum(
        k * (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4)
        for k, x in zip((0.2126, 0.7152, 0.0722), canales)
    )


def panel(cid, p, ident, start, dur, *, horizontal=False):
    margenes = "10% 8% 22% 8%" if horizontal else "12% 13% 35% 9%"
    altura_imagen = 56 if horizontal else 39

    def txt(key):
        return escape(str(p[key]))

    paleta = p.get("paleta", "oceano")
    if paleta not in PALETAS:
        raise ValueError("Paleta no disponible")
    fondo, fin, tinta, acento, base = PALETAS[paleta]
    color = p.get("acento", acento)
    if not re.fullmatch("#[a-fA-F0-9]{6}", color):
        raise ValueError("Color inválido")
    for tono in (fondo, fin):
        x, y = sorted((luminancia(color), luminancia(tono)))
        if (y + 0.05) / (x + 0.05) < 4.5:
            raise ValueError("Acento con contraste insuficiente. Usa el de la paleta.")

    def linea(texto):
        return f'<div data-parte style="font-size:3.35cqmin;font-weight:650;line-height:1.28;color:{color}">{texto}</div>'

    def barra(etiqueta, valor, mostrar_valor=True):
        porcentaje = float(valor)
        if not 0 <= porcentaje <= 100:
            raise ValueError("Porcentaje fuera de rango")
        medida = (
            f'<strong style="color:{color}">{porcentaje:g}%</strong>'
            if mostrar_valor
            else ""
        )
        return (
            f'<div data-parte style="display:grid;gap:1.1cqmin">'
            f'<div style="display:flex;justify-content:space-between;font-size:3.5cqmin;font-variant-numeric:tabular-nums">'
            f"<span>{escape(str(etiqueta))}</span>{medida}</div>"
            f'<div style="background:{base}"><div data-barra style="height:1.35cqmin;background:{color};width:{porcentaje}%"></div></div></div>'
        )

    fondo_css = f"linear-gradient(125deg,{fondo},{fin})"
    estilo = "display:grid;gap:2.6cqmin"
    fuente = "var(--lp-font-title, JV_Oswald, sans-serif)"
    if cid == "titulo":
        cuerpo = (
            f'<span data-parte style="width:11cqmin;height:.75cqmin;background:{color}"></span>'
            f'<div data-parte style="font:700 8.6cqmin/1.1 {fuente}">{txt("titulo")}</div>'
            + linea(txt("subtitulo"))
        )
    elif cid == "capitulo":
        fondo_css = fin
        cuerpo = (
            f'<div data-parte style="font:500 17cqmin/1 {fuente};color:{color}">{txt("numero")}</div>'
            f'<div data-parte style="border-top:.25cqmin solid {color};padding-top:2cqmin;font-size:5.5cqmin">{txt("titulo")}</div>'
        )
    elif cid == "cita":
        fondo_css = fondo
        cuerpo = (
            f'<blockquote data-parte style="margin:0;border-left:.65cqmin solid {color};padding-left:4cqmin;'
            f'font:italic 5.55cqmin/1.2 Georgia,serif">«{txt("texto")}»</blockquote>'
            + linea(txt("fuente"))
        )
    elif cid == "comparacion":
        estilo += ";grid-template-columns:repeat(auto-fit,minmax(min(100%,42cqmin),1fr));gap:4cqmin"
        cuerpo = "".join(
            f'<div data-parte style="border-top:.5cqmin solid {tono};padding-top:2cqmin;color:{tono}">{txt(key)}</div>'
            for key, tono in (("izquierda", tinta), ("derecha", color))
        )
    elif cid == "progreso":
        cuerpo = (
            f'<div data-parte style="font:600 13cqmin/1.1 {fuente};color:{color}">{float(p["valor"]):g}%</div>'
            + barra(p["titulo"], p["valor"], mostrar_valor=False)
        )
    elif cid == "grafico_barras":
        if not isinstance(p["datos"], dict) or not 1 <= len(p["datos"]) <= 4:
            raise ValueError("Usa 1–4 indicadores")
        cuerpo = "".join(barra(k, v) for k, v in p["datos"].items())
    elif cid == "secuencia":
        if not isinstance(p["pasos"], list) or not 1 <= len(p["pasos"]) <= 4:
            raise ValueError("Usa 1–4 pasos")
        cuerpo = "".join(
            f'<div data-parte style="display:flex;gap:3cqmin;align-items:baseline;font-size:3.7cqmin">'
            f'<span style="font:500 5cqmin {fuente};color:{color}">{i:02}</span>{escape(str(t))}</div>'
            for i, t in enumerate(p["pasos"], 1)
        )
    elif cid == "imagen":
        fondo_css = fin
        cuerpo = (
            f'<img data-parte src="{txt("imagen")}" alt="" style="width:100%;height:{altura_imagen}cqh;object-fit:contain">'
            + linea(txt("credito"))
        )
    else:
        raise ValueError(cid)

    markup = (
        f'<div class="ve-layer" id="{ident}" style="background:{fondo_css};container-type:size;color:{tinta}">'
        f'<div style="position:absolute;inset:{margenes};display:flex;flex-direction:column;justify-content:center;'
        f'font:750 5.2cqmin/1.16 var(--lp-font-body, JV_Montserrat, sans-serif);overflow-wrap:anywhere">'
        f'<div style="{estilo}">{cuerpo}</div></div></div>'
    )
    tiempo = min(0.24, dur * 0.18)
    entrada = {
        "cita": "x:-20",
        "imagen": "scale:.975",
        "capitulo": "y:34",
        "comparacion": "x:24",
        "secuencia": "x:-16",
    }.get(cid, "y:18")
    escalonado = min(0.34, dur * 0.22)
    timeline = (
        f'tl.to("#{ident}",{{opacity:1,duration:{tiempo}}},{start})'
        f'.from("#{ident} [data-parte]",{{opacity:0,{entrada},duration:{tiempo},stagger:{{amount:{escalonado}}},ease:"power2.out"}},{start})'
    )
    if cid in ("grafico_barras", "progreso"):
        timeline += (
            f'.from("#{ident} [data-barra]",{{scaleX:0,transformOrigin:"left center",duration:{min(0.65, dur * 0.4)},'
            f'stagger:{{amount:{escalonado}}},ease:"power2.out"}},{start + tiempo / 2})'
        )
    timeline += (
        f'.to("#{ident}",{{opacity:0,duration:{tiempo}}},{start + dur - tiempo});'
    )
    return markup, "", timeline
