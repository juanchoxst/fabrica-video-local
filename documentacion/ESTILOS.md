# Los 3 Formatos Ganadores y 4 Look Packs

> Fuente única viva: `recursos/catalogo_estilos/catalogo_maestro.json` (y `recursos/catalogo_estilos/mezclador.html`).

## 1. Formatos Ganadores (Movimiento Real Primero)

1. **`#1` · Documental / Explicador en Movimiento Real** *(Recomendado #1)*
   - **Cuándo:** investigación, actualidad, historia, ciencia, finanzas, geografía.
   - **Base:** voz humana real (`audio_humano_pro.py`) o A-roll + **clips de vídeo reales** (`buscar_video_real.py`: Archive.org, Wikimedia, Pexels, grabaciones reales) + mapas satelitales neón (`mapa_pro.mjs`) + documentos primarios resaltados + gráficos bespoke (`motion-3d`, Manim o HyperFrames).
2. **`#2` · Narrativa Visual Cinematográfica (Movimiento Real)**
   - **Cuándo:** relatos bíblicos, biografías e historias humanas.
   - **Base:** clips de vídeo reales (propios, archivo CC0 o vídeo generativo autorizado en los 3–6 planos hero) + puentes puntuales de museo CC0 (`escena_25d_cine.py --modo relieve`) o `profundidad_3d.py` (`≤ 30 %` del vídeo; jamás un slideshow de 8 fotos congeladas).
3. **`#3` · Cámara Real + Gráficos y Prédicas**
   - **Cuándo:** presentador a cámara, opinión, podcast y recorte de prédicas largas `16:9 → 9:16`.
   - **Base:** limpieza automática de silencios (`limpiar_tomas_aroll.py`) + bokeh óptico RVM FP16 (`mejorar_aroll_gpu.py`) + SAM 2.1 + subtítulos V3 sin caja + apoyos laterales limpios.

## 2. Los 4 Look Packs Oficiales (`look_pack`)
- **`editorial_claro`:** marfil luminoso, Playfair + Plus Jakarta, acento terracota.
- **`prensa_archivo`:** carbón cálido, Playfair + Lora + JetBrains Mono, rojo editorial.
- **`codice_sacro`:** obsidiana cálida, Cinzel + Cormorant, oro envejecido (bíblico/histórico).
- **`radar_tecnico`:** azul abismo, Space Grotesk + JetBrains Mono, cian táctico (mapas/datos).

## 3. Prohibido (Anti-Slop)
- Diapositivas planas tipo PowerPoint sustituyendo evidencia, tarjetas oscuras genéricas en serie, grano SVG estático (`dp-grain`), personajes humanos dibujados en `<svg>` por código, humanos 3D en Blender (`MPFB2`), música Kevin MacLeod y SFX sintéticos.
