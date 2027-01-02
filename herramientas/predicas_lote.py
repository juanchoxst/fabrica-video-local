"""CLI unificado para procesar en lote grabaciones OBS de cultos y subir prédicas a YouTube.

Subcomandos:
  init-config    Crea `predicas_config.json` y estructura local del lote en `proyectos/<lote>/`
  escanear       Escanea grabaciones OBS, extrae fechas reales, deduplica en SQLite y exporta CSV
  analizar       Detecta y recorta alabanza (0 tokens IA) + Whisper parcial opcional + citas/título
  importar-plan  Importa correcciones/aprobaciones desde `plan_predicas.csv` a SQLite
  renderizar     Comprime 1 vídeo a la vez (NVENC/CPU, -14 LUFS, overlays/intro/cierre opcionales)
  subir          Sube por cupos diarios vía YouTube Data API v3 sin duplicados
  estado         Muestra resumen compacto (ideal para VS Code / Codex / Gemini sin quemar tokens)
  limpiar        Elimina SOLO MP4 renderizados ya confirmados en YouTube (jamás toca crudos OBS)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
from typing import Any

HERR_DIR = Path(__file__).resolve().parent
ROOT = HERR_DIR.parent
if str(HERR_DIR) not in sys.path:
    sys.path.insert(0, str(HERR_DIR))

from _entorno import probe_media  # noqa: E402
from predicas_youtube.biblia_titulos import (  # noqa: E402
    analizar_texto_predica,
    construir_descripcion_youtube,
)
from predicas_youtube.compresor import PERFILES_COMPRESION, renderizar_predica  # noqa: E402
from predicas_youtube.config import (  # noqa: E402
    cargar_config,
    crear_config_inicial,
    resolver_ruta,
    rutas_lote,
)
from predicas_youtube.db import RepositorioPredicas, calcular_huella_rapida  # noqa: E402
from predicas_youtube.detector_alabanza import analizar_archivo_audio  # noqa: E402
from predicas_youtube.fechas import (  # noqa: E402
    consultar_tags_ffprobe,
    extraer_titulo_humano_de_nombre,
    formatear_mmss,
    nombre_archivo_mp4,
    obtener_fecha_grabacion,
)
from predicas_youtube.subidor_youtube import (  # noqa: E402
    ErrorAutenticacionYouTube,
    ErrorDependenciasYouTube,
    limpiar_render_seguro,
    subir_lote_youtube,
)
from predicas_youtube.whisper_parcial import refinar_y_extraer_con_whisper  # noqa: E402


def _parsear_ids(valor: str | None) -> list[int] | None:
    if not valor:
        return None
    out: list[int] = []
    for tok in valor.replace(";", ",").split(","):
        tok = tok.strip()
        if not tok:
            continue
        if "-" in tok:
            a, b = tok.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(tok))
    return sorted(set(out))


def _cargar_cfg_y_rutas(args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Path]]:
    cfg_arg = getattr(args, "config", None)
    lote_arg = getattr(args, "lote", None)

    if not cfg_arg and lote_arg:
        cand = resolver_ruta(Path(lote_arg) / "predicas_config.json", ROOT)
        if cand.is_file():
            cfg_arg = str(cand)
    if not cfg_arg:
        cand_def = ROOT / "proyectos" / "lote_predicas" / "predicas_config.json"
        if cand_def.is_file():
            cfg_arg = str(cand_def)

    cfg = cargar_config(cfg_arg, base=ROOT)
    if lote_arg:
        cfg["lote_dir"] = str(lote_arg)
    return cfg, rutas_lote(cfg, base=ROOT)


def cmd_init_config(args: argparse.Namespace) -> int:
    lote_dir = args.lote or "proyectos/lote_predicas"
    destino = args.config or str(Path(lote_dir) / "predicas_config.json")
    cfg_path, cfg = crear_config_inicial(
        destino,
        lote_dir=lote_dir,
        carpeta_entrada=args.carpeta_entrada,
        canal_nombre=args.canal,
        predicador_default=args.predicador,
        perfil=args.perfil,
        forzar=args.forzar,
        base=ROOT,
    )
    rutas = rutas_lote(cfg, base=ROOT)
    print(f"[OK] Configuración creada: {cfg_path}")
    print(f"     Lote SQLite/CSV    : {rutas['lote']}")
    print(f"     Credenciales OAuth : {rutas['client_secret']} (fuera de Git)")
    return 0


def cmd_escanear(args: argparse.Namespace) -> int:
    cfg, rutas = _cargar_cfg_y_rutas(args)
    carpeta_raw = args.entrada or cfg.get("carpeta_entrada")
    if not carpeta_raw:
        print("[ERROR] Especifica --entrada <carpeta_OBS> o define 'carpeta_entrada' en predicas_config.json.", file=sys.stderr)
        return 1
    carpeta = resolver_ruta(carpeta_raw, ROOT)
    if not carpeta.is_dir():
        print(f"[ERROR] Carpeta de entrada no existe: {carpeta}", file=sys.stderr)
        return 1

    exts = {str(e).lower() for e in (cfg.get("extensiones_video") or [".mkv", ".mp4", ".mov", ".ts", ".flv"])}
    recursivo = bool(cfg.get("recursivo", True)) if args.recursivo is None else bool(args.recursivo)
    iterador = carpeta.rglob("*") if recursivo else carpeta.glob("*")
    archivos = sorted(p for p in iterador if p.is_file() and p.suffix.lower() in exts)

    nuevos = 0
    duplicados = 0
    errores = 0
    tz_name = str(cfg.get("zona_horaria") or "local")
    pred_def = str(cfg.get("predicador_default") or "")

    with RepositorioPredicas(rutas["db"]) as repo:
        for archivo in archivos:
            try:
                tam = archivo.stat().st_size
                meta_tags: dict[str, Any] | None = None
                dur_s = 0.0
                try:
                    meta_tags = consultar_tags_ffprobe(archivo)
                    dur_s = float((meta_tags.get("format") or {}).get("duration") or 0.0)
                except Exception:
                    meta_tags = None
                if dur_s <= 0:
                    try:
                        dur_s = float(probe_media(archivo).get("duration") or 0.0)
                    except Exception:
                        dur_s = 0.0

                info_f = obtener_fecha_grabacion(
                    archivo,
                    metadata_probe=meta_tags,
                    tz_name=tz_name,
                    usar_ffprobe=(meta_tags is not None),
                )
                huella = calcular_huella_rapida(archivo, duracion_s=dur_s)
                _pid, es_nuevo = repo.registrar_descubierto(
                    huella=huella,
                    ruta_origen=archivo,
                    tamano_bytes=tam,
                    duracion_origen_s=dur_s,
                    fecha_grabacion=info_f.fecha_iso,
                    fecha_hora_grabacion=info_f.fecha_hora_iso,
                    origen_fecha=info_f.origen_fecha,
                    alerta_fecha=info_f.alerta_fecha,
                    predicador_default=pred_def,
                )
                if es_nuevo:
                    nuevos += 1
                else:
                    duplicados += 1
            except Exception as exc:
                errores += 1
                print(f"[AVISO] No se pudo escanear {archivo.name}: {exc}", file=sys.stderr)

        csv_p = repo.exportar_plan_csv(rutas["csv"])
        res = repo.resumen_estados()

    print(
        f"[ESCANEO OK] Encontrados={len(archivos)} | Nuevos={nuevos} | Ya registrados={duplicados} | "
        f"Errores={errores} | Alertas fecha={res['alertas_fecha']}"
    )
    print(f"             Plan CSV: {csv_p}")
    return 0


def cmd_analizar(args: argparse.Namespace) -> int:
    cfg, rutas = _cargar_cfg_y_rutas(args)
    an_cfg = cfg.get("analisis") or {}
    rend_cfg = cfg.get("render") or {}
    estados_obj = ["DISCOVERED", "ANALYZED", "ERROR"] if args.reanalizar else ["DISCOVERED"]
    ids_filtro = _parsear_ids(args.ids)
    usar_whisper = bool(an_cfg.get("usar_whisper", True)) and (not args.sin_whisper)

    procesados = 0
    errores = 0

    with RepositorioPredicas(rutas["db"]) as repo:
        pendientes = repo.listar(estados=estados_obj, ids=ids_filtro, limite=args.limite)
        if not pendientes:
            print("[ANALIZAR] Sin grabaciones pendientes.")
            return 0

        for pred in pendientes:
            pid = int(pred["id"])
            origen = Path(pred["ruta_origen"])
            if not origen.is_file():
                repo.marcar_estado(pid, "ERROR", error=f"Archivo origen no encontrado: {origen}")
                errores += 1
                continue

            try:
                det = analizar_archivo_audio(
                    origen,
                    margen_inicio_anti_alabanza_s=float(an_cfg.get("margen_inicio_anti_alabanza_s", 4.0)),
                    margen_fin_anti_alabanza_s=float(an_cfg.get("margen_fin_anti_alabanza_s", 4.0)),
                    min_duracion_predica_s=float(an_cfg.get("min_duracion_predica_s", 300.0)),
                    bloque_musica_intermedia_alerta_s=float(an_cfg.get("bloque_musica_intermedia_alerta_s", 45.0)),
                )
                ini_s = det.inicio_predica_s
                fin_s = det.fin_predica_s
                extracto = ""

                if usar_whisper:
                    wh = refinar_y_extraer_con_whisper(
                        origen,
                        inicio_acustico_s=ini_s,
                        fin_acustico_s=fin_s,
                        duracion_total_s=det.duracion_s or float(pred["duracion_origen_s"] or 0.0),
                        tuvo_alabanza_inicial=det.tuvo_alabanza_inicial,
                        tuvo_alabanza_final=det.tuvo_alabanza_final,
                        ventana_borde_s=float(an_cfg.get("whisper_ventana_borde_s", 90.0)),
                        extracto_inicio_s=float(an_cfg.get("whisper_extracto_inicio_s", 480.0)),
                        modelo=str(an_cfg.get("whisper_modelo") or "large-v3-turbo"),
                        device=str(an_cfg.get("whisper_device") or "auto"),
                        compute_type=str(an_cfg.get("whisper_compute_type") or "int8_float16"),
                        idioma=str(cfg.get("idioma_youtube") or "es"),
                        sin_guardia_termica=bool(rend_cfg.get("sin_guardia_termica", False)),
                    )
                    if wh.usado:
                        ini_s = wh.inicio_refinado_s
                        fin_s = wh.fin_refinado_s
                        extracto = wh.extracto_texto

                tit_archivo = extraer_titulo_humano_de_nombre(origen.name)
                predicador = pred.get("predicador") or str(cfg.get("predicador_default") or "")
                meta = analizar_texto_predica(
                    extracto,
                    fecha_iso=pred["fecha_grabacion"],
                    titulo_archivo=tit_archivo,
                    predicador=predicador,
                    canal_nombre=str(cfg.get("canal_nombre") or ""),
                    formato_fecha=str(cfg.get("formato_fecha_titulo") or "YYYY-MM-DD"),
                    plantilla_titulo=str(cfg.get("plantilla_titulo") or "{titulo} | {fecha}"),
                    pie_descripcion=str(cfg.get("descripcion_pie") or ""),
                )
                repo.actualizar_analisis(
                    pid,
                    inicio_s=ini_s,
                    fin_s=fin_s,
                    confianza_corte=det.confianza,
                    alerta_alabanza=det.alerta_alabanza,
                    titulo_sugerido=meta["titulo_final"],
                    titulo_final=meta["titulo_final"],
                    versiculo_clave=meta["versiculo_clave"],
                    versiculos=meta["versiculos"],
                    descripcion=meta["descripcion"],
                    extracto_whisper=extracto,
                    predicador=predicador,
                )
                procesados += 1
                print(
                    f"  [#{pid:03d}] {pred['fecha_grabacion']} | {formatear_mmss(ini_s)}-{formatear_mmss(fin_s)} "
                    f"(conf={det.confianza:.2f}) | {meta['titulo_final']}"
                    + (f" | ALERTA: {det.alerta_alabanza}" if det.alerta_alabanza else "")
                )
            except Exception as exc:
                errores += 1
                repo.marcar_estado(pid, "ERROR", error=str(exc)[:500])
                print(f"  [#{pid:03d} ERROR] {origen.name}: {exc}", file=sys.stderr)

        csv_p = repo.exportar_plan_csv(rutas["csv"])

    print(f"[ANALIZAR OK] Analizados={procesados} | Errores={errores} | Revisa: {csv_p}")
    return 0 if errores == 0 else 1


def cmd_importar_plan(args: argparse.Namespace) -> int:
    cfg, rutas = _cargar_cfg_y_rutas(args)
    ruta_csv = resolver_ruta(args.csv, ROOT) if args.csv else rutas["csv"]

    def _reconstruir_desc(
        *,
        titulo_final: str,
        fecha_iso: str,
        predicador: str,
        versiculo_clave: str,
        versiculos: list[str],
    ) -> str:
        return construir_descripcion_youtube(
            titulo_final=titulo_final,
            fecha_iso=fecha_iso,
            predicador=predicador,
            versiculo_clave=versiculo_clave,
            versiculos=versiculos,
            canal_nombre=str(cfg.get("canal_nombre") or ""),
            pie_configurable=str(cfg.get("descripcion_pie") or ""),
            formato_fecha=str(cfg.get("formato_fecha_titulo") or "YYYY-MM-DD"),
        )

    with RepositorioPredicas(rutas["db"]) as repo:
        res = repo.importar_plan_csv(
            ruta_csv,
            aprobar_sin_alertas=bool(args.aprobar_sin_alertas),
            aprobar_todo=bool(args.aprobar_todo),
            reconstruir_descripcion=_reconstruir_desc,
        )
        repo.exportar_plan_csv(rutas["csv"])

    print(
        f"[PLAN IMPORTADO] Actualizados={res['actualizados']} | Aprobados={res['aprobados']} | "
        f"Omitidos={res['omitidos']} | Errores={len(res['errores'])}"
    )
    for err in res["errores"]:
        print(f"  - {err}", file=sys.stderr)
    return 0 if not res["errores"] else 1


def cmd_renderizar(args: argparse.Namespace) -> int:
    cfg, rutas = _cargar_cfg_y_rutas(args)
    rend_cfg = dict(cfg.get("render") or {})
    ids_filtro = _parsear_ids(args.ids)

    # Resolver rutas relativas de intro/cierre/logo/fuente respecto al repo
    for clave_ruta in ("intro_video", "cierre_video", "logo_png", "fuente_overlay"):
        val = str(rend_cfg.get(clave_ruta) or "").strip()
        if val:
            rend_cfg[clave_ruta] = str(resolver_ruta(val, ROOT))

    rutas["renderizados"].mkdir(parents=True, exist_ok=True)
    renderizados = 0
    errores = 0

    with RepositorioPredicas(rutas["db"]) as repo:
        pendientes = repo.listar(estados=["APPROVED"], ids=ids_filtro, limite=args.limite)
        if not pendientes:
            print("[RENDERIZAR] Sin prédicas en estado APPROVED.")
            return 0

        for pred in pendientes:
            pid = int(pred["id"])
            titulo = pred.get("titulo_final") or pred.get("titulo_sugerido") or "Predicación"
            nombre_mp4 = nombre_archivo_mp4(pred["fecha_grabacion"], titulo)
            destino = rutas["renderizados"] / nombre_mp4
            # Evitar colisión si hubo 2 cultos el mismo día con el mismo título
            if destino.exists() and str(destino.resolve()) != str(Path(pred.get("ruta_render") or "").resolve() if pred.get("ruta_render") else ""):
                destino = rutas["renderizados"] / f"{destino.stem}_{pid:03d}.mp4"

            if args.dry_run:
                print(
                    f"  [DRY-RUN #{pid:03d}] {pred['nombre_origen']} "
                    f"({formatear_mmss(pred['inicio_s'])}-{formatear_mmss(pred['fin_s'])}) -> {destino.name}"
                )
                renderizados += 1
                continue

            try:
                res = renderizar_predica(
                    ruta_origen=pred["ruta_origen"],
                    ruta_salida=destino,
                    inicio_s=float(pred["inicio_s"]),
                    fin_s=float(pred["fin_s"]),
                    render_cfg=rend_cfg,
                    titulo_overlay=titulo,
                    predicador_overlay=pred.get("predicador") or "",
                    fecha_iso=pred["fecha_grabacion"],
                    formato_fecha=str(cfg.get("formato_fecha_titulo") or "YYYY-MM-DD"),
                    perfil_override=args.perfil,
                    forzar_cpu=bool(args.cpu),
                )
                repo.registrar_render(pid, res.ruta_salida, res.tamano_bytes, res.duracion_s)
                renderizados += 1
                print(
                    f"  [OK #{pid:03d}] {res.ruta_salida.name} | {res.tamano_bytes / (1024 * 1024):.1f} MiB | "
                    f"{formatear_mmss(res.duracion_s)} | {res.codec_usado}"
                )
            except Exception as exc:
                errores += 1
                repo.marcar_estado(pid, "ERROR", error=str(exc)[:500])
                print(f"  [ERROR #{pid:03d}] {exc}", file=sys.stderr)

        repo.exportar_plan_csv(rutas["csv"])

    print(f"[RENDERIZAR FIN] Procesados={renderizados} | Errores={errores}")
    return 0 if errores == 0 else 1


def cmd_subir(args: argparse.Namespace) -> int:
    cfg, rutas = _cargar_cfg_y_rutas(args)
    ids_filtro = _parsear_ids(args.ids)
    limite = int(args.limite if args.limite is not None else cfg.get("limite_diario_subidas", 15))
    limpiar_auto = bool(args.limpiar_al_subir or (cfg.get("render") or {}).get("limpiar_al_subir", False))

    try:
        with RepositorioPredicas(rutas["db"]) as repo:
            res = subir_lote_youtube(
                repo,
                cfg,
                renderizados_dir=rutas["renderizados"],
                client_secret_path=rutas["client_secret"],
                token_path=rutas["token_oauth"],
                limite=limite,
                privacidad=args.privacidad,
                programar_desde=args.programar_desde or "",
                cada_horas=float(args.cada_horas),
                playlist_id=args.playlist_id or "",
                miniatura_path=args.miniatura,
                limpiar_al_subir=limpiar_auto,
                dry_run=bool(args.dry_run),
                verificar_duplicados_canal=not bool(args.sin_dedup_canal),
                ids=ids_filtro,
            )
            if not args.dry_run:
                repo.exportar_plan_csv(rutas["csv"])
    except (ErrorAutenticacionYouTube, ErrorDependenciasYouTube) as exc:
        print(f"[BLOQUEADO] {exc}", file=sys.stderr)
        return 2

    tag = "SUBIR DRY-RUN" if args.dry_run else "SUBIR OK"
    print(
        f"[{tag}] Subidos={res.subidos} | Duplicados canal={res.duplicados_canal} | "
        f"Limpiados={res.limpiados} | Errores={res.errores}"
    )
    for det in res.detalles:
        if det["accion"] == "dry_run":
            extra = f" | publishAt={det['publish_at']}" if det.get("publish_at") else ""
            print(f"  [#{det['id']:03d}] {det['archivo']} -> {det['titulo']} ({det['privacidad']}{extra})")
        elif det["accion"] == "subido":
            print(f"  [#{det['id']:03d}] {det['url']} | {det['titulo']}")
        elif det["accion"] == "duplicado_canal":
            print(f"  [#{det['id']:03d}] OMITIDO (ya en canal: {det['video_id']}) | {det['titulo']}")
        elif det["accion"] == "error":
            print(f"  [#{det['id']:03d}] ERROR: {det['detalle']}", file=sys.stderr)

    if res.pausado_por_cupo:
        print(f"[PAUSA CUPO] {res.motivo_pausa}")
    return 0 if res.errores == 0 else 1


def cmd_estado(args: argparse.Namespace) -> int:
    _cfg, rutas = _cargar_cfg_y_rutas(args)
    if not rutas["db"].is_file():
        print(f"[ESTADO] Sin base SQLite todavía en {rutas['db']}. Ejecuta `init-config` y `escanear`.")
        return 0

    with RepositorioPredicas(rutas["db"]) as repo:
        res = repo.resumen_estados()
        proximos = repo.listar(estados=["DISCOVERED", "ANALYZED", "APPROVED", "RENDERED", "ERROR"], limite=8)
        if args.json:
            print(json.dumps({"resumen": res, "proximos": proximos}, ensure_ascii=False, indent=2))
            return 0

        est = res["por_estado"]
        print(
            f"=== LOTE PRÉDICAS ({rutas['lote'].name}) | Total={res['total']} | "
            f"Render en disco={res['render_en_disco_mib']:.1f} MiB ==="
        )
        print(
            f"  DISCOVERED={est['DISCOVERED']} | ANALYZED={est['ANALYZED']} | APPROVED={est['APPROVED']} | "
            f"RENDERED={est['RENDERED']} | UPLOADED={est['UPLOADED']} | VERIFIED={est['VERIFIED']} | "
            f"ERROR={est['ERROR']} | SKIPPED={est['SKIPPED']}"
        )
        print(
            f"  Alertas pendientes -> fecha={res['alertas_fecha']} | alabanza={res['alertas_alabanza']} | "
            f"CSV: {rutas['csv']}"
        )
        if args.detalle or proximos:
            print("  Próximos en cola (orden cronológico):")
            for r in proximos:
                al = " [!]" if (r["alerta_fecha"] or r["alerta_alabanza"]) else ""
                print(
                    f"    #{r['id']:03d} [{r['estado']:<10}] {r['fecha_grabacion']} "
                    f"{formatear_mmss(r['inicio_s'])}-{formatear_mmss(r['fin_s'])} "
                    f"{(r['titulo_final'] or r['nombre_origen'])[:55]}{al}"
                )
    return 0


def cmd_limpiar(args: argparse.Namespace) -> int:
    _cfg, rutas = _cargar_cfg_y_rutas(args)
    if not rutas["db"].is_file():
        print("[LIMPIAR] No existe base SQLite del lote.")
        return 0

    dry_run = not bool(args.aplicar)
    eliminados = 0
    bytes_lib = 0

    with RepositorioPredicas(rutas["db"]) as repo:
        candidatos = repo.listar(estados=["UPLOADED", "VERIFIED"])
        for pred in candidatos:
            if pred.get("render_limpiado"):
                continue
            ruta_r = Path(pred.get("ruta_render") or "")
            tam = ruta_r.stat().st_size if ruta_r.is_file() else 0
            ok, msg = limpiar_render_seguro(
                pred,
                repo,
                renderizados_dir=rutas["renderizados"],
                dry_run=dry_run,
            )
            if ok:
                eliminados += 1
                bytes_lib += tam
                print(f"  [#{pred['id']:03d}] {msg}")

    if args.cache and rutas["cache"].is_dir():
        archivos_cache = [p for p in rutas["cache"].rglob("*") if p.is_file()]
        if archivos_cache:
            bytes_c = sum(p.stat().st_size for p in archivos_cache)
            bytes_lib += bytes_c
            if dry_run:
                print(f"  [DRY-RUN] Limpiaría caché de análisis: {len(archivos_cache)} archivo(s).")
            else:
                shutil.rmtree(rutas["cache"], ignore_errors=True)
                rutas["cache"].mkdir(parents=True, exist_ok=True)
                print(f"  [OK] Caché de análisis limpiada: {len(archivos_cache)} archivo(s).")

    modo = "SIMULACIÓN (añade --aplicar para ejecutar)" if dry_run else "COMPLETADO"
    print(f"[LIMPIAR · {modo}] MP4 subidos={eliminados} | Liberado={bytes_lib / (1024 * 1024):.1f} MiB | Originales OBS 100 % intactos.")
    return 0


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="predicas_lote.py",
        description="Pipeline local de prédicas OBS -> recorte anti-alabanza -> compresión -> YouTube API v3.",
    )
    parser.add_argument("--config", help="Ruta a predicas_config.json (por defecto proyectos/<lote>/predicas_config.json).")
    parser.add_argument("--lote", help="Carpeta del lote (ej. proyectos/lote_predicas).")
    sub = parser.add_subparsers(dest="comando", required=True)

    p_init = sub.add_parser("init-config", help="Crea predicas_config.json y estructura del lote.")
    p_init.add_argument("--carpeta-entrada", help="Carpeta con grabaciones OBS crudas.")
    p_init.add_argument("--canal", help="Nombre del canal (para descripción).")
    p_init.add_argument("--predicador", help="Predicador por defecto.")
    p_init.add_argument("--perfil", choices=sorted(PERFILES_COMPRESION.keys()), help="Perfil de compresión por defecto.")
    p_init.add_argument("--forzar", action="store_true", help="Sobrescribe predicas_config.json si ya existe.")
    p_init.set_defaults(func=cmd_init_config)

    p_esc = sub.add_parser("escanear", help="Escanea grabaciones OBS, extrae fechas reales y deduplica en SQLite.")
    p_esc.add_argument("--entrada", help="Carpeta de vídeos OBS (sobrescribe carpeta_entrada de config).")
    p_esc.add_argument("--recursivo", action=argparse.BooleanOptionalAction, default=None, help="Buscar en subcarpetas.")
    p_esc.set_defaults(func=cmd_escanear)

    p_an = sub.add_parser("analizar", help="Detecta alabanza, refina bordes con Whisper parcial y extrae título/citas.")
    p_an.add_argument("--limite", type=int, help="Máximo de vídeos a analizar en esta ejecución.")
    p_an.add_argument("--ids", help="IDs concretos a analizar (ej. 1,2,5-8).")
    p_an.add_argument("--sin-whisper", action="store_true", help="Usar solo detector acústico (0 GPU / más rápido).")
    p_an.add_argument("--reanalizar", action="store_true", help="Re-analizar también registros ya ANALYZED o ERROR.")
    p_an.set_defaults(func=cmd_analizar)

    p_imp = sub.add_parser("importar-plan", help="Importa revisiones y aprobaciones desde plan_predicas.csv.")
    p_imp.add_argument("--csv", help="Ruta alternativa al CSV.")
    p_imp.add_argument("--aprobar-sin-alertas", action="store_true", help="Aprueba automáticamente filas sin alertas.")
    p_imp.add_argument("--aprobar-todo", action="store_true", help="Aprueba todas las filas pendientes válidas.")
    p_imp.set_defaults(func=cmd_importar_plan)

    p_ren = sub.add_parser("renderizar", help="Recorta y comprime 1 vídeo a la vez (NVENC/CPU, -14 LUFS).")
    p_ren.add_argument("--limite", type=int, help="Máximo de vídeos a renderizar.")
    p_ren.add_argument("--ids", help="IDs concretos (ej. 1,4-6).")
    p_ren.add_argument("--perfil", choices=sorted(PERFILES_COMPRESION.keys()), help="Sobrescribe el perfil de compresión.")
    p_ren.add_argument("--cpu", action="store_true", help="Forzar codificación CPU (libx265/libx264).")
    p_ren.add_argument("--dry-run", action="store_true", help="Simular sin codificar.")
    p_ren.set_defaults(func=cmd_renderizar)

    p_sub = sub.add_parser("subir", help="Sube vídeos RENDERED por cupos diarios vía YouTube Data API v3.")
    p_sub.add_argument("--limite", type=int, help="Cupo diario máximo (por defecto 15).")
    p_sub.add_argument("--privacidad", choices=["unlisted", "private", "public"], help="Privacidad de publicación.")
    p_sub.add_argument("--programar-desde", help="Fecha/hora inicio para publishAt (ej. '2026-05-01 19:00').")
    p_sub.add_argument("--cada-horas", type=float, default=24.0, help="Espaciado en horas entre publicaciones programadas.")
    p_sub.add_argument("--playlist-id", help="ID de lista de reproducción donde añadir cada vídeo.")
    p_sub.add_argument("--miniatura", help="Ruta a imagen miniatura opcional (.jpg/.png).")
    p_sub.add_argument("--limpiar-al-subir", action="store_true", help="Borra el MP4 renderizado tras confirmar subida.")
    p_sub.add_argument("--sin-dedup-canal", action="store_true", help="No consultar playlist uploads del canal.")
    p_sub.add_argument("--ids", help="IDs concretos a subir.")
    p_sub.add_argument("--dry-run", action="store_true", help="Simular cola de subida sin llamar a YouTube.")
    p_sub.set_defaults(func=cmd_subir)

    p_est = sub.add_parser("estado", help="Muestra resumen compacto del lote.")
    p_est.add_argument("--detalle", action="store_true", help="Incluir lista de próximos vídeos en cola.")
    p_est.add_argument("--json", action="store_true", help="Salida JSON estructurada.")
    p_est.set_defaults(func=cmd_estado)

    p_lim = sub.add_parser("limpiar", help="Elimina SOLO MP4 renderizados ya subidos (jamás toca originales OBS).")
    p_lim.add_argument("--aplicar", action="store_true", help="Ejecuta el borrado (sin este flag solo simula).")
    p_lim.add_argument("--cache", action="store_true", help="También vacía cache_analisis/.")
    p_lim.set_defaults(func=cmd_limpiar)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = construir_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


def _reexec_en_venv_predicas_si_conviene() -> None:
    import os
    import subprocess
    from _entorno import buscar_python_predicas

    if os.environ.get("PREDICAS_NO_REEXEC") == "1":
        return
    ppy = buscar_python_predicas(ROOT)
    if ppy is None or Path(sys.executable).resolve() == ppy.resolve():
        return
    # Si faltan dependencias opcionales (YouTube API o NumPy), delegar al venv ligero `predicas`
    try:
        import googleapiclient  # noqa: F401
        import numpy  # noqa: F401
    except ImportError:
        env = dict(os.environ, PREDICAS_NO_REEXEC="1")
        raise SystemExit(
            subprocess.call([str(ppy), "-B", str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
        )


if __name__ == "__main__":
    _reexec_en_venv_predicas_si_conviene()
    sys.exit(main())
