"""Menú interactivo y lanzador unificado del Estudio (Estudio.cmd).

Reúne todas las operaciones diarias del estudio en un único punto de entrada
con explicaciones claras en español de qué hace y qué NO toca cada opción.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import administrar as adm


def _configurar_consola() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _limpiar_pantalla() -> None:
    if sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")


def _pausa() -> None:
    try:
        input("\nPulsa Enter para volver al menú...")
    except EOFError:
        pass


def _ejecutar_py(script: str, *args: str) -> int:
    cmd = [sys.executable, "-B", str(BASE / script), *args]
    res = subprocess.run(cmd, cwd=str(ROOT))
    return res.returncode


def _resumen_rapido() -> tuple[int, float, int, float]:
    proyectos = adm.listar_proyectos()
    n_proy = len(proyectos)
    mib_proy = round(sum(p["bytes"] for p in proyectos) / 1048576, 2)
    cache_files = list(adm.cache(False))
    n_cache = len(cache_files)
    mib_cache = round(sum(f.stat().st_size for f in cache_files if f.exists()) / 1048576, 2)
    return n_proy, mib_proy, n_cache, mib_cache


def _previsualizar_interactivo() -> None:
    proyectos = adm.listar_proyectos()
    print("\n=== PREVISUALIZAR VIDEO / MONTAJE ===")
    print("Abre una ventana aislada de Chrome/Edge. Al cerrarla, el servidor se detiene solo.")
    if not proyectos:
        print("\nNo hay proyectos en proyectos/ para previsualizar.")
        return
    print("\n  0. Abrir automáticamente el proyecto editado más recientemente")
    for idx, p in enumerate(proyectos, 1):
        print(f"  {idx}. {p['nombre']} ({p['mib']} MiB)")
    eleccion = input("\nElige un número (o Enter para el más reciente): ").strip()
    if not eleccion or eleccion == "0":
        _ejecutar_py("previsualizar.py")
        return
    if eleccion.isdecimal() and 1 <= int(eleccion) <= len(proyectos):
        nombre = proyectos[int(eleccion) - 1]["nombre"]
        _ejecutar_py("previsualizar.py", "--proyecto", nombre)
    else:
        print("Opción no válida. Cancelado.")


def _borrar_proyectos_interactivo() -> None:
    proyectos = adm.listar_proyectos()
    print("\n=== BORRAR PROYECTOS DE TRABAJO (carpeta proyectos/) ===")
    print("Esta opción solo borra carpetas editables dentro de proyectos/.")
    print(f"TU CARPETA EXTERNA DE EXPORTACIONES ({adm.OUT}) NUNCA SE TOCA.")
    if not proyectos:
        print("\nTu carpeta proyectos/ ya está vacía.")
        return
    print("\nProyectos actuales:")
    for idx, p in enumerate(proyectos, 1):
        estado = f"EXPORTADO ({len(p['exportados'])} MP4)" if p["exportados"] else "sin MP4 detectado afuera"
        print(f"  {idx}. {p['nombre']:<38} {p['mib']:>8.2f} MiB  [{estado}]")
    print("\nEscribe:")
    print("  - Un número (ej. 1) o varios separados por coma (ej. 1,3) para borrar solo esos")
    print("  - T  para borrar TODOS los proyectos listados")
    print("  - Enter para cancelar")
    sel = input("\nSelección: ").strip()
    if not sel:
        print("Cancelado.")
        return
    if sel.lower() in ("t", "todos", "all"):
        adm.limpiar_proyectos(nombres=None, incluir_cache=False, aplicar=True)
        return
    nombres = []
    for parte in sel.split(","):
        num = parte.strip()
        if not num.isdecimal() or not 1 <= int(num) <= len(proyectos):
            print(f"Número inválido: '{num}'. Cancelado.")
            return
        nombre = proyectos[int(num) - 1]["nombre"]
        if nombre not in nombres:
            nombres.append(nombre)
    adm.limpiar_proyectos(nombres=nombres, incluir_cache=False, aplicar=True)


def _submenu_instalar() -> None:
    print("\n=== ESTADO E INSTALACIÓN DE HERRAMIENTAS ===")
    print("Instala dependencias en %LOCALAPPDATA%\\FabricaVideo\\runtime-v1.")
    print("No borra ni modifica tus proyectos, voces ni videos exportados.\n")
    print("  1. Ver estado actual de módulos instalados (solo consulta)")
    print("  2. Instalar / reparar base (HyperFrames, GSAP, Three.js, 16 fuentes OFL, OpenCV)")
    print("  3. Instalar módulo de audio (-14 LUFS: Pedalboard + pyloudnorm)")
    print("  4. Instalar módulo Whisper (subtítulos palabra por palabra)")
    print("  5. Instalar módulo de voz Qwen3-TTS (CUDA)")
    print("  6. Instalar módulo limpieza vocal neuronal (UVR / audio-separator)")
    print("  7. Preparar motor Motion 3D (Three.js + WebGL GPU + fuentes)")
    print("  0. Volver")
    op = input("\nElige una opción: ").strip()
    mapa = {"1": "estado", "2": "base", "3": "audio", "4": "whisper", "5": "voz", "6": "limpieza", "7": "motion3d"}
    if op in mapa:
        _ejecutar_py("instalar.py", mapa[op])


def _mostrar_ayuda() -> None:
    print(
        """Estudio.cmd — Centro de Control Único del Estudio

