"""
Generador automático de subtítulos palabra por palabra V3 (Whisper JSON -> HyperFrames).
Nivel Cine / Editorial (adiós caja negra CapCut por defecto):
  - 4 estilos profesionales (`cine_editorial` por defecto sin caja, `netflix_sobrio`, `viral_limpio`, `clasico_caja`).
  - Scrim degradado óptico suave en el tercio inferior para legibilidad 100 % sin tapar el arte.
  - Micro-animación física GSAP seek-safe (`y`, `autoAlpha`, énfasis orgánico de palabra clave).
  - CERO solapamientos entre grupos (`hide_at <= next_start - 0.01s`) con validación automática.
  - Segmentación semántica: nunca deja preposiciones/artículos colgados al final del grupo.
  - CERO `filter: drop-shadow` para velocidad máxima GPU en Chromium/HyperFrames.
"""
import argparse
import html
import json
import re
from pathlib import Path

ROOT_ESTUDIO = Path(__file__).resolve().parents[3]

CONECTORES_COLGADOS = {
    "a", "al", "con", "de", "del", "el", "en", "la", "las", "lo", "los",
    "o", "para", "pero", "por", "que", "se", "sin", "su", "sus", "un",
    "una", "unos", "unas", "y", "e", "ni", "mi", "tu",
}

ESTILOS_SUBTITULOS = (
    "cine_editorial",
    "netflix_sobrio",
    "viral_limpio",
    "clasico_caja",
    "tech_editorial",
)


def agrupar_palabras(palabras: list[dict], max_palabras: int = 4, max_chars: int = 24) -> list[list[dict]]:
    grupos: list[list[dict]] = []
    actual: list[dict] = []
    for p in palabras:
        txt = (p.get("palabra") or p.get("word") or "").strip()
        if not txt:
            continue
        inicio = float(p.get("inicio", p.get("start", 0.0)))
        fin = float(p.get("fin", p.get("end", inicio + 0.18)))
        if fin <= inicio:
            fin = inicio + 0.12
        item = {"t": txt, "s": inicio, "e": fin}
        cand = actual + [item]
        largo = len(" ".join(x["t"] for x in cand))
        pausa = bool(actual) and (inicio - actual[-1]["e"] > 0.36)
        cierra_frase = bool(actual) and actual[-1]["t"][-1] in ".?!;:"
        cierra_coma = bool(actual) and actual[-1]["t"][-1] == "," and len(actual) >= 2

        if actual and (len(cand) > max_palabras or largo > max_chars or pausa or cierra_frase or cierra_coma):
            ultimo_limpio = actual[-1]["t"].lower().strip(".,;:?!¿¡")
            if len(actual) >= 2 and ultimo_limpio in CONECTORES_COLGADOS and not pausa and not cierra_frase:
                movido = actual.pop()
                grupos.append(actual)
                actual = [movido, item]
            else:
                grupos.append(actual)
                actual = [item]
        else:
            actual = cand
    if actual:
        grupos.append(actual)
    return grupos


def validar_sin_solapamientos(intervalos: list[tuple[float, float]]) -> tuple[bool, int]:
    solapes = 0
    for i in range(len(intervalos) - 1):
        if intervalos[i][1] > intervalos[i + 1][0] + 1e-4:
            solapes += 1
    return (solapes == 0, solapes)


