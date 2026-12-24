"""Motor local de Props Rígidos 3D y Planos Vectoriales SVG sobre Sculta v0.4.7.

Envuelve el binario nativo portable `herramientas/portables/sculta/sculta.exe`
(pure-Rust, 0 GPU, licencia GPL-3.0-or-later ejecutada como CLI externa) para:
  1. Modelar objetos rígidos fieles en texto (`Sculta-Pipe`) -> `.glb` estanco (watertight),
     previa de estudio 4-vistas `.png` (~3 ms) y plano técnico vectorial `.svg` (1200x900).
  2. Destrabar el STOP GATE #2 cuando Poly Haven no tiene un prop concreto (Estilos #1, #2, #4 y #5).
  3. Reducir triángulos de modelos `.glb/.obj/.stl` pesados (`decimate`) para la RTX 5070 (8 GB VRAM).

Uso:
  python herramientas/sculta_prop.py estado
  python herramientas/sculta_prop.py spec
  python herramientas/sculta_prop.py compilar prop.sculta --salida-dir proyectos/P/hf_video/assets/modelos --svg
  python herramientas/sculta_prop.py decimar entrada.glb --factor 0.5 --salida salida_ligera.glb
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
SCULTA_CANDIDATOS = (
    BASE / "portables" / "sculta" / "sculta.exe",
    BASE / "portables" / "sculta" / "bin" / "sculta.exe",
)


def localizar_sculta() -> Path:
    for cand in SCULTA_CANDIDATOS:
        if cand.is_file():
            return cand
    en_path = shutil.which("sculta")
    if en_path:
        return Path(en_path)
    raise FileNotFoundError(
        "No se encontró sculta.exe en herramientas/portables/sculta/ ni en PATH."
    )


def estado_sculta() -> dict[str, Any]:
    try:
        exe = localizar_sculta()
    except FileNotFoundError as exc:
        return {"disponible": False, "error": str(exc)}
    ver = subprocess.run([str(exe), "--version"], capture_output=True, text=True, encoding="utf-8", errors="ignore")
    origen_p = exe.parent / "origen.json"
    origen = json.loads(origen_p.read_text(encoding="utf-8-sig")) if origen_p.is_file() else {}
    return {
        "disponible": ver.returncode == 0,
        "exe": str(exe),
        "version": (ver.stdout or ver.stderr).strip(),
        "licencia": origen.get("licencia", "GPL-3.0-or-later"),
        "sha256": origen.get("sha256"),
    }


def compilar_sculta(
    script_path: Path,
    *,
    salida_dir: Path | None = None,
    nombre: str | None = None,
    generar_png: bool = True,
    generar_svg: bool = False,
    strict: bool = True,
    unidad: str | None = None,
) -> dict[str, Any]:
    """Compila un .sculta a .glb (+ previa 4-vistas PNG y plano técnico SVG opcional)."""
    exe = localizar_sculta()
    script_path = script_path.resolve()
    if not script_path.is_file():
        raise FileNotFoundError(f"Script .sculta inexistente: {script_path}")

    dest = (salida_dir or script_path.parent).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    base_name = (nombre or script_path.stem).strip()
    glb_out = dest / f"{base_name}.glb"
    png_out = dest / f"{base_name}_preview.png"
    svg_out = dest / f"{base_name}_plano.svg"

    cmd = [str(exe), "eval", "--scene", "--critique"]
    if strict:
        cmd.append("--strict")
    if unidad:
        cmd.extend(["--unit", unidad])
    cmd.extend(["--out", str(glb_out)])
    if generar_png:
        cmd.extend(["--render", str(png_out)])
    if generar_svg:
        cmd.extend(["--draw", str(svg_out)])
    cmd.append(str(script_path))

    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if proc.returncode != 0 or not glb_out.is_file():
        raise RuntimeError(
            f"Sculta falló (código {proc.returncode}): {(proc.stderr or proc.stdout).strip()}"
        )

    # Registra atribución local limpia para trazabilidad del estudio
    meta_p = glb_out.with_suffix(".glb.json")
    meta_p.write_text(
        json.dumps(
            {
                "autor": "Modelado procedural propio (Sculta-Pipe)",
                "fuente": script_path.name,
                "licencia": "Propio (generado localmente)",
                "motor": "sculta",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return {
        "ok": True,
        "glb": str(glb_out),
        "glb_bytes": glb_out.stat().st_size,
        "preview_png": str(png_out) if generar_png and png_out.is_file() else None,
        "blueprint_svg": str(svg_out) if generar_svg and svg_out.is_file() else None,
        "salida": (proc.stdout or "").strip(),
    }


def decimar_malla(entrada: Path, salida: Path, *, factor: float = 0.5) -> dict[str, Any]:
    """Simplifica un .glb/.obj/.stl pesado mediante QEM preserving topology en Sculta."""
    if not 0.05 <= factor <= 0.95:
        raise ValueError("El factor de decimación debe estar entre 0.05 y 0.95.")
    exe = localizar_sculta()
    entrada = entrada.resolve()
    salida = salida.resolve()
    if not entrada.is_file():
        raise FileNotFoundError(f"Malla inexistente: {entrada}")
    salida.parent.mkdir(parents=True, exist_ok=True)
    ruta_lit = entrada.as_posix().replace('"', '\\"')
    codigo = f'modelo = load("{ruta_lit}") | decimate({factor:.3f})\n'

    with tempfile.TemporaryDirectory(prefix="sculta_dec_") as tmp:
        sc_p = Path(tmp) / "decimar.sculta"
        sc_p.write_text(codigo, encoding="utf-8")
        proc = subprocess.run(
            [str(exe), "eval", "--out", str(salida), str(sc_p)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        if proc.returncode != 0 or not salida.is_file():
            raise RuntimeError(
                f"Sculta decimate falló: {(proc.stderr or proc.stdout).strip()}"
            )
    return {
        "ok": True,
        "entrada_bytes": entrada.stat().st_size,
        "salida": str(salida),
        "salida_bytes": salida.stat().st_size,
        "factor": factor,
        "salida_cli": (proc.stdout or "").strip(),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Props 3D rígidos y planos técnicos SVG con Sculta.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("estado", help="Verifica el binario portable de Sculta.")
    sub.add_parser("spec", help="Imprime la referencia compacta de Sculta-Pipe.")

    p_c = sub.add_parser("compilar", help="Compila un archivo .sculta a .glb + preview PNG + plano SVG.")
    p_c.add_argument("script", type=Path)
    p_c.add_argument("--salida-dir", type=Path, default=None)
    p_c.add_argument("--nombre", default=None)
    p_c.add_argument("--sin-png", action="store_true")
    p_c.add_argument("--svg", action="store_true", help="Genera plano técnico vectorial SVG 1200x900.")
    p_c.add_argument("--no-strict", action="store_true")
    p_c.add_argument("--unit", default=None, help="Ej: m, cm, mm")

    p_d = sub.add_parser("decimar", help="Reduce triángulos de un .glb/.obj/.stl para ahorrar VRAM.")
    p_d.add_argument("entrada", type=Path)
    p_d.add_argument("--salida", required=True, type=Path)
    p_d.add_argument("--factor", type=float, default=0.5)

    args = ap.parse_args()
    if args.cmd == "estado":
        print(json.dumps(estado_sculta(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "spec":
        exe = localizar_sculta()
        proc = subprocess.run([str(exe), "spec"], check=False)
        return proc.returncode
    if args.cmd == "compilar":
        res = compilar_sculta(
            args.script,
            salida_dir=args.salida_dir,
            nombre=args.nombre,
            generar_png=not args.sin_png,
            generar_svg=args.svg,
            strict=not args.no_strict,
            unidad=args.unit,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "decimar":
        res = decimar_malla(args.entrada, args.salida, factor=args.factor)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
