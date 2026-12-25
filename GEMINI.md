# Producción Local — Estudio Audiovisual

## 0. Núcleo Bloqueado (Solo Lectura)
**PROHIBIDO** crear, editar, mover o borrar archivos en `herramientas/`, `.agents/`, `documentacion/`, `recursos/catalogo_estilos/` o la raíz del repo sin autorización expresa del usuario para modificar el núcleo. El núcleo está sellado en Solo Lectura (`herramientas/candado_nucleo.py`); prohibido quitar `+R` por iniciativa propia. Trabaja exclusivamente dentro de `proyectos/<nombre>/`.

Respeta `AGENTS.md` cuando exista. Prioriza **vídeo real en movimiento**, **voz humana limpia** (o TTS con perfiles vocales realmente distintos) y **música moderna** sobre plantillas HTML o fotos congeladas.

Usa los **3 Formatos Ganadores** en `recursos/catalogo_estilos/catalogo_maestro.json` y los **4 Look Packs** (`editorial_claro`, `prensa_archivo`, `codice_sacro`, `radar_tecnico`):
1. **Documental / Explicador en Movimiento Real (`estilo: 1`):** A-roll o locución humana + clips reales (`buscar_video_real.py`) + mapas neón (`mapa_pro.mjs`) + documentos/gráficos puntuales bespoke (`motion-3d` / Manim / HyperFrames).
2. **Narrativa Visual Cinematográfica (`estilo: 2`):** Clips de vídeo reales o generativos autorizados en planos hero + puentes puntuales de museo/2.5D (`≤ 30 %`).
3. **Cámara Real + Gráficos y Prédicas (`estilo: 3`):** Presentador a cámara (`RVM FP16` / `SAM 2.1`), recorte de prédicas y subtítulos V3 sin caja (`cine_editorial`).

Usa HyperFrames para gráficos/mapas/subtítulos/Shorts ágiles y `herramientas/exportar_davinci.py` (FCPXML) para montaje cinematográfico en DaVinci Resolve.

Flujo obligatorio: (1) **STOP GATE #1**: aprobar guion numerado, `hechos.json` (`realidad_visual`) y recursos antes de producir medios; (2) **STOP GATE #2**: validar 2–3 fotogramas hero antes del render final; (3) QA con `estudio.py` y `qa_local.py` (`-14.0 LUFS`, `30 fps`, `< 45 MiB` en Shorts); (4) exportar con `administrar.py render` y auditar repo con `auditar_repo.py --todo`.