def _css_estilo(estilo: str, font_size: str, color_base: str) -> tuple[str, str]:
    """Devuelve (css_pill, scrim_html) según el preset tipográfico elegido."""
    if estilo == "clasico_caja":
        css = f"""
    .sub-pill {{
      position: absolute;
      display: inline-flex;
      flex-wrap: wrap;
      justify-content: center;
      column-gap: 20px;
      row-gap: 6px;
      padding: 13px 28px;
      border-radius: 18px;
      background: rgba(8, 14, 24, 0.78);
      border: 1.5px solid rgba(243, 220, 152, 0.24);
      box-shadow: 0 10px 26px rgba(0, 0, 0, 0.48);
      font-family: "JV_Montserrat", "Montserrat", sans-serif;
      font-size: {font_size};
      font-weight: 900;
      line-height: 1.16;
      letter-spacing: 0.01em;
      color: {color_base};
      text-align: center;
      text-shadow: 0 3px 10px rgba(0, 0, 0, 0.72);
    }}"""
        return css, ""

    if estilo == "netflix_sobrio":
        css = f"""
    .sub-scrim {{
      position: absolute;
      left: 0; right: 0; bottom: 0;
      height: 40%;
      background: linear-gradient(180deg, rgba(6,8,12,0) 0%, rgba(6,8,12,0.52) 52%, rgba(6,8,12,0.82) 100%);
      pointer-events: none;
    }}
    .sub-pill {{
      position: absolute;
      display: inline-flex;
      flex-wrap: wrap;
      justify-content: center;
      column-gap: 16px;
      row-gap: 6px;
      padding: 4px 12px;
      background: transparent;
      font-family: "JV_PlusJakarta", "JV_Montserrat", sans-serif;
      font-size: {font_size};
      font-weight: 700;
      line-height: 1.22;
      letter-spacing: 0.015em;
      color: {color_base};
      text-align: center;
      text-shadow: 0 2px 6px rgba(0,0,0,0.92), 0 6px 22px rgba(0,0,0,0.78), 0 0 2px rgba(0,0,0,0.95);
    }}"""
        return css, '    <div class="sub-scrim"></div>\n'

    if estilo == "viral_limpio":
        css = f"""
    .sub-scrim {{
      position: absolute;
      left: 0; right: 0; bottom: 0;
      height: 38%;
      background: linear-gradient(180deg, rgba(5,7,11,0) 0%, rgba(5,7,11,0.44) 55%, rgba(5,7,11,0.74) 100%);
      pointer-events: none;
    }}
    .sub-pill {{
      position: absolute;
      display: inline-flex;
      flex-wrap: wrap;
      justify-content: center;
      column-gap: 20px;
      row-gap: 6px;
      padding: 4px 10px;
      background: transparent;
      font-family: "JV_ArchivoBlack", "JV_Montserrat", sans-serif;
      font-size: {font_size};
      font-weight: 900;
      text-transform: uppercase;
      line-height: 1.12;
      letter-spacing: 0.01em;
      color: {color_base};
      text-align: center;
      -webkit-text-stroke: 3px rgba(6, 9, 14, 0.92);
      paint-order: stroke fill;
      text-shadow: 0 6px 0 rgba(4, 7, 12, 0.88), 0 12px 24px rgba(0, 0, 0, 0.72);
    }}"""
        return css, '    <div class="sub-scrim"></div>\n'

    if estilo == "tech_editorial":
        css = f"""
    .sub-pill {{
      position: absolute;
      display: inline-flex;
      flex-wrap: wrap;
      justify-content: center;
      align-items: baseline;
      column-gap: 14px;
      row-gap: 6px;
      padding: 6px 14px;
      background: transparent;
      font-family: "JV_PlusJakarta", "JV_Montserrat", sans-serif;
      font-size: {font_size};
      font-weight: 700;
      line-height: 1.24;
      letter-spacing: -0.015em;
      color: {color_base};
      text-align: center;
    }}
    .sub-pill.tema-oscuro {{
      color: #FFFFFF;
      text-shadow: 0 2px 12px rgba(0,0,0,0.72);
    }}
    .sub-pill.tema-claro {{
      color: #141418;
      text-shadow: 0 1px 6px rgba(255,255,255,0.65);
    }}
    .sub-pill.tema-oscuro .sub-w-inactiva {{
      color: rgba(255,255,255,0.62);
    }}
    .sub-pill.tema-claro .sub-w-inactiva {{
      color: rgba(20,20,24,0.48);
    }}
    .sub-w-serif {{
      font-family: "JV_PlayfairItalic", "JV_Playfair", Georgia, serif;
      font-style: italic;
      font-weight: 700;
      letter-spacing: 0.005em;
      font-size: 1.08em;
      padding: 2px 14px 4px 14px;
      border-radius: 6px;
    }}"""
        return css, ""

    # cine_editorial (nuevo estándar oficial: limpio, sin caja pesada, máxima jerarquía visual)
    css = f"""
    .sub-scrim {{
      position: absolute;
      left: 0; right: 0; bottom: 0;
      height: 42%;
      background: linear-gradient(180deg, rgba(6,8,12,0) 0%, rgba(6,8,12,0.42) 48%, rgba(6,8,12,0.78) 100%);
      pointer-events: none;
    }}
    .sub-pill {{
      position: absolute;
      display: inline-flex;
      flex-wrap: wrap;
      justify-content: center;
      column-gap: 18px;
      row-gap: 6px;
      padding: 6px 14px;
      background: transparent;
      font-family: "JV_Montserrat", "JV_PlusJakarta", sans-serif;
      font-size: {font_size};
      font-weight: 800;
      line-height: 1.18;
      letter-spacing: -0.005em;
      color: {color_base};
      text-align: center;
      text-shadow: 0 2px 4px rgba(0,0,0,0.95), 0 6px 20px rgba(0,0,0,0.84), 0 14px 36px rgba(0,0,0,0.62);
    }}"""
    return css, '    <div class="sub-scrim"></div>\n'


