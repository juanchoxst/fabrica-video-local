"""Instalador modular de Windows (v1.0). No lee bancos de voz ni material de proyectos."""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import venv

ROOT = Path(__file__).resolve().parents[1]
R = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "FabricaVideo" / "runtime-v1"
H = ROOT / "herramientas"

# Banco completo de 16 fuentes SIL OFL usadas por los 4 Look Packs (herramientas/visual_engine/look_packs.py)
FONTS: dict[str, tuple[str, str]] = {
    "Montserrat-Variable.ttf": (
        "montserrat/Montserrat%5Bwght%5D.ttf",
        "0f7b311b2f3279e4eef9b2f968bcdbab6e28f4daeb1f049f4f278a902bcd82f7",
    ),
    "Oswald-Variable.ttf": (
        "oswald/Oswald%5Bwght%5D.ttf",
        "5b38c246e255a12f5712d640d56bcced0472466fc68983d2d0410ec0457c2817",
    ),
    "Cinzel-Variable.ttf": (
        "cinzel/Cinzel%5Bwght%5D.ttf",
        "f4d83d34d1f6c741193e4acf4b3dff9531e5a67b6aa65228d00a7db72a4e0f34",
    ),
    "BebasNeue-Regular.ttf": (
        "bebasneue/BebasNeue-Regular.ttf",
        "08e4623805102d819f58601e46e345648846075e363b2ceb23313c2d1c83ec73",
    ),
    "Anton-Regular.ttf": (
        "anton/Anton-Regular.ttf",
        "a4ba3a92350ebb031da0cb47630ac49eb265082ca1bc0450442f4a83ab947cab",
    ),
    "PlayfairDisplay-Variable.ttf": (
        "playfairdisplay/PlayfairDisplay%5Bwght%5D.ttf",
        "c40f2293766a503bc70cce9e512ef844a4ccb7cbcde792fe2ea31d191917d8d6",
    ),
    "Lora-Variable.ttf": (
        "lora/Lora%5Bwght%5D.ttf",
        "822a6621ccbe8d97d20ac88c1c41f5615c9c2c202eaa75f272cd452aac6475a7",
    ),
    "SpaceGrotesk-Variable.ttf": (
        "spacegrotesk/SpaceGrotesk%5Bwght%5D.ttf",
        "acad6de1fc93436f5c0f1f4137751ef04f1aea3063e7036535970ffcfbd79f72",
    ),
    "Syne-Variable.ttf": (
        "syne/Syne%5Bwght%5D.ttf",
        "ce5ac77142a65cab2248a1a2ebb740b1d4d9c20b52488877d3ff664d1356104a",
    ),
    "JetBrainsMono-Variable.ttf": (
        "jetbrainsmono/JetBrainsMono%5Bwght%5D.ttf",
        "48715a42ec242c21e9f02692891e147d022299a52e48d5e413e1a942193ffeda",
    ),
    "PlusJakartaSans-Variable.ttf": (
        "plusjakartasans/PlusJakartaSans%5Bwght%5D.ttf",
        "89b3fb38aa0d275d7a731d0d817a4f1622b316b4d7fbdedcf02ee9099ff68bc8",
    ),
    "BricolageGrotesque-Variable.ttf": (
        "bricolagegrotesque/BricolageGrotesque%5Bopsz%2Cwdth%2Cwght%5D.ttf",
        "413e7357809ddd12fd80a96a8a396de0e401638d4acd3cb3e37532f0472ac682",
    ),
    "Caveat-Variable.ttf": (
        "caveat/Caveat%5Bwght%5D.ttf",
        "0bdb6b660482d31531b3945849fba5916b3ef8695da7024a9e6b9ee3c4157988",
    ),
    "CormorantGaramond-Variable.ttf": (
        "cormorantgaramond/CormorantGaramond%5Bwght%5D.ttf",
        "b20b7d9626dd956b2c5e558692ad328b1f19e3275e2782db4fa07670d83f35e0",
    ),
    "Unbounded-Variable.ttf": (
        "unbounded/Unbounded%5Bwght%5D.ttf",
        "323b511be380c8d474ef030686b71aedde501f8d9cd46da558b7c40454372c3f",
    ),
    "ArchivoBlack-Regular.ttf": (
        "archivoblack/ArchivoBlack-Regular.ttf",
        "dd9a89a019b4849f66ab75455fe7bdf931311042cbb0f0f97acc061539703180",
    ),
}


