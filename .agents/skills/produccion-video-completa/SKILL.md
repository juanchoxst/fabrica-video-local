---
name: produccion-video-completa
description: >-
  Director de Orquesta end-to-end del estudio (YouTube 16:9 4K y Shorts/Reels 9:16 1080p):
  4 Formatos Oficiales en movimiento real y 3D local, reglas anti-slop destiladas, audio humano o expresivo
  (-14.0 LUFS), flujo híbrido DaVinci Resolve (FCPXML) + HyperFrames Pro y 2 STOP GATES claros.
---

# Director de Orquesta — Producción Audiovisual Real

Cada proyecto vive en `proyectos/<YYYY-MM-DD_nombre>/`. Activa **solo 1–3 skills** según la fase.

## 1. Los 4 Formatos Oficiales (Fuente única: `recursos/catalogo_estilos/catalogo_maestro.json`)

Antes de producir un vídeo nuevo (salvo que el usuario ya lo indique), usa **`ask_question` mostrando SIEMPRE los 4 Formatos completos** (marcando 1 como `(Recommended)`, nunca ocultando opciones) + el Look Pack (`editorial_claro`, `prensa_archivo`, `codice_sacro`, `radar_tecnico`) y la marca (`ninguna` o cualquier perfil definido en `herramientas/marcas.json`):

| # | Formato | Cuándo usarlo | Motores reales |
| :-: | :--- | :--- | :--- |
| **#1** | **Documental / Explicador en Movimiento Real** | Investigación, historia, actualidad, geografía, prensa | Voz real o A-roll + **clips de vídeo reales** (`buscar_video_real.py`) + mapas neón (`mapa_pro.mjs`) + documentos resaltados |
| **#2** | **Narrativa Visual Cinematográfica** | Relatos bíblicos, biografías, historias humanas dramáticas | Clips de vídeo reales o generativos autorizados en planos hero + museos CC0 (`escena_25d_cine.py --modo relieve`) o puentes 2.5D |
| **#3** | **Animación 100 % Local (3D Three.js / Blender + Sculta / Manim / 2.5D CC0)** | Piezas modeladas y diseñadas localmente en tu PC (0 generadores online) | **`motion-3d`** (Three.js, 10 estilos de plató), **Blender 5.3 + Sculta + assets CC0**, **Manim CE + GSAP Pro**, o **`profundidad_3d.py` / `paralaje_nativo_25d.py`** sobre arte propio o museos CC0 |
| **#4** | **Cámara Real + Gráficos y Prédicas** | Presentador a cámara, opinión, podcast y recorte de prédicas largas | `camara-aroll-y-predicas` (limpieza silencios, bokeh RVM, SAM 2.1) + subtítulos V3 sin caja + apoyos laterales |

## 2. Reglas Anti-Slop Innegociables (Destiladas para Dirección de Arte)
0. **Prioridad 100 % LOCAL (0 generadores online sin permiso):** Prioriza siempre el combo local en tu PC/GPU (`motion-3d` Three.js, `Blender 5.3 + Sculta + assets CC0`, `Manim CE`, vídeo real `buscar_video_real.py`, mapas `mapa_pro.mjs` y museos CC0 `buscar_evidencia.py`). **PROHIBIDO invocar `image-generator` / Nano Banana, Kling AI u otro generador online de imágenes o vídeo sin pedir y recibir permiso explícito del usuario antes.**
1. **Muestra acción, no diapositivas:** el vídeo debe enseñar algo ocurriendo (vídeo real, escena 3D modelada, mapa en movimiento, documento real, objeto 3D físico), nunca tarjetas de texto sobre fondo azul oscuro.
2. **Prohibido el "chrome" de plantilla IA:** cero contadores en esquinas (`01 / CAPÍTULO`), cero marcos HUD, cero cajas oscuras repetidas con borde fino, cero grano SVG estático, cero fades planos `opacity: 0 -> 1` entre escenas.
3. **1 solo foco visual y 0 redundancia textual:** en `9:16` con subtítulos no repitas la voz en pastillas ni cajas. Deja el arte/vídeo limpio `75–85 %` del encuadre; usa `0–1` ancla breve (`≤ 4` palabras) y máximo `1` bloque de datos (`≤ 18` palabras) en todo el Short.
4. **Ritmo vivo y cortes con intención:** cambio visual cada `2.5–4.5 s` en Shorts (`4–7 s` en YouTube). Corta en movimiento, usa silencios musicales de `0.4–1.0 s` antes de revelaciones clave y respeta el raccord visual.
5. **3 planos de profundidad y luz motivada (en 3D/escenas):** primer plano desenfocado (`FG`) → sujeto (`MG`) → fondo con atmósfera (`BG`), exposición legible en móvil (`YAVG >= 65` noche / `>= 95` general).
6. **Sin clichés en tragedias:** en hechos reales trágicos, sobriedad absoluta (corte a silencio + homenaje sobrio; jamás *"comenta si lo sabías"* ni chimes alegres).

