"""Comprueba la elección de formato oficial contra los planos programados y el montaje real.

Catálogo oficial vigente (4 Formatos Claros):
  1: Documental / Explicador en Movimiento Real (vídeo real, mapas neón, documentos y evidencia)
  2: Narrativa Visual Cinematográfica (Biblia / historias con clips hero + museos CC0)
  3: Animación (Motion 3D Three.js, Ilustración 2.5D con profundidad GPU, Blender PBR o Manim CE)
  4: Cámara Real + Gráficos y Prédicas (A-roll real con bokeh RVM/SAM, recortes de prédicas y apoyos)

Excepción explícita (nunca automática): estilo = "texto_2d".
"""

import json
import math
import re
import sys
from pathlib import Path
from marcas import obtener
from revision_plan import cargar_plan

BASE = Path(__file__).resolve().parent
if str(BASE / "visual_engine") not in sys.path:
    sys.path.insert(0, str(BASE / "visual_engine"))

RUTAS = {
    1: "Documental / Explicador en Movimiento Real",
    2: "Narrativa Visual Cinematográfica (Biblia / Historias)",
    3: "Animación (3D Three.js / 2.5D Ilustrada / Blender / Manim)",
    4: "Cámara Real + Gráficos y Prédicas",
}

TIPOS = {
    1: {"video", "mapa", "archivo", "documento", "diagrama", "objeto", "cine3d", "presentador", "capas", "custom"},
    2: {"video", "ilustracion", "capas", "archivo", "objeto", "cine3d", "mapa", "custom"},
    3: {"video", "ilustracion", "capas", "objeto", "cine3d", "diagrama", "mapa", "custom"},
    4: {"presentador", "video", "archivo", "documento", "mapa", "diagrama", "custom"},
}


def cobertura(intervalos):
    total = fin = 0
    for a, b in sorted(intervalos):
        total += max(0, b - max(fin, a))
        fin = max(fin, b)
    return total


def _validar_archivo_hf(hf: Path, rel: str) -> bool:
    f = (hf / rel).resolve()
    return f.is_relative_to(hf.resolve()) and f.is_file() and f.stat().st_size > 0


