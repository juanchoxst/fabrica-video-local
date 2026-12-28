"""Candado de Protección del Núcleo del Estudio (Solo Lectura OS + Huella SHA-256 + Restauración Git).

Impide que agentes de IA (Antigravity, Astra, Codex, Cline, Claude Code, Cursor, etc.)
modifiquen, muevan o borren archivos del motor del estudio (`herramientas/`, `.agents/`,
`documentacion/`, `recursos/catalogo_estilos/`, reglas raíz) mientras producen vídeos.

Mantiene 100 % escribibles: `proyectos/`, `recursos/musica/`, `recursos/sfx/`,
`recursos/assets_3d/`, `recursos/mapas/`, `recursos/voces_referencia/`, `recursos/entrada_audio/`
y la carpeta externa de Exportaciones.

Uso:
  python -B herramientas/candado_nucleo.py estado
  python -B herramientas/candado_nucleo.py bloquear
  python -B herramientas/candado_nucleo.py desbloquear
  python -B herramientas/candado_nucleo.py verificar
  python -B herramientas/candado_nucleo.py restaurar
"""

from __future__ import annotations

import argparse
import ctypes
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_NAME = ".candado_nucleo.json"
FILE_ATTRIBUTE_READONLY = 0x01

ARCHIVOS_RAIZ_PROTEGIDOS = (
    "AGENTS.md",
    "GEMINI.md",
    "CLAUDE.md",
    ".clinerules",
    ".cursorrules",
    "README.md",
    "LICENSE",
    "CHANGELOG.md",
    "INVENTARIO_ESTUDIO.md",
    "Estudio.cmd",
    "Instalar.cmd",
    ".gitignore",
)

CARPETAS_PROTEGIDAS = (
    ".githooks",
    ".github",
    "documentacion",
    "recursos/catalogo_estilos",
    "herramientas",
    ".agents/skills",
)

DIRS_IGNORADAS = {
    ".git",
    ".venv",
    "venv",
    "vision_env",
    "node_modules",
    "__pycache__",
    "modelos_hf",
    "modelos",
    "modelos_sam2",
    "modelos_rostro",
    "models",
    "portables",
    "sox",
    "upscaler",
    "yt-dlp",
    "proyectos",
    ".trabajo",
}

EXCEPCIONES_ESCRIBIBLES = {
    ".agents/skills/motion-3d/motor/entorno.json",
}

EXTENSIONES_NUCLEO = {
    ".py",
    ".mjs",
    ".js",
    ".html",
    ".css",
    ".json",
    ".md",
    ".txt",
    ".cmd",
    ".ps1",
    ".sh",
    "",
}


def _es_solo_lectura(path: Path) -> bool:
    if os.name == "nt":
        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        if attrs == 0xFFFFFFFF:
            return False
        return bool(attrs & FILE_ATTRIBUTE_READONLY)
    return not bool(path.stat().st_mode & stat.S_IWRITE)


def _fijar_solo_lectura(path: Path, bloquear: bool) -> None:
    if not path.is_file():
        return
    if os.name == "nt":
        k32 = ctypes.windll.kernel32
        attrs = k32.GetFileAttributesW(str(path))
        if attrs == 0xFFFFFFFF:
            return
        nuevos = (attrs | FILE_ATTRIBUTE_READONLY) if bloquear else (attrs & ~FILE_ATTRIBUTE_READONLY)
        k32.SetFileAttributesW(str(path), nuevos)
    else:
        modo = path.stat().st_mode
        if bloquear:
            os.chmod(path, modo & ~stat.S_IWUSR & ~stat.S_IWGRP & ~stat.S_IWOTH)
        else:
            os.chmod(path, modo | stat.S_IWUSR)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def enumerar_archivos_nucleo(root: Path = ROOT) -> list[Path]:
    """Devuelve todos los archivos del núcleo del estudio que deben protegerse."""
    root = root.resolve()
    encontrados: list[Path] = []
    vistos: set[str] = set()

    for nombre in ARCHIVOS_RAIZ_PROTEGIDOS:
        p = root / nombre
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            vistos.add(rel)
            encontrados.append(p)

    for carpeta_rel in CARPETAS_PROTEGIDAS:
        carpeta = root / carpeta_rel
        if not carpeta.is_dir():
            continue
        for base, dirs, files in os.walk(carpeta, followlinks=False):
            base_p = Path(base)
            dirs[:] = sorted(d for d in dirs if d not in DIRS_IGNORADAS)
            for fname in sorted(files):
                p = base_p / fname
                rel = p.relative_to(root).as_posix()
                if rel in EXCEPCIONES_ESCRIBIBLES or rel in vistos:
                    continue
                if p.suffix.lower() not in EXTENSIONES_NUCLEO:
                    continue
                vistos.add(rel)
                encontrados.append(p)

    return sorted(encontrados, key=lambda x: x.relative_to(root).as_posix())


def bloquear_nucleo(root: Path = ROOT) -> dict[str, Any]:
    """Calcula huellas SHA-256 del núcleo y aplica Solo Lectura a todos los archivos protegidos."""
    root = root.resolve()
    archivos = enumerar_archivos_nucleo(root)
    huellas = {p.relative_to(root).as_posix(): _sha256(p) for p in archivos}

    manifest_p = root / MANIFEST_NAME
    if manifest_p.exists():
        _fijar_solo_lectura(manifest_p, False)

    payload = {
        "estado": "bloqueado",
        "actualizado": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_archivos": len(huellas),
        "archivos": huellas,
    }
    manifest_p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    for p in archivos:
        _fijar_solo_lectura(p, True)
    _fijar_solo_lectura(manifest_p, True)

    return payload


