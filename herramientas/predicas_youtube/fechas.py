"""Extracción fiable de fechas reales de grabación OBS, alertas de discrepancia y utilidades de tiempo/slug."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
from typing import Any

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore

_HERR_DIR = Path(__file__).resolve().parents[1]
if str(_HERR_DIR) not in sys.path:
    sys.path.insert(0, str(_HERR_DIR))
from _entorno import find_ffprobe  # noqa: E402

MESES_ES: dict[str, int] = {
    "enero": 1,
    "ene": 1,
    "febrero": 2,
    "feb": 2,
    "marzo": 3,
    "mar": 3,
    "abril": 4,
    "abr": 4,
    "mayo": 5,
    "may": 5,
    "junio": 6,
    "jun": 6,
    "julio": 7,
    "jul": 7,
    "agosto": 8,
    "ago": 8,
    "septiembre": 9,
    "setiembre": 9,
    "sept": 9,
    "sep": 9,
    "octubre": 10,
    "oct": 10,
    "noviembre": 11,
    "nov": 11,
    "diciembre": 12,
    "dic": 12,
}

_MESES_PATRON = "|".join(sorted(MESES_ES.keys(), key=len, reverse=True))

_RE_YMD = re.compile(
    r"(?<!\d)(?P<y>(?:19|20)\d{2})[-_./](?P<m>0?[1-9]|1[0-2])[-_./](?P<d>0?[1-9]|[12]\d|3[01])"
    r"(?:[T _-]+(?P<H>[01]?\d|2[0-3])[-_:.h](?P<M>[0-5]\d)(?:[-_:.m](?P<S>[0-5]\d))?)?(?!\d)"
)
_RE_DMY = re.compile(
    r"(?<!\d)(?P<d>0?[1-9]|[12]\d|3[01])[-_./](?P<m>0?[1-9]|1[0-2])[-_./](?P<y>(?:19|20)\d{2})"
    r"(?:[T _-]+(?P<H>[01]?\d|2[0-3])[-_:.h](?P<M>[0-5]\d)(?:[-_:.m](?P<S>[0-5]\d))?)?(?!\d)"
)
_RE_ES_DMY = re.compile(
    rf"(?<!\d)(?P<d>0?[1-9]|[12]\d|3[01])\s*(?:de\s+|[-_.\s]+)(?P<mes>{_MESES_PATRON})\.?"
    rf"\s*(?:de\s+|del\s+|[-_.\s]+)(?P<y>(?:19|20)\d{{2}})(?!\d)",
    re.IGNORECASE,
)
_RE_ES_MDY = re.compile(
    rf"\b(?P<mes>{_MESES_PATRON})\.?\s+(?P<d>0?[1-9]|[12]\d|3[01])(?:\s*,\s*|\s+de\s+|\s+del\s+|\s+)"
    rf"(?P<y>(?:19|20)\d{{2}})(?!\d)",
    re.IGNORECASE,
)
_RE_COMPACT = re.compile(
    r"(?<!\d)(?P<y>(?:19|20)\d{2})(?P<m>0[1-9]|1[0-2])(?P<d>0[1-9]|[12]\d|3[01])"
    r"(?:[-_T ]?(?P<H>[01]\d|2[0-3])(?P<M>[0-5]\d)(?P<S>[0-5]\d)?)?(?!\d)"
)

_PALABRAS_GENERICAS_OBS = {
    "obs",
    "rec",
    "recording",
    "grabacion",
    "video",
    "remux",
    "replay",
    "clip",
    "stream",
    "live",
    "transmision",
    "directo",
    "emision",
    "culto",
    "servicio",
    "reunion",
    "predica",
    "predicacion",
    "domingo",
    "miercoles",
    "viernes",
    "sabado",
    "lunes",
    "martes",
    "jueves",
    "manana",
    "tarde",
    "noche",
    "1080p",
    "720p",
    "4k",
    "60fps",
    "30fps",
    "hd",
    "fullhd",
    "final",
    "raw",
    "crudo",
    "copia",
    "copy",
    "sin",
    "titulo",
}


@dataclass(frozen=True)
class InfoFecha:
    fecha_iso: str
    fecha_hora_iso: str
    origen_fecha: str
    alerta_fecha: str = ""
    fecha_ffprobe: str | None = None
    fecha_nombre: str | None = None
    fecha_mtime: str | None = None


def quitar_acentos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _resolver_tz(tz_name: str = "local"):
    nombre = (tz_name or "local").strip()
    if not nombre or nombre.lower() == "local":
        return datetime.now().astimezone().tzinfo
    if nombre.upper() in ("UTC", "Z", "GMT"):
        return timezone.utc
    m_off = re.fullmatch(r"(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?", nombre, re.IGNORECASE)
    if m_off:
        signo = 1 if m_off.group(1) == "+" else -1
        hh = int(m_off.group(2))
        mm = int(m_off.group(3) or "0")
        return timezone(timedelta(minutes=signo * (hh * 60 + mm)))
    if ZoneInfo is not None:
        try:
            return ZoneInfo(nombre)
        except Exception:
            pass
    return datetime.now().astimezone().tzinfo


def _fecha_valida(dt: datetime | None) -> bool:
    return dt is not None and 1995 <= dt.year <= 2100


def parsear_timestamp_ffprobe(valor: str, tz_name: str = "local") -> datetime | None:
    """Convierte un timestamp de ffprobe (`creation_time` / `date`) a datetime local."""
    raw = (valor or "").strip()
    if not raw:
        return None
    tz_dest = _resolver_tz(tz_name)

    candidato = raw
    if candidato.endswith(("Z", "z")):
        candidato = candidato[:-1] + "+00:00"
    # Truncar subsegundos largos (>6 dígitos) si ffprobe devuelve nanosegundos
    candidato = re.sub(r"(\.\d{6})\d+", r"\1", candidato)

    dt: datetime | None = None
    try:
        dt = datetime.fromisoformat(candidato)
    except ValueError:
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d",
            "%Y/%m/%d %H:%M:%S",
            "%Y/%m/%d",
            "%Y%m%d",
            "%d-%m-%Y %H:%M:%S",
            "%d-%m-%Y",
        ):
            try:
                dt = datetime.strptime(raw[:19], fmt)
                break
            except ValueError:
                continue

    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(tz_dest).replace(tzinfo=None)
    return dt if _fecha_valida(dt) else None


def _buscar_tag_ci(tags: dict[str, Any] | None, clave: str) -> str | None:
    if not isinstance(tags, dict):
        return None
    objetivo = clave.lower()
    for k, v in tags.items():
        if str(k).lower() == objetivo and v is not None and str(v).strip():
            return str(v).strip()
    return None


def extraer_fecha_de_probe_dict(
    info: dict[str, Any] | None,
    tz_name: str = "local",
) -> tuple[datetime | None, str]:
    """Extrae fecha real desde el JSON devuelto por `ffprobe`."""
    if not isinstance(info, dict):
        return None, ""
    fmt = info.get("format") or {}
    fmt_tags = fmt.get("tags") or {}
    for campo in ("creation_time", "date"):
        val = _buscar_tag_ci(fmt_tags, campo)
        dt = parsear_timestamp_ffprobe(val or "", tz_name=tz_name)
        if dt is not None:
            return dt, f"ffprobe:format_tags.{campo}"

    for stream in info.get("streams") or []:
        s_tags = (stream or {}).get("tags") or {}
        for campo in ("creation_time", "date"):
            val = _buscar_tag_ci(s_tags, campo)
            dt = parsear_timestamp_ffprobe(val or "", tz_name=tz_name)
            if dt is not None:
                return dt, f"ffprobe:stream_tags.{campo}"
    return None, ""


def consultar_tags_ffprobe(ruta: str | Path) -> dict[str, Any]:
    """Ejecuta `ffprobe` leyendo tags de formato y streams."""
    ffprobe = find_ffprobe()
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:format_tags=creation_time,date:stream=codec_type:stream_tags=creation_time,date",
            "-of",
            "json",
            str(ruta),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        check=True,
    )
    return json.loads(proc.stdout or "{}")


def extraer_fecha_ffprobe(
    ruta: str | Path,
    *,
    metadata_probe: dict[str, Any] | None = None,
    tz_name: str = "local",
) -> tuple[datetime | None, str]:
    """Extrae fecha real de metadatos `ffprobe` convertida a zona horaria local."""
    info = metadata_probe
    if info is None:
        try:
            info = consultar_tags_ffprobe(ruta)
        except Exception:
            return None, ""
    return extraer_fecha_de_probe_dict(info, tz_name=tz_name)


def extraer_fecha_nombre(nombre_o_ruta: str | Path) -> datetime | None:
    """Extrae la fecha de grabación desde el nombre de archivo OBS o fechas en español."""
    stem = Path(str(nombre_o_ruta)).stem
    normalizado = quitar_acentos(stem)

    for patron in (_RE_YMD, _RE_DMY):
        m = patron.search(normalizado)
        if m:
            try:
                dt = datetime(
                    int(m.group("y")),
                    int(m.group("m")),
                    int(m.group("d")),
                    int(m.group("H") or 0),
                    int(m.group("M") or 0),
                    int(m.group("S") or 0),
                )
                if _fecha_valida(dt):
                    return dt
            except ValueError:
                pass

    for patron_es in (_RE_ES_DMY, _RE_ES_MDY):
        m = patron_es.search(normalizado)
        if m:
            mes = MESES_ES.get(m.group("mes").lower())
            if mes:
                try:
                    dt = datetime(int(m.group("y")), mes, int(m.group("d")))
                    if _fecha_valida(dt):
                        return dt
                except ValueError:
                    pass

    m_c = _RE_COMPACT.search(normalizado)
    if m_c:
        try:
            dt = datetime(
                int(m_c.group("y")),
                int(m_c.group("m")),
                int(m_c.group("d")),
                int(m_c.group("H") or 0),
                int(m_c.group("M") or 0),
                int(m_c.group("S") or 0),
            )
            if _fecha_valida(dt):
                return dt
        except ValueError:
            pass
    return None


_RE_OBS_NATIVO = re.compile(
    r"^(?:obs[_ -]?)?(?:19|20)\d{2}-\d{2}-\d{2}[ _]\d{2}-\d{2}-\d{2}",
    re.IGNORECASE,
)


def es_nombre_nativo_obs(nombre_o_ruta: str | Path) -> bool:
    """Detecta el sello horario automático generado por OBS (`YYYY-MM-DD HH-MM-SS`)."""
    stem = Path(str(nombre_o_ruta)).stem.strip()
    return bool(_RE_OBS_NATIVO.match(stem))


def obtener_fecha_grabacion(
    ruta: str | Path,
    *,
    metadata_probe: dict[str, Any] | None = None,
    tz_name: str = "local",
    usar_ffprobe: bool = True,
    preferir_nombre_obs_en_remux: bool = True,
) -> InfoFecha:
    """Resuelve la fecha real de grabación con prioridad: ffprobe -> nombre OBS -> mtime.

    Protección contra remux tardío OBS: si el nombre cumple el sello nativo OBS
    (`YYYY-MM-DD HH-MM-SS`) y `ffprobe` tiene una fecha POSTERIOR en > 1 día (clásico remux
    MKV->MP4 hecho semanas después), prioriza la fecha real del nombre OBS y emite `alerta_fecha`.
    """
    p = Path(ruta)
    dt_probe: datetime | None = None
    origen_probe = ""
    if metadata_probe is not None or usar_ffprobe:
        dt_probe, origen_probe = extraer_fecha_ffprobe(
            p,
            metadata_probe=metadata_probe,
            tz_name=tz_name,
        )

    dt_nombre = extraer_fecha_nombre(p.name)

    dt_mtime: datetime | None = None
    try:
        if p.exists():
            tz_dest = _resolver_tz(tz_name)
            dt_mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).astimezone(tz_dest).replace(tzinfo=None)
    except OSError:
        dt_mtime = None

    alerta = ""
    es_remux_tardio = False
    if dt_probe is not None and dt_nombre is not None:
        delta_dias = (dt_probe.date() - dt_nombre.date()).days
        if abs(delta_dias) > 1:
            if preferir_nombre_obs_en_remux and delta_dias > 1 and es_nombre_nativo_obs(p.name):
                es_remux_tardio = True
                alerta = (
                    f"Remux tardío ({delta_dias} días): ffprobe={dt_probe.strftime('%Y-%m-%d')} "
                    f"vs nombre OBS={dt_nombre.strftime('%Y-%m-%d')} (se conservó fecha OBS real)"
                )
            else:
                alerta = (
                    f"Discrepancia de {abs(delta_dias)} días: ffprobe={dt_probe.strftime('%Y-%m-%d')} "
                    f"vs nombre={dt_nombre.strftime('%Y-%m-%d')} (posible remux tardío)"
                )

    if es_remux_tardio and dt_nombre is not None:
        elegido = dt_nombre
        origen = "nombre_obs_sobre_remux"
    elif dt_probe is not None:
        elegido = dt_probe
        origen = origen_probe or "ffprobe"
    elif dt_nombre is not None:
        elegido = dt_nombre
        origen = "nombre_archivo"
    elif dt_mtime is not None:
        elegido = dt_mtime
        origen = "mtime"
        alerta = alerta or "Sin fecha en ffprobe ni nombre OBS; se usó mtime del archivo"
    else:
        elegido = datetime.now().replace(microsecond=0)
        origen = "actual_fallback"
        alerta = alerta or "No se pudo determinar fecha del archivo; revisar manualmente"

    return InfoFecha(
        fecha_iso=elegido.strftime("%Y-%m-%d"),
        fecha_hora_iso=elegido.strftime("%Y-%m-%dT%H:%M:%S"),
        origen_fecha=origen,
        alerta_fecha=alerta,
        fecha_ffprobe=dt_probe.strftime("%Y-%m-%d") if dt_probe else None,
        fecha_nombre=dt_nombre.strftime("%Y-%m-%d") if dt_nombre else None,
        fecha_mtime=dt_mtime.strftime("%Y-%m-%d") if dt_mtime else None,
    )


def extraer_titulo_humano_de_nombre(nombre_o_ruta: str | Path) -> str:
    """Extrae un título humano desde el nombre de archivo si no es un nombre genérico de OBS."""
    stem = Path(str(nombre_o_ruta)).stem
    # Quitar patrones de fecha manteniendo acentos originales vía posiciones sobre versión normalizada
    limpio = stem
    for pat in (_RE_YMD, _RE_DMY, _RE_COMPACT):
        limpio = pat.sub(" ", limpio)

    # Quitar fechas en español sobre copia sin acentos para localizar spans exactos
    norm = quitar_acentos(limpio)
    spans: list[tuple[int, int]] = []
    for pat in (_RE_ES_DMY, _RE_ES_MDY):
        for m in pat.finditer(norm):
            spans.append(m.span())
    if spans:
        trozos: list[str] = []
        cursor = 0
        for a, b in sorted(spans):
            if a >= cursor:
                trozos.append(limpio[cursor:a])
                trozos.append(" ")
                cursor = b
        trozos.append(limpio[cursor:])
        limpio = "".join(trozos)

    # Quitar horas sueltas tipo 10-30-15 o 10h30
    limpio = re.sub(r"(?<!\d)(?:[01]?\d|2[0-3])[-_:h]([0-5]\d)(?:[-_:m]([0-5]\d))?(?!\d)", " ", limpio)
    limpio = re.sub(r"[_\[\](){}|]+", " ", limpio)
    limpio = re.sub(r"\s*[-–—]+\s*", " ", limpio)
    limpio = re.sub(r"\s+", " ", limpio).strip(" .,-")

    if not limpio:
        return ""

    tokens = [t for t in limpio.split() if t]
    # Recortar prefijos y sufijos técnicos/genéricos de OBS
    while tokens and quitar_acentos(tokens[0]).lower().strip(".,;:-") in _PALABRAS_GENERICAS_OBS:
        tokens.pop(0)
    while tokens and quitar_acentos(tokens[-1]).lower().strip(".,;:-") in _PALABRAS_GENERICAS_OBS:
        tokens.pop()

    if not tokens:
        return ""

    utiles = [
        t
        for t in tokens
        if re.search(r"[a-zA-Z]", quitar_acentos(t))
        and quitar_acentos(t).lower().strip(".,;:-") not in _PALABRAS_GENERICAS_OBS
    ]
    if not utiles:
        return ""

    candidato = " ".join(tokens).strip(" .,-")
    if len(re.sub(r"[^a-zA-Z]", "", quitar_acentos(candidato))) < 4:
        return ""
    if candidato.islower():
        candidato = candidato[0].upper() + candidato[1:]
    return candidato


def slugify_archivo(texto: str, max_len: int = 64) -> str:
    """Convierte un título a slug seguro para nombres de archivo Windows/Linux."""
    base = quitar_acentos(texto or "").lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    base = re.sub(r"-{2,}", "-", base)
    if len(base) > max_len:
        base = base[:max_len].rstrip("-")
    return base or "predicacion"


def nombre_archivo_mp4(fecha_iso: str, titulo: str, max_slug: int = 64) -> str:
    """Construye el nombre estándar `YYYY-MM-DD__titulo-slug.mp4`."""
    fecha = (fecha_iso or "0000-00-00").strip()[:10]
    # Evitar repetir la fecha dentro del slug si el título ya termina con `| YYYY-MM-DD`
    titulo_sin_fecha = re.sub(r"\s*[|\-–—]\s*\d{4}-\d{2}-\d{2}\s*$", "", titulo or "").strip()
    titulo_sin_fecha = re.sub(r"\s*[|\-–—]\s*\d{2}/\d{2}/\d{4}\s*$", "", titulo_sin_fecha).strip()
    slug = slugify_archivo(titulo_sin_fecha or titulo or "predicacion", max_len=max_slug)
    return f"{fecha}__{slug}.mp4"


def formatear_fecha_display(fecha_iso: str, formato: str = "YYYY-MM-DD") -> str:
    """Formatea `YYYY-MM-DD` al formato elegido para título/overlay."""
    limpia = (fecha_iso or "").strip()[:10]
    try:
        dt = datetime.strptime(limpia, "%Y-%m-%d")
    except ValueError:
        return limpia
    fmt = (formato or "YYYY-MM-DD").upper()
    if fmt == "DD/MM/YYYY":
        return dt.strftime("%d/%m/%Y")
    if fmt == "DD-MM-YYYY":
        return dt.strftime("%d-%m-%Y")
    return dt.strftime("%Y-%m-%d")


def formatear_mmss(segundos: float) -> str:
    """Formatea segundos como `MM:SS` (o `HH:MM:SS` si >= 1 hora)."""
    total = max(0, int(round(float(segundos or 0.0))))
    hh = total // 3600
    mm = (total % 3600) // 60
    ss = total % 60
    if hh > 0:
        return f"{hh:02d}:{mm:02d}:{ss:02d}"
    return f"{mm:02d}:{ss:02d}"


def parsear_mmss(valor: str | float | int) -> float:
    """Parsea `MM:SS`, `HH:MM:SS`, decimales (`12:34.5`) o segundos numéricos."""
    if isinstance(valor, (int, float)):
        return max(0.0, float(valor))
    txt = str(valor or "").strip()
    if not txt:
        return 0.0
    if ":" not in txt:
        return max(0.0, float(txt.replace(",", ".")))
    partes = [p.strip() for p in txt.split(":")]
    if len(partes) == 2:
        mm, ss = float(partes[0]), float(partes[1].replace(",", "."))
        return max(0.0, mm * 60.0 + ss)
    if len(partes) == 3:
        hh, mm, ss = float(partes[0]), float(partes[1]), float(partes[2].replace(",", "."))
        return max(0.0, hh * 3600.0 + mm * 60.0 + ss)
    raise ValueError(f"Formato de tiempo no válido: {valor!r}")
