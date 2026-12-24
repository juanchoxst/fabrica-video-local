#!/usr/bin/env python
"""
Ingesta de audio — Estudio Local
================================
Mete lo que descargues en  recursos/entrada_audio/  y ejecuta este script. Él se encarga de:
  SFX    -> recorta silencios, normaliza (picos -3 dB; ambientes a -24 LUFS), convierte a WAV 48 kHz,
            lo guarda en recursos/sfx/estudio_real/<categoria>/ y lo añade a catalogo_sfx.json
  MUSICA -> la copia a recursos/musica/ y la indexa (duración, LUFS, pico, mood) en catalogo_musica.json
Los originales pasan a recursos/entrada_audio/_procesado/ (no se borra nada).

ESTRUCTURA DE ENTRADA
  recursos/entrada_audio/sfx/<categoria>/archivo.wav     (categoría = nombre de la carpeta)
  recursos/entrada_audio/sfx/archivo.wav                 (sin carpeta: la categoría se adivina por el nombre)
  recursos/entrada_audio/musica/<mood>/pista.mp3         (mood: epica, misterio, tension, reflexion, accion, calma...)

USO
  ingestar_audio.py [--fuente "Sonniss GDC 2025"] [--licencia "Royalty-free"] [--simular]
  ingestar_audio.py --indexar-musica          (solo reindexa la música ya existente)
"""
import argparse
import csv
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mezcla_audio"))
import mezclar as mz  # noqa: E402  (reutiliza carga, LUFS y limitador)
from pedalboard.io import AudioFile  # noqa: E402

RAIZ = mz.RAIZ
ENTRADA = RAIZ / "recursos" / "entrada_audio"
SFX_DEST = RAIZ / "recursos" / "sfx" / "estudio_real"
CATALOGO_SFX = RAIZ / "recursos" / "sfx" / "catalogo_sfx.json"
LICENCIAS = RAIZ / "recursos" / "sfx" / "LICENCIAS.csv"
MUSICA_DIR = RAIZ / "recursos" / "musica"
CATALOGO_MUSICA = MUSICA_DIR / "catalogo_musica.json"
EXT = {".wav", ".mp3", ".flac", ".ogg", ".aiff", ".aif", ".m4a"}

# categorías sostenidas (ambientes/texturas): se normalizan por LUFS y pueden ser largas
SOSTENIDAS = {"ambience", "ambiente", "nature", "naturaleza", "drone", "textura", "room_tone", "crowd", "guerra"}

ADIVINAR = [
    ("riser", ["riser", "rise", "build", "swell"]),
    ("whoosh_pro", ["whoosh", "swoosh", "swish", "pass"]),
    ("cinematic_hit", ["hit", "boom", "impact", "slam", "stinger", "sub_drop", "subdrop", "thud"]),
    ("glitch", ["glitch", "digital", "static", "vhs"]),
    ("click", ["click", "tap", "button"]),
    ("ambience", ["ambience", "ambient", "atmos", "room", "tone", "wind", "rain", "night", "city"]),
    ("nature_river", ["river", "water", "stream", "forest", "jungle", "bird", "insect"]),
    ("drone", ["drone", "pad", "texture", "dark"]),
    ("foley", ["step", "foot", "door", "cloth", "paper", "pen", "cup", "rustle"]),
    ("crowd", ["crowd", "people", "walla", "battle", "cheer"]),
    ("typing", ["type", "keyboard", "keys"]),
]


def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "audio"


def adivinar(nombre):
    n = nombre.lower()
    for cat, claves in ADIVINAR:
        if any(c in n for c in claves):
            return cat
    return "sin_clasificar"


def recortar_silencio(x, umbral_db=-50, margen=0.02):
    amp = np.abs(x).max(axis=0)
    idx = np.where(amp > mz.db(umbral_db))[0]
    if len(idx) == 0:
        return x
    m = int(margen * mz.SR)
    return x[:, max(idx[0] - m, 0): min(idx[-1] + m, x.shape[1])]