def cargar_diccionario(ruta: str | Path | None = None) -> dict[str, str]:
    cand = Path(ruta) if ruta else (ROOT_ESTUDIO / "recursos" / "diccionario_estudio.json")
    if not cand.is_file():
        return {}
    data = json.loads(cand.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict) and isinstance(data.get("reemplazos"), dict):
        data = data["reemplazos"]
    return {str(k).strip().lower(): str(v).strip() for k, v in data.items() if str(k).strip()}


def aplicar_diccionario(palabras: list[dict], dicc: dict[str, str]) -> list[dict]:
    if not dicc:
        return palabras
    out: list[dict] = []
    for p in palabras:
        item = dict(p)
        clave = "palabra" if "palabra" in item else "word"
        raw = str(item.get(clave) or "")
        m = re.match(r"^([^\wÁÉÍÓÚÜÑáéíóúüñ]*)([\wÁÉÍÓÚÜÑáéíóúüñ-]+)([^\wÁÉÍÓÚÜÑáéíóúüñ]*)$", raw.strip())
        if m:
            pref, nucleo, suf = m.groups()
            rep = dicc.get(nucleo.lower())
            if rep:
                esp = " " if raw.startswith(" ") else ""
                item[clave] = f"{esp}{pref}{rep}{suf}"
        out.append(item)
    return out


def parsear_palabras_clave(raw: str) -> dict[str, str | None]:
    """Admite 'ia,gratis' o 'ia:#7C3AED,gratis:#15803D' devolviendo {palabra_norm: color|None}."""
    res: dict[str, str | None] = {}
    for item in (raw or "").split(","):
        s = item.strip()
        if not s:
            continue
        if ":" in s:
            pal, col = s.rsplit(":", 1)
            pal = pal.strip().lower()
            col = col.strip()
            if pal:
                res[pal] = col if col.startswith("#") else None
        else:
            res[s.lower()] = None
    return res


def parsear_temas_tiempo(raw: str | None) -> list[tuple[float, str]]:
    """Parsea '0:oscuro,5.6:claro' en lista ordenada [(t, tema), ...]."""
    out: list[tuple[float, str]] = []
    if not raw:
        return out
    for item in raw.split(","):
        s = item.strip()
        if ":" not in s:
            continue
        t_str, tema = s.split(":", 1)
        try:
            t_val = float(t_str.strip())
        except ValueError:
            continue
        tm = tema.strip().lower()
        if tm in ("oscuro", "claro"):
            out.append((t_val, tm))
    return sorted(out, key=lambda x: x[0])


