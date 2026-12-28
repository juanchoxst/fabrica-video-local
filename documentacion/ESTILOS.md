# Los 4 Formatos Oficiales y 4 Look Packs

> Fuente única viva: `recursos/catalogo_estilos/catalogo_maestro.json` (y `recursos/catalogo_estilos/mezclador.html`).
> **Regla en Fase 0:** el agente debe mostrar **siempre los 4 formatos completos** en `ask_question` (marcando uno como recomendado, sin ocultar opciones).

## 1. Los 4 Formatos Oficiales

1. **`#1` · Documental / Explicador en Movimiento Real**
   - **Cuándo:** investigación, actualidad, historia, geografía, prensa.
   - **Motores:** voz humana real (`audio_humano_pro.py`) o A-roll + **clips de vídeo reales** (`buscar_video_real.py`) + mapas satelitales neón (`mapa_pro.mjs`) + documentos primarios resaltados (`documental_pro`).
2. **`#2` · Narrativa Visual Cinematográfica (Biblia / Historias)**
   - **Cuándo:** relatos bíblicos, biografías e historias humanas.
   - **Motores:** clips de vídeo reales o generativos autorizados en planos hero + obras maestras de museo CC0 (`escena_25d_cine.py --modo relieve`) o puentes 2.5D.
3. **`#3` · Animación 100 % Local (3D Three.js / Blender + Sculta / Manim / 2.5D CC0)**
   - **Cuándo:** piezas 100 % modeladas y diseñadas localmente en tu PC/GPU sin generadores online ni gasto externo de tokens.
   - **Motores disponibles (elige 1 o combínalos):**
     - **Animación 3D Three.js (`motion-3d`):** 10 estilos de plató (maquetas, vistas explotadas, producto, rascacielos de datos, circuitos, personajes `ctx.personaje`).
     - **Animación 3D PBR (`Blender 5.3 + Sculta + blender_lookdev_pro.py + assets CC0`):** objetos hero, dioramas, arquitectura y escalas.
     - **Animación de Datos (`Manim CE` + `HyperFrames/GSAP Pro`):** finanzas, curvas y diagramas precisos.
     - **Profundidad 2.5D GPU (`profundidad_3d.py` / `paralaje_nativo_25d.py`):** profundidad 3D real, rack focus y partículas sobre arte propio o museos CC0 (sin generadores online salvo permiso expreso).
4. **`#4` · Cámara Real + Gráficos y Prédicas**
   - **Cuándo:** presentador a cámara, opinión, podcast y recorte de prédicas largas `16:9 → 9:16`.
   - **Motores:** limpieza de silencios (`limpiar_tomas_aroll.py`) + bokeh óptico RVM FP16 (`mejorar_aroll_gpu.py`) + SAM 2.1 + subtítulos V3 sin caja + apoyos laterales.

## 2. Los 4 Look Packs Oficiales (`look_pack`)
- **`editorial_claro`:** marfil luminoso, Playfair + Plus Jakarta, acento terracota.
- **`prensa_archivo`:** carbón cálido, Playfair + Lora + JetBrains Mono, rojo editorial.
- **`codice_sacro`:** obsidiana cálida, Cinzel + Cormorant, oro envejecido (bíblico/histórico).
- **`radar_tecnico`:** azul abismo, Space Grotesk + JetBrains Mono, cian táctico (mapas/datos/3D).

## 3. Prohibido (Anti-Slop)
- Diapositivas planas tipo PowerPoint sustituyendo evidencia, tarjetas oscuras genéricas en serie, grano SVG estático (`dp-grain`), personajes humanos dibujados en `<svg>` por código, humanos 3D en Blender (`MPFB2`), música Kevin MacLeod y SFX sintéticos.
