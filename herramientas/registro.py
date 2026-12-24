"""Bitácora de operaciones locales. Solo métricas declaradas, sin captura de consola."""

import json, os, sys, time, uuid
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
NOMBRE = "produccion.jsonl"
actual = None


def proyecto(ruta, root=BASE):
    if not ruta:
        return
    base = root / "proyectos"
    try:
        p = base / Path(ruta).resolve().relative_to(base).parts[0]
        if p.is_dir() and p.resolve() == p:
            return p
    except (OSError, ValueError, IndexError):
        return


def guardar(p, event):
    if not p or os.getenv("ESTUDIO_LOG", "1") == "0":
        return
    try:
        f = p / NOMBRE
        if (
            f.is_symlink()
            or f.resolve() != f
            or (f.exists() and (not f.is_file() or f.stat().st_nlink != 1))
        ):
            return
        data = {
            "fecha_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            **event,
        }
        with f.open("ab") as out:
            out.write(
                (json.dumps(data, ensure_ascii=False, allow_nan=False) + "\n").encode()
            )
    except (OSError, TypeError, ValueError):
        print("Aviso: registro local no disponible.", file=sys.stderr)


def muestrear_gpu(fin, muestras):
    import shutil, subprocess

    exe = shutil.which("nvidia-smi")
    if not exe:
        return
    while not fin.is_set():
        try:
            salida = subprocess.check_output(
                [
                    exe,
                    "--query-gpu=memory.used,utilization.gpu,power.draw",
                    "--format=csv,noheader,nounits",
                    "-i",
                    "0",
                ],
                timeout=2,
                stderr=subprocess.DEVNULL,
                text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            partes = salida.strip().split(",")
            lectura = {}
            for clave, valor in zip(("vram_mib", "uso_pct", "potencia_w"), partes):
                try:
                    lectura[clave] = float(valor)
                except ValueError:
                    pass
            if lectura:
                muestras.append(lectura)
        except (OSError, subprocess.SubprocessError, AttributeError):
            return
        fin.wait(2)


@contextmanager
def etapa(p, nombre, *, ejecucion=None, **datos):
    global actual
    anterior = actual
    actual = datos
    inicio = time.perf_counter()
    meta = dict(paso=nombre, id=ejecucion or uuid.uuid4().hex[:12])
    guardar(p, {**meta, "estado": "inicio"})
    estado = "ok"
    monitor = None
    if (
        p
        and nombre in ("entrega", "voz_bloques", "voz", "transcripcion")
        and os.getenv("ESTUDIO_LOG", "1") != "0"
        and os.getenv("ESTUDIO_GPU", "1") != "0"
    ):
        import threading

        fin = threading.Event()
        muestras = []
        monitor = threading.Thread(
            target=muestrear_gpu, args=(fin, muestras), daemon=True
        )
        monitor.start()
    try:
        yield datos
    except BaseException as exc:
        if not (isinstance(exc, SystemExit) and exc.code in (0, None)):
            estado = "error"
            datos["error"] = type(exc).__name__
            codigo = getattr(exc, "returncode", getattr(exc, "code", None))
            if isinstance(codigo, int):
                datos["codigo"] = codigo
        raise
    finally:
        if monitor:
            fin.set()
            monitor.join(timeout=0.1)
            snap = list(muestras)
            if snap:
                datos["gpu_equipo"] = {"muestras": len(snap)}
                for clave in ("vram_mib", "uso_pct", "potencia_w"):
                    valores = [m[clave] for m in snap if clave in m]
                    if valores:
                        datos["gpu_equipo"]["max_" + clave] = max(valores)
        guardar(
            p,
            {
                **meta,
                "estado": estado,
                "segundos": round(time.perf_counter() - inicio, 3),
                **datos,
            },
        )
        actual = anterior


def anotar(**datos):
    if actual is not None:
        actual.update(datos)


def ejecutar(nombre, funcion):
    # Normaliza solo la copia usada para detectar el proyecto. argparse recibe el original.
    args = []
    for arg in sys.argv[1:]:
        if arg == "--":
            break
        if arg.startswith("--") and "=" in arg:
            args.extend(arg.split("=", 1))
        else:
            args.append(arg)
    if (
        "--dry-run" in args
        or "--help" in args
        or "--buscar" in args
        or os.getenv("ESTUDIO_LOG") == "0"
    ):
        return funcion()
    p = None
    for op in (
        "--salida",
        "--guardar",
        "--dir",
        "--hf",
        "--salida-dir",
        "--guion",
        "--plan",
        "--proyecto",
        "--mp4",
    ):
        if op in args and args.index(op) + 1 < len(args):
            p = proyecto(args[args.index(op) + 1])
            if p:
                break
    if nombre == "montaje" and "--guardar" not in args:
        return funcion()
    if not p and args and nombre in ("transcripcion", "analisis_visual"):
        p = proyecto(args[0])
    if nombre == "control_tecnico" and os.getenv("ESTUDIO_QA_PROYECTO"):
        p = proyecto(os.environ["ESTUDIO_QA_PROYECTO"])
    if not p:
        return funcion()
    with etapa(p, nombre):
        return funcion()


def resumen(p):
    for line in (p / NOMBRE).read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or event.get("estado") not in ("ok", "error"):
            continue
        print(
            event.get("fecha_utc", "")[:19],
            event.get("paso"),
            event.get("estado"),
            str(event.get("segundos")) + " s",
            event.get("error", ""),
        )
        for k in (
            "estilo",
            "cobertura_pct",
            "gpu_equipo",
            "fase",
            "formato",
            "planos",
            "motores",
            "reutilizados",
            "pendientes",
            "render_s",
            "duracion_s",
            "peso_mib",
            "lufs",
            "fps",
            "negros",
            "congelados",
            "errores_hf",
            "errores_mp4",
        ):
            if k in event:
                print("  ", k, event[k])
        for aviso in event.get("avisos", []):
            print("   Plano", aviso["plano"], aviso["aviso"])
    print("Detalles en", p / NOMBRE)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        opciones = sorted(
            f.parent
            for f in (BASE / "proyectos").glob("*/" + NOMBRE)
            if f.resolve() == f and f.is_file()
        )
        if not opciones:
            raise SystemExit("Todavía no hay operaciones registradas.")
        for i, p in enumerate(opciones, 1):
            print(i, p.name)
        n = input("Número de proyecto: ").strip()
        if not n.isdecimal() or not 1 <= int(n) <= len(opciones):
            raise SystemExit("Cancelado")
        p = opciones[int(n) - 1]
    else:
        p = proyecto(sys.argv[1])
    if not p or not (p / NOMBRE).is_file() or (p / NOMBRE).resolve() != p / NOMBRE:
        raise SystemExit("Sin registro disponible")
    resumen(p)
