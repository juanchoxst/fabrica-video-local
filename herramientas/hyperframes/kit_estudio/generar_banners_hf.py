"""
Generador de banners-capítulo inferiores (Estilo Explicador 3D Dual) para HyperFrames Pro + GSAP 3.15.

Características:
  - 100 % seek-safe (`gsap.timeline({ paused: true })`, sin rAF, sin `filter: drop-shadow`).
  - Adaptación automática oscuro ↔ claro por capítulo (blanco sobre plató oscuro, grafito `#141418` sobre crema).
  - Dos líneas con jerarquía fuerte: titular superior bold + pastilla sólida de acento abajo (o pastilla única hero).
  - Cero solapamientos entre capítulos.

Uso:
  python herramientas/hyperframes/kit_estudio/generar_banners_hf.py \
    --banners proyectos/<p>/banners.json \
    --salida proyectos/<p>/hf_video/compositions/banners.html \
    --formato 9x16
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path


def construir_banners_html(
    banners: list[dict],
    formato: str = "9x16",
    top_px: int | None = None,
) -> str:
    width, height = (1080, 1920) if formato == "9x16" else (3840, 2160)
    top_default = 1480 if formato == "9x16" else 1740
    top_pos = int(top_px if top_px is not None else top_default)
    tam1 = 76 if formato == "9x16" else 112
    tam2 = 64 if formato == "9x16" else 96
    tam_unico = 88 if formato == "9x16" else 130
    max_w = 960 if formato == "9x16" else 2800

    items_html: list[str] = []
    js_lines: list[str] = []

    ordenados = sorted(banners, key=lambda b: float(b.get("inicio", 0.0)))
    for i, b in enumerate(ordenados):
        t0 = float(b.get("inicio", 0.0))
        t1 = float(b.get("fin", t0 + 2.0))
        if i + 1 < len(ordenados):
            nxt = float(ordenados[i + 1].get("inicio", t1))
            t1 = min(t1, max(t0 + 0.05, nxt - 0.015))
        linea1 = str(b.get("linea1") or "").strip()
        linea2 = str(b.get("linea2") or "").strip()
        tema = str(b.get("tema") or "oscuro").strip().lower()
        color_caja = str(b.get("color_caja") or "#7C3AED").strip()
        color_texto_caja = str(b.get("color_texto_caja") or "#FFFFFF").strip()
        color_l1 = str(b.get("color_linea1") or ("#141418" if tema == "claro" else "#FFFFFF")).strip()
        sombra_l1 = (
            "0 2px 10px rgba(255,255,255,0.45)"
            if tema == "claro"
            else "0 4px 20px rgba(0,0,0,0.68)"
        )

        partes: list[str] = []
        if linea1:
            partes.append(
                f'        <div id="bn-l1-{i}" class="bn-l1" style="color:{html.escape(color_l1)};text-shadow:{sombra_l1}">{html.escape(linea1)}</div>'
            )
        if linea2:
            cls_caja = "bn-caja bn-caja-sola" if not linea1 else "bn-caja"
            partes.append(
                f'        <div id="bn-l2-{i}" class="{cls_caja}" style="background:{html.escape(color_caja)};color:{html.escape(color_texto_caja)}">{html.escape(linea2)}</div>'
            )
        items_html.append(f'      <div id="bn-g-{i}" class="bn-grupo">\n' + "\n".join(partes) + "\n      </div>")

        dur_in = min(0.28, max(0.08, (t1 - t0) * 0.22))
        if t0 <= 0.02:
            js_lines.append(f'tl.set("#bn-g-{i}", {{ autoAlpha: 1, y: 0, scale: 1 }}, 0);')
        else:
            js_lines.append(
                f'tl.fromTo("#bn-g-{i}", {{ autoAlpha: 0, y: 22, scale: 0.92 }}, {{ autoAlpha: 1, y: 0, scale: 1, duration: {dur_in:.3f}, ease: "back.out(1.45)" }}, {t0:.3f});'
            )
        js_lines.append(f'tl.set("#bn-g-{i}", {{ autoAlpha: 0 }}, {t1:.3f});')

    return f"""<template>
  <style>
    #root {{
      position: relative;
      width: {width}px;
      height: {height}px;
      overflow: hidden;
      pointer-events: none;
    }}
    .bn-stage {{
      position: absolute;
      left: 50%;
      top: {top_pos}px;
      transform: translateX(-50%);
      width: {max_w}px;
      display: flex;
      justify-content: center;
      align-items: flex-start;
    }}
    .bn-grupo {{
      position: absolute;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 14px;
      text-align: center;
      will-change: transform, opacity;
    }}
    .bn-l1 {{
      font-family: "JV_PlusJakarta", "JV_Montserrat", sans-serif;
      font-size: {tam1}px;
      font-weight: 800;
      line-height: 1.04;
      letter-spacing: -0.03em;
      white-space: nowrap;
    }}
    .bn-caja {{
      display: inline-block;
      padding: 14px 34px;
      border-radius: 12px;
      font-family: "JV_PlusJakarta", "JV_Montserrat", sans-serif;
      font-size: {tam2}px;
      font-weight: 800;
      line-height: 1.02;
      letter-spacing: -0.015em;
      white-space: nowrap;
      box-shadow: 0 12px 30px rgba(0, 0, 0, 0.28);
    }}
    .bn-caja-sola {{
      font-size: {tam_unico}px;
      padding: 20px 44px;
      letter-spacing: -0.02em;
    }}
  </style>

  <div id="root" data-composition-id="banners" data-width="{width}" data-height="{height}">
    <div class="bn-stage">
{chr(10).join(items_html)}
    </div>
  </div>

  <script>
    const tl = gsap.timeline({{ paused: true }});
    gsap.set(".bn-grupo", {{ autoAlpha: 0 }});
{chr(10).join("    " + ln for ln in js_lines)}
    window.__timelines["banners"] = tl;
    tl.seek(0);
  </script>
</template>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera banners-capítulo inferiores seek-safe para HyperFrames Pro.")
    parser.add_argument("--banners", required=True, help="JSON con lista de capítulos {inicio, fin, linea1, linea2, color_caja, tema}.")
    parser.add_argument("--salida", required=True, help="Ruta de salida compositions/banners.html")
    parser.add_argument("--formato", choices=["9x16", "16x9"], default="9x16")
    parser.add_argument("--top-px", type=int, default=None)
    args = parser.parse_args()

    datos = json.loads(Path(args.banners).read_text(encoding="utf-8-sig"))
    lista = datos.get("banners", datos) if isinstance(datos, dict) else datos
    html_doc = construir_banners_html(lista, formato=args.formato, top_px=args.top_px)
    out = Path(args.salida)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_doc, encoding="utf-8")
    print(f"OK: {len(lista)} banner(s) capítulo escritos en {out}")


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from registro import ejecutar

    sys.exit(ejecutar("banners", main))
