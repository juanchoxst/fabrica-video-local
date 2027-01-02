"""Gestión de configuración local del pipeline de prédicas (siempre fuera de Git)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PLANTILLA_CONFIG = Path(__file__).resolve().parent / "predicas_config.ejemplo.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "lote_dir": "proyectos/lote_predicas",
    "carpeta_entrada": "",
    "extensiones_video": [".mkv", ".mp4", ".mov", ".ts", ".flv", ".m4v"],
    "recursivo": True,
    "canal_nombre": "Canal de Predicas",
    "predicador_default": "",
    "zona_horaria": "local",
    "formato_fecha_titulo": "YYYY-MM-DD",
    "plantilla_titulo": "{titulo} | {fecha}",
    "descripcion_pie": "Suscribete al canal para recibir cada nuevo mensaje.",
    "etiquetas_default": ["predicacion", "mensaje biblico", "estudio biblico"],
    "categoria_youtube_id": "22",
    "idioma_youtube": "es",
    "privacidad_default": "unlisted",
    "limite_diario_subidas": 15,
    "playlist_id": "",
    "miniatura_default": "",
    "credenciales_oauth": "proyectos/lote_predicas/credenciales/client_secret.json",
    "token_oauth": "proyectos/lote_predicas/credenciales/token_youtube.json",
    "analisis": {
        "usar_whisper": True,
        "whisper_modelo": "large-v3-turbo",
        "whisper_device": "auto",
        "whisper_compute_type": "int8_float16",
        "whisper_beam_size": 1,
        "whisper_ventana_borde_s": 90,
        "whisper_extracto_inicio_s": 540,
        "saltar_anuncios_auto": True,
        "generar_preview_html": True,
        "preferir_nombre_obs_en_remux": True,
        "margen_inicio_anti_alabanza_s": 4.0,
        "margen_fin_anti_alabanza_s": 4.0,
        "min_duracion_predica_s": 300,
        "bloque_musica_intermedia_alerta_s": 45.0,
    },
    "render": {
        "perfil": "ligero_hevc",
        "forzar_cpu": False,
        "fps_max": 30,
        "audio_lufs": -14.0,
        "audio_tp": -1.5,
        "audio_lra": 11.0,
        "audio_bitrate": "128k",
        "corregir_audio_mono_canal": True,
        "micro_fades": True,
        "generar_ficha_manual_txt": True,
        "intro_video": "",
        "cierre_video": "",
        "logo_png": "",
        "logo_posicion": "top-right",
        "logo_opacidad": 0.75,
        "logo_ancho_px": 140,
        "lower_third_activo": False,
        "lower_third_inicio_s": 4.0,
        "lower_third_duracion_s": 7.0,
        "mostrar_fecha_overlay": False,
        "fuente_overlay": "",
        "temp_gpu_parar": 74,
        "temp_gpu_seguir": 69,
        "sin_guardia_termica": False,
        "limpiar_al_subir": False,
    },
}


def _fusionar_diccionarios(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    resultado = copy.deepcopy(base)
    for clave, valor in override.items():
        if isinstance(valor, dict) and isinstance(resultado.get(clave), dict):
            resultado[clave] = _fusionar_diccionarios(resultado[clave], valor)
        else:
            resultado[clave] = copy.deepcopy(valor)
    return resultado


def resolver_ruta(ruta: str | Path, base: Path = ROOT) -> Path:
    """Resuelve una ruta absoluta o relativa respecto a `base`."""
    p = Path(ruta)
    if p.is_absolute():
        return p
    return (base / p).resolve()


def cargar_config(ruta_config: str | Path | None = None, base: Path = ROOT) -> dict[str, Any]:
    """Carga `predicas_config.json` fusionado sobre los valores por defecto."""
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if ruta_config:
        p = resolver_ruta(ruta_config, base)
        if not p.is_file():
            raise FileNotFoundError(f"No se encontró el archivo de configuración: {p}")
        datos = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(datos, dict):
            raise ValueError(f"La configuración debe ser un objeto JSON: {p}")
        cfg = _fusionar_diccionarios(cfg, datos)
    return cfg


def crear_config_inicial(
    destino: str | Path,
    *,
    lote_dir: str | Path | None = None,
    carpeta_entrada: str | Path | None = None,
    canal_nombre: str | None = None,
    predicador_default: str | None = None,
    perfil: str | None = None,
    forzar: bool = False,
    base: Path = ROOT,
) -> tuple[Path, dict[str, Any]]:
    """Genera un `predicas_config.json` listo para usar y crea la estructura del lote."""
    cfg_path = resolver_ruta(destino, base)
    if cfg_path.exists() and not forzar:
        raise FileExistsError(
            f"Ya existe {cfg_path}. Usa --forzar para sobrescribir o edítalo directamente."
        )

    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if lote_dir is not None:
        lote_rel = str(lote_dir).replace("\\", "/")
        cfg["lote_dir"] = lote_rel
        cfg["credenciales_oauth"] = f"{lote_rel.rstrip('/')}/credenciales/client_secret.json"
        cfg["token_oauth"] = f"{lote_rel.rstrip('/')}/credenciales/token_youtube.json"
    if carpeta_entrada is not None:
        cfg["carpeta_entrada"] = str(carpeta_entrada)
    if canal_nombre is not None:
        cfg["canal_nombre"] = canal_nombre
    if predicador_default is not None:
        cfg["predicador_default"] = predicador_default
    if perfil is not None:
        cfg["render"]["perfil"] = perfil

    lote_path = resolver_ruta(cfg["lote_dir"], base)
    for sub in ("renderizados", "credenciales", "cache_analisis"):
        (lote_path / sub).mkdir(parents=True, exist_ok=True)

    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return cfg_path, cfg


def rutas_lote(cfg: dict[str, Any], base: Path = ROOT) -> dict[str, Path]:
    """Devuelve las rutas canónicas dentro de la carpeta del lote."""
    lote = resolver_ruta(cfg.get("lote_dir") or "proyectos/lote_predicas", base)
    return {
        "lote": lote,
        "db": lote / "estado_predicas.sqlite",
        "csv": lote / "plan_predicas.csv",
        "reporte_html": lote / "reporte_revision.html",
        "log": lote / "ultimo_proceso.log",
        "renderizados": lote / "renderizados",
        "lista_manual_csv": lote / "renderizados" / "LISTA_SUBIDA_MANUAL.csv",
        "credenciales": lote / "credenciales",
        "cache": lote / "cache_analisis",
        "client_secret": resolver_ruta(
            cfg.get("credenciales_oauth") or (lote / "credenciales" / "client_secret.json"),
            base,
        ),
        "token_oauth": resolver_ruta(
            cfg.get("token_oauth") or (lote / "credenciales" / "token_youtube.json"),
            base,
        ),
    }
