"""Verificador de realidad visual y Stop Gate de recursos faltantes.

Impide dos fallos graves de producción:
1. Contradicciones con la realidad visual del lugar/época (ej. meter rocas costeras
   o pinos en un escenario amazónico verificado en hechos.json -> realidad_visual).
2. Omitir recursos faltantes o sustituirlos en silencio por texto plano o assets
   reciclados: si falta un archivo, crédito o modelo 3D, detiene el proceso y
   genera una lista clara para pedírselo al usuario.

Uso:
  python herramientas/verificar_recursos.py --proyecto proyectos/<nombre>
  python herramientas/verificar_recursos.py --proyecto proyectos/<nombre> --guardar-reporte
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent

# Equivalencias español -> palabras clave habituales en librerías 3D/foto en inglés
SINONIMOS_PROHIBIDOS: dict[str, tuple[str, ...]] = {
    "roca": ("rock", "rocks", "boulder", "cliff", "stone", "pebble", "piedra", "acantilado"),
    "piedra": ("rock", "rocks", "boulder", "cliff", "stone", "pebble", "cobblestone", "roca"),
    "acantilado": ("cliff", "coastal_cliff", "rock_face", "roca", "boulder"),
    "pino": ("pine", "pine_tree", "conifer", "spruce"),
    "desierto": ("desert", "dune", "cactus", "arid", "sandstone"),
    "nieve": ("snow", "glacier", "iceberg", "winter"),
    "medieval": ("medieval", "gothic", "knight", "kite_shield", "dagger", "fort"),
    "castillo": ("castle", "fort", "modular_fort", "defense_wall", "medieval"),
    "barco": ("ship", "dutch_ship", "pinnace", "galleon"),
    "selva": ("jungle", "rainforest", "palm", "amazon"),
    "rascacielos": ("skyscraper", "highrise", "downtown"),
}

CAMPOS_ARCHIVO_PARAM = ("imagen", "fondo", "sujeto", "imagen_a", "imagen_b", "documento", "svg", "escena_svg", "imagen_fondo")


def normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or ""))
    sin_acentos = "".join(ch for ch in base if not unicodedata.combining(ch))
    return sin_acentos.casefold()


def expandir_prohibiciones(terminos: list[str]) -> list[tuple[str, set[str]]]:
    reglas: list[tuple[str, set[str]]] = []
    for raw in terminos:
        limpio = str(raw or "").strip()
        if not limpio:
            continue
        norm = normalizar(limpio)
        tokens = {norm}
        palabras = [p for p in re.findall(r"[a-z0-9]+", norm) if len(p) >= 3]
        for p in palabras:
            tokens.add(p)
            raiz = p[:-1] if p.endswith("s") and len(p) >= 4 else p
            if raiz in SINONIMOS_PROHIBIDOS:
                tokens.update(SINONIMOS_PROHIBIDOS[raiz])
            if p in SINONIMOS_PROHIBIDOS:
                tokens.update(SINONIMOS_PROHIBIDOS[p])
        reglas.append((limpio, tokens))
    return reglas


def extraer_reglas_visuales(hechos: dict | None) -> tuple[list[dict], list[tuple[str, str, set[str]]]]:
    if not isinstance(hechos, dict):
        return [], []
    rv = hechos.get("realidad_visual")
    if not rv:
        return [], []
    bloques = [rv] if isinstance(rv, dict) else [x for x in rv if isinstance(x, dict)]
    prohibiciones: list[tuple[str, str, set[str]]] = []
    for bloque in bloques:
        lugar = str(bloque.get("lugar") or bloque.get("escenario") or "Escenario verificado")
        no_hay = bloque.get("que_no_hay") or []
        if isinstance(no_hay, str):
            no_hay = [no_hay]
        for etiqueta, tokens in expandir_prohibiciones(no_hay):
            prohibiciones.append((lugar, etiqueta, tokens))
    return bloques, prohibiciones


def buscar_contradicciones(texto_escena: str, prohibiciones: list[tuple[str, str, set[str]]]) -> list[dict]:
    norm = normalizar(texto_escena)
    palabras = set(re.findall(r"[a-z0-9]+", norm))
    hallazgos: list[dict] = []
    for lugar, etiqueta, tokens in prohibiciones:
        coincide = None
        for tok in sorted(tokens):
            if " " in tok:
                if tok in norm:
                    coincide = tok
                    break
            elif tok in palabras or any(p.startswith(tok) and len(tok) >= 4 for p in palabras):
                coincide = tok
                break
        if coincide:
            hallazgos.append(
                {
                    "lugar": lugar,
                    "prohibido": etiqueta,
                    "detectado": coincide,
                }
            )
    return hallazgos


def existe_asset_3d(asset_id: str, root: Path = ROOT) -> bool:
    base = root / "recursos" / "assets_3d"
    for sub in ("modelos", "texturas", "hdris", "personajes"):
        carpeta = base / sub
        if not carpeta.exists():
            continue
        if (carpeta / asset_id).exists():
            return True
        if any(carpeta.glob(f"{asset_id}.*")):
            return True
    return False


def verificar_proyecto(
    plan: dict,
    hf_dir: Path | None = None,
    hechos: dict | None = None,
    root: Path = ROOT,
    scripts_extra: list[Path] | None = None,
) -> dict:
    """Ejecuta auditoría determinista de veracidad visual y recursos faltantes."""
    faltantes: list[dict] = []
    sin_credito: list[dict] = []
    contradicciones: list[dict] = []
    avisos: list[str] = []

    bloques_rv, prohibiciones = extraer_reglas_visuales(hechos)
    usa_reconstruccion = any(
        sc.get("motor") == "blender" or sc.get("visual") in ("diorama", "capas")
        for sc in plan.get("escenas", [])
    )
    if hechos is not None and not bloques_rv and usa_reconstruccion:
        avisos.append(
            "hechos.json no declara 'realidad_visual' (que_hay / que_no_hay). "
            "Verifica el bioma, arquitectura y época reales antes de modelar o elegir assets."
        )

    hf_res = hf_dir.resolve() if hf_dir else None

    for idx, sc in enumerate(plan.get("escenas", []), 1):
        sid = str(sc.get("id", f"S{idx:02d}"))
        params = sc.get("params") or {}
        comp = str(sc.get("componente") or "")

        # 1. Recurso faltante declarado explícitamente en el plan
        if sc.get("recurso_faltante") or sc.get("estado") == "pendiente_recurso":
            faltantes.append(
                {
                    "escena": sid,
                    "tipo": sc.get("visual") or sc.get("motor") or "recurso",
                    "recurso": str(sc.get("recurso_faltante") or sc.get("src") or "sin especificar"),
                    "motivo": "Recurso marcado como pendiente; debe pedirse al usuario o descargarse antes de producir.",
                }
            )

        # 2. Verificación física de archivos requeridos en hf_dir
        rutas_escena: list[tuple[str, str]] = []
        if sc.get("src"):
            rutas_escena.append(("src", str(sc["src"])))
        for campo in CAMPOS_ARCHIVO_PARAM:
            val = params.get(campo)
            if isinstance(val, str) and val.strip():
                rutas_escena.append((campo, val.strip()))

        if hf_res:
            for campo, rel in rutas_escena:
                objetivo = (hf_res / rel).resolve()
                if not objetivo.is_relative_to(hf_res):
                    faltantes.append(
                        {
                            "escena": sid,
                            "tipo": campo,
                            "recurso": rel,
                            "motivo": "Ruta fuera de la carpeta activa del montaje.",
                        }
                    )
                elif not objetivo.is_file() or objetivo.stat().st_size == 0:
                    faltantes.append(
                        {
                            "escena": sid,
                            "tipo": campo,
                            "recurso": rel,
                            "motivo": "Archivo ausente o vacío en el montaje. Pídelo al usuario o descárgalo verificado.",
                        }
                    )

        # 3. Modelos/texturas 3D declarados en la escena
        for asset_id in sc.get("assets_3d") or []:
            if not existe_asset_3d(str(asset_id), root=root):
                faltantes.append(
                    {
                        "escena": sid,
                        "tipo": "asset_3d",
                        "recurso": str(asset_id),
                        "motivo": "Modelo/textura 3D no encontrado en recursos/assets_3d/. Descárgalo con descargar_polyhaven.py o pídelo al usuario.",
                    }
                )

        # 4. Créditos obligatorios en componentes fotográficos/documentales
        if comp in ("imagen", "archive_photo_full", "archive_photo_card", "foto_25d", "dato_sobre_evidencia", "plano_tecnico_svg"):
            if not str(params.get("credito") or "").strip():
                sin_credito.append({"escena": sid, "campo": "credito", "componente": comp})
        elif comp == "evidencia_split":
            for c_cred in ("credito_a", "credito_b"):
                if not str(params.get(c_cred) or "").strip():
                    sin_credito.append({"escena": sid, "campo": c_cred, "componente": comp})
        elif comp in ("ficha_expediente", "nota_manuscrita"):
            if str(params.get("imagen") or "").strip() and not str(params.get("credito") or "").strip():
                sin_credito.append({"escena": sid, "campo": "credito", "componente": comp})
        elif comp == "cortina_antes_despues":
            if (str(params.get("imagen_a") or "").strip() or str(params.get("imagen_b") or "").strip()) and not str(params.get("credito") or "").strip():
                sin_credito.append({"escena": sid, "campo": "credito", "componente": comp})
        elif comp == "documento_resaltado":
            if not str(params.get("fuente") or "").strip():
                sin_credito.append({"escena": sid, "campo": "fuente", "componente": comp})

        # 5. Fact-Check Visual contra que_no_hay (evitar escenarios contradictorios)
        if prohibiciones:
            partes_texto = [
                str(sc.get("src") or ""),
                str(sc.get("entorno") or ""),
                " ".join(str(x) for x in (sc.get("assets_3d") or [])),
                " ".join(str(x) for x in (sc.get("capas") or [])),
                " ".join(str(params.get(c) or "") for c in CAMPOS_ARCHIVO_PARAM),
            ]
            blob = " ".join(partes_texto)
            for hit in buscar_contradicciones(blob, prohibiciones):
                contradicciones.append(
                    {
                        "escena": sid,
                        "lugar": hit["lugar"],
                        "prohibido": hit["prohibido"],
                        "detectado": hit["detectado"],
                    }
                )

    # 6. Revisar scripts Blender locales del proyecto contra que_no_hay
    if prohibiciones and scripts_extra:
        for script_p in scripts_extra:
            if not script_p.is_file():
                continue
            contenido = script_p.read_text(encoding="utf-8-sig", errors="ignore")
            # Inspeccionar solo referencias a assets/modelos/texturas (cadenas entre comillas)
            cadenas = " ".join(re.findall(r"""['"]([^'"\n]{3,90})['"]""", contenido))
            for hit in buscar_contradicciones(cadenas, prohibiciones):
                contradicciones.append(
                    {
                        "escena": script_p.name,
                        "lugar": hit["lugar"],
                        "prohibido": hit["prohibido"],
                        "detectado": hit["detectado"],
                    }
                )

    ok = not faltantes and not sin_credito and not contradicciones
    return {
        "ok": ok,
        "realidad_visual_declarada": bool(bloques_rv),
        "faltantes": faltantes,
        "sin_credito": sin_credito,
        "contradicciones_visuales": contradicciones,
        "avisos": avisos,
    }


def formatear_reporte(resultado: dict, nombre_proyecto: str = "") -> str:
    lineas: list[str] = []
    encabezado = f"# Stop Gate de Recursos y Veracidad Visual"
    if nombre_proyecto:
        encabezado += f" — {nombre_proyecto}"
    lineas.append(encabezado)
    lineas.append("")

    if resultado["contradicciones_visuales"]:
        lineas.append("## Contradicciones con la realidad visual (BLOQUEADO)")
        for c in resultado["contradicciones_visuales"]:
            lineas.append(
                f"- **{c['escena']}**: detectado `{c['detectado']}`, pero en **{c['lugar']}** "
                f"está prohibido `{c['prohibido']}` según `hechos.json -> realidad_visual`."
            )
        lineas.append("")

    if resultado["faltantes"]:
        lineas.append("## Recursos faltantes (PEDIR AL USUARIO — NO OMITIR NI SUSTITUIR)")
        for f in resultado["faltantes"]:
            lineas.append(
                f"- **{f['escena']}** (`{f['tipo']}`): falta `{f['recurso']}` — {f['motivo']}"
            )
        lineas.append("")
        lineas.append("### Opciones para resolver cada recurso faltante")
        lineas.append("1. **Aportarlo directamente:** entrega el archivo o enlace oficial para copiarlo a `hf_video/assets/`.")
        lineas.append("2. **Descargar evidencia libre verificada:** `python herramientas/buscar_evidencia.py --buscar \"<tema>\"` o `python herramientas/blender_addons/descargar_polyhaven.py --buscar \"<asset>\" --tipo models`.")
        lineas.append("3. **Generación controlada (solo con permiso explícito):** si no existe evidencia real, confirmar si se autoriza ilustrar/generar la toma.")
        lineas.append("")

    if resultado["sin_credito"]:
        lineas.append("## Evidencia sin crédito o fuente verificada (BLOQUEADO)")
        for s in resultado["sin_credito"]:
            lineas.append(
                f"- **{s['escena']}** (`{s['componente']}`): falta `{s['campo']}`."
            )
        lineas.append("")

    if resultado["avisos"]:
        lineas.append("## Avisos")
        for a in resultado["avisos"]:
            lineas.append(f"- {a}")
        lineas.append("")

    if resultado["ok"]:
        lineas.append("Estado: OK — todos los recursos existen, tienen crédito y respetan la realidad visual verificada.")
    else:
        lineas.append("Estado: BLOQUEADO — resuelve los puntos anteriores o consulta al usuario antes de continuar.")
    return "\n".join(lineas) + "\n"


def auditar_carpeta_proyecto(proyecto_dir: Path, guardar_reporte: bool = False) -> dict:
    from pipeline_incremental import calcular_estado_actual
    from revision_plan import cargar_plan

    actual = calcular_estado_actual(proyecto_dir)
    archivos = actual["archivos"]
    if not archivos.get("plan_escenas"):
        raise ValueError("Falta plan_escenas.json en el proyecto")
    plan = cargar_plan(proyecto_dir / archivos["plan_escenas"])
    hf_dir = proyecto_dir / (archivos.get("hf_dir") or "hf_video")
    hechos = None
    if archivos.get("hechos"):
        hechos = json.loads((proyecto_dir / archivos["hechos"]).read_text(encoding="utf-8-sig"))
    raw_bl = archivos.get("blender")
    scripts = (
        [proyecto_dir / raw_bl]
        if isinstance(raw_bl, str) and raw_bl
        else [proyecto_dir / nombre for nombre in (raw_bl or []) if nombre]
    )
    resultado = verificar_proyecto(
        plan, hf_dir=hf_dir if hf_dir.exists() else None, hechos=hechos, root=ROOT, scripts_extra=scripts
    )
    texto = formatear_reporte(resultado, proyecto_dir.name)
    if guardar_reporte and not resultado["ok"]:
        (proyecto_dir / "RECURSOS_FALTANTES.md").write_text(texto, encoding="utf-8")
    print(texto)
    return resultado


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Valida realidad visual y detiene el flujo si faltan recursos."
    )
    parser.add_argument("--proyecto", required=True, type=Path)
    parser.add_argument("--guardar-reporte", action="store_true")
    args = parser.parse_args()
    res = auditar_carpeta_proyecto(args.proyecto.resolve(), guardar_reporte=args.guardar_reporte)
    return 0 if res["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
