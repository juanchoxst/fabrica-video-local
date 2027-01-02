"""Subida masiva por cupos diarios vía YouTube Data API v3 con deduplicación, resumable y limpieza segura.

Todos los imports de `googleapiclient` / `google_auth_oauthlib` son lazy para que el repositorio
y CI funcionen al 100 % sin estas dependencias instaladas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import time
from typing import Any, Callable

from .db import RepositorioPredicas
from .fechas import quitar_acentos

SCOPES_YOUTUBE: list[str] = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
]

CHUNK_SIZE_BYTES = 8 * 1024 * 1024  # 8 MiB
ESTADOS_HTTP_REINTENTABLES = {500, 502, 503, 504}
PRIVACIDADES_VALIDAS = ("unlisted", "private", "public")


class ErrorAutenticacionYouTube(RuntimeError):
    """Error claro de OAuth 2.0 (incluyendo expiración de 7 días en modo Testing)."""


class ErrorDependenciasYouTube(ImportError):
    """Faltan librerías de YouTube API (instalar con `python herramientas/instalar.py predicas`)."""


@dataclass
class ResumenSubidaLote:
    subidos: int = 0
    duplicados_canal: int = 0
    omitidos: int = 0
    errores: int = 0
    limpiados: int = 0
    pausado_por_cupo: bool = False
    motivo_pausa: str = ""
    detalles: list[dict[str, Any]] = field(default_factory=list)


def normalizar_titulo_dedup(titulo: str) -> str:
    """Normaliza un título para comparar contra los vídeos ya existentes en el canal."""
    s = quitar_acentos(titulo or "").lower()
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return re.sub(r"\s+", " ", s)


def _importar_google_libs() -> tuple[Any, Any, Any, Any, Any]:
    try:
        from google.auth.exceptions import RefreshError  # type: ignore
        from google.auth.transport.requests import Request  # type: ignore
        from google.oauth2.credentials import Credentials  # type: ignore
        from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore
        from googleapiclient.discovery import build  # type: ignore
    except ImportError as exc:
        raise ErrorDependenciasYouTube(
            "Faltan dependencias de YouTube Data API v3. Instálalas con:\n"
            "  python herramientas/instalar.py predicas"
        ) from exc
    return Credentials, InstalledAppFlow, Request, RefreshError, build


def construir_servicio_youtube(
    client_secret_path: str | Path,
    token_path: str | Path,
) -> Any:
    """Autentica con OAuth 2.0 Desktop y devuelve el cliente `youtube` v3."""
    Credentials, InstalledAppFlow, Request, RefreshError, build = _importar_google_libs()

    secret_p = Path(client_secret_path)
    token_p = Path(token_path)
    creds = None

    if token_p.is_file():
        creds = Credentials.from_authorized_user_file(str(token_p), SCOPES_YOUTUBE)

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError as exc:
            raise ErrorAutenticacionYouTube(
                "El token OAuth de YouTube expiró o fue revocado.\n"
                "Causa frecuente: tu app de Google Cloud está en modo 'Testing' (los tokens caducan a los 7 días).\n"
                f"Solución rápida: borra '{token_p.name}' y vuelve a ejecutar `subir` para re-autorizar "
                "(o pasa la pantalla de consentimiento OAuth a 'In production' en Google Cloud Console)."
            ) from exc

    if not creds or not creds.valid:
        if not secret_p.is_file():
            raise ErrorAutenticacionYouTube(
                f"No se encontró `client_secret.json` en: {secret_p}\n"
                "Descárgalo desde Google Cloud Console (Credenciales -> ID de cliente OAuth -> App de escritorio) "
                "y guárdalo en esa ruta (siempre fuera de Git)."
            )
        flow = InstalledAppFlow.from_client_secrets_file(str(secret_p), SCOPES_YOUTUBE)
        creds = flow.run_local_server(port=0)

    token_p.parent.mkdir(parents=True, exist_ok=True)
    token_p.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def obtener_videos_existentes_canal(
    servicio: Any,
    *,
    max_paginas: int = 40,
) -> dict[str, dict[str, str]]:
    """Indexa los vídeos ya subidos al canal usando `channels.list` + `playlistItems.list` (1 unidad / 50 vídeos)."""
    resp_ch = servicio.channels().list(part="contentDetails", mine=True).execute()
    items = resp_ch.get("items") or []
    if not items:
        return {}
    uploads_id = (
        items[0].get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads") or ""
    )
    if not uploads_id:
        return {}

    indice: dict[str, dict[str, str]] = {}
    page_token: str | None = None
    for _ in range(max_paginas):
        kwargs: dict[str, Any] = {
            "part": "snippet",
            "playlistId": uploads_id,
            "maxResults": 50,
        }
        if page_token:
            kwargs["pageToken"] = page_token
        resp = servicio.playlistItems().list(**kwargs).execute()
        for it in resp.get("items") or []:
            snip = it.get("snippet") or {}
            titulo = str(snip.get("title") or "").strip()
            vid = str((snip.get("resourceId") or {}).get("videoId") or "").strip()
            if titulo and vid:
                indice[normalizar_titulo_dedup(titulo)] = {"video_id": vid, "titulo": titulo}
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return indice


def _extraer_status_y_razones_http(exc: Exception) -> tuple[int | None, list[str]]:
    status: int | None = None
    razones: list[str] = []

    resp = getattr(exc, "resp", None)
    if resp is not None:
        raw_st = getattr(resp, "status", None)
        if raw_st is not None:
            try:
                status = int(raw_st)
            except (TypeError, ValueError):
                pass

    content = getattr(exc, "content", None)
    if isinstance(content, bytes):
        try:
            content = content.decode("utf-8", errors="ignore")
        except Exception:
            content = ""
    if isinstance(content, str) and content.strip().startswith("{"):
        try:
            payload = json.loads(content)
            for err in (payload.get("error") or {}).get("errors") or []:
                if err.get("reason"):
                    razones.append(str(err["reason"]))
        except Exception:
            pass

    for err in getattr(exc, "error_details", None) or []:
        if isinstance(err, dict) and err.get("reason"):
            razones.append(str(err["reason"]))

    txt = str(exc)
    for clave in ("uploadLimitExceeded", "quotaExceeded", "dailyLimitExceeded", "invalid_grant"):
        if clave.lower() in txt.lower() and clave not in razones:
            razones.append(clave)
    return status, razones


def es_error_cupo_youtube(exc: Exception) -> bool:
    _, razones = _extraer_status_y_razones_http(exc)
    razones_low = {r.lower() for r in razones}
    return bool(razones_low & {"uploadlimitexceeded", "quotaexceeded", "dailylimitexceeded"})


def parsear_programar_desde_utc(texto: str) -> datetime:
    """Convierte `--programar-desde` (`YYYY-MM-DD HH:MM` o ISO-8601) a datetime UTC."""
    raw = (texto or "").strip()
    if not raw:
        raise ValueError("`programar_desde` está vacío.")
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw.replace(" ", "T"))
    if dt.tzinfo is None:
        tz_local = datetime.now().astimezone().tzinfo
        dt = dt.replace(tzinfo=tz_local)
    return dt.astimezone(timezone.utc)


def limpiar_render_seguro(
    predica: dict[str, Any],
    repo: RepositorioPredicas,
    *,
    renderizados_dir: Path | None = None,
    dry_run: bool = False,
) -> tuple[bool, str]:
    """Borra ÚNICAMENTE el MP4 renderizado ya confirmado en YouTube; JAMÁS toca el crudo OBS."""
    if predica.get("estado") not in ("UPLOADED", "VERIFIED") or not predica.get("youtube_video_id"):
        return False, "No está confirmado como subido en YouTube."

    ruta_render_str = str(predica.get("ruta_render") or "").strip()
    ruta_origen_str = str(predica.get("ruta_origen") or "").strip()
    if not ruta_render_str:
        return False, "Sin ruta_render registrada."

    p_render = Path(ruta_render_str).resolve()
    p_origen = Path(ruta_origen_str).resolve() if ruta_origen_str else None
    if p_origen is not None and p_render == p_origen:
        raise ValueError(f"BLOQUEADO: ruta_render coincide con el archivo original OBS ({p_origen}).")

    if renderizados_dir is not None:
        base_r = renderizados_dir.resolve()
        try:
            p_render.relative_to(base_r)
        except ValueError as exc:
            raise ValueError(
                f"BLOQUEADO: ruta_render ({p_render}) está fuera de la carpeta renderizados/ ({base_r})."
            ) from exc

    if not p_render.is_file():
        if not dry_run and not predica.get("render_limpiado"):
            repo.marcar_render_limpiado(int(predica["id"]))
        return False, "El MP4 renderizado ya no existía en disco."

    if dry_run:
        return True, f"[DRY-RUN] Eliminaría {p_render.name} (original OBS intacto)."

    p_render.unlink()
    repo.marcar_render_limpiado(int(predica["id"]))
    return True, f"Eliminado MP4 renderizado {p_render.name} (original OBS intacto)."


def _crear_media_upload(ruta_mp4: Path, media_factory: Callable[..., Any] | None = None) -> Any:
    if media_factory is not None:
        return media_factory(str(ruta_mp4), chunksize=CHUNK_SIZE_BYTES, resumable=True, mimetype="video/mp4")
    from googleapiclient.http import MediaFileUpload  # type: ignore

    return MediaFileUpload(str(ruta_mp4), chunksize=CHUNK_SIZE_BYTES, resumable=True, mimetype="video/mp4")


def subir_un_video_resumible(
    servicio: Any,
    *,
    ruta_mp4: Path,
    titulo: str,
    descripcion: str,
    etiquetas: list[str],
    categoria_id: str = "22",
    idioma: str = "es",
    privacidad: str = "unlisted",
    publish_at_utc: str = "",
    media_factory: Callable[..., Any] | None = None,
    max_reintentos: int = 5,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str:
    """Ejecuta subida resumible por bloques de 8 MiB con backoff exponencial."""
    status_body: dict[str, Any] = {
        "privacyStatus": "private" if publish_at_utc else privacidad,
        "selfDeclaredMadeForKids": False,
    }
    if publish_at_utc:
        status_body["publishAt"] = publish_at_utc

    body: dict[str, Any] = {
        "snippet": {
            "title": titulo[:100],
            "description": descripcion[:4950],
            "tags": etiquetas[:20],
            "categoryId": str(categoria_id or "22"),
            "defaultLanguage": idioma,
            "defaultAudioLanguage": idioma,
        },
        "status": status_body,
    }

    media = _crear_media_upload(ruta_mp4, media_factory=media_factory)
    request = servicio.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    reintentos = 0
    while response is None:
        try:
            _status, response = request.next_chunk()
        except Exception as exc:
            if es_error_cupo_youtube(exc):
                raise
            http_code, _ = _extraer_status_y_razones_http(exc)
            es_transitorio = (http_code in ESTADOS_HTTP_REINTENTABLES) or isinstance(exc, (OSError, TimeoutError))
            if not es_transitorio or reintentos >= max_reintentos:
                raise
            reintentos += 1
            espera = min(32.0, float(2**reintentos))
            sleep_fn(espera)

    video_id = str((response or {}).get("id") or "").strip()
    if not video_id:
        raise RuntimeError(f"YouTube no devolvió videoId tras subir {ruta_mp4.name}.")
    return video_id


def subir_lote_youtube(
    repo: RepositorioPredicas,
    cfg: dict[str, Any],
    *,
    renderizados_dir: Path,
    client_secret_path: Path,
    token_path: Path,
    limite: int = 15,
    privacidad: str | None = None,
    programar_desde: str = "",
    cada_horas: float = 24.0,
    playlist_id: str = "",
    miniatura_path: str | Path | None = None,
    limpiar_al_subir: bool = False,
    dry_run: bool = False,
    verificar_duplicados_canal: bool = True,
    ids: list[int] | None = None,
    servicio_inyectado: Any = None,
    media_factory: Callable[..., Any] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> ResumenSubidaLote:
    """Sube vídeos en estado `RENDERED` en orden cronológico respetando cupo diario y cero duplicados."""
    priv = (privacidad or str(cfg.get("privacidad_default") or "unlisted")).strip().lower()
    if priv not in PRIVACIDADES_VALIDAS:
        raise ValueError(f"Privacidad inválida: {priv!r}. Válidas: {PRIVACIDADES_VALIDAS}")

    dt_prog_base = parsear_programar_desde_utc(programar_desde) if programar_desde else None
    pendientes = repo.listar(estados=["RENDERED"], ids=ids)
    resumen = ResumenSubidaLote()
    if not pendientes:
        return resumen

    servicio = servicio_inyectado
    if servicio is None and not dry_run:
        servicio = construir_servicio_youtube(client_secret_path, token_path)

    existentes_canal: dict[str, dict[str, str]] = {}
    if verificar_duplicados_canal and servicio is not None:
        existentes_canal = obtener_videos_existentes_canal(servicio)

    pl_id = (playlist_id or str(cfg.get("playlist_id") or "")).strip()
    mini_raw = miniatura_path or cfg.get("miniatura_default") or ""
    mini_p = Path(mini_raw) if mini_raw else None
    if mini_p and not mini_p.is_file():
        mini_p = None

    etiquetas = [str(t) for t in (cfg.get("etiquetas_default") or []) if str(t).strip()]
    cat_id = str(cfg.get("categoria_youtube_id") or "22")
    idioma = str(cfg.get("idioma_youtube") or "es")

    indice_programacion = 0
    for pred in pendientes:
        if resumen.subidos >= int(limite):
            break

        pid = int(pred["id"])
        titulo = (pred.get("titulo_final") or pred.get("titulo_sugerido") or f"Predicación | {pred['fecha_grabacion']}")[:100]
        descripcion = pred.get("descripcion") or f"{titulo}\n\nFecha de grabación: {pred['fecha_grabacion']}"
        ruta_mp4 = Path(pred.get("ruta_render") or "")

        # 1. Idempotencia local: si ya tiene youtube_video_id en SQLite, marcar VERIFIED y saltar
        if pred.get("youtube_video_id"):
            if not dry_run:
                repo.marcar_estado(pid, "VERIFIED", detalle="Ya tenía youtube_video_id registrado")
            resumen.duplicados_canal += 1
            resumen.detalles.append({"id": pid, "accion": "ya_registrado", "video_id": pred["youtube_video_id"]})
            continue

        # 2. Deduplicación contra el canal de YouTube
        clave_tit = normalizar_titulo_dedup(titulo)
        if clave_tit in existentes_canal:
            vid_ex = existentes_canal[clave_tit]["video_id"]
            if not dry_run:
                repo.registrar_subida(pid, video_id=vid_ex, privacidad=priv, verificado=True)
                if limpiar_al_subir:
                    ok_l, _ = limpiar_render_seguro(
                        repo.obtener(pid) or pred,
                        repo,
                        renderizados_dir=renderizados_dir,
                    )
                    if ok_l:
                        resumen.limpiados += 1
            resumen.duplicados_canal += 1
            resumen.detalles.append({"id": pid, "accion": "duplicado_canal", "video_id": vid_ex, "titulo": titulo})
            continue

        if not ruta_mp4.is_file():
            resumen.errores += 1
            if not dry_run:
                repo.marcar_estado(pid, "ERROR", error=f"MP4 renderizado no encontrado: {ruta_mp4}")
            resumen.detalles.append({"id": pid, "accion": "error", "detalle": f"Falta {ruta_mp4}"})
            continue

        publish_at_utc = ""
        priv_efectiva = priv
        if dt_prog_base is not None:
            dt_slot = dt_prog_base + timedelta(hours=float(cada_horas) * indice_programacion)
            publish_at_utc = dt_slot.strftime("%Y-%m-%dT%H:%M:%SZ")
            priv_efectiva = "private"
            indice_programacion += 1

        if dry_run:
            resumen.subidos += 1
            resumen.detalles.append(
                {
                    "id": pid,
                    "accion": "dry_run",
                    "archivo": ruta_mp4.name,
                    "titulo": titulo,
                    "privacidad": priv_efectiva,
                    "publish_at": publish_at_utc,
                }
            )
            continue

        try:
            vid = subir_un_video_resumible(
                servicio,
                ruta_mp4=ruta_mp4,
                titulo=titulo,
                descripcion=descripcion,
                etiquetas=etiquetas,
                categoria_id=cat_id,
                idioma=idioma,
                privacidad=priv_efectiva,
                publish_at_utc=publish_at_utc,
                media_factory=media_factory,
                sleep_fn=sleep_fn,
            )
        except Exception as exc:
            if es_error_cupo_youtube(exc):
                resumen.pausado_por_cupo = True
                resumen.motivo_pausa = (
                    "Cupo diario de YouTube alcanzado (uploadLimitExceeded/quotaExceeded). "
                    "Los vídeos pendientes quedan en estado RENDERED para continuar mañana."
                )
                break
            _, razones = _extraer_status_y_razones_http(exc)
            if "invalid_grant" in {r.lower() for r in razones}:
                raise ErrorAutenticacionYouTube(
                    "Token OAuth revocado o caducado (modo Testing dura 7 días). "
                    f"Borra '{token_path.name}' y vuelve a autenticar."
                ) from exc
            resumen.errores += 1
            repo.marcar_estado(pid, "ERROR", error=str(exc)[:500])
            resumen.detalles.append({"id": pid, "accion": "error", "detalle": str(exc)[:200]})
            continue

        # Guardar youtube_video_id inmediatamente en SQLite (idempotente)
        repo.registrar_subida(
            pid,
            video_id=vid,
            privacidad=priv_efectiva,
            publish_at=publish_at_utc,
            verificado=True,
        )
        existentes_canal[clave_tit] = {"video_id": vid, "titulo": titulo}
        resumen.subidos += 1

        # Añadir a playlist (no fatal si falla: el vídeo ya está guardado como VERIFIED)
        avisos_post: list[str] = []
        if pl_id:
            try:
                servicio.playlistItems().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "playlistId": pl_id,
                            "resourceId": {"kind": "youtube#video", "videoId": vid},
                        }
                    },
                ).execute()
            except Exception as exc_pl:
                avisos_post.append(f"playlist:{exc_pl}")

        # Subir miniatura opcional
        if mini_p is not None:
            try:
                media_mini = _crear_media_upload(mini_p, media_factory=media_factory)
                servicio.thumbnails().set(videoId=vid, media_body=media_mini).execute()
            except Exception as exc_mn:
                avisos_post.append(f"miniatura:{exc_mn}")

        if limpiar_al_subir:
            ok_l, msg_l = limpiar_render_seguro(
                repo.obtener(pid) or pred,
                repo,
                renderizados_dir=renderizados_dir,
            )
            if ok_l:
                resumen.limpiados += 1
            else:
                avisos_post.append(msg_l)

        resumen.detalles.append(
            {
                "id": pid,
                "accion": "subido",
                "video_id": vid,
                "url": f"https://youtu.be/{vid}",
                "titulo": titulo,
                "publish_at": publish_at_utc,
                "avisos": avisos_post,
            }
        )

    return resumen
