# Producción Local — Estudio Audiovisual

## 0. Núcleo Bloqueado (Solo Lectura)
**PROHIBIDO** crear, editar, mover o borrar archivos en `herramientas/`, `.agents/`, `documentacion/`, `recursos/catalogo_estilos/` o la raíz del repo sin autorización expresa del usuario para modificar el núcleo. El núcleo está sellado en Solo Lectura (`herramientas/candado_nucleo.py`); prohibido quitar `+R` por iniciativa propia. Trabaja exclusivamente dentro de `proyectos/<nombre>/`.

Respeta `AGENTS.md` cuando exista. **Prioridad absoluta = producción 100 % LOCAL en tu PC/GPU** (`motion-3d` Three.js con `ctx.personaje`, `Blender 5.3 + Sculta + assets CC0`, `Manim CE`, vídeo real `buscar_video_real.py`, mapas `mapa_pro.mjs` y museos CC0 `buscar_evidencia.py`). **PROHIBIDO usar generadores online de imagen o vídeo (`image-generator` / Nano Banana, Kling AI, etc.) sin pedir y recibir permiso explícito del usuario antes.** En guiones: **gancho real/paradoja SIEMPRE en los segundos `0–3`** (nunca al final) y cero palabrería (`42–55 s` por defecto en Shorts). En visuales: **cero escenarios vacíos** cuando la historia trata sobre personas (usa `ctx.personaje(...)` estilizado en Three.js acorde al tema; siguen prohibidos `MPFB2` y humanos `<svg>`). Prioriza **movimiento real o 3D modelado**, **voz humana limpia** (o TTS con perfiles vocales realmente distintos) y **música moderna** sobre plantillas HTML o fotos congeladas.

Usa los **4 Formatos Oficiales** en `recursos/catalogo_estilos/catalogo_maestro.json` (mostrando siempre los 4 en `ask_question`) y los **4 Look Packs** (`editorial_claro`, `prensa_archivo`, `codice_sacro`, `radar_tecnico`):
1. **Documental / Explicador en Movimiento Real (`estilo: 1`):** A-roll o locución humana + clips reales (`buscar_video_real.py`) + mapas neón (`mapa_pro.mjs`) + documentos resaltados.
2. **Narrativa Visual Cinematográfica (`estilo: 2`):** Clips de vídeo reales o generativos expresamente autorizados en planos hero + museos CC0 (`escena_25d_cine.py --modo relieve`).
3. **Animación 100 % Local (`estilo: 3`):** Motion 3D Three.js (`motion-3d`, 10 estilos), Blender 5.3 PBR (`Sculta` + `blender_lookdev_pro.py` + `assets CC0`), Manim CE o profundidad 2.5D GPU (`profundidad_3d.py`) sobre arte propio/museos CC0 (sin `image-generator` salvo permiso expreso).
4. **Cámara Real + Gráficos y Prédicas (`estilo: 4`):** Presentador a cámara (`RVM FP16` / `SAM 2.1`), recorte de prédicas y subtítulos V3 sin caja (`cine_editorial`).

Usa HyperFrames para gráficos/mapas/subtítulos/Shorts ágiles y `herramientas/exportar_davinci.py` (FCPXML) para montaje cinematográfico en DaVinci Resolve.

Flujo obligatorio: (1) **STOP GATE #1**: aprobar guion numerado, `hechos.json` (`realidad_visual`) y recursos antes de producir medios; (2) **STOP GATE #2**: validar 2–3 fotogramas hero antes del render final; (3) QA con `estudio.py` y `qa_local.py` (`-14.0 LUFS`, `30 fps`, aviso solo si Short `> 150 MiB` sin re-renderizar); (4) exportar con `administrar.py render` y auditar repo con `auditar_repo.py --todo`.
