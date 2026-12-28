"""Exportador de Paquete y Línea de Tiempo FCPXML 1.9 para DaVinci Resolve 21.

Conecta el estudio local con DaVinci Resolve:
  - Lee `plan_escenas.json`, el `audio_master.wav` (o `locucion_completa.wav`) y los clips
    de vídeo/mapas/3D reales dentro del proyecto.
  - Genera un archivo **`montaje_davinci.fcpxml`** (FCPXML 1.9 a 30 fps exactos) importable
    directamente desde `DaVinci Resolve → File → Import → Timeline...`:
      * Pista V1: todos los clips reales/mapas/3D en su tiempo exacto.
      * Marcadores de capítulo/overlay: indica los segundos exactos de gráficos HyperFrames o SFX.
      * Pista A1: `audio_master.wav` sincronizado en 48 kHz.
  - Copia/enlaza el `.srt` de subtítulos y deja una guía `LEEME_DAVINCI.txt` lista para editar.

Uso:
  python herramientas/exportar_davinci.py --proyecto proyectos/<nombre>
  python herramientas/exportar_davinci.py --proyecto proyectos/<nombre> --salida proyectos/<nombre>/davinci_pack
"""

from __future__ import annotations

import argparse
import html
import json
import shutil
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
HERR = ROOT / "herramientas"
if str(HERR) not in sys.path:
    sys.path.insert(0, str(HERR))

from _entorno import probe_media
from pipeline_incremental import calcular_estado_actual
from revision_plan import cargar_plan


def _a_url_file(ruta: Path) -> str:
    return ruta.resolve().as_uri()


def _racional_30(segundos: float) -> str:
    frames = max(0, int(round(float(segundos) * 30.0)))
    return f"{frames}/30s"


def _duracion_real_media(ruta: Path, fallback_s: float) -> float:
    try:
        info = probe_media(ruta)
        dur = float(info.get("duration") or 0.0)
        if dur > 0.05:
            return dur
    except Exception:
        pass
    return max(float(fallback_s), 1.0)


