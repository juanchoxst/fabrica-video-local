# Changelog

Todos los cambios relevantes del motor **Fábrica de Vídeo Local** se documentan en este archivo.

## [1.2.0] - 2027-01-02

Pipeline 100 % local, modular y liviano para procesar en lote grabaciones OBS de cultos (Windows 11 · RTX 3070 8 GB VRAM / 16 GB RAM) y subirlas por cupos diarios vía YouTube Data API v3 sin quemar tokens de IA.

### Añadido
- **Paquete `herramientas/predicas_youtube/` + CLI unificado `herramientas/predicas_lote.py`:** subcomandos `init-config`, `escanear`, `analizar`, `importar-plan`, `renderizar`, `subir`, `estado` y `limpiar` respaldados por una base **SQLite** (fuente única de verdad con máquina de estados `DISCOVERED -> ANALYZED -> APPROVED -> RENDERED -> UPLOADED -> VERIFIED | ERROR | SKIPPED`), huella SHA-256 rápida (≤ 3 MiB por archivo) y exportación/importación `plan_predicas.csv` (UTF-8 con BOM compatible con Excel en español y VS Code).
- **Extractor fiable de fechas reales OBS (`fechas.py`):** prioridad estricta `ffprobe` (`format_tags`/`stream_tags` convertido a zona horaria local) → fecha en nombre OBS (`YYYY-MM-DD`, `DD-MM-YYYY`, `YYYYMMDD`, español) → `mtime`, con `alerta_fecha` automática si hay discrepancia > 1 día por remux tardío y orden cronológico garantizado en SQLite, nombre MP4 (`YYYY-MM-DD__titulo-slug.mp4`), título y descripción.
- **Detector acústico anti-alabanza en streaming (`detector_alabanza.py`):** analiza audio 16 kHz mono con bajo consumo de RAM (compatible con Python 3.12 estándar y acelerado con NumPy) separando música/alabanza sostenida de predicación hablada (bandas espectrales sub-graves/voz/agudos, ratio de micropausas, dispersión dinámica RMS y suavizado con histéresis), aplicando márgenes conservadores anti-alabanza y alertando bloques musicales intermedios.
- **Refinamiento parcial con Whisper local en subproceso (`whisper_parcial.py` + `whisper_worker.py`):** transcribe únicamente ventanas cortas en los bordes del corte + los primeros ~8 minutos de la prédica (nunca cultos completos de 2 horas) y libera 100 % la VRAM GPU al terminar cada proceso.
- **Extractor determinista de citas bíblicas y títulos (`biblia_titulos.py`, 0 tokens LLM):** catálogo completo de los **66 libros de la Biblia** en español (abreviaturas, ordinales y números hablados 1–176), ranking de versículo clave, detección de títulos anunciados oralmente, prioridad estricta de título con tope de 100 caracteres preservando siempre la fecha y descripción estructurada.
- **Compresor FFmpeg en 1 sola pasada (`compresor.py`):** perfiles `ligero_hevc` (`hevc_nvenc` CQ 28, `-tag:v hvc1`), `compatible_h264` y `ultra_ligero` (720p30) con fallback automático a CPU, audio vocal en 2 pasadas (`highpass=80` + `acompressor` + `loudnorm -14.0 LUFS / -1.5 dBTP`), soporte opcional de `intro_video`, `cierre_video` (con silencio automático si no traen audio), `logo_png`, lower-third nativo y fecha discreta en overlay, escritura atómica (`.tmp.mp4` + validación `ffprobe`) y guardia térmica/cola GPU (`TurnoGPU` + `GuardiaTermica`).
- **Subidor YouTube Data API v3 (`subidor_youtube.py`):** imports lazy, OAuth 2.0 Desktop, deduplicación contra la playlist `uploads` del canal (1 unidad cada 50 vídeos), subida resumible en bloques de 8 MiB con backoff exponencial, guardado inmediato de `youtube_video_id` en SQLite, cupo diario (`--limite 15`), programación escalonada (`--programar-desde` + `--cada-horas`), manejo seguro de `uploadLimitExceeded` y limpieza segura solo de MP4 ya confirmados (jamás toca originales OBS).
- **Instalador liviano (`python herramientas/instalar.py predicas` + opción 8 en `Instalar.cmd`)** y `buscar_python_predicas()` en `_entorno.py`: instala solo `numpy` + librerías oficiales de YouTube API y verifica `ffmpeg`/`ffprobe` sin requerir Blender, Three.js, Manim ni HyperFrames.
- **Seguridad reforzada (`auditar_repo.py` + `.gitignore`):** bloqueo permanente de `client_secret*.json`, `token_youtube*.json`, `predicas_config.json`, extensiones `.sqlite`/`.sqlite3`/`.db` y secretos Google OAuth (`GOCSPX-...`).
- **Skill anti-quema de tokens (`.agents/skills/predicas-lote-youtube/SKILL.md`)** y suite completa de pruebas automatizadas (`herramientas/test_predicas_youtube.py`).

## [1.1.0] - 2026-12-29

Actualización mayor de robustez, seguimiento inteligente de rostros 9:16, producción de clips en lote y protección térmica GPU.