Uso sin argumentos (recomendado):
  Estudio.cmd                    Abre el menú interactivo explicativo.

Atajos directos desde consola / PowerShell:
  Estudio.cmd gestor             Abre el Panel Visual del Estudio en ventana.
  Estudio.cmd previsualizar      Abre la vista previa (acepta --proyecto NOMBRE).
  Estudio.cmd exportaciones      Abre la carpeta externa de videos finales.
  Estudio.cmd historial          Consulta tiempos y métricas de cada proyecto.
  Estudio.cmd cache [--aplicar]  Simula o borra SOLO caché temporal (conserva proyectos).
  Estudio.cmd proyectos [--proyecto X] [--aplicar]
                                 Simula o borra proyectos en proyectos/ (conserva Exportaciones).
  Estudio.cmd limpiar [--aplicar]
                                 Simula o borra TODOS los proyectos + caché temporal
                                 (CONSERVA Exportaciones externas, voces Qwen y modelos IA).
  Estudio.cmd voz [--aplicar]    Simula o borra el banco global de voz clonada Qwen.
  Estudio.cmd instalar [modulo]  Ejecuta instalar.py (estado, base, audio, whisper, voz, limpieza, motion3d).
  Estudio.cmd auditar            Audita privacidad Git + ejecuta todas las pruebas unitarias.
  Estudio.cmd candado [estado|bloquear|desbloquear|verificar|restaurar]
                                 Protege el núcleo del estudio contra ediciones accidentales de agentes IA.