def _tema_en_tiempo(t: float, temas: list[tuple[float, str]]) -> str:
    actual = "oscuro"
    for ts, tm in temas:
        if t >= ts - 0.02:
            actual = tm
        else:
            break
    return actual


def construir_html(
    grupos: list[list[dict]],
    formato: str = "9x16",
    color_activo: str = "#F3DC98",
    color_base: str = "#FFFFFF",
    estilo: str = "cine_editorial",
    top_px: int | None = None,
    palabras_clave: set[str] | dict[str, str | None] | None = None,
    color_clave: str = "#FF7A59",
    temas_tiempo: list[tuple[float, str]] | None = None,
) -> tuple[str, int]:
    if estilo not in ESTILOS_SUBTITULOS:
        raise ValueError(f"Estilo de subtítulos inválido '{estilo}'. Válidos: {', '.join(ESTILOS_SUBTITULOS)}")

    width, height = (1080, 1920) if formato == "9x16" else (3840, 2160)
    if estilo == "tech_editorial":
        top_default = 236 if formato == "9x16" else 160
    else:
        top_default = 1288 if formato == "9x16" else 1730
    top_pos = f"{int(top_px if top_px is not None else top_default)}px"
    if estilo == "tech_editorial":
        font_size = "50px" if formato == "9x16" else "92px"
    else:
        font_size = (
            ("62px" if estilo == "viral_limpio" else "56px")
            if formato == "9x16"
            else ("112px" if estilo == "viral_limpio" else "102px")
        )
    max_width = "920px" if formato == "9x16" else "2960px"
    if isinstance(palabras_clave, dict):
        claves_map = {k.strip().lower(): v for k, v in palabras_clave.items() if k.strip()}
    else:
        claves_map = {c.strip().lower(): None for c in (palabras_clave or set()) if c.strip()}
    temas_ord = sorted(temas_tiempo or [], key=lambda x: x[0])

    bloques_html: list[str] = []
    js_lines: list[str] = []
    intervalos: list[tuple[float, float]] = []

    escala_activa = 1.075 if estilo == "viral_limpio" else (1.03 if estilo == "netflix_sobrio" else 1.05)

    for gi, g in enumerate(grupos):
        g_start = g[0]["s"]
        g_end = g[-1]["e"]
        if gi + 1 < len(grupos):
            next_start = grupos[gi + 1][0]["s"]
            hide_at = min(g_end + 0.04, next_start - 0.010)
            if hide_at <= g_start + 0.02:
                hide_at = max(g_start + 0.02, next_start - 0.005)
        else:
            hide_at = g_end + 0.06
        intervalos.append((g_start, hide_at))

        tema_g = _tema_en_tiempo(g_start, temas_ord) if estilo == "tech_editorial" else "oscuro"
        color_texto_g = "#141418" if (estilo == "tech_editorial" and tema_g == "claro") else color_base
        color_inactiva_g = (
            "rgba(20,20,24,0.44)" if (estilo == "tech_editorial" and tema_g == "claro") else "rgba(255,255,255,0.52)"
        )
        # En tech_editorial: si el grupo no tiene palabra clave explícita, la palabra más larga del grupo toma estilo serif italic
        idx_serif_auto = -1
        if estilo == "tech_editorial":
            tiene_clave_g = any(
                w["t"].lower().strip(".,;:?!¿¡\"'()") in claves_map for w in g
            )
            if not tiene_clave_g and g:
                idx_serif_auto = max(range(len(g)), key=lambda idx: len(g[idx]["t"].strip(".,;:?!¿¡")))

        spans = []
        for wi, w in enumerate(g):
            wid = f"sub-w-{gi}-{wi}"
            limpio_w = w["t"].lower().strip(".,;:?!¿¡\"'()")
            es_clave = limpio_w in claves_map
            col_clave_w = (claves_map.get(limpio_w) or color_clave) if es_clave else color_activo
            w_s = max(g_start, min(w["s"], hide_at - 0.005))

            if estilo == "tech_editorial":
                es_destacada = es_clave or (wi == idx_serif_auto)
                cls_extra = " sub-w-serif" if es_destacada else ""
                spans.append(f'<span id="{wid}" class="sub-w sub-w-inactiva{cls_extra}">{html.escape(w["t"])}</span>')
                if es_destacada:
                    bg_pill = col_clave_w if es_clave else (color_activo if color_activo != "#F3DC98" else "#7C3AED")
                    js_lines.append(
                        f'tl.to("#{wid}", {{ color: "#FFFFFF", backgroundColor: "{bg_pill}", scale: 1.04, duration: 0.08, ease: "power2.out" }}, {w_s:.3f});'
                    )
                else:
                    js_lines.append(
                        f'tl.to("#{wid}", {{ color: "{color_texto_g}", duration: 0.07, ease: "power2.out" }}, {w_s:.3f});'
                    )
            else:
                esc_w = (escala_activa + 0.04) if es_clave else escala_activa
                cls_extra = " sub-w-clave" if es_clave else ""
                spans.append(f'<span id="{wid}" class="sub-w{cls_extra}">{html.escape(w["t"])}</span>')
                if estilo == "clasico_caja":
                    js_lines.append(
                        f'tl.set("#{wid}", {{ color: "{col_clave_w}", scale: {1.07 if es_clave else 1.035:.3f} }}, {w_s:.3f});'
                    )
                else:
                    js_lines.append(
                        f'tl.to("#{wid}", {{ color: "{col_clave_w}", scale: {esc_w:.3f}, y: -2, duration: 0.07, ease: "power2.out" }}, {w_s:.3f});'
                    )
                if wi + 1 < len(g):
                    next_w_s = max(w_s + 0.005, min(g[wi + 1]["s"], hide_at - 0.004))
                    js_lines.append(
                        f'tl.set("#{wid}", {{ color: "{color_base}", scale: 1.0, y: 0 }}, {next_w_s:.3f});'
                    )
        cls_tema = f" tema-{tema_g}" if estilo == "tech_editorial" else ""
        bloques_html.append(
            f'      <div id="sub-g-{gi}" class="sub-pill{cls_tema}">{" ".join(spans)}</div>'
        )
        dur_in = min(0.11, max(0.04, (hide_at - g_start) * 0.28))
        if estilo == "clasico_caja":
            js_lines.append(f'tl.set("#sub-g-{gi}", {{ autoAlpha: 1, y: 0 }}, {g_start:.3f});')
        elif estilo == "tech_editorial":
            js_lines.append(
                f'tl.fromTo("#sub-g-{gi}", {{ autoAlpha: 0, y: 8 }}, {{ autoAlpha: 1, y: 0, duration: {dur_in:.3f}, ease: "power3.out" }}, {g_start:.3f});'
            )
            # Asegurar estado inactivo inicial limpio para palabras futuras del grupo
            if g:
                ids_g = ", ".join(f'"#sub-w-{gi}-{wi}"' for wi in range(len(g)))
                js_lines.insert(0, f'gsap.set([{ids_g}], {{ color: "{color_inactiva_g}", backgroundColor: "rgba(0,0,0,0)" }});')
        else:
            js_lines.append(
                f'tl.fromTo("#sub-g-{gi}", {{ autoAlpha: 0, y: 12 }}, {{ autoAlpha: 1, y: 0, duration: {dur_in:.3f}, ease: "power3.out" }}, {g_start:.3f});'
            )
        js_lines.append(f'tl.set("#sub-g-{gi}", {{ autoAlpha: 0 }}, {hide_at:.3f});')

    ok, n_solapes = validar_sin_solapamientos(intervalos)
    if not ok:
        raise RuntimeError(f"Error QA subtítulos: se detectaron {n_solapes} solapamientos.")

    css_pill, scrim_html = _css_estilo(estilo, font_size, color_base)

    html_doc = f"""<template>
  <style>
    #root {{
      position: relative;
      width: {width}px;
      height: {height}px;
      overflow: hidden;
      pointer-events: none;
    }}
    .sub-stage {{
      position: absolute;
      left: 50%;
      top: {top_pos};
      transform: translateX(-50%);
      width: {max_width};
      display: flex;
      justify-content: center;
      align-items: center;
    }}
{css_pill}
    .sub-w {{
      display: inline-block;
      color: {color_base};
      padding: 0 2px;
      will-change: transform;
    }}
  </style>

  <div id="root" data-composition-id="subtitulos" data-width="{width}" data-height="{height}" data-estilo="{estilo}">
{scrim_html}    <div class="sub-stage">
{chr(10).join(bloques_html)}
    </div>
  </div>

  <script>
    const tl = gsap.timeline({{ paused: true }});
    gsap.set(".sub-pill", {{ autoAlpha: 0 }});
{chr(10).join("    " + ln for ln in js_lines)}
    window.__timelines["subtitulos"] = tl;
    tl.seek(0);
  </script>
</template>
"""
    return html_doc, n_solapes