### Añadido
- **Seguidor de rostros y reencuadre inteligente 16:9 → 9:16 (`herramientas/reencuadre_inteligente.py`):** Pasada 1 en CPU streaming (`0 MB VRAM`, `< 150 MB RAM`) con OpenCV YuNet ONNX (fallback Haar Cascade + respaldo de movimiento), detección de cortes de escena, cámara virtual cinematográfica (look-ahead, deadzone anti-temblor, resorte amortiguado sin recorte en extremos), modos `auto`/`principal`/`podcast_corte`/`split_50_50`, hoja diagnóstica QA y Pasada 2 nativa en FFmpeg (`sendcmd` + `crop` + `h264_nvenc` seek-exacto `-g 15 -bf 0`).
- **Fábrica de clips en lote (`herramientas/lote_clips.py`):** convierte un vídeo largo (prédica, entrevista, podcast) + `clips.json` + `*_palabras.json` global en N clips verticales 9:16 listos para HyperFrames o DaVinci Resolve, rebanando subtítulos sin re-ejecutar Whisper.
- **Guardia térmica y cola GPU unificada (`herramientas/_gpu_guard.py`):** `TurnoGPU` (1 proceso GPU activo), `GuardiaTermica` (`74 °C → 69 °C`) y `liberar_vram()` integrados en todo el estudio.
- **Subtítulos V3 y QA ampliados:** diccionario ortográfico determinista (`--diccionario`), `--palabras-clave`, `--top-px` en `generar_subtitulos_hf.py`; malla `--zonas-seguras` (UI real Shorts/Reels/TikTok) y percentil P10 de luminancia en `qa_local.py`.
- **Mapas más rápidos y livianos (`herramientas/mapa_pro.mjs`):** caché local de tiles (`.cache/map_tiles/`), `--gpu` opcional con fallback SwiftShader y `-g 15 -bf 0`.
- **12 nuevas pruebas unitarias (`herramientas/test_reencuadre_y_fixes.py`)** (total 77 pruebas, 100 % compatibles con CI).

### Corregido
- **Evitado doble procesado vocal destructivo** entre `audio_humano_pro.py` / `mezclar.py voz` y `mezclar.py mezcla` mediante detección automática y flag `--voz-procesada`.
- **`mejorar_aroll_gpu.py`:** detecta automáticamente dimensiones reales de entrada (sin aplastar vídeos 9:16), reinicia memoria RVM en cortes de escena y exporta seek-exacto (`-g 15 -bf 0`).
- **`separar_objeto_sam2.py`:** activa `offload_video_to_cpu=True` y `offload_state_to_cpu=True` por defecto para GPUs de 8 GB VRAM, corrige `--preview-frame` y añade `-g 15 -bf 0`.
- **`efectos_aroll_gpu.py`:** reinicia memoria RVM tras saltos temporales, soporta `cx_rel`/`cy_rel` en `lean_in` y atenúa audio en `pause_point`.
- **`limpiar_tomas_aroll.py`:** chunking automático (> 35 cortes) para evitar picos de RAM en grabaciones largas, `--jump-cut-zoom` opcional y protección de énfasis retóricos cortos.
- **`exportar_davinci.py`:** lee duraciones reales con `probe_media()`, soporta `trim_start`, ancla cada marcador en el clip exacto del `<spine>` y añade pista V2 para overlays en `overlays_davinci/`.
- **Centralizados `find_ffmpeg()` / `find_ffprobe()` / `probe_media()`** en `_entorno.py` y aplicados en `qa_local.py`, `limpiar_voz_ia.py`, `acabado_cine.py`, `paralaje_nativo_25d.py`, `preparar_montaje.py`, `upscaler/escalar_gpu.py` y `gestor.py`.
- **`administrar.py limpiar-pruebas`:** conserva intactas las carpetas fuente `blender/` y `arte_2d/`.

## [1.0.0] - 2026-12-28

Primera versión pública estable para **Windows 11 + GPU NVIDIA (CUDA/OptiX)** lista para producción audiovisual local y operación asistida por agentes IA.

### Añadido
- **10 Skills genéricas para agentes IA** en `.agents/skills/` (orquestación, guiones con Gancho Invertido, audio `-14.0 LUFS`, cámara real/prédicas, narrativa visual, cartografía neón, HyperFrames Pro, Blender/Manim, miniaturas CTR y `motion-3d`).
- **Motor `motion-3d` (Three.js)** completo incluido en el repositorio con 10 estilos de plató, iluminación de estudio, bokeh, bloom, guardia térmica NVIDIA y descarga automática verificada (SHA-256) de fuentes OFL en `preparar.py`.
- **Instalador modular completo (`herramientas/instalar.py` + `Instalar.cmd`)**: descarga y verifica por SHA-256 las **16 fuentes SIL OFL** de los 4 Look Packs, copia plugins de GSAP, instala `Pillow` y `playwright` en `vision_env` y añade los módulos `limpieza` (UVR) y `motion3d`.
- **GitHub Actions CI (`.github/workflows/ci.yml`)**: valida en cada push/PR la auditoría de privacidad/binarios (`auditar_repo.py --todo`), compilación Python y la suite completa de 65 pruebas unitarias.
- **Licencia MIT** (`LICENSE`) y documentación v1.0 (`README.md`, `herramientas/INDICE_ARQUITECTURA.md`).

### Corregido
- Eliminada la referencia muerta a `visual_engine/editorial.py` en `herramientas/pipeline_incremental.py` e incluidos los módulos activos (`motion_pro.py`, `narrativa_2d.py`, `aroll_efectos.py`).
- Corregido `probar_ffmpeg()` en `.agents/skills/motion-3d/motor/preparar.py` para detectar FFmpeg del sistema sin depender de `imageio-ffmpeg`.
- Corregido `SyntaxWarning` y añadido fallback a `yt-dlp` en `PATH` en `herramientas/yt-dlp/descargar.py`.
- Corregido `_a_url_file` en `herramientas/exportar_davinci.py` usando `Path.as_uri()`.
- Retirado el archivo obsoleto `herramientas/portables.json`.
- Sincronizados `README.md`, `GEMINI.md`, `documentacion/ESTILOS.md` y `recursos/catalogo_estilos/catalogo_maestro.json` con los **4 Formatos Oficiales** y la prioridad **100 % local**.