def desbloquear_nucleo(root: Path = ROOT) -> dict[str, Any]:
    """Quita el atributo Solo Lectura del núcleo (solo bajo autorización expresa del dueño)."""
    root = root.resolve()
    manifest_p = root / MANIFEST_NAME
    archivos = enumerar_archivos_nucleo(root)
    desbloqueados = 0
    for p in archivos:
        _fijar_solo_lectura(p, False)
        desbloqueados += 1
    if manifest_p.is_file():
        _fijar_solo_lectura(manifest_p, False)
        try:
            data = json.loads(manifest_p.read_text(encoding="utf-8-sig"))
        except Exception:
            data = {}
        data["estado"] = "desbloqueado"
        data["desbloqueado_en"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        manifest_p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"estado": "desbloqueado", "desbloqueados": desbloqueados}


def verificar_nucleo(root: Path = ROOT) -> dict[str, Any]:
    """Comprueba integridad SHA-256, archivos nuevos no autorizados y estado Solo Lectura."""
    root = root.resolve()
    manifest_p = root / MANIFEST_NAME
    if not manifest_p.is_file():
        return {
            "ok": False,
            "estado": "sin_candado",
            "modificados": [],
            "eliminados": [],
            "nuevos_no_autorizados": [],
            "sin_solo_lectura": [],
            "mensaje": "No existe .candado_nucleo.json. Ejecuta 'bloquear' para sellar la base.",
        }

    data = json.loads(manifest_p.read_text(encoding="utf-8-sig"))
    esperados: dict[str, str] = data.get("archivos", {})
    actuales_paths = enumerar_archivos_nucleo(root)
    actuales = {p.relative_to(root).as_posix(): p for p in actuales_paths}

    modificados: list[str] = []
    eliminados: list[str] = []
    sin_solo_lectura: list[str] = []

    for rel, sha_ref in sorted(esperados.items()):
        p = actuales.get(rel)
        if p is None or not p.is_file():
            eliminados.append(rel)
            continue
        if _sha256(p) != sha_ref:
            modificados.append(rel)
        if not _es_solo_lectura(p):
            sin_solo_lectura.append(rel)

    nuevos = sorted(rel for rel in actuales if rel not in esperados)
    bloqueado = data.get("estado") == "bloqueado"
    ok = bloqueado and not modificados and not eliminados and not nuevos and not sin_solo_lectura

    return {
        "ok": ok,
        "estado": data.get("estado", "desconocido"),
        "actualizado": data.get("actualizado"),
        "total_protegidos": len(esperados),
        "modificados": modificados,
        "eliminados": eliminados,
        "nuevos_no_autorizados": nuevos,
        "sin_solo_lectura": sin_solo_lectura,
    }


def restaurar_nucleo_git(root: Path = ROOT) -> dict[str, Any]:
    """Restaura archivos rastreados del núcleo desde el último commit base sin tocar proyectos/."""
    root = root.resolve()
    desbloquear_nucleo(root)
    proc = subprocess.run(
        ["git", "-C", str(root), "checkout", "HEAD", "--", "."],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Git checkout falló: {(proc.stderr or proc.stdout).strip()}")
    res = bloquear_nucleo(root)
    return {"restaurado": True, "total_archivos": res["total_archivos"]}


def main() -> int:
    ap = argparse.ArgumentParser(description="Candado Solo Lectura e integridad del núcleo del estudio.")
    ap.add_argument(
        "accion",
        choices=("estado", "bloquear", "desbloquear", "verificar", "restaurar"),
        help="Acción a ejecutar sobre el núcleo del estudio.",
    )
    args = ap.parse_args()

    if args.accion == "bloquear":
        res = bloquear_nucleo(ROOT)
        print(f"[CANDADO ACTIVADO] {res['total_archivos']} archivo(s) del núcleo protegidos en Solo Lectura + SHA-256.")
        print("  Carpetas de trabajo 100 % escribibles: proyectos/, recursos/musica|sfx|assets_3d|mapas|voces_referencia/.")
        return 0

    if args.accion == "desbloquear":
        res = desbloquear_nucleo(ROOT)
        print(f"[CANDADO ABIERTO] {res['desbloqueados']} archivo(s) habilitados para edición autorizada.")
        print("  Cuando termines de editar el estudio, vuelve a sellarlo con: python -B herramientas/candado_nucleo.py bloquear")
        return 0

    if args.accion == "restaurar":
        res = restaurar_nucleo_git(ROOT)
        print(f"[NÚCLEO RESTAURADO] Base restaurada desde el último punto seguro y re-bloqueada ({res['total_archivos']} archivos).")
        return 0

    rep = verificar_nucleo(ROOT)
    print(f"=== CANDADO DEL NÚCLEO ({rep['estado'].upper()}) ===")
    if "total_protegidos" in rep:
        print(f"  Archivos protegidos  : {rep['total_protegidos']} (sellado: {rep.get('actualizado')})")
    if rep.get("mensaje"):
        print(f"  Nota                 : {rep['mensaje']}")
    if rep["modificados"]:
        print(f"  [ALERTA] Modificados : {rep['modificados']}")
    if rep["eliminados"]:
        print(f"  [ALERTA] Eliminados  : {rep['eliminados']}")
    if rep["nuevos_no_autorizados"]:
        print(f"  [ALERTA] Nuevos      : {rep['nuevos_no_autorizados']}")
    if rep["sin_solo_lectura"]:
        print(f"  [AVISO] Sin +R       : {len(rep['sin_solo_lectura'])} archivo(s)")
    print(f"  INTEGRIDAD           : {'OK (BLOQUEADO E ÍNTEGRO)' if rep['ok'] else 'ATENCIÓN'}")
    if args.accion == "verificar" and not rep["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
