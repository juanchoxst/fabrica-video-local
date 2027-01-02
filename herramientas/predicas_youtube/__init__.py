"""Pipeline 100 % local para procesar en lote grabaciones OBS de cultos y subir prédicas a YouTube.

Flujo operativo recomendado ("recortar y comprimir todo primero; subir manual o por API después"):
  1. `init-config`    -> Crea predicas_config.json y estructura del lote en proyectos/<lote>/
  2. `escanear`       -> Detecta archivos OBS, fechas reales (anti-remux) y deduplica en SQLite
  3. `analizar`       -> Recorta alabanza (DSP v2 + Whisper parcial + salto anuncios) y genera `reporte_revision.html`
  4. `preview`        -> Regenera `reporte_revision.html` offline (miniaturas + micro-audios 8 s)
  5. `importar-plan`  -> Importa revisiones rápidas hechas en plan_predicas.csv (Excel / VS Code)
  6. `renderizar`     -> Comprime 1 vídeo a la vez (NVENC 3-niveles, arreglo mono L/R, -14 LUFS, ficha .txt)
  7. `subir` / `marcar-subido` -> Subida opcional por YouTube API v3 (~15/día) o registro de subida manual
  8. `estado` / `limpiar` -> Resumen compacto (0 quema de tokens) y limpieza segura solo de MP4 ya subidos
"""

from __future__ import annotations

__version__ = "1.3.0"

__all__ = ["__version__"]
