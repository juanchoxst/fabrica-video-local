"""Pipeline 100 % local para procesar en lote grabaciones OBS de cultos y subir prédicas a YouTube.

Flujo operativo recomendado ("recortar todo primero, subir ~15/día al final del día"):
  1. `init-config`    -> Crea predicas_config.json y estructura del lote en proyectos/<lote>/
  2. `escanear`       -> Detecta archivos OBS, fechas reales y deduplica en SQLite
  3. `analizar`       -> Recorta alabanza (detector acústico + Whisper parcial opcional) y extrae citas/título
  4. `importar-plan`  -> Importa revisiones rápidas hechas en plan_predicas.csv (Excel / VS Code)
  5. `renderizar`     -> Comprime 1 vídeo a la vez (NVENC/CPU, -14 LUFS, overlays/intro/cierre opcionales)
  6. `subir`          -> Sube por cupos diarios vía YouTube Data API v3 sin duplicados
  7. `estado` / `limpiar` -> Estado compacto (0 quema de tokens) y limpieza segura solo de MP4 ya subidos
"""

from __future__ import annotations

__version__ = "1.2.0"

__all__ = ["__version__"]
