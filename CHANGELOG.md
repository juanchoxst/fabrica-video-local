# Changelog

Todos los cambios relevantes del motor **Fábrica de Vídeo Local** se documentan en este archivo.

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
