#!/usr/bin/env python
"""
Kit de mezcla de audio — Fábrica de vídeo
===========================================
Cadena profesional en CPU (rápida, sin GPU): voz -> música con hueco de EQ + ducking suave
-> SFX sincronizados con reverb/pan -> master a -14 LUFS con limitador.

USO
  mezclar.py mezcla --voz voz.wav --musica musica.mp3 --salida final.wav [--sfx cues.json]
                     [--preset documental|short|cinematografico] [--cola 1.5]
  mezclar.py mezcla --voz voz.wav --banda banda.json --salida final.wav [--sfx cues.json]
                     [--preset documental|short|cinematografico] [--cola 1.5]
  mezclar.py voz     --entrada voz_cruda.wav --salida voz_master.wav       (solo limpiar voz)
  mezclar.py analizar archivo.wav                                          (LUFS, picos, rango)

banda.json (lista de actos musicales con crossfade/silencios entre actos):
  [{"archivo": "misterio__dark-fog.mp3", "inicio": 0.0, "fin": 16.0, "offset": 10.0, "fade_in": 0.4, "fade_out": 0.5, "gain_db": 0.0},
   {"archivo": "reflexion__clean-soul.mp3", "inicio": 17.5, "fin": 41.0, "fade_in": 0.8, "fade_out": 1.5, "gain_db": 1.0}]

cues.json (lista de SFX y automatización dramática de música):
  [{"archivo": "estudio_real/whoosh_pro/wyzowl-whoosh-fast-soft.wav", "t": 3.2, "gain_db": -8, "reverb": 0.15, "pan": 0.0},
   {"tipo": "corte_musica",  "t": 16.0, "duracion": 1.6, "fade_out": 0.12, "fade_in": 0.45, "nivel_db": -48},
   {"tipo": "subida_musica", "t": 34.0, "duracion": 3.5, "fade_in": 0.40, "fade_out": 0.60, "boost_db": 3.5}]
  "archivo" es relativo a recursos/sfx/ (o recursos/musica/ en banda.json) o ruta absoluta. "t" en segundos.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pyloudnorm as pyln
from scipy.ndimage import minimum_filter1d, uniform_filter1d
from pedalboard import (Compressor, Gain, HighpassFilter, HighShelfFilter,
                        LowpassFilter, LowShelfFilter, NoiseGate, PeakFilter, Pedalboard,
                        Reverb)
from pedalboard.io import AudioFile

SR = 48000
RAIZ = Path(__file__).resolve().parents[2]
SFX_DIR = RAIZ / "recursos" / "sfx"
MUSICA_DIR = RAIZ / "recursos" / "musica"

PRESETS = {
    # music_db: LUFS de la música respecto a la voz (-16 LUFS base). Menos negativo = más presencia en celular.
    # duck_db: cuánto baja la música mientras hay voz activa.
    "documental":      dict(music_db=-12.0, duck_db=-3.5, attack=0.06, release=0.35, lufs=-14.0),
    "short":           dict(music_db=-9.5,  duck_db=-2.8, attack=0.04, release=0.22, lufs=-14.0),
    "cinematografico": dict(music_db=-8.5,  duck_db=-3.0, attack=0.05, release=0.25, lufs=-14.0),
}


# ----------------------------------------------------------------------------- utilidades
def cargar(ruta, mono=False):
    ruta = Path(ruta)
    with AudioFile(str(ruta)).resampled_to(SR) as f:
        x = f.read(f.frames)
    if x.shape[0] == 1 and not mono:
        x = np.vstack([x[0], x[0]])
    if mono and x.shape[0] > 1:
        x = x.mean(axis=0, keepdims=True)
    return x.astype(np.float32)


def guardar(ruta, x):
    with AudioFile(str(ruta), "w", SR, x.shape[0]) as f:
        f.write(x.astype(np.float32))


def lufs(x):
    m = pyln.Meter(SR)
    return m.integrated_loudness(x.T)


def pico_db(x):
    return 20 * np.log10(max(np.max(np.abs(x)), 1e-9))


def db(v):
    return 10 ** (v / 20)


def limitar(x, techo_db, ventana=0.010):
    """Limitador de pico con lookahead: nunca supera techo_db (no sube el nivel)."""
    n = max(int(ventana * SR), 3)
    techo = db(techo_db)
    pico = np.abs(x).max(axis=0)
    g = np.minimum(1.0, techo / np.maximum(pico, 1e-9))
    g = minimum_filter1d(g, size=n, mode="nearest")
    g = uniform_filter1d(g, size=n, mode="nearest")
    y = x * g[None, :]
    return np.clip(y, -techo, techo).astype(np.float32)


def a_lufs(x, objetivo):
    try:
        return x * db(objetivo - lufs(x))
    except Exception:
        return x


# ----------------------------------------------------------------------------- cadenas
def cadena_voz():
    return Pedalboard([
        HighpassFilter(75),
        NoiseGate(threshold_db=-52, ratio=1.8, attack_ms=3, release_ms=180),
        PeakFilter(220, -2.0, 1.0),      # menos "caja"
        PeakFilter(3200, 2.2, 1.0),      # presencia / inteligibilidad
        PeakFilter(6800, -2.5, 3.0),     # de-esser suave
        HighShelfFilter(11000, 1.5),     # aire
        Compressor(threshold_db=-22, ratio=2.8, attack_ms=12, release_ms=160),
        Compressor(threshold_db=-12, ratio=1.8, attack_ms=4, release_ms=80),
    ])


def cadena_musica():
    return Pedalboard([
        HighpassFilter(35),
        PeakFilter(2600, -2.0, 0.9),     # hueco suave para claridad vocal sin matar cuerdas/piano
        LowpassFilter(16500),
    ])


def envolvente_voz(voz, ventana=0.05):
    """Envolvente RMS de la voz (0..1) suavizada, para el ducking."""
    mono = np.abs(voz).max(axis=0)
    rms = np.sqrt(np.maximum(uniform_filter1d(mono ** 2, size=int(ventana * SR), mode="nearest"), 0))
    activo = (rms > db(-44)).astype(np.float32)
    # une micro-silencios entre sílabas (<150 ms) pero deja respirar la música en pausas de frase
    activo = (uniform_filter1d(activo, size=int(0.15 * SR), mode="constant") > 0).astype(np.float32)
    return activo


def suavizar(env, ataque, liberacion):
    """Seguidor de envolvente con ataque/liberación. Se calcula a 200 Hz (rápido) y se interpola."""
    paso = SR // 200
    corto = env[::paso]
    fs = SR / paso
    out = np.empty_like(corto)
    a = np.exp(-1 / (ataque * fs))
    r = np.exp(-1 / (liberacion * fs))
    y = 0.0
    for i, v in enumerate(corto.tolist()):
        c = a if v > y else r
        y = c * y + (1 - c) * v
        out[i] = y
    t_corto = np.arange(len(corto)) * paso
    return np.interp(np.arange(len(env)), t_corto, out).astype(np.float32)


def ajustar_musica(mus, n_muestras, cola):
    """Hace loop si es corta, recorta y aplica fade in/out."""
    if mus.shape[1] < n_muestras:
        reps = int(np.ceil(n_muestras / mus.shape[1]))
        # crossfade corto entre repeticiones para evitar clics
        cf = int(1.0 * SR)
        base = mus
        for _ in range(reps - 1):
            fade = np.linspace(0, 1, cf, dtype=np.float32)
            solape = base[:, -cf:] * (1 - fade) + mus[:, :cf] * fade
            base = np.concatenate([base[:, :-cf], solape, mus[:, cf:]], axis=1)
        mus = base
    mus = mus[:, :n_muestras].copy()
    fi, fo = int(1.2 * SR), int(max(cola, 1.0) * SR)
    mus[:, :fi] *= np.linspace(0, 1, fi, dtype=np.float32)
    mus[:, -fo:] *= np.linspace(1, 0, fo, dtype=np.float32) ** 1.5
    return mus


def resolver_musica(ruta_txt):
    ruta = Path(ruta_txt)
    if ruta.is_absolute() or ruta.exists():
        return ruta
    cand = MUSICA_DIR / ruta
    if cand.exists():
        return cand
    # fallback automático .wav -> .mp3 si se comprimió la biblioteca
    if cand.suffix.lower() == ".wav" and cand.with_suffix(".mp3").exists():
        return cand.with_suffix(".mp3")
    if ruta.suffix.lower() == ".wav" and ruta.with_suffix(".mp3").exists():
        return ruta.with_suffix(".mp3")
    return cand


def construir_banda(actos, n_muestras, base_lufs):
    """Compone una banda sonora multi-acto (crossfades, offsets y silencios entre actos)."""
    mus = np.zeros((2, n_muestras), dtype=np.float32)
    eq = cadena_musica()
    for idx, acto in enumerate(actos):
        ruta = resolver_musica(acto["archivo"])
        if not ruta.exists():
            raise FileNotFoundError(f"Pista de banda no encontrada (acto {idx + 1}): {ruta}")
        t_ini = max(0.0, float(acto.get("inicio", 0.0)))
        t_fin = float(acto.get("fin", n_muestras / SR))
        i0 = min(int(t_ini * SR), n_muestras)
        i1 = min(max(i0 + 1, int(t_fin * SR)), n_muestras)
        if i1 <= i0:
            continue
        seg_len = i1 - i0
        seg = cargar(ruta)
        off_s = max(0.0, float(acto.get("offset", 0.0)))
        off_i = int(off_s * SR)
        if 0 < off_i < seg.shape[1]:
            seg = seg[:, off_i:]
        seg = limitar(eq(seg, SR), -3.0)
        obj_lufs = base_lufs + float(acto.get("gain_db", 0.0))
        seg = limitar(a_lufs(seg, obj_lufs), -2.5)
        if seg.shape[1] < seg_len:
            reps = int(np.ceil(seg_len / max(1, seg.shape[1])))
            cf = min(int(1.0 * SR), seg.shape[1] // 4)
            base = seg
            for _ in range(reps - 1):
                if cf > 16:
                    fade = np.linspace(0, 1, cf, dtype=np.float32)
                    solape = base[:, -cf:] * (1 - fade) + seg[:, :cf] * fade
                    base = np.concatenate([base[:, :-cf], solape, seg[:, cf:]], axis=1)
                else:
                    base = np.concatenate([base, seg], axis=1)
            seg = base
        seg = seg[:, :seg_len].copy()
        fi = min(int(max(0.0, float(acto.get("fade_in", 0.5))) * SR), seg_len)
        fo = min(int(max(0.0, float(acto.get("fade_out", 0.8))) * SR), seg_len)
        if fi > 1:
            seg[:, :fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
        if fo > 1:
            seg[:, -fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32) ** 1.3
        mus[:, i0:i1] += seg
    return mus


def aplicar_dinamica_musica(mus, cues):
    """Aplica cortes dramáticos (silencios/drops) y subidas emocionales sobre la música."""
    n = mus.shape[1]
    env = np.ones(n, dtype=np.float32)
    for c in cues:
        tipo = str(c.get("tipo", "")).lower()
        if tipo not in ("corte_musica", "subida_musica"):
            continue
        t0 = max(0.0, float(c.get("t", 0.0)))
        dur = max(0.05, float(c.get("duracion", 1.2)))
        i0 = min(int(t0 * SR), n)
        i1 = min(int((t0 + dur) * SR), n)
        if i1 <= i0:
            continue
        if tipo == "corte_musica":
            target = float(db(float(c.get("nivel_db", -48.0))))
            fo_n = min(int(max(0.02, float(c.get("fade_out", 0.12))) * SR), i1 - i0)
            fi_n = min(int(max(0.05, float(c.get("fade_in", 0.45))) * SR), n - i1)
            if fo_n > 1:
                env[i0 : i0 + fo_n] *= np.linspace(1.0, target, fo_n, dtype=np.float32)
                env[i0 + fo_n : i1] *= target
            else:
                env[i0:i1] *= target
            if fi_n > 1:
                env[i1 : i1 + fi_n] *= np.linspace(target, 1.0, fi_n, dtype=np.float32)
        elif tipo == "subida_musica":
            boost = float(db(float(c.get("boost_db", 3.0))))
            fi_n = min(int(max(0.05, float(c.get("fade_in", 0.40))) * SR), (i1 - i0) // 2)
            fo_n = min(int(max(0.05, float(c.get("fade_out", 0.60))) * SR), (i1 - i0) - fi_n)
            seg_env = np.full(i1 - i0, boost, dtype=np.float32)
            if fi_n > 1:
                seg_env[:fi_n] = np.linspace(1.0, boost, fi_n, dtype=np.float32)
            if fo_n > 1:
                seg_env[-fo_n:] = np.linspace(boost, 1.0, fo_n, dtype=np.float32)
            env[i0:i1] *= seg_env
    return mus * env[None, :]


def poner_sfx(mix, cues):
    for c in cues:
        if str(c.get("tipo", "")).lower() in ("corte_musica", "subida_musica"):
            continue
        if "archivo" not in c:
            continue
        ruta = Path(c["archivo"])
        if not ruta.is_absolute():
            ruta = SFX_DIR / ruta
        if not ruta.exists():
            print(f"  ! SFX no encontrado: {ruta}")
            continue
        s = cargar(ruta)
        # Soporte opcional de recorte y fades para camas de Foley/ambiente narrativo
        offset_s = float(c.get("offset", 0.0))
        if offset_s > 0:
            off_i = int(offset_s * SR)
            if off_i < s.shape[1]:
                s = s[:, off_i:]
        dur_s = c.get("duracion", None)
        if dur_s is not None:
            want = max(1, int(float(dur_s) * SR))
            if s.shape[1] < want:
                reps = int(np.ceil(want / max(1, s.shape[1])))
                s = np.tile(s, (1, reps))
            s = s[:, :want].copy()
        s = limitar(Pedalboard([HighpassFilter(70)])(s, SR), -3.0)
        # Si es cama larga (duracion definida), normalizar suavemente a -18 LUFS antes de aplicar gain_db
        if dur_s is not None and s.shape[1] >= int(0.5 * SR):
            s = limitar(a_lufs(s, -18.0), -3.0)
        fi_s = float(c.get("fade_in", 0.0))
        fo_s = float(c.get("fade_out", 0.0))
        if fi_s > 0:
            fi = min(int(fi_s * SR), s.shape[1])
            s[:, :fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
        if fo_s > 0:
            fo = min(int(fo_s * SR), s.shape[1])
            s[:, -fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
        rev = float(c.get("reverb", 0.0))
        if rev > 0:
            s = Pedalboard([Reverb(room_size=0.45, damping=0.6, wet_level=rev, dry_level=1 - rev * 0.5)])(
                np.concatenate([s, np.zeros((s.shape[0], int(1.2 * SR)), np.float32)], axis=1), SR)
        pan = float(c.get("pan", 0.0))  # -1 izq .. +1 der
        izq, der = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
        s = s * np.array([[izq * 1.414], [der * 1.414]], dtype=np.float32)
        s = s * db(float(c.get("gain_db", -8)))
        i = int(float(c["t"]) * SR)
        fin = min(i + s.shape[1], mix.shape[1])
        if i < mix.shape[1]:
            mix[:, i:fin] += s[:, : fin - i]
    return mix


# ----------------------------------------------------------------------------- comandos
def _marcador_voz_procesada(ruta: Path) -> Path:
    return ruta.with_name(ruta.name + ".voz_procesada.json")


def _marcar_voz_procesada(ruta: Path) -> None:
    try:
        st = ruta.stat()
        _marcador_voz_procesada(ruta).write_text(
            json.dumps({"archivo": ruta.name, "size": st.st_size, "mtime_ns": st.st_mtime_ns}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass


def _es_voz_ya_procesada(ruta: Path) -> bool:
    marc = _marcador_voz_procesada(ruta)
    if not marc.is_file() or not ruta.is_file():
        return False
    try:
        data = json.loads(marc.read_text(encoding="utf-8"))
        st = ruta.stat()
        return int(data.get("size", -1)) == st.st_size and abs(int(data.get("mtime_ns", 0)) - st.st_mtime_ns) < 1_000_000_000
    except Exception:
        return False


def cmd_voz(a):
    v = cargar(a.entrada)
    v = limitar(cadena_voz()(v, SR), -2.0)
    v = limitar(a_lufs(v, -16.0), -1.5)
    guardar(a.salida, v)
    _marcar_voz_procesada(Path(a.salida))
    print(f"Voz limpia -> {a.salida}  ({lufs(v):.1f} LUFS, pico {pico_db(v):.1f} dB)")


def cmd_mezcla(a):
    p = dict(PRESETS[a.preset])
    if a.music_db is not None:
        p["music_db"] = float(a.music_db)
    if a.duck_db is not None:
        p["duck_db"] = float(a.duck_db)
    voz_path = Path(a.voz)
    ya_procesada = bool(getattr(a, "voz_procesada", False)) or (
        not bool(getattr(a, "forzar_cadena_voz", False)) and _es_voz_ya_procesada(voz_path)
    )
    voz_cruda = cargar(voz_path)
    if ya_procesada:
        print("  [Audio] Voz ya masterizada previamente: omitiendo doble EQ/compresión destructiva.")
        voz = limitar(a_lufs(voz_cruda, -16.0), -1.5)
    else:
        voz = limitar(cadena_voz()(voz_cruda, SR), -2.0)
        voz = limitar(a_lufs(voz, -16.0), -1.5)
    cola = float(a.cola)
    n = voz.shape[1] + int(cola * SR)
    voz = np.concatenate([voz, np.zeros((2, n - voz.shape[1]), np.float32)], axis=1)

    if not a.musica and not a.banda:
        raise SystemExit("Debes indicar --musica <archivo> o --banda <banda.json>.")

    cues = json.loads(Path(a.sfx).read_text(encoding="utf-8")) if a.sfx else []

    if a.banda:
        actos = json.loads(Path(a.banda).read_text(encoding="utf-8"))
        mus = construir_banda(actos, n, -16.0 + p["music_db"])
    else:
        ruta_mus = resolver_musica(a.musica)
        mus = limitar(cadena_musica()(cargar(ruta_mus), SR), -3.0)
        mus = limitar(a_lufs(mus, -16.0 + p["music_db"]), -2.5)
        mus = ajustar_musica(mus, n, cola)

    # ducking: la música baja `duck_db` mientras hay voz
    act = suavizar(envolvente_voz(voz), p["attack"], p["release"])
    mus = mus * (1 + (db(p["duck_db"]) - 1) * act)[None, :]
    if cues:
        mus = aplicar_dinamica_musica(mus, cues)

    mix = voz + mus
    if cues:
        mix = poner_sfx(mix, cues)

    # master: pegamento suave + normalización + limitador
    mix = Pedalboard([Compressor(threshold_db=-18, ratio=1.6, attack_ms=30, release_ms=250)])(mix, SR)
    mix = a_lufs(mix, p["lufs"])
    mix = limitar(mix, -1.5)
    if abs(lufs(mix) - p["lufs"]) > 0.5:  # el limitador recortó picos: reajusta una vez
        mix = limitar(a_lufs(mix, p["lufs"]), -1.5)
    guardar(a.salida, mix)
    informe(mix, a.salida)


def informe(x, nombre=""):
    l = lufs(x)
    pk = pico_db(x)
    estado = "OK" if abs(l + 14) <= 1.0 and pk <= -1.0 else "REVISAR"
    print(f"{nombre}\n  Volumen integrado: {l:.1f} LUFS (objetivo -14)\n  Pico: {pk:.1f} dBFS (máx. -1.0)\n  Estado: {estado}")


def cmd_analizar(a):
    informe(cargar(a.archivo), a.archivo)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mezcla")
    m.add_argument("--voz", required=True)
    m.add_argument("--musica", default=None, help="pista única (relativa a recursos/musica o ruta absoluta)")
    m.add_argument("--banda", default=None, help="JSON multi-acto con cambios de música y silencios entre actos")
    m.add_argument("--salida", required=True)
    m.add_argument("--sfx")
    m.add_argument("--preset", choices=PRESETS, default="documental")
    m.add_argument("--cola", default=1.5, help="segundos de música tras la voz")
    m.add_argument("--music-db", type=float, default=None, help="override LUFS de música respecto a la voz")
    m.add_argument("--duck-db", type=float, default=None, help="override dB de ducking durante la voz")
    m.add_argument("--voz-procesada", action="store_true", help="La voz ya fue masterizada; evita aplicar doble EQ y doble compresión.")
    m.add_argument("--forzar-cadena-voz", action="store_true", help="Aplica cadena_voz() incluso si la voz tiene marca de ya procesada.")
    m.set_defaults(f=cmd_mezcla)
    v = sub.add_parser("voz")
    v.add_argument("--entrada", required=True)
    v.add_argument("--salida", required=True)
    v.set_defaults(f=cmd_voz)
    z = sub.add_parser("analizar")
    z.add_argument("archivo")
    z.set_defaults(f=cmd_analizar)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from registro import ejecutar, anotar
    sys.exit(ejecutar("mezcla_audio",main))