def procesar_sfx(x, categoria):
    x = recortar_silencio(x)
    sostenida = categoria in SOSTENIDAS
    if not sostenida:
        x = x[:, : 20 * mz.SR]
        pico = mz.pico_db(x)
        x = x * mz.db(-3.0 - pico)  # pico a -3 dBFS
    else:
        x = x[:, : 180 * mz.SR]
        x = mz.limitar(mz.a_lufs(x, -24.0), -3.0)
    f = min(int(0.005 * mz.SR), x.shape[1] // 4)  # fades de 5 ms anti-clic
    if f > 1:
        x[:, :f] *= np.linspace(0, 1, f, dtype=np.float32)
        x[:, -f:] *= np.linspace(1, 0, f, dtype=np.float32)
    return x.astype(np.float32)


def cargar_json(ruta, defecto):
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else defecto


def guardar_json(ruta, datos):
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")


def ingestar_sfx(a):
    base = ENTRADA / "sfx"
    archivos = [p for p in base.rglob("*") if p.suffix.lower() in EXT and "_procesado" not in p.parts] if base.exists() else []
    if not archivos:
        print("SFX: nada nuevo en recursos/entrada_audio/sfx/")
        return
    cat_json = cargar_json(CATALOGO_SFX, {"categorias": {}})
    nuevos = []
    for p in archivos:
        rel = p.relative_to(base)
        categoria = slug(rel.parts[0]).replace("-", "_") if len(rel.parts) > 1 else adivinar(p.stem)
        nombre = slug(p.stem) + ".wav"
        destino = SFX_DEST / categoria / nombre
        k = 2
        while destino.exists():
            destino = SFX_DEST / categoria / f"{destino.stem.rstrip('-0123456789')}-{k}.wav"
            k += 1
        try:
            x = procesar_sfx(mz.cargar(p), categoria)
        except Exception as e:  # archivo corrupto o formato raro
            print(f"  ! {p.name}: {e}")
            continue
        print(f"  {'(simulado) ' if a.simular else ''}{p.name} -> {categoria}/{destino.name}  [{x.shape[1] / mz.SR:.1f}s]")
        if a.simular:
            continue
        destino.parent.mkdir(parents=True, exist_ok=True)
        mz.guardar(destino, x)
        lista = cat_json["categorias"].setdefault(categoria, [])
        lista.append(f"{categoria}/{destino.name}")
        nuevos.append((f"{categoria}/{destino.name}", a.fuente, a.licencia, p.name))
        proc = ENTRADA / "_procesado" / "sfx" / rel
        proc.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(proc))
    if nuevos:
        for k in cat_json["categorias"]:
            cat_json["categorias"][k] = sorted(set(cat_json["categorias"][k]))
        guardar_json(CATALOGO_SFX, cat_json)
        nueva = not LICENCIAS.exists()
        with open(LICENCIAS, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            if nueva:
                w.writerow(["archivo", "fuente", "licencia", "original"])
            w.writerows(nuevos)
    print(f"SFX procesados: {len(nuevos)}")


def indexar_musica(a, mover=True):
    base = ENTRADA / "musica"
    if mover and base.exists() and not a.simular:
        for p in [q for q in base.rglob("*") if q.suffix.lower() in EXT and "_procesado" not in q.parts]:
            rel = p.relative_to(base)
            mood = slug(rel.parts[0]) if len(rel.parts) > 1 else "sin-mood"
            destino = MUSICA_DIR / f"{mood}__{slug(p.stem)}{p.suffix.lower()}"
            if not destino.exists():
                shutil.copy2(p, destino)
                print(f"  musica: {p.name} -> {destino.name}")
            proc = ENTRADA / "_procesado" / "musica" / rel
            proc.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(proc))
    cat = cargar_json(CATALOGO_MUSICA, {"pistas": {}})
    n = 0
    for p in sorted(MUSICA_DIR.glob("*")):
        if p.suffix.lower() not in EXT or p.name in cat["pistas"]:
            continue
        try:
            x = mz.cargar(p)
            mood = p.stem.split("__")[0] if "__" in p.stem else "sin-mood"
            cat["pistas"][p.name] = {
                "mood": mood,
                "duracion_s": round(float(x.shape[1] / mz.SR), 1),
                "lufs": round(float(mz.lufs(x)), 1),
                "pico_db": round(float(mz.pico_db(x)), 1),
                "fuente": a.fuente,
                "licencia": a.licencia,
            }
            n += 1
        except Exception as e:
            print(f"  ! {p.name}: {e}")
    if not a.simular:
        guardar_json(CATALOGO_MUSICA, cat)
    print(f"Música indexada: {n} nueva(s), total {len(cat['pistas'])}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fuente", default="sin especificar")
    ap.add_argument("--licencia", default="revisar")
    ap.add_argument("--simular", action="store_true", help="muestra qué haría sin tocar nada")
    ap.add_argument("--indexar-musica", action="store_true")
    ap.add_argument("--solo", choices=["sfx", "musica"], help="procesar solo un tipo")
    a = ap.parse_args()
    for d in ("sfx", "musica"):
        (ENTRADA / d).mkdir(parents=True, exist_ok=True)
    if a.indexar_musica:
        indexar_musica(a, mover=False)
        return
    if a.solo != "musica":
        ingestar_sfx(a)
    if a.solo != "sfx":
        indexar_musica(a)


if __name__ == "__main__":
    main()


