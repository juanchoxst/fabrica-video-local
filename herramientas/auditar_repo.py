"""Auditor de seguridad y privacidad para el repositorio Git único.

Bloquea antes del commit (vía .githooks/pre-commit) o en revisión manual:
  1. Rutas privadas aunque se hayan forzado con `git add -f`.
  2. Archivos pesados (> 2 MiB) o medios/binarios prohibidos (.wav, .mp4, .blend, .pt, .exe...).
  3. Secretos (tokens GitHub/OpenAI/HF/Google/AWS/Stripe/Slack, llaves privadas PEM, rutas locales C:\\Users\\...).
  4. Términos privados definidos en el archivo local ignorado `.privacidad_local.txt`.
  5. En modo pre-commit lee el blob exacto en staging (`git show :ruta`) para evitar fugas
     entre el índice y el árbol de trabajo.

Uso:
  python -B herramientas/auditar_repo.py            # audita archivos en staging (pre-commit)
  python -B herramientas/auditar_repo.py --todo     # audita todos los archivos rastreados/visibles
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 2 * 1024 * 1024

PREFIJOS_PROHIBIDOS = (
    "proyectos/",
    "entregas/",
    "respaldos/",
    "recursos/voces_referencia/",
    "recursos/marca/",
    "recursos/assets_3d/",
    "recursos/musica/",
    "recursos/sfx/",
    "recursos/fuentes/",
    "recursos/mapas/",
    "recursos/iconos/",
    "Accesos del estudio/",
    "herramientas/portables/",
    "herramientas/profundidad/",
    "herramientas/vision_env/",
    "herramientas/upscaler/models/",
    "herramientas/mejora-aroll/modelos_sam2/",
    "herramientas/mejora-aroll/modelos_rostro/",
    "herramientas/limpieza_voz/modelos/",
    "herramientas/sox/",
    "herramientas/ace-step/",
    "herramientas/blender_addons/BlenderGIS/",
    "herramientas/predicas_youtube/.venv/",
    ".agents/workflows/",
    ".agents/skills/motion-3d/.trabajo/",
    ".agents/skills/motion-3d/.venv/",
    ".cache/",
)

ARCHIVOS_PROHIBIDOS = {
    "AGENTS.md",
    "INVENTARIO_ESTUDIO.md",
    "herramientas/marcas.json",
    ".agents/skills/motion-3d/motor/entorno.json",
    ".privacidad_local.txt",
    ".env",
}

EXTENSIONES_PROHIBIDAS = {
    ".wav",
    ".mp3",
    ".flac",
    ".ogg",
    ".m4a",
    ".mp4",
    ".mov",
    ".webm",
    ".mkv",
    ".avi",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".blend",
    ".blend1",
    ".fbx",
    ".glb",
    ".exr",
    ".hdr",
    ".pt",
    ".pth",
    ".safetensors",
    ".bin",
    ".onnx",
    ".torchscript",
    ".exe",
    ".dll",
    ".zip",
    ".7z",
    ".rar",
    ".ttf",
    ".otf",
    ".woff2",
    ".pdf",
    ".lnk",
    ".pem",
    ".key",
    ".p12",
    ".sqlite",
    ".sqlite3",
    ".db",
}

PATRON_SECRETOS = re.compile(
    r"[a-z]:[\\/]users[\\/]|"
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|"
    r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b|"
    r"\bsk-[A-Za-z0-9_-]{20,}\b|"
    r"\b[srp]k_(?:live|test)_[0-9A-Za-z]{20,}\b|"
    r"\bAIza[0-9A-Za-z_-]{35,}\b|"
    r"\bGOCSPX-[0-9A-Za-z_-]{16,}\b|"
    r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b|"
    r"\bhf_[A-Za-z0-9]{25,}\b|"
    r"\bAKIA[0-9A-Z]{16}\b",
    re.IGNORECASE,
)


def _es_archivo_env(norm: str) -> bool:
    nombre = norm.rsplit("/", 1)[-1].lower()
    return nombre == ".env" or (nombre.startswith(".env.") and not nombre.endswith(".example") and not nombre.endswith(".ejemplo"))


def _es_archivo_privado_predicas(norm: str) -> bool:
    nombre = norm.rsplit("/", 1)[-1].lower()
    if nombre == "predicas_config.json":
        return True
    if nombre.startswith("client_secret") and nombre.endswith(".json"):
        return True
    if nombre.startswith("token_youtube") and nombre.endswith(".json"):
        return True
    return False


def cargar_terminos_locales(root: Path = ROOT) -> list[str]:
    f = root / ".privacidad_local.txt"
    if not f.is_file():
        return []
    terminos = []
    for line in f.read_text(encoding="utf-8-sig").splitlines():
        limpio = line.strip()
        if limpio and not limpio.startswith("#"):
            terminos.append(limpio)
    return terminos


def listar_objetivos(todo: bool, root: Path = ROOT) -> list[str]:
    if todo:
        cmd = ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    else:
        cmd = ["git", "-C", str(root), "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"]
    out = subprocess.check_output(cmd).decode("utf-8", errors="replace")
    return [p for p in out.split("\0") if p]


def _leer_bytes_objetivo(norm: str, root: Path, desde_staging: bool) -> tuple[bytes | None, str | None]:
    """Devuelve (bytes, error). Si desde_staging=True lee el blob exacto en el índice de Git."""
    if desde_staging:
        proc = subprocess.run(
            ["git", "-C", str(root), "cat-file", "-s", f":{norm}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            tam = int(proc.stdout.strip() or "0")
            if tam > MAX_BYTES:
                return None, f"[PESO] Supera 2 MiB ({tam / 1048576:.2f} MiB): {norm}"
            blob = subprocess.run(
                ["git", "-C", str(root), "show", f":{norm}"],
                capture_output=True,
                check=False,
            )
            if blob.returncode == 0:
                return blob.stdout, None

    root_res = root.resolve()
    p = root_res / norm
    if not p.is_file():
        return None, None
    if p.is_symlink() or p.resolve() != p:
        return None, f"[ENLACE] Archivo enlazado no permitido: {norm}"
    tam = p.stat().st_size
    if tam > MAX_BYTES:
        return None, f"[PESO] Supera 2 MiB ({tam / 1048576:.2f} MiB): {norm}"
    return p.read_bytes(), None


def auditar_rutas(rutas: list[str], root: Path = ROOT, desde_staging: bool = False) -> list[str]:
    errores: list[str] = []
    terminos = cargar_terminos_locales(root)
    patron_local = None
    if terminos:
        try:
            patron_local = re.compile("|".join(terminos), re.IGNORECASE)
        except re.error:
            patron_local = re.compile("|".join(re.escape(t) for t in terminos), re.IGNORECASE)

    for rel in rutas:
        norm = rel.replace("\\", "/")
        if norm.endswith("/"):
            errores.append(f"[SUBREPO] Directorio o submódulo embebido no permitido: {norm}")
            continue
        if (
            norm in ARCHIVOS_PROHIBIDOS
            or _es_archivo_env(norm)
            or _es_archivo_privado_predicas(norm)
            or any(norm.startswith(p) for p in PREFIJOS_PROHIBIDOS)
        ):
            errores.append(f"[PRIVADO] Ruta prohibida en Git: {norm}")
            continue
        ext = Path(norm).suffix.lower()
        if ext in EXTENSIONES_PROHIBIDAS:
            errores.append(f"[BINARIO] Extensión no permitida en Git: {norm}")
            continue

        crudo, err = _leer_bytes_objetivo(norm, root, desde_staging=desde_staging)
        if err:
            errores.append(err)
            continue
        if crudo is None:
            continue
        try:
            texto = crudo.decode("utf-8-sig")
        except UnicodeDecodeError:
            errores.append(f"[BINARIO] Archivo no es texto UTF-8 válido: {norm}")
            continue

        m_sec = PATRON_SECRETOS.search(texto)
        if m_sec:
            errores.append(f"[SECRETO] Posible credencial o ruta local en {norm} (pos {m_sec.start()})")
        if patron_local:
            m_loc = patron_local.search(texto)
            if m_loc:
                errores.append(f"[PRIVACIDAD] Término privado local detectado en {norm} (pos {m_loc.start()})")
    return errores


def main() -> int:
    parser = argparse.ArgumentParser(description="Audita privacidad, secretos y binarios antes de commit.")
    parser.add_argument("--todo", action="store_true", help="Audita todos los archivos visibles para Git.")
    parser.add_argument("--con-tests", action="store_true", help="Ejecuta la suite de pruebas unitarias.")
    args = parser.parse_args()

    rutas = listar_objetivos(args.todo)
    if not rutas:
        print("[AUDIT OK] Sin archivos pendientes que revisar.")
        return 0

    errores = auditar_rutas(rutas, desde_staging=not args.todo)
    if errores:
        print("=== AUDITORÍA DE REPOSITORIO: BLOQUEADO ===", file=sys.stderr)
        for e in errores:
            print(" ", e, file=sys.stderr)
        print("Corrige los archivos bloqueados o retíralos con `git reset HEAD <archivo>`.", file=sys.stderr)
        return 1

    if args.con_tests:
        res = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", "herramientas", "-p", "test_*.py", "-q"],
            cwd=str(ROOT),
        )
        if res.returncode != 0:
            print("[AUDIT FAIL] Las pruebas unitarias fallaron. Commit cancelado.", file=sys.stderr)
            return res.returncode

    print(f"[AUDIT OK] {len(rutas)} archivo(s) verificados sin fugas ni binarios.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
