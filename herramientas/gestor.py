"""Gestor Central del Estudio — Dashboard local y CLI de proyectos, estilos y QA.

Opera en dos modos:
  1. Ventana local supervisada (`Estudio.cmd` opción 1, `Estudio.cmd gestor` o `python herramientas/gestor.py`):
     abre una ventana Chrome/Edge en modo app conectada a un servidor 127.0.0.1
     con puerto efímero y token CSRF de sesión; se cierra automáticamente al cerrar la ventana.
  2. CLI sin navegador (`--resumen`, `--json`, `--nuevo ...`):
     inspecciona proyectos, peso recuperable, Stop Gates y estilos en 0 tokens.
"""

from __future__ import annotations

import argparse
import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from typing import Any
from urllib.parse import unquote, urlparse

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
PROYECTOS_DIR = ROOT / "proyectos"
EXPORTACIONES_DIR = ROOT.parent / (ROOT.name + " - Exportaciones")
FUENTES_DIR = ROOT / "recursos" / "fuentes"
CATALOGO_DIR = ROOT / "recursos" / "catalogo_estilos"

if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))
if str(BASE / "visual_engine") not in sys.path:
    sys.path.insert(0, str(BASE / "visual_engine"))

from administrar import (
    cache as enumerar_cache_global,
    limpiar as limpiar_global_admin,
    limpiar_proyectos as limpiar_proyectos_admin,
    normal,
    seguro,
)
from estilo import RUTAS
from marcas import MARCAS
from pipeline_incremental import calcular_estado_actual, comparar_estados
from look_packs import FUENTES_ESTUDIO, LOOK_PACKS, obtener_look_pack


def _leer_json_seguro(p: Path) -> Any:
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def _tamano_carpeta(p: Path) -> int:
    total = 0
    if not p.is_dir():
        return 0
    for base, dirs, files in os.walk(p, followlinks=False):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__")]
        for f in files:
            try:
                total += (Path(base) / f).stat().st_size
            except OSError:
                pass
    return total


def listar_temporales_proyecto(proyecto_dir: Path) -> list[Path]:
    """Enumera temporales regenerables seguros dentro de un proyecto (frames de mapa y snapshots)."""
    archivos: list[Path] = []
    if not proyecto_dir.is_dir() or not proyecto_dir.resolve().is_relative_to(PROYECTOS_DIR.resolve()):
        return archivos
    # 1. Frames PNG de mapas ya compilados a MP4
    for carpeta in proyecto_dir.glob("hf_video*/assets/clips_3d/frames-*"):
        nombre = carpeta.name[7:]
        if not nombre or not normal(carpeta):
            continue
        clip = carpeta.parent / (nombre + ".mp4")
        if clip.is_file() and clip.stat().st_size > 0:
            for png in carpeta.glob("f*.png"):
                if re.fullmatch(r"f[0-9]{4,8}\.png", png.name) and seguro(png):
                    archivos.append(png)
    # 2. Snapshots internos de HyperFrames
    for snap in proyecto_dir.glob("hf_video*/.hyperframes/artifacts/snapshots/*/*"):
        if snap.is_file() and seguro(snap):
            archivos.append(snap)
    return archivos