def construir_fcpxml(
    nombre_proyecto: str,
    plan: dict[str, Any],
    hf_dir: Path,
    audio_path: Path | None = None,
    overlays_v2: list[dict[str, Any]] | None = None,
) -> str:
    """Construye un XML FCPXML 1.9 limpio (30 fps) compatible con DaVinci Resolve 18–21."""
    width = int(plan.get("width", 1080))
    height = int(plan.get("height", 1920))
    dur_total = float(plan.get("duracion_total", 30.0))

    assets_xml: list[str] = []
    # Cada elemento del spine guarda su rango [offset, end] en timeline y su start interno
    spine_items: list[dict[str, Any]] = []
    marcadores_pendientes: list[tuple[float, str]] = []
    asset_ids: dict[str, str] = {}
    next_id = 2  # r1 reservado para format

    def registrar_asset(ruta: Path, *, tiene_video: bool = True, tiene_audio: bool = False, dur_s: float = 10.0) -> str:
        nonlocal next_id
        key = str(ruta.resolve())
        if key in asset_ids:
            return asset_ids[key]
        rid = f"r{next_id}"
        next_id += 1
        asset_ids[key] = rid
        dur_real = _duracion_real_media(ruta, dur_s)
        attrs = [
            f'id="{rid}"',
            f'name="{html.escape(ruta.name, quote=True)}"',
            f'start="0/30s"',
            f'duration="{_racional_30(max(dur_real, dur_s))}"',
            f'hasVideo="{"1" if tiene_video else "0"}"',
            f'hasAudio="{"1" if tiene_audio else "0"}"',
        ]
        if tiene_video:
            attrs.append('format="r1"')
        if tiene_audio:
            attrs.extend(['audioSources="1"', 'audioChannels="2"', 'audioRate="48000"'])
        assets_xml.append(
            f'        <asset {" ".join(attrs)}>\n'
            f'            <media-rep kind="original-media" src="{_a_url_file(ruta)}"/>\n'
            f'        </asset>'
        )
        return rid

    escenas = sorted(plan.get("escenas", []), key=lambda s: float(s.get("start", 0.0)))
    cursor = 0.0
    for idx, sc in enumerate(escenas, 1):
        sid = str(sc.get("id") or f"S{idx:02d}")
        start = float(sc.get("start", 0.0))
        dur = float(sc.get("duration", 2.0))
        trim_in = max(0.0, float(sc.get("trim_start", sc.get("offset_clip", 0.0)) or 0.0))
        src = sc.get("src")
        comp = sc.get("componente")

        ruta_vid = (hf_dir / src).resolve() if (src and not str(src).lower().endswith(".html")) else None
        if ruta_vid and ruta_vid.is_file():
            if start > cursor + 0.01:
                g_dur = start - cursor
                spine_items.append(
                    {
                        "tag": "gap",
                        "offset": cursor,
                        "dur": g_dur,
                        "clip_start": 0.0,
                        "open_xml": (
                            f'                        <gap name="Hueco" offset="{_racional_30(cursor)}" '
                            f'duration="{_racional_30(g_dur)}" start="0/30s"'
                        ),
                        "children": [],
                    }
                )
            rid = registrar_asset(ruta_vid, tiene_video=True, tiene_audio=False, dur_s=trim_in + dur)
            spine_items.append(
                {
                    "tag": "asset-clip",
                    "offset": start,
                    "dur": dur,
                    "clip_start": trim_in,
                    "open_xml": (
                        f'                        <asset-clip name="{html.escape(sid, quote=True)}" ref="{rid}" '
                        f'offset="{_racional_30(start)}" duration="{_racional_30(dur)}" start="{_racional_30(trim_in)}" format="r1"'
                    ),
                    "children": [],
                }
            )
            cursor = max(cursor, start + dur)
        else:
            etq = f"{sid} ({comp or src or sc.get('motor', 'overlay')})"
            marcadores_pendientes.append((start, etq))

    if cursor < dur_total - 0.01 or not spine_items:
        g_ini = cursor if spine_items else 0.0
        g_dur = max(1.0 / 30.0, dur_total - g_ini)
        spine_items.append(
            {
                "tag": "gap",
                "offset": g_ini,
                "dur": g_dur,
                "clip_start": 0.0,
                "open_xml": (
                    f'                        <gap name="{"Cierre" if spine_items else "Base"}" '
                    f'offset="{_racional_30(g_ini)}" duration="{_racional_30(g_dur)}" start="0/30s"'
                ),
                "children": [],
            }
        )

    def _ubicar_en_spine(t_timeline: float) -> dict[str, Any]:
        for item in spine_items:
            if item["offset"] - 0.005 <= t_timeline < (item["offset"] + item["dur"] + 0.005):
                return item
        return spine_items[-1] if t_timeline >= spine_items[-1]["offset"] else spine_items[0]

    # Anclar cada marcador en el clip exacto del spine que contiene `t`, con tiempo local relativo
    for t_m, etq in marcadores_pendientes:
        padre = _ubicar_en_spine(t_m)
        t_local = padre["clip_start"] + max(0.0, min(padre["dur"] - (1.0 / 30.0), t_m - padre["offset"]))
        padre["children"].append(
            f'                            <marker start="{_racional_30(t_local)}" duration="1/30s" value="{html.escape(etq, quote=True)}"/>'
        )

    # Anclar overlays V2 con canal alfa (si existen) en lane="1" sobre el clip correspondiente
    for ov in overlays_v2 or []:
        ov_path = Path(ov["ruta"])
        if not ov_path.is_file():
            continue
        ov_start = float(ov.get("start", 0.0))
        ov_dur = float(ov.get("duration") or _duracion_real_media(ov_path, 2.0))
        ovid = registrar_asset(ov_path, tiene_video=True, tiene_audio=False, dur_s=ov_dur)
        padre = _ubicar_en_spine(ov_start)
        off_local = padre["clip_start"] + max(0.0, ov_start - padre["offset"])
        padre["children"].append(
            f'                            <asset-clip name="{html.escape(ov_path.stem, quote=True)}" lane="1" '
            f'ref="{ovid}" offset="{_racional_30(off_local)}" duration="{_racional_30(ov_dur)}" start="0/30s" format="r1"/>'
        )

    # Anclar audio maestro en lane="-1" sobre el primer elemento del spine
    if audio_path and audio_path.is_file():
        dur_a = _duracion_real_media(audio_path, dur_total)
        arid = registrar_asset(audio_path, tiene_video=False, tiene_audio=True, dur_s=max(dur_a, dur_total))
        primero = spine_items[0]
        off_a = primero["clip_start"]
        primero["children"].insert(
            0,
            f'                            <asset-clip name="{html.escape(audio_path.name, quote=True)}" '
            f'lane="-1" ref="{arid}" offset="{_racional_30(off_a)}" duration="{_racional_30(min(dur_a, dur_total))}" start="0/30s"/>',
        )

    video_clips_xml: list[str] = []
    for item in spine_items:
        if item["children"]:
            video_clips_xml.append(
                item["open_xml"] + ">\n" + "\n".join(item["children"]) + f"\n                        </{item['tag']}>"
            )
        else:
            video_clips_xml.append(item["open_xml"] + "/>")

    nombre_esc = html.escape(nombre_proyecto, quote=True)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.9">
    <resources>
        <format id="r1" name="FFVideoFormat{width}x{height}p30" frameDuration="1/30s" width="{width}" height="{height}"/>
{chr(10).join(assets_xml)}
    </resources>
    <library>
        <event name="{nombre_esc}">
            <project name="{nombre_esc}_DaVinci">
                <sequence format="r1" duration="{_racional_30(dur_total)}" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">
                    <spine>
{chr(10).join(video_clips_xml)}
                    </spine>
                </sequence>
            </project>
        </event>
    </library>