"""
    )


def ejecutar_comando_directo(argv: list[str]) -> int:
    cmd = argv[0].lower()
    resto = argv[1:]
    if cmd in ("ayuda", "help", "-h", "--help"):
        _mostrar_ayuda()
        return 0
    if cmd == "gestor":
        return _ejecutar_py("gestor.py", *resto)
    if cmd in ("previsualizar", "preview"):
        return _ejecutar_py("previsualizar.py", *resto)
    if cmd in ("exportaciones", "carpeta", "salidas"):
        return _ejecutar_py("administrar.py", "carpeta")
    if cmd in ("historial", "registro"):
        return _ejecutar_py("registro.py", *resto)
    if cmd == "cache":
        return _ejecutar_py("administrar.py", "cache", *resto)
    if cmd == "proyectos":
        return _ejecutar_py("administrar.py", "proyectos", *resto)
    if cmd in ("limpiar", "todo", "limpiar-todo"):
        return _ejecutar_py("administrar.py", "todo", *resto)
    if cmd in ("voz", "olvidar-voz"):
        return _ejecutar_py("administrar.py", "olvidar-voz", *resto)
    if cmd == "instalar":
        return _ejecutar_py("instalar.py", *(resto or ["estado"]))
    if cmd in ("auditar", "audit", "tests"):
        return _ejecutar_py("auditar_repo.py", "--todo", "--con-tests")
    if cmd in ("candado", "lock", "bloquear"):
        return _ejecutar_py("candado_nucleo.py", *(resto or ["estado"]))
    print(f"Subcomando desconocido: '{cmd}'. Usa 'Estudio.cmd ayuda' para ver las opciones.")
    return 1


def bucle_menu() -> int:
    while True:
        _limpiar_pantalla()
        n_proy, mib_proy, n_cache, mib_cache = _resumen_rapido()
        print("=" * 76)
        print(f"  CENTRO DE CONTROL DEL ESTUDIO  ·  {ROOT.name}")
        print("=" * 76)
        print(f"  Proyectos en trabajo : {n_proy} carpeta(s) ({mib_proy:.2f} MiB) en proyectos/")
        print(f"  Basura / caché temp  : {n_cache} archivo(s) ({mib_cache:.2f} MiB)")
        print(f"  Exportaciones finales: {adm.OUT}")
        print("                         [100 % PROTEGIDA — NINGUNA LIMPIEZA LA BORRA]")
        print("-" * 76)
        print("\n[A] TRABAJAR Y REVISAR")
        print("  1. Abrir Panel Visual del Estudio (Dashboard en ventana)")
        print("     -> Ver proyectos, storyboard, estilos, QA, crear y limpiar con botones.")
        print("  2. Previsualizar un video / montaje en ventana")
        print("     -> Abre el proyecto en Chrome/Edge aislado y cierra el servidor al salir.")
        print("  3. Abrir carpeta de Exportaciones Finales (tu carpeta de afuera)")
        print("     -> Muestra tus MP4 finales ya terminados en el Explorador.")
        print("  4. Ver historial técnico de un proyecto")
        print("     -> Tiempos de render, uso de GPU y métricas QA sin gastar tokens.")
        print("\n[B] LIMPIEZA Y ESPACIO EN DISCO  (JAMÁS borra tus Exportaciones de afuera)")
        print("  5. Vaciar SOLO basura / caché temporal")
        print("     -> Borra __pycache__, capturas HF, caché Qwen y PNGs de mapa viejos.")
        print("        CONSERVA tus proyectos, voces, modelos y videos exportados.")
        print("  6. Borrar proyectos de trabajo (elegir UNO o TODOS en proyectos/)")
        print("     -> Te muestra cuánto pesa cada proyecto y si ya tiene MP4 afuera.")
        print("        CONSERVA intacta tu carpeta externa de Exportaciones, voces y modelos.")
        print("  7. Limpieza completa de trabajo (TODOS los proyectos + basura/caché)")
        print("     -> Deja limpia la carpeta proyectos/ y la caché en un solo paso.")
        print("        CONSERVA intactos tus videos finales de afuera, voces Qwen y modelos.")
        print("  8. Borrar banco global de voz clonada Qwen")
        print("     -> Solo si quieres eliminar tus audios de referencia de voz.")
        print("        CONSERVA modelos IA, proyectos y videos exportados.")
        print("\n[C] SISTEMA, INSTALACIÓN Y GIT")
        print("  9. Ver estado / instalar módulos del estudio (instalar.py)")
        print("     -> Comprueba o instala HyperFrames, Audio, Whisper, Voz y Portables.")
        print(" 10. Auditar privacidad Git + correr pruebas unitarias")
        print("     -> Comprueba antes de subir a GitHub que todo esté limpio y en verde.")
        print(" 11. Candado del núcleo del estudio (ver estado / bloquear / restaurar)")
        print("     -> Impide que agentes IA (Codex, Cline, Astra, etc.) toquen herramientas o skills.")
        print("\n  0. Salir")
        print("-" * 76)

        try:
            op = input("Elige una opción (0-11): ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if op == "0":
            return 0
        elif op == "1":
            print("\nAbriendo Panel Visual del Estudio...")
            _ejecutar_py("gestor.py")
            _pausa()
        elif op == "2":
            _previsualizar_interactivo()
            _pausa()
        elif op == "3":
            _ejecutar_py("administrar.py", "carpeta")
            print(f"\nCarpeta abierta: {adm.OUT}")
            _pausa()
        elif op == "4":
            _ejecutar_py("registro.py")
            _pausa()
        elif op == "5":
            adm.limpiar(voz=False, aplicar=True)
            _pausa()
        elif op == "6":
            _borrar_proyectos_interactivo()
            _pausa()
        elif op == "7":
            adm.limpiar_proyectos(nombres=None, incluir_cache=True, aplicar=True)
            _pausa()
        elif op == "8":
            adm.limpiar(voz=True, aplicar=True)
            _pausa()
        elif op == "9":
            _submenu_instalar()
            _pausa()
        elif op == "10":
            print("\nEjecutando auditoría de privacidad Git y pruebas unitarias...\n")
            _ejecutar_py("auditar_repo.py", "--todo", "--con-tests")
            _pausa()
        elif op == "11":
            print("\n=== CANDADO DEL NÚCLEO DEL ESTUDIO ===")
            _ejecutar_py("candado_nucleo.py", "estado")
            print("\n  1. Activar candado (bloquear núcleo en Solo Lectura)")
            print("  2. Verificar integridad completa (SHA-256 + Solo Lectura)")
            print("  3. Abrir candado temporalmente (solo si vas a modificar el estudio)")
            print("  4. Restaurar núcleo desde el último punto seguro (no toca proyectos/)")
            print("  0. Volver")
            sub = input("\nElige una opción: ").strip()
            mapa_c = {"1": "bloquear", "2": "verificar", "3": "desbloquear", "4": "restaurar"}
            if sub in mapa_c:
                _ejecutar_py("candado_nucleo.py", mapa_c[sub])
            _pausa()
        else:
            print(f"\nOpción no reconocida: '{op}'. Escribe un número del 0 al 11.")
            _pausa()


def main(argv: list[str] | None = None) -> int:
    _configurar_consola()
    args = sys.argv[1:] if argv is None else argv
    if args:
        return ejecutar_comando_directo(args)
    return bucle_menu()


if __name__ == "__main__":
    raise SystemExit(main())
