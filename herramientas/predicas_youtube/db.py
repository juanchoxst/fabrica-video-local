"""Base de datos SQLite (fuente única de verdad), deduplicación rápida SHA-256 y plan CSV."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from .fechas import formatear_mmss, parsear_mmss

ESTADOS_VALIDOS: tuple[str, ...] = (
    "DISCOVERED",
    "ANALYZED",
    "APPROVED",
    "RENDERED",
    "UPLOADED",
    "VERIFIED",
    "ERROR",
    "SKIPPED",
)

COLUMNAS_PLAN_CSV: list[str] = [
    "id",
    "estado",
    "aprobar",
    "fecha_grabacion",
    "origen_fecha",
    "alerta_fecha",
    "archivo_origen",
    "duracion_origen",
    "inicio_mmss",
    "fin_mmss",
    "duracion_corte",
    "confianza_corte",
    "alerta_alabanza",
    "versiculo_clave",
    "titulo_final",
    "predicador",
    "notas",
    "youtube_video_id",
]

_CHUNK_HUELLA = 1024 * 1024  # 1 MiB


def _ahora_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def calcular_huella_rapida(ruta: str | Path, duracion_s: float | None = None) -> str:
    """Calcula huella SHA-256 rápida leyendo como máximo 3 MiB (inicio + medio + final)."""
    p = Path(ruta)
    tam = p.stat().st_size
    h = hashlib.sha256()
    h.update(f"size:{tam};".encode("ascii"))
    if duracion_s is not None and duracion_s > 0:
        h.update(f"dur:{int(round(float(duracion_s) * 10))};".encode("ascii"))

    with p.open("rb") as fh:
        if tam <= _CHUNK_HUELLA * 3:
            h.update(fh.read())
        else:
            h.update(fh.read(_CHUNK_HUELLA))
            medio = max(0, (tam // 2) - (_CHUNK_HUELLA // 2))
            fh.seek(medio)
            h.update(fh.read(_CHUNK_HUELLA))
            fh.seek(max(0, tam - _CHUNK_HUELLA))
            h.update(fh.read(_CHUNK_HUELLA))
    return h.hexdigest()


class RepositorioPredicas:
    """Administra el estado persistente del lote de prédicas en SQLite."""

    def __init__(self, ruta_db: str | Path) -> None:
        self.ruta_db = Path(ruta_db)
        self.ruta_db.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.ruta_db), timeout=30.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA foreign_keys=ON;")
        self._inicializar_esquema()

    def __enter__(self) -> "RepositorioPredicas":
        return self

    def __exit__(self, *args: Any) -> None:
        self.cerrar()

    def cerrar(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    def _inicializar_esquema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS predicas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                huella TEXT NOT NULL UNIQUE,
                ruta_origen TEXT NOT NULL,
                nombre_origen TEXT NOT NULL,
                tamano_bytes INTEGER NOT NULL DEFAULT 0,
                duracion_origen_s REAL NOT NULL DEFAULT 0.0,
                fecha_grabacion TEXT NOT NULL,
                fecha_hora_grabacion TEXT NOT NULL DEFAULT '',
                origen_fecha TEXT NOT NULL DEFAULT '',
                alerta_fecha TEXT NOT NULL DEFAULT '',
                estado TEXT NOT NULL DEFAULT 'DISCOVERED',
                inicio_s REAL NOT NULL DEFAULT 0.0,
                fin_s REAL NOT NULL DEFAULT 0.0,
                confianza_corte REAL NOT NULL DEFAULT 0.0,
                alerta_alabanza TEXT NOT NULL DEFAULT '',
                titulo_sugerido TEXT NOT NULL DEFAULT '',
                titulo_final TEXT NOT NULL DEFAULT '',
                predicador TEXT NOT NULL DEFAULT '',
                versiculo_clave TEXT NOT NULL DEFAULT '',
                versiculos_json TEXT NOT NULL DEFAULT '[]',
                descripcion TEXT NOT NULL DEFAULT '',
                extracto_whisper TEXT NOT NULL DEFAULT '',
                texto_inicio TEXT NOT NULL DEFAULT '',
                texto_fin TEXT NOT NULL DEFAULT '',
                ruta_render TEXT NOT NULL DEFAULT '',
                tamano_render_bytes INTEGER NOT NULL DEFAULT 0,
                duracion_render_s REAL NOT NULL DEFAULT 0.0,
                canal_audio_corregido TEXT NOT NULL DEFAULT '',
                youtube_video_id TEXT NOT NULL DEFAULT '',
                youtube_url TEXT NOT NULL DEFAULT '',
                youtube_privacidad TEXT NOT NULL DEFAULT '',
                youtube_publish_at TEXT NOT NULL DEFAULT '',
                subido_manual INTEGER NOT NULL DEFAULT 0,
                render_limpiado INTEGER NOT NULL DEFAULT 0,
                ultimo_error TEXT NOT NULL DEFAULT '',
                notas TEXT NOT NULL DEFAULT '',
                creado_en TEXT NOT NULL,
                actualizado_en TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_predicas_fecha
                ON predicas(fecha_grabacion, fecha_hora_grabacion, id);
            CREATE INDEX IF NOT EXISTS idx_predicas_estado
                ON predicas(estado);
            CREATE INDEX IF NOT EXISTS idx_predicas_yt
                ON predicas(youtube_video_id);

            CREATE TABLE IF NOT EXISTS eventos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                predica_id INTEGER NOT NULL,
                estado_anterior TEXT NOT NULL DEFAULT '',
                estado_nuevo TEXT NOT NULL,
                detalle TEXT NOT NULL DEFAULT '',
                creado_en TEXT NOT NULL,
                FOREIGN KEY (predica_id) REFERENCES predicas(id) ON DELETE CASCADE
            );
            """
        )
        self.conn.commit()
        self._migrar_columnas_faltantes()

    def _migrar_columnas_faltantes(self) -> None:
        """Migración idempotente para bases SQLite creadas con v1.2.0 sin pérdida de datos."""
        cols_actuales = {
            str(r["name"]) for r in self.conn.execute("PRAGMA table_info(predicas)").fetchall()
        }
        nuevas = (
            ("texto_inicio", "TEXT NOT NULL DEFAULT ''"),
            ("texto_fin", "TEXT NOT NULL DEFAULT ''"),
            ("canal_audio_corregido", "TEXT NOT NULL DEFAULT ''"),
            ("subido_manual", "INTEGER NOT NULL DEFAULT 0"),
        )
        cambio = False
        for col, ddl in nuevas:
            if col not in cols_actuales:
                self.conn.execute(f"ALTER TABLE predicas ADD COLUMN {col} {ddl}")
                cambio = True
        if cambio:
            self.conn.commit()

    def _registrar_evento(self, predica_id: int, anterior: str, nuevo: str, detalle: str = "") -> None:
        self.conn.execute(
            "INSERT INTO eventos (predica_id, estado_anterior, estado_nuevo, detalle, creado_en) VALUES (?, ?, ?, ?, ?)",
            (predica_id, anterior, nuevo, detalle[:500], _ahora_utc_iso()),
        )

    @staticmethod
    def _a_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
        return dict(row) if row is not None else None

    def obtener(self, predica_id: int) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM predicas WHERE id = ?", (int(predica_id),)).fetchone()
        return self._a_dict(row)

    def obtener_por_huella(self, huella: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM predicas WHERE huella = ?", (huella,)).fetchone()
        return self._a_dict(row)

    def obtener_por_youtube_id(self, video_id: str) -> dict[str, Any] | None:
        if not video_id:
            return None
        row = self.conn.execute("SELECT * FROM predicas WHERE youtube_video_id = ?", (video_id,)).fetchone()
        return self._a_dict(row)

    def registrar_descubierto(
        self,
        *,
        huella: str,
        ruta_origen: str | Path,
        tamano_bytes: int,
        duracion_origen_s: float,
        fecha_grabacion: str,
        fecha_hora_grabacion: str,
        origen_fecha: str,
        alerta_fecha: str = "",
        predicador_default: str = "",
    ) -> tuple[int, bool]:
        """Inserta un vídeo nuevo o deduplica si ya existe por huella. Devuelve `(id, es_nuevo)`."""
        existente = self.obtener_por_huella(huella)
        ahora = _ahora_utc_iso()
        ruta_str = str(Path(ruta_origen).resolve())
        nombre = Path(ruta_origen).name

        if existente is not None:
            if existente["ruta_origen"] != ruta_str:
                self.conn.execute(
                    "UPDATE predicas SET ruta_origen = ?, nombre_origen = ?, actualizado_en = ? WHERE id = ?",
                    (ruta_str, nombre, ahora, existente["id"]),
                )
                self.conn.commit()
            return int(existente["id"]), False

        cur = self.conn.execute(
            """
            INSERT INTO predicas (
                huella, ruta_origen, nombre_origen, tamano_bytes, duracion_origen_s,
                fecha_grabacion, fecha_hora_grabacion, origen_fecha, alerta_fecha,
                estado, inicio_s, fin_s, predicador, creado_en, actualizado_en
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'DISCOVERED', 0.0, ?, ?, ?, ?)
            """,
            (
                huella,
                ruta_str,
                nombre,
                int(tamano_bytes),
                float(duracion_origen_s),
                fecha_grabacion,
                fecha_hora_grabacion,
                origen_fecha,
                alerta_fecha,
                float(duracion_origen_s),
                predicador_default,
                ahora,
                ahora,
            ),
        )
        pid = int(cur.lastrowid)
        self._registrar_evento(pid, "", "DISCOVERED", f"Escaneado: {nombre}")
        self.conn.commit()
        return pid, True

    def actualizar_analisis(
        self,
        predica_id: int,
        *,
        inicio_s: float,
        fin_s: float,
        confianza_corte: float,
        alerta_alabanza: str,
        titulo_sugerido: str,
        titulo_final: str,
        versiculo_clave: str,
        versiculos: list[str],
        descripcion: str,
        extracto_whisper: str = "",
        texto_inicio: str = "",
        texto_fin: str = "",
        predicador: str | None = None,
    ) -> None:
        actual = self.obtener(predica_id)
        if actual is None:
            raise KeyError(f"Prédica #{predica_id} no encontrada.")
        estado_ant = actual["estado"]
        nuevo_estado = estado_ant if estado_ant in ("UPLOADED", "VERIFIED") else "ANALYZED"
        ahora = _ahora_utc_iso()
        pred_val = actual["predicador"] if predicador is None else predicador

        self.conn.execute(
            """
            UPDATE predicas SET
                estado = ?,
                inicio_s = ?,
                fin_s = ?,
                confianza_corte = ?,
                alerta_alabanza = ?,
                titulo_sugerido = ?,
                titulo_final = ?,
                predicador = ?,
                versiculo_clave = ?,
                versiculos_json = ?,
                descripcion = ?,
                extracto_whisper = ?,
                texto_inicio = ?,
                texto_fin = ?,
                ultimo_error = '',
                actualizado_en = ?
            WHERE id = ?
            """,
            (
                nuevo_estado,
                round(float(inicio_s), 3),
                round(float(fin_s), 3),
                round(float(confianza_corte), 3),
                alerta_alabanza,
                titulo_sugerido,
                titulo_final,
                pred_val,
                versiculo_clave,
                json.dumps(versiculos, ensure_ascii=False),
                descripcion,
                extracto_whisper[:4000],
                texto_inicio[:300],
                texto_fin[:300],
                ahora,
                int(predica_id),
            ),
        )
        self._registrar_evento(
            predica_id,
            estado_ant,
            nuevo_estado,
            f"Corte {formatear_mmss(inicio_s)}-{formatear_mmss(fin_s)} (conf={confianza_corte:.2f})",
        )
        self.conn.commit()

    def marcar_estado(
        self,
        predica_id: int,
        estado: str,
        *,
        error: str = "",
        detalle: str = "",
        **campos: Any,
    ) -> None:
        if estado not in ESTADOS_VALIDOS:
            raise ValueError(f"Estado inválido: {estado!r}. Válidos: {ESTADOS_VALIDOS}")
        actual = self.obtener(predica_id)
        if actual is None:
            raise KeyError(f"Prédica #{predica_id} no encontrada.")

        permitidos = {
            "fecha_grabacion",
            "inicio_s",
            "fin_s",
            "titulo_final",
            "predicador",
            "versiculo_clave",
            "descripcion",
            "texto_inicio",
            "texto_fin",
            "ruta_render",
            "tamano_render_bytes",
            "duracion_render_s",
            "canal_audio_corregido",
            "youtube_video_id",
            "youtube_url",
            "youtube_privacidad",
            "youtube_publish_at",
            "subido_manual",
            "render_limpiado",
            "notas",
        }
        sets = ["estado = ?", "ultimo_error = ?", "actualizado_en = ?"]
        vals: list[Any] = [estado, error[:1000], _ahora_utc_iso()]
        for k, v in campos.items():
            if k not in permitidos:
                raise ValueError(f"Campo no permitido en actualización: {k}")
            sets.append(f"{k} = ?")
            vals.append(v)
        vals.append(int(predica_id))

        self.conn.execute(f"UPDATE predicas SET {', '.join(sets)} WHERE id = ?", vals)
        self._registrar_evento(predica_id, actual["estado"], estado, detalle or error)
        self.conn.commit()

    def registrar_render(
        self,
        predica_id: int,
        ruta_render: str | Path,
        tamano_render_bytes: int,
        duracion_render_s: float,
        *,
        canal_audio_corregido: str = "",
    ) -> None:
        extra_aud = f" [{canal_audio_corregido}]" if canal_audio_corregido else ""
        self.marcar_estado(
            predica_id,
            "RENDERED",
            ruta_render=str(Path(ruta_render).resolve()),
            tamano_render_bytes=int(tamano_render_bytes),
            duracion_render_s=round(float(duracion_render_s), 3),
            canal_audio_corregido=canal_audio_corregido,
            render_limpiado=0,
            detalle=f"MP4 {tamano_render_bytes / (1024 * 1024):.1f} MiB ({formatear_mmss(duracion_render_s)}){extra_aud}",
        )

    def registrar_subida(
        self,
        predica_id: int,
        *,
        video_id: str,
        privacidad: str,
        publish_at: str = "",
        verificado: bool = False,
    ) -> None:
        estado = "VERIFIED" if verificado else "UPLOADED"
        url = f"https://youtu.be/{video_id}" if video_id else ""
        self.marcar_estado(
            predica_id,
            estado,
            youtube_video_id=video_id,
            youtube_url=url,
            youtube_privacidad=privacidad,
            youtube_publish_at=publish_at,
            detalle=f"YouTube {video_id} ({privacidad})",
        )

    def registrar_subida_manual(
        self,
        predica_id: int,
        *,
        youtube_url: str = "",
        youtube_video_id: str = "",
    ) -> None:
        """Registra una prédica subida manualmente en YouTube Studio para habilitar limpieza segura."""
        vid = youtube_video_id.strip()
        url = youtube_url.strip()
        if not vid and url:
            m = re.search(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{6,})", url)
            if m:
                vid = m.group(1)
        vid = vid or f"MANUAL_{int(predica_id):04d}"
        if not url and not vid.startswith("MANUAL_"):
            url = f"https://youtu.be/{vid}"
        self.marcar_estado(
            predica_id,
            "VERIFIED",
            youtube_video_id=vid,
            youtube_url=url,
            youtube_privacidad="manual",
            subido_manual=1,
            detalle=f"Marcado subido manualmente ({vid})",
        )

    def marcar_render_limpiado(self, predica_id: int) -> None:
        actual = self.obtener(predica_id)
        if actual is None:
            return
        self.conn.execute(
            "UPDATE predicas SET render_limpiado = 1, actualizado_en = ? WHERE id = ?",
            (_ahora_utc_iso(), int(predica_id)),
        )
        self._registrar_evento(predica_id, actual["estado"], actual["estado"], "MP4 renderizado limpiado tras subida")
        self.conn.commit()

    def listar(
        self,
        *,
        estados: list[str] | tuple[str, ...] | None = None,
        ids: list[int] | None = None,
        limite: int | None = None,
        priorizar_alertas: bool = False,
    ) -> list[dict[str, Any]]:
        clausulas: list[str] = []
        params: list[Any] = []
        if estados:
            ph = ",".join("?" for _ in estados)
            clausulas.append(f"estado IN ({ph})")
            params.extend(estados)
        if ids:
            ph = ",".join("?" for _ in ids)
            clausulas.append(f"id IN ({ph})")
            params.extend(int(i) for i in ids)

        where = f"WHERE {' AND '.join(clausulas)}" if clausulas else ""
        lim_sql = f"LIMIT {int(limite)}" if limite is not None and limite > 0 else ""
        orden_alerta = (
            "CASE WHEN estado = 'ERROR' OR alerta_fecha != '' OR alerta_alabanza != '' THEN 0 ELSE 1 END ASC, "
            if priorizar_alertas
            else ""
        )
        sql = (
            f"SELECT * FROM predicas {where} "
            f"ORDER BY {orden_alerta}fecha_grabacion ASC, fecha_hora_grabacion ASC, id ASC {lim_sql}"
        )
        rows = self.conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def resumen_estados(self) -> dict[str, Any]:
        conteo = {e: 0 for e in ESTADOS_VALIDOS}
        for row in self.conn.execute("SELECT estado, COUNT(*) AS n FROM predicas GROUP BY estado"):
            if row["estado"] in conteo:
                conteo[row["estado"]] = int(row["n"])
        total = sum(conteo.values())

        alertas_fecha = int(
            self.conn.execute(
                "SELECT COUNT(*) FROM predicas WHERE alerta_fecha != '' AND estado NOT IN ('UPLOADED','VERIFIED','SKIPPED')"
            ).fetchone()[0]
        )
        alertas_alabanza = int(
            self.conn.execute(
                "SELECT COUNT(*) FROM predicas WHERE alerta_alabanza != '' AND estado NOT IN ('UPLOADED','VERIFIED','SKIPPED')"
            ).fetchone()[0]
        )
        bytes_render = int(
            self.conn.execute(
                "SELECT COALESCE(SUM(tamano_render_bytes), 0) FROM predicas WHERE ruta_render != '' AND render_limpiado = 0"
            ).fetchone()[0]
        )
        return {
            "total": total,
            "por_estado": conteo,
            "alertas_fecha": alertas_fecha,
            "alertas_alabanza": alertas_alabanza,
            "render_en_disco_mib": round(bytes_render / (1024 * 1024), 1),
        }

    def exportar_plan_csv(self, ruta_csv: str | Path) -> Path:
        """Exporta `plan_predicas.csv` en UTF-8 con BOM (compatible con Excel y VS Code)."""
        destino = Path(ruta_csv)
        destino.parent.mkdir(parents=True, exist_ok=True)
        filas = self.listar()

        with destino.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLUMNAS_PLAN_CSV)
            writer.writeheader()
            for r in filas:
                est = r["estado"]
                if est in ("APPROVED", "RENDERED", "UPLOADED", "VERIFIED"):
                    aprobar = "SI"
                elif est == "SKIPPED":
                    aprobar = "OMITIR"
                else:
                    aprobar = "NO"
                dur_corte = max(0.0, float(r["fin_s"]) - float(r["inicio_s"]))
                writer.writerow(
                    {
                        "id": r["id"],
                        "estado": est,
                        "aprobar": aprobar,
                        "fecha_grabacion": r["fecha_grabacion"],
                        "origen_fecha": r["origen_fecha"],
                        "alerta_fecha": r["alerta_fecha"],
                        "archivo_origen": r["nombre_origen"],
                        "duracion_origen": formatear_mmss(r["duracion_origen_s"]),
                        "inicio_mmss": formatear_mmss(r["inicio_s"]),
                        "fin_mmss": formatear_mmss(r["fin_s"]),
                        "duracion_corte": formatear_mmss(dur_corte),
                        "confianza_corte": f"{float(r['confianza_corte']):.2f}",
                        "alerta_alabanza": r["alerta_alabanza"],
                        "versiculo_clave": r["versiculo_clave"],
                        "titulo_final": r["titulo_final"] or r["titulo_sugerido"],
                        "predicador": r["predicador"],
                        "notas": r["notas"],
                        "youtube_video_id": r["youtube_video_id"],
                    }
                )
        return destino

    def importar_plan_csv(
        self,
        ruta_csv: str | Path,
        *,
        aprobar_sin_alertas: bool = False,
        aprobar_todo: bool = False,
        reconstruir_descripcion: Any = None,
    ) -> dict[str, Any]:
        """Importa ediciones humanas de `plan_predicas.csv` a SQLite."""
        fuente = Path(ruta_csv)
        if not fuente.is_file():
            raise FileNotFoundError(f"No existe el plan CSV: {fuente}")

        texto = fuente.read_text(encoding="utf-8-sig")
        primera_linea = next((ln for ln in texto.splitlines() if ln.strip()), "")
        delimitador = ";" if primera_linea.count(";") > primera_linea.count(",") else ","

        reader = csv.DictReader(texto.splitlines(), delimiter=delimitador)
        actualizados = 0
        aprobados = 0
        omitidos = 0
        errores: list[str] = []

        for num_fila, raw in enumerate(reader, start=2):
            fila = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
            id_txt = fila.get("id", "")
            if not id_txt.isdigit():
                continue
            pid = int(id_txt)
            actual = self.obtener(pid)
            if actual is None:
                errores.append(f"Fila {num_fila}: id={pid} no existe en SQLite.")
                continue

            if actual["estado"] in ("UPLOADED", "VERIFIED"):
                continue

            fecha = fila.get("fecha_grabacion") or actual["fecha_grabacion"]
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
                errores.append(f"Fila {num_fila} (#{pid}): fecha inválida {fecha!r} (usa YYYY-MM-DD).")
                continue

            try:
                inicio_s = parsear_mmss(fila["inicio_mmss"]) if fila.get("inicio_mmss") else float(actual["inicio_s"])
                fin_s = parsear_mmss(fila["fin_mmss"]) if fila.get("fin_mmss") else float(actual["fin_s"])
            except ValueError as exc:
                errores.append(f"Fila {num_fila} (#{pid}): {exc}")
                continue

            dur_orig = float(actual["duracion_origen_s"] or 0.0)
            if dur_orig > 0:
                fin_s = min(fin_s, dur_orig)
            if fin_s <= inicio_s:
                errores.append(
                    f"Fila {num_fila} (#{pid}): fin_mmss ({formatear_mmss(fin_s)}) debe ser mayor que inicio_mmss ({formatear_mmss(inicio_s)})."
                )
                continue

            titulo_final = fila.get("titulo_final") or actual["titulo_final"] or actual["titulo_sugerido"]
            predicador = fila.get("predicador", actual["predicador"])
            versiculo = fila.get("versiculo_clave", actual["versiculo_clave"])
            notas = fila.get("notas", actual["notas"])

            marca = fila.get("aprobar", "").upper()
            tiene_alertas = bool(actual["alerta_fecha"] or actual["alerta_alabanza"])
            corte_cambio = (
                abs(inicio_s - float(actual["inicio_s"])) >= 0.5
                or abs(fin_s - float(actual["fin_s"])) >= 0.5
                or fecha != actual["fecha_grabacion"]
            )

            nuevo_estado = actual["estado"]
            if marca in ("OMITIR", "SKIP", "SKIPPED", "DESCARTAR"):
                nuevo_estado = "SKIPPED"
                omitidos += 1
            elif marca in ("SI", "SÍ", "S", "1", "TRUE", "YES", "OK", "APROBADO", "APPROVED"):
                if actual["estado"] == "RENDERED" and not corte_cambio:
                    nuevo_estado = "RENDERED"
                else:
                    nuevo_estado = "APPROVED"
                    aprobados += 1
            elif aprobar_todo or (aprobar_sin_alertas and not tiene_alertas):
                if actual["estado"] in ("DISCOVERED", "ANALYZED", "ERROR"):
                    nuevo_estado = "APPROVED"
                    aprobados += 1
            elif marca in ("NO", "0", "FALSE") and actual["estado"] == "APPROVED":
                nuevo_estado = "ANALYZED"

            descripcion = actual["descripcion"]
            if callable(reconstruir_descripcion):
                try:
                    versiculos_lista = json.loads(actual["versiculos_json"] or "[]")
                except Exception:
                    versiculos_lista = []
                if versiculo and versiculo not in versiculos_lista:
                    versiculos_lista = [versiculo, *versiculos_lista]
                descripcion = reconstruir_descripcion(
                    titulo_final=titulo_final,
                    fecha_iso=fecha,
                    predicador=predicador,
                    versiculo_clave=versiculo,
                    versiculos=versiculos_lista,
                )

            self.marcar_estado(
                pid,
                nuevo_estado,
                fecha_grabacion=fecha,
                inicio_s=round(inicio_s, 3),
                fin_s=round(fin_s, 3),
                titulo_final=titulo_final,
                predicador=predicador,
                versiculo_clave=versiculo,
                descripcion=descripcion,
                notas=notas,
                detalle="Importado desde plan_predicas.csv",
            )
            actualizados += 1

        return {
            "actualizados": actualizados,
            "aprobados": aprobados,
            "omitidos": omitidos,
            "errores": errores,
        }
