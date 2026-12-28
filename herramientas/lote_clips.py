"""Fábrica de Clips en Lote: Vídeo Largo (Prédica / Podcast / Charla 16:9) -> N Shorts 9:16.

Elimina la necesidad de escribir scripts desechables por proyecto. A partir de un vídeo largo,
una lista `clips.json` aprobada y el `*_palabras.json` global de Whisper:
  1. Reencuadra cada tramo [inicio, fin] a 9:16 (1080x1920 @ 30 fps seek-exacto) usando
     `reencuadre_inteligente.py` (YuNet CPU + FFmpeg sendcmd + NVENC + hoja QA).
  2. Rebana automáticamente `*_palabras.json` global restando `inicio` (0 s extra de Whisper)
     y aplica opcionalmente correcciones de diccionario propio, exportando JSON + SRT por clip.
  3. Limpia audio opcionalmente con UVR GPU (`--limpiar predica|dereverb|denoise`), masteriza
     voz y mezcla música opcional a -14.0 LUFS (sin doble procesado destructivo).
  4. Genera por cada clip su montaje HyperFrames listo (`hf_<id>`) con subtítulos V3 sin caja
     (`cine_editorial`) y `plan_escenas.json` (Formato #4), o paquete DaVinci FCPXML.
  5. Vigila temperatura de GPU (`GuardiaTermica`) entre clips para proteger portátiles.

Ejemplo de `clips.json`:
  [
    {"id": "clip01", "titulo": "Evaluar para avanzar", "inicio": "02:25.2", "fin": "03:28.5", "modo": "auto"},
    {"id": "clip02", "titulo": "El error invisible",   "inicio": 612.0,     "fin": 684.0,     "modo": "principal", "musica": "predica_esperanza_fe_04.mp3"}
  ]

Uso:
  python herramientas/lote_clips.py --video predica.mp4 --clips clips.json --palabras predica_palabras.json --salida-dir proyectos/<p>/lote --dry-run
  python herramientas/lote_clips.py --video predica.mp4 --clips clips.json --palabras predica_palabras.json --salida-dir proyectos/<p>/lote --limpiar predica --marca ninguna
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from _entorno import buscar_python_cuda, buscar_python_vision, find_ffmpeg, probe_media
from _gpu_guard import GuardiaTermica

MODOS_LIMPIEZA = ("ninguna", "dereverb", "denoise", "predica", "vocals")


def parsear_tiempo_s(valor: Any) -> float:
    """Convierte float/int o texto 'MM:SS(.ms)' / 'HH:MM:SS(.ms)' a segundos."""
    if isinstance(valor, (int, float)):
        return float(valor)
    txt = str(valor or "").strip()
    if not txt:
        raise ValueError("Marca de tiempo vacía.")
    if ":" not in txt:
        return float(txt)
    partes = [float(p) for p in txt.split(":")]
    if len(partes) == 2:
        return partes[0] * 60.0 + partes[1]
    if len(partes) == 3:
        return partes[0] * 3600.0 + partes[1] * 60.0 + partes[2]
    raise ValueError(f"Formato de tiempo inválido: '{txt}'")


def cargar_especificacion_clips(ruta: Path) -> list[dict[str, Any]]:
    raw = json.loads(ruta.read_text(encoding="utf-8-sig"))
    items = raw.get("clips", raw) if isinstance(raw, dict) else raw
    if not isinstance(items, list) or not items:
        raise ValueError("El archivo de clips debe contener una lista no vacía.")

    clips: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for idx, item in enumerate(items, 1):
        cid_raw = str(item.get("id") or f"clip_{idx:02d}").strip()
        cid = re.sub(r"[^a-zA-Z0-9_-]+", "_", cid_raw).strip("_") or f"clip_{idx:02d}"
        if cid in vistos:
            cid = f"{cid}_{idx:02d}"
        vistos.add(cid)
        ini = parsear_tiempo_s(item["inicio"])
        fin = parsear_tiempo_s(item["fin"])
        if fin <= ini + 0.3:
            raise ValueError(f"Clip '{cid}': fin ({fin}) debe ser mayor que inicio ({ini}).")
        clips.append(
            {
                "id": cid,
                "titulo": str(item.get("titulo") or cid).strip(),
                "inicio": round(ini, 3),
                "fin": round(fin, 3),
                "duracion": round(fin - ini, 3),
                "modo": str(item.get("modo") or "auto").strip(),
                "zoom": float(item.get("zoom", 1.0)),
                "musica": item.get("musica"),
                "music_db": item.get("music_db"),
                "preset_audio": str(item.get("preset_audio") or "short"),
                "palabras_clave": item.get("palabras_clave") or [],
            }
        )
    return clips


def cargar_diccionario(ruta: Path | None) -> dict[str, str]:
    """Carga diccionario de reemplazos ortográficos {incorrecto: correcto} (case-insensitive)."""
    cand = ruta
    if cand is None:
        por_defecto = ROOT / "recursos" / "diccionario_estudio.json"
        if por_defecto.is_file():
            cand = por_defecto
    if cand is None or not cand.is_file():
        return {}
    data = json.loads(cand.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict) and isinstance(data.get("reemplazos"), dict):
        data = data["reemplazos"]
    return {str(k).strip().lower(): str(v).strip() for k, v in data.items() if str(k).strip()}


def aplicar_diccionario_palabra(texto: str, dicc: dict[str, str]) -> str:
    if not dicc or not texto:
        return texto
    m = re.match(r"^([^\wÁÉÍÓÚÜÑáéíóúüñ]*)([\wÁÉÍÓÚÜÑáéíóúüñ-]+)([^\wÁÉÍÓÚÜÑáéíóúüñ]*)$", texto.strip())
    if not m:
        return texto
    pref, nucleo, suf = m.groups()
    reemplazo = dicc.get(nucleo.lower())
    if not reemplazo:
        return texto
    espacio_ini = " " if texto.startswith(" ") else ""
    return f"{espacio_ini}{pref}{reemplazo}{suf}"


def rebanar_palabras_clip(
    palabras_globales: list[dict[str, Any]],
    inicio: float,
    fin: float,
    *,
    diccionario: dict[str, str] | None = None,
    margen: float = 0.08,
) -> list[dict[str, Any]]:
    """Recorta palabras dentro de [inicio, fin] y desplaza timestamps a 0.0 s para el clip."""
    dur = max(0.1, float(fin) - float(inicio))
    dicc = diccionario or {}
    out: list[dict[str, Any]] = []
    for p in palabras_globales:
        w_txt = str(p.get("word") if "word" in p else p.get("palabra", ""))
        if not w_txt.strip():
            continue
        s = float(p.get("start", p.get("inicio", 0.0)))
        e = float(p.get("end", p.get("fin", s + 0.15)))
        mid = 0.5 * (s + e)
        if mid < (inicio - margen) or mid > (fin + margen):
            continue
        ns = max(0.0, round(s - inicio, 3))
        ne = min(round(dur, 3), max(ns + 0.04, round(e - inicio, 3)))
        txt_corr = aplicar_diccionario_palabra(w_txt, dicc)
        item = {"word": txt_corr, "start": ns, "end": ne}
        if "probability" in p:
            item["probability"] = p["probability"]
        out.append(item)
    return out


def _fmt_srt(seg: float) -> str:
    ms = max(0, int(round(seg * 1000)))
    h = ms // 3_600_000
    ms %= 3_600_000
    m = ms // 60_000
    ms %= 60_000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def exportar_srt_desde_palabras(palabras: list[dict[str, Any]], salida_srt: Path, max_palabras: int = 6) -> None:
    """Genera un .srt limpio agrupando por pausas o signos de puntuación."""
    bloques: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for w in palabras:
        txt = str(w.get("word", "")).strip()
        if not txt:
            continue
        pausa = bool(cur) and (float(w["start"]) - float(cur[-1]["end"]) > 0.45)
        cierra = bool(cur) and str(cur[-1]["word"]).strip()[-1:] in ".?!;:"
        if cur and (len(cur) >= max_palabras or pausa or cierra):
            bloques.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        bloques.append(cur)

    lineas = []
    for idx, b in enumerate(bloques, 1):
        s = float(b[0]["start"])
        e = float(b[-1]["end"])
        texto = " ".join(str(x["word"]).strip() for x in b).strip()
        lineas.append(f"{idx}\n{_fmt_srt(s)} --> {_fmt_srt(e)}\n{texto}\n")
    salida_srt.write_text("\n".join(lineas), encoding="utf-8")


def _buscar_python_mezcla() -> Path:
    cand = HERE / "mezcla_audio" / ".venv" / "Scripts" / "python.exe"
    return cand if cand.is_file() else Path(sys.executable)


def _normalizar_audio_lufs_ffmpeg(entrada_wav: Path, salida_wav: Path, target_lufs: float = -14.0) -> None:
    ffmpeg = find_ffmpeg()
    subprocess.run(
        [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(entrada_wav),
            "-af", f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=9",
            "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "2",
            str(salida_wav),
        ],
        check=True,
    )


def procesar_lote_clips(
    video: Path,
    clips_json: Path,
    salida_dir: Path,
    *,
    palabras_json: Path | None = None,
    diccionario_json: Path | None = None,
    limpiar: str = "ninguna",
    marca: str = "ninguna",
    look_pack: str = "codice_sacro",
    estilo_sub: str = "cine_editorial",
    musica_default: str | None = None,
    realce_suave: bool = False,
    solo_reencuadre: bool = False,
    exportar_davinci: bool = False,
    cpu_encode: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    if limpiar not in MODOS_LIMPIEZA:
        raise ValueError(f"Modo de limpieza inválido: {limpiar}")

    video = video.resolve()
    clips_json = clips_json.resolve()
    salida_dir = salida_dir.resolve()
    if not video.is_file():
        raise FileNotFoundError(f"Vídeo largo no encontrado: {video}")
    if not clips_json.is_file():
        raise FileNotFoundError(f"Archivo de clips no encontrado: {clips_json}")

    clips = cargar_especificacion_clips(clips_json)
    info = probe_media(video)
    dur_video = float(info["duration"])

    for c in clips:
        if dur_video > 0 and c["inicio"] >= dur_video:
            raise ValueError(f"Clip '{c['id']}': inicio ({c['inicio']}s) supera duración del vídeo ({dur_video:.1f}s).")
        if dur_video > 0 and c["fin"] > dur_video + 0.25:
            c["fin"] = round(dur_video, 3)
            c["duracion"] = round(max(0.5, c["fin"] - c["inicio"]), 3)

    palabras_globales: list[dict[str, Any]] = []
    if palabras_json and palabras_json.is_file():
        raw_p = json.loads(palabras_json.read_text(encoding="utf-8-sig"))
        palabras_globales = raw_p.get("palabras", raw_p) if isinstance(raw_p, dict) else raw_p
    dicc = cargar_diccionario(diccionario_json)

    resumen_clips: list[dict[str, Any]] = []
    for c in clips:
        pal_c = rebanar_palabras_clip(palabras_globales, c["inicio"], c["fin"], diccionario=dicc) if palabras_globales else []
        resumen_clips.append(
            {
                "id": c["id"],
                "titulo": c["titulo"],
                "inicio": c["inicio"],
                "fin": c["fin"],
                "duracion": c["duracion"],
                "modo": c["modo"],
                "palabras_rebanadas": len(pal_c),
                "limpiar": limpiar,
                "musica": c["musica"] or musica_default,
            }
        )

    if dry_run:
        return {
            "dry_run": True,
            "video": str(video),
            "duracion_video_s": dur_video,
            "total_clips": len(resumen_clips),
            "clips": resumen_clips,
        }

    salida_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = find_ffmpeg()
    py_vision = buscar_python_vision(ROOT) or Path(sys.executable)
    py_cuda = buscar_python_cuda(ROOT) or Path(sys.executable)
    py_mezcla = _buscar_python_mezcla()
    guardia = GuardiaTermica(etiqueta="lote_clips")

    resultados: list[dict[str, Any]] = []
    for idx, c in enumerate(clips, 1):
        cid = c["id"]
        print(f"\n=== [Lote Clips {idx}/{len(clips)}] {cid}: {c['titulo']} ({c['inicio']}s -> {c['fin']}s) ===", flush=True)
        guardia.revisar(forzar=True)

        clip_dir = salida_dir / cid
        clip_dir.mkdir(parents=True, exist_ok=True)
        video_9x16 = clip_dir / f"{cid}_9x16.mp4"

        # 1) Reencuadre inteligente 16:9 -> 9:16
        cmd_re = [
            str(py_vision),
            str(HERE / "reencuadre_inteligente.py"),
            "--entrada", str(video),
            "--salida", str(video_9x16),
            "--inicio", f"{c['inicio']:.3f}",
            "--fin", f"{c['fin']:.3f}",
            "--modo", c["modo"],
            "--zoom", f"{c['zoom']:.3f}",
        ]
        if realce_suave:
            cmd_re.append("--realce-suave")
        if cpu_encode:
            cmd_re.append("--cpu-encode")
        subprocess.run(cmd_re, check=True)

        # 2) Rebanar palabras + SRT sin volver a correr Whisper
        pal_json_out = clip_dir / f"{cid}_palabras.json"
        srt_out = clip_dir / f"{cid}.srt"
        pal_clip: list[dict[str, Any]] = []
        if palabras_globales:
            pal_clip = rebanar_palabras_clip(palabras_globales, c["inicio"], c["fin"], diccionario=dicc)
            pal_json_out.write_text(json.dumps(pal_clip, ensure_ascii=False, indent=2), encoding="utf-8")
            exportar_srt_desde_palabras(pal_clip, srt_out)

        item_res: dict[str, Any] = {
            "id": cid,
            "titulo": c["titulo"],
            "inicio": c["inicio"],
            "fin": c["fin"],
            "duracion": c["duracion"],
            "video_9x16": str(video_9x16),
            "qa_encuadre": str(clip_dir / f"{cid}_9x16_qa_encuadre.jpg"),
            "palabras_json": str(pal_json_out) if pal_clip else None,
            "srt": str(srt_out) if pal_clip else None,
        }

        if solo_reencuadre:
            resultados.append(item_res)
            continue

        # 3) Audio limpio y normalizado (-14.0 LUFS, sin doble cadena_voz)
        audio_crudo = clip_dir / f"{cid}_audio_crudo.wav"
        audio_master = clip_dir / "audio_master.wav"
        if info["has_audio"]:
            subprocess.run(
                [
                    ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(video_9x16), "-vn",
                    "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "1",
                    str(audio_crudo),
                ],
                check=True,
            )
            voz_actual = audio_crudo
            if limpiar != "ninguna":
                voz_uvr = clip_dir / f"{cid}_voz_uvr.wav"
                subprocess.run(
                    [
                        str(py_cuda),
                        str(HERE / "limpieza_voz" / "limpiar_voz_ia.py"),
                        "--entrada", str(voz_actual),
                        "--modo", limpiar,
                        "--salida", str(voz_uvr),
                    ],
                    check=True,
                )
                voz_actual = voz_uvr

            mezclar_py = HERE / "mezcla_audio" / "mezclar.py"
            musica_clip = c["musica"] or musica_default
            if musica_clip and mezclar_py.is_file():
                cmd_mix = [
                    str(py_mezcla), str(mezclar_py), "mezcla",
                    "--voz", str(voz_actual),
                    "--musica", str(musica_clip),
                    "--preset", c["preset_audio"],
                    "--cola", "0.0",
                    "--salida", str(audio_master),
                ]
                if c.get("music_db") is not None:
                    cmd_mix.extend(["--music-db", str(float(c["music_db"]))])
                subprocess.run(cmd_mix, check=True)
            elif mezclar_py.is_file():
                voz_limpia = clip_dir / f"{cid}_voz_master.wav"
                subprocess.run(
                    [str(py_mezcla), str(mezclar_py), "voz", "--entrada", str(voz_actual), "--salida", str(voz_limpia)],
                    check=True,
                )
                _normalizar_audio_lufs_ffmpeg(voz_limpia, audio_master, target_lufs=-14.0)
            else:
                _normalizar_audio_lufs_ffmpeg(voz_actual, audio_master, target_lufs=-14.0)
            item_res["audio_master"] = str(audio_master)

        # 4) Crear proyecto HyperFrames listo para subtítulos V3 y render rápido
        hf_dir = clip_dir / "hf_video"
        dur_real = probe_media(video_9x16)["duration"] or c["duracion"]
        subprocess.run(
            [
                sys.executable,
                str(HERE / "hyperframes" / "kit_estudio" / "nuevo_proyecto_hf.py"),
                "--dir", str(hf_dir),
                "--formato", "9x16",
                "--marca", marca,
                "--look-pack", look_pack,
                "--duracion", f"{dur_real:.3f}",
            ],
            check=True,
        )
        assets_dir = hf_dir / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(video_9x16, assets_dir / video_9x16.name)
        if audio_master.is_file():
            shutil.copy2(audio_master, assets_dir / "audio_master.wav")

        if pal_clip:
            cmd_sub = [
                sys.executable,
                str(HERE / "hyperframes" / "kit_estudio" / "generar_subtitulos_hf.py"),
                "--palabras", str(pal_json_out),
                "--salida", str(hf_dir / "compositions" / "subtitulos.html"),
                "--formato", "9x16",
                "--estilo", estilo_sub,
            ]
            if c.get("palabras_clave"):
                cmd_sub.extend(["--palabras-clave", ",".join(str(x) for x in c["palabras_clave"])])
            subprocess.run(cmd_sub, check=True)

        plan_escenas = {
            "estilo": 4,
            "look_pack": look_pack,
            "marca": marca,
            "width": 1080,
            "height": 1920,
            "duracion_total": round(dur_real, 3),
            "audio": "assets/audio_master.wav" if audio_master.is_file() else None,
            "subtitulos": bool(pal_clip),
            "escenas": [
                {
                    "id": "S01_aroll",
                    "motor": "video",
                    "visual": "presentador",
                    "src": f"assets/{video_9x16.name}",
                    "start": 0.0,
                    "duration": round(dur_real, 3),
                }
            ],
        }
        plan_path = clip_dir / "plan_escenas.json"
        plan_path.write_text(json.dumps(plan_escenas, ensure_ascii=False, indent=2), encoding="utf-8")

        subprocess.run(
            [
                sys.executable,
                str(HERE / "visual_engine" / "compilar.py"),
                "--plan", str(plan_path),
                "--salida", str(hf_dir),
            ],
            check=True,
        )
        item_res["hf_dir"] = str(hf_dir)
        item_res["plan_escenas"] = str(plan_path)

        if exportar_davinci:
            subprocess.run(
                [sys.executable, str(HERE / "exportar_davinci.py"), "--proyecto", str(clip_dir)],
                check=True,
            )
            item_res["davinci_pack"] = str(clip_dir / "davinci_pack")

        resultados.append(item_res)

    resumen = {
        "ok": True,
        "video": str(video),
        "salida_dir": str(salida_dir),
        "total_clips": len(resultados),
        "guardia_termica": guardia.resumen(),
        "clips": resultados,
    }
    (salida_dir / "resumen_lote.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    return resumen


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Convierte un vídeo largo (16:9) + clips.json en N clips verticales 9:16 listos para publicar."
    )
    ap.add_argument("--video", required=True, type=Path, help="Vídeo largo original (prédica, entrevista, podcast).")
    ap.add_argument("--clips", required=True, type=Path, help="JSON con la lista de clips [inicio, fin, titulo, modo].")
    ap.add_argument("--salida-dir", required=True, type=Path, help="Carpeta destino para el lote dentro de proyectos/<p>.")
    ap.add_argument("--palabras", type=Path, default=None, help="JSON global *_palabras.json de Whisper del vídeo largo.")
    ap.add_argument("--diccionario", type=Path, default=None, help="JSON opcional de correcciones ortográficas.")
    ap.add_argument("--limpiar", choices=MODOS_LIMPIEZA, default="ninguna", help="Limpieza vocal UVR GPU por clip.")
    ap.add_argument("--marca", default="ninguna", help="Perfil de marca configurado en herramientas/marcas.json.")
    ap.add_argument("--look-pack", default="codice_sacro", help="Look Pack visual (default: codice_sacro).")
    ap.add_argument("--estilo-sub", default="cine_editorial", help="Estilo de subtítulos V3 (default: cine_editorial).")
    ap.add_argument("--musica-default", default=None, help="Pista musical opcional por defecto para todos los clips.")
    ap.add_argument("--realce-suave", action="store_true", help="Aplica micro-contraste y nitidez sutil en FFmpeg.")
    ap.add_argument("--solo-reencuadre", action="store_true", help="Solo genera clips 9:16 + QA + SRT sin montar HF/audio.")
    ap.add_argument("--exportar-davinci", action="store_true", help="Genera también paquete FCPXML DaVinci por clip.")
    ap.add_argument("--cpu-encode", action="store_true", help="Usa libx264 en vez de NVENC.")
    ap.add_argument("--dry-run", action="store_true", help="Valida plan y palabras rebanadas sin procesar vídeo ni GPU.")
    args = ap.parse_args(argv)

    res = procesar_lote_clips(
        args.video,
        args.clips,
        args.salida_dir,
        palabras_json=args.palabras,
        diccionario_json=args.diccionario,
        limpiar=args.limpiar,
        marca=args.marca,
        look_pack=args.look_pack,
        estilo_sub=args.estilo_sub,
        musica_default=args.musica_default,
        realce_suave=args.realce_suave,
        solo_reencuadre=args.solo_reencuadre,
        exportar_davinci=args.exportar_davinci,
        cpu_encode=args.cpu_encode,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