def comprobar(plan, hf=None):
    ruta = plan.get("estilo")
    if plan.get("look_pack"):
        from look_packs import obtener_look_pack

        obtener_look_pack(plan.get("look_pack"))

    if ruta == "texto_2d":
        return {"estilo": "texto_2d", "look_pack": plan.get("look_pack") or "prensa_archivo"}
    if type(ruta) is not int or ruta not in RUTAS:
        raise ValueError(
            "Falta formato (1–4) en el plan. Confirma la elección con el usuario antes de exportar."
        )
    dur = float(plan["duracion_total"]) - obtener(plan.get("marca", "ninguna")).get(
        "segundos", 0
    )
    if not math.isfinite(dur) or dur <= 0:
        raise ValueError("Duración inválida")
    index = (hf / "index.html").read_text(encoding="utf-8-sig") if hf else ""
    clips = re.findall(r"<(?:video|img|div)\b[^>]*>", index, re.I)
    intervalos = []

    for sc in plan["escenas"]:
        motor = sc.get("motor")
        params = sc.get("params") or {}
        comp = sc.get("componente")
        tipo = sc.get(
            "visual",
            {"mapa": "mapa", "video": "video", "custom": "custom", "blender": "cine3d", "threejs": "objeto"}.get(motor),
        )

        # Clasificación automática de componentes activos
        if comp in ("evidencia_split", "dato_sobre_evidencia"):
            tipo = "archivo"
        elif comp in ("documento_resaltado", "ficha_expediente"):
            tipo = "documento"
        elif comp == "nota_manuscrita":
            if str(params.get("imagen") or "").strip():
                tipo = "archivo"
        elif comp == "foto_25d":
            tipo = "capas" if str(params.get("sujeto") or "").strip() else "archivo"
        elif comp in (
            "cronologia_visual",
            "plano_tecnico_svg",
            "contador_pro",
            "barras_anotadas",
            "grafico_linea_vivo",
            "grafico_donut",
            "tachar_reemplazar",
            "diagrama_flujo_vivo",
            "cortina_antes_despues",
        ):
            tipo = "diagrama"
        elif comp in (
            "aroll_checklist",
            "aroll_sello_impacto",
            "aroll_apunte_flecha",
            "aroll_cuenta_flip",
            "aroll_tarjeta_cristal",
            "aroll_comentario_pop",
            "aroll_titular_split",
        ):
            tipo = "presentador"
        elif comp in (
            "narrativa_escena_svg",
            "narrativa_nivel",
            "narrativa_ticket",
            "narrativa_factura_split",
            "narrativa_reloj",
            "narrativa_pantalla_datos",
        ):
            tipo = "ilustracion"

        if tipo not in TIPOS[ruta]:
            continue

        if tipo == "capas":
            if comp == "foto_25d":
                fondo = str(params.get("fondo") or "").strip()
                sujeto = str(params.get("sujeto") or "").strip()
                if not fondo or not sujeto:
                    continue
                if hf and (not _validar_archivo_hf(hf, fondo) or not _validar_archivo_hf(hf, sujeto)):
                    continue
            else:
                capas = sc.get("capas", [])
                if (
                    not isinstance(capas, list)
                    or len({x.strip() for x in capas if isinstance(x, str) and x.strip()}) < 3
                    or not str(sc.get("paralaje") or "").strip()
                ):
                    continue
                if motor == "blender" and sc.get("render") not in ("eevee", "cycles"):
                    continue

        if tipo == "mapa" and motor != "mapa":
            continue

        if comp == "evidencia_split":
            if hf and (
                not _validar_archivo_hf(hf, str(params.get("imagen_a") or ""))
                or not _validar_archivo_hf(hf, str(params.get("imagen_b") or ""))
            ):
                continue
        elif comp == "dato_sobre_evidencia":
            if hf and not _validar_archivo_hf(hf, str(params.get("imagen") or "")):
                continue
        elif comp in ("ficha_expediente", "nota_manuscrita"):
            if str(params.get("imagen") or "").strip() and hf and not _validar_archivo_hf(hf, str(params.get("imagen") or "")):
                continue
        elif comp == "plano_tecnico_svg":
            if hf and not _validar_archivo_hf(hf, str(params.get("svg") or "")):
                continue
        elif comp == "foto_25d":
            if hf and not _validar_archivo_hf(hf, str(params.get("fondo") or "")):
                continue
        elif comp == "narrativa_escena_svg":
            if hf and not _validar_archivo_hf(hf, str(params.get("escena_svg") or "")):
                continue
        elif comp in ("narrativa_nivel", "narrativa_ticket", "narrativa_factura_split", "narrativa_reloj", "narrativa_pantalla_datos"):
            if str(params.get("imagen_fondo") or "").strip() and hf and not _validar_archivo_hf(hf, str(params.get("imagen_fondo") or "")):
                continue
        elif comp == "cortina_antes_despues":
            if str(params.get("imagen_a") or "").strip() and hf and not _validar_archivo_hf(hf, str(params.get("imagen_a") or "")):
                continue
            if str(params.get("imagen_b") or "").strip() and hf and not _validar_archivo_hf(hf, str(params.get("imagen_b") or "")):
                continue
        elif comp in (
            "aroll_checklist",
            "aroll_sello_impacto",
            "aroll_apunte_flecha",
            "aroll_cuenta_flip",
            "aroll_tarjeta_cristal",
            "aroll_comentario_pop",
            "aroll_titular_split",
        ):
            pass
        elif tipo in ("capas", "objeto", "presentador", "mapa", "video", "cine3d", "custom"):
            src = sc.get("src")
            if not src or motor not in ("blender", "video", "mapa", "threejs", "custom"):
                continue
            if hf and not _validar_archivo_hf(hf, src):
                continue
        elif tipo == "ilustracion":
            src = sc.get("src") or params.get("imagen") or params.get("escena_svg")
            if not src or motor not in ("blender", "video", "mapa", "threejs", "svg", "visual_engine", "custom"):
                continue
            if hf and not _validar_archivo_hf(hf, src):
                continue

        inicio = float(sc["start"])
        fin = inicio + float(sc["duration"])
        if not 0 <= inicio < fin <= dur + 0.002:
            raise ValueError("Plano fuera del contenido")

        if hf and sc.get("src"):
            for tag in clips:
                attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
                if sc["src"] not in (
                    attrs.get("src"),
                    attrs.get("data-composition-src"),
                ):
                    continue
                a = float(attrs.get("data-start", 0))
                b = a + float(attrs.get("data-duration", 0))
                if min(fin, b) > max(inicio, a):
                    intervalos.append((max(inicio, a), min(fin, b)))
        else:
            intervalos.append((inicio, fin))

    segundos = cobertura(intervalos)
    minimo = float(plan.get("minimo_visual", 50))
    if not 0 < minimo <= 100:
        raise ValueError("Porcentaje visual inválido")
    if segundos + 0.001 < dur * minimo / 100:
        raise ValueError(
            f"{RUTAS[ruta]} cubre {100 * segundos / dur:.1f}% del contenido. Se acordó un mínimo de {minimo:g}%. Corrige los planos o consulta al usuario."
        )
    return {
        "estilo": ruta,
        "look_pack": plan.get("look_pack") or "prensa_archivo",
        "cobertura_pct": round(100 * segundos / dur, 1),
        "minimo_pct": minimo,
    }


def validar_exportacion(proyecto, hf):
    from pipeline_incremental import calcular_estado_actual

    archivos = calcular_estado_actual(proyecto)["archivos"]
    if not archivos.get("plan_escenas"):
        raise ValueError("Falta plan_escenas.json para comprobar el formato acordado.")
    plan = cargar_plan(proyecto / archivos["plan_escenas"])
    return comprobar(plan, hf)