def analizar_proyecto(proyecto_dir: Path) -> dict[str, Any]:
    """Construye una ficha completa de estado, Stop Gates, peso y exportaciones."""
    nombre = proyecto_dir.name
    peso_bytes = _tamano_carpeta(proyecto_dir)
    temps = listar_temporales_proyecto(proyecto_dir)
    temps_bytes = sum(f.stat().st_size for f in temps if f.exists())
    mtime = datetime.fromtimestamp(proyecto_dir.stat().st_mtime).strftime("%Y-%m-%d %H:%M")

    info: dict[str, Any] = {
        "nombre": nombre,
        "ruta": str(proyecto_dir),
        "actualizado": mtime,
        "peso_mib": round(peso_bytes / 1048576, 2),
        "recuperable_mib": round(temps_bytes / 1048576, 2),
        "recuperable_archivos": len(temps),
        "estilo": None,
        "estilo_nombre": "Sin definir",
        "look_pack": "codice_sacro",
        "marca": "ninguna",
        "formato": "—",
        "duracion_s": None,
        "escenas": 0,
        "hf_dir": None,
        "estado_incremental": "SIN_PLAN",
        "realidad_visual": False,
        "fases": {
            "hechos": False,
            "guion": False,
            "audio": False,
            "plan": False,
            "montaje": False,
            "exportado": False,
        },
        "exportaciones": [],
        "error": None,
    }

    try:
        actual = calcular_estado_actual(proyecto_dir)
        archivos = actual["archivos"]
        info["hf_dir"] = archivos.get("hf_dir")
        info["fases"]["hechos"] = bool(archivos.get("hechos"))
        info["fases"]["guion"] = bool(archivos.get("guion"))
        info["fases"]["plan"] = bool(archivos.get("plan_escenas"))

        if archivos.get("hechos"):
            hechos = _leer_json_seguro(proyecto_dir / archivos["hechos"])
            if isinstance(hechos, dict) and hechos.get("realidad_visual"):
                info["realidad_visual"] = True

        hf_path = proyecto_dir / archivos["hf_dir"] if archivos.get("hf_dir") else None
        if hf_path and (hf_path / "index.html").is_file():
            info["fases"]["montaje"] = True

        audio_master = proyecto_dir / "audio_master.wav"
        hf_audio = (hf_path / "assets" / "audio_master.wav") if hf_path else None
        info["fases"]["audio"] = audio_master.is_file() or bool(hf_audio and hf_audio.is_file())

        if archivos.get("plan_escenas"):
            plan = _leer_json_seguro(proyecto_dir / archivos["plan_escenas"])
            if isinstance(plan, dict):
                est = plan.get("estilo")
                info["estilo"] = est
                info["estilo_nombre"] = RUTAS.get(est, str(est) if est else "Sin definir")
                info["look_pack"] = plan.get("look_pack") or "codice_sacro"
                marca = plan.get("marca", "ninguna")
                info["marca"] = marca.get("nombre", "personalizada") if isinstance(marca, dict) else str(marca)
                w_px, h_px = int(plan.get("width", 1080)), int(plan.get("height", 1920))
                info["formato"] = "9:16" if h_px > w_px else "16:9"
                info["duracion_s"] = plan.get("duracion_total")
                info["escenas"] = len(plan.get("escenas") or [])

        manifest_p = proyecto_dir / "proyecto_manifest.json"
        if manifest_p.is_file():
            prev = _leer_json_seguro(manifest_p)
            comp = comparar_estados(prev, actual)
            info["estado_incremental"] = comp.get("montaje_final", "REVISAR")
        elif info["fases"]["plan"]:
            info["estado_incremental"] = "SIN_MANIFIESTO"
    except Exception as exc:
        info["error"] = str(exc)

    exp_dir = EXPORTACIONES_DIR / nombre
    try:
        if exp_dir.is_dir():
            for mp4 in sorted(exp_dir.glob("*.mp4")):
                info["exportaciones"].append(
                    {
                        "archivo": mp4.name,
                        "mib": round(mp4.stat().st_size / 1048576, 2),
                        "fecha": datetime.fromtimestamp(mp4.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                    }
                )
    except OSError:
        pass
    info["fases"]["exportado"] = len(info["exportaciones"]) > 0
    return info


def estado_estudio() -> dict[str, Any]:
    """Devuelve el estado global completo del estudio para CLI o Dashboard."""
    PROYECTOS_DIR.mkdir(exist_ok=True)
    proyectos = [
        analizar_proyecto(d)
        for d in sorted(PROYECTOS_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)
        if d.is_dir() and not d.name.startswith(".")
    ]
    catalogo_maestro = _leer_json_seguro(CATALOGO_DIR / "catalogo_maestro.json") or {}
    catalogo_ve = _leer_json_seguro(BASE / "visual_engine" / "catalogo.json") or {}
    fuentes_disp = [
        {**f, "disponible": (FUENTES_DIR / f["archivo"]).is_file()}
        for f in FUENTES_ESTUDIO
    ]
    from qa_local import HYPERFRAMES_CMD

    prog = Path(os.environ.get("PROGRAMFILES", "")) / "Blender Foundation"
    try:
        tiene_blender = bool(shutil.which("blender") or (prog.is_dir() and list(prog.glob("Blender */blender.exe"))))
    except OSError:
        tiene_blender = bool(shutil.which("blender"))

    sculta_exe = BASE / "portables" / "sculta" / "sculta.exe"
    gsap_plugs = BASE / "hyperframes" / "kit_estudio" / "vendor" / "gsap_plugins"
    try:
        from _entorno import find_ffmpeg

        tiene_ffmpeg = bool(find_ffmpeg())
    except Exception:
        tiene_ffmpeg = bool(shutil.which("ffmpeg"))

    herramientas_ok = {
        "ffmpeg": tiene_ffmpeg,
        "blender": tiene_blender,
        "hyperframes": HYPERFRAMES_CMD.exists(),
        "gsap_plugins": gsap_plugs.is_dir() and len(list(gsap_plugs.glob("*.min.js"))) >= 5,
        "sculta": sculta_exe.is_file() or bool(shutil.which("sculta")),
        "reencuadre_inteligente": (BASE / "reencuadre_inteligente.py").is_file(),
        "lote_clips": (BASE / "lote_clips.py").is_file(),
        "gpu_guard": (BASE / "_gpu_guard.py").is_file(),
        "buscar_video_real": (BASE / "buscar_video_real.py").is_file(),
        "exportar_davinci": (BASE / "exportar_davinci.py").is_file(),
        "audio_humano_pro": (BASE / "audio_humano_pro.py").is_file(),
        "qa_referencia": (BASE / "qa_referencia.py").is_file(),
        "ingerir_youtube": (BASE / "ingerir_youtube.py").is_file(),
        "node": bool(shutil.which("node")),
    }
    return {
        "estudio": ROOT.name,
        "actualizado": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "proyectos": proyectos,
        "totales": {
            "proyectos": len(proyectos),
            "peso_mib": round(sum(p["peso_mib"] for p in proyectos), 2),
            "recuperable_mib": round(sum(p["recuperable_mib"] for p in proyectos), 2),
            "exportados": sum(1 for p in proyectos if p["fases"]["exportado"]),
        },
        "marcas": sorted(MARCAS.keys()),
        "estilos_maestros": catalogo_maestro.get("estilos_maestros", []),
        "look_packs": [{"id": k, **v} for k, v in LOOK_PACKS.items()],
        "componentes_ve": len(catalogo_ve.get("componentes", [])),
        "fuentes": fuentes_disp,
        "herramientas": herramientas_ok,
    }


def _validar_slug_proyecto(nombre: str) -> str:
    slug = nombre.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{1,79}", slug):
        raise ValueError("Usa solo letras, números, guion y guion bajo (2–80 caracteres).")
    return slug


def crear_proyecto_estudio(
    nombre: str,
    *,
    formato: str = "9x16",
    marca: str = "ninguna",
    estilo: int = 1,
    look_pack: str = "prensa_archivo",
    tema: str = "",
) -> dict[str, Any]:
    """Crea la carpeta completa de un proyecto nuevo con base HF, hechos.json y guion.json."""
    slug = _validar_slug_proyecto(nombre)
    if formato not in ("9x16", "16x9"):
        raise ValueError("Formato inválido (usa 9x16 o 16x9).")
    if marca not in MARCAS:
        raise ValueError(f"Marca desconocida: {marca}")
    if estilo not in (1, 2, 3, 4):
        raise ValueError("El formato debe estar entre 1 y 4.")
    pack = obtener_look_pack(look_pack)

    dest = (PROYECTOS_DIR / slug).resolve()
    if dest.parent != PROYECTOS_DIR.resolve():
        raise ValueError("Ruta de proyecto inválida.")
    if dest.exists():
        raise FileExistsError(f"Ya existe el proyecto '{slug}'.")

    dest.mkdir(parents=True, exist_ok=False)
    hf_dir = dest / "hf_video"
    cmd = [
        sys.executable,
        str(BASE / "hyperframes" / "kit_estudio" / "nuevo_proyecto_hf.py"),
        "--dir",
        str(hf_dir),
        "--formato",
        formato,
        "--marca",
        marca,
        "--look-pack",
        pack["id"],
    ]
    if estilo == 4:
        cmd.append("--threejs")
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or res.stdout.strip() or "Error creando base HyperFrames.")

    hechos_base = {
        "tema": tema or slug.replace("_", " "),
        "estado": "pendiente_verificacion_stop_gate_1",
        "fuentes_primarias": [],
        "afirmaciones_verificadas": [],
        "realidad_visual": [
            {
                "lugar": "Definir lugar y época reales antes de producir",
                "que_hay": [],
                "que_no_hay": [],
            }
        ],
    }
    (dest / "hechos.json").write_text(json.dumps(hechos_base, ensure_ascii=False, indent=2), encoding="utf-8")
    (dest / "guion.json").write_text(
        json.dumps(
            [
                {
                    "id": "B01",
                    "perfil": "narrador",
                    "pausa": 0.35,
                    "texto": "Gancho inicial verificado (pendiente de aprobación en STOP GATE #1).",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (dest / "produccion.json").write_text(
        json.dumps(
            {
                "estilo": estilo,
                "look_pack": pack["id"],
                "formato": "9:16" if formato == "9x16" else "16:9",
                "marca": marca,
                "archivos": {
                    "hechos": "hechos.json",
                    "guion": "guion.json",
                    "hf_dir": "hf_video",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return {"ok": True, "proyecto": slug, "ruta": str(dest), "salida": res.stdout.strip()}


def detalle_proyecto(nombre: str) -> dict[str, Any]:
    """Devuelve ficha detallada tipo Storyboard: hechos, realidad_visual, guion, planos y capturas."""
    p = (PROYECTOS_DIR / nombre).resolve()
    if p.parent != PROYECTOS_DIR.resolve() or not p.is_dir():
        raise ValueError("Proyecto inválido.")
    resumen = analizar_proyecto(p)
    actual = calcular_estado_actual(p)
    archivos = actual["archivos"]
    hechos = _leer_json_seguro(p / archivos["hechos"]) if archivos.get("hechos") else None
    guion = _leer_json_seguro(p / archivos["guion"]) if archivos.get("guion") else []
    plan = _leer_json_seguro(p / archivos["plan_escenas"]) if archivos.get("plan_escenas") else None

    capturas: list[dict[str, str]] = []
    carpetas_img = (
        "snapshots",
        "snapshots_hero",
        "snapshots_stopgate2",
        "hero_keyframes",
        "hero_previews",
        "comparativas",
        "revision_ciega/hojas_neutras",
    )
    for sub in carpetas_img:
        d = p / sub
        if not d.is_dir():
            continue
        for img in sorted(d.iterdir()):
            if img.is_file() and img.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                rel = img.relative_to(p).as_posix()
                capturas.append({"nombre": img.name, "carpeta": sub, "url": f"/proyecto-img/{nombre}/{rel}"})
                if len(capturas) >= 24:
                    break
    return {
        "resumen": resumen,
        "hechos": hechos,
        "guion": guion if isinstance(guion, list) else [],
        "escenas": (plan or {}).get("escenas", []),
        "capturas": capturas,
    }


def limpiar_temporales_proyecto(nombre: str) -> dict[str, Any]:
    slug = nombre.strip()
    p = (PROYECTOS_DIR / slug).resolve()
    if p.parent != PROYECTOS_DIR.resolve() or not p.is_dir():
        raise ValueError("Proyecto inválido.")
    temps = listar_temporales_proyecto(p)
    liberados = 0
    eliminados = 0
    for f in temps:
        if seguro(f):
            liberados += f.stat().st_size
            f.unlink()
            eliminados += 1
    return {
        "ok": True,
        "eliminados": eliminados,
        "liberados_mib": round(liberados / 1048576, 2),
    }


def _ejecutar_accion_proyecto(accion: str, nombre: str, confirmacion: str = "") -> dict[str, Any]:
    p = (PROYECTOS_DIR / nombre).resolve()
    if p.parent != PROYECTOS_DIR.resolve() or not p.is_dir():
        raise ValueError("Proyecto inválido.")

    if accion == "abrir_carpeta":
        os.startfile(p)
        return {"ok": True, "salida": f"Carpeta abierta: {p.name}"}
    if accion == "abrir_exportaciones":
        exp = EXPORTACIONES_DIR / nombre
        (exp if exp.is_dir() else EXPORTACIONES_DIR).mkdir(exist_ok=True)
        os.startfile(exp if exp.is_dir() else EXPORTACIONES_DIR)
        return {"ok": True, "salida": "Carpeta de exportaciones abierta."}
    if accion == "limpiar_temporales":
        res = limpiar_temporales_proyecto(nombre)
        return {
            "ok": True,
            "salida": f"Eliminados {res['eliminados']} archivos temporales ({res['liberados_mib']} MiB liberados).",
        }
    if accion == "borrar_proyecto":
        if confirmacion != nombre:
            raise ValueError("Confirmación cancelada: el nombre escrito no coincide con el proyecto.")
        res = limpiar_proyectos_admin(
            nombres=[nombre],
            incluir_cache=False,
            aplicar=True,
            confirmar="BORRAR PROYECTOS",
        )
        return {
            "ok": True,
            "salida": (
                f"Proyecto '{nombre}' eliminado de proyectos/ ({res['liberados_mib']} MiB liberados). "
                "Tus videos finales en la carpeta externa de Exportaciones siguen 100 % intactos."
            ),
        }
    if accion == "previsualizar":
        subprocess.Popen(
            [sys.executable, "-B", str(BASE / "previsualizar.py"), "--proyecto", nombre],
            cwd=str(ROOT),
        )
        return {"ok": True, "salida": f"Lanzada vista previa para {nombre}."}

    actual = calcular_estado_actual(p)
    archivos = actual["archivos"]
    hf = p / (archivos.get("hf_dir") or "hf_video")

    if accion == "validar":
        cmd = [sys.executable, "-B", str(BASE / "estudio.py"), "--proyecto", str(p)]
    elif accion == "verificar_recursos":
        cmd = [sys.executable, "-B", str(BASE / "verificar_recursos.py"), "--proyecto", str(p)]
    elif accion == "qa_hf":
        cmd = [sys.executable, "-B", str(BASE / "qa_local.py"), "--hf", str(hf)]
    elif accion == "compilar":
        if not archivos.get("plan_escenas"):
            raise ValueError("El proyecto todavía no tiene plan_escenas.json.")
        cmd = [
            sys.executable,
            "-B",
            str(BASE / "visual_engine" / "compilar.py"),
            "--plan",
            str(p / archivos["plan_escenas"]),
            "--salida",
            str(hf),
        ]
    else:
        raise ValueError(f"Acción no soportada: {accion}")

    proc = subprocess.run(
        cmd, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=120
    )
    salida = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return {"ok": proc.returncode == 0, "codigo": proc.returncode, "salida": salida or "(sin salida)"}


def _ejecutar_accion_global(accion: str, confirmacion: str = "") -> dict[str, Any]:
    if accion == "tests":
        cmd = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "herramientas", "-p", "test_*.py", "-b"]
    elif accion == "auditar_repo":
        cmd = [sys.executable, "-B", str(BASE / "auditar_repo.py"), "--todo"]
    elif accion == "cache_global_simular":
        files = list(enumerar_cache_global(False))
        mib = round(sum(f.stat().st_size for f in files) / 1048576, 2)
        return {"ok": True, "salida": f"Simulación de caché global: {len(files)} archivos · {mib} MiB recuperables."}
    elif accion == "cache_global_vaciar":
        if confirmacion != "VACIAR":
            raise ValueError("Confirmación requerida: escribe VACIAR.")
        files = list(enumerar_cache_global(False))
        mib = round(sum(f.stat().st_size for f in files) / 1048576, 2)
        limpiar_global_admin(False, aplicar=True, confirmar="VACIAR")
        return {
            "ok": True,
            "salida": (
                f"Caché temporal vaciada ({len(files)} archivos · {mib} MiB liberados). "
                "Proyectos, voces, modelos y Exportaciones finales intactos."
            ),
        }
    elif accion == "limpiar_todo_trabajo":
        if confirmacion != "LIMPIAR TODO":
            raise ValueError("Confirmación requerida: escribe LIMPIAR TODO.")
        res = limpiar_proyectos_admin(
            nombres=None,
            incluir_cache=True,
            aplicar=True,
            confirmar="LIMPIAR TODO",
        )
        return {
            "ok": True,
            "salida": (
                f"Limpieza completa lista: {res['eliminados_proyectos']} proyecto(s) y "
                f"{res['eliminados_cache']} archivo(s) de caché eliminados ({res['liberados_mib']} MiB liberados). "
                "Tu carpeta externa de Exportaciones, voces Qwen y modelos siguen 100 % intactos."
            ),
        }
    elif accion == "abrir_exportaciones":
        EXPORTACIONES_DIR.mkdir(exist_ok=True)
        os.startfile(EXPORTACIONES_DIR)
        return {"ok": True, "salida": f"Abierta carpeta: {EXPORTACIONES_DIR}"}
    else:
        raise ValueError(f"Acción global desconocida: {accion}")

    proc = subprocess.run(
        cmd, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=120
    )
    salida = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return {"ok": proc.returncode == 0, "codigo": proc.returncode, "salida": salida}


def _html_dashboard(csrf_token: str) -> str:
    font_faces = "\n".join(
        f'@font-face{{font-family:"{f["familia"]}";src:url("/fuentes/{f["archivo"]}") format("truetype");font-weight:{f["peso"]};font-display:swap;}}'
        for f in FUENTES_ESTUDIO
        if (FUENTES_DIR / f["archivo"]).is_file()
    )
    tpl = (Path(__file__).resolve().parent / "gestor_ui.html").read_text(encoding="utf-8")
    return tpl.replace("__FONT_FACES__", font_faces).replace("__CSRF_TOKEN__", json.dumps(csrf_token))


def _crear_handler(csrf_token: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _json(self, code: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _archivo(self, base_dir: Path, rel: str, ctype: str) -> None:
            target = (base_dir / rel).resolve()
            if not target.is_relative_to(base_dir.resolve()) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            path = unquote(urlparse(self.path).path)
            if path in ("/", "/index.html"):
                body = _html_dashboard(csrf_token).encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/api/estado":
                self._json(HTTPStatus.OK, estado_estudio())
            elif path.startswith("/api/proyecto/"):
                try:
                    self._json(HTTPStatus.OK, detalle_proyecto(path[14:]))
                except Exception as exc:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            elif path.startswith("/proyecto-img/"):
                partes = path[14:].split("/", 1)
                if len(partes) != 2:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                p_dir = (PROYECTOS_DIR / partes[0]).resolve()
                if p_dir.parent != PROYECTOS_DIR.resolve() or not p_dir.is_dir():
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                ext = Path(partes[1]).suffix.lower()
                if ext not in (".png", ".jpg", ".jpeg", ".webp"):
                    self.send_error(HTTPStatus.FORBIDDEN)
                    return
                ctype = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}[ext]
                self._archivo(p_dir, partes[1], ctype)
            elif path.startswith("/fuentes/"):
                self._archivo(FUENTES_DIR, path[9:], "font/ttf")
            elif path.startswith("/catalogo/"):
                rel = path[10:]
                ext = Path(rel).suffix.lower()
                ctype = {
                    ".html": "text/html; charset=utf-8",
                    ".json": "application/json; charset=utf-8",
                    ".png": "image/png",
                    ".jpg": "image/jpeg",
                    ".ttf": "font/ttf",
                }.get(ext, "application/octet-stream")
                self._archivo(CATALOGO_DIR, rel, ctype)
            else:
                self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            if self.headers.get("X-CSRF") != csrf_token:
                self._json(HTTPStatus.FORBIDDEN, {"error": "Token de sesión inválido."})
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length > 262144:
                self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Solicitud demasiado grande."})
                return
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                path = urlparse(self.path).path
                if path == "/api/accion":
                    res = _ejecutar_accion_proyecto(
                        str(body.get("accion", "")),
                        str(body.get("proyecto", "")),
                        str(body.get("confirmacion", "")),
                    )
                elif path == "/api/global":
                    res = _ejecutar_accion_global(
                        str(body.get("accion", "")),
                        str(body.get("confirmacion", "")),
                    )
                elif path == "/api/crear":
                    res = crear_proyecto_estudio(
                        str(body.get("nombre", "")),
                        formato=str(body.get("formato", "9x16")),
                        marca=str(body.get("marca", "ninguna")),
                        estilo=int(body.get("estilo", 1)),
                        look_pack=str(body.get("look_pack", "codice_sacro")),
                        tema=str(body.get("tema", "")),
                    )
                else:
                    self._json(HTTPStatus.NOT_FOUND, {"error": "Endpoint desconocido."})
                    return
                self._json(HTTPStatus.OK, res)
            except Exception as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    return Handler


def abrir_ventana_gestor() -> None:
    """Inicia servidor efímero en 127.0.0.1 y abre ventana dedicada que se cierra al salir."""
    from previsualizar import navegador, grupo, lanzar, ventanas, K, api

    browser = navegador()
    token = secrets.token_urlsafe(24)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _crear_handler(token))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}/"
    perfil = Path(os.environ.get("LOCALAPPDATA", str(ROOT))) / "FabricaVideo" / "gestor-profile"
    job = grupo()
    try:
        print(f"Gestor del estudio abierto en {url}", flush=True)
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
                f"--app={url}",
            ],
        )
        limite = time.monotonic() + 30
        abierta = False
        while app.poll() is None:
            if ventanas(app.pid):
                abierta = True
            elif abierta:
                break
            elif time.monotonic() > limite:
                raise RuntimeError("No apareció la ventana del gestor.")
            time.sleep(0.4)
    finally:
        server.shutdown()
        server.server_close()
        api(K, "CloseHandle", w.BOOL, w.HANDLE)(job)


def imprimir_resumen_cli() -> None:
    st = estado_estudio()
    t = st["totales"]
    print(
        f"=== GESTOR DEL ESTUDIO ({st['estudio']}) | "
        f"{t['proyectos']} proyectos | {t['exportados']} exportados | "
        f"{t['peso_mib']} MiB ({t['recuperable_mib']} MiB recuperables) ==="
    )
    for p in st["proyectos"]:
        f = p["fases"]
        barra = "".join(
            k[0].upper() if f[k] else "."
            for k in ("hechos", "guion", "audio", "plan", "montaje", "exportado")
        )
        aviso = f" | TEMP: {p['recuperable_mib']} MiB" if p["recuperable_mib"] > 1 else ""
        print(
            f"- {p['nombre']:<36} [{barra}] Estilo={p['estilo']} ({p['look_pack']}) "
            f"| {p['peso_mib']:>6.1f} MiB{aviso}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Gestor Central del Estudio (CLI y ventana local).")
    parser.add_argument("--resumen", action="store_true", help="Imprime el estado de todos los proyectos en consola.")
    parser.add_argument("--json", action="store_true", help="Imprime el estado completo en JSON.")
    parser.add_argument("--nuevo", help="Crea un nuevo proyecto con este slug.")
    parser.add_argument("--formato", choices=("9x16", "16x9"), default="9x16")
    parser.add_argument("--marca", choices=list(MARCAS), default="ninguna")
    parser.add_argument("--estilo", type=int, choices=(1, 2, 3, 4, 5), default=1)
    parser.add_argument("--look-pack", choices=sorted(LOOK_PACKS), default="codice_sacro")
    parser.add_argument("--tema", default="")
    parser.add_argument("--limpiar-proyecto", help="Limpia temporales regenerables de un proyecto.")
    args = parser.parse_args()

    if args.nuevo:
        res = crear_proyecto_estudio(
            args.nuevo,
            formato=args.formato,
            marca=args.marca,
            estilo=args.estilo,
            look_pack=args.look_pack,
            tema=args.tema,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.limpiar_proyecto:
        res = limpiar_temporales_proyecto(args.limpiar_proyecto)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.json:
        print(json.dumps(estado_estudio(), ensure_ascii=False, indent=2))
        return 0
    if args.resumen:
        imprimir_resumen_cli()
        return 0

    abrir_ventana_gestor()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
