"""
Motor de Edición Incremental y Caché por Hashes — Fábrica de vídeo.

Gestiona `proyecto_manifest.json` dentro de cualquier carpeta `proyectos/<proyecto>/`,
calculando hashes SHA-256 por bloque de guion, voz, escenas Blender/Mapas, componentes 2D
(`plan_escenas.json`), audio (`cues.json`) y subtítulos, para saber exactamente qué
se REUTILIZA y qué se ACTUALIZA antes de gastar GPU o tokens.

Uso:
  python herramientas/pipeline_incremental.py --proyecto proyectos/<mi_video> --dry-run
  python herramientas/pipeline_incremental.py --proyecto proyectos/<mi_video> --guardar
  python herramientas/pipeline_incremental.py --proyecto proyectos/<mi_video> --dry-run --solo-escena S07
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any


def sha256_obj(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def sha256_file(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def detectar_archivo(proyecto_dir: Path, candidatos: list[str]) -> Path | None:
    for nombre in candidatos:
        p = proyecto_dir / nombre
        if p.exists():
            return p
    return None


def calcular_estado_actual(proyecto_dir: Path) -> dict[str, Any]:
    import re
    def elegir(patron):
        encontrados = []
        for f in proyecto_dir.iterdir():
            m = re.fullmatch(patron, f.name, re.I)
            if m:
                encontrados.append((int(m.groupdict().get("v") or 0), f.name, f))
        return max(encontrados)[2] if encontrados else None

    hechos_p = elegir(r"hechos(?:_v(?P<v>\d+))?\.json")
    guion_p = elegir(r"guion(?:_v(?P<v>\d+))?\.json")
    cues_p = elegir(r"cues(?:_v(?P<v>\d+))?\.json")
    palabras_p = elegir(r"locucion(?:_completa)?(?:_v(?P<v>\d+))?_palabras\.json")
    plan_p = elegir(r"plan_escenas(?:_v(?P<v>\d+))?\.json")
    blender_p = elegir(r"escenas?_[\w-]+?_v(?P<v>\d+)\.py") or detectar_archivo(proyecto_dir, ["escenas_blender.py"])
    hf_dir = elegir(r"hf_video(?:_v(?P<v>\d+))?")
    config = proyecto_dir / 'produccion.json'
    if config.exists():
        def ruta(nombre, actual):
            data = json.loads(config.read_text(encoding="utf-8-sig")).get("archivos", {})
            if nombre not in data: return actual
            if data[nombre] is None: return None
            elegido = (proyecto_dir / data[nombre]).resolve()
            if elegido.parent != proyecto_dir.resolve() or not elegido.exists():
                raise ValueError(f"Archivo de producción inválido: {nombre}")
            return elegido
        hechos_p, guion_p, cues_p, palabras_p, plan_p, blender_p, hf_dir = [
            ruta(n, a) for n,a in zip(("hechos","guion","cues","palabras","plan_escenas","blender","hf_dir"),
            (hechos_p,guion_p,cues_p,palabras_p,plan_p,blender_p,hf_dir))]

    estado: dict[str, Any] = {
        "proyecto": proyecto_dir.name,
        "actualizado_en": datetime.now().isoformat(timespec="seconds"),
        "archivos": {
            "hechos": hechos_p.name if hechos_p else None,
            "guion": guion_p.name if guion_p else None,
            "cues": cues_p.name if cues_p else None,
            "palabras": palabras_p.name if palabras_p else None,
            "plan_escenas": plan_p.name if plan_p else None,
            "blender": blender_p.name if blender_p else None,
            "hf_dir": hf_dir.name if hf_dir else None,
        },
        "hashes": {
            "hechos": sha256_file(hechos_p) if hechos_p else None,
            "cues": sha256_file(cues_p) if cues_p else None,
            "palabras": sha256_file(palabras_p) if palabras_p else None,
            "blender_script": sha256_file(blender_p) if blender_p else None,
        },
        "bloques_voz": {},
        "escenas": {},
        "clips_existentes": {},
    }

    if guion_p:
        try:
            bloques = json.loads(guion_p.read_text(encoding="utf-8-sig"))
            for idx, b in enumerate(bloques, start=1):
                bid = b.get("id", f"B{idx:02d}")
                if bid in estado["bloques_voz"]: raise ValueError(f"ID duplicado: {bid}")
                estado["bloques_voz"][bid] = {
                    "hash": sha256_obj(
                        {
                            "texto": b.get("texto", "").strip(),
                            "perfil": b.get("perfil", "narrador"),
                            "pausa": float(b.get("pausa", 0.45)),
                        }
                    ),
                    "perfil": b.get("perfil", "narrador"),
                }
        except Exception as error:
            raise ValueError(f"Entrada inválida: {error}") from error

    if plan_p:
        try:
            from revision_plan import cargar_plan
            plan = cargar_plan(plan_p)
            for idx, sc in enumerate(plan.get("escenas", []), start=1):
                sid = sc.get("id", f"S{idx:02d}")
                if sid in estado["escenas"]: raise ValueError(f"ID duplicado: {sid}")
                estado["escenas"][sid] = {
                    "motor": sc.get("motor", "visual_engine"),
                    "componente": sc.get("componente", sc.get("src", "")),
                    "hash": sha256_obj(sc),
                    "start": sc.get("start"),
                    "duration": sc.get("duration"),
                }
        except Exception as error:
            raise ValueError(f"Entrada inválida: {error}") from error

    if hf_dir and (hf_dir / "assets" / "clips_3d").exists():
        for mp4 in sorted((hf_dir / "assets" / "clips_3d").glob("*.mp4")):
            estado["clips_existentes"][mp4.name] = {
                "size": mp4.stat().st_size,
                "mtime": int(mp4.stat().st_mtime),
            }

    estado["hashes"]["motor"] = sha256_obj([sha256_file(Path(__file__).parent/f) for f in
        ("visual_engine/compilar.py","visual_engine/documental_pro.py","visual_engine/motion_pro.py","visual_engine/narrativa_2d.py","visual_engine/aroll_efectos.py","visual_engine/look_packs.py","visual_engine/catalogo.json","revision_plan.py","marcas.py","marcas.json")])
    estado["hashes"]["config"] = sha256_obj([sha256_file(config),sha256_file(proyecto_dir/"mezcla.json")])
    if plan_p:
        estado["hashes"]["plan_base"] = sha256_obj({k:v for k,v in plan.items() if k != "escenas"})
    if hf_dir:
        estado["recursos"] = {f.relative_to(hf_dir).as_posix():sha256_file(f)
            for sub in ("assets","compositions") for f in (hf_dir/sub).rglob("*") if f.is_file() and not (f.parent.name.startswith("frames-") and f.parent.parent.name=="clips_3d" and f.suffix==".png")}
        estado["hashes"]["index"] = sha256_file(hf_dir/"index.html")
    estado["hashes"]["orden_voz"] = sha256_obj(list(estado["bloques_voz"]))
    estado["hashes"]["orden_escenas"] = sha256_obj(list(estado["escenas"]))
    return estado


def comparar_estados(previo: dict[str, Any] | None, actual: dict[str, Any], solo_escena: str | None = None) -> dict[str, Any]:
    previo = previo or {}
    prev_h = previo.get("hashes", {})
    act_h = actual.get("hashes", {})

    # 1. Bloques de voz
    prev_voz = previo.get("bloques_voz", {})
    act_voz = actual.get("bloques_voz", {})
    voz_reutilizar, voz_actualizar = [], []
    for bid, info in act_voz.items():
        if prev_voz.get(bid, {}).get("hash") == info["hash"]:
            voz_reutilizar.append(bid)
        else:
            voz_actualizar.append(bid)

    # 2. Escenas
    prev_esc = previo.get("escenas", {})
    act_esc = actual.get("escenas", {})
    esc_reutilizar, esc_actualizar = [], []
    for sid, info in act_esc.items():
        if solo_escena and sid != solo_escena:
            esc_reutilizar.append(sid)
            continue
        if prev_esc.get(sid, {}).get("hash") == info["hash"]:
            esc_reutilizar.append(sid)
        else:
            esc_actualizar.append(sid)

    # 3. Propagación de dependencias estricta
    if solo_escena and solo_escena not in act_esc and solo_escena not in prev_esc:
        raise ValueError("Escena inexistente")
    borradas = sorted(set(prev_esc)-set(act_esc))
    voz_borrada = sorted(set(prev_voz)-set(act_voz))
    voz_cambio = bool(voz_actualizar or voz_borrada or prev_h.get("orden_voz") != act_h.get("orden_voz")) and solo_escena is None
    subtitulos_cambio = voz_cambio or (prev_h.get("palabras") != act_h.get("palabras") and solo_escena is None)
    audio_cambio = voz_cambio or (prev_h.get("cues") != act_h.get("cues") and solo_escena is None)
    blender_cambio = (prev_h.get("blender_script") != act_h.get("blender_script")) or any(
        act_esc.get(s, {}).get("motor") == "blender" for s in esc_actualizar
    )
    visual_engine_cambio = any(
        act_esc.get(s, {}).get("motor") in ("visual_engine", "svg", "gsap", "threejs")
        for s in esc_actualizar
    )
    visual_engine_cambio |= bool(borradas or any(prev_h.get(k)!=act_h.get(k) for k in ("plan_base","orden_escenas","config","motor")))
    recursos_cambio = any(previo.get(k)!=actual.get(k) for k in ("recursos","clips_existentes","archivos"))
    montaje_cambio = any([not previo, recursos_cambio, prev_h != act_h, voz_cambio, subtitulos_cambio, audio_cambio, blender_cambio, visual_engine_cambio, len(esc_actualizar) > 0])

    return {
        "eliminadas": borradas, "voz_eliminada": voz_borrada, "recursos_cambiados": recursos_cambio,
        "primer_manifiesto": len(previo) == 0,
        "solo_escena": solo_escena,
        "voz": {
            "estado": "ACTUALIZAR" if voz_cambio else "REUTILIZADO",
            "reutilizados": voz_reutilizar,
            "actualizar": voz_actualizar,
        },
        "subtitulos": "ACTUALIZAR" if subtitulos_cambio else "REUTILIZADO",
        "audio_mezcla": "ACTUALIZAR" if audio_cambio else "REUTILIZADO",
        "blender_3d": "ACTUALIZAR" if blender_cambio else "REUTILIZADO",
        "visual_engine_2d": "ACTUALIZAR" if visual_engine_cambio else "REUTILIZADO",
        "escenas": {
            "totales": len(act_esc),
            "conservadas": len(esc_reutilizar),
            "modificadas": len(esc_actualizar),
            "ids_modificadas": esc_actualizar,
        },
        "montaje_final": "ACTUALIZAR" if montaje_cambio else "REUTILIZADO",
    }


def imprimir_resumen(diff: dict[str, Any], proyecto: str) -> None:
    print(f"=== MODIFICACIÓN SELECTIVA ({proyecto}) ===")
    if diff["primer_manifiesto"]:
        print("Nota: No existía proyecto_manifest.json previo (se registra línea base).")
    if diff["solo_escena"]:
        print(f"Filtro activo: solo escena '{diff['solo_escena']}'")
    if diff["eliminadas"] or diff["voz_eliminada"]: print("Eliminados:",diff["eliminadas"],diff["voz_eliminada"])
    esc = diff["escenas"]
    print(f"Escenas en plan:    {esc['totales']} (conservadas: {esc['conservadas']} | modificadas: {esc['modificadas']})")
    if esc["ids_modificadas"]:
        print(f"  -> Escenas a actualizar: {', '.join(esc['ids_modificadas'])}")
    voz = diff["voz"]
    print(f"Voz por bloques:    {voz['estado']} (reutilizados: {len(voz['reutilizados'])} | regenerar: {len(voz['actualizar'])})")
    if voz["actualizar"]:
        print(f"  -> Bloques a regenerar: {', '.join(voz['actualizar'])}")
    print(f"Subtítulos HF:      {diff['subtitulos']}")
    print(f"Mezcla de audio:    {diff['audio_mezcla']}")
    print(f"Escenas Blender 3D: {diff['blender_3d']}")
    print(f"Visual Engine 2D:   {diff['visual_engine_2d']}")
    print(f"Montaje final MP4:  {diff['montaje_final']}")


def main():
    parser = argparse.ArgumentParser(description="Motor de edición incremental y caché por hash.")
    parser.add_argument("--proyecto", required=True, help="Ruta a proyectos/<proyecto>.")
    parser.add_argument("--dry-run", action="store_true", help="Muestra qué cambiaría sin escribir proyecto_manifest.json.")
    parser.add_argument("--guardar", action="store_true", help="Guarda/actualiza proyecto_manifest.json con el estado actual.")
    parser.add_argument("--solo-escena", default=None, help="Aísla el impacto a un ID de escena concreto.")
    parser.add_argument("--json", action="store_true", help="Imprime la salida en JSON compacto.")
    args = parser.parse_args()

    proyecto_dir = Path(args.proyecto).resolve()
    if not proyecto_dir.exists():
        raise SystemExit(f"ERROR: No existe el proyecto {proyecto_dir}")

    manifest_path = proyecto_dir / "proyecto_manifest.json"
    previo = None
    if manifest_path.exists():
        previo = json.loads(manifest_path.read_text(encoding="utf-8"))

    actual = calcular_estado_actual(proyecto_dir)
    diff = comparar_estados(previo, actual, solo_escena=args.solo_escena)

    if args.json:
        print(json.dumps(diff, ensure_ascii=False, indent=2))
    else:
        imprimir_resumen(diff, proyecto_dir.name)

    if args.guardar and not args.dry_run:
        if args.solo_escena: raise SystemExit("No se guarda una línea base parcial")
        tmp = manifest_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(actual, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(manifest_path)
        if not args.json:
            print(f"[OK] Manifiesto guardado en: {manifest_path}")


if __name__ == "__main__":
    main()
