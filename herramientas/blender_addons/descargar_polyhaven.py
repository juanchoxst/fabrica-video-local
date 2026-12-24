"""Descargador directo de assets CC0 de Poly Haven (HDRIs, texturas PBR y modelos 3D)
hacia recursos/assets_3d/ para uso inmediato en Blender 5.3 y Three.js.

Uso:
  python descargar_polyhaven.py --id studio_small_09 --tipo hdris --res 2k
  python descargar_polyhaven.py --buscar "wood" --tipo textures --limite 5
  python descargar_polyhaven.py --pack-inicial
"""
import argparse
import json
import os
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2] / "recursos" / "assets_3d"
UA = {"User-Agent": "FabricaVideo/1.0 (https://polyhaven.com)"}


def api_get(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 1000:
        print(f"  [CACHE] {dest.name}")
        return
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as f:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            f.write(chunk)
    mb = dest.stat().st_size / (1024 * 1024)
    print(f"  [OK] {dest} ({mb:.1f} MB)")


def descargar_hdri(asset_id: str, res: str = "2k") -> Path:
    files = api_get(f"https://api.polyhaven.com/files/{asset_id}")
    hdri_node = files.get("hdri", {}).get(res, {})
    fmt = "exr" if "exr" in hdri_node else "hdr"
    url = hdri_node[fmt]["url"]
    dest = BASE_DIR / "hdris" / f"{asset_id}_{res}.{fmt}"
    download_file(url, dest)
    return dest


def descargar_modelo(asset_id: str, res: str = "2k") -> Path:
    files = api_get(f"https://api.polyhaven.com/files/{asset_id}")
    # Preferimos gltf (compatible con Blender y Three.js) con sus texturas incluidas
    gltf_node = files.get("gltf", {}).get(res, {}).get("gltf", {})
    if not gltf_node:
        raise RuntimeError(f"Modelo {asset_id} no tiene gltf en {res}")
    out_dir = BASE_DIR / "modelos" / asset_id
    out_dir.mkdir(parents=True, exist_ok=True)
    main_dest = out_dir / f"{asset_id}.gltf"
    download_file(gltf_node["url"], main_dest)
    for rel_path, info in gltf_node.get("include", {}).items():
        download_file(info["url"], out_dir / rel_path)
    return main_dest


def descargar_textura(asset_id: str, res: str = "2k") -> Path:
    files = api_get(f"https://api.polyhaven.com/files/{asset_id}")
    out_dir = BASE_DIR / "texturas" / asset_id
    out_dir.mkdir(parents=True, exist_ok=True)
    for map_name in ("Diffuse", "Rough", "nor_gl", "arm"):
        node = files.get(map_name, {}).get(res, {})
        if not node:
            continue
        fmt = "jpg" if "jpg" in node else ("png" if "png" in node else next(iter(node)))
        download_file(node[fmt]["url"], out_dir / f"{asset_id}_{map_name}_{res}.{fmt}")
    return out_dir


def buscar(query: str, tipo: str, limite: int = 8) -> None:
    data = api_get(f"https://api.polyhaven.com/assets?t={tipo}")
    q = query.lower()
    hits = []
    for k, v in data.items():
        blob = f"{k} {v.get('name', '')} {' '.join(v.get('tags', []))} {' '.join(v.get('categories', []))}".lower()
        if q in blob:
            hits.append((k, v.get("name", k), ", ".join(v.get("categories", [])[:3])))
    for k, name, cats in hits[:limite]:
        print(f"  {k:32s} | {name} ({cats})")
    print(f"Total encontrados: {len(hits)}")


def pack_inicial() -> None:
    print("[Poly Haven] Descargando pack inicial CC0 para los estudios base...")
    for hdri in ("studio_small_09", "kloofendal_48d_partly_cloudy_puresky"):
        try:
            descargar_hdri(hdri, "2k")
        except Exception as e:
            print(f"  [AVISO] HDRI {hdri}: {e}")
    for tex in ("wood_cabinet_worn_long", "plastered_wall_02", "terracotta_tiles"):
        try:
            descargar_textura(tex, "2k")
        except Exception as e:
            print(f"  [AVISO] Textura {tex}: {e}")
    print("[Poly Haven] Pack inicial listo en recursos/assets_3d/")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--id", help="ID de asset en Poly Haven")
    p.add_argument("--tipo", choices=["hdris", "textures", "models"], default="hdris")
    p.add_argument("--res", default="2k")
    p.add_argument("--buscar", help="Buscar assets por palabra clave")
    p.add_argument("--limite", type=int, default=10)
    p.add_argument("--pack-inicial", action="store_true")
    args = p.parse_args()

    if args.pack_inicial:
        pack_inicial()
    elif args.buscar:
        buscar(args.buscar, args.tipo, args.limite)
    elif args.id:
        if args.tipo == "hdris":
            descargar_hdri(args.id, args.res)
        elif args.tipo == "models":
            descargar_modelo(args.id, args.res)
        else:
            descargar_textura(args.id, args.res)
    else:
        p.print_help()

    if args.pack_inicial or args.id:
        try:
            import sys as _sys
            _sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
            from blender_assets_loader import indexar_catalogo
            res = indexar_catalogo(guardar=True)["resumen"]
            print(f"[Poly Haven] catalogo_assets.json actualizado: {res}")
        except Exception as e:
            print(f"[Poly Haven] Aviso al reindexar catálogo: {e}")
