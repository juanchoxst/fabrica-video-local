"""Plantilla reutilizable de Manim CE conectada a los 4 Look Packs oficiales del estudio.

Genera gráficas de datos limpias (barras animadas o curva comparativa) en 1080x1920 (9x16)
o 1920x1080 (16x9) a 30 fps listas para integrar como <video> en HyperFrames (Estilo #4).

Uso:
  herramientas/manim/.venv/Scripts/python.exe herramientas/manim/grafica_pro.py `
    --datos datos.json --salida clip_grafica.mp4 --formato 9x16 --look-pack radar_tecnico

Formato de datos.json:
  {
    "tipo": "barras",
    "titulo": "Coste por unidad",
    "unidad": "%",
    "items": [{"etiqueta": "2020", "valor": 32}, {"etiqueta": "2026", "valor": 84, "destacar": true}]
  }
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "herramientas" / "visual_engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "herramientas" / "visual_engine"))

from look_packs import obtener_look_pack


def paleta_manim_desde_pack(look_pack: str = "radar_tecnico") -> dict[str, str]:
    """Extrae colores exactos del Look Pack oficial para Manim CE."""
    p = obtener_look_pack(look_pack)
    return {
        "id": p["id"],
        "fondo": p["fondo"],
        "tinta": p["tinta"],
        "tinta_suave": p["tinta_suave"],
        "acento": p["acento"],
        "acento_2": p["acento_2"],
    }


def construir_codigo_escena(datos: dict[str, Any], paleta: dict[str, str], formato: str = "9x16") -> str:
    """Genera un archivo de escena Manim determinista y limpio a partir del JSON de datos."""
    titulo = str(datos.get("titulo") or "Comparativa").strip()
    unidad = str(datos.get("unidad") or "").strip()
    items = datos.get("items") or []
    if not items:
        raise ValueError("datos.json debe incluir una lista no vacía 'items'.")

    max_v = max(float(x.get("valor", 0.0)) for x in items) or 1.0
    vertical = formato == "9x16"
    fw = 9.0 if vertical else 14.22
    fh = 16.0 if vertical else 8.0

    payload = json.dumps(
        {
            "titulo": titulo,
            "unidad": unidad,
            "items": items,
            "max_v": max_v,
            "paleta": paleta,
            "vertical": vertical,
            "fw": fw,
            "fh": fh,
        },
        ensure_ascii=False,
    )

    return f"""from manim import *
import json

CFG = json.loads({payload!r})

class GraficaEstudioPro(Scene):
    def construct(self):
        pal = CFG["paleta"]
        self.camera.background_color = pal["fondo"]
        self.camera.frame_width = CFG["fw"]
        self.camera.frame_height = CFG["fh"]

        titulo = Text(CFG["titulo"], font_size=44 if CFG["vertical"] else 48, color=pal["tinta"], weight=BOLD)
        titulo.to_edge(UP, buff=1.8 if CFG["vertical"] else 0.7)
        linea_tit = Line(LEFT * 2.2, RIGHT * 2.2, color=pal["acento"], stroke_width=4).next_to(titulo, DOWN, buff=0.22)
        self.play(FadeIn(titulo, shift=UP * 0.25), Create(linea_tit), run_time=0.55)

        items = CFG["items"][:6]
        max_v = max(float(CFG["max_v"]), 1e-6)
        n = len(items)
        ancho_total = (CFG["fw"] - 1.6) if CFG["vertical"] else (CFG["fw"] - 3.2)
        ancho_barra = min(1.35, (ancho_total / max(n, 1)) * 0.62)
        espacio = ancho_total / max(n, 1)
        alto_max = 5.4 if CFG["vertical"] else 4.2
        base_y = -1.6 if CFG["vertical"] else -2.3

        eje = Line(LEFT * (ancho_total * 0.54), RIGHT * (ancho_total * 0.54), color=pal["tinta_suave"], stroke_width=2)
        eje.move_to([0, base_y, 0])
        self.play(Create(eje), run_time=0.35)

        anims = []
        for idx, it in enumerate(items):
            val = float(it.get("valor", 0.0))
            etiq = str(it.get("etiqueta", f"Item {{idx+1}}"))
            dest = bool(it.get("destacar", idx == n - 1))
            h = max(0.18, (val / max_v) * alto_max)
            x = -ancho_total * 0.5 + espacio * (idx + 0.5)
            col = pal["acento"] if dest else pal["tinta_suave"]

            barra = RoundedRectangle(
                corner_radius=0.10, width=ancho_barra, height=h,
                fill_color=col, fill_opacity=0.92 if dest else 0.55,
                stroke_color=pal["acento"] if dest else pal["tinta_suave"], stroke_width=2,
            )
            barra.move_to([x, base_y + h * 0.5, 0])

            lbl = Text(etiq, font_size=26, color=pal["tinta"]).next_to(barra, DOWN, buff=0.24)
            txt_v = f"{{val:g}}{{CFG['unidad']}}"
            num = Text(txt_v, font_size=30 if dest else 26, color=pal["acento"] if dest else pal["tinta"], weight=BOLD)
            num.next_to(barra, UP, buff=0.20)
            anims.append(AnimationGroup(GrowFromEdge(barra, DOWN), FadeIn(lbl, shift=UP * 0.1), FadeIn(num, shift=UP * 0.12)))

        self.play(LaggedStart(*anims, lag_ratio=0.18), run_time=1.8)
        self.wait(1.6)
"""


def renderizar_grafica(datos_path: Path, salida_mp4: Path, *, formato: str = "9x16", look_pack: str = "radar_tecnico") -> Path:
    datos = json.loads(datos_path.read_text(encoding="utf-8-sig"))
    paleta = paleta_manim_desde_pack(look_pack)
    codigo = construir_codigo_escena(datos, paleta, formato=formato)
    manim_py = ROOT / "herramientas" / "manim" / ".venv" / "Scripts" / "python.exe"
    exe = str(manim_py) if manim_py.is_file() else sys.executable

    w, h = (1080, 1920) if formato == "9x16" else (1920, 1080)
    salida_mp4 = salida_mp4.resolve()
    salida_mp4.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="manim_pro_") as td:
        tdir = Path(td)
        sc = tdir / "escena.py"
        sc.write_text(codigo, encoding="utf-8")
        cmd = [
            exe, "-m", "manim", "render",
            "--fps", "30",
            "-r", f"{w},{h}",
            "--media_dir", str(tdir / "media"),
            "-o", str(salida_mp4),
            str(sc), "GraficaEstudioPro",
        ]
        subprocess.run(cmd, check=True)
    return salida_mp4


def main() -> int:
    ap = argparse.ArgumentParser(description="Generador de gráficas Manim CE conectado a los 4 Look Packs.")
    ap.add_argument("--datos", required=True, type=Path, help="JSON de datos.")
    ap.add_argument("--salida", required=True, type=Path, help="MP4 destino (30 fps).")
    ap.add_argument("--formato", choices=("9x16", "16x9"), default="9x16")
    ap.add_argument("--look-pack", default="radar_tecnico")
    args = ap.parse_args()
    out = renderizar_grafica(args.datos.resolve(), args.salida.resolve(), formato=args.formato, look_pack=args.look_pack)
    print(f"[Manim Pro] OK: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