def run(*a: object, cwd: Path | None = None) -> None:
    subprocess.run(list(map(str, a)), cwd=cwd, check=True)


def entorno(nombre: str, *req: object) -> Path:
    dest = R / nombre
    py = dest / "Scripts" / "python.exe"
    if not py.exists():
        venv.create(dest, with_pip=True)
    run(py, "-m", "pip", "install", "--disable-pip-version-check", *req)
    return py


def instalar_fuentes(dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    for name, (path, sha) in FONTS.items():
        file = dest_dir / name
        if not file.exists() or hashlib.sha256(file.read_bytes()).hexdigest() != sha:
            url = "https://raw.githubusercontent.com/google/fonts/main/ofl/" + path
            data = urllib.request.urlopen(url, timeout=45).read()
            if hashlib.sha256(data).hexdigest() != sha:
                raise ValueError(f"Fuente no verificada (SHA-256 distinto): {name}")
            file.write_bytes(data)
        lic = dest_dir / (name + ".OFL.txt")
        if not lic.exists():
            lic_url = "https://raw.githubusercontent.com/google/fonts/main/ofl/" + path.split("/")[0] + "/OFL.txt"
            try:
                lic.write_bytes(urllib.request.urlopen(lic_url, timeout=30).read())
            except Exception:
                pass


def base() -> None:
    for tool, package in [("node", "OpenJS.NodeJS.LTS"), ("ffmpeg", "Gyan.FFmpeg"), ("ffprobe", "Gyan.FFmpeg")]:
        if not shutil.which(tool):
            raise SystemExit(f"Falta {tool}. Ejecuta: winget install -e --id {package} y abre otra consola.")
    npm = shutil.which("npm.cmd")
    if not npm:
        raise SystemExit("Falta npm.cmd")

    npmroot = R / "hyperframes"
    npmroot.mkdir(parents=True, exist_ok=True)
    for fname in ("package.json", "package-lock.json"):
        shutil.copy2(H / "hyperframes" / fname, npmroot / fname)
    run(npm, "ci", "--no-audit", "--no-fund", cwd=npmroot)
    run(npm, "install", "--prefix", R / "three", "three@0.187.0", "--ignore-scripts", "--no-audit", "--no-fund")

    vendor = R / "vendor"
    vendor.mkdir(exist_ok=True)
    shutil.copy2(npmroot / "node_modules" / "gsap" / "dist" / "gsap.min.js", vendor)
    gsap_dist = npmroot / "node_modules" / "gsap" / "dist"
    gsap_plugins = vendor / "gsap_plugins"
    gsap_plugins.mkdir(exist_ok=True)
    for pfile in gsap_dist.glob("*.min.js"):
        if pfile.name != "gsap.min.js":
            shutil.copy2(pfile, gsap_plugins / pfile.name)

    three = R / "three" / "node_modules" / "three"
    for name in ("three.module.js", "three.core.js"):
        shutil.copy2(three / "build" / name, vendor)
    shutil.copytree(three / "examples" / "jsm", vendor / "addons", dirs_exist_ok=True)

    instalar_fuentes(R / "fuentes")

    py = entorno("vision", "-r", H / "vision_requirements.txt")
    run(py, "-c", "import cv2, numpy, PIL, playwright, yaml; print('Vision OK · OpenCV', cv2.__version__)")
    run(npmroot / "node_modules" / ".bin" / "hyperframes.cmd", "--version")

    for carpeta in ("proyectos", "recursos/voces_referencia", "recursos/mapas/siluetas", "recursos/assets_3d"):
        (ROOT / carpeta).mkdir(parents=True, exist_ok=True)
    run(sys.executable, "-B", "-m", "unittest", "discover", "-s", str(H), "-p", "test_*.py", "-q")


def motion3d() -> None:
    prep = ROOT / ".agents" / "skills" / "motion-3d" / "motor" / "preparar.py"
    if not prep.is_file():
        raise SystemExit(f"No se encontró el instalador de motion-3d en {prep}")
    run(sys.executable, "-B", prep)


def predicas() -> None:
    """Perfil ligero exclusivo para lote de prédicas OBS -> YouTube (sin Blender/Three.js/Manim/HF)."""
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise SystemExit(
                f"Falta {tool} en PATH. Instálalo con: winget install -e --id Gyan.FFmpeg y abre otra consola."
            )
    py = entorno(
        "predicas",
        "numpy",
        "google-api-python-client",
        "google-auth-oauthlib",
        "google-auth-httplib2",
    )
    run(
        py,
        "-c",
        "import numpy, googleapiclient, google_auth_oauthlib, google_auth_httplib2; "
        "print('Predicas YouTube OK · NumPy', numpy.__version__)",
    )
    (ROOT / "proyectos").mkdir(parents=True, exist_ok=True)


def estado() -> None:
    print(f"Runtime externo: {R}")
    fuentes_ok = sum(1 for n in FONTS if (R / "fuentes" / n).exists() or (ROOT / "recursos" / "fuentes" / n).exists())
    print(f"  Fuentes OFL (Look Packs): {fuentes_ok}/{len(FONTS)}")
    checks = [
        ("HyperFrames CLI", R / "hyperframes/node_modules/.bin/hyperframes.cmd", H / "hyperframes/node_modules/.bin/hyperframes.cmd"),
        ("Three.js + GSAP vendor", R / "vendor/three.module.js", H / "hyperframes/kit_estudio/vendor/three.module.js"),
        ("GSAP Plugins", R / "vendor/gsap_plugins/SplitText.min.js", H / "hyperframes/kit_estudio/vendor/gsap_plugins/SplitText.min.js"),
        ("Entorno Visión (OpenCV/Playwright)", R / "vision/Scripts/python.exe", H / "vision_env/Scripts/python.exe"),
        ("Entorno Audio (-14 LUFS)", R / "audio/Scripts/python.exe", H / "mezcla_audio/.venv/Scripts/python.exe"),
        ("Entorno Voz / CUDA", R / "voz/Scripts/python.exe", H / "qwen-tts/.venv/Scripts/python.exe"),
        ("Entorno Whisper", R / "whisper/Scripts/python.exe", H / "qwen-tts/.venv/Scripts/python.exe"),
        ("Entorno Prédicas YouTube (ligero)", R / "predicas/Scripts/python.exe", H / "predicas_youtube/.venv/Scripts/python.exe"),
        ("Motion 3D (Three.js WebGL)", ROOT / ".agents/skills/motion-3d/motor/entorno.json", ROOT / ".agents/skills/motion-3d/motor/entorno.json"),
    ]
    for label, p_ext, p_loc in checks:
        ok = p_ext.exists() or p_loc.exists()
        print(f"  {label:<36}: {'OK' if ok else 'sin instalar'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Instalador modular de Fábrica de Vídeo Local (Windows).")
    parser.add_argument(
        "modulo",
        nargs="?",
        choices=["base", "audio", "voz", "whisper", "limpieza", "motion3d", "predicas", "estado"],
        default="base",
    )
    opt = parser.parse_args().modulo
    if opt == "base":
        base()
    elif opt == "audio":
        entorno("audio", "pedalboard==0.9.26", "numpy==2.5.5", "scipy==1.18.1", "pyloudnorm==0.2.0", "soundfile==0.14.0")
    elif opt == "voz":
        entorno("voz", "torch==2.11.0", "torchaudio==2.11.0", "--index-url", "https://download.pytorch.org/whl/cu128")
        entorno("voz", "qwen-tts==0.1.1", "transformers==4.57.3", "soundfile==0.14.0")
    elif opt == "whisper":
        if (R / "voz" / "Scripts" / "python.exe").exists():
            entorno("voz", "--no-deps", "faster-whisper==1.2.1", "ctranslate2==4.9.2", "av==19.0.2")
        else:
            entorno("whisper", "faster-whisper==1.2.1", "numpy==2.5.5")
    elif opt == "limpieza":
        objetivo = "voz" if (R / "voz" / "Scripts" / "python.exe").exists() else "limpieza"
        entorno(objetivo, "audio-separator[gpu]" if objetivo == "voz" else "audio-separator")
    elif opt == "motion3d":
        motion3d()
    elif opt == "predicas":
        predicas()
    elif opt == "estado":
        estado()


if __name__ == "__main__":
    main()