## 3. Flujo en 6 Fases (1 proceso GPU a la vez)

### Fase 1 — 🛑 STOP GATE #1: Guion, Fact-Check y Recursos Reales
1. Lee `guiones-y-retencion` → redacta guion oral humano + verifica `hechos.json` con `realidad_visual` (`que_hay` / `que_no_hay`).
2. Busca **vídeo real y evidencia primaria primero**:
   - Clips de vídeo reales CC0/archivo/stock: `python herramientas/buscar_video_real.py --buscar "..."`
   - Museos CC0 y fotos verificadas: `python herramientas/buscar_evidencia.py --buscar "..."`
   - Siluetas GeoJSON para mapas: `python herramientas/buscar_silueta_mapa.py --buscar "..."`
3. **🛑 DETENTE:** muestra guion numerado + `realidad_visual` + inventario de recursos obtenidos y faltantes. Espera aprobación explícita antes de producir audio o vídeo.

### Fase 2 — Audio Profesional (`audio-y-voz-pro`)
- **Prioridad #1 (mejor calidad):** el presentador graba su voz real → `python herramientas/audio_humano_pro.py --entrada voz_cruda.wav --proyecto proyectos/<p>` (limpia eco/ruido UVR opcional, recorta silencios muertos, transcribe palabra por palabra con Whisper CUDA y deja `locucion_completa.wav` + `locucion_completa_palabras.json` + `.srt`).
- **Opción B (Qwen3-TTS):** solo con perfiles vocales realmente distintos en `banco_voces.json` → `generar_guion.py` → Whisper CUDA.
- **Mezcla `-14.0 LUFS`:** música moderna real (`banda.json`, **prohibido Kevin MacLeod**) + SFX reales CC0 (`recursos/sfx/estudio_real/`) + `mezclar.py mezcla` → verificar `Estado: OK`.

### Fase 3 — Piezas Visuales Especializadas (según formato)
- **Mapas satelitales neón:** `mapas-3d-etiquetados` (`buscar_silueta_mapa.py` + `mapa_pro.mjs`).
- **A-roll / Prédicas:** `camara-aroll-y-predicas`.
- **Narrativa con vídeo real / clips hero:** `narrativa-visual-hibrida`.
- **Explicadores 3D en Three.js:** `motion-3d` (solo objetos/datos/productos).
- **Props 3D PBR o gráficas matemáticas:** `cine-3d-puro` (Blender + Sculta + `blender_lookdev_pro.py` o Manim).

### Fase 4 — Ensamble: ¿DaVinci Resolve o HyperFrames?
- **Ruta Cine / Montaje Editorial Completo (Recomendada para YouTube y piezas estrella):**
  - Usa HyperFrames SOLO para generar subtítulos, documentos resaltados o overlays puntuales, y ejecuta:
    ```powershell
    python herramientas/exportar_davinci.py --proyecto proyectos/<p>
    ```
  - Abre el `montaje_davinci.fcpxml` generado en **DaVinci Resolve 21** (`File → Import → Timeline...`) para pulir ritmo, J-cuts/L-cuts, transiciones ópticas y color final.
- **Ruta Ágil Directa a MP4 (Shorts rápidos / A-roll / Mapas + Subtítulos):**
  - Compila en HyperFrames (`hyperframes-estudio-pro`) con `nuevo_proyecto_hf.py` + `generar_subtitulos_hf.py --estilo cine_editorial` + `visual_engine/compilar.py` (o composiciones HTML bespoke).

### Fase 5 — 🛑 STOP GATE #2: Revisión Hero, QA y Exportación
1. Valida plan y recursos: `python herramientas/estudio.py --proyecto proyectos/<p>` y `python herramientas/qa_local.py --hf proyectos/<p>/hf_video`.
2. **🛑 DETENTE:** genera 2–3 capturas clave (`hyperframes.cmd snapshot --at ...`), inspecciónalas con `read_file` y muéstralas al usuario antes del render final (salvo dispensa expresa).
3. Exporta MP4 validado (`30 fps`, `-14.0 LUFS`; sin tope rígido de 45 MiB — si supera 150 MiB recomprime en segundos con FFmpeg sin re-renderizar):
   `python herramientas/administrar.py render --proyecto <p> --hf hf_video --formato short` (o `youtube`).

### Fase 6 — Entrega y Metadatos
- Guarda `proyectos/<p>/FACTCHECK_Y_METADATOS.md` y entrega en chat: título ganador (`≤ 65` chars) + 1–2 alternativos, descripción YouTube con créditos verificados (y capítulos si `16:9`), copy TikTok/Reels/FB, hashtags SEO y comentario fijado. Si es `16:9`, genera miniatura con `miniaturas-youtube-ctr`.
