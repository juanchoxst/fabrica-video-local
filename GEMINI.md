# Producción Local — Estudio Audiovisual

## 0. Núcleo Bloqueado (Solo Lectura)
**PROHIBIDO** crear, editar, mover o borrar archivos en `herramientas/`, `.agents/`, `documentacion/`, `recursos/catalogo_estilos/` o la raíz del repo sin autorización expresa del usuario para modificar el núcleo. El núcleo está sellado en Solo Lectura (`herramientas/candado_nucleo.py`); prohibido quitar `+R` por iniciativa propia. Trabaja exclusivamente dentro de `proyectos/<nombre>/`.

Respeta `AGENTS.md` cuando exista. Prioriza **vídeo real en movimiento**, **voz humana limpia** (o TTS con perfiles vocales realmente distintos) y **música moderna** sobre plantillas HTML o fotos congeladas.

Usa los **4 Formatos Oficiales** en `recursos/catalogo_estilos/catalogo_maestro.json` (mostrando siempre los 4 en `ask_question`) y los **4 Look Packs** (`editorial_claro`, `prensa_archivo`, `codice_sacro`, `radar_tecnico`):
1. **Documental / Explicador en Movimiento Real (`estilo: 1`):** A-roll o locución humana + clips reales (`buscar_video_real.py`) + mapas neón (`mapa_pro.mjs`) + documentos resaltados.
2. **Narrativa Visual Cinematográfica (`estilo: 2`):** Clips de vídeo reales o generativos autorizados en planos hero + museos CC0 (`escena_25d_cine.py --modo relieve`).
3. **Animación (`estilo: 3`):** Motion 3D Three.js (`motion-3d`, 10 estilos), Ilustración 2.5D (`profundidad_3d.py` / `paralaje_nativo_25d.py`), Blender 5.3 PBR (`blender_lookdev_pro.py`) o Manim CE.
4. **Cámara Real + Gráficos y Prédicas (`estilo: 4`):** Presentador a cámara (`RVM FP16` / `SAM 2.1`), recorte de prédicas y subtítulos V3 sin caja (`cine_editorial`).

Usa HyperFrames para gráficos/mapas/subtítulos/Shorts ágiles y `herramientas/exportar_davinci.py` (FCPXML) para montaje cinematográfico en DaVinci Resolve.

Flujo obligatorio: (1) **STOP GATE #1**: aprobar guion numerado, `hechos.json` (`realidad_visual`) y recursos antes de producir medios; (2) **STOP GATE #2**: validar 2–3 fotogramas hero antes del render final; (3) QA con `estudio.py` y `qa_local.py` (`-14.0 LUFS`, `30 fps`, aviso solo si Short `> 150 MiB` sin re-renderizar); (4) exportar con `administrar.py render` y auditar repo con `auditar_repo.py --todo`.
