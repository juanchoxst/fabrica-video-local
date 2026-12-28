# Changelog

Todos los cambios relevantes del motor **Fábrica de Vídeo Local** se documentan en este archivo.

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
