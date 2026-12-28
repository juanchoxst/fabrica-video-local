"""Mantenimiento local. Las operaciones de borrado son simulaciones por defecto."""

from pathlib import Path
import argparse, hashlib, json, os, re, shutil, stat, subprocess, sys, uuid

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT.parent / (ROOT.name + " - Exportaciones")
BANK = Path("recursos/voces_referencia")
CODE = Path("herramientas")


def normal(p):
    return not (
        p.is_symlink()
        or p.is_junction()
        or getattr(p.lstat(), "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def seguro(p):
    if not p.is_relative_to(ROOT) or ".." in p.parts:
        return False
    q = ROOT
    for part in p.relative_to(ROOT).parts:
        q = q / part
        if not q.exists() or not normal(q):
            return False
    return p.resolve() == p and p.is_file() and p.stat().st_nlink == 1


def recorrer(folder):
    if not folder.is_dir() or not normal(folder):
        return
    for base, dirs, files in os.walk(folder, followlinks=False):
        base = Path(base)
        dirs[:] = [
            d
            for d in dirs
            if normal(base / d)
            and d
            not in {
                ".git",
                ".venv",
                "node_modules",
                "modelos_hf",
                "vision_env",
                "portables",
                "checkpoints",
                "entregas",
                "exportaciones",
                "assets",
                "respaldos",
                "BlenderGIS",
                "acestep",
                "sox",
                "models",
                "modelos",
            }
        ]
        for name in files:
            yield base / name


def cache_mapa():
    for carpeta in (ROOT / "proyectos").glob("*/hf_video*/assets/clips_3d/frames-*"):
        nombre = carpeta.name[7:]
        if not nombre or not normal(carpeta) or carpeta.resolve() != carpeta:
            continue
        clip = carpeta.parent / (nombre + ".mp4")
        coords = carpeta.parent / (nombre + "-coords.json")
        if not seguro(clip) or not seguro(coords) or clip.stat().st_size == 0:
            continue
        for f in carpeta.glob("f*.png"):
            if (
                re.fullmatch(r"f[0-9]{4,8}\.png", f.name)
                and seguro(f)
                and f.stat().st_mtime <= clip.stat().st_mtime
            ):
                yield f


def cache(voz=False):
    if not voz:
        yield from cache_mapa()
    for base in [ROOT / "proyectos", ROOT / CODE]:
        for f in recorrer(base):
            rel = f.relative_to(base)
            if (
                base.name == "proyectos"
                and len(rel.parts) == 3
                and f.parent.name == "bloques_voz"
                and re.fullmatch(r"cache_(?:[a-f0-9]{16,64}\.wav|voz\.json)", f.name)
            ):
                if seguro(f):
                    yield f
            elif not voz:
                if f.parent.name == "__pycache__" and f.suffix == ".pyc" and seguro(f):
                    yield f
                if (
                    base.name == "proyectos"
                    and len(rel.parts) == 7
                    and rel.parts[2:5] == (".hyperframes", "artifacts", "snapshots")
                    and re.fullmatch(r"[a-f0-9-]{36}", rel.parts[5])
                    and re.fullmatch(
                        r"(?:frame-[\d.-]+-at-[\d.]+s\.png|contact-sheet(?:-\d+)?\.jpg|\.capture-owner\.json)",
                        f.name,
                    )
                    and seguro(f)
                ):
                    yield f


def voces():
    b = ROOT / BANK
    if not b.exists():
        return []
    if not normal(b) or b.resolve() != b:
        raise ValueError("Banco redirigido. Operación cancelada")
    js = b / "banco_voces.json"
    nombres = set()
    if js.is_file():
        if not seguro(js):
            raise ValueError("Banco no seguro")
        nombres = {
            v["archivo"]
            for v in json.loads(js.read_text(encoding="utf-8-sig")).values()
        }
    files = []
    for f in b.iterdir():
        if (
            f == js
            or f.name == "referencias_legacy.json"
            or f.suffix.lower()
            in (".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".opus")
        ):
            if not seguro(f):
                raise ValueError(f"Referencia enlazada o inaccesible: {f}")
            files.append(f)
    if not nombres.issubset({f.name for f in files}):
        raise ValueError(
            "Hay referencias fuera del banco o ausentes. Revisión manual necesaria."
        )
    return sorted(files, key=lambda f: f == js)


def _formato_mib(n_bytes):
    return round(n_bytes / 1048576, 2)


def _tamano_y_archivos(ruta):
    total = 0
    conteo = 0
    if ruta.is_file() and normal(ruta):
        try:
            return ruta.stat().st_size, 1
        except OSError:
            return 0, 0
    if not ruta.is_dir() or not normal(ruta):
        return 0, 0
    for base, dirs, files in os.walk(ruta, followlinks=False):
        bp = Path(base)
        dirs[:] = [d for d in dirs if normal(bp / d)]
        for name in files:
            fp = bp / name
            if normal(fp):
                try:
                    total += fp.stat().st_size
                    conteo += 1
                except OSError:
                    pass
    return total, conteo


def listar_proyectos():
    """Lista los proyectos dentro de proyectos/ con peso y estado de exportación externa."""
    base = ROOT / "proyectos"
    if not base.is_dir() or not normal(base) or base.resolve() != base:
        return []
    resultado = []
    for item in sorted(base.iterdir(), key=lambda p: p.name.lower()):
        if item.name.startswith("."):
            continue
        if not normal(item) or item.resolve().parent != base.resolve():
            continue
        if not item.is_dir():
            continue
        tam, archivos = _tamano_y_archivos(item)
        exportados = []
        try:
            exp_dir = OUT / item.name
            if exp_dir.is_dir() and normal(exp_dir):
                exportados = sorted(f.name for f in exp_dir.glob("*.mp4") if f.is_file())
        except OSError:
            exportados = []
        resultado.append(
            {
                "nombre": item.name,
                "ruta": item,
                "bytes": tam,
                "mib": _formato_mib(tam),
                "archivos": archivos,
                "exportados": exportados,
            }
        )
    return resultado


def _eliminar_arbol_proyecto(carpeta):
    """Elimina de forma segura una carpeta hija directa de proyectos/ sin seguir enlaces."""
    base = (ROOT / "proyectos").resolve()
    if (
        not carpeta.exists()
        or not normal(carpeta)
        or carpeta.resolve().parent != base
        or not carpeta.is_dir()
    ):
        raise ValueError(f"Ruta de proyecto no segura: {carpeta}")
    for root_dir, dirs, files in os.walk(carpeta, topdown=False, followlinks=False):
        rp = Path(root_dir)
        for name in files:
            fp = rp / name
            if not normal(fp):
                fp.unlink()
            else:
                try:
                    fp.chmod(stat.S_IWRITE)
                except OSError:
                    pass
                fp.unlink()
        for name in dirs:
            dp = rp / name
            if not normal(dp):
                dp.rmdir()
            else:
                try:
                    dp.chmod(stat.S_IWRITE)
                except OSError:
                    pass
                dp.rmdir()
    carpeta.rmdir()


def limpiar_proyectos(nombres=None, incluir_cache=False, aplicar=False, confirmar=None):
    """Simula o borra proyectos de trabajo dentro de proyectos/ sin tocar Exportaciones externas."""
    disponibles = listar_proyectos()
    por_nombre = {p["nombre"]: p for p in disponibles}
    if nombres:
        seleccion = []
        for n in nombres:
            if n not in por_nombre:
                raise ValueError(f"Proyecto no encontrado en proyectos/: {n}")
            seleccion.append(por_nombre[n])
    else:
        seleccion = disponibles

    rutas_sel = [p["ruta"].resolve() for p in seleccion]
    archivos_cache = []
    if incluir_cache:
        for f in cache(False):
            if any(f.resolve().is_relative_to(r) for r in rutas_sel):
                continue
            archivos_cache.append(f)

    total_bytes = sum(p["bytes"] for p in seleccion) + sum(
        f.stat().st_size for f in archivos_cache if f.exists()
    )

    titulo = (
        "LIMPIEZA COMPLETA DE TRABAJO (proyectos/ + caché temporal)"
        if incluir_cache
        else "BORRADO DE PROYECTOS DE TRABAJO (carpeta proyectos/)"
    )
    print(f"\n=== {titulo} ===")
    if seleccion:
        print("\n[QUÉ SE VA A ELIMINAR — Proyectos de trabajo]:")
        for p in seleccion:
            if p["exportados"]:
                estado = f"EXPORTADO OK ({len(p['exportados'])} MP4 en Exportaciones)"
            else:
                estado = "SIN MP4 DETECTADO en Exportaciones"
            print(
                f"  - proyectos/{p['nombre']}  ({p['mib']} MiB · {p['archivos']} archivos)  [{estado}]"
            )
    else:
        print("\n[Proyectos]: No hay carpetas de proyectos para borrar en proyectos/.")

    if incluir_cache:
        cache_mib = _formato_mib(sum(f.stat().st_size for f in archivos_cache if f.exists()))
        print(
            f"\n[QUÉ SE VA A ELIMINAR — Caché temporal extra]: "
            f"{len(archivos_cache)} archivos ({cache_mib} MiB)"
        )

    print(f"\nEspacio total a liberar: {_formato_mib(total_bytes)} MiB")
    print("\n[QUÉ SE CONSERVA 100 % INTACTO — NUNCA SE TOCA]:")
    print(f"  + Carpeta externa de videos finales: {OUT}")
    print("  + Banco global de voces clonadas (recursos/voces_referencia/)")
    print("  + Modelos IA, música, SFX, fuentes, assets 3D y código del estudio")

    if not seleccion and not archivos_cache:
        print("\nNada pendiente por limpiar.")
        return {"eliminados_proyectos": 0, "eliminados_cache": 0, "liberados_mib": 0.0}

    if not aplicar:
        print("\n(Modo simulación: no se borró ningún archivo. Usa --aplicar para ejecutar.)")
        return {"eliminados_proyectos": 0, "eliminados_cache": 0, "liberados_mib": _formato_mib(total_bytes)}

    token = "LIMPIAR TODO" if incluir_cache else "BORRAR PROYECTOS"
    respuesta = (
        confirmar
        if confirmar is not None
        else input(f"\nCierra Blender/previsualizador y escribe '{token}' para confirmar (o Enter para cancelar): ")
    )
    if respuesta != token:
        print("Cancelado. No se eliminó nada.")
        return {"eliminados_proyectos": 0, "eliminados_cache": 0, "liberados_mib": 0.0, "cancelado": True}

    borrados_p = 0
    for p in seleccion:
        _eliminar_arbol_proyecto(p["ruta"])
        borrados_p += 1

    borrados_c = 0
    for f in archivos_cache:
        if f.exists():
            if not seguro(f):
                raise ValueError(f"Ruta no segura: {f}")
            f.unlink()
            borrados_c += 1

    liberados = _formato_mib(total_bytes)
    print(
        f"\n[OK] Eliminados {borrados_p} proyecto(s) y {borrados_c} archivo(s) de caché "
        f"({liberados} MiB liberados). Exportaciones finales intactas."
    )
    return {
        "eliminados_proyectos": borrados_p,
        "eliminados_cache": borrados_c,
        "liberados_mib": liberados,
    }


def limpiar(voz, aplicar=False, confirmar=None):
    refs = voces() if voz else []
    if voz and not refs:
        print("No hay banco global de voz en recursos/voces_referencia/. Usa 'cache' para temporales.")
        return
    files = list(cache(voz)) + refs
    print(
        "\n=== BORRAR BANCO GLOBAL DE VOZ CLONADA QWEN ==="
        if voz
        else "\n=== VACIAR CACHÉ TEMPORAL DEL ESTUDIO ==="
    )
    for f in files:
        print("  -", f.relative_to(ROOT))
    total_mib = _formato_mib(sum(f.stat().st_size for f in files))
    print(f"\nTotal a eliminar: {len(files)} archivos · {total_mib} MiB")
    print("\n[QUÉ SE CONSERVA 100 % INTACTO — NUNCA SE TOCA]:")
    print(f"  + Carpeta externa de videos finales: {OUT}")
    if voz:
        print("  + Modelos IA, locuciones ya generadas, bloques numerados, proyectos y bancos independientes")
    else:
        print("  + Todos tus proyectos en proyectos/, guiones, locuciones, voces clonadas y modelos IA")
    if not aplicar or not files:
        if not aplicar and files:
            print("\n(Modo simulación: no se borró nada. Usa --aplicar para ejecutar.)")
        return
    token = "BORRAR BANCO" if voz else "VACIAR"
    respuesta = (
        confirmar
        if confirmar is not None
        else input(f"\nCierra los procesos del estudio y escribe '{token}' para continuar (o Enter para cancelar): ")
    )
    if respuesta != token:
        print("Cancelado. No se eliminó nada.")
        return
    if any(not seguro(f) for f in files):
        raise ValueError("Las rutas cambiaron")
    for f in files:
        if not seguro(f):
            raise ValueError("Ruta no segura")
        f.unlink()
    print(f"[OK] Eliminados {len(files)} archivos ({total_mib} MiB liberados).")


def digest(f):
    with f.open("rb") as h:
        return hashlib.file_digest(h, "sha256").hexdigest()


def carpeta(nombre):
    if (
        not re.fullmatch(r"[\w .-]+", nombre)
        or nombre.endswith((".", " "))
        or not nombre.strip()
    ):
        raise ValueError("Nombre de proyecto inválido")
    d = OUT / nombre
    for f in (OUT, d):
        f.mkdir(exist_ok=True)
        if not normal(f) or f.resolve() != f:
            raise ValueError("Destino redirigido")
    return d


def copiar(src, nombre):
    if not seguro(src) or src.suffix.lower() not in (
        ".mp4",
        ".md",
        ".srt",
        ".vtt",
        ".mov",
    ):
        raise ValueError(src)
    dst = carpeta(nombre) / src.name
    sha = digest(src)
    if dst.exists():
        if normal(dst) and digest(dst) == sha:
            return dst
        raise FileExistsError(f"Ya existe una entrega diferente: {dst}")
    tmp = dst.with_name(uuid.uuid4().hex + ".part")
    shutil.copy2(src, tmp)
    if digest(tmp) != sha:
        raise IOError("Fallo de comprobación")
    tmp.rename(dst)
    print("Verificado", dst)
    return dst


def render(nombre, hf, formato):
    from registro import etapa, proyecto

    project = ROOT / "proyectos" / nombre
    p = proyecto(project, ROOT)
    if not p or p != project:
        raise ValueError("Proyecto inválido")
    with etapa(p, "entrega", formato=formato) as datos:
        _render(nombre, hf, formato, datos)


def _render(nombre, hf, formato, datos):
    d = carpeta(nombre)
    project = ROOT / "proyectos" / nombre
    base = (project / hf).resolve()
    if base.parent != project or not base.is_dir():
        raise ValueError("Composición inválida")
    from estilo import validar_exportacion
    from verificar_recursos import verificar_proyecto, formatear_reporte
    from revision_plan import cargar_plan

    datos["fase"] = "verificar_estilo"
    datos.update(validar_exportacion(project, base))
    config_p = project / "produccion.json"
    archivos_cfg = (
        json.loads(config_p.read_text(encoding="utf-8-sig")).get("archivos", {})
        if config_p.exists()
        else {}
    )
    plan_p = (project / (archivos_cfg.get("plan_escenas") or "plan_escenas.json")).resolve()
    if plan_p.is_file():
        hechos_p = project / (archivos_cfg.get("hechos") or "hechos.json")
        hechos_data = (
            json.loads(hechos_p.read_text(encoding="utf-8-sig"))
            if hechos_p.is_file()
            else None
        )
        rev_rec = verificar_proyecto(
            cargar_plan(plan_p), hf_dir=base, hechos=hechos_data, root=ROOT
        )
        if not rev_rec["ok"]:
            print(formatear_reporte(rev_rec, nombre))
            raise ValueError("Recursos faltantes o contradicción con la realidad visual.")
    qa = [sys.executable, str(ROOT / CODE / "qa_local.py")]
    datos["fase"] = "control_composicion"
    subprocess.run(qa + ["--hf", str(base)], check=True)
    from qa_local import HYPERFRAMES_CMD

    dest = d / f"{nombre}_{formato}.mp4"
    if dest.exists() and (not normal(dest) or not dest.is_file()):
        raise ValueError("Destino inválido")
    import tempfile

    with tempfile.TemporaryDirectory(dir=d, prefix=".revision-") as revision:
        tmp = Path(revision) / "salida.mp4"
        datos["fase"] = "render"
        import time

        inicio = time.perf_counter()
        render_cmd = [
            str(HYPERFRAMES_CMD),
            "render",
            str(base),
            "--quality",
            "delivery",
        ]
        if formato == "short":
            render_cmd.extend(["--max-bitrate", "10M", "--buffer-size", "20M"])
        render_cmd.extend(["--output", str(tmp)])
        subprocess.run(render_cmd, check=True)
        datos["render_s"] = round(time.perf_counter() - inicio, 3)

        # Si un Short saliera excesivamente pesado (> 150 MiB), recomprime en segundos con FFmpeg sin re-renderizar HF
        if formato == "short" and tmp.is_file() and tmp.stat().st_size > 150 * 1024 * 1024:
            comp = Path(revision) / "salida_opt.mp4"
            from _entorno import find_ffmpeg

            ff = find_ffmpeg()
            opt = subprocess.run(
                [
                    ff, "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(tmp),
                    "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21",
                    "-maxrate", "9M", "-bufsize", "18M", "-pix_fmt", "yuv420p", "-r", "30",
                    "-c:a", "copy", "-movflags", "+faststart", str(comp),
                ],
                check=False,
            )
            if opt.returncode == 0 and comp.is_file() and comp.stat().st_size > 0:
                comp.replace(tmp)

        datos["fase"] = "control_mp4"
        try:
            subprocess.run(
                qa + ["--mp4", str(tmp), "--formato", formato],
                check=True,
                env={**os.environ, "ESTUDIO_QA_PROYECTO": str(project)},
            )
        except Exception:
            # Rescata siempre el MP4 ya renderizado dentro del proyecto para no perder el render
            if tmp.is_file() and tmp.stat().st_size > 0:
                rescate = project / f"{nombre}_{formato}_revision.mp4"
                try:
                    shutil.copy2(tmp, rescate)
                    print(f"[RESCATE] QA detectó un fallo, pero el MP4 renderizado se conservó en: {rescate}")
                except OSError:
                    pass
            raise
        datos.update(
            fase="publicacion_local", sha256=digest(tmp), bytes=tmp.stat().st_size
        )
        tmp.replace(dest)
        datos["fase"] = "finalizada"
    print("Exportación", dest)


def limpiar_pruebas(nombre, aplicar=False):
    """Detecta o elimina restos temporales y pruebas descartadas dentro de un proyecto (conserva fuentes blender/arte_2d)."""
    project = ROOT / "proyectos" / nombre
    if not project.is_dir():
        raise ValueError(f"Proyecto no encontrado: {nombre}")
    objetivos = []
    for sub in ("__pycache__",):
        p = project / sub
        if p.exists():
            objetivos.append(p)
    for f in project.glob("probe_*.py"):
        objetivos.append(f)
    for f in project.glob("*_preview.*"):
        objetivos.append(f)
    for f in project.rglob("*.blend1"):
        objetivos.append(f)
    snaps = project / "snapshots"
    if snaps.is_dir():
        for f in snaps.glob("probe_*"):
            objetivos.append(f)
        for f in snaps.glob("escena_*_preview.*"):
            objetivos.append(f)
        for d in snaps.glob("capas_*test*"):
            if d.is_dir():
                objetivos.append(d)
    if not objetivos:
        print(f"Proyecto '{nombre}' limpio: sin restos de prueba detectados.")
        return 0
    total_b = 0
    for o in objetivos:
        if o.is_dir():
            total_b += sum(x.stat().st_size for x in o.rglob("*") if x.is_file())
        elif o.is_file():
            total_b += o.stat().st_size
    print(f"Restos de prueba en '{nombre}': {len(objetivos)} elemento(s), {total_b / 1048576:.2f} MB")
    for o in objetivos[:12]:
        print(f"  - {o.relative_to(project)}")
    if not aplicar:
        print("Simulación (agrega --aplicar para borrar estos restos; conserva voz, guion y exportaciones).")
        return len(objetivos)
    for o in objetivos:
        if o.is_dir():
            shutil.rmtree(o, ignore_errors=True)
        elif o.is_file():
            o.unlink(missing_ok=True)
    print(f"Limpieza completada en '{nombre}': {len(objetivos)} elemento(s) eliminados.")
    return len(objetivos)


if __name__ == "__main__":
    a = argparse.ArgumentParser(
        description="Mantenimiento seguro del estudio (las limpiezas son simulación por defecto sin --aplicar)."
    )
    a.add_argument(
        "orden",
        choices=[
            "cache",
            "proyectos",
            "limpiar-pruebas",
            "todo",
            "olvidar-voz",
            "exportar",
            "render",
            "carpeta",
        ],
    )
    a.add_argument("--aplicar", action="store_true", help="Ejecuta el borrado tras confirmación textual.")
    a.add_argument("--archivo", type=Path)
    a.add_argument("--proyecto", help="Nombre de un proyecto específico dentro de proyectos/.")
    a.add_argument("--hf", default="hf_video")
    a.add_argument("--formato", choices=["short", "youtube"], default="short")
    args = a.parse_args()
    if args.orden in ("cache", "olvidar-voz"):
        limpiar(args.orden == "olvidar-voz", args.aplicar)
    elif args.orden == "proyectos":
        nombres = [args.proyecto] if args.proyecto else None
        limpiar_proyectos(nombres=nombres, incluir_cache=False, aplicar=args.aplicar)
    elif args.orden == "todo":
        nombres = [args.proyecto] if args.proyecto else None
        limpiar_proyectos(nombres=nombres, incluir_cache=True, aplicar=args.aplicar)
    elif args.orden == "carpeta":
        OUT.mkdir(exist_ok=True)
        os.startfile(OUT)
    elif not args.proyecto:
        a.error("--proyecto obligatorio")
    elif args.orden == "limpiar-pruebas":
        limpiar_pruebas(args.proyecto, args.aplicar)
    elif args.orden == "render":
        render(args.proyecto, args.hf, args.formato)
    elif args.archivo:
        copiar(args.archivo.absolute(), args.proyecto)
    else:
        a.error("--archivo obligatorio")