def main() -> None:
    parser = argparse.ArgumentParser(description="Convierte Whisper JSON a subtítulos HyperFrames V3 en zona segura.")
    parser.add_argument("--palabras", required=True, help="Ruta a locucion_completa_palabras.json")
    parser.add_argument("--salida", required=True, help="Ruta de salida compositions/subtitulos.html")
    parser.add_argument("--formato", choices=["9x16", "16x9"], default="9x16")
    parser.add_argument("--estilo", choices=ESTILOS_SUBTITULOS, default="cine_editorial")
    parser.add_argument("--max-palabras", type=int, default=4)
    parser.add_argument("--max-chars", type=int, default=24)
    parser.add_argument("--color-activo", default="#F3DC98")
    parser.add_argument("--color-clave", default="#FF7A59", help="Color acento para --palabras-clave.")
    parser.add_argument("--palabras-clave", default="", help="Lista separada por comas de palabras de impacto (admite palabra:#HEX).")
    parser.add_argument("--temas-tiempo", default="", help="Cambios de tema en tech_editorial (ej. '0:oscuro,5.6:claro').")
    parser.add_argument("--top-px", type=int, default=None, help="Altura vertical personalizada en px (defecto 1288 en 9x16, 236 en tech_editorial).")
    parser.add_argument("--diccionario", default=None, help="JSON de reemplazos ortográficos (por defecto usa recursos/diccionario_estudio.json si existe).")
    args = parser.parse_args()

    datos = json.loads(Path(args.palabras).read_text(encoding="utf-8-sig"))
    palabras = datos.get("palabras", datos) if isinstance(datos, dict) else datos
    dicc = cargar_diccionario(args.diccionario)
    palabras = aplicar_diccionario(palabras, dicc)
    claves = parsear_palabras_clave(args.palabras_clave)
    temas = parsear_temas_tiempo(args.temas_tiempo)
    grupos = agrupar_palabras(palabras, max_palabras=args.max_palabras, max_chars=args.max_chars)
    out = Path(args.salida)
    out.parent.mkdir(parents=True, exist_ok=True)
    html_doc, n_solapes = construir_html(
        grupos,
        formato=args.formato,
        color_activo=args.color_activo,
        estilo=args.estilo,
        top_px=args.top_px,
        palabras_clave=claves,
        color_clave=args.color_clave,
        temas_tiempo=temas,
    )
    out.write_text(html_doc, encoding="utf-8")
    print(f"OK: {len(grupos)} grupos de subtítulos V3 ({args.estilo}) escritos en {out} | QA_SUBTITULOS: OK ({n_solapes} solapamientos)")


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from registro import ejecutar, anotar
    sys.exit(ejecutar("subtitulos", main))
