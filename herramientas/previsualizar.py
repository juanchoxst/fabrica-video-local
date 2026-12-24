"""Una ventana local y un servidor supervisado por sesión de Windows."""

import argparse
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
from urllib.parse import quote
from urllib.request import build_opener, ProxyHandler

from qa_local import HYPERFRAMES_CMD

BASE = Path(__file__).resolve().parents[1] / "proyectos"
K = c.WinDLL("kernel32", use_last_error=True)
U = c.WinDLL("user32", use_last_error=True)


def api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.restype = result
    fn.argtypes = args
    return fn


def elegir(nombre=None, base=BASE):
    origen = Path.cwd().resolve()
    if nombre:
        origen = (base / nombre).resolve()
        if not origen.is_relative_to(base) or origen == base:
            raise ValueError("Proyecto fuera del estudio")
    if origen.is_relative_to(base) and origen != base:
        partes = origen.relative_to(base).parts
        proyecto = base / partes[0]
        if len(partes) >= 2 and (proyecto / partes[1] / "index.html").is_file():
            return proyecto / partes[1]
    else:
        candidatos = [
            f for f in base.glob("*/hf_video*/index.html") if f.resolve() == f
        ]
        if not candidatos:
            raise ValueError("Todavía no hay montajes disponibles.")
        proyecto = max(candidatos, key=lambda f: f.stat().st_mtime_ns).parent.parent
    config = proyecto / "produccion.json"
    carpeta = None
    if config.exists():
        carpeta = (
            json.loads(config.read_text(encoding="utf-8-sig"))
            .get("archivos", {})
            .get("hf_dir")
        )
    if not carpeta:
        opciones = list(proyecto.glob("hf_video*/index.html"))
        if not opciones:
            raise ValueError("Falta el montaje del proyecto.")
        carpeta = max(opciones, key=lambda f: f.stat().st_mtime_ns).parent.name
    destino = proyecto / carpeta
    archivo = destino / "index.html"
    if (
        destino.parent != proyecto
        or archivo.resolve() != archivo
        or not archivo.is_file()
    ):
        raise ValueError("Composición activa inválida")
    return destino


def navegador():
    for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        for rel in (
            "Google/Chrome/Application/chrome.exe",
            "Microsoft/Edge/Application/msedge.exe",
        ):
            path = Path(os.environ.get(key, "")) / rel
            if path.is_absolute() and path.is_file():
                return path
    raise FileNotFoundError("Instala Chrome o Edge para previsualizar.")


def grupo():
    # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE. El sistema cierra solo los hijos de esta sesión.
    crear = api(K, "CreateJobObjectW", w.HANDLE, c.c_void_p, w.LPCWSTR)
    asignar = api(
        K, "SetInformationJobObject", w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD
    )
    job = crear(None, None)
    if not job:
        raise c.WinError(c.get_last_error())
    flags = (w.DWORD * (36 if c.sizeof(c.c_void_p) == 8 else 28))()
    flags[4] = 0x2000
    if not asignar(job, 9, c.byref(flags), c.sizeof(flags)):
        raise c.WinError(c.get_last_error())
    return job


def lanzar(job, cmd, **kwargs):
    proc = subprocess.Popen(cmd, **kwargs)
    asociar = api(K, "AssignProcessToJobObject", w.BOOL, w.HANDLE, w.HANDLE)
    if not asociar(job, int(proc._handle)):
        error = c.get_last_error()
        proc.terminate()
        proc.wait()
        raise c.WinError(error)
    return proc


def ventanas(pid):
    lista = []
    tipo = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

    @tipo
    def visita(hwnd, param):
        owner = w.DWORD()
        U.GetWindowThreadProcessId(w.HWND(hwnd), c.byref(owner))
        if owner.value == pid and U.IsWindowVisible(w.HWND(hwnd)):
            lista.append(hwnd)
        return True

    U.EnumWindows(visita, 0)
    return lista


def sesion(destino):
    browser = navegador()
    cli = HYPERFRAMES_CMD.parents[1] / "hyperframes/bin/hyperframes.mjs"
    if not cli.exists() or not shutil.which("node"):
        raise ValueError("Instala la base de HyperFrames.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"
    perfil = Path(os.environ["LOCALAPPDATA"]) / "FabricaVideo" / "preview-profile"
    job = grupo()
    try:
        servidor = lanzar(
            job,
            [
                "node",
                str(cli),
                "preview",
                str(destino),
                "--foreground",
                "--no-open",
                "--force-new",
                f"--port={port}",
            ],
            cwd=destino,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        http = build_opener(ProxyHandler({}))
        limite = time.monotonic() + 35
        while servidor.poll() is None and time.monotonic() < limite:
            try:
                with http.open(url, timeout=1) as resp:
                    if resp.status == 200:
                        break
            except OSError:
                pass
            time.sleep(0.2)
        else:
            raise RuntimeError("HyperFrames no pudo iniciar el montaje.")
        print("Vista previa:", destino.parent.name, flush=True)
        app = lanzar(
            job,
            [
                str(browser),
                f"--user-data-dir={perfil}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-mode",
                "--disable-extensions",
                "--disable-sync",
                "--disable-session-crashed-bubble",
                "--app=" + url + "#project/" + quote(destino.name),
            ],
        )
        limite = time.monotonic() + 30
        abierta = False
        while servidor.poll() is None and app.poll() is None:
            if ventanas(app.pid):
                abierta = True
            elif abierta:
                try:
                    app.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
                return
            elif time.monotonic() > limite:
                raise RuntimeError("No apareció la ventana de vista previa.")
            time.sleep(0.4)
        if not abierta:
            raise RuntimeError("No se pudo abrir la ventana.")
    finally:
        api(K, "CloseHandle", w.BOOL, w.HANDLE)(job)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--proyecto", help="Nombre de la carpeta en proyectos")
    args = parser.parse_args()
    mutex = api(K, "CreateMutexW", w.HANDLE, c.c_void_p, w.BOOL, w.LPCWSTR)(
        None, False, r"Local\FabricaVideo_Preview_v1"
    )
    if not mutex:
        raise c.WinError(c.get_last_error())
    if c.get_last_error() == 183:
        print("Ya hay una vista previa abierta. Ciérrala antes de cambiar de proyecto.")
        return
    try:
        sesion(elegir(args.proyecto))
    finally:
        api(K, "CloseHandle", w.BOOL, w.HANDLE)(mutex)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError) as error:
        raise SystemExit(str(error))
    except KeyboardInterrupt:
        pass