</fcpxml>
"""


def exportar_paquete_davinci(proyecto_dir: Path, salida_dir: Path | None = None) -> dict[str, Any]:
    proyecto_dir = proyecto_dir.resolve()
    if not proyecto_dir.is_dir():
        raise FileNotFoundError(f"Proyecto no encontrado: {proyecto_dir}")

    estado = calcular_estado_actual(proyecto_dir)
    arch = estado["archivos"]
    if not arch.get("plan_escenas"):
        raise FileNotFoundError(f"No se encontró plan_escenas.json en {proyecto_dir}")
    plan_path = proyecto_dir / arch["plan_escenas"]
    plan = cargar_plan(plan_path)
    hf_dir = proyecto_dir / (arch.get("hf_dir") or "hf_video")

    # Localizar audio master o locución
    audio_cand = [
        hf_dir / str(plan.get("audio") or "assets/audio_master.wav"),
        proyecto_dir / "audio_master.wav",
        proyecto_dir / "locucion_completa.wav",
    ]
    audio_path = next((p.resolve() for p in audio_cand if p.is_file()), None)

    out_dir = (salida_dir or (proyecto_dir / "davinci_pack")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Detectar overlays con transparencia pre-renderizados para pista V2 (si existen)
    overlays_v2: list[dict[str, Any]] = []
    ov_dir = hf_dir / "overlays_davinci"
    if ov_dir.is_dir():
        for ov_f in sorted(ov_dir.iterdir()):
            if ov_f.suffix.lower() in (".mov", ".webm", ".mp4"):
                overlays_v2.append({"ruta": ov_f, "start": 0.0})

    fcpxml_txt = construir_fcpxml(
        proyecto_dir.name, plan, hf_dir, audio_path=audio_path, overlays_v2=overlays_v2
    )
    fcpxml_path = out_dir / "montaje_davinci.fcpxml"
    fcpxml_path.write_text(fcpxml_txt, encoding="utf-8")

    # Copiar subtítulos SRT si existen
    srt_copiados: list[str] = []
    for srt in sorted(proyecto_dir.glob("*.srt")):
        dest = out_dir / srt.name
        shutil.copy2(srt, dest)
        srt_copiados.append(dest.name)

    guia = out_dir / "LEEME_DAVINCI.txt"
    guia.write_text(
        f"Paquete DaVinci Resolve — {proyecto_dir.name}\n"
        "========================================\n"
        "1. Abre DaVinci Resolve 21 y crea o abre un proyecto a 30 fps.\n"
        f"2. Ve a File -> Import -> Timeline... y selecciona:\n   {fcpxml_path}\n"
        "3. (Opcional) Arrastra el archivo .srt de esta carpeta a la pista de subtítulos\n"
        "   o importa los clips/overlays renderizados desde HyperFrames.\n"
        "4. Los marcadores del timeline indican exactamente dónde entran gráficos puntuales.\n",
        encoding="utf-8",
    )

    return {
        "ok": True,
        "proyecto": proyecto_dir.name,
        "salida_dir": str(out_dir),
        "fcpxml": str(fcpxml_path),
        "audio": str(audio_path) if audio_path else None,
        "srts": srt_copiados,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Exporta un proyecto del estudio como línea de tiempo FCPXML 1.9 para DaVinci Resolve.")
    ap.add_argument("--proyecto", required=True, type=Path, help="Ruta a proyectos/<nombre>.")
    ap.add_argument("--salida", type=Path, default=None, help="Carpeta destino (defecto: proyectos/<nombre>/davinci_pack).")
    args = ap.parse_args()

    res = exportar_paquete_davinci(args.proyecto, args.salida)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
